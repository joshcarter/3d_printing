"""Write outputs into the slicer data dirs, guarded by `source/manifest.json`.

Two targets: PrusaSlicer 2 (`prusaslicer.py`) and OrcaSlicer (`orca.py`). The
manifest records, per target and generated file (path relative to the project
root), the sha256 of what was written, plus the tool and schema versions and, per
target, the `config_version` of each vendor bundle its `base:` presets were resolved
from (`vendor_bundles: {target: {vendor id: version}}`; an older manifest has one
`{vendor id: version}` for both targets, or none). `prusa_update_notice` compares
those with the bundles now installed. A build of one target leaves the other
target's entries alone. Rules:

- target missing: write;
- target unchanged since the last build (hash matches the manifest): overwrite;
- target exists but is not in the manifest: adopt it if equivalent, else refuse;
- target changed since the last build: overwrite if equivalent, else report drift
  (the manifest keeps the old hash so it stays reported);
- `--force` overwrites in both refusing cases;
- files in the manifest that are no longer generated: delete if unchanged, else
  report and stop managing them;
- never touch anything else.

A generated file that names this checkout's location (a value used `${source_dir}`, e.g.
a bed model path) is machine-local: right for this machine only, so it is meant to be
git-ignored, and its hash goes into `source/manifest.local.json` (git-ignored too), not
the committed manifest. Each machine builds its own copy; the committed manifest never
depends on where the checkout lives.

Rewriting an Orca machine file keeps its print-host settings (orca.kept_from_disk);
the manifest records the hash of what was actually written.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path

from presetgen import orca, prusaslicer
from presetgen.orca import OrcaOutput
from presetgen.presetfile import KeyDiff
from presetgen.resolve import Output, source_dir_text
from presetgen.source import SOURCE_DIR, Source

MANIFEST = f"{SOURCE_DIR}/manifest.json"
LOCAL_MANIFEST = f"{SOURCE_DIR}/manifest.local.json"  # hashes of the machine-local files; not committed
TARGETS = ("prusaslicer", "orca")


@dataclass
class Generated:
    """One file a build writes."""

    target: str  # prusaslicer / orca
    rel: str  # path relative to the project root (also the layout under --out)
    text: str
    output: Output | OrcaOutput
    local: bool = False  # names this checkout's location: for this machine only (see the module docstring)


def is_local(source: Source, text: str) -> bool:
    """Whether a generated file contains what `${source_dir}` stands for on this machine."""
    path = source_dir_text(source)
    return path in text or json.dumps(path)[1:-1] in text


def generate(source: Source, outputs: list[Output], targets: tuple[str, ...] = TARGETS) -> list[Generated]:
    """Files for the given targets: every PrusaSlicer output, and the Orca outputs derived from them."""
    gen = []
    if "prusaslicer" in targets:
        gen += [Generated("prusaslicer", prusaslicer.target_path(source, out).relative_to(source.root).as_posix(),
                          prusaslicer.render(source, out), out) for out in outputs]
    if "orca" in targets:
        gen += [Generated("orca", orca.target_path(source, out).relative_to(source.root).as_posix(),
                          orca.render(out), out) for out in orca.resolve_orca(source, outputs)]
    for g in gen:
        g.local = is_local(source, g.text)
    return gen


def differences(source: Source, gen: Generated) -> list[KeyDiff]:
    """Differences between the file on disk at gen.rel and what would be generated (Orca: generated keys only)."""
    if gen.target == "orca":
        return orca.differences(source, gen.output, source.root / gen.rel)
    return prusaslicer.differences(source, gen.output, source.root / gen.rel)


def final_text(source: Source, gen: Generated) -> str:
    """What a build writes at gen.rel: the generated text, plus for an Orca machine file the
    print-host settings of the file already there."""
    if gen.target == "orca":
        keep = orca.kept_from_disk(gen.output, source.root / gen.rel)
        if keep:
            return orca.render(gen.output, keep)
    return gen.text


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_meta(source: Source) -> dict:
    return {
        "tool_version": version("presetgen"),
        "prusaslicer_schema": source.schema.prusaslicer_version,
        "orca_schema": list(source.orca_schema.sources),
    }


def _manifest_data(root: Path, name: str = MANIFEST) -> dict:
    path = root / name
    return json.loads(path.read_text()) if path.exists() else {}


def local_files(root: Path) -> dict[str, dict[str, str]]:
    """{target: {relative path: sha256}} of the machine-local files written by this machine's last build."""
    files = _manifest_data(root, LOCAL_MANIFEST).get("files", {})
    return {t: dict(files.get(t, {})) for t in TARGETS}


def load_manifest(root: Path) -> dict[str, dict[str, str]]:
    """{target: {relative path: sha256}} from the last build (empty when there is none):
    the committed manifest plus this machine's local one."""
    files = _manifest_data(root).get("files", {})
    local = local_files(root)
    return {t: {**files.get(t, {}), **local[t]} for t in TARGETS}


def recorded_bundles(root: Path) -> dict[str, dict[str, str]]:
    """{target: {vendor id: config_version}} recorded by the last build of each target
    (empty for a target with no record; an old flat record counts for both targets)."""
    data = _manifest_data(root).get("vendor_bundles")
    if not isinstance(data, dict):
        return {t: {} for t in TARGETS}
    if all(isinstance(v, str) for v in data.values()):  # old format: {vendor id: version}
        return {t: dict(data) for t in TARGETS}
    return {t: dict(data.get(t) or {}) for t in TARGETS}


def base_bundles(source: Source, generated: list[Generated], target: str) -> dict[str, str]:
    """{vendor id: config_version} of the bundles the target's outputs resolve `base:` from
    (an Orca output counts through the PrusaSlicer output it is mapped from)."""
    sp = source.system_presets()
    ids = set()
    for g in generated:
        if g.target != target:
            continue
        out = g.output.ps if isinstance(g.output, OrcaOutput) else g.output
        if out is not None and out.base:
            ids.add(sp.resolve(out.kind, out.base).vendor_id)
    return {b.vendor_id: b.version for b in sp.bundles if b.vendor_id in ids}


def prusa_update_notice(source: Source) -> str | None:
    """One line when a vendor bundle's config_version differs from the one recorded at the
    last build, e.g. "Prusa profiles changed since the last build: PrusaResearch 2.5.18 -> 2.5.20"."""
    recorded = recorded_bundles(source.root)
    if not any(recorded.values()):
        return None
    try:
        current = {b.vendor_id: b.version for b in source.system_presets().bundles}
    except (OSError, ValueError):  # a missing or unreadable bundle is reported where a base needs it
        return None
    changes = {}
    for target in TARGETS:
        for vid, old in recorded[target].items():
            if vid in current and current[vid] != old:
                changes.setdefault(vid, f"{vid} {old} -> {current[vid]}")
    if not changes:
        return None
    return "Prusa profiles changed since the last build: " + ", ".join(changes[v] for v in sorted(changes))


def save_manifest(source: Source, files: dict[str, dict[str, str]],
                  bundles: dict[str, dict[str, str]] | None = None,
                  local: dict[str, set[str]] | None = None) -> None:
    """Write the manifest; `bundles` per target as in recorded_bundles (default: keep the recorded ones).
    The paths in `local` (per target; default: those already in the local manifest) go to the
    local manifest, which is removed when it would be empty."""
    bundles = bundles if bundles is not None else recorded_bundles(source.root)
    local = local if local is not None else {t: set(f) for t, f in local_files(source.root).items()}
    data = {**manifest_meta(source), "vendor_bundles": {t: dict(sorted(bundles[t].items())) for t in TARGETS},
            "files": {t: {rel: h for rel, h in sorted(files[t].items()) if rel not in local[t]} for t in TARGETS}}
    (source.root / MANIFEST).write_text(json.dumps(data, indent=1) + "\n")
    mine = {t: {rel: h for rel, h in sorted(files[t].items()) if rel in local[t]} for t in TARGETS}
    path = source.root / LOCAL_MANIFEST
    if any(mine.values()):
        path.write_text(json.dumps({"files": mine}, indent=1) + "\n")
    elif path.exists():
        path.unlink()


@dataclass
class BuildResult:
    written: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    adopted: list[str] = field(default_factory=list)  # existing unmanaged files taken over
    deleted: list[str] = field(default_factory=list)
    drift: dict[str, list[KeyDiff]] = field(default_factory=dict)  # edited since the last build; left alone
    refused: dict[str, list[KeyDiff]] = field(default_factory=dict)  # unmanaged and different; left alone
    released: list[str] = field(default_factory=list)  # no longer generated but edited; left, now unmanaged

    @property
    def ok(self) -> bool:
        return not self.drift and not self.refused


def write_tree(out_dir: Path, generated: list[Generated]) -> None:
    """Staging build: the same relative tree under out_dir; no manifest."""
    for g in generated:
        path = Path(out_dir) / g.rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(g.text)


def build_targets(source: Source, generated: list[Generated], force: bool = False,
                  targets: tuple[str, ...] = TARGETS) -> BuildResult:
    """Write the given targets into the slicer dirs under the manifest rules; update the manifest."""
    manifest = load_manifest(source.root)
    bundles = recorded_bundles(source.root)
    local = {t: set(f) for t, f in local_files(source.root).items()}
    result = BuildResult()
    for target in targets:
        mine = [g for g in generated if g.target == target]
        manifest[target] = _build_target(source, mine, manifest[target], force, result)
        bundles[target] = base_bundles(source, generated, target)
        local[target] = {g.rel for g in mine if g.local}
    save_manifest(source, manifest, bundles, local)
    return result


def _build_target(source: Source, generated: list[Generated], manifest: dict[str, str], force: bool,
                  result: BuildResult) -> dict[str, str]:
    """One target's files; returns its new manifest entries."""
    root = source.root
    files: dict[str, str] = {}
    for g in generated:
        path = root / g.rel
        text = final_text(source, g)
        new_hash = sha256(text.encode())
        if path.exists():
            disk_hash = sha256(path.read_bytes())
            if disk_hash == new_hash:
                result.unchanged.append(g.rel)
                files[g.rel] = new_hash
                continue
            if manifest.get(g.rel) != disk_hash:  # unmanaged, or edited since the last build
                diffs = differences(source, g)
                if diffs and not force:
                    if g.rel in manifest:
                        result.drift[g.rel] = diffs
                        files[g.rel] = manifest[g.rel]
                    else:
                        result.refused[g.rel] = diffs
                    continue
                if g.rel not in manifest:
                    result.adopted.append(g.rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        result.written.append(g.rel)
        files[g.rel] = new_hash
    for rel, old_hash in manifest.items():
        path = root / rel
        if rel in files or not path.exists():
            continue
        if sha256(path.read_bytes()) == old_hash:
            path.unlink()
            result.deleted.append(rel)
        else:
            result.released.append(rel)
    return files
