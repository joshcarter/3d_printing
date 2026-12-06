from presetgen import codec, ini
from presetgen.harvest import REFERENCE_FILES
from presetgen.schema import KINDS, load_schema

from conftest import REPO

S = load_schema()


def test_schema_basics():
    assert S.prusaslicer_version == "2.9.7"
    assert len(S.keys("filament")) == 87
    assert len(S.keys("print")) == 198
    assert len(S.keys("printer")) == 92
    for kind in KINDS:
        assert "inherits" in S.keys(kind)
    assert S.has("filament", "filament_settings_id") and not S.has("print", "filament_settings_id")
    assert set(S.extruder_keys) <= set(S.keys("printer"))


def test_every_default_parses_and_reserialises():
    for key, o in S.options.items():
        assert codec.serialise_value(o, codec.parse_value(o, o.default)) == o.default, key
        if o.nullable:
            assert o.default == "nil", key


def test_key_sets_match_gui_saved_files():
    for kind, rel in REFERENCE_FILES.items():
        path = REPO / rel
        if not path.exists():
            continue
        have = set(ini.read_ini(path.read_text())[""])
        # A file saved by 2.9.6 lacks the one printer key 2.9.7 added; a generated file has all.
        assert have <= set(S.keys(kind)), rel
        assert set(S.keys(kind)) - have <= {"used_filament_compensation"}, rel


def test_enum_names_present():
    assert "klipper" in S.option("gcode_flavor").enum
    assert S.option("layer_height").enum is None
