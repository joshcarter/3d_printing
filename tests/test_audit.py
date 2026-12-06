"""`presetgen audit` (redundant values, spread, departures, history) and the Prusa-update notice."""

import json
from textwrap import dedent

import pytest

from presetgen import audit, build, cli
from presetgen.resolve import resolve_all
from presetgen.source import load_source
from presetgen.vendor import SystemPresets, find_history_bundles, load_bundle, version_key

from fixture_project import BUNDLE, FILES, make_project
from test_orca import ORCA_OVERRIDES

FILAMENTS = """\
    Root:
      vars: {pa: 0.05, unused: 1}
      values: {temperature: 210, filament_type: PETG}
    Child:
      like: Root
      values: {first_layer_temperature: 215, filament_type: PETG}
      printers:
        p:
          values: {temperature: 220}
          variants:
            "0.4":
              values: {temperature: 220}
            "0.6": {values: {temperature: 230}}
    Derived:
      values: {filament_cost: 7}
      printers:
        p:
          base: Old PLA
          values: {bed_temperature: 70, filament_cost: 8}
          variants:
            all:
              name: Derived Custom
              values: {bed_temperature: 70, filament_cost: 7, temperature: 205, compatible_printers_condition: mine}
    """


def redundant(root, **kw):
    a = audit.run_audit(load_source(root), **kw)
    return {r.site.location: r for b in a.blocks for r in b.redundant}


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path, {"source/filaments/a.yaml": FILAMENTS})


def test_copies_of_a_lower_layer_are_redundant(project):
    found = redundant(project)
    a = "source/filaments/a.yaml"
    # The child repeats the parent; the variant repeats its printer block.
    assert found[f"{a}: Child.values.filament_type"].suppliers == {
        f"{a}: Root": ["Child @P", "Child @P 0.6mm"]}
    assert found[f"{a}: Child.printers.p.variants.0.4.values.temperature"].suppliers == {
        f"{a}: Child.printers.p": ["Child @P"]}
    # Still needed: Child @P takes the block's value once the variant's copy is gone.
    assert f"{a}: Child.printers.p.values.temperature" not in found
    assert f"{a}: Root.vars.unused" in found and found[f"{a}: Root.vars.unused"].suppliers == {
        audit.UNUSED_VAR: ["Child @P", "Child @P 0.6mm"]}
    assert f"{a}: Root.vars.pa" not in found  # used by the printer's start gcode (undefined without it)


def test_two_copies_are_never_both_listed(project):
    """Block and variant both set bed_temperature 70 (one variant): only the variant copy goes."""
    found = redundant(project)
    a = "source/filaments/a.yaml"
    assert f"{a}: Derived.printers.p.variants.all.values.bed_temperature" in found
    assert f"{a}: Derived.printers.p.values.bed_temperature" not in found


def test_deletions_found_to_a_fixed_point(project):
    """family 7, block 8, variant 7: the block is overridden everywhere, and then the variant
    equals the family value; both go, the family value stays."""
    found = redundant(project)
    a = "source/filaments/a.yaml"
    block = found[f"{a}: Derived.printers.p.values.filament_cost"]
    variant = found[f"{a}: Derived.printers.p.variants.all.values.filament_cost"]
    assert block.overridden and not variant.overridden
    assert block.suppliers == variant.suppliers == {f"{a}: Derived": ["Derived Custom"]}
    assert f"{a}: Derived.values.filament_cost" not in found


def test_value_equal_to_the_base_is_redundant_and_supplied_by_it(project):
    found = redundant(project)
    r = found["source/filaments/a.yaml: Derived.printers.p.variants.all.values.temperature"]
    assert r.suppliers == {"base 'Old PLA' (= 'Sys PLA'), Test 1.0.0": ["Derived Custom"]}


def test_all_listed_deletions_together_change_nothing(project):
    source = load_source(project)
    before = {o.name: o.values for o in resolve_all(source)}
    found = audit.run_audit(source)
    gone = [r.site for b in found.blocks for r in b.redundant]
    assert len(gone) >= 6
    for s in gone:
        (s.layer.vars if s.slot == "vars" else s.layer.values).pop(s.key)
    assert {o.name: o.values for o in resolve_all(source)} == before


def test_each_block_is_safe_on_its_own(tmp_path):
    """defaults 5 < printer 0.6 sub-layer 4 < Normal 5. Once the printer's 4 is gone, Normal's 5
    would look redundant, but Normal's list must also be safe while the printer file keeps its 4."""
    root = make_project(tmp_path, {
        "source/defaults.yaml": "filament:\n  values: {filament_cost: 10}\nprint:\n  values: {perimeters: 5}\n",
        "source/printers/p.yaml": dedent(FILES["source/printers/p.yaml"]) + "print:\n  variants:\n"
                                  "    \"0.6\": {values: {perimeters: 4}}\n",
        "source/prints/b.yaml": """\
            Normal:
              values: {layer_height: 0.2, perimeters: 5}
              printers:
                p:
                  variants:
                    "0.6": {values: {layer_height: 0.3}}
            Other:
              printers:
                p:
                  variants:
                    "0.4": {}
            """,
    })
    found = redundant(root)
    assert "source/printers/p.yaml: print.variants.0.6.values.perimeters" in found
    assert "source/prints/b.yaml: Normal.values.perimeters" not in found
    assert "source/defaults.yaml: print.values.perimeters" not in found  # Other @P 0.4 uses it


def test_orca_output_counts(tmp_path):
    """A printer value equal to PrusaSlicer's default is redundant for PrusaSlicer, but an Orca
    machine only gets the keys the source sets, so with Orca output it is not."""
    old, new = "values: {nozzle_diameter: 0.4}", "values: {nozzle_diameter: 0.4, retract_length: 2}"
    key = "source/printers/p.yaml: printer.variants.0.4.values.retract_length"
    root = make_project(tmp_path / "plain", {"source/printers/p.yaml": FILES["source/printers/p.yaml"].replace(old, new)})
    assert redundant(root)[key].suppliers == {"PrusaSlicer built-in default": ["P 0.4"]}
    orca_printer = ORCA_OVERRIDES["source/printers/p.yaml"].replace(old, new)
    root = make_project(tmp_path / "orca", {**ORCA_OVERRIDES, "source/printers/p.yaml": orca_printer})
    assert key not in redundant(root)


def test_selection_and_spread(project):
    a = audit.run_audit(load_source(project), families=["Child"])
    assert [b.group.name for b in a.blocks] == ["Child"]
    b = a.blocks[0]
    assert ("temperature", [220, 230]) in b.spread
    assert all(not audit.constructed(k) for k, _ in b.spread)
    assert b.parent == "Root" and b.parent_slots == []  # Root generates nothing itself
    a = audit.run_audit(load_source(project), names=["Derived Custom"])
    assert [b.group.name for b in a.blocks] == ["Derived"]
    with pytest.raises(audit.SourceError, match="Nope"):
        audit.run_audit(load_source(project), names=["Nope"])


def test_like_differences():
    class O:
        def __init__(self, printer, variant, **values):
            self.kind, self.printer, self.variant, self.values = "filament", printer, variant, values
    slots, rows = audit.like_differences([O("p", "0.4", temperature=220, bed_temperature=60), O("q", "x", temperature=1)],
                                         [O("p", "0.4", temperature=210, bed_temperature=60)])
    assert slots == ["p/0.4"] and rows == [("temperature", [(210, 220)])]


def test_short_keeps_equal_and_different_visible():
    long_a, long_b = "x" * 100, "x" * 99 + "y"
    assert audit.short(long_a) == audit.short("x" * 100) != audit.short(long_b)
    assert len(audit.short(long_a)) <= 24 and "100ch" in audit.short(long_a)
    assert audit.short("") == "''" and audit.short([1, 2.5]) == "1,2.5" and audit.short("a\nb") == "a\\nb"


# --- departures and history ------------------------------------------------------------------

OLD_BUNDLE = """\
[vendor]
name = Test
config_version = 0.9.0

[filament:*common*]
temperature = 215
bed_temperature = abc
inherits = *gone*

[filament:Old PLA]
inherits = *common*
filament_cost = 7
"""


def test_departures_and_history(project, tmp_path):
    hist = tmp_path / "hist"
    (hist / "repo" / "Test").mkdir(parents=True)
    (hist / "repo" / "Test" / "0.9.0.ini").write_text(OLD_BUNDLE)  # old name, bad value, unknown parent
    (hist / "repo" / "Test" / "0.8.0.ini").write_text(OLD_BUNDLE.replace("0.9.0", "0.8.0")
                                                      .replace("Old PLA", "Something else"))
    (hist / "repo" / "Test" / "0.7.0.ini").write_text("[vendor]\n[x]\n[x]\n")  # unreadable
    (hist / "snap" / "vendor").mkdir(parents=True)
    (hist / "snap" / "vendor" / "Test.ini").write_text(BUNDLE)  # same version as installed
    (hist / "repo" / ".git").mkdir()
    (hist / "repo" / ".git" / "Test.ini").write_text(OLD_BUNDLE)  # never searched

    a = audit.run_audit(load_source(project), families=["Derived"], history_paths=[hist])
    h = a.history
    assert (h.read, h.unreadable, h.not_older, h.missing) == (2, 1, 1, 1)
    assert h.versions == {"Test": ["0.8.0", "0.9.0"]}
    deps = {d.key: d for d in a.blocks[0].departures["Derived Custom"]}
    # filament_cost 7 equals Sys PLA's value in 0.9.0 (then named Old PLA); bed 70 never was Prusa's.
    cost = deps["filament_cost"]
    assert (cost.ours, cost.prusa, cost.old_version) == (7, 0, "0.9.0")
    assert cost.where == "source/filaments/a.yaml: Derived.printers.p.variants.all.values.filament_cost"
    assert deps["bed_temperature"].old_version is None
    assert "temperature" not in deps  # equal to the base
    assert deps["bed_temperature"].where == "source/filaments/a.yaml: Derived.printers.p.variants.all.values.bed_temperature"
    assert "compatible_printers_condition" not in deps and "filament_notes" not in deps and "inherits" not in deps
    text = "\n".join(audit.format_audit(a))
    assert "= Prusa 0.9.0" in text and "history: 2 older bundles read (Test 0.8.0 to 0.9.0)" in text


def test_old_bundles_resolve_only_when_tolerant(tmp_path):
    path = tmp_path / "Test" / "0.9.0.ini"
    path.parent.mkdir()
    path.write_text(OLD_BUNDLE)
    presets = SystemPresets([load_bundle(path, "Test")])
    with pytest.raises(Exception, match="gone"):
        presets.resolve("filament", "Old PLA")
    r = presets.resolve("filament", "Old PLA", tolerant=True)
    assert r.values["temperature"] == 215 and r.keys == {"temperature", "filament_cost"}
    assert find_history_bundles([tmp_path], {"Test"}) == [path]
    assert find_history_bundles([tmp_path], {"Other"}) == []


def test_version_order():
    versions = ["1.2.0", "1.2.0-alpha1", "1.10.0", "1.2.0-beta0", "1.2.0-alpha10", "0.9.0", "junk"]
    assert sorted(versions, key=version_key) == [
        "junk", "0.9.0", "1.2.0-alpha1", "1.2.0-alpha10", "1.2.0-beta0", "1.2.0", "1.10.0"]


def test_cli_audit_and_summary(project, capsys):
    assert cli.main(["--root", str(project), "audit", "--family", "Child"]) == 0
    out = capsys.readouterr().out
    assert "=== source/filaments/a.yaml: Child ===" in out
    assert "  source/filaments/a.yaml: Child.values.filament_type = PETG\n      instead: source/filaments/a.yaml: Root\n" in out
    assert cli.main(["--root", str(project), "audit", "--summary", "--kind", "filament"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].split() == ["block", "explicit", "redundant", "departures", "=", "old", "Prusa"]
    assert out[1].startswith("source/filaments/a.yaml: Derived")  # most redundant first
    assert out[-1].startswith("total: ")


# --- the Prusa-update notice and `diff` annotation ---------------------------------------------

def _set_version(root, version, temperature=205):
    path = root / "ps" / "vendor" / "Test.ini"
    path.write_text(BUNDLE.replace("config_version = 1.0.0", f"config_version = {version}")
                    .replace("temperature = 205", f"temperature = {temperature}"))


def test_notice_after_a_prusa_update(tmp_path, capsys):
    root = make_project(tmp_path)
    assert cli.main(["--root", str(root), "build"]) == 0
    capsys.readouterr()
    _set_version(root, "1.0.1", temperature=200)
    assert cli.main(["--root", str(root), "diff"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("Prusa profiles changed since the last build: Test 1.0.0 -> 1.0.1\n")
    # Derived takes temperature from its base: the change is marked as Prusa's.
    assert "ps/filament/Derived Custom.ini:\n  temperature: disk 205 | source 200\n      (from base: Old PLA)\n" in out
    assert cli.main(["--root", str(root), "status"]) == 0
    assert "Prusa profiles changed since the last build: Test 1.0.0 -> 1.0.1" in capsys.readouterr().out
    assert cli.main(["--root", str(root), "build"]) == 0
    assert "Prusa profiles changed" in capsys.readouterr().out
    assert cli.main(["--root", str(root), "diff"]) == 0
    assert "Prusa profiles changed" not in capsys.readouterr().out


def test_notice_with_old_manifests(tmp_path):
    root = make_project(tmp_path)
    source = load_source(root)
    build.build_targets(source, build.generate(source, resolve_all(source)))
    path = root / build.MANIFEST
    data = json.loads(path.read_text())
    _set_version(root, "1.0.1")
    source = load_source(root)
    assert build.prusa_update_notice(source) == "Prusa profiles changed since the last build: Test 1.0.0 -> 1.0.1"
    del data["vendor_bundles"]  # a manifest from before the field: no notice
    path.write_text(json.dumps(data))
    assert build.prusa_update_notice(source) is None
    data["vendor_bundles"] = {"Test": "1.0.0", "Gone": "3"}  # the old flat form
    path.write_text(json.dumps(data))
    assert build.prusa_update_notice(source) == "Prusa profiles changed since the last build: Test 1.0.0 -> 1.0.1"
    # Building only the Orca target keeps the PrusaSlicer record (and its notice).
    build.build_targets(source, build.generate(source, resolve_all(source), ("orca",)), targets=("orca",))
    assert json.loads(path.read_text())["vendor_bundles"] == {"prusaslicer": {"Gone": "3", "Test": "1.0.0"},
                                                               "orca": {}}
    assert build.prusa_update_notice(source) is not None


def test_print_host_settings_are_never_shown(tmp_path):
    printer = FILES["source/printers/p.yaml"].replace(
        "values: {gcode_flavor: klipper}", "values: {gcode_flavor: klipper, print_host: SECRET-HOST, host_type: octoprint}")
    root = make_project(tmp_path, {"source/printers/p.yaml": printer})
    text = "\n".join(audit.format_audit(audit.run_audit(load_source(root))))
    assert "SECRET-HOST" not in text and "octoprint" not in text
    assert "printer.values.print_host = (print-host setting, not shown)" in text or "print_host" not in text
