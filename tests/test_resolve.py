import pytest

from presetgen.presetfile import NOTES_HEADER_MARKER, strip_notes_header
from presetgen.resolve import ResolveError, resolve_all
from presetgen.source import SourceError, load_source

from fixture_project import make_project


def outputs(tmp_path, overrides=None):
    return {(o.kind, o.name): o for o in resolve_all(load_source(make_project(tmp_path, overrides)))}


def test_one_output_per_declared_variant_and_default_names(tmp_path):
    names = set(outputs(tmp_path))
    assert names == {
        ("printer", "P 0.4"), ("printer", "P 0.6"),
        ("filament", "Child @P"), ("filament", "Child @P 0.6mm"), ("filament", "Derived Custom"),
        ("print", "Normal @P 0.6mm"),
    }  # Root has no printers: abstract, no output


def test_layer_order(tmp_path):
    o = outputs(tmp_path)[("filament", "Child @P")]
    v = o.values
    assert v["temperature"] == 225  # variant over printer block over family over like parent
    assert v["first_layer_temperature"] == 215  # family
    assert v["filament_type"] == "PETG"  # from the `like` parent
    assert v["bed_temperature"] == 55  # printer file layer over defaults.yaml
    assert v["filament_cost"] == 10  # defaults.yaml
    assert v["compatible_printers_condition"] == "printer_notes=~/.*PRINTER_P.*/ and nozzle_diameter[0]==0.4"
    assert v["inherits"] == ""
    assert [w for w, _ in o.provenance["temperature"]] == [
        "source/filaments/a.yaml: Root",
        "source/filaments/a.yaml: Child.printers.p",
        "source/filaments/a.yaml: Child.printers.p.variants.0.4",
    ]
    assert o.like == ["Root"]

    o6 = outputs(tmp_path)[("filament", "Child @P 0.6mm")]
    assert o6.values["temperature"] == 220
    assert o6.values["filament_max_volumetric_speed"] == 20  # printer file's variants.<V> sub-layer
    assert o6.values["compatible_printers_condition"] == "F06"  # per-kind condition


def test_vars_resolve_through_layers_and_templates_substitute(tmp_path):
    o = outputs(tmp_path)[("filament", "Child @P")]
    assert o.vars == {"pa": 0.05}  # the like parent's var wins over the printer file's
    assert o.values["start_filament_gcode"] == "PA=0.05"
    assert [w for w, _ in o.var_provenance["pa"]] == ["source/printers/p.yaml: filament", "source/filaments/a.yaml: Root"]


def test_literal_dollar_brace_and_undefined_var(tmp_path):
    src = {"source/filaments/c.yaml": """\
        Lit:
          values: {start_filament_gcode: "echo $${pa} ${pa}"}
          printers: {p: {variants: {all: {}}}}
        """}
    assert outputs(tmp_path, src)[("filament", "Lit @P")].values["start_filament_gcode"] == "echo ${pa} 0.04"
    bad = {"source/filaments/c.yaml": """\
        Bad:
          values: {end_filament_gcode: "${nope}"}
          printers: {p: {variants: {all: {}}}}
        """}
    with pytest.raises(ResolveError, match=r"Bad: end_filament_gcode.*'Bad @P'.*undefined var \$\{nope\}"):
        outputs(tmp_path / "x", bad)


def test_template_value_is_type_checked_after_substitution(tmp_path):
    src = {"source/filaments/c.yaml": """\
        T:
          vars: {t: hot}
          values: {temperature: "${t}"}
          printers: {p: {variants: {all: {}}}}
        """}
    with pytest.raises(ResolveError, match=r"T: temperature.*not a number|temperature.*'hot'"):
        outputs(tmp_path, src)


def test_base_explicit_condition_and_name_override(tmp_path):
    o = outputs(tmp_path)[("filament", "Derived Custom")]
    assert o.base == "Old PLA"
    assert o.values["inherits"] == "Old PLA"  # as written in the source, not the current name
    assert o.values["temperature"] == 205  # from the system preset
    assert o.values["bed_temperature"] == 55  # source layers win over the base
    assert o.values["compatible_printers_condition"] == "mine"  # explicit wins over everything
    assert o.notes == "system notes"  # no `notes:`: the base's notes stay
    assert o.provenance["temperature"][0][0].startswith("base 'Old PLA' (= 'Sys PLA')")


def test_notes_header(tmp_path):
    o = outputs(tmp_path)[("filament", "Child @P")]
    notes = o.values["filament_notes"]
    assert notes.startswith(NOTES_HEADER_MARKER)
    assert notes.splitlines()[:3] == [
        "[presetgen] source/filaments/a.yaml: Child / p / 0.4. Edit the source, not this preset.",
        "Calibrated: temp 2026-05-02, PA. Not done: flow, max flow, retraction.",
        "Like: Root.",
    ]
    assert strip_notes_header(notes) == "child notes"
    o6 = outputs(tmp_path)[("filament", "Child @P 0.6mm")]
    assert "Calibration: none recorded; values are unverified." in o6.values["filament_notes"]
    derived = outputs(tmp_path)[("filament", "Derived Custom")].values["filament_notes"]
    assert "Base: Old PLA." in derived
    prt = outputs(tmp_path)[("print", "Normal @P 0.6mm")].values["notes"]
    assert prt == "[presetgen] source/prints/b.yaml: Normal / p / 0.6. Edit the source, not this preset.\n"


def test_printer_presets(tmp_path):
    o = outputs(tmp_path)
    p4, p6 = o[("printer", "P 0.4")], o[("printer", "P 0.6")]
    assert p4.values["gcode_flavor"] == "klipper" and p4.values["inherits"] == ""
    assert p4.values["printer_notes"].endswith("\n\nPRINTER_P\n")
    assert p6.values["inherits"] == "Sys Printer" and p6.values["printer_model"] == "MODEL"
    assert p6.values["retract_length"] == 0.8 and p6.values["nozzle_diameter"] == 0.6
    assert o[("print", "Normal @P 0.6mm")].values["layer_height"] == 0.3
    assert o[("print", "Normal @P 0.6mm")].values["compatible_printers_condition"] == "P06"


@pytest.mark.parametrize("overrides, match", [
    ({"source/filaments/c.yaml": "X:\n  values: {temprature: 200}\n"},
     r"c\.yaml: X\.values: 'temprature' is not a filament preset key; did you mean 'temperature'\?"),
    ({"source/filaments/c.yaml": "X:\n  values: {temperature: warm}\n"}, r"c\.yaml: X\.values: temperature: not a number"),
    ({"source/filaments/c.yaml": "X:\n  values: {layer_height: 0.2}\n"}, r"'layer_height' is not a filament preset key"),
    ({"source/filaments/c.yaml": "X:\n  values: {filament_notes: hi}\n"}, r"set `notes:` instead"),
    ({"source/filaments/c.yaml": "X:\n  values: {inherits: hi}\n"}, r"set `base:` instead"),
    ({"source/filaments/c.yaml": "X:\n  values: {filament_settings_id: hi}\n"}, r"run time"),
    ({"source/filaments/c.yaml": "X:\n  printers: {q: {variants: {all: {}}}}\n"}, r"X\.printers\.q: unknown printer"),
    ({"source/filaments/c.yaml": "X:\n  printers: {p: {variants: {'0.8': {}}}}\n"}, r"variants\.0\.8: unknown variant"),
    ({"source/filaments/c.yaml": "X:\n  printers: {p: {variants: {0.4: {}}}}\n"}, r"must be a string"),
    ({"source/filaments/c.yaml": "X:\n  colour: red\n"}, r"X: unknown field 'colour'"),
    ({"source/filaments/c.yaml": "X:\n  like: Nope\n"}, r"like: unknown filament family 'Nope'"),
    ({"source/filaments/c.yaml": "X:\n  like: Y\nY:\n  like: X\n"}, r"cyclic like"),
    ({"source/filaments/c.yaml": "Root: {}\n"}, r"also defined in source/filaments/a\.yaml"),
    ({"source/prints/c.yaml": "X:\n  printers: {p: {variants: {all: {calibration: {temp: true}}}}}\n"},
     r"calibration is recorded on filament presets only"),
    ({"source/filaments/c.yaml": "X:\n  printers: {p: {variants: {all: {calibration: {temp: soon}}}}}\n"},
     r"temp: expected a date"),
])
def test_load_errors_name_file_family_and_key(tmp_path, overrides, match):
    with pytest.raises(SourceError, match=match):
        load_source(make_project(tmp_path, overrides))


def test_duplicate_output_names(tmp_path):
    src = {"source/filaments/c.yaml": "Child:\n  printers: {p: {variants: {all: {}}}}\n"}
    with pytest.raises(SourceError, match="also defined"):
        outputs(tmp_path, src)
    src = {"source/filaments/c.yaml": "X:\n  printers: {p: {variants: {all: {name: Child @P}}}}\n"}
    with pytest.raises(ResolveError, match=r"two filament presets named 'Child @P'"):
        outputs(tmp_path / "y", src)


def test_unknown_base(tmp_path):
    src = {"source/filaments/c.yaml": "X:\n  printers: {p: {base: Nope, variants: {all: {}}}}\n"}
    with pytest.raises(ResolveError, match=r"c\.yaml: X / p / all: base: no filament system preset named 'Nope'"):
        outputs(tmp_path, src)
