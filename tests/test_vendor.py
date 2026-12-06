import pytest

from presetgen.presetfile import read_preset
from presetgen.vendor import SystemPresets, UnknownPresetError, load_bundle, resolve_system_preset

BUNDLE = """\
# test bundle
[vendor]
name = Test
config_version = 1.2.3

[filament:*common*]
temperature = 200
bed_temperature = 60
filament_type = PLA

[filament:*hot*]
temperature = 250
filament_type = PETG

[filament:Base PLA]
inherits = *common*
renamed_from = "Old PLA"; "Older PLA"

[filament:Mixed]
inherits = *common*; *hot*
bed_temperature = 80

[filament:Child @XL]
inherits = Mixed
first_layer_temperature = 255

[filament:Aliased @MINI]
alias = Aliased
inherits = *common*

[print:Bad]
inherits = *missing*

[printer:Some Printer]
printer_model = MODEL
printer_variant = 0.4
nozzle_diameter = 0.4,0.4
retract_length = 0.8
"""

TEMPLATES = """\
[vendor]
name = Templates
config_version = 2.0.0
templates_profile = 1

[filament:*common*]
start_filament_gcode =

[filament:Generic PLA]
inherits = *common*
temperature = 210
"""


@pytest.fixture
def presets(tmp_path):
    (tmp_path / "Test.ini").write_text(BUNDLE)
    (tmp_path / "Templates.ini").write_text(TEMPLATES)
    return SystemPresets([load_bundle(tmp_path / "Test.ini"), load_bundle(tmp_path / "Templates.ini")])


def test_inherits_order_later_parent_wins_own_keys_win(presets):
    r = presets.resolve("filament", "Mixed")
    assert r.values["temperature"] == 250 and r.values["filament_type"] == "PETG"
    assert r.values["bed_temperature"] == 80
    assert (r.vendor_id, r.bundle_version) == ("Test", "1.2.3")
    child = presets.resolve("filament", "Child @XL").values
    assert child["temperature"] == 250 and child["first_layer_temperature"] == 255


def test_values_are_defaults_overlaid_without_inherits(presets):
    r = presets.resolve("filament", "Base PLA")
    assert r.values["temperature"] == 200
    assert r.values["filament_diameter"] == 1.75  # schema default
    assert "inherits" not in r.values


def test_lookup_through_renamed_from_and_implicit_rename(presets):
    assert presets.resolve("filament", "Older PLA").name == "Base PLA"
    assert presets.canonical_name("filament", "Child XL") == "Child @XL"  # '@' removed
    with pytest.raises(UnknownPresetError):
        presets.canonical_name("filament", "Aliased MINI")  # an alias suppresses the implicit rename


def test_abstract_and_unknown_names_are_errors(presets):
    with pytest.raises(UnknownPresetError, match=r"\*common\*"):
        presets.resolve("filament", "*common*")
    with pytest.raises(UnknownPresetError, match="Nope"):
        presets.resolve("filament", "Nope")
    with pytest.raises(UnknownPresetError, match=r"\*missing\*"):
        presets.resolve("print", "Bad")


def test_printer_keeps_model_and_variant_and_resizes_extruder_keys(presets):
    v = presets.resolve("printer", "Some Printer").values
    assert (v["printer_model"], v["printer_variant"]) == ("MODEL", "0.4")
    assert v["retract_length"] == [0.8, 0.8]


def test_template_filaments_get_suffix(presets):
    v = presets.resolve("filament", "Generic PLA @Template").values
    assert v["temperature"] == 210
    assert v["start_filament_gcode"] == "; Filament gcode\n"  # empty vector -> default element
    assert "Generic PLA @Template" in presets.names("filament")


def test_every_inherits_in_the_corpus_resolves(corpus, bundles):
    """Every `inherits` of an existing managed preset names a resolvable system preset."""
    seen = {}
    for path in corpus:
        pf = read_preset(path)
        if pf.values.get("inherits"):
            r = resolve_system_preset(bundles, pf.kind, pf.values["inherits"])
            seen[(pf.kind, pf.values["inherits"])] = r.name
    # A renamed system preset still resolves under its old name.
    assert resolve_system_preset(bundles, "filament", "Generic PET").name == "Generic PETG"
    assert seen[("printer", "Original Prusa i3 MK3S")] == "Original Prusa i3 MK3S & MK3S+"
    assert len(seen) >= 15
    # Template filaments are addressed with an " @Template" suffix.
    assert resolve_system_preset(bundles, "filament", "Prusament PETG @Template").name == "Prusament PETG @Template"


def test_real_bundle_resolves_values(bundles):
    r = resolve_system_preset(bundles, "printer", "Original Prusa i3 MK3S")
    assert r.vendor_id == "PrusaResearch" and r.bundle_version
    assert r.values["printer_model"] == "MK3S"
    assert r.values["nozzle_diameter"] == 0.4
