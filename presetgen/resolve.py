"""Resolve the source into output presets, with per-key provenance.

Layer order for family F on printer P, variant V (lowest first):

1. `base` system preset (most specific of: variant, printer block, then along `like`);
2. the variant's compatible_printers_condition (from the printer file's `variants`);
3. `defaults.yaml` layer for the kind;
4. the printer file's layer for the kind, then its `variants.<V>` sub-layer;
5. for each family along the `like` chain, root first, ending with F: family values,
   then `printers.<P>`, then `printers.<P>.variants.<V>`.

Printer presets: `base`, then `defaults.yaml` printer layer, then the printer file's
`printer` layer, then `printer.variants.<V>`. Vars resolve through the same layers;
`${var}` in string values is substituted afterwards (`$${` is a literal `${`).
A per-nozzle var (filament presets only) gives the value for the slot's nozzle, or,
in a slot without a nozzle, a PrusaSlicer conditional on
nozzle_diameter[filament_extruder_id].
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field

from presetgen import codec
from presetgen.codec import Value
from presetgen.presetfile import NOTES_HEADER_MARKER, RUNTIME_KEYS, effective_config
from presetgen.schema import NOTES_KEY
from presetgen.source import (CALIBRATION_STEPS, FAMILY_DIRS, SOURCE_DIR, Family, Layer, NozzleMap, Source, SourceError,
                              like_chain, scalar_text)
from presetgen.vendor import UnknownPresetError

BUILTIN = "PrusaSlicer built-in default"
# Built-in var: the absolute path of this checkout's source/ directory, for values that
# name a file kept there (a bed model). An output that uses it is right for this machine
# only (build.Generated.local).
SOURCE_DIR_VAR = "source_dir"
CALIBRATION_LABELS = {"temp": "temp", "flow": "flow", "pa": "PA", "max_flow": "max flow", "retraction": "retraction"}


class ResolveError(SourceError):
    pass


@dataclass
class Output:
    """One generated preset, in PrusaSlicer vocabulary."""

    kind: str  # filament / print / printer
    name: str
    family: str | None  # None for printer presets
    printer: str  # printer id
    variant: str
    source_file: str  # e.g. "source/filaments/pla.yaml"
    base: str | None  # system preset name as written in the source
    like: list[str]  # `like` chain, nearest parent first
    values: dict[str, Value]  # effective config: every key of the kind, notes header included
    vars: dict[str, Value]
    calibration: dict[str, datetime.date | bool]
    notes: str  # the notes body below the generated header
    # key or var name -> [(layer, value)], lowest layer first; the last entry wins.
    provenance: dict[str, list[tuple[str, Value]]] = field(default_factory=dict)
    var_provenance: dict[str, list[tuple[str, Value]]] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"{self.kind} {self.name!r} ({self.source_file})"


# --- layers ----------------------------------------------------------------------

def _base(chain: list[Family], printer: str, variant: str, include_own_variant: bool) -> str | None:
    """The most specific `base`: variant, then printer block, then along `like`."""
    for fam in reversed(chain):
        block = fam.printers.get(printer)
        if block:
            v = block.variants.get(variant)
            if v and v.base and (include_own_variant or fam is not chain[-1]):
                return v.base
            if block.base:
                return block.base
    return None


def base_layer(source: Source, kind: str, base: str, where: str) -> Layer:
    """The system preset's values, as a layer (only keys that differ from built-in defaults)."""
    try:
        sp = source.system_presets().resolve(kind, base)
    except UnknownPresetError as e:
        raise ResolveError(f"{where}: base: {e}") from None
    defaults = effective_config(kind, {}, source.schema)
    values = {k: v for k, v in sp.values.items() if v != defaults.get(k) and k not in RUNTIME_KEYS}
    label = f"base {base!r}" + (f" (= {sp.name!r})" if sp.name != base else "") + f", {sp.vendor_id} {sp.bundle_version}"
    return Layer(label, values, system=True)


def family_layers(source: Source, kind: str, family: Family, printer: str, variant: str,
                  below_variant: bool = False, base: str | None = None) -> tuple[list[Layer], str | None]:
    """(layers lowest first, base name) for one output of a family.

    With below_variant=True the family's own `printers.<P>.variants.<V>` layer is left
    out and `base`, if given, replaces the inherited one (what `import` compares a
    preset file against).
    """
    chain = like_chain(source.families[kind], family)
    if not (below_variant and base):
        base = _base(chain, printer, variant, include_own_variant=not below_variant)
    p = source.printers[printer]
    layers = []
    if base:
        layers.append(base_layer(source, kind, base, f"{family.file}: {family.name} / {printer} / {variant}"))
    cond = p.slots[variant].conditions.get(kind)
    if cond is not None:
        layers.append(Layer(f"{p.file}: variants.{variant}.condition", {"compatible_printers_condition": cond}))
    if kind in source.defaults:
        layers.append(source.defaults[kind])
    layers.append(p.layers[kind])
    if variant in p.slot_layers[kind]:
        layers.append(p.slot_layers[kind][variant])
    for fam in chain:
        layers.append(fam.layer)
        block = fam.printers.get(printer)
        if block:
            layers.append(block.layer)
            v = block.variants.get(variant)
            if v and not (below_variant and fam is family):
                layers.append(v.layer)
    return [layer for layer in layers if layer.values or layer.vars], base


def printer_layers(source: Source, printer: str, variant: str,
                   below_variant: bool = False, base: str | None = None) -> tuple[list[Layer], str | None]:
    """(layers lowest first, base name) for a printer preset; below_variant as in family_layers."""
    p = source.printers[printer]
    preset = p.printer_presets.get(variant)
    if not (below_variant and base):
        base = (preset.base if preset and not below_variant else None) or p.printer_base
    layers = []
    if base:
        layers.append(base_layer(source, "printer", base, f"{p.file}: printer / {variant}"))
    if "printer" in source.defaults:
        layers.append(source.defaults["printer"])
    if p.printer_layer:
        layers.append(p.printer_layer)
    if preset and not below_variant:
        layers.append(preset.layer)
    return [layer for layer in layers if layer.values or layer.vars], base


def merge(layers: list[Layer]) -> tuple[dict[str, Value], dict[str, Value], dict, dict]:
    """(values, vars, value provenance, var provenance) of layers applied in order."""
    values, vars_, prov, vprov = {}, {}, {}, {}
    for layer in layers:
        for k, v in layer.values.items():
            values[k] = v
            prov.setdefault(k, []).append((layer.where, v))
        for k, v in layer.vars.items():
            vars_[k] = v
            vprov.setdefault(k, []).append((layer.where, v))
    return values, vars_, prov, vprov


# --- templates and notes -----------------------------------------------------------

_TEMPLATE = re.compile(r"\$\$\{|\$\{([^}]*)\}")
NOZZLE_EXPR = "nozzle_diameter[filament_extruder_id]"

# How substitute() renders a per-nozzle var when the output has no nozzle (an `all` slot):
CONDITIONAL = "conditional"  # a PrusaSlicer {if} over the listed nozzles (filament presets)
TEXT = "text"  # the map as text, e.g. "{0.4: 0.05, 0.6: 0.025}" (notes)
ERROR = "error"  # a build error (Orca, which cannot evaluate PrusaSlicer conditionals)


def nozzle_conditional(m: NozzleMap) -> str:
    """`{if nozzle_diameter[filament_extruder_id]==0.4}0.05{elsif ...}...{else}<default or 0>{endif}`."""
    parts = [f"{{{'if' if i == 0 else 'elsif'} {NOZZLE_EXPR}=={scalar_text(n)}}}{scalar_text(v)}"
             for i, (n, v) in enumerate(m.entries)]
    return "".join(parts) + f"{{else}}{scalar_text(0 if m.default is None else m.default)}{{endif}}"


def var_text(name: str, value: Value | NozzleMap, where: str, nozzle: float | None,
             per_nozzle: str = CONDITIONAL) -> str:
    """A var as substituted into a string, for an output whose slot has `nozzle` (or None)."""
    if not isinstance(value, NozzleMap):
        return scalar_text(value)
    if nozzle is not None:
        v = value.get(nozzle)
        if v is None:
            raise ResolveError(f"{where}: var ${{{name}}} = {value} has no value for the {scalar_text(nozzle)}mm "
                               f"nozzle (add `{scalar_text(nozzle)}: ...` or `default: ...`)")
        return scalar_text(v)
    if per_nozzle == CONDITIONAL:
        return nozzle_conditional(value)
    if per_nozzle == TEXT:
        return str(value)
    raise ResolveError(f"{where}: var ${{{name}}} = {value} is per nozzle, but this output's variant has no "
                       "nozzle; a per-nozzle var needs a variant with `nozzle:` here")


def substitute(value: Value, vars_: dict[str, Value | NozzleMap], where: str, nozzle: float | None = None,
               per_nozzle: str = CONDITIONAL) -> Value:
    """Replace `${name}` in strings (also inside lists); `$${` is a literal `${`.

    A per-nozzle var gives its value for `nozzle`; without one, see `per_nozzle`.
    """
    if isinstance(value, list):
        return [substitute(v, vars_, where, nozzle, per_nozzle) for v in value]
    if not isinstance(value, str) or "${" not in value:
        return value

    def repl(m: re.Match) -> str:
        if m.group(0) == "$${":
            return "${"
        name = m.group(1).strip()
        if name not in vars_:
            raise ResolveError(f"{where}: undefined var ${{{name}}} (defined: {', '.join(sorted(vars_)) or 'none'})")
        return var_text(name, vars_[name], where, nozzle, per_nozzle)

    return _TEMPLATE.sub(repl, value)


def scalar_vars(vars_: dict[str, Value | NozzleMap], where: str, nozzle: float | None) -> dict[str, Value]:
    """Vars with per-nozzle ones resolved to the value for `nozzle` (an error without a nozzle)."""
    out = {}
    for name, value in vars_.items():
        if isinstance(value, NozzleMap):
            var_text(name, value, where, nozzle, ERROR)  # the errors
            value = value.get(nozzle)
        out[name] = value
    return out


def calibration_line(cal: dict[str, datetime.date | bool]) -> str:
    if not cal:
        return "Calibration: none recorded; values are unverified."
    done = [CALIBRATION_LABELS[s] + (f" {cal[s].isoformat()}" if isinstance(cal[s], datetime.date) else "")
            for s in CALIBRATION_STEPS if s in cal]
    todo = [CALIBRATION_LABELS[s] for s in CALIBRATION_STEPS if s not in cal]
    return f"Calibrated: {', '.join(done)}." + (f" Not done: {', '.join(todo)}." if todo else "")


def notes_header(out: Output) -> str:
    """The generated header of the notes field (always starts with NOTES_HEADER_MARKER)."""
    what = f"{out.family} / {out.printer} / {out.variant}" if out.family else f"printer / {out.printer} / {out.variant}"
    lines = [f"{NOTES_HEADER_MARKER} {out.source_file}: {what}. Edit the source, not this preset."]
    if out.kind == "filament":
        lines.append(calibration_line(out.calibration))
    if out.like:
        lines.append(f"Like: {out.like[0]}.")
    if out.base:
        lines.append(f"Base: {out.base}.")
    return "\n".join(lines)


# --- outputs ---------------------------------------------------------------------

def source_dir_text(source: Source) -> str:
    """What `${source_dir}` stands for: the absolute path of this checkout's source/ directory."""
    return (source.root / SOURCE_DIR).as_posix()


def _finish(source: Source, out: Output, layers: list[Layer], notes: str | None) -> Output:
    """Merge layers, substitute templates, check values, add inherits and notes."""
    kind = out.kind
    values, out.vars, out.provenance, out.var_provenance = merge(layers)
    nozzle = source.printers[out.printer].slots[out.variant].nozzle
    if SOURCE_DIR_VAR in out.vars:
        raise ResolveError(f"{out.var_provenance[SOURCE_DIR_VAR][-1][0]}: ${{{SOURCE_DIR_VAR}}} is built in "
                           f"(the absolute path of {SOURCE_DIR}/) and cannot be set (in {out.label})")
    vars_ = {**out.vars, SOURCE_DIR_VAR: source_dir_text(source)}
    system = {layer.where for layer in layers if layer.system}
    for key in list(values):
        winner = out.provenance[key][-1][0]
        if winner not in system:  # system presets are taken as they are
            values[key] = substitute(values[key], vars_, f"{winner}: {key} (in {out.label})", nozzle)
        try:
            values[key] = codec.canonical_value(source.schema.option(key), values[key])
        except codec.CodecError as e:
            raise ResolveError(f"{winner}: {e} (in {out.label})") from None
    if notes is not None:
        out.notes = substitute(notes, vars_, f"{out.source_file}: notes (in {out.label})", nozzle, TEXT)
    else:  # what the base has, if anything
        out.notes = values.get(NOTES_KEY[kind], "")
    values["inherits"] = out.base or ""
    header = notes_header(out)
    values[NOTES_KEY[kind]] = f"{header}\n\n{out.notes}" if out.notes else f"{header}\n"
    out.provenance["inherits"] = [("generated from `base`", values["inherits"])]
    out.provenance[NOTES_KEY[kind]] = [("generated header + `notes`", values[NOTES_KEY[kind]])]
    out.values = effective_config(kind, values, source.schema)
    return out


def resolve_family_output(source: Source, kind: str, family: Family, printer: str, variant: str) -> Output:
    p = source.printers[printer]
    block = family.printers[printer]
    v = block.variants[variant]
    layers, base = family_layers(source, kind, family, printer, variant)
    chain = like_chain(source.families[kind], family)
    name = v.name or f"{family.name} @{p.labels[kind]}{p.slots[variant].suffixes[kind]}"
    out = Output(kind, name, family.name, printer, variant, family.file, base,
                 [f.name for f in reversed(chain[:-1])], {}, {}, dict(v.calibration), "")
    notes = v.notes if v.notes is not None else block.notes if block.notes is not None else family.notes
    return _finish(source, out, layers, notes)


def resolve_printer_output(source: Source, printer: str, variant: str) -> Output:
    p = source.printers[printer]
    preset = p.printer_presets[variant]
    layers, base = printer_layers(source, printer, variant)
    out = Output("printer", preset.name, None, printer, variant, p.file, base, [], {}, {}, {}, "")
    notes = preset.notes if preset.notes is not None else p.printer_notes
    return _finish(source, out, layers, notes)


def resolve_all(source: Source) -> list[Output]:
    """Every output preset: printer presets, then filaments, then prints (each in source order)."""
    outputs = []
    for pid, p in source.printers.items():
        for vid in p.printer_presets:
            outputs.append(resolve_printer_output(source, pid, vid))
    for kind in FAMILY_DIRS:
        for fam in source.families[kind].values():
            for pid, block in fam.printers.items():
                for vid in block.variants:
                    outputs.append(resolve_family_output(source, kind, fam, pid, vid))
    seen: dict[tuple[str, str], Output] = {}
    for out in outputs:
        other = seen.setdefault((out.kind, out.name), out)
        if other is not out:
            raise ResolveError(f"two {out.kind} presets named {out.name!r}: "
                               f"{other.source_file} ({other.family or 'printer'} / {other.printer} / {other.variant}) "
                               f"and {out.source_file} ({out.family or 'printer'} / {out.printer} / {out.variant})")
    return outputs
