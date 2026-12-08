"""`presetgen validate`: check generated presets.

PrusaSlicer, through the real CLI:

1. Canonical check: every generated file is loaded and saved back by PrusaSlicer;
   every key it echoes must come back byte-identical.
2. Test slice (optional): a scratch data dir under `.cache/` holding the staging
   build and the vendor bundles; per printer, one printer/print/filament triple is
   selected by name and a small cube is sliced. Never uses the live data dir.

OrcaSlicer, statically (there is no Orca CLI to run): what PresetCollection::
load_presets needs to accept a user preset (see orca_checks).
"""

from __future__ import annotations

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import json
import re

from presetgen import ini, slicer_cli
from presetgen.build import Generated, write_tree
from presetgen.orca_schema import OrcaValueError, check
from presetgen.resolve import Output
from presetgen.source import Source

WORK = slicer_cli.CACHE_DIR / "validate"


@dataclass
class CheckProblem:
    rel: str
    message: str


def canonical_checks(generated: list[Generated], jobs: int = 8) -> list[CheckProblem]:
    """Problems found by loading every generated file into PrusaSlicer and saving it back."""
    def check(g: Generated) -> list[CheckProblem]:
        try:
            c = slicer_cli.canonical_check(g.text)
        except slicer_cli.SlicerError as e:
            return [CheckProblem(g.rel, str(e))]
        out = [CheckProblem(g.rel, f"{k}: ours {a!r}, PrusaSlicer {b!r}") for k, (a, b) in c.mismatches.items()]
        if c.not_echoed:
            out.append(CheckProblem(g.rel, f"not echoed by PrusaSlicer: {', '.join(c.not_echoed)}"))
        return out

    with ThreadPoolExecutor(jobs) as pool:
        return [p for problems in pool.map(check, generated) for p in problems]


# --- test slice ----------------------------------------------------------------------

CUBE_MM = 20


def cube_stl(size: float = CUBE_MM) -> str:
    """An ASCII STL cube with one corner at the origin."""
    s = size
    v = [(0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0), (0, 0, s), (s, 0, s), (s, s, s), (0, s, s)]
    faces = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    lines = ["solid cube"]
    for a, b, c in faces:
        lines += ["facet normal 0 0 0", "outer loop"]
        lines += [f"vertex {v[i][0]} {v[i][1]} {v[i][2]}" for i in (a, b, c)]
        lines += ["endloop", "endfacet"]
    return "\n".join(lines + ["endsolid cube"]) + "\n"


@dataclass
class SliceCase:
    printer: str  # printer id
    printer_preset: str
    print_preset: str
    filament_preset: str


def _first_nozzle(values: dict) -> float:
    n = values["nozzle_diameter"]
    return n[0] if isinstance(n, list) else n


def slice_cases(source: Source, outputs: list[Output], system_printers: dict[str, str]) -> list[SliceCase]:
    """One triple per printer: a printer preset (generated, else the system printer named
    in system_printers[printer id]) with the first print and filament whose variant fits
    its nozzle (a variant without a nozzle fits any)."""
    cases = []
    for pid, p in source.printers.items():
        candidates = [(o.name, o.values) for o in outputs if o.kind == "printer" and o.printer == pid]
        if pid in system_printers:
            name = system_printers[pid]
            candidates.append((name, source.system_presets().resolve("printer", name).values))
        for name, values in candidates:
            fits = {v for v, slot in p.slots.items() if slot.nozzle in (None, _first_nozzle(values))}
            prints = [o.name for o in outputs if o.kind == "print" and o.printer == pid and o.variant in fits]
            filaments = [o.name for o in outputs if o.kind == "filament" and o.printer == pid and o.variant in fits]
            if prints and filaments:
                cases.append(SliceCase(pid, name, prints[0], filaments[0]))
                break
    return cases


def prepare_datadir(source: Source, generated: list[Generated], datadir: Path) -> None:
    """A scratch data dir: generated presets, the vendor bundles with every printer model
    installed, a minimal PrusaSlicer.ini."""
    if datadir.exists():
        shutil.rmtree(datadir)
    staging = datadir.parent / "staging"
    if staging.exists():
        shutil.rmtree(staging)
    write_tree(staging, generated)
    ps_rel = source.config.prusaslicer_dir.relative_to(source.root)
    for kind in ("filament", "print", "printer"):
        src = staging / ps_rel / kind
        shutil.copytree(src, datadir / kind) if src.exists() else (datadir / kind).mkdir(parents=True)
    (datadir / "vendor").mkdir(parents=True)
    app_ini = []
    for bundle in source.config.vendor_bundles:
        shutil.copy(bundle, datadir / "vendor" / bundle.name)
        sections = ini.read_ini(bundle.read_text(), str(bundle))
        models = [(name.split(":", 1)[1], keys.get("variants", "")) for name, keys in sections.items()
                  if name.startswith("printer_model:")]
        if models:
            app_ini.append(f"[vendor:{bundle.stem}]")
            app_ini += [f"model:{m} = {variants}" for m, variants in models]
    (datadir / "PrusaSlicer.ini").write_text("\n".join(app_ini) + "\n")


def run_slice(case: SliceCase, datadir: Path, work: Path) -> str | None:
    """Slice the cube with a triple selected by name; None when it worked, else the error."""
    cmd = slicer_cli.prusaslicer_command()
    if cmd is None:
        return "PrusaSlicer CLI not found"
    stl = work / "cube.stl"
    stl.write_text(cube_stl())
    gcode = work / f"{case.printer}.gcode"
    gcode.unlink(missing_ok=True)
    args = [*cmd, "--datadir", str(datadir),
            "--printer-profile", case.printer_preset, "--print-profile", case.print_preset,
            "--material-profile", case.filament_preset,
            "--center", "100,100", "--export-gcode", "--output", str(gcode), str(stl)]
    proc = subprocess.run(args, input="Y\n", capture_output=True, text=True, timeout=300)
    if not gcode.exists() or gcode.stat().st_size == 0:
        return (proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")[-2000:]
    return None


# --- OrcaSlicer ----------------------------------------------------------------------

_SEMVER = re.compile(r"\d+\.\d+\.\d+(\.\d+)?")
_META = ("from", "name", "version")


def orca_system_presets(orca_dir: Path) -> dict[str, set[str]]:
    """{kind: names} of the Orca system presets next to the user dir (<datadir>/system/<vendor>/<kind>/)."""
    names: dict[str, set[str]] = {"filament": set(), "machine": set(), "process": set()}
    for kind, found in names.items():
        for path in (orca_dir.parent.parent / "system").glob(f"*/{kind}/**/*.json"):
            try:
                data = json.loads(path.read_text())
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("name"), str):
                found.add(data["name"])
    return names


def orca_checks(source: Source, generated: list[Generated]) -> list[CheckProblem]:
    """Static checks of generated Orca files against what Orca's loader requires:

    - JSON object, `from` "User", `name` equal to the file name, a parseable `version`
      (load_presets skips the file otherwise);
    - every other key in schema/orca.json for the kind, with the right shape and a
      value that deserialises (a failing value makes load_presets delete the file);
    - not named like a system preset of the kind (load_presets skips it);
    - `inherits` names an Orca system preset (load_presets skips a user preset whose parent it cannot find);
    - a filament or process lists `compatible_printers` that are generated or system machines.
    """
    orca = source.orca_schema
    system = orca_system_presets(source.config.orca_dir)
    machines = {g.output.name for g in generated if g.output.kind == "machine"} | system["machine"]
    problems = []
    for g in generated:
        kind, name = g.output.kind, g.output.name
        doc = json.loads(g.text)

        def problem(message: str) -> None:
            problems.append(CheckProblem(g.rel, message))

        if doc.get("from") != "User" or doc.get("name") != name or Path(g.rel).stem != name:
            problem(f"from/name: {doc.get('from')!r}/{doc.get('name')!r} for file {Path(g.rel).name!r}")
        if not _SEMVER.fullmatch(str(doc.get("version"))):
            problem(f"version {doc.get('version')!r} does not parse")
        for key, value in doc.items():
            if key in _META:
                continue
            if not orca.has(kind, key):
                problem(f"{key}: not an Orca {kind} key")
                continue
            try:
                check(orca.option(key), value)
            except OrcaValueError as e:
                problem(str(e))
        if name in system[kind]:
            problem(f"named like an Orca system {kind} preset; Orca would not load it")
        parent = doc.get("inherits", "")
        if parent and parent not in system[kind]:
            problem(f"inherits {parent!r}: no such Orca system {kind} preset")
        if kind in ("filament", "process"):
            listed = doc.get("compatible_printers") or []
            if not listed:
                problem("compatible_printers is empty; Orca would rewrite it from the name")
            for m in listed:
                if m not in machines:
                    problem(f"compatible_printers: {m!r} is neither generated nor an Orca system machine")
    return problems
