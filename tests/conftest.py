from pathlib import Path

import pytest

from presetgen import slicer_cli

REPO = Path(__file__).resolve().parent.parent
LIVE = REPO / "prusaslicer_settings"
BUNDLES = [LIVE / "vendor" / "PrusaResearch.ini", LIVE / "vendor" / "Templates.ini"]
UNMANAGED = ("taz", "sidekick", "elegoo")  # printers presetgen does not manage


def corpus_files() -> list[Path]:
    """Existing preset files for the managed printers (read only)."""
    return [
        p
        for kind in ("filament", "print", "printer")
        for p in sorted((LIVE / kind).glob("*.ini"))
        if not any(u in p.name.lower() for u in UNMANAGED)
    ]


@pytest.fixture(scope="session")
def corpus() -> list[Path]:
    files = corpus_files()
    if not files:
        pytest.skip("no preset corpus under prusaslicer_settings/")
    return files


@pytest.fixture(scope="session")
def bundles() -> list[Path]:
    if not all(p.exists() for p in BUNDLES):
        pytest.skip("vendor bundles not present (they are gitignored)")
    return BUNDLES


def pytest_collection_modifyitems(config, items):
    if slicer_cli.prusaslicer_command() is None:
        skip = pytest.mark.skip(reason="PrusaSlicer CLI not available")
        for item in items:
            if "slicer" in item.keywords:
                item.add_marker(skip)
