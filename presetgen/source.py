"""Load and validate the hand-maintained YAML under `source/`.

    source/presetgen.yaml        targets and paths
    source/defaults.yaml         optional layers under every preset of a kind
    source/printers/<id>.yaml    printers: variants (slots), per-kind layers, printer presets
    source/filaments/*.yaml      filament families
    source/prints/*.yaml         print families

A printer file may carry an `orca:` block (OrcaSlicer machine, filament and process
presets) and a filament family `orca: {values: ...}` blocks of native Orca keys;
those are checked against schema/orca.json.

Everything is checked here (fields, references, keys against the schema, values
against their types) so that errors name the file, the family and the key. Values
that contain a `${var}` template are type-checked after resolution instead.
"""

from __future__ import annotations

import datetime
import difflib
from dataclasses import dataclass, field
from pathlib import Path

from presetgen import codec
from presetgen.codec import Value
from presetgen.orca_schema import PRINT_HOST_KEYS, OrcaSchema, OrcaValueError, encode, load_orca_schema
from presetgen.presetfile import RUNTIME_KEYS
from presetgen.schema import NOTES_KEY, Schema, load_schema
from presetgen.vendor import SystemPresets, system_presets
from presetgen.yamlio import load_yaml

SOURCE_DIR = "source"
FAMILY_DIRS = {"filament": "filaments", "print": "prints"}
CALIBRATION_STEPS = ("temp", "flow", "pa", "max_flow", "retraction")


class SourceError(ValueError):
    pass


def scalar_text(v: Value) -> str:
    """A scalar var as it is substituted: bools as 1/0, whole floats without `.0`."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


@dataclass(frozen=True)
class NozzleMap:
    """A var whose value depends on the nozzle diameter, e.g. `{0.4: 0.05, 0.6: 0.025}`.

    `entries` are (nozzle, value) in ascending nozzle order; `default` (or None) is
    used for a nozzle that has no entry.
    """

    entries: tuple[tuple[float, Value], ...]
    default: Value | None = None

    def get(self, nozzle: float) -> Value | None:
        """The value for a nozzle: its entry, else the default, else None."""
        for n, v in self.entries:
            if abs(n - nozzle) < 1e-9:
                return v
        return self.default

    def __str__(self) -> str:
        items = [f"{scalar_text(n)}: {scalar_text(v)}" for n, v in self.entries]
        if self.default is not None:
            items.append(f"default: {scalar_text(self.default)}")
        return "{" + ", ".join(items) + "}"


def _scalar_var(value: object) -> bool:
    return isinstance(value, (str, int, float, bool)) and not isinstance(value, datetime.date)


def nozzle_map(obj: dict, where: str) -> NozzleMap:
    """A per-nozzle var: nozzle diameters (numbers > 0) and optionally `default` to values."""
    entries, default = [], None
    for key, value in obj.items():
        if not _scalar_var(value):
            raise SourceError(f"{where}: {key}: a value must be a string, number or bool, got {value!r}")
        if key == "default":
            default = value
        elif isinstance(key, str):
            try:
                float(key)
            except ValueError:
                raise SourceError(f"{where}: {key!r}: expected a nozzle diameter (a number) or `default`") from None
            raise SourceError(f"{where}: {key!r}: write the nozzle diameter as a number, without quotes")
        elif isinstance(key, bool) or not isinstance(key, (int, float)) or key <= 0:
            raise SourceError(f"{where}: {key!r}: expected a nozzle diameter (a number > 0) or `default`")
        else:
            entries.append((float(key), value))
    if not entries:
        raise SourceError(f"{where}: lists no nozzle diameter; use a plain value for every nozzle")
    return NozzleMap(tuple(sorted(entries)), default)


@dataclass
class Layer:
    """Values and vars set at one place in the source."""

    where: str  # e.g. "source/filaments/pla.yaml: PLA.printers.voron"
    values: dict[str, Value] = field(default_factory=dict)
    vars: dict[str, Value] = field(default_factory=dict)
    system: bool = False  # a vendor system preset (`base`), not hand-written source


@dataclass
class Slot:
    """A printer variant: a nozzle/compatibility slot presets can target."""

    id: str
    nozzle: float | None
    suffixes: dict[str, str]  # kind (filament/print) -> name suffix
    conditions: dict[str, str | None]  # kind (filament/print) -> compatible_printers_condition


@dataclass
class PrinterPreset:
    """A printer preset to generate (one per declared printer variant)."""

    variant: str
    name: str
    base: str | None
    notes: str | None
    layer: Layer


@dataclass
class OrcaPreset:
    """An Orca machine or process preset (one of each per nozzle variant with Orca output)."""

    variant: str
    name: str
    inherits: str  # Orca system preset
    layer: Layer  # native Orca values


@dataclass
class OrcaPrinter:
    """A printer file's `orca:` block: OrcaSlicer output for this printer."""

    machine_layer: Layer  # under every Orca machine preset
    machines: dict[str, OrcaPreset]  # variant -> machine preset
    filament_layer: Layer  # under every Orca filament preset
    process_layer: Layer  # under every Orca process preset
    processes: dict[str, OrcaPreset]  # variant -> process preset (the same variants as machines)


@dataclass
class Printer:
    id: str
    file: str
    labels: dict[str, str]  # kind -> label used in default names
    slots: dict[str, Slot]
    layers: dict[str, Layer]  # kind -> layer under every preset of that kind on this printer
    slot_layers: dict[str, dict[str, Layer]]  # kind -> variant -> sub-layer
    printer_layer: Layer | None  # shared by this printer's printer presets
    printer_base: str | None
    printer_notes: str | None
    printer_presets: dict[str, PrinterPreset]
    orca: OrcaPrinter | None = None


@dataclass
class VariantDef:
    name: str | None
    base: str | None
    notes: str | None
    calibration: dict[str, datetime.date | bool]
    layer: Layer
    orca: Layer | None = None  # native Orca values (`orca: {values: ...}`)


@dataclass
class PrinterBlock:
    base: str | None
    notes: str | None
    layer: Layer
    variants: dict[str, VariantDef]
    orca: Layer | None = None


@dataclass
class Family:
    kind: str
    name: str
    file: str
    like: str | None
    notes: str | None
    layer: Layer
    printers: dict[str, PrinterBlock]  # empty for an abstract family
    orca: Layer | None = None


@dataclass
class Config:
    prusaslicer_dir: Path
    vendor_bundles: list[Path]
    orca_dir: Path | None


@dataclass
class Source:
    root: Path  # project root; `source/` lives here and target paths are relative to it
    config: Config
    defaults: dict[str, Layer]  # kind -> layer
    printers: dict[str, Printer]
    families: dict[str, dict[str, Family]]  # kind -> family name -> family
    schema: Schema
    orca_schema: OrcaSchema

    def system_presets(self) -> SystemPresets:
        return system_presets(tuple(p.resolve() for p in self.config.vendor_bundles))


# --- field helpers ---------------------------------------------------------------

def _mapping(obj: object, where: str, allowed: tuple[str, ...] = (), required: tuple[str, ...] = ()) -> dict:
    if obj is None:
        obj = {}
    if not isinstance(obj, dict):
        raise SourceError(f"{where}: expected a mapping, got {type(obj).__name__}")
    for k in obj:
        if not isinstance(k, str):
            raise SourceError(f"{where}: key {k!r} must be a string (quote it, e.g. \"0.4\")")
        if allowed and k not in allowed:
            raise SourceError(f"{where}: unknown field {k!r} (expected one of: {', '.join(allowed)})")
    for k in required:
        if k not in obj:
            raise SourceError(f"{where}: missing field {k!r}")
    return obj


def _str(obj: object, where: str, optional: bool = True) -> str | None:
    if obj is None and optional:
        return None
    if not isinstance(obj, str):
        raise SourceError(f"{where}: expected a string, got {obj!r}")
    return obj


def has_template(value: Value) -> bool:
    if isinstance(value, list):
        return any(has_template(v) for v in value)
    return isinstance(value, str) and "${" in value


def check_value(schema: Schema, kind: str, key: str, value: Value, where: str) -> None:
    """A key must be a preset key of the kind, managed by presetgen, and its value must parse."""
    if not schema.has(kind, key):
        close = difflib.get_close_matches(key, schema.keys(kind), n=1)
        hint = f"; did you mean {close[0]!r}?" if close else ""
        raise SourceError(f"{where}: {key!r} is not a {kind} preset key{hint}")
    if key == "inherits":
        raise SourceError(f"{where}: set `base:` instead of {key!r}")
    if key == NOTES_KEY[kind]:
        raise SourceError(f"{where}: set `notes:` instead of {key!r}")
    if key in RUNTIME_KEYS:
        raise SourceError(f"{where}: {key!r} is filled in by PrusaSlicer at run time; remove it")
    if has_template(value):
        return
    if isinstance(value, (datetime.date, dict)):
        raise SourceError(f"{where}: {key}: unsupported value {value!r}")
    try:
        codec.canonical_value(schema.option(key), value)
    except codec.CodecError as e:
        raise SourceError(f"{where}: {e}") from None


def _layer(obj: dict, where: str, kind: str, schema: Schema) -> Layer:
    values = _mapping(obj.get("values"), f"{where}.values")
    for key, value in values.items():
        check_value(schema, kind, key, value, f"{where}.values")
    vars_ = dict(_mapping(obj.get("vars"), f"{where}.vars"))
    for name, value in vars_.items():
        if isinstance(value, dict):
            if kind != "filament":
                raise SourceError(f"{where}.vars: {name}: a per-nozzle var works in filament presets only "
                                  "(it is rendered with nozzle_diameter[filament_extruder_id])")
            vars_[name] = nozzle_map(value, f"{where}.vars.{name}")
        elif not _scalar_var(value):
            raise SourceError(f"{where}.vars: {name}: a var must be a string, number, bool, "
                              "or a mapping of nozzle diameter to value")
    return Layer(where, dict(values), vars_)


# Orca keys presetgen writes itself, per Orca kind, and what to use instead.
ORCA_GENERATED = {
    "filament": {"inherits": "Orca filaments are root presets",
                 "compatible_printers": "it lists the printer's Orca machines", "filament_notes": "set `notes:`"},
    "machine": {"inherits": "set `inherits:`", "printer_notes": "set the printer preset's `notes:`"},
    "process": {"inherits": "set `inherits:`", "notes": "it holds the generated header",
                "compatible_printers": "it lists the printer's Orca machines"},
}


def check_orca_value(orca: OrcaSchema, kind: str, key: str, value: Value, where: str) -> None:
    """A native Orca key must be in schema/orca.json for the Orca kind; its value must encode."""
    if not orca.has(kind, key):
        close = difflib.get_close_matches(key, orca.keys(kind), n=1)
        hint = f"; did you mean {close[0]!r}?" if close else ""
        raise SourceError(f"{where}: {key!r} is not an Orca {kind} key (presetgen/schema/orca.json){hint}")
    if key in ORCA_GENERATED[kind]:
        raise SourceError(f"{where}: {key!r} is written by presetgen ({ORCA_GENERATED[kind][key]})")
    if key in PRINT_HOST_KEYS:
        raise SourceError(f"{where}: {key!r} is a print-host setting: set it in Orca, `build` keeps it")
    if has_template(value):
        return
    try:
        encode(orca.option(key), value)
    except OrcaValueError as e:
        raise SourceError(f"{where}: {e}") from None


def _orca_layer(obj: object, where: str, kind: str, orca: OrcaSchema) -> Layer:
    """An `{values: ...}` block of native Orca keys, each checked."""
    obj = _mapping(obj, where, ("values",))
    values = _mapping(obj.get("values"), f"{where}.values")
    for key, value in values.items():
        check_orca_value(orca, kind, key, value, f"{where}.values")
    return Layer(where, dict(values))


def _orca_family_layer(obj: dict, where: str, kind: str, orca: OrcaSchema) -> Layer | None:
    """The optional `orca: {values: ...}` next to a filament family's `values`."""
    if "orca" not in obj:
        return None
    if kind != "filament":
        raise SourceError(f"{where}.orca: Orca output covers filament families only")
    return _orca_layer(obj["orca"], f"{where}.orca", "filament", orca)


def _orca_preset(obj: object, where: str, variant: str, orca: OrcaSchema, kind: str) -> OrcaPreset:
    obj = _mapping(obj, where, ("name", "inherits", "values"), ("name", "inherits"))
    return OrcaPreset(variant, _str(obj["name"], f"{where}.name", optional=False),
                      _str(obj["inherits"], f"{where}.inherits", optional=False),
                      _orca_layer({"values": obj.get("values")}, where, kind, orca))


def load_orca_printer(obj: object, where: str, slots: dict[str, Slot], orca: OrcaSchema) -> OrcaPrinter:
    """A printer file's `orca:` block: machine presets, the filament layer, process presets.

    `machine` and `process` have the same shape, `{values, variants: {<nozzle variant>:
    {name, inherits, values}}}`, and name the same variants: each machine gets the process
    of its nozzle."""
    obj = _mapping(obj, where, ("machine", "filament", "process"), ("machine", "process"))
    presets: dict[str, tuple[Layer, dict[str, OrcaPreset]]] = {}
    for kind in ("machine", "process"):
        w = f"{where}.{kind}"
        block = _mapping(obj[kind], w, ("values", "variants"), ("variants",))
        variants = {}
        for vid, sub in _mapping(block["variants"], f"{w}.variants").items():
            sw = f"{w}.variants.{vid}"
            if vid not in slots or slots[vid].nozzle is None:
                raise SourceError(f"{sw}: not a nozzle variant of this printer (declared: "
                                  f"{', '.join(v for v, s in slots.items() if s.nozzle is not None)})")
            variants[vid] = _orca_preset(sub, sw, vid, orca, kind)
        presets[kind] = (_orca_layer({"values": block.get("values")}, w, kind, orca), variants)
    if set(presets["process"][1]) != set(presets["machine"][1]):
        raise SourceError(f"{where}.process.variants: must name the same variants as machine.variants "
                          f"({', '.join(presets['machine'][1])}), one process per machine")
    return OrcaPrinter(
        *presets["machine"],
        _orca_layer(obj.get("filament"), f"{where}.filament", "filament", orca),
        *presets["process"],
    )


def _calibration(obj: object, where: str) -> dict[str, datetime.date | bool]:
    cal = _mapping(obj, where, CALIBRATION_STEPS)
    for step, value in cal.items():
        if not (isinstance(value, datetime.date) or value is True):
            raise SourceError(f"{where}: {step}: expected a date (YYYY-MM-DD) or true, got {value!r}")
    return dict(cal)


# --- files ------------------------------------------------------------------------

def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def load_config(root: Path) -> Config:
    path = root / SOURCE_DIR / "presetgen.yaml"
    where = _rel(root, path)
    data = _mapping(load_yaml(path), where, ("prusaslicer", "orca"), ("prusaslicer",))
    ps = _mapping(data["prusaslicer"], f"{where}: prusaslicer", ("dir", "vendor_bundles"), ("dir",))
    ps_dir = root / _str(ps["dir"], f"{where}: prusaslicer.dir", optional=False)
    bundles = ps.get("vendor_bundles") or []
    if not isinstance(bundles, list):
        raise SourceError(f"{where}: prusaslicer.vendor_bundles must be a list")
    orca = _mapping(data.get("orca"), f"{where}: orca", ("dir",))
    orca_dir = _str(orca.get("dir"), f"{where}: orca.dir")
    return Config(
        ps_dir,
        [ps_dir / _str(b, f"{where}: prusaslicer.vendor_bundles", optional=False) for b in bundles],
        root / orca_dir if orca_dir else None,
    )


def load_defaults(root: Path, schema: Schema) -> dict[str, Layer]:
    path = root / SOURCE_DIR / "defaults.yaml"
    if not path.exists():
        return {}
    where = _rel(root, path)
    data = _mapping(load_yaml(path), where, ("filament", "print", "printer"))
    return {
        kind: _layer(_mapping(obj, f"{where}: {kind}", ("values", "vars")), f"{where}: {kind}", kind, schema)
        for kind, obj in data.items()
    }


def _per_kind(obj: object, where: str) -> dict[str, object]:
    """A value given once for filament and print presets, or as {filament: ..., print: ...}."""
    if isinstance(obj, dict):
        _mapping(obj, where, tuple(FAMILY_DIRS))
        return {kind: obj.get(kind) for kind in FAMILY_DIRS}
    return {kind: obj for kind in FAMILY_DIRS}


def load_printer(root: Path, path: Path, schema: Schema, orca: OrcaSchema) -> Printer:
    file = _rel(root, path)
    data = _mapping(load_yaml(path), file, ("id", "label", "variants", "filament", "print", "printer", "orca"),
                    ("id", "label", "variants"))
    pid = _str(data["id"], f"{file}: id", optional=False)
    if pid != path.stem:
        raise SourceError(f"{file}: id {pid!r} must match the file name {path.stem!r}")
    labels = {k: _str(v, f"{file}: label.{k}", optional=False) for k, v in _per_kind(data["label"], f"{file}: label").items()}

    slots = {}
    for vid, obj in _mapping(data["variants"], f"{file}: variants").items():
        w = f"{file}: variants.{vid}"
        v = _mapping(obj, w, ("nozzle", "suffix", "condition"))
        nozzle = v.get("nozzle")
        if nozzle is not None and (isinstance(nozzle, bool) or not isinstance(nozzle, (int, float))):
            raise SourceError(f"{w}: nozzle must be a number")
        conditions = {k: _str(c, f"{w}: condition") for k, c in _per_kind(v.get("condition"), f"{w}: condition").items()}
        suffixes = {k: _str(x, f"{w}: suffix.{k}", optional=False)
                    for k, x in _per_kind(v.get("suffix", ""), f"{w}: suffix").items()}
        slots[vid] = Slot(vid, nozzle, suffixes, conditions)

    layers, slot_layers = {}, {}
    for kind in FAMILY_DIRS:
        w = f"{file}: {kind}"
        obj = _mapping(data.get(kind), w, ("values", "vars", "variants"))
        layers[kind] = _layer(obj, w, kind, schema)
        slot_layers[kind] = {}
        for vid, sub in _mapping(obj.get("variants"), f"{w}.variants").items():
            sw = f"{w}.variants.{vid}"
            if vid not in slots:
                raise SourceError(f"{sw}: unknown variant (declared: {', '.join(slots)})")
            slot_layers[kind][vid] = _layer(_mapping(sub, sw, ("values", "vars")), sw, kind, schema)

    printer_layer, printer_base, printer_notes, presets = None, None, None, {}
    if "printer" in data:
        w = f"{file}: printer"
        obj = _mapping(data["printer"], w, ("base", "notes", "values", "vars", "variants"), ("variants",))
        printer_layer = _layer(obj, w, "printer", schema)
        printer_base = _str(obj.get("base"), f"{w}.base")
        printer_notes = _str(obj.get("notes"), f"{w}.notes")
        for vid, sub in _mapping(obj["variants"], f"{w}.variants").items():
            sw = f"{w}.variants.{vid}"
            if vid not in slots:
                raise SourceError(f"{sw}: unknown variant (declared: {', '.join(slots)})")
            sub = _mapping(sub, sw, ("name", "base", "notes", "values", "vars"), ("name",))
            presets[vid] = PrinterPreset(
                vid, _str(sub["name"], f"{sw}.name", optional=False), _str(sub.get("base"), f"{sw}.base"),
                _str(sub.get("notes"), f"{sw}.notes"), _layer(sub, sw, "printer", schema),
            )
    orca_printer = load_orca_printer(data["orca"], f"{file}: orca", slots, orca) if "orca" in data else None
    return Printer(pid, file, labels, slots, layers, slot_layers, printer_layer, printer_base, printer_notes, presets,
                   orca_printer)


def load_families(root: Path, path: Path, kind: str, schema: Schema, printers: dict[str, Printer],
                  orca: OrcaSchema) -> list[Family]:
    file = _rel(root, path)
    out = []
    for name, obj in _mapping(load_yaml(path), file).items():
        w = f"{file}: {name}"
        obj = _mapping(obj, w, ("like", "notes", "vars", "values", "orca", "printers"))
        blocks = {}
        for pid, pobj in _mapping(obj.get("printers"), f"{w}.printers").items():
            pw = f"{w}.printers.{pid}"
            if pid not in printers:
                raise SourceError(f"{pw}: unknown printer (known: {', '.join(printers)})")
            pobj = _mapping(pobj, pw, ("base", "notes", "vars", "values", "orca", "variants"))
            variants = {}
            for vid, vobj in _mapping(pobj.get("variants"), f"{pw}.variants").items():
                vw = f"{pw}.variants.{vid}"
                if vid not in printers[pid].slots:
                    raise SourceError(f"{vw}: unknown variant (declared in {printers[pid].file}: "
                                      f"{', '.join(printers[pid].slots)})")
                vobj = _mapping(vobj, vw, ("name", "base", "notes", "calibration", "vars", "values", "orca"))
                if "calibration" in vobj and kind != "filament":
                    raise SourceError(f"{vw}: calibration is recorded on filament presets only")
                variants[vid] = VariantDef(
                    _str(vobj.get("name"), f"{vw}.name"), _str(vobj.get("base"), f"{vw}.base"),
                    _str(vobj.get("notes"), f"{vw}.notes"), _calibration(vobj.get("calibration"), f"{vw}.calibration"),
                    _layer(vobj, vw, kind, schema), _orca_family_layer(vobj, vw, kind, orca),
                )
            if not variants:
                raise SourceError(f"{pw}: no variants (declare at least one, e.g. `all: {{}}`)")
            blocks[pid] = PrinterBlock(_str(pobj.get("base"), f"{pw}.base"), _str(pobj.get("notes"), f"{pw}.notes"),
                                       _layer(pobj, pw, kind, schema), variants,
                                       _orca_family_layer(pobj, pw, kind, orca))
        out.append(Family(kind, str(name), file, _str(obj.get("like"), f"{w}.like"), _str(obj.get("notes"), f"{w}.notes"),
                          _layer(obj, w, kind, schema), blocks, _orca_family_layer(obj, w, kind, orca)))
    return out


def load_source(root: Path, schema: Schema | None = None, orca: OrcaSchema | None = None) -> Source:
    """Load and check everything under `<root>/source/`."""
    root = Path(root).resolve()
    schema = schema or load_schema()
    orca = orca or load_orca_schema()
    config = load_config(root)
    defaults = load_defaults(root, schema)
    printers = {}
    for path in sorted((root / SOURCE_DIR / "printers").glob("*.yaml")):
        p = load_printer(root, path, schema, orca)
        if p.orca and config.orca_dir is None:
            raise SourceError(f"{p.file}: has an `orca:` block but {SOURCE_DIR}/presetgen.yaml sets no orca.dir")
        printers[p.id] = p

    families: dict[str, dict[str, Family]] = {kind: {} for kind in FAMILY_DIRS}
    for kind, sub in FAMILY_DIRS.items():
        for path in sorted((root / SOURCE_DIR / sub).glob("*.yaml")):
            for fam in load_families(root, path, kind, schema, printers, orca):
                if fam.name in families[kind]:
                    raise SourceError(f"{fam.file}: {kind} family {fam.name!r} is also defined in "
                                      f"{families[kind][fam.name].file}")
                families[kind][fam.name] = fam
    for kind, fams in families.items():
        for fam in fams.values():
            like_chain(fams, fam)  # unknown parents and cycles are load errors
    return Source(root, config, defaults, printers, families, schema, orca)


def like_chain(families: dict[str, Family], family: Family) -> list[Family]:
    """The family and its `like` ancestors, root first, ending with the family itself."""
    chain = [family]
    while chain[-1].like is not None:
        parent = families.get(chain[-1].like)
        if parent is None:
            raise SourceError(f"{chain[-1].file}: {chain[-1].name}: like: unknown {family.kind} family "
                              f"{chain[-1].like!r}")
        if parent in chain:
            raise SourceError(f"{family.file}: {family.name}: cyclic like: "
                              f"{' -> '.join(f.name for f in chain + [parent])}")
        chain.append(parent)
    return chain[::-1]
