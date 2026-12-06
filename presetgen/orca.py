"""OrcaSlicer target: user presets `<orca dir>/{filament,machine,process}/<Name>.json`.

For a printer with an `orca:` block (see source.py):

- one Orca filament per PrusaSlicer filament output on the printer, same name, a
  root preset (`inherits: ""`). Values, lowest first: the mapped PrusaSlicer values
  (orca_map.yaml), the printer's `orca.filament.values`, then the family `orca`
  blocks along the `like` chain in the order of `values` (family, printer block,
  variant). Native Orca values always beat mapped ones. Plus `compatible_printers`:
  the Orca machine of the output's nozzle slot, or all of them for a slot without one;
- one Orca machine per `orca.machine.variants` entry, sparse over the Orca system
  preset it inherits: the PrusaSlicer printer preset of that variant, mapped for the
  keys the source sets (a PrusaSlicer built-in default does not override the Orca
  parent), then `orca.machine.values`, then the variant's `values`;
- one process preset, written in native Orca keys.

`${var}` in a native string value takes the PrusaSlicer output's vars; a per-nozzle
var gives the value for the slot's nozzle (an error in a slot without one, since Orca
cannot evaluate a PrusaSlicer conditional). A file holds
only the keys generated here (plus `from`, `name`, `version`); Orca fills in the
rest from its defaults or the parent. Differences look at the generated keys only,
so keys Orca adds when it saves a preset are ignored. When `build` rewrites a machine
file it keeps the file's print-host settings (PRINT_HOST_KEYS), so the printer
connection configured in Orca survives; they never come from the source.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from presetgen.orca_map import Mapped, MappingError, map_output
from presetgen.orca_schema import PRINT_HOST_KEYS, OrcaValue, OrcaValueError, encode, loaded_value
from presetgen.presetfile import NOTES_HEADER_MARKER, KeyDiff, strip_notes_header
from presetgen.resolve import BUILTIN, Output, ResolveError, scalar_vars, substitute
from presetgen.source import Layer, Printer, Source, like_chain

# Written into every file; Orca only needs it to parse (PresetCollection::load_presets
# skips a file whose version does not), the value is informational.
ORCA_PRESET_VERSION = "2.4.2.0"
NOTES_KEYS = {"filament": "filament_notes", "machine": "printer_notes", "process": "notes"}


class _Absent:
    """A generated key that the file on disk does not have (Orca then uses its default or the parent's)."""

    def __repr__(self) -> str:
        return "(absent)"

    __str__ = __repr__


ABSENT = _Absent()


@dataclass
class OrcaOutput:
    """One generated Orca preset; values hold every generated key in JSON form."""

    kind: str  # filament / machine / process
    name: str
    printer: str  # printer id
    variant: str | None  # None for the process preset
    source_file: str
    values: dict[str, OrcaValue] = field(default_factory=dict)
    # key -> [(where, value)], lowest first; the last entry wins.
    provenance: dict[str, list[tuple[str, object]]] = field(default_factory=dict)
    origins: dict[str, str] = field(default_factory=dict)  # key -> where in the source to change it
    ps: Output | None = None  # the PrusaSlicer output it is mapped from

    @property
    def label(self) -> str:
        return f"Orca {self.kind} {self.name!r} ({self.source_file})"


def _ps_origin(ps: Output, m: Mapped) -> str:
    """Where a mapped value comes from, e.g. "PrusaSlicer temperature (source/...: PETG.printers.voron)"."""
    if m.var is not None:
        prov = ps.var_provenance.get(m.var)
        return f"{m.origin} ({prov[-1][0]})" if prov else f"{m.origin} (not set)"
    parts = []
    for key in m.sources:
        prov = ps.provenance.get(key)
        parts.append(f"{key} ({prov[-1][0] if prov else BUILTIN})")
    return "PrusaSlicer " + "; ".join(parts)


def _merge(source: Source, out: OrcaOutput, mapped: dict[str, Mapped], layers: list[Layer], vars_: dict) -> None:
    """Mapped values, then native layers in order; templates and types checked on the winners."""
    for key, m in mapped.items():
        out.values[key] = m.value
        origin = _ps_origin(out.ps, m) if out.ps else m.origin
        out.provenance[key] = [(origin, m.value)]
        out.origins[key] = origin
    native: dict[str, tuple[str, object]] = {}
    for layer in layers:
        for key, value in layer.values.items():
            native[key] = (layer.where, value)
            out.provenance.setdefault(key, []).append((layer.where, value))
    for key, (where, value) in native.items():
        value = substitute(value, vars_, f"{where}: {key} (in {out.label})")
        try:
            out.values[key] = encode(source.orca_schema.option(key), value)
        except OrcaValueError as e:
            raise ResolveError(f"{where}: {e} (in {out.label})") from None
        out.origins[key] = f"orca value in {where}"


def _set(out: OrcaOutput, key: str, value: OrcaValue, why: str) -> None:
    out.values[key] = value
    out.provenance[key] = [(why, value)]
    out.origins[key] = why


def _mapped(source: Source, ps: Output, label: str, vars_: dict, only: set[str] | None = None) -> dict[str, Mapped]:
    try:
        return map_output(ps.kind, ps.values, vars_, label, orca=source.orca_schema, only=only)
    except MappingError as e:
        raise ResolveError(str(e)) from None


def _orca_vars(p: Printer, ps: Output, label: str) -> dict:
    """The output's vars with per-nozzle ones resolved for its slot's nozzle. Orca gets
    plain values only: a per-nozzle var in a slot without a nozzle is an error."""
    return scalar_vars(ps.vars, f"{ps.source_file}: {ps.family or 'printer'} / {p.id} / {ps.variant} (in {label})",
                       p.slots[ps.variant].nozzle)


def resolve_machine(source: Source, p: Printer, variant: str, ps_by_key: dict) -> OrcaOutput:
    preset = p.orca.machines[variant]
    ps = ps_by_key.get(("printer", p.id, variant))
    if ps is None:
        raise ResolveError(f"{p.file}: orca.machine.variants.{variant}: there is no PrusaSlicer printer preset "
                           f"for variant {variant} to map from (printer.variants.{variant})")
    out = OrcaOutput("machine", preset.name, p.id, variant, p.file, ps=ps)
    explicit = {key for key, prov in ps.provenance.items() if prov}  # set by a layer (or generated: notes)
    vars_ = _orca_vars(p, ps, out.label)
    _merge(source, out, _mapped(source, ps, out.label, vars_, explicit), [p.orca.machine_layer, preset.layer], vars_)
    _set(out, "inherits", preset.inherits, "`inherits:` of the Orca machine preset")
    return out


def _compatible_machines(p: Printer, variant: str, where: str) -> list[str]:
    if p.slots[variant].nozzle is None:
        return [m.name for m in p.orca.machines.values()]
    if variant not in p.orca.machines:
        raise ResolveError(f"{where}: variant {variant} has no Orca machine preset "
                           f"({p.file}: orca.machine.variants.{variant})")
    return [p.orca.machines[variant].name]


def resolve_filament(source: Source, p: Printer, ps: Output) -> OrcaOutput:
    out = OrcaOutput("filament", ps.name, p.id, ps.variant, ps.source_file, ps=ps)
    layers = [p.orca.filament_layer]
    for fam in like_chain(source.families["filament"], source.families["filament"][ps.family]):
        block = fam.printers.get(p.id)
        variant = block.variants.get(ps.variant) if block else None
        layers += [x.orca for x in (fam, block, variant) if x is not None and x.orca is not None]
    vars_ = _orca_vars(p, ps, out.label)
    _merge(source, out, _mapped(source, ps, out.label, vars_), layers, vars_)
    _set(out, "inherits", "", "Orca filaments are root presets")
    _set(out, "compatible_printers", _compatible_machines(p, ps.variant, out.label),
         f"the Orca machine(s) for variant {ps.variant} in {p.file}")
    return out


def resolve_process(source: Source, p: Printer) -> OrcaOutput:
    preset = p.orca.process
    out = OrcaOutput("process", preset.name, p.id, None, p.file)
    _merge(source, out, {}, [preset.layer], {})
    _set(out, "inherits", preset.inherits, "`inherits:` of the Orca process preset")
    _set(out, "notes", f"{NOTES_HEADER_MARKER} {p.file}: orca process. Edit the source, not this preset.\n",
         "generated header")
    return out


def resolve_orca(source: Source, outputs: list[Output]) -> list[OrcaOutput]:
    """Every Orca output: per printer with an `orca:` block, machines, filaments, then the process."""
    ps_by_key = {(o.kind, o.printer, o.variant): o for o in outputs if o.kind == "printer"}
    result = []
    for p in source.printers.values():
        if p.orca is None:
            continue
        result += [resolve_machine(source, p, vid, ps_by_key) for vid in p.orca.machines]
        result += [resolve_filament(source, p, o) for o in outputs if o.kind == "filament" and o.printer == p.id]
        result.append(resolve_process(source, p))
    seen: dict[tuple[str, str], OrcaOutput] = {}
    for out in result:
        other = seen.setdefault((out.kind, out.name), out)
        if other is not out:
            raise ResolveError(f"two Orca {out.kind} presets named {out.name!r}: {other.label} and {out.label}")
    return result


# --- files -------------------------------------------------------------------------

def target_path(source: Source, out: OrcaOutput) -> Path:
    return source.config.orca_dir / out.kind / f"{out.name}.json"


def render(out: OrcaOutput, keep: dict | None = None) -> str:
    """Sorted keys, tab indent: what Orca 2.4 writes (ConfigBase::save_to_json), so a re-save diffs small.

    `keep`: keys taken over from the file on disk (print-host settings)."""
    doc = {**out.values, **(keep or {}), "from": "User", "name": out.name, "version": ORCA_PRESET_VERSION}
    return json.dumps(dict(sorted(doc.items())), indent="\t", ensure_ascii=False) + "\n"


def read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text())
    except json.JSONDecodeError as e:
        raise ResolveError(f"{path}: not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise ResolveError(f"{path}: not a JSON object")
    return data


def kept_from_disk(out: OrcaOutput, path: Path) -> dict:
    """The print-host settings of an existing machine file, to carry into the rewritten file."""
    if out.kind != "machine" or not path.exists():
        return {}
    disk = read_json(path)
    return {key: disk[key] for key in PRINT_HOST_KEYS if key in disk}


def _comparable(source: Source, out: OrcaOutput, key: str, value: object) -> object:
    if value is ABSENT:
        return ABSENT
    if key == NOTES_KEYS[out.kind]:
        value = [strip_notes_header(v) for v in value] if isinstance(value, list) else strip_notes_header(str(value))
    return loaded_value(source.orca_schema.option(key), value)


def differences(source: Source, out: OrcaOutput, path: Path) -> list[KeyDiff]:
    """Differences over the generated keys only (disk first; ABSENT when the file lacks the key)."""
    disk = read_json(path)
    return [
        KeyDiff(key, disk.get(key, ABSENT), value)
        for key, value in sorted(out.values.items())
        if _comparable(source, out, key, disk.get(key, ABSENT)) != _comparable(source, out, key, value)
    ]
