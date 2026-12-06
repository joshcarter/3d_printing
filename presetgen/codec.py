"""Convert option values between PrusaSlicer's INI strings and natural Python values.

Value model (also what YAML holds):

- numbers: int/float (an integral float parses to int, so `1` not `1.0`)
- bools: True/False
- percents: "15%" strings; float-or-percent: a number or a "15%" string
- strings and enums: str (gcode keeps real newlines)
- points: "0x0" strings
- nil (nullable options): None
- vectors: the element value when there is exactly one element, else a list

Serialisation reproduces libslic3r/Config.{hpp,cpp} of PrusaSlicer 2.9 byte for byte:
numbers go through C++ `ostream << double` (printf "%g"), coString is C-style
escaped and unquoted, coStrings elements are quoted only when they need it.
"""

from __future__ import annotations

import math
import re

from presetgen.schema import OptionDef

Value = None | bool | int | float | str | list

_FLOAT_RE = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
_INT_RE = re.compile(r"[+-]?\d+")


class CodecError(ValueError):
    """A value that does not parse or serialise for its option type."""


# --- numbers -----------------------------------------------------------------

def format_float(v: float) -> str:
    """Format like C++ `std::ostream << double` with default flags (precision 6, %g)."""
    if not math.isfinite(v):
        raise CodecError(f"cannot serialise non-finite number {v!r}")
    return "%g" % v


def _number(v: float) -> int | float:
    """Prefer int for integral values so YAML shows `1`, not `1.0`."""
    return int(v) if v.is_integer() and abs(v) < 1e15 else v


def _parse_float(s: str) -> int | float:
    if not _FLOAT_RE.fullmatch(s):
        raise CodecError(f"not a number: {s!r}")
    return _number(float(s))


def _as_number(v: Value) -> float:
    """A number from a natural value; numeric strings are accepted, bools are not."""
    if isinstance(v, str):
        return float(_parse_float(v.strip()))
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise CodecError(f"expected a number, got {v!r}")
    return float(v)


# --- C-style string escaping (Config.cpp) --------------------------------------

def escape_string(s: str) -> str:
    """escape_string_cstyle: escape backslash, CR and LF; never quote."""
    return s.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def unescape_string(s: str) -> str:
    """unescape_string_cstyle: `\\r` and `\\n` become CR/LF, `\\x` becomes x."""
    out = []
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 1
            if i == len(s):
                raise CodecError(f"dangling backslash in {s!r}")
            c = {"r": "\r", "n": "\n"}.get(s[i], s[i])
        out.append(c)
        i += 1
    return "".join(out)


def escape_strings(items: list[str]) -> str:
    """escape_strings_cstyle: join with ';', quoting elements that need it."""
    parts = []
    for s in items:
        quote = (len(items) == 1 and s == "") or any(c in s for c in ' ;\t\\"\r\n')
        if quote:
            s = s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n")
            s = f'"{s}"'
        parts.append(s)
    return ";".join(parts)


def unescape_strings(s: str) -> list[str]:
    """unescape_strings_cstyle, including its handling of whitespace and a trailing ';'."""
    out: list[str] = []
    if s == "":
        return out
    i, n = 0, len(s)
    while True:
        while s[i] in " \t":
            i += 1
            if i == n:
                return out
        buf = []
        if s[i] == '"':
            i += 1
            while i < n and s[i] != '"':
                c = s[i]
                if c == "\\":
                    i += 1
                    if i == n:
                        raise CodecError(f"dangling backslash in {s!r}")
                    c = {"r": "\r", "n": "\n"}.get(s[i], s[i])
                buf.append(c)
                i += 1
            if i == n:
                raise CodecError(f"unterminated quote in {s!r}")
            i += 1
        else:
            while i < n and s[i] != ";":
                buf.append(s[i])
                i += 1
        out.append("".join(buf))
        if i == n:
            return out
        while s[i] in " \t":
            i += 1
            if i == n:
                return out
        if s[i] != ";":
            raise CodecError(f"expected ';' at offset {i} in {s!r}")
        i += 1
        if i == n:
            out.append("")
            return out


# --- elements ------------------------------------------------------------------

def _check_enum(opt: OptionDef, name: str) -> str:
    if opt.enum is not None and name not in opt.enum:
        raise CodecError(f"{name!r} is not one of {', '.join(opt.enum)}")
    return name


def _parse_element(opt: OptionDef, s: str) -> Value:
    t = opt.scalar_type
    if t == "coFloat":
        return _parse_float(s)
    if t == "coInt":
        if not _INT_RE.fullmatch(s):
            raise CodecError(f"not an integer: {s!r}")
        return int(s)
    if t == "coBool":
        if s not in ("0", "1"):
            raise CodecError(f"not a bool (0/1): {s!r}")
        return s == "1"
    if t == "coPercent":
        return format_float(_parse_float(s.removesuffix("%"))) + "%"
    if t == "coFloatOrPercent":
        if s.endswith("%"):
            return format_float(_parse_float(s[:-1])) + "%"
        return _parse_float(s)
    if t == "coPoint":
        xy = s.split("x")
        if len(xy) != 2:
            raise CodecError(f"not a point (AxB): {s!r}")
        return "x".join(format_float(_parse_float(c.strip())) for c in xy)
    if t == "coEnum":
        return _check_enum(opt, s)
    raise CodecError(f"unsupported option type {t}")


def _serialise_element(opt: OptionDef, v: Value) -> str:
    t = opt.scalar_type
    if t == "coFloat":
        return format_float(_as_number(v))
    if t == "coInt":
        f = _as_number(v)
        if not f.is_integer():
            raise CodecError(f"expected an integer, got {v!r}")
        return str(int(f))
    if t == "coBool":
        if isinstance(v, bool):
            return "1" if v else "0"
        if v in (0, 1, "0", "1"):
            return str(int(v))
        raise CodecError(f"expected a bool, got {v!r}")
    if t == "coPercent":
        if isinstance(v, str):
            v = v.strip().removesuffix("%")
        return format_float(_as_number(v)) + "%"
    if t == "coFloatOrPercent":
        if isinstance(v, str) and v.strip().endswith("%"):
            return format_float(_as_number(v.strip()[:-1])) + "%"
        return format_float(_as_number(v))
    if t == "coPoint":
        if not isinstance(v, str):
            raise CodecError(f"expected a point string like '0x0', got {v!r}")
        return _parse_element(opt, v.strip())
    if t == "coEnum":
        if not isinstance(v, str):
            raise CodecError(f"expected an enum name, got {v!r}")
        return _check_enum(opt, v)
    raise CodecError(f"unsupported option type {t}")


# --- options -------------------------------------------------------------------

def _check_supported(opt: OptionDef) -> None:
    # A single coPoint serialises as "x,y" (unlike coPoints elements); no preset key uses one.
    if opt.type in ("coPoint", "coPoint3"):
        raise CodecError(f"{opt.key}: option type {opt.type} is not supported")


_FILL_PATTERN_KEYS = ("fill_pattern", "top_fill_pattern", "bottom_fill_pattern")


def legacy_value(opt: OptionDef, raw: str) -> str:
    """PrintConfigDef::handle_legacy's value conversions, applied by PrusaSlicer on every read.

    (Its key renames concern keys no 2.x preset carries; such keys stay unknown.)
    """
    key = opt.key
    if key == "gcode_flavor":
        return {"makerbot": "makerware", "marlinfirmware": "marlin2"}.get(raw, raw)
    if key == "host_type" and raw == "mainsail":
        return "moonraker"
    if key == "fill_density" and "%" not in raw and _FLOAT_RE.fullmatch(raw):
        return format_float(float(raw) * 100) + "%"
    if (key, raw) in (("perimeter_acceleration", "25"), ("infill_acceleration", "50")):
        return "0"
    if key == "support_material_pattern" and raw == "pillars":
        return "rectilinear"
    if key == "draft_shield" and raw in ("0", "1"):
        return "enabled" if raw == "1" else "disabled"
    if key == "gcode_label_objects" and raw in ("0", "1"):
        return "octoprint" if raw == "1" else "disabled"
    if key == "ensure_vertical_shell_thickness" and raw not in (opt.enum or ()):
        return "enabled" if raw == "1" else "partial"
    if key in _FILL_PATTERN_KEYS and raw == "monotonous":
        return "monotonic"
    return raw


def parse_value(opt: OptionDef, raw: str) -> Value:
    """INI string (as PrusaSlicer reads it, already trimmed) -> natural value.

    Legacy values are converted first (see legacy_value), as PrusaSlicer does.
    """
    _check_supported(opt)
    raw = legacy_value(opt, raw)
    try:
        if opt.type == "coString":
            return unescape_string(raw)
        if not opt.is_vector:
            if opt.nullable and raw == "nil":
                return None
            return _parse_element(opt, raw)
        if opt.type == "coStrings":
            items: list = unescape_strings(raw)
        else:
            items = []
            # C++ reads vectors with getline(',') and trims each item; "" is an empty vector.
            for s in raw.split(",") if raw != "" else []:
                s = s.strip(" \t\n\v\f\r")
                if s == "nil" and opt.nullable:
                    items.append(None)
                else:
                    items.append(_parse_element(opt, s))
    except CodecError as e:
        raise CodecError(f"{opt.key}: {e}") from None
    return items[0] if len(items) == 1 else items


def serialise_value(opt: OptionDef, value: Value) -> str:
    """Natural value -> the exact string PrusaSlicer writes right of ` = `."""
    _check_supported(opt)
    try:
        if opt.type == "coString":
            if not isinstance(value, str):
                raise CodecError(f"expected a string, got {value!r}")
            return escape_string(value)
        if not opt.is_vector:
            if value is None:
                if not opt.nullable:
                    raise CodecError("nil (null) is not allowed")
                return "nil"
            return _serialise_element(opt, value)
        items = value if isinstance(value, list) else [value]
        if opt.type == "coStrings":
            if not all(isinstance(s, str) for s in items):
                raise CodecError(f"expected strings, got {value!r}")
            return escape_strings(items)
        out = []
        for v in items:
            if v is None:
                if not opt.nullable:
                    raise CodecError("nil (null) is not allowed")
                out.append("nil")
            else:
                out.append(_serialise_element(opt, v))
        return ",".join(out)
    except CodecError as e:
        raise CodecError(f"{opt.key}: {e}") from None


def canonical_value(opt: OptionDef, value: Value) -> Value:
    """The value as PrusaSlicer would hold it after a write/read cycle (e.g. 0.30 -> 0.3, 1.0 -> 1)."""
    return parse_value(opt, serialise_value(opt, value))
