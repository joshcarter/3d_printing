"""Adopt an existing preset file into the source (`presetgen import`).

Given a preset file and where it goes (family, printer, variant), produce the YAML
for that variant: only the values that differ from what the layers below already
give (`base`, the variant's condition, defaults, printer layers, the family and its
printer block), plus `name:` when the file name is not the default name and
`notes:` when the notes differ from what would be inherited.
"""

from __future__ import annotations

from pathlib import Path

from presetgen.codec import Value
from presetgen.presetfile import RUNTIME_KEYS, effective_config, read_preset, same_value, strip_notes_header
from presetgen.resolve import ResolveError, family_layers, merge, printer_layers, substitute
from presetgen.schema import NOTES_KEY
from presetgen.source import Family, Layer, PrinterBlock, Source, SourceError
from presetgen.yamlio import dump_yaml


def escape_templates(value: Value) -> Value:
    """Make a literal value safe for the source: `${` becomes `$${`."""
    if isinstance(value, list):
        return [escape_templates(v) for v in value]
    return value.replace("${", "$${") if isinstance(value, str) else value


def explicit_values(source: Source, kind: str, file_values: dict[str, Value], below: dict[str, Value]) -> dict:
    """Effective values of the file that differ from `below` (equivalence rules), sorted by key.

    inherits, the notes key and keys PrusaSlicer fills in at run time are left out.
    """
    ef = effective_config(kind, file_values, source.schema)
    eb = effective_config(kind, below, source.schema)
    skip = RUNTIME_KEYS | {"inherits", NOTES_KEY[kind]}
    return {k: escape_templates(ef[k]) for k in sorted(ef)
            if k not in skip and not same_value(kind, k, ef[k], eb[k])}


def _below(source: Source, layers: list[Layer], where: str, nozzle: float | None) -> dict[str, Value]:
    """Merged values of the layers below. A template whose var is only set at the imported
    variant (or not yet at all) is left out, so the file's value is recorded literally."""
    values, vars_, prov, _ = merge(layers)
    system = {layer.where for layer in layers if layer.system}
    below = {}
    for k, v in values.items():
        try:
            below[k] = v if prov[k][-1][0] in system else substitute(v, vars_, f"{where}: {k}", nozzle)
        except ResolveError:
            continue
    return below


def import_variant(source: Source, path: Path, family: str | None, printer: str, variant: str,
                   base: str | None = None) -> dict:
    """The variant definition (name, base, notes, values) for a preset file.

    `family` is None for a printer preset. A family not in the source is treated as a
    new, empty one.
    """
    path = Path(path)
    p = source.printers.get(printer)
    if p is None:
        raise SourceError(f"unknown printer {printer!r} (known: {', '.join(source.printers)})")
    if variant not in p.slots:
        raise SourceError(f"{p.file}: unknown variant {variant!r} (declared: {', '.join(p.slots)})")
    kind = "printer" if family is None else path.parent.name
    if kind not in ("filament", "print", "printer") or (family is None) != (kind == "printer"):
        raise SourceError(f"{path}: a {kind or 'preset'} file; give --family for filament and print presets only")
    pf = read_preset(path, kind, source.schema)

    if kind == "printer":
        layers, base = printer_layers(source, printer, variant, below_variant=True, base=base)
        inherited_notes = p.printer_notes
        default_name = None
    else:
        fam = source.families[kind].get(family) or Family(kind, family, "<new>", None, None, Layer("<new>"), {})
        block = fam.printers.get(printer) or PrinterBlock(None, None, Layer("<new>"), {})
        fam = Family(fam.kind, fam.name, fam.file, fam.like, fam.notes, fam.layer, {**fam.printers, printer: block})
        layers, base = family_layers(source, kind, fam, printer, variant, below_variant=True, base=base)
        inherited_notes = block.notes if block.notes is not None else fam.notes
        default_name = f"{family} @{p.labels[kind]}{p.slots[variant].suffixes[kind]}"
    below = _below(source, layers, str(path), p.slots[variant].nozzle)
    if inherited_notes is None:
        inherited_notes = below.get(NOTES_KEY[kind], "")

    out: dict = {}
    if path.stem != default_name:
        out["name"] = path.stem
    if base and base != inherited_base(source, kind, family, printer, variant):
        out["base"] = base
    notes = strip_notes_header(effective_config(kind, pf.values, source.schema)[NOTES_KEY[kind]])
    if not same_value(kind, NOTES_KEY[kind], notes, inherited_notes):
        out["notes"] = escape_templates(notes)
    out["values"] = explicit_values(source, kind, pf.values, below)
    return out


def inherited_base(source: Source, kind: str, family: str | None, printer: str, variant: str) -> str | None:
    """The base a new variant would get without its own `base:`."""
    if family is None:
        return source.printers[printer].printer_base
    fam = source.families[kind].get(family)
    if fam is None:
        return None
    return family_layers(source, kind, fam, printer, variant, below_variant=True)[1]


def import_yaml(source: Source, path: Path, family: str | None, printer: str, variant: str,
                base: str | None = None) -> str:
    """YAML to paste into the source for one preset file, nested from the family (or `printer:`) down."""
    v = import_variant(source, path, family, printer, variant, base)
    if family is None:
        return dump_yaml({"printer": {"variants": {variant: v}}})
    return dump_yaml({family: {"printers": {printer: {"variants": {variant: v}}}}})
