import pytest

from presetgen import codec, ini
from presetgen.codec import CodecError, canonical_value, parse_value, serialise_value
from presetgen.presetfile import kind_of
from presetgen.schema import OptionDef, load_schema

S = load_schema()


def opt(key):
    return S.option(key)


@pytest.mark.parametrize("v, s", [
    (1.0, "1"), (0.0325, "0.0325"), (0.123456789, "0.123457"), (1e-5, "1e-05"),
    (1e6, "1e+06"), (123456.0, "123456"), (-0.5, "-0.5"), (240, "240"),
])
def test_format_float_matches_cpp_ostream(v, s):
    assert codec.format_float(v) == s


@pytest.mark.parametrize("s", ["", "plain", "a\nb\r\nc", "back\\slash", 'quote "x"', "semi;colon"])
def test_string_escape_round_trip(s):
    assert codec.unescape_string(codec.escape_string(s)) == s
    assert "\n" not in codec.escape_string(s)


@pytest.mark.parametrize("items, s", [
    ([], ""),
    ([""], '""'),
    (["a", "b"], "a;b"),
    (["a b", ""], '"a b";'),
    (["x;y"], '"x;y"'),
    (['say "hi"\n'], '"say \\"hi\\"\\n"'),
    (["back\\slash"], '"back\\\\slash"'),
])
def test_strings_escape(items, s):
    assert codec.escape_strings(items) == s
    assert codec.unescape_strings(s) == items


def test_unescape_strings_cpp_quirks():
    assert codec.unescape_strings("a;") == ["a", ""]
    assert codec.unescape_strings('"a" ; "b"') == ["a", "b"]
    with pytest.raises(CodecError):
        codec.unescape_strings('"unterminated')
    with pytest.raises(CodecError):
        codec.unescape_strings('"a" b')


@pytest.mark.parametrize("key, raw, value", [
    ("layer_height", "0.2", 0.2),
    ("extrusion_multiplier", "1", 1),
    ("temperature", "215", 215),
    ("temperature", "215,220", [215, 220]),
    ("cooling", "1", True),
    ("retract_layer_change", "0,1", [False, True]),
    ("fill_density", "15%", "15%"),
    ("first_layer_height", "0.2", 0.2),
    ("first_layer_height", "50%", "50%"),
    ("filament_retract_length", "nil", None),
    ("filament_retract_length", "nil,0.8", [None, 0.8]),
    ("filament_seam_gap_distance", "15%", "15%"),
    ("bed_shape", "0x0,350x0,350x350,0x350", ["0x0", "350x0", "350x350", "0x350"]),
    ("extruder_offset", "0x0", "0x0"),
    ("start_gcode", "G28\\nG1 Z5", "G28\nG1 Z5"),
    ("filament_notes", '"a; b"', "a; b"),
    ("compatible_printers", "", []),
    ("filament_settings_id", '""', ""),
    ("gcode_flavor", "klipper", "klipper"),
    ("cooling_slowdown_logic", "uniform_cooling", "uniform_cooling"),
])
def test_parse_and_serialise(key, raw, value):
    assert parse_value(opt(key), raw) == value
    assert serialise_value(opt(key), value) == raw


@pytest.mark.parametrize("key, value, raw", [
    ("extrusion_multiplier", 0.98, "0.98"),
    ("extrusion_multiplier", 1.0, "1"),
    ("cooling", 1, "1"),
    ("cooling", "0", "0"),
    ("fill_density", 15, "15%"),
    ("fill_density", "15.0%", "15%"),
    ("first_layer_height", 0.25, "0.25"),
    ("bed_shape", ["0x0", "350.0x0"], "0x0,350x0"),
    ("temperature", [215], "215"),
])
def test_serialise_accepts_natural_variants(key, value, raw):
    assert serialise_value(opt(key), value) == raw


@pytest.mark.parametrize("key, bad", [
    ("layer_height", "abc"), ("cooling", "true"), ("temperature", "1.5"),
    ("gcode_flavor", "not-a-flavor"), ("layer_height", "nil"),
])
def test_parse_rejects(key, bad):
    with pytest.raises(CodecError, match=key):
        parse_value(opt(key), bad)


@pytest.mark.parametrize("key, value", [
    ("cooling", 2), ("temperature", 1.5), ("layer_height", None), ("start_gcode", 5), ("gcode_flavor", "nope"),
])
def test_serialise_rejects(key, value):
    with pytest.raises(CodecError, match=key):
        serialise_value(opt(key), value)


def test_canonical_value():
    assert canonical_value(opt("layer_height"), 0.30) == 0.3
    assert canonical_value(opt("extrusion_multiplier"), 1.0) == 1
    assert isinstance(canonical_value(opt("extrusion_multiplier"), 1.0), int)
    assert canonical_value(opt("fill_density"), 20) == "20%"


@pytest.mark.parametrize("key, raw, value", [
    ("gcode_label_objects", "1", "octoprint"),
    ("draft_shield", "0", "disabled"),
    ("ensure_vertical_shell_thickness", "1", "enabled"),
    ("ensure_vertical_shell_thickness", "0", "partial"),
    ("fill_pattern", "monotonous", "monotonic"),
    ("gcode_flavor", "marlinfirmware", "marlin2"),
    ("fill_density", "0.15", "15%"),
])
def test_legacy_values_are_converted_on_read(key, raw, value):
    assert parse_value(opt(key), raw) == value


def test_unsupported_scalar_point():
    with pytest.raises(CodecError):
        parse_value(OptionDef("p", "coPoint", False, ("print",), "0,0"), "0,0")


def test_round_trip_over_corpus(corpus):
    """serialise(parse(v)) == v for every value in every existing managed preset."""
    checked = 0
    for path in corpus:
        kind = kind_of(path)
        for key, raw in ini.read_ini(path.read_text(), str(path))[""].items():
            if S.has(kind, key):
                assert serialise_value(opt(key), parse_value(opt(key), raw)) == raw, (path.name, key)
                checked += 1
    assert checked > 5000
