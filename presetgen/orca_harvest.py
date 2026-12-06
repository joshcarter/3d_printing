"""Build `schema/orca.json` from OrcaSlicer source files.

For each Orca version given (a directory holding PrintConfig.cpp and Preset.cpp,
directly or under src/libslic3r/):

- key sets per preset kind: `s_Preset_filament_options` (filament),
  `s_Preset_print_options` (process), `s_Preset_printer_options` +
  `s_Preset_machine_limits_options` + `m_extruder_option_keys` (machine);
- types and nullability: `this->add("key", coType)` / `add_nullable`, the
  machine_max_* axis loop and the `filament_extruder_override_keys` loop;
- enum names: the `s_keys_map_<Enum>` table named by `ConfigOptionEnum<Enum>`.

The table keeps only keys every version defines for the same preset kind with the
same element type. Its `type` (and so the JSON shape: list for vector types,
string otherwise) is the first version's: Orca's loader accepts a plain string for
a vector option and joins a list for a scalar one, so a later version that turned a
scalar into a vector still reads it. Enum names are those every version knows.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from presetgen.harvest import enum_maps, strip_cpp_comments, string_list
from presetgen.orca_schema import ORCA_KINDS
from presetgen.schema import VECTOR_TYPES

_ADD = re.compile(r'this->add(_nullable)?\("([A-Za-z0-9_]+)",\s*(co[A-Za-z0-9]+)\)')
_ENUM = re.compile(r"ConfigOptionEnum<(\w+)>::get_enum_values")
_AXIS_LOOPS = ("speed", "acceleration", "jerk")


@dataclass
class OrcaHarvest:
    data: dict
    report: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _read(directory: Path, name: str) -> str:
    for path in (directory / name, directory / "src" / "libslic3r" / name):
        if path.exists():
            return strip_cpp_comments(path.read_text())
    raise FileNotFoundError(f"{directory}: no {name} (looked in . and src/libslic3r/)")


def _element_type(t: str) -> str:
    """coFloats -> coFloat, so a scalar that became a vector still counts as the same type."""
    return VECTOR_TYPES.get(t, t)


def parse_sources(items: list[str]) -> list[tuple[str, Path]]:
    """["v2.4=DIR", "main=DIR"] -> [(label, directory)], oldest first as given."""
    out = []
    for item in items:
        label, sep, directory = item.partition("=")
        if not sep or not label or not directory:
            raise ValueError(f"expected LABEL=DIR, got {item!r}")
        out.append((label, Path(directory).expanduser()))
    return out


def version_options(directory: Path) -> tuple[dict[str, dict], list[str]]:
    """{key: {type, nullable, kinds, enum?}} for one Orca version, plus problems."""
    config_cpp, preset_cpp = _read(directory, "PrintConfig.cpp"), _read(directory, "Preset.cpp")
    enums = enum_maps(config_cpp)
    defs: dict[str, tuple[str, bool, str | None]] = {}
    starts = list(_ADD.finditer(config_cpp))
    for i, m in enumerate(starts):
        body = config_cpp[m.end(): starts[i + 1].start() if i + 1 < len(starts) else len(config_cpp)]
        e = _ENUM.search(body)
        defs.setdefault(m.group(2), (m.group(3), bool(m.group(1)), e.group(1) if e else None))
    problems = []
    for what in _AXIS_LOOPS:
        if f'this->add("machine_max_{what}_" + axis.name, coFloats)' not in config_cpp:
            problems.append(f"{directory}: machine_max_{what}_* loop not found; update the harvester")
        for axis in "xyze":
            defs[f"machine_max_{what}_{axis}"] = ("coFloats", False, None)
    if "add_nullable(opt_key, it_opt->second.type)" not in config_cpp:
        problems.append(f"{directory}: filament override loop not found; update the harvester")
    for key in string_list(config_cpp, "filament_extruder_override_keys"):
        base = defs[key.removeprefix("filament_")]
        defs[key] = (base[0], True, base[2])

    kind_keys = {
        "filament": string_list(preset_cpp, "s_Preset_filament_options"),
        "process": string_list(preset_cpp, "s_Preset_print_options"),
        "machine": string_list(preset_cpp, "s_Preset_printer_options")
        + string_list(preset_cpp, "s_Preset_machine_limits_options")
        + string_list(config_cpp, "m_extruder_option_keys"),
    }
    options: dict[str, dict] = {}
    for key in sorted(set().union(*kind_keys.values())):
        if key not in defs:  # defined by code the harvester does not read; such keys are left out
            continue
        t, nullable, enum = defs[key]
        o = options[key] = {"type": t, "nullable": nullable, "kinds": [k for k in ORCA_KINDS if key in kind_keys[k]]}
        if t in ("coEnum", "coEnums"):
            if enum not in enums:
                problems.append(f"{directory}: {key}: enum {enum} has no s_keys_map_ table")
            else:
                o["enum"] = sorted(set(enums[enum].values()))
    return options, problems


def harvest_orca(sources: list[tuple[str, Path]]) -> OrcaHarvest:
    """The table of keys every given version (label, directory) agrees on; the first is the oldest."""
    h = OrcaHarvest({})
    per_version = []
    for label, directory in sources:
        options, problems = version_options(Path(directory))
        h.problems += problems
        h.report.append(f"{label} ({directory}): {len(options)} preset keys")
        per_version.append(options)
    first, *rest = per_version
    table: dict[str, dict] = {}
    for key, o in first.items():
        others = [v.get(key) for v in rest]
        if any(x is None for x in others):
            h.report.append(f"{key}: dropped, not defined in every version")
            continue
        if any(_element_type(x["type"]) != _element_type(o["type"]) for x in others):
            h.report.append(f"{key}: dropped, type differs: {[o['type']] + [x['type'] for x in others]}")
            continue
        kinds = [k for k in o["kinds"] if all(k in x["kinds"] for x in others)]
        if not kinds:
            h.report.append(f"{key}: dropped, preset kind differs between versions")
            continue
        entry = {**o, "kinds": kinds}
        if "enum" in o:
            entry["enum"] = sorted(set(o["enum"]).intersection(*(x.get("enum", []) for x in others)))
        changed = [x["type"] for x in others if x["type"] != o["type"]]
        if changed:
            entry["later_type"] = changed[-1]
        table[key] = entry
    h.data = {"sources": [label for label, _ in sources], "options": table}
    h.report.append(f"{len(table)} keys in the table")
    return h


def to_json_text(data: dict) -> str:
    """One line per option, so a re-harvest diffs key by key."""
    lines = ["{", f' "sources": {json.dumps(data["sources"])},', ' "options": {']
    opts = sorted(data["options"].items())
    for i, (key, o) in enumerate(opts):
        lines.append(f"  {json.dumps(key)}: {json.dumps(o, sort_keys=True)}" + ("," if i < len(opts) - 1 else ""))
    lines += [" }", "}"]
    return "\n".join(lines) + "\n"
