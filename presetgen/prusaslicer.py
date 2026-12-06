"""PrusaSlicer 2 target: one `<dir>/<kind>/<name>.ini` per output."""

from __future__ import annotations

from pathlib import Path

from presetgen.presetfile import KeyDiff, preset_differences, presetgen_header, read_preset, render_preset
from presetgen.resolve import Output
from presetgen.source import Source


def target_path(source: Source, out: Output) -> Path:
    return source.config.prusaslicer_dir / out.kind / f"{out.name}.ini"


def render(source: Source, out: Output) -> str:
    return render_preset(out.kind, out.values, presetgen_header(out.source_file), source.schema)


def differences(source: Source, out: Output, path: Path) -> list[KeyDiff]:
    """Key-level differences between the preset file on disk and the output (disk first)."""
    return preset_differences(out.kind, read_preset(path, out.kind, source.schema).values, out.values, source.schema)
