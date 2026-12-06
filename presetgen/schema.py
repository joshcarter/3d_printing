"""PrusaSlicer option schema: type, nullability, preset kinds and default per key.

The data lives in `schema/prusaslicer.json`, written by `presetgen harvest-schema`
(see `harvest.py`). Everything else in presetgen reads it through this module.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

KINDS = ("filament", "print", "printer")
SCHEMA_PATH = Path(__file__).parent / "schema" / "prusaslicer.json"

# Vector option type -> element type.
VECTOR_TYPES = {
    "coFloats": "coFloat",
    "coInts": "coInt",
    "coBools": "coBool",
    "coStrings": "coString",
    "coPercents": "coPercent",
    "coFloatsOrPercents": "coFloatOrPercent",
    "coPoints": "coPoint",
    "coEnums": "coEnum",
}

# The free-text notes key of each preset kind.
NOTES_KEY = {"filament": "filament_notes", "print": "notes", "printer": "printer_notes"}


@dataclass(frozen=True)
class OptionDef:
    """One PrusaSlicer option. `default` is the serialised (INI) form."""

    key: str
    type: str  # PrusaSlicer ConfigOptionType name, e.g. "coFloats"
    nullable: bool
    kinds: tuple[str, ...]
    default: str
    enum: tuple[str, ...] | None = None  # valid names of a coEnum/coEnums option

    @property
    def is_vector(self) -> bool:
        return self.type in VECTOR_TYPES

    @property
    def scalar_type(self) -> str:
        """Element type of a vector option ("coFloats" -> "coFloat"); the type itself otherwise."""
        return VECTOR_TYPES.get(self.type, self.type)


@dataclass(frozen=True)
class Schema:
    prusaslicer_version: str
    options: dict[str, OptionDef]
    # Printer keys that PrusaSlicer keeps one value per extruder (Preset::nozzle_options()).
    extruder_keys: tuple[str, ...]

    def keys(self, kind: str) -> list[str]:
        """Sorted keys a user preset file of this kind contains."""
        _check_kind(kind)
        return sorted(k for k, o in self.options.items() if kind in o.kinds)

    def option(self, key: str) -> OptionDef:
        return self.options[key]

    def has(self, kind: str, key: str) -> bool:
        o = self.options.get(key)
        return o is not None and kind in o.kinds


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"unknown preset kind {kind!r}; expected one of {', '.join(KINDS)}")


def schema_from_json(data: dict) -> Schema:
    options = {
        key: OptionDef(
            key, o["type"], o["nullable"], tuple(o["kinds"]), o["default"], tuple(o["enum"]) if "enum" in o else None
        )
        for key, o in data["options"].items()
    }
    return Schema(data["prusaslicer_version"], options, tuple(data["extruder_keys"]))


@cache
def load_schema(path: Path = SCHEMA_PATH) -> Schema:
    """The committed schema (cached)."""
    return schema_from_json(json.loads(Path(path).read_text()))
