"""A small, complete presetgen project in a tmp dir (source YAML + a tiny vendor bundle)."""

from pathlib import Path
from textwrap import dedent

BUNDLE = """\
[vendor]
name = Test
config_version = 1.0.0

[filament:*common*]
temperature = 205
bed_temperature = 60
filament_type = PLA
filament_notes = "system notes"
compatible_printers_condition = printer_model=="SYS"

[filament:Sys PLA]
inherits = *common*
renamed_from = "Old PLA"

[printer:Sys Printer]
printer_model = MODEL
nozzle_diameter = 0.4
printer_notes = "PRINTER_SYS"
retract_length = 0.8
"""

FILES = {
    "source/presetgen.yaml": """\
        prusaslicer:
          dir: ps
          vendor_bundles: [vendor/Test.ini]
        """,
    "source/defaults.yaml": """\
        filament:
          values: {filament_cost: 10, bed_temperature: 50}
        """,
    "source/printers/p.yaml": """\
        id: p
        label: P
        variants:
          "0.4":
            nozzle: 0.4
            suffix: ""
            condition: printer_notes=~/.*PRINTER_P.*/ and nozzle_diameter[0]==0.4
          "0.6":
            nozzle: 0.6
            suffix: " 0.6mm"
            condition: {filament: F06, print: P06}
          all:
            suffix: ""
        filament:
          vars: {pa: 0.04}
          values:
            start_filament_gcode: "PA=${pa}"
            bed_temperature: 55
          variants:
            "0.6":
              values: {filament_max_volumetric_speed: 20}
        printer:
          notes: |
            PRINTER_P
          values: {gcode_flavor: klipper}
          variants:
            "0.4":
              name: P 0.4
              values: {nozzle_diameter: 0.4}
            "0.6":
              name: P 0.6
              base: Sys Printer
              values: {nozzle_diameter: 0.6}
        """,
    "source/filaments/a.yaml": """\
        Root:
          vars: {pa: 0.05}
          values: {temperature: 210, filament_type: PETG}
        Child:
          like: Root
          notes: child notes
          values: {first_layer_temperature: 215}
          printers:
            p:
              values: {temperature: 220}
              variants:
                "0.4":
                  values: {temperature: 225}
                  calibration: {temp: 2026-05-02, pa: true}
                "0.6": {}
        Derived:
          printers:
            p:
              base: Old PLA
              variants:
                all:
                  name: Derived Custom
                  values: {compatible_printers_condition: mine}
        """,
    "source/prints/b.yaml": """\
        Normal:
          values: {layer_height: 0.2}
          printers:
            p:
              variants:
                "0.6": {values: {layer_height: 0.3}}
        """,
}


def make_project(root: Path, overrides: dict[str, str | None] | None = None) -> Path:
    """Write the fixture project under root; overrides replace (or with None, remove) files."""
    files = {**FILES, **(overrides or {})}
    for rel, text in files.items():
        if text is None:
            continue
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(text))
    bundle = root / "ps" / "vendor" / "Test.ini"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    bundle.write_text(BUNDLE)
    return root
