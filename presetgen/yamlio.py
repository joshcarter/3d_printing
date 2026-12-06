"""Reading and writing the hand-maintained YAML.

Output is meant for hand editing: block style throughout, multi-line strings as
literal block scalars, no anchors/aliases, key order as given, no line folding.
"""

from __future__ import annotations

import io
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import LiteralScalarString


class YamlError(ValueError):
    pass


def load_yaml(path: Path) -> object:
    """Parse a YAML file (YAML 1.2 safe types; dates become datetime.date)."""
    try:
        return YAML(typ="safe", pure=True).load(Path(path).read_text())
    except YAMLError as e:
        raise YamlError(f"{path}: {e}") from None


def _prepare(data: object) -> object:
    """Copy with multi-line strings marked as literal block scalars."""
    if isinstance(data, dict):
        return {k: _prepare(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_prepare(v) for v in data]
    if isinstance(data, str) and "\n" in data and "\r" not in data:  # a block scalar cannot hold CR
        return LiteralScalarString(data)
    return data


def dump_yaml(data: object) -> str:
    """YAML text for plain dicts/lists/scalars."""
    yaml = YAML(typ="rt", pure=True)
    yaml.default_flow_style = False
    yaml.width = 100_000
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.representer.ignore_aliases = lambda _data: True
    buf = io.StringIO()
    yaml.dump(_prepare(data), buf)
    return buf.getvalue()
