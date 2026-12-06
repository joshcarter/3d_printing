"""Canonical check against the real PrusaSlicer CLI (a small sample; slow-ish, ~0.5 s per run)."""

import pytest

from presetgen.presetfile import read_preset, render_preset
from presetgen.schema import load_schema
from presetgen.slicer_cli import canonical_check

from conftest import LIVE

pytestmark = pytest.mark.slicer

EDGE_VALUES = {
    "filament": {
        "filament_notes": 'line1\nsemi;colon "quoted" back\\slash\ttab\r\nend',
        "start_filament_gcode": ["G1 X1 ; a", ""],
        "filament_colour": ["#FF0000", "#00FF00"],
        "temperature": [215, 220],
        "extrusion_multiplier": 0.123456789,
        "filament_density": 1e-5,
        "filament_cost": 1234567.0,
        "filament_retract_length": [None, 0.8],
        "filament_retract_before_wipe": "50%",
        "filament_seam_gap_distance": "15%",
        "filament_vendor": 'Foo "Bar"; baz\\',
        "compatible_printers": ["Printer A", "B;C", ""],
        "compatible_prints_condition": 'nozzle_diameter[0]==0.4 and printer_notes=~/.*"X".*/',
        "cooling_slowdown_logic": ["consistent_surface", "uniform_cooling"],
    },
    "printer": {
        "bed_shape": ["0x0", "350.5x0", "350.5x350", "0x350"],
        "extruder_offset": ["0x0", "-1.25x3"],
        "nozzle_diameter": [0.4, 0.6],
        "start_gcode": "PRINT_START EXTRUDER=[first_layer_temperature]\n; \\ backslash",
        "machine_max_acceleration_x": [4000, 3000.5],
        "printer_notes": "VORON\n",
    },
    "print": {
        "first_layer_height": "50%",
        "fill_density": "15.5%",
        "infill_anchor_max": "600%",
        "post_process": ["/a b/c", "d"],
        "output_filename_format": "{input_filename_base}_{print_time}.gcode",
    },
}


@pytest.mark.parametrize("kind", sorted(EDGE_VALUES))
def test_edge_values_match_prusaslicer(kind):
    check = canonical_check(render_preset(kind, EDGE_VALUES[kind], "test"))
    assert check.mismatches == {}
    assert check.not_echoed == []
    assert len(check.compared) == len(load_schema().keys(kind))


@pytest.mark.parametrize("rel", ["filament/PLA Pro @XL.ini", "print/Normal @Mk3 0.4mm.ini", "printer/Voron 0.6mm.ini"])
def test_corpus_sample_matches_prusaslicer(rel):
    path = LIVE / rel
    if not path.exists():
        pytest.skip(f"{rel} not present")
    pf = read_preset(path)
    assert canonical_check(render_preset(pf.kind, pf.values, "test")).mismatches == {}
