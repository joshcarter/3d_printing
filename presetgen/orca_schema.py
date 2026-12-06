"""OrcaSlicer option table: type, preset kinds and enum names per key.

The data lives in `schema/orca.json`, written by `presetgen harvest-orca-schema`
(see `orca_harvest.py`). Values are held the way an Orca preset JSON holds them: a
string for a scalar option, a list of strings for a vector option.

Orca deletes a user preset file whose value does not deserialise (the exception
lands in PresetCollection::load_presets, which removes the file), so every value
presetgen writes is checked against its type here first.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from presetgen import codec
from presetgen.schema import VECTOR_TYPES

ORCA_KINDS = ("filament", "machine", "process")
ORCA_SCHEMA_PATH = Path(__file__).parent / "schema" / "orca.json"

OrcaValue = str | list[str]

# Machine keys that connect Orca to the printer (Orca's s_PhysicalPrinter_opts in
# Preset.cpp, less the preset bookkeeping). Never in the source or generated; `build`
# keeps them from the machine file on disk.
PRINT_HOST_KEYS = (
    "bbl_use_printhost", "flashforge_serial_number", "host_type", "print_host", "print_host_webui",
    "printer_agent", "printhost_apikey", "printhost_authorization_type", "printhost_cafile",
    "printhost_password", "printhost_port", "printhost_ssl_ignore_revoke", "printhost_user",
)

_FLOAT = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
_INT = re.compile(r"[+-]?\d+")
_SUPPORTED = {"coFloat", "coInt", "coBool", "coPercent", "coFloatOrPercent", "coString", "coEnum", "coPoint"}


class OrcaValueError(ValueError):
    pass


@dataclass(frozen=True)
class OrcaOption:
    key: str
    type: str  # Orca ConfigOptionType name in the oldest supported version
    nullable: bool
    kinds: tuple[str, ...]
    enum: tuple[str, ...] | None = None

    @property
    def is_vector(self) -> bool:
        return self.type in VECTOR_TYPES

    @property
    def scalar_type(self) -> str:
        return VECTOR_TYPES.get(self.type, self.type)


@dataclass(frozen=True)
class OrcaSchema:
    sources: tuple[str, ...]
    options: dict[str, OrcaOption]

    def has(self, kind: str, key: str) -> bool:
        o = self.options.get(key)
        return o is not None and kind in o.kinds

    def keys(self, kind: str) -> list[str]:
        return sorted(k for k, o in self.options.items() if kind in o.kinds)

    def option(self, key: str) -> OrcaOption:
        return self.options[key]


@cache
def load_orca_schema(path: Path = ORCA_SCHEMA_PATH) -> OrcaSchema:
    data = json.loads(Path(path).read_text())
    options = {
        key: OrcaOption(key, o["type"], o["nullable"], tuple(o["kinds"]), tuple(o["enum"]) if "enum" in o else None)
        for key, o in data["options"].items()
    }
    return OrcaSchema(tuple(data["sources"]), options)


# --- elements --------------------------------------------------------------------

def _check_element(opt: OrcaOption, s: str) -> None:
    t = opt.scalar_type
    if s == "nil" and opt.nullable:
        return
    if t == "coFloat":
        ok = bool(_FLOAT.fullmatch(s))
    elif t == "coInt":
        ok = bool(_INT.fullmatch(s))
    elif t == "coBool":
        ok = s in ("0", "1")
    elif t == "coPercent":
        ok = s.endswith("%") and bool(_FLOAT.fullmatch(s[:-1]))
    elif t == "coFloatOrPercent":
        ok = bool(_FLOAT.fullmatch(s.removesuffix("%")))
    elif t == "coEnum":
        ok = opt.enum is None or s in opt.enum
    elif t == "coPoint":
        ok = len(s.split("x")) == 2 and all(_FLOAT.fullmatch(c.strip()) for c in s.split("x"))
    else:
        ok = True
    if not ok:
        expected = f"one of {', '.join(opt.enum)}" if t == "coEnum" and opt.enum else t
        raise OrcaValueError(f"{opt.key}: {s!r} is not a valid {expected}")


def _encode_element(opt: OrcaOption, v: object) -> str:
    t = opt.scalar_type
    if v is None:
        if not opt.nullable:
            raise OrcaValueError(f"{opt.key}: null is not allowed")
        return "nil"
    if isinstance(v, bool):
        if t != "coBool":
            raise OrcaValueError(f"{opt.key}: {v!r} is a bool but the option is {opt.type}")
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        if t == "coBool" and v in (0, 1):
            return str(int(v))
        s = codec.format_float(float(v))
        return s + "%" if t == "coPercent" else s
    if not isinstance(v, str):
        raise OrcaValueError(f"{opt.key}: unsupported value {v!r}")
    return v


def encode(opt: OrcaOption, value: object) -> OrcaValue:
    """A natural YAML value -> the JSON form (list for vector options), checked against the type."""
    if opt.scalar_type not in _SUPPORTED:
        raise OrcaValueError(f"{opt.key}: option type {opt.type} is not supported")
    if opt.is_vector:
        items = value if isinstance(value, list) else [value]
        out: OrcaValue = [_encode_element(opt, v) for v in items]
    else:
        if isinstance(value, list):
            raise OrcaValueError(f"{opt.key}: a single value is expected, got a list")
        out = _encode_element(opt, value)
    check(opt, out)
    return out


def check(opt: OrcaOption, value: OrcaValue) -> None:
    """The JSON form must have the option's shape and every element must deserialise."""
    if opt.is_vector != isinstance(value, list):
        shape = "a list of strings" if opt.is_vector else "a string"
        raise OrcaValueError(f"{opt.key}: expected {shape} ({opt.type}), got {value!r}")
    items = value if isinstance(value, list) else [value]
    if not all(isinstance(s, str) for s in items):
        raise OrcaValueError(f"{opt.key}: every value must be a string, got {value!r}")
    if opt.type == "coString" and "\\" in value:
        # Orca writes coString raw but reads it through unescape_string_cstyle.
        raise OrcaValueError(f"{opt.key}: a backslash does not survive Orca's load/save cycle")
    for s in items:
        _check_element(opt, s)


# --- comparison --------------------------------------------------------------------

def _canonical_element(opt: OrcaOption, s: str) -> object:
    s = s.strip() if opt.scalar_type != "coString" else s.rstrip()
    try:
        t = opt.scalar_type
        if s == "nil" and opt.nullable:
            return None
        if t in ("coFloat", "coInt"):
            return float(s)
        if t == "coBool":
            return s == "1"
        if t == "coPercent":
            return float(s.removesuffix("%"))
        if t == "coFloatOrPercent":
            return (float(s.removesuffix("%")), s.endswith("%"))
        if t == "coPoint":
            return tuple(float(c) for c in s.split("x"))
    except ValueError:
        return s
    return s


def loaded_value(opt: OrcaOption, value: object) -> object:
    """What Orca holds after reading this JSON value, in a form that compares by meaning.

    Mirrors ConfigBase::load_from_json: a list is joined (with ',', or quoted and ';'
    for strings) and then deserialised like a string. Numbers compare as numbers and
    string elements ignore trailing whitespace.
    """
    if opt.type == "coStrings":
        items = value if isinstance(value, list) else codec.unescape_strings(str(value))
    elif opt.is_vector:
        items = [s.strip() for s in (",".join(value) if isinstance(value, list) else str(value)).split(",")]
        items = [] if items == [""] else items
    else:
        items = [",".join(value) if isinstance(value, list) else str(value)]
    out = [_canonical_element(opt, str(s)) for s in items]
    return out if opt.is_vector else out[0]
