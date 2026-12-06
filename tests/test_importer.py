from presetgen import build
from presetgen.importer import import_variant, import_yaml
from presetgen.presetfile import equivalent, read_preset
from presetgen.resolve import resolve_all
from presetgen.source import load_source

from fixture_project import FILES, make_project


def staged(root):
    """Build the fixture project into root/out and return (source, out dir)."""
    source = load_source(make_project(root))
    build.write_tree(root / "out", build.generate(source, resolve_all(source)))
    return source, root / "out" / "ps"


def test_import_records_only_what_differs_from_the_layers_below(tmp_path):
    source, out = staged(tmp_path)
    v = import_variant(source, out / "filament/Child @P.ini", "Child", "p", "0.4")
    assert v == {"values": {"temperature": 225}}  # same name, same notes, the rest comes from below
    v = import_variant(source, out / "printer/P 0.6.ini", None, "p", "0.6", base="Sys Printer")
    assert v == {"name": "P 0.6", "base": "Sys Printer", "values": {"nozzle_diameter": 0.6}}


def test_imported_yaml_round_trips(tmp_path):
    source, out = staged(tmp_path)
    path = out / "filament/Derived Custom.ini"
    lines = [("end_filament_gcode = echo ${literal}" if line.startswith("end_filament_gcode =") else line)
             for line in path.read_text().splitlines()]
    path.write_text("\n".join(lines) + "\n")
    text = import_yaml(source, path, "Imported", "p", "all", base="Old PLA")
    assert text.startswith("Imported:\n  printers:\n    p:\n      variants:\n        all:\n          name: Derived Custom\n")
    assert "$${literal}" in text
    a_yaml = FILES["source/filaments/a.yaml"].split("        Derived:")[0]
    root2 = make_project(tmp_path / "again", {"source/filaments/a.yaml": a_yaml,
                                              "source/filaments/imported.yaml": text})
    (o,) = [o for o in resolve_all(load_source(root2)) if o.name == "Derived Custom"]
    assert o.values["end_filament_gcode"] == "echo ${literal}"
    assert equivalent("filament", read_preset(path).values, o.values)


def test_import_with_a_template_whose_var_the_variant_must_set(tmp_path):
    # The printer layer has a template but no var: here only Root defines `pa`. Importing
    # into a new family must not fail on the layer below; the value comes out literal.
    p_yaml = FILES["source/printers/p.yaml"].replace("          vars: {pa: 0.04}\n", "")
    a_yaml = FILES["source/filaments/a.yaml"].split("        Derived:")[0]
    root = make_project(tmp_path, {"source/printers/p.yaml": p_yaml, "source/filaments/a.yaml": a_yaml})
    source = load_source(root)
    build.write_tree(tmp_path / "out", build.generate(source, resolve_all(source)))
    v = import_variant(source, tmp_path / "out/ps/filament/Child @P.ini", "New", "p", "0.4")
    assert v["values"]["start_filament_gcode"] == "PA=0.05"
