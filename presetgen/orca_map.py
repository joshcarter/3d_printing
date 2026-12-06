"""The PrusaSlicer -> OrcaSlicer mapping (`orca_map.yaml`) and the transforms it names.

`map_output` turns a resolved PrusaSlicer output into Orca values (JSON form), each
with the PrusaSlicer keys or var it comes from, which `diff` prints so a value
changed in Orca can be traced back to the source.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from presetgen.codec import Value
from presetgen.orca_schema import PRINT_HOST_KEYS, OrcaSchema, OrcaValue, OrcaValueError, encode, load_orca_schema
from presetgen.schema import Schema, load_schema
from presetgen.yamlio import load_yaml

MAP_PATH = Path(__file__).parent / "orca_map.yaml"
# PrusaSlicer preset kind -> Orca preset kind
ORCA_KIND = {"filament": "filament", "printer": "machine"}

# How far the recommended nozzle temperature range reaches beyond the set temperatures.
TEMPERATURE_RANGE_MARGIN = 10


# --- transforms ------------------------------------------------------------------

def invert(v: bool) -> bool:
    return not v


def complement_percent(v: str) -> str:
    """PrusaSlicer's shrinkage ("1%": the part comes out 1% small) as Orca's ("99%")."""
    return f"{100 - float(v.removesuffix('%')):g}%"


def range_low(temperature: int, first_layer: int) -> int:
    return min(temperature, first_layer) - TEMPERATURE_RANGE_MARGIN


def range_high(temperature: int, first_layer: int) -> int:
    return max(temperature, first_layer) + TEMPERATURE_RANGE_MARGIN


def overhang_fan_speed(bridge: int, dynamic: bool, band_0: int) -> int:
    """Orca's one bridge/overhang fan speed: the bridge fan, or the fully unsupported
    overhang band if dynamic overhang fan speeds are on and it is higher."""
    return max(bridge, band_0) if dynamic else bridge


def overhang_fan_enabled(bridge: int, dynamic: bool, band_0: int) -> bool:
    return overhang_fan_speed(bridge, dynamic, band_0) > 0


def overhang_fan_threshold(bridge: int, dynamic: bool, band_0: int, band_1: int, band_2: int, band_3: int) -> str:
    """Orca applies the overhang fan to bridges and to perimeters with at most a given
    overlap. Pick the largest PrusaSlicer band (overlap 75%, 50%, 25%) that already runs
    the fan at Orca's overhang speed; otherwise only bridges and nearly floating
    perimeters ("95%"). Orca's threshold counts the unsupported part, so PrusaSlicer's
    band at 75% overlap is Orca's 25%."""
    speed = overhang_fan_speed(bridge, dynamic, band_0)
    if dynamic and speed > 0:
        for band, threshold in ((band_3, "25%"), (band_2, "50%"), (band_1, "75%")):
            if band >= speed:
                return threshold
    return "95%"


TRANSFORMS: dict[str, Callable] = {f.__name__: f for f in (
    invert, complement_percent, range_low, range_high,
    overhang_fan_speed, overhang_fan_enabled, overhang_fan_threshold,
)}


# --- the mapping file ------------------------------------------------------------------

class MappingError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    sources: tuple[str, ...]  # PrusaSlicer keys
    targets: tuple[str, ...]  # Orca keys
    transform: str | None = None
    values: dict | None = None  # enum lookup

    @property
    def origin(self) -> str:
        return "PrusaSlicer " + " + ".join(self.sources)

    def apply(self, ps: dict[str, Value]) -> Value:
        args = [ps[k] for k in self.sources]
        if self.transform:
            return TRANSFORMS[self.transform](*args)
        if self.values is not None:
            return self.values[args[0]]
        return args[0]


@dataclass(frozen=True)
class VarEntry:
    var: str
    target: str
    enable: str | None

    @property
    def origin(self) -> str:
        return f"var {self.var}"


@dataclass(frozen=True)
class Mapping:
    entries: dict[str, list[Entry]]  # PrusaSlicer kind -> entries
    vars: dict[str, list[VarEntry]]

    def targets(self, kind: str) -> set[str]:
        """Every Orca key the mapping writes for a PrusaSlicer kind."""
        out = {t for e in self.entries.get(kind, []) for t in e.targets}
        for v in self.vars.get(kind, []):
            out |= {v.target} | ({v.enable} if v.enable else set())
        return out


def _as_tuple(obj: object, where: str) -> tuple[str, ...]:
    items = obj if isinstance(obj, list) else [obj]
    if not items or not all(isinstance(s, str) for s in items):
        raise MappingError(f"{where}: expected a key or a list of keys, got {obj!r}")
    return tuple(items)


def parse_mapping(data: dict, schema: Schema, orca: OrcaSchema, where: str = str(MAP_PATH)) -> Mapping:
    """Check every entry against both option tables; a key may be written once per kind."""
    entries: dict[str, list[Entry]] = {}
    for kind, items in data.items():
        if kind == "vars":
            continue
        if kind not in ORCA_KIND:
            raise MappingError(f"{where}: unknown section {kind!r}")
        seen: dict[str, str] = {}
        entries[kind] = []
        for item in items:
            w = f"{where}: {kind}: {item}"
            unknown = set(item) - {"from", "to", "transform", "values"}
            if unknown:
                raise MappingError(f"{w}: unknown field(s) {', '.join(sorted(unknown))}")
            e = Entry(_as_tuple(item.get("from"), w), _as_tuple(item.get("to"), w), item.get("transform"),
                      item.get("values"))
            for k in e.sources:
                if not schema.has(kind, k):
                    raise MappingError(f"{w}: {k!r} is not a PrusaSlicer {kind} key")
            for k in e.targets:
                if not orca.has(ORCA_KIND[kind], k):
                    raise MappingError(f"{w}: {k!r} is not an Orca {ORCA_KIND[kind]} key in schema/orca.json")
                if k in seen:
                    raise MappingError(f"{w}: Orca key {k!r} is already written by {seen[k]}")
                if k in PRINT_HOST_KEYS:
                    raise MappingError(f"{w}: {k!r} is a print-host setting; those are never generated")
                seen[k] = e.origin
            if e.transform is not None:
                fn = TRANSFORMS.get(e.transform)
                if fn is None:
                    raise MappingError(f"{w}: unknown transform {e.transform!r} (known: {', '.join(TRANSFORMS)})")
                if len(inspect.signature(fn).parameters) != len(e.sources):
                    raise MappingError(f"{w}: transform {e.transform} takes "
                                       f"{len(inspect.signature(fn).parameters)} values, `from` gives {len(e.sources)}")
            if e.transform and e.values is not None:
                raise MappingError(f"{w}: give `transform` or `values`, not both")
            if len(e.sources) > 1 and not e.transform:
                raise MappingError(f"{w}: several `from` keys need a transform")
            entries[kind].append(e)
    vars_: dict[str, list[VarEntry]] = {}
    for kind, items in (data.get("vars") or {}).items():
        if kind not in ORCA_KIND:
            raise MappingError(f"{where}: vars: unknown section {kind!r}")
        vars_[kind] = []
        for item in items:
            v = VarEntry(item["var"], item["to"], item.get("enable"))
            for k in filter(None, (v.target, v.enable)):
                if not orca.has(ORCA_KIND[kind], k):
                    raise MappingError(f"{where}: vars: {item}: {k!r} is not an Orca {ORCA_KIND[kind]} key")
                if k in {t for e in entries.get(kind, []) for t in e.targets}:
                    raise MappingError(f"{where}: vars: {item}: {k!r} is also mapped from a PrusaSlicer key")
            vars_[kind].append(v)
    return Mapping(entries, vars_)


@cache
def load_mapping() -> Mapping:
    return parse_mapping(load_yaml(MAP_PATH), load_schema(), load_orca_schema())


# --- applying it -------------------------------------------------------------------------

@dataclass(frozen=True)
class Mapped:
    value: OrcaValue
    origin: str  # e.g. "PrusaSlicer temperature", "var pressure_advance"
    sources: tuple[str, ...]  # PrusaSlicer keys (empty for a var)
    var: str | None = None


def map_output(kind: str, values: dict[str, Value], vars_: dict[str, Value], label: str,
               mapping: Mapping | None = None, orca: OrcaSchema | None = None,
               only: set[str] | None = None) -> dict[str, Mapped]:
    """Orca key -> mapped value for one resolved PrusaSlicer preset of `kind`.

    With `only`, an entry is skipped unless at least one of its PrusaSlicer keys is in
    it (a machine maps only what the source sets, see orca.py).
    """
    mapping = mapping or load_mapping()
    orca = orca or load_orca_schema()
    out: dict[str, Mapped] = {}

    def put(key: str, value: Value, origin: str, sources: tuple[str, ...], var: str | None = None) -> None:
        try:
            out[key] = Mapped(encode(orca.option(key), value), origin, sources, var)
        except (OrcaValueError, KeyError, ValueError) as e:
            raise MappingError(f"{label}: {origin} -> {key}: {e}") from None

    for e in mapping.entries.get(kind, []):
        if only is not None and not only.intersection(e.sources):
            continue
        try:
            value = e.apply(values)
        except KeyError as err:
            raise MappingError(f"{label}: {e.origin}: no mapping for value {err}") from None
        for key in e.targets:
            put(key, value, e.origin, e.sources)
    for v in mapping.vars.get(kind, []):
        is_set = v.var in vars_
        put(v.target, vars_[v.var] if is_set else 0, v.origin, (), v.var)
        if v.enable:
            put(v.enable, is_set, v.origin, (), v.var)
    return out
