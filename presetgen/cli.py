"""`presetgen` command line. One function per subcommand, registered in main()."""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

from presetgen import audit, build, codec, harvest, importer, orca_harvest, slicer_cli, validate
from presetgen.ini import IniError
from presetgen.orca import OrcaOutput, resolve_orca
from presetgen.orca_map import MappingError
from presetgen.orca_schema import ORCA_KINDS, ORCA_SCHEMA_PATH
from presetgen.presetfile import read_preset
from presetgen.resolve import BUILTIN, Output, resolve_all
from presetgen.schema import KINDS, SCHEMA_PATH
from presetgen.source import SOURCE_DIR, Source, SourceError, load_source
from presetgen.vendor import UnknownPresetError
from presetgen.yamlio import YamlError


def find_root(start: Path) -> Path:
    """The nearest directory at or above start that holds source/presetgen.yaml."""
    for d in [start, *start.parents]:
        if (d / SOURCE_DIR / "presetgen.yaml").exists():
            return d
    raise SourceError(f"no {SOURCE_DIR}/presetgen.yaml at or above {start}")


def _load(args: argparse.Namespace) -> tuple[Source, list[Output]]:
    source = load_source(Path(args.root) if args.root else find_root(Path.cwd()))
    return source, resolve_all(source)


def _targets(args: argparse.Namespace) -> tuple[str, ...]:
    return (args.target,) if getattr(args, "target", None) else build.TARGETS


def _origins(g: build.Generated) -> dict[str, str] | None:
    """For an Orca file: where in the source each generated key comes from."""
    return g.output.origins if isinstance(g.output, OrcaOutput) else None


def from_base(out: Output, key: str) -> bool:
    """Whether the output's value for key is the base system preset's: no source layer sets it
    (the base layer supplies it, or the base leaves it at the built-in default)."""
    if not out.base:
        return False
    prov = out.provenance.get(key)
    return not prov or prov[-1][0].startswith("base ")


def _base_notes(g: build.Generated) -> dict[str, str] | None:
    """For a PrusaSlicer file with a base: a note for each key whose value comes from the base."""
    out = g.output
    if isinstance(out, OrcaOutput) or not out.base:
        return None
    return {key: f"(from base: {out.base})" for key in out.values if from_base(out, key)}


def print_notice(source: Source) -> None:
    """The one-line Prusa-update notice, if the vendor bundles changed since the last build."""
    notice = build.prusa_update_notice(source)
    if notice:
        print(notice)


def show(value: codec.Value, limit: int | None = 80) -> str:
    """A value in one line, as it would appear in the INI file."""
    if isinstance(value, list):
        text = "[" + ", ".join(show(v, None) for v in value) + "]"
    elif isinstance(value, str):
        text = repr(value)
    else:
        text = "nil" if value is None else str(value).lower() if isinstance(value, bool) else str(value)
    return text if limit is None or len(text) <= limit else text[: limit - 3] + "..."


def _text(value: object) -> str | None:
    """A multi-line string value (also a one-element list of one, as Orca stores gcode), else None."""
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    return value if isinstance(value, str) and "\n" in value else None


def print_diffs(diffs: list, a_label: str, b_label: str, indent: str = "  ",
                origins: dict[str, str] | None = None, notes: dict[str, str] | None = None) -> None:
    """Key-level differences; with origins (Orca), also where each key comes from in the source;
    with notes (PrusaSlicer), a note under the keys that have one (e.g. "(from base: ...)")."""
    for d in diffs:
        ta, tb = _text(d.a), _text(d.b)
        if ta is not None or tb is not None:
            a = ta if ta is not None else str(d.a[0] if isinstance(d.a, list) and len(d.a) == 1 else d.a)
            b = tb if tb is not None else str(d.b[0] if isinstance(d.b, list) and len(d.b) == 1 else d.b)
            print(f"{indent}{d.key}:")
            for line in difflib.unified_diff(a.splitlines(), b.splitlines(), a_label, b_label, lineterm="", n=1):
                print(f"{indent}  {line}")
        else:
            print(f"{indent}{d.key}: {a_label} {show(d.a)} | {b_label} {show(d.b)}")
        if origins and d.key in origins:
            print(f"{indent}    from {origins[d.key]}")
        if notes and d.key in notes:
            print(f"{indent}    {notes[d.key]}")


def cmd_build(args: argparse.Namespace) -> int:
    """Resolve the source and write the presets (into the slicer dirs, or under --out)."""
    source, outputs = _load(args)
    generated = build.generate(source, outputs, _targets(args))
    print_notice(source)
    if args.out:
        build.write_tree(Path(args.out), generated)
        print(f"wrote {len(generated)} files under {args.out}")
        return 0
    r = build.build_targets(source, generated, force=args.force, targets=_targets(args))
    by_rel = {g.rel: g for g in generated}
    print(f"{len(r.written)} written ({len(r.adopted)} adopted), {len(r.unchanged)} unchanged, "
          f"{len(r.deleted)} deleted")
    for rel in r.deleted:
        print(f"deleted (no longer generated): {rel}")
    for rel in r.released:
        print(f"WARNING: no longer generated but edited since the last build; left in place, now unmanaged: {rel}")
    for title, problems in (("DRIFT (edited since the last build; left alone)", r.drift),
                            ("REFUSED (exists, not generated by presetgen, differs; left alone)", r.refused)):
        for rel, diffs in problems.items():
            print(f"{title}: {rel}")
            print_diffs(diffs, "disk", "source", origins=_origins(by_rel[rel]), notes=_base_notes(by_rel[rel]))
    if not r.ok:
        print("use --force to overwrite", file=sys.stderr)
    return 0 if r.ok else 1


def cmd_diff(args: argparse.Namespace) -> int:
    """Key-level differences between the preset files on disk and what the source generates."""
    source, outputs = _load(args)
    generated = build.generate(source, outputs, _targets(args))
    names = set(args.names)
    unknown = names - {g.output.name for g in generated}
    if unknown:
        raise SourceError(f"not generated by the source: {', '.join(sorted(unknown))}")
    print_notice(source)
    count = 0
    checked = 0
    for g in generated:
        if names and g.output.name not in names:
            continue
        checked += 1
        path = source.root / g.rel
        if not path.exists():
            print(f"{g.rel}: missing on disk")
            count += 1
            continue
        diffs = build.differences(source, g)
        if diffs:
            print(f"{g.rel}:")
            print_diffs(diffs, "disk", "source", origins=_origins(g), notes=_base_notes(g))
            count += 1
    print(f"{checked} outputs compared, {count} differ")
    return 1 if count else 0


def _calibration_summary(out: Output | None) -> str:
    if out is None or out.kind != "filament":
        return ""
    return ",".join(out.calibration) if out.calibration else "none"


def _unmanaged(source: Source, managed: set[str]) -> list[str]:
    """Preset files in the managed dirs that presetgen neither generates nor generated (Orca base/ excluded)."""
    dirs = [(source.config.prusaslicer_dir / kind, "*.ini") for kind in KINDS]
    if source.config.orca_dir:
        dirs += [(source.config.orca_dir / kind, "*.json") for kind in ORCA_KINDS]
    return sorted(rel for d, pattern in dirs for p in d.glob(pattern)
                  if (rel := p.relative_to(source.root).as_posix()) not in managed)


def cmd_status(args: argparse.Namespace) -> int:
    """Outputs with calibration and on-disk state; preset files presetgen does not manage."""
    source, outputs = _load(args)
    generated = build.generate(source, outputs)
    manifest = build.load_manifest(source.root)
    rows = []
    for g in generated:
        path = source.root / g.rel
        if not path.exists():
            state = "missing"
        elif build.differences(source, g):
            recorded = manifest[g.target].get(g.rel)
            edited = recorded is not None and build.sha256(path.read_bytes()) != recorded
            state = "DRIFT" if edited else "differs"
        else:
            state = "ok"
        o = g.output
        ps = o.ps if isinstance(o, OrcaOutput) else o
        slot = f"{o.printer}/{o.variant}" if o.variant else o.printer
        rows.append((g.target, o.kind, o.name, slot, _calibration_summary(ps), ",".join(ps.vars) if ps else "", state))
    head = ("target", "kind", "name", "slot", "calibrated", "vars", "state")
    widths = [max(len(r[i]) for r in [head, *rows]) for i in range(len(head))]
    for r in [head, *rows]:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
    managed = {g.rel for g in generated} | {rel for files in manifest.values() for rel in files}
    unmanaged = _unmanaged(source, managed)
    print(f"\n{len(rows)} outputs; {sum(r[-1] != 'ok' for r in rows)} not ok")
    print_notice(source)
    if unmanaged:
        print(f"unmanaged preset files ({len(unmanaged)}):")
        for rel in unmanaged:
            print(f"  {rel}")
    return 0


def cmd_explain(args: argparse.Namespace) -> int:
    """For each key (or one key) of a preset: the winning layer and the layers it overrode."""
    source, outputs = _load(args)
    everything: list[Output | OrcaOutput] = [*outputs, *resolve_orca(source, outputs)]
    matches = [o for o in everything if o.name == args.name and (not args.kind or o.kind == args.kind)]
    if not matches:
        close = difflib.get_close_matches(args.name, sorted({o.name for o in everything}), n=3)
        raise SourceError(f"no output named {args.name!r}" + (f"; close: {', '.join(close)}" if close else ""))
    if args.key and not any(args.key in o.values for o in matches):
        raise SourceError(f"{args.key!r} is not a key of {', '.join(o.label for o in matches)}")
    for o in matches:
        if args.key and args.key not in o.values:
            continue
        if isinstance(o, OrcaOutput):
            print(f"{o.label}")
            print(f"  inherits: {o.values['inherits'] or '-'}")
        else:
            what = f"{o.family} / {o.printer} / {o.variant}" if o.family else f"printer / {o.printer} / {o.variant}"
            print(f"{o.kind} {o.name!r}: {o.source_file}: {what}")
            print(f"  base: {o.base or '-'}; like: {' -> '.join(o.like) or '-'}")
        if args.key:
            _explain_key(args.key, o.values[args.key], o.provenance.get(args.key), limit=None)
            continue
        for key in sorted(o.provenance):
            _explain_key(key, o.values[key], o.provenance[key], limit=80)
        if isinstance(o, Output):
            for name in sorted(o.var_provenance):
                _explain_key(f"${{{name}}}", o.vars[name], o.var_provenance[name], limit=80)
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    """Redundant values in the source, how a family's presets differ, and departures from Prusa."""
    source = load_source(Path(args.root) if args.root else find_root(Path.cwd()))
    result = audit.run_audit(source, args.names, args.family, args.kind, [Path(p) for p in args.history])
    for line in audit.format_summary(result) if args.summary else audit.format_audit(result):
        print(line)
    return 0


def _explain_key(key: str, value: codec.Value, prov: list | None, limit: int | None) -> None:
    print(f"  {key} = {show(value, limit)}")
    if not prov:
        print(f"      from {BUILTIN}")
        return
    print(f"      from {prov[-1][0]}")
    for where, v in reversed(prov[:-1]):
        print(f"      over {where}: {show(v, limit)}")


def cmd_import(args: argparse.Namespace) -> int:
    """Print source YAML for one existing preset file, relative to a family/printer/variant."""
    source = load_source(Path(args.root) if args.root else find_root(Path.cwd()))
    print(importer.import_yaml(source, Path(args.file), args.family, args.printer, args.variant, args.base), end="")
    inherits = read_preset(Path(args.file), schema=source.schema).values.get("inherits")
    kind = "printer" if args.family is None else Path(args.file).parent.name
    used = args.base or importer.inherited_base(source, kind, args.family, args.printer, args.variant)
    if inherits and inherits != used:
        print(f"# note: the file inherits {inherits!r}; pass --base to derive from it", file=sys.stderr)
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Check generated presets: PrusaSlicer through its CLI (and a test slice); Orca statically."""
    source, outputs = _load(args)
    targets = _targets(args)
    failed = False
    if "orca" in targets:
        generated = build.generate(source, outputs, ("orca",))
        problems = validate.orca_checks(source, generated)
        for p in problems:
            print(f"{p.rel}: {p.message}")
        print(f"orca static check: {len(generated)} presets, {len(problems)} problems")
        failed = bool(problems)
    if "prusaslicer" not in targets:
        return 1 if failed else 0
    if slicer_cli.prusaslicer_command() is None:
        raise SourceError("PrusaSlicer CLI not found (set PRESETGEN_PRUSASLICER)")
    generated = build.generate(source, outputs, ("prusaslicer",))
    problems = validate.canonical_checks(generated)
    for p in problems:
        print(f"{p.rel}: {p.message}")
    print(f"canonical check: {len(generated)} presets, {len(problems)} problems")
    failed = failed or bool(problems)
    if not args.no_slice:
        validate.WORK.mkdir(parents=True, exist_ok=True)
        datadir = validate.WORK / "datadir"
        validate.prepare_datadir(source, generated, datadir)
        system_printers = dict(s.split("=", 1) for s in args.system_printer)
        for case in validate.slice_cases(source, outputs, system_printers):
            error = validate.run_slice(case, datadir, validate.WORK)
            triple = f"{case.printer_preset!r} + {case.print_preset!r} + {case.filament_preset!r}"
            print(f"slice {case.printer}: {triple}: {'ok' if error is None else 'FAILED'}")
            if error:
                print(f"  {error}")
                failed = True
    return 1 if failed else 0


def cmd_harvest_orca_schema(args: argparse.Namespace) -> int:
    """Regenerate the Orca option table from OrcaSlicer source files (oldest supported version first)."""
    try:
        sources = orca_harvest.parse_sources(args.sources)
    except ValueError as e:
        raise SourceError(str(e)) from None
    h = orca_harvest.harvest_orca(sources)
    for line in h.report:
        print(line)
    for line in h.problems:
        print(f"PROBLEM: {line}", file=sys.stderr)
    out = Path(args.out)
    out.write_text(orca_harvest.to_json_text(h.data))
    print(f"wrote {out} ({len(h.data['options'])} options)")
    return 1 if h.problems else 0


def cmd_harvest_schema(args: argparse.Namespace) -> int:
    """Regenerate the option schema from a PrusaSlicer source checkout and the CLI."""
    h = harvest.harvest(Path(args.source).expanduser(), args.tag)
    for line in h.report:
        print(line)
    for line in h.problems:
        print(f"PROBLEM: {line}", file=sys.stderr)
    out = Path(args.out)
    out.write_text(harvest.to_json_text(h.data))
    print(f"wrote {out} ({len(h.data['options'])} options)")
    return 1 if h.problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="presetgen", description="Compile hand-maintained YAML slicer settings into slicer preset files.")
    parser.add_argument("--root", help="project root holding source/ (default: found from the current directory)")
    sub = parser.add_subparsers(dest="command", required=True)

    target_help = "only this target (default: both)"
    p = sub.add_parser("build", help=cmd_build.__doc__)
    p.add_argument("--out", help="write the tree under this directory instead (no manifest; for staging)")
    p.add_argument("--force", action="store_true", help="overwrite drifted and differing unmanaged files")
    p.add_argument("--target", choices=build.TARGETS, help=target_help)
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("diff", help=cmd_diff.__doc__)
    p.add_argument("names", nargs="*", metavar="NAME", help="preset names (default: all)")
    p.add_argument("--target", choices=build.TARGETS, help=target_help)
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("status", help=cmd_status.__doc__)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("explain", help=cmd_explain.__doc__)
    p.add_argument("name", help="preset name")
    p.add_argument("key", nargs="?", help="one key (default: every key some layer sets)")
    p.add_argument("--kind", choices=sorted(set(KINDS) | set(ORCA_KINDS)),
                   help="when presets of several kinds share the name (Orca: filament/machine/process)")
    p.set_defaults(func=cmd_explain)

    p = sub.add_parser("audit", help=cmd_audit.__doc__)
    p.add_argument("names", nargs="*", metavar="NAME", help="only the blocks of these presets (default: all)")
    p.add_argument("--family", action="append", default=[], metavar="F", help="only this family (repeatable)")
    p.add_argument("--kind", action="append", default=[], choices=KINDS, help="only blocks of this kind (repeatable)")
    p.add_argument("--history", nargs="+", default=[], metavar="PATH",
                   help="older vendor bundles: files, or directories searched for PrusaResearch.ini and "
                        "PrusaResearch/<version>.ini (e.g. prusaslicer_settings/snapshots .cache/prusa-history)")
    p.add_argument("--summary", action="store_true", help="counts per block, worst first")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("import", help=cmd_import.__doc__)
    p.add_argument("file", help="a preset .ini (its directory name gives the kind)")
    p.add_argument("--family", help="family name (filament and print presets)")
    p.add_argument("--printer", required=True, help="printer id")
    p.add_argument("--variant", required=True, help="printer variant (slot)")
    p.add_argument("--base", help="derive from this system preset instead of the inherited base")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("validate", help=cmd_validate.__doc__)
    p.add_argument("--no-slice", action="store_true", help="only the canonical check")
    p.add_argument("--target", choices=build.TARGETS, help=target_help)
    p.add_argument("--system-printer", action="append", default=[], metavar="ID=NAME",
                   help="system printer preset to slice with for a printer that has no printer presets "
                        "(e.g. 'xl=Original Prusa XL - 5T Input Shaper 0.4 nozzle')")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("harvest-schema", help=cmd_harvest_schema.__doc__)
    p.add_argument("--source", required=True, metavar="DIR",
                   help="PrusaSlicer git checkout with tags (read with `git show TAG:path`), "
                        "e.g. a clone of https://github.com/prusa3d/PrusaSlicer")
    p.add_argument("--tag", default=harvest.DEFAULT_TAG, help="git tag matching the installed PrusaSlicer")
    p.add_argument("--out", default=str(SCHEMA_PATH), help="schema file to write")
    p.set_defaults(func=cmd_harvest_schema)

    p = sub.add_parser("harvest-orca-schema", help=cmd_harvest_orca_schema.__doc__)
    p.add_argument("sources", nargs="+", metavar="LABEL=DIR",
                   help="OrcaSlicer source dirs holding PrintConfig.cpp and Preset.cpp (directly or in "
                        "src/libslic3r/), oldest supported version first, e.g. v2.4=~/src/orca-2.4 main=~/src/orca")
    p.add_argument("--out", default=str(ORCA_SCHEMA_PATH), help="table file to write")
    p.set_defaults(func=cmd_harvest_orca_schema)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (SourceError, YamlError, UnknownPresetError, codec.CodecError, IniError, MappingError, OSError) as e:
        print(f"presetgen: error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
