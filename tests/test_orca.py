"""The OrcaSlicer target: option table, mapping, `orca` layers, build/diff rules (fixture in a tmp dir)."""

import json
import os
from collections import Counter
from pathlib import Path

import pytest

from presetgen import build, cli
from presetgen.orca import ABSENT, resolve_orca
from presetgen.orca_harvest import harvest_orca, parse_sources, to_json_text
from presetgen.orca_map import MappingError, load_mapping, map_output, overhang_fan_threshold, parse_mapping
from presetgen.orca_schema import ORCA_SCHEMA_PATH, OrcaValueError, check, encode, load_orca_schema, loaded_value
from presetgen.resolve import ResolveError, resolve_all
from presetgen.schema import load_schema
from presetgen.source import SourceError, load_source
from presetgen.validate import orca_checks

from conftest import REPO
from fixture_project import FILES, make_project

ORCA = load_orca_schema()

ORCA_PRINTER = FILES["source/printers/p.yaml"].rstrip(" ") + """\
        orca:
          machine:
            values: {retract_lift_below: 5}
            variants:
              "0.4": {name: P 0.4, inherits: Sys 0.4}
              "0.6": {name: P 350 - 0.6, inherits: Sys 0.6, values: {nozzle_type: hardened_steel}}
          filament:
            values:
              filament_start_gcode: ACCEL=${pa}
              nozzle_temperature_range_low: 100
          process:
            values: {wall_loops: 3, outer_wall_speed: 100, gcode_label_objects: false}
            variants:
              "0.4": {name: Normal @P, inherits: Sys Process}
              "0.6": {name: Normal @P 0.6, inherits: Sys Process 0.6, values: {outer_wall_speed: 80}}
        """

ORCA_FILAMENTS = """\
        Root:
          vars: {pa: 0.05}
          values: {temperature: 210, filament_type: PETG}
          orca:
            values: {nozzle_temperature_range_low: 150, temperature_vitrification: 70}
        Child:
          like: Root
          values: {first_layer_temperature: 215}
          orca:
            values: {temperature_vitrification: 80}
          printers:
            p:
              values: {temperature: 220}
              orca:
                values: {nozzle_temperature_range_high: 300}
              variants:
                "0.4":
                  values: {temperature: 225}
                  orca:
                    values: {nozzle_temperature_range_low: 190}
                "0.6": {}
        Derived:
          printers:
            p:
              variants:
                all:
                  name: Derived Custom
        """

ORCA_OVERRIDES = {
    "source/presetgen.yaml": FILES["source/presetgen.yaml"].rstrip(" ") + "        orca:\n          dir: orca/user/default\n",
    "source/printers/p.yaml": ORCA_PRINTER,
    "source/filaments/a.yaml": ORCA_FILAMENTS,
}
CHILD = "orca/user/default/filament/Child @P.json"


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path, ORCA_OVERRIDES)


def orca_outputs(root):
    source = load_source(root)
    return {(o.kind, o.name): o for o in resolve_orca(source, resolve_all(source))}


def run(root, force=False, targets=build.TARGETS):
    source = load_source(root)
    return build.build_targets(source, build.generate(source, resolve_all(source), targets), force=force,
                               targets=targets)


def manifest(root):
    return json.loads((root / build.MANIFEST).read_text())["files"]


# --- option table and values ------------------------------------------------------------

def test_encode_gives_the_json_shape_of_the_type():
    assert encode(ORCA.option("nozzle_temperature"), 250) == ["250"]  # coInts
    assert encode(ORCA.option("retraction_length"), [0.6, 0.8]) == ["0.6", "0.8"]
    assert encode(ORCA.option("printable_height"), 310) == "310"  # coFloat
    assert encode(ORCA.option("use_relative_e_distances"), True) == "1"
    assert encode(ORCA.option("filament_retraction_length"), None) == ["nil"]  # nullable override
    assert encode(ORCA.option("overhang_fan_threshold"), "95%") == ["95%"]
    assert encode(ORCA.option("compatible_printers"), []) == []


@pytest.mark.parametrize("key, value, message", [
    ("nozzle_temperature", "hot", "not a valid coInt"),
    ("printable_height", "3l0", "not a valid coFloat"),
    ("gcode_flavor", "makerbot", "not a valid one of"),
    ("overhang_fan_threshold", "30%", "not a valid one of"),
    ("printable_height", None, "null is not allowed"),
    ("fan_min_speed", True, "is a bool"),
    ("printable_height", [1, 2], "a single value is expected"),
    ("machine_start_gcode", "M117 a\\b", "backslash"),
])
def test_encode_refuses_what_orca_would_not_load(key, value, message):
    with pytest.raises(OrcaValueError, match=message):
        encode(ORCA.option(key), value)


def test_check_refuses_the_wrong_shape():
    with pytest.raises(OrcaValueError, match="expected a list of strings"):
        check(ORCA.option("nozzle_temperature"), "250")
    with pytest.raises(OrcaValueError, match="expected a string"):
        check(ORCA.option("printable_height"), ["310"])


def test_loaded_value_compares_like_orca_reads():
    opt = ORCA.option("thumbnails")  # coString; old files hold a list, Orca joins it with ','
    assert loaded_value(opt, ["32x32/PNG", " 400x300/PNG"]) == loaded_value(opt, "32x32/PNG, 400x300/PNG")
    opt = ORCA.option("nozzle_diameter")  # coFloats given as a plain string in old files
    assert loaded_value(opt, "0.40") == loaded_value(opt, ["0.4"])
    opt = ORCA.option("filament_start_gcode")
    assert loaded_value(opt, ["G1\n"]) == loaded_value(opt, ["G1"])  # trailing whitespace
    assert loaded_value(opt, ["a;b"]) != loaded_value(opt, ["a", "b"])


def test_table_has_the_three_kinds_and_only_keys_both_versions_agree_on():
    assert ORCA.sources == ("v2.4", "main")
    assert {k for o in ORCA.options.values() for k in o.kinds} == {"filament", "machine", "process"}
    assert "silent_mode" not in ORCA.options  # removed in main
    assert "enable_arc_fitting" not in ORCA.options  # bool in 2.4, enum in main


def test_generated_keys_have_the_shape_orca_system_profiles_use():
    system = REPO / "orcaslicer_presets" / "system"
    if not system.exists():
        pytest.skip("no Orca system profiles")
    shapes: dict[str, Counter] = {}
    # Voron's profiles only: Prusa's hand-written ones give the same key as a string in
    # some files and a list in others (Orca loads both), so they show no shape.
    for path in system.glob("Voron/*/**/*.json"):
        data = json.loads(path.read_text())
        kind = path.relative_to(system).parts[1]
        if not isinstance(data, dict) or kind not in ("filament", "machine", "process"):
            continue
        for key, value in data.items():
            if ORCA.has(kind, key):
                shapes.setdefault(key, Counter())[isinstance(value, list)] += 1
    source = load_source(REPO)
    generated = {k for o in resolve_orca(source, resolve_all(source)) for k in o.values}
    wrong = {k: dict(shapes[k]) for k in generated
             if k in shapes and shapes[k].most_common(1)[0][0] != ORCA.option(k).is_vector}
    # Both are vectors in 2.4 and Orca saves them as lists; hand-written system profiles still
    # use a plain string for them (nozzle_type was a single enum before 2.3), which loads the same.
    assert wrong.keys() <= {"filament_notes", "nozzle_type"}


# --- the mapping --------------------------------------------------------------------------

def test_the_mapping_file_loads_and_checks_against_both_tables():
    m = load_mapping()
    assert {"nozzle_temperature", "filament_flow_ratio", "pressure_advance", "enable_pressure_advance"} \
        <= m.targets("filament")
    assert "SET_PRESSURE_ADVANCE" not in json.dumps([e.targets for e in m.entries["filament"]])


def mapping(entries, vars_=None):
    data = {"filament": entries}
    if vars_:
        data["vars"] = {"filament": vars_}
    return parse_mapping(data, load_schema(), ORCA, "test")


def test_mapping_kinds_rename_fan_out_transform_values_and_vars():
    m = mapping([
        {"from": "temperature", "to": "nozzle_temperature"},
        {"from": "bed_temperature", "to": ["hot_plate_temp", "eng_plate_temp"]},
        {"from": "fan_always_on", "to": "dont_slow_down_outer_wall", "transform": "invert"},
        {"from": "filament_shrinkage_compensation_xy", "to": "filament_shrink", "transform": "complement_percent"},
        {"from": "filament_type", "to": "filament_vendor", "values": {"PLA": "Generic"}},
        {"from": ["temperature", "first_layer_temperature"], "to": "nozzle_temperature_range_high",
         "transform": "range_high"},
    ], [{"var": "pressure_advance", "to": "pressure_advance", "enable": "enable_pressure_advance"}])
    ps = {"temperature": 215, "first_layer_temperature": 220, "bed_temperature": 60, "fan_always_on": True,
          "filament_shrinkage_compensation_xy": "1.5%", "filament_type": "PLA"}
    out = {k: (v.value, v.origin) for k, v in map_output("filament", ps, {"pressure_advance": 0.04}, "t", m, ORCA).items()}
    assert out == {
        "nozzle_temperature": (["215"], "PrusaSlicer temperature"),
        "hot_plate_temp": (["60"], "PrusaSlicer bed_temperature"),
        "eng_plate_temp": (["60"], "PrusaSlicer bed_temperature"),
        "dont_slow_down_outer_wall": (["0"], "PrusaSlicer fan_always_on"),
        "filament_shrink": (["98.5%"], "PrusaSlicer filament_shrinkage_compensation_xy"),
        "filament_vendor": (["Generic"], "PrusaSlicer filament_type"),
        "nozzle_temperature_range_high": (["230"], "PrusaSlicer temperature + first_layer_temperature"),
        "pressure_advance": (["0.04"], "var pressure_advance"),
        "enable_pressure_advance": (["1"], "var pressure_advance"),
    }
    unset = map_output("filament", ps, {}, "t", m, ORCA)
    assert (unset["pressure_advance"].value, unset["enable_pressure_advance"].value) == (["0"], ["0"])
    with pytest.raises(MappingError, match="no mapping for value 'PETG'"):
        map_output("filament", {**ps, "filament_type": "PETG"}, {}, "t", m, ORCA)


@pytest.mark.parametrize("entry, message", [
    ({"from": "temprature", "to": "nozzle_temperature"}, "not a PrusaSlicer filament key"),
    ({"from": "temperature", "to": "nozzle_temp"}, "not an Orca filament key"),
    ({"from": "temperature", "to": "printable_height"}, "not an Orca filament key"),  # a machine key
    ({"from": "temperature", "to": "nozzle_temperature", "transform": "nope"}, "unknown transform"),
    ({"from": ["temperature", "bed_temperature"], "to": "nozzle_temperature"}, "need a transform"),
    ({"from": "temperature", "to": "nozzle_temperature", "transform": "range_low"}, "takes 2 values"),
    ({"from": "temperature", "to": "nozzle_temperature", "extra": 1}, "unknown field"),
])
def test_mapping_errors(entry, message):
    with pytest.raises(MappingError, match=message):
        mapping([entry])


def test_mapping_writes_an_orca_key_once():
    with pytest.raises(MappingError, match="already written"):
        mapping([{"from": "temperature", "to": "nozzle_temperature"},
                 {"from": "first_layer_temperature", "to": "nozzle_temperature"}])


@pytest.mark.parametrize("args, threshold", [
    ((85, False, 85, 85, 55, 35), "95%"),  # dynamic speeds off: bridges only
    ((85, True, 85, 85, 55, 35), "75%"),  # full speed down to 25% overlap
    ((50, True, 50, 50, 50, 50), "25%"),
    ((25, True, 20, 10, 0, 0), "95%"),  # no band reaches the bridge fan
    ((0, True, 0, 0, 0, 0), "95%"),  # fan off
])
def test_overhang_fan_threshold(args, threshold):
    assert overhang_fan_threshold(*args) == threshold


# --- `orca` layers in the source ------------------------------------------------------------

def test_orca_layers_resolve_in_values_order_and_beat_mapped_values(project):
    outs = orca_outputs(project)
    child = outs[("filament", "Child @P")].values
    assert child["nozzle_temperature"] == ["225"]  # mapped
    assert child["nozzle_temperature_range_low"] == ["190"]  # variant orca over Root orca over printer orca
    assert child["nozzle_temperature_range_high"] == ["300"]  # printer block orca over the mapped 235
    assert child["temperature_vitrification"] == ["80"]  # Child's family orca over Root's (like)
    assert child["filament_start_gcode"] == ["ACCEL=0.05"]  # printer orca (templated) over mapped "PA=0.05"
    assert child["compatible_printers"] == ["P 0.4"] and child["inherits"] == ""
    assert outs[("filament", "Child @P 0.6mm")].values["nozzle_temperature_range_low"] == ["150"]
    derived = outs[("filament", "Derived Custom")].values
    assert derived["compatible_printers"] == ["P 0.4", "P 350 - 0.6"]
    assert derived["nozzle_temperature_range_low"] == ["100"]
    machine = outs[("machine", "P 350 - 0.6")].values
    assert machine["inherits"] == "Sys 0.6" and machine["nozzle_type"] == ["hardened_steel"]
    assert machine["retract_lift_below"] == ["5"] and machine["nozzle_diameter"] == ["0.6"]
    assert machine["gcode_flavor"] == "klipper" and machine["printer_notes"].startswith("[presetgen]")
    process = outs[("process", "Normal @P")].values
    assert process["outer_wall_speed"] == "100" and process["gcode_label_objects"] == "0"
    assert process["inherits"] == "Sys Process"
    assert process["compatible_printers"] == ["P 0.4"]  # its variant's machine
    process6 = outs[("process", "Normal @P 0.6")].values
    assert process6["outer_wall_speed"] == "80" and process6["wall_loops"] == "3"  # variant over shared
    assert process6["inherits"] == "Sys Process 0.6" and process6["compatible_printers"] == ["P 350 - 0.6"]


def test_explain_shows_mapped_and_native_provenance(project, capsys):
    assert cli.main(["--root", str(project), "explain", "Child @P", "filament_start_gcode"]) == 0
    out = capsys.readouterr().out
    assert "from source/printers/p.yaml: orca.filament\n" in out
    assert "over PrusaSlicer start_filament_gcode (source/printers/p.yaml: filament): ['PA=0.05']" in out


@pytest.mark.parametrize("block, message", [
    ("orca: {values: {nozle_temperature: [1]}}", "did you mean 'nozzle_temperature'"),
    ("orca: {values: {compatible_printers: [x]}}", "written by presetgen"),
    ("orca: {values: {nozzle_temperature: hot}}", "not a valid coInt"),
    ("orca: {values: {printable_height: 300}}", "not an Orca filament key"),
])
def test_bad_family_orca_values_are_source_errors(project, block, message):
    make_project(project, {**ORCA_OVERRIDES,
                           "source/filaments/a.yaml": f"Solo:\n  {block}\n  printers: {{p: {{variants: {{all: {{}}}}}}}}\n"})
    with pytest.raises(SourceError, match=message):
        load_source(project)


def test_undefined_var_in_an_orca_template_names_the_preset(project):
    make_project(project, {**ORCA_OVERRIDES, "source/filaments/a.yaml": "Solo:\n  printers: {p: {variants: {all: {}}}}\n",
                           "source/printers/p.yaml": ORCA_PRINTER.replace("ACCEL=${pa}", "ACCEL=${accel}")})
    source = load_source(project)
    with pytest.raises(ResolveError, match=r"filament_start_gcode .*Orca filament 'Solo @P'.*undefined var \$\{accel\}"):
        resolve_orca(source, resolve_all(source))


PER_NOZZLE_FILAMENT = """\
    Nz:
      vars:
        pressure_advance: {0.4: 0.05, 0.6: 0.025}
        pa: {0.4: 1500, 0.6: 2500}
      printers: {p: {variants: {"0.4": {}, "0.6": {}}}}
    """


def test_per_nozzle_vars_reach_orca_as_the_slot_value(project, capsys):
    make_project(project, {**ORCA_OVERRIDES, "source/filaments/a.yaml": PER_NOZZLE_FILAMENT})
    outs = orca_outputs(project)
    n4, n6 = outs[("filament", "Nz @P")].values, outs[("filament", "Nz @P 0.6mm")].values
    assert n4["pressure_advance"] == ["0.05"] and n4["enable_pressure_advance"] == ["1"]
    assert n6["pressure_advance"] == ["0.025"]
    assert n4["filament_start_gcode"] == ["ACCEL=1500"] and n6["filament_start_gcode"] == ["ACCEL=2500"]
    assert cli.main(["--root", str(project), "explain", "--kind", "filament", "Nz @P", "start_filament_gcode"]) == 0
    assert cli.main(["--root", str(project), "explain", "Nz @P"]) == 0
    assert "${pressure_advance} = {0.4: 0.05, 0.6: 0.025}" in capsys.readouterr().out


def test_per_nozzle_vars_in_a_slot_without_nozzle_split_the_orca_filament_per_machine(project):
    make_project(project, {**ORCA_OVERRIDES, "source/filaments/a.yaml":
                           PER_NOZZLE_FILAMENT.replace('{"0.4": {}, "0.6": {}}', "{all: {}}")})
    source = load_source(project)
    outputs = resolve_all(source)  # PrusaSlicer gets one preset with a conditional
    assert "{if nozzle_diameter[filament_extruder_id]==0.4}1500" in \
        next(o for o in outputs if o.name == "Nz @P").values["start_filament_gcode"]
    outs = {(o.kind, o.name): o for o in resolve_orca(source, outputs)}
    # Orca gets one per machine, named with the machine's slot suffix ("" for 0.4 here).
    n4, n6 = outs[("filament", "Nz @P")], outs[("filament", "Nz @P 0.6mm")]
    assert n4.values["pressure_advance"] == ["0.05"] and n4.values["filament_start_gcode"] == ["ACCEL=1500"]
    assert n6.values["pressure_advance"] == ["0.025"] and n6.values["filament_start_gcode"] == ["ACCEL=2500"]
    assert n4.values["compatible_printers"] == ["P 0.4"] and n6.values["compatible_printers"] == ["P 350 - 0.6"]
    assert n6.origins["pressure_advance"].endswith("Nz, its 0.6 entry)")
    assert cli.main(["--root", str(project), "audit", "--family", "Nz"]) == 0  # replays the split outputs


def test_a_family_output_for_the_machines_slot_beats_the_split(project):
    make_project(project, {**ORCA_OVERRIDES, "source/filaments/a.yaml":
                           PER_NOZZLE_FILAMENT.replace('{"0.4": {}, "0.6": {}}',
                                                       '{all: {name: Nz Any}, "0.6": {values: {temperature: 240}}}')})
    outs = orca_outputs(project)
    names = {name for kind, name in outs if kind == "filament"}
    assert {"Nz Any", "Nz @P 0.6mm"} <= names and "Nz Any 0.6mm" not in names  # the 0.6 output stands
    assert outs[("filament", "Nz @P 0.6mm")].values["nozzle_temperature"] == ["240"]
    assert outs[("filament", "Nz Any")].values["compatible_printers"] == ["P 0.4"]


def test_an_output_whose_nozzle_has_no_orca_machine_has_no_orca_filament(project):
    printer = ORCA_PRINTER.replace(
        '              "0.6": {name: P 350 - 0.6, inherits: Sys 0.6, values: {nozzle_type: hardened_steel}}\n', "").replace(
        '              "0.6": {name: Normal @P 0.6, inherits: Sys Process 0.6, values: {outer_wall_speed: 80}}\n', "")
    make_project(project, {**ORCA_OVERRIDES, "source/printers/p.yaml": printer})
    outs = orca_outputs(project)
    assert ("filament", "Child @P") in outs and ("filament", "Child @P 0.6mm") not in outs
    assert outs[("filament", "Derived Custom")].values["compatible_printers"] == ["P 0.4"]


NATIVE_PRINTER = """\
    id: q
    label: Q
    variants:
      "0.4": {nozzle: 0.4, suffix: " 0.4mm", condition: Q}
    orca:
      machine:
        values: {retract_lift_below: 7}
        variants:
          "0.4": {name: Q 0.4mm, inherits: Sys Q, values: {nozzle_type: hardened_steel}}
      process: {variants: {"0.4": {name: Normal @Q, inherits: Sys Process}}}
    """


def test_a_printer_without_printer_presets_gets_native_orca_machines(project):
    make_project(project, {**ORCA_OVERRIDES, "source/printers/q.yaml": NATIVE_PRINTER})
    outs = orca_outputs(project)
    q = outs[("machine", "Q 0.4mm")]
    assert q.ps is None and q.values == {"retract_lift_below": ["7"], "nozzle_type": ["hardened_steel"],
                                         "inherits": "Sys Q"}
    assert outs[("process", "Normal @Q")].values["compatible_printers"] == ["Q 0.4mm"]
    assert cli.main(["--root", str(project), "audit", "--kind", "printer"]) == 0


def test_a_printer_with_printer_presets_needs_one_per_orca_machine(project):
    printer = ORCA_PRINTER.replace('"0.4": {name: P 0.4, inherits: Sys 0.4}',
                                   '"0.4": {name: P 0.4, inherits: Sys 0.4}\n              all: {name: P any, inherits: Sys}')
    printer = printer.replace('"0.4": {name: Normal @P, inherits: Sys Process}',
                              '"0.4": {name: Normal @P, inherits: Sys Process}\n              all: {name: Normal any, inherits: Sys}')
    printer = printer.replace("          all:\n            suffix: \"\"\n",
                              "          all:\n            nozzle: 0.5\n            suffix: \"\"\n")
    make_project(project, {**ORCA_OVERRIDES, "source/printers/p.yaml": printer})
    source = load_source(project)
    with pytest.raises(ResolveError, match="orca.machine.variants.all: there is no PrusaSlicer printer preset"):
        resolve_orca(source, resolve_all(source))


# --- build and diff ---------------------------------------------------------------------------------

def test_build_writes_both_targets_and_the_manifest_keeps_them_apart(project):
    r = run(project)
    assert r.ok
    m = manifest(project)
    assert set(m) == {"prusaslicer", "orca"}
    assert sorted(m["orca"]) == sorted(f"orca/user/default/{k}/{n}.json" for k, n in [
        ("machine", "P 0.4"), ("machine", "P 350 - 0.6"), ("filament", "Child @P"), ("filament", "Child @P 0.6mm"),
        ("filament", "Derived Custom"), ("process", "Normal @P"), ("process", "Normal @P 0.6")])
    text = (project / CHILD).read_text()
    doc = json.loads(text)
    assert text.startswith('{\n\t"chamber_minimal_temperature": [\n\t\t"0"\n\t],') and text.endswith("}\n")
    assert list(doc) == sorted(doc)
    assert (doc["from"], doc["name"], doc["inherits"]) == ("User", "Child @P", "")
    # One target only: the other target's manifest entries stay.
    (project / "ps/filament/Child @P.ini").write_text("edited")
    r = run(project, targets=("orca",))
    assert r.ok and manifest(project)["prusaslicer"] == m["prusaslicer"]
    assert (project / "ps/filament/Child @P.ini").read_text() == "edited"


def test_orca_equivalence_ignores_keys_orca_adds_on_save(project):
    run(project)
    doc = json.loads((project / CHILD).read_text())
    doc.update({"filament_settings_id": ["Child @P"], "activate_air_filtration": ["0"], "version": "2.4.2.1"})
    doc["nozzle_temperature"] = "225"  # same value, the other shape
    (project / CHILD).write_text(json.dumps(doc, indent=4))
    r = run(project)
    assert r.ok and CHILD in r.written  # equivalent: overwritten with the generated file
    assert "filament_settings_id" not in json.loads((project / CHILD).read_text())


def test_orca_drift_is_reported_with_where_it_comes_from(project, capsys):
    run(project)
    doc = json.loads((project / CHILD).read_text())
    doc["pressure_advance"] = ["0.031"]  # a calibration result saved in Orca
    doc["filament_flow_ratio"] = ["0.95"]
    del doc["nozzle_temperature"]
    (project / CHILD).write_text(json.dumps(doc, indent="\t"))
    r = run(project)
    assert not r.ok and list(r.drift) == [CHILD]
    assert [(d.key, d.a, d.b) for d in r.drift[CHILD]] == [
        ("filament_flow_ratio", ["0.95"], ["1"]), ("nozzle_temperature", ABSENT, ["225"]),
        ("pressure_advance", ["0.031"], ["0"])]
    assert cli.main(["--root", str(project), "diff", "--target", "orca", "Child @P"]) == 1
    out = capsys.readouterr().out
    assert "  filament_flow_ratio: disk ['0.95'] | source ['1']\n      from PrusaSlicer extrusion_multiplier " \
           "(PrusaSlicer built-in default)\n" in out
    assert "  nozzle_temperature: disk (absent) | source ['225']\n      from PrusaSlicer temperature " \
           "(source/filaments/a.yaml: Child.printers.p.variants.0.4)\n" in out
    assert "      from var pressure_advance (not set)\n" in out
    assert cli.main(["--root", str(project), "diff", "--target", "prusaslicer"]) == 0


def test_stale_orca_files_are_deleted_only_from_the_manifest(project):
    run(project)
    unmanaged = project / "orca/user/default/filament/Mine @P.json"
    unmanaged.write_text("{}\n")
    base = project / "orca/user/default/filament/base/Template.json"
    base.parent.mkdir()
    base.write_text("{}\n")
    without_06 = ORCA_FILAMENTS.replace('                "0.6": {}\n', "")
    make_project(project, {**ORCA_OVERRIDES, "source/filaments/a.yaml": without_06})
    r = run(project)
    assert r.ok and set(r.deleted) == {"orca/user/default/filament/Child @P 0.6mm.json",
                                       "ps/filament/Child @P 0.6mm.ini"}
    assert unmanaged.read_text() == "{}\n" and base.read_text() == "{}\n"
    assert cli.main(["--root", str(project), "status"]) == 0


def test_machine_maps_only_printer_keys_the_source_sets(project):
    outs = orca_outputs(project)
    p04, p06 = outs[("machine", "P 0.4")].values, outs[("machine", "P 350 - 0.6")].values
    assert p04["gcode_flavor"] == "klipper" and p04["nozzle_diameter"] == ["0.4"]  # set in p.yaml
    assert "retraction_length" not in p04 and "z_offset" not in p04  # built-in defaults: the Orca parent's apply
    assert p06["retraction_length"] == ["0.8"]  # from the `base` system printer, so set
    assert outs[("filament", "Child @P")].values["filament_diameter"] == ["1.75"]  # filaments: everything


HOST = {"host_type": "octoprint", "print_host": "10.0.0.9", "printhost_apikey": "SECRET-KEY"}
MACHINE = "orca/user/default/machine/P 0.4.json"


def test_print_host_settings_survive_a_rebuild_and_never_show(project, capsys):
    run(project)
    path = project / MACHINE
    doc = json.loads(path.read_text())
    doc.update(HOST)  # configured in Orca, which re-saves the file
    path.write_text(json.dumps(doc, indent=4))
    r = run(project)
    assert r.ok and MACHINE in r.written
    kept = json.loads(path.read_text())
    assert {k: kept[k] for k in HOST} == HOST and path.read_text().startswith("{\n\t")
    assert manifest(project)["orca"][MACHINE] == build.sha256(path.read_bytes())
    r = run(project)  # no source change: nothing to do
    assert r.ok and MACHINE in r.unchanged and not r.written
    make_project(project, {**ORCA_OVERRIDES,
                           "source/printers/p.yaml": ORCA_PRINTER.replace("retract_lift_below: 5", "retract_lift_below: 6")})
    r = run(project)  # a source change rewrites the file and keeps the host
    assert r.ok and MACHINE in r.written and json.loads(path.read_text())["printhost_apikey"] == "SECRET-KEY"
    capsys.readouterr()
    for args in (["diff"], ["status"], ["build", "--out", str(project / "staging")]):
        assert cli.main(["--root", str(project), *args]) == 0
    assert "SECRET" not in capsys.readouterr().out
    assert "printhost_apikey" not in (project / "staging" / MACHINE).read_text()  # staging is the source only


def test_print_host_keys_cannot_come_from_the_source(project):
    make_project(project, {**ORCA_OVERRIDES,
                           "source/printers/p.yaml": ORCA_PRINTER.replace("{retract_lift_below: 5}", "{print_host: x}")})
    with pytest.raises(SourceError, match="print-host setting"):
        load_source(project)
    with pytest.raises(MappingError, match="print-host setting"):
        parse_mapping({"printer": [{"from": "print_host", "to": "print_host"}]}, load_schema(), ORCA, "test")


def test_existing_different_orca_file_is_refused_until_forced(project):
    path = project / CHILD
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"inherits": "Old", "name": "Child @P", "from": "User", "version": "2.1.1.0"}))
    r = run(project, targets=("orca",))
    assert list(r.refused) == [CHILD] and json.loads(path.read_text())["inherits"] == "Old"
    assert run(project, force=True, targets=("orca",)).ok and json.loads(path.read_text())["inherits"] == ""


def test_validate_orca_statically(project, capsys):
    run(project)
    system = project / "orca" / "system" / "Sys" / "machine"
    system.mkdir(parents=True)
    for name in ("Sys 0.4", "Sys 0.6"):
        (system / f"{name}.json").write_text(json.dumps({"name": name}))
    assert cli.main(["--root", str(project), "validate", "--target", "orca"]) == 1
    out = capsys.readouterr().out
    assert "Normal @P.json: inherits 'Sys Process': no such Orca system process preset" in out
    assert "Normal @P 0.6.json: inherits 'Sys Process 0.6': no such Orca system process preset" in out
    assert "orca static check: 7 presets, 2 problems" in out


def test_real_source_orca_outputs_pass_the_static_checks():
    if not (REPO / "source" / "presetgen.yaml").exists():
        pytest.skip("no source/")
    source = load_source(REPO)
    generated = build.generate(source, resolve_all(source), ("orca",))
    assert orca_checks(source, generated) == []
    names = {Path(g.rel).name for g in generated}
    assert len(generated) == 85
    assert {"Voron 0.4mm.json", "Voron 0.6mm.json", "Normal @Voron 0.4mm.json", "Normal @Voron 0.6mm.json",
            "XL 0.4mm.json", "XL HF0.6mm.json", "Calibration @XL 0.4mm.json", "Calibration @XL HF0.6mm.json",
            "PLA @XL 0.4mm.json", "PLA @XL HF0.6mm.json", "Mk3 0.4mm.json", "Mk3 0.6mm.json",
            "Calibration @Mk3 0.4mm.json", "Calibration @Mk3 0.6mm.json", "PLA @Mk3 0.4mm.json",
            "PLA @Mk3 0.6mm.json", "TPU @Mk3.json"} <= names
    for g in generated:
        assert "SET_PRESSURE_ADVANCE" not in g.text
        if g.output.kind == "filament":  # Orca sets pressure advance itself
            assert "M572" not in g.text and "M900" not in g.text, g.rel


# --- the harvester ---------------------------------------------------------------------------

PRINT_CONFIG = """
static t_config_enum_values s_keys_map_GCodeFlavor { {"marlin", gcfMarlin}, {"klipper", gcfKlipper}%s };
const std::vector<std::string> filament_extruder_override_keys = { "filament_retraction_length" };
void PrintConfigDef::init_fff_params() {
    def = this->add("gcode_flavor", coEnum);
    def->enum_keys_map = &ConfigOptionEnum<GCodeFlavor>::get_enum_values();
    def = this->add("retraction_length", coFloats);
    def = this->add("outer_wall_speed", %s);
    %s
    for (const AxisDefault &axis : axes) {
        def = this->add("machine_max_speed_" + axis.name, coFloats);
        def = this->add("machine_max_acceleration_" + axis.name, coFloats);
        def = this->add("machine_max_jerk_" + axis.name, coFloats);
    }
    for (auto& opt_key : filament_extruder_override_keys) { def = this->add_nullable(opt_key, it_opt->second.type); }
    m_extruder_option_keys = { "retraction_length" };
}
"""
PRESET = """
static std::vector<std::string> s_Preset_print_options { "outer_wall_speed", "old_key" };
static std::vector<std::string> s_Preset_filament_options { "filament_retraction_length" };
static std::vector<std::string> s_Preset_machine_limits_options { "machine_max_speed_x" };
static std::vector<std::string> s_Preset_printer_options { "gcode_flavor" };
"""


def test_harvest_keeps_what_every_version_agrees_on(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new" / "src" / "libslic3r"
    old.mkdir()
    new.mkdir(parents=True)
    (old / "PrintConfig.cpp").write_text(PRINT_CONFIG % ("", "coFloat", 'def = this->add("old_key", coBool);'))
    (new / "PrintConfig.cpp").write_text(PRINT_CONFIG % (', {"reprap", gcfReprap}', "coFloats", ""))
    for d in (old, new):
        (d / "Preset.cpp").write_text(PRESET)
    h = harvest_orca([("old", old), ("new", tmp_path / "new")])
    assert not h.problems
    assert h.data["sources"] == ["old", "new"]
    assert h.data["options"] == {
        "filament_retraction_length": {"type": "coFloats", "nullable": True, "kinds": ["filament"]},
        "gcode_flavor": {"type": "coEnum", "nullable": False, "kinds": ["machine"], "enum": ["klipper", "marlin"]},
        "machine_max_speed_x": {"type": "coFloats", "nullable": False, "kinds": ["machine"]},
        "outer_wall_speed": {"type": "coFloat", "nullable": False, "kinds": ["process"], "later_type": "coFloats"},
        "retraction_length": {"type": "coFloats", "nullable": False, "kinds": ["machine"]},
    }
    assert "old_key: dropped, not defined in every version" in h.report


def test_committed_table_matches_a_fresh_harvest():
    """Set PRESETGEN_ORCA_SOURCES like the command's arguments, e.g. "v2.4=~/src/orca-2.4 main=~/src/orca"."""
    spec = os.environ.get("PRESETGEN_ORCA_SOURCES")
    if not spec:
        pytest.skip("PRESETGEN_ORCA_SOURCES not set (Orca source checkouts to harvest)")
    h = harvest_orca(parse_sources(spec.split()))
    assert to_json_text(h.data) == ORCA_SCHEMA_PATH.read_text()


def test_process_variants_must_match_the_machines(project):
    printer = ORCA_PRINTER.replace(
        '              "0.6": {name: Normal @P 0.6, inherits: Sys Process 0.6, values: {outer_wall_speed: 80}}\n', "")
    make_project(project, {**ORCA_OVERRIDES, "source/printers/p.yaml": printer})
    with pytest.raises(SourceError, match=r"orca.process.variants: must name the same variants as machine.variants"):
        load_source(project)
