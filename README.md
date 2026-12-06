# 3D printing settings

Slicer settings for the Voron 2.4 350, the Prusa XL and the Prusa MK3S (see
`CLAUDE.md` for the printers themselves).

## presetgen

The filament, print and printer presets for those three printers are generated.
The source of truth is hand-edited YAML under `source/`; `presetgen` compiles it into
PrusaSlicer 2 preset files in `prusaslicer_settings/`. The YAML says "this preset is
like that one, with these changes", so a value lives in one place instead of being
copied into every material x printer x nozzle combination. Calibration status goes
into each preset's notes. For the Voron it also writes OrcaSlicer presets (used for
calibration prints) into `orcaslicer_presets/user/default/`; see "OrcaSlicer output".
PrusaSlicer 3 output is planned.

Run it with `uv run presetgen <command>` from anywhere in the repo.

### What is in `source/`

```
source/
  presetgen.yaml          where output goes; which Prusa vendor bundles `base:` names come from
  printers/voron.yaml     nozzle slots, layers under every Voron filament/print preset, Voron printer presets,
                          and the `orca:` block (Orca machines, Orca filament layer, the Orca process)
  printers/xl.yaml        nozzle slots, layer under every XL filament preset (no printer presets: XL uses Prusa's)
  printers/mk3.yaml       nozzle slots, layer under every Mk3 print preset, Mk3 printer presets
  filaments/*.yaml        filament families, grouped by material (pla, petg, abs_asa, nylon, flexible, other)
  prints/*.yaml           print families (everyday, functional)
  defaults.yaml           optional; layers under every preset of a kind on every printer (none yet)
  manifest.json           written by `build`: what it generated last time (do not edit)
```

`presetgen/schema/prusaslicer.json` lists every PrusaSlicer key, its type and default. It
is machine-written (see "After a PrusaSlicer update"). `presetgen/schema/orca.json` does
the same for OrcaSlicer keys, and `presetgen/orca_map.yaml` says which PrusaSlicer key
becomes which Orca key.

### Source format

A filament or print file is a set of **families**. A family has `values` that apply
everywhere, and one block per printer it is used on. Each printer block lists the
**variants** (nozzle slots, declared in the printer file) to generate a preset for.
One preset comes out per family x printer x variant. Excerpt from
`source/filaments/abs_asa.yaml`:

```yaml
ASA:
  values:
    bed_temperature: 105
    filament_type: ASA
    first_layer_temperature: 260
    temperature: 260
    # ... (more values)
  printers:
    voron:
      vars: {pressure_advance: 0.04, max_accel: 3000}
      values:
        extrusion_multiplier: 0.9
        max_fan_speed: 30
        # ...
      variants:
        '0.4':
          values:
            filament_max_volumetric_speed: 11
        '0.6':
          values:
            filament_max_volumetric_speed: 14
    mk3:
      values:
        extrusion_multiplier: 0.95
        # ...
      variants:
        all: {}

ASA-CF:
  like: ASA
  values:
    filament_abrasive: true
    first_layer_temperature: 265
    temperature: 265
  printers:
    voron:
      vars: {max_accel: 2000}
      variants:
        '0.4': {}
        '0.6': {}
```

This generates `ASA @Voron`, `ASA @Voron 0.6mm`, `ASA @Mk3`, `ASA-CF @Voron` and
`ASA-CF @Voron 0.6mm`. ASA-CF gets everything from ASA except the four things it sets.

- Names default to `<Family> @<printer label><variant suffix>` (labels and suffixes
  are in the printer file). Give `name:` on a variant to override it. Preset names must
  not change: 3MF projects refer to them.
- Keys and values are PrusaSlicer's, written as plain YAML: numbers, `true`/`false`,
  `"15%"`, lists for multi-value keys, `null` for "nil". Use `|-` block scalars for
  gcode. An unknown key or a value of the wrong type is an error (with a suggestion).
- `base:` (on a printer block or a variant) derives the preset from a Prusa system
  preset, e.g. `base: Prusament PLA @XLIS`. XL and Mk3 presets use it; Voron presets
  must not (PrusaSlicer would treat them as incompatible with the Voron).
- Key order: a family has `like`, `notes`, `vars`, `values`, `printers`; a printer
  block `base`, `notes`, `vars`, `values`, `variants`; a variant `name`, `base`,
  `notes`, `calibration`, `vars`, `values`.
- Lines starting `# NOTE:` mark existing values that look questionable. They were kept
  as they are; decide and delete the comment.

### Layer order

For family F on printer P, variant V, each layer overrides the ones before it:

1. the `base` system preset (the most specific one given: variant, then printer block,
   then inherited through `like`);
2. the variant's compatibility condition (`variants.<V>.condition` in the printer file);
3. `defaults.yaml` for the kind;
4. the printer file's layer for the kind (`filament:` / `print:`), then its
   `variants.<V>` sub-layer;
5. for each family along the `like` chain, starting at the root and ending with F:
   its `values`, then `printers.<P>.values`, then `printers.<P>.variants.<V>.values`.

Printer presets: `base`, `defaults.yaml` `printer:`, the printer file's `printer.values`,
then `printer.variants.<V>.values`.

Two rules people trip on:

- **A child always beats what it is `like`.** Even a value at the child's family level
  beats a value in the parent's variant. ASA-CF's `temperature: 265` wins over
  everything ASA sets for the Voron. `like` copies values only: the child generates
  presets only for the printers and variants it lists itself, and `notes` and
  `calibration` are not inherited.
- **Family-level values (and the printer-file layers) override a Prusa `base`.** A
  value in a family's top-level `values` applies on every printer, including over the
  value Prusa tuned in the XL or Mk3 system preset. Put values tuned for one printer in
  that printer's block, and only hoist a value to family level when every printer
  block sets it explicitly.

`uv run presetgen explain NAME [KEY]` shows which layer each value comes from and what
it overrode.

### Vars and templates

`vars` sit next to `values` at any level and resolve through the same layers. In any
string value, `${name}` is replaced with the var (`$${` gives a literal `${`). An
undefined var is a build error that names the preset, key and var.

The Voron uses this for its filament start gcode. `printers/voron.yaml` has, once:

```yaml
filament:
  values:
    end_filament_gcode: ''
    start_filament_gcode: |-
      SET_PRESSURE_ADVANCE ADVANCE=${pressure_advance}
      SET_VELOCITY_LIMIT ACCEL=${max_accel}
```

and each Voron filament sets `vars: {pressure_advance: ..., max_accel: ...}` in its
`printers.voron` block, or per variant where the nozzles differ (PET-CF). Keep these
two names: the Orca output maps them to Orca's own settings. A filament that does not
use this gcode sets `start_filament_gcode` itself (HTPLA, PP+GF30, Bridge, Easy Nylon
on the Voron), and then also `filament_start_gcode` in its `orca:` block (see below).

### OrcaSlicer output

OrcaSlicer is only used for calibration prints, so its presets are derived from the
PrusaSlicer ones; nothing is maintained in Orca. Only the Voron has Orca output (the
Orca XL files in `orcaslicer_presets/` are not managed). Every Voron filament preset
gets an Orca filament of the same name; the two Voron printer presets become the Orca
machines `Voron 0.4mm` and `Voron 350 - 0.6mm`; and there is one Orca process,
`Normal @Voron`.

- **Filaments** are Orca root presets (no parent). Their values are the PrusaSlicer
  values translated by `presetgen/orca_map.yaml`: temperatures (the bed temperature goes
  to every plate type), flow ratio, max volumetric speed, density, cost, type, vendor,
  colour, fan and slowdown settings, retraction overrides, start/end gcode. The
  `pressure_advance` var becomes Orca's own pressure advance (switched off when a
  filament has none). `compatible_printers` lists the Orca machine of the nozzle slot
  (both machines for an `all` slot).
- A few things have no exact Orca twin and are approximated: Orca's one overhang fan
  speed is the bridge fan speed (or the 0% overlap band if higher), applied down to the
  smallest overhang whose PrusaSlicer band already reaches that speed; the recommended
  nozzle temperature range (Orca warns outside it, and newer versions start the
  temperature tower from it) is 10C either side of the set temperatures.
- PrusaSlicer keys with no trustworthy Orca equivalent are not carried over (e.g.
  `filament_abrasive`, `idle_temperature`, `filament_spool_weight`, the cooling
  slowdown logic, ramping lift). `orca_map.yaml` is the complete list of what is.
- **Machines** inherit Orca's Voron system printers and hold the translated printer
  preset (bed, gcode, machine limits, retraction, layer heights, thumbnails), but only
  for keys the source sets: a value PrusaSlicer would take from its built-in defaults
  is left to the Orca parent. To make such a value reach Orca, set it in the printer
  preset even if it equals the default (`printers/voron.yaml` does this for
  `machine_limits_usage: time_estimate_only`, which becomes Orca's "emit machine limits"
  off).
- **Print host** settings (host type, address, API key, ...) are never in the source and
  never printed. Set them up in Orca: when `build` rewrites a machine file it keeps
  the ones already in it. A `build --out` staging tree does not have them.
- Native Orca values go in `orca:` blocks and always win over translated ones. In
  `printers/voron.yaml`: `orca.machine.values` (and per variant), `orca.filament.values`
  under every Orca filament, and `orca.process.values`. In a filament family,
  `orca: {values: {...}}` can sit next to `values` at family, printer block or variant
  level and resolves in the same order. Keys must exist in `presetgen/schema/orca.json`;
  `${var}` works as in `values`. The Voron's Orca filament start gcode is
  `SET_VELOCITY_LIMIT ACCEL=${max_accel}` (no `SET_PRESSURE_ADVANCE`: Orca sets that).

```yaml
PET-CF:
  values: {...}
  orca:
    values:
      nozzle_temperature_range_low: 280     # the vendor range, instead of 10C either side
      nozzle_temperature_range_high: 320
```

Orca files hold only the keys presetgen generates; Orca fills in the rest. `diff` and
`build` compare only those keys, so the extra keys Orca writes when you save a preset
do not count as changes.

### Notes and calibration

`notes:` can sit on a family, a printer block or a variant; the most specific one is
used. Record calibration on a filament variant:

```yaml
'0.6':
  calibration: {temp: 2026-05-02, flow: 2026-05-02}
  values: {...}
```

Steps are `temp`, `flow`, `pa`, `max_flow`, `retraction`; each is a date or `true`.
Neither `notes` nor `calibration` is inherited through `like`. The notes field of every
generated preset starts with a header, e.g. for `PLA Pro @XL`:

```
[presetgen] source/filaments/pla.yaml: PLA Pro / xl / all. Edit the source, not this preset.
Calibration: none recorded; values are unverified.
Like: PLA.
Base: Prusament PLA @XLIS.

Affordable filament for everyday printing ...
```

With a record the second line reads e.g. `Calibrated: temp 2026-05-02, flow 2026-05-02.
Not done: PA, max flow, retraction.` Print and printer presets get no calibration line.

### Commands

| command | what it does |
|---|---|
| `build [--target T] [--out DIR] [--force]` | Generate every preset. With `--out DIR` it writes the same tree under DIR and touches nothing else (use `--out .cache/build` to inspect). Without it, it writes into `prusaslicer_settings/` and `orcaslicer_presets/user/default/` (see below). `--target prusaslicer` or `--target orca` builds one only. |
| `diff [--target T] [NAME ...]` | Key-level differences between the preset files on disk and what the source generates. Exits non-zero if any. Run it after every source edit. For an Orca file each difference also says where it comes from in the source. |
| `status` | Every output (both targets) with its slot, calibration, vars and on-disk state, plus preset files in the managed dirs that presetgen does not manage. |
| `explain [--kind KIND] NAME [KEY]` | For one preset (PrusaSlicer and Orca, when both have the name), each value (or one key) with the layer it came from and the layers it overrode; vars too. |
| `import FILE --printer P --variant V [--family F] [--base B]` | Print the YAML for an existing preset file, relative to what the layers below that variant already give. Leave out `--family` for a printer preset. |
| `validate [--target T] [--no-slice] [--system-printer ID=NAME]` | Run every generated preset through the PrusaSlicer CLI to check it loads unchanged, then slice a test cube per printer. The XL has no generated printer preset, so it is only sliced with e.g. `--system-printer 'xl=Original Prusa XL - 5T Input Shaper 0.4 nozzle'`. Orca presets are checked statically (keys, value types, names, parents) since there is no Orca CLI. |
| `harvest-schema --source DIR [--tag TAG] [--out FILE]` | Rebuild `presetgen/schema/prusaslicer.json` from a PrusaSlicer source checkout and the installed CLI. |
| `harvest-orca-schema LABEL=DIR ... [--out FILE]` | Rebuild `presetgen/schema/orca.json` from OrcaSlicer source checkouts, oldest supported version first; it keeps the keys all of them agree on. |

`--root DIR` (before the command) points at the repo when not running from inside it.
The slicer CLI is taken from `PRESETGEN_PRUSASLICER` (a shell command line), else the
Flatpak, else `prusa-slicer` on PATH.

How `build` treats existing files (it records what it wrote in `source/manifest.json`,
per target):

- missing: written;
- unchanged since the last build: overwritten;
- edited since the last build (you saved it in PrusaSlicer): overwritten if it is
  equivalent to the new output; otherwise left alone, the key-level differences are
  reported as drift, and the build exits non-zero. Copy the change into the YAML, or
  run `build --force` to throw the edit away;
- present but never generated before: taken over if equivalent, otherwise refused
  (again `--force` overwrites);
- generated last time but no longer in the source: deleted if unchanged, otherwise
  reported;
- any other file: never touched.

"Equivalent" ignores the generated notes header and trailing whitespace in strings
(and, for Orca, every key presetgen does not generate).

The first build into `orcaslicer_presets/` finds the existing hand-made Orca presets
different and refuses them; check `diff --target orca`, then
`build --target orca --force`. That keeps the print-host settings already in the two
machine files. Orca's `.info` files next to them are left alone.

### Calibration workflow

Calibration prints run in OrcaSlicer (order: temp tower, flow ratio, pressure advance,
max flowrate, retraction). Then either:

- **Save it in Orca and copy it back**: save the calibrated value in the Orca filament
  preset, then `presetgen diff --target orca NAME`. Each difference names the
  PrusaSlicer key or var it comes from and where that is set, e.g.

  ```
  orcaslicer_presets/user/default/filament/PETG @Voron.json:
    pressure_advance: disk ['0.042'] | source ['0.05']
        from var pressure_advance (source/filaments/petg.yaml: PETG.printers.voron)
  ```

  Put the number there (Orca's flow ratio is `extrusion_multiplier`, its retraction
  length `filament_retract_length`), add the step to the variant's `calibration:`, and
  repeat until `diff` is clean; then `build`.
- **Edit the YAML**: put the result where it belongs (a temperature in `values`,
  pressure advance in `vars: {pressure_advance: ...}`, max flow in
  `filament_max_volumetric_speed` on the variant), add the step to the variant's
  `calibration:`, then `presetgen diff NAME` to check the change and `presetgen build`.
- **Or edit in PrusaSlicer** and save the preset. `presetgen diff NAME` shows what you
  changed; copy it into the YAML until `diff` is clean, add `calibration:`, then
  `build`. A Voron pressure-advance change shows up as a different
  `start_filament_gcode`; record it as the `pressure_advance` var, not as literal gcode.

### Recipes

**New filament.** Add a family to the right file under `source/filaments/` (or a new
file). If it is a variation of an existing material, start with `like:` and set only
what differs. List the printers and variants to generate, e.g.
`printers: {voron: {vars: {pressure_advance: 0.04, max_accel: 2000}, variants: {'0.4': {}}}}`.
For XL/Mk3, give a `base:` Prusa preset. Run `diff` (the new preset shows as missing on
disk), then `build`.

**New nozzle variant.** In the printer file add the slot under `variants`
(`nozzle`, `suffix`, `condition`), and for the Voron/Mk3 a printer preset under
`printer.variants` with its `name` and values (`nozzle_diameter`, ...). Add
per-nozzle defaults to the printer file's `filament.variants` / `print.variants` if
useful. Then add the variant to each family's printer block that should get a preset
for it, with the nozzle-specific values (typically `filament_max_volumetric_speed`).

**Adopt a preset made in the PrusaSlicer GUI.** Decide its family, printer and
variant, then run e.g.
`uv run presetgen import "prusaslicer_settings/filament/Foo @Voron.ini" --family Foo --printer voron --variant 0.4`.
It prints YAML with only the values that differ from the layers below; paste it in
(a new family, or under an existing one, with `like:` if that fits), move values to
the family or printer block where they belong, turn a literal Voron
`start_filament_gcode` into the two vars, and check with `diff NAME`. The next
`build` takes the file over when it is equivalent.

### Not managed

Only presets for the Voron, XL and Mk3 are generated (Orca: the Voron only). The Taz,
Sidekick and Elegoo Saturn presets, the physical printer definitions
(`physical_printer/`), the Orca XL presets and `base/` templates, and the old
Slic3r/Simplify3D directories are edited by hand as before; presetgen never writes them
(`status` lists the unmanaged preset files it sees).

### After a PrusaSlicer update

The schema must match the installed PrusaSlicer. With a git checkout of PrusaSlicer
(`git clone https://github.com/prusa3d/PrusaSlicer`, tags fetched):

```
uv run presetgen harvest-schema --source ~/src/PrusaSlicer --tag version_2.9.7
uv run pytest -q -m "not slicer"
uv run presetgen diff
uv run presetgen validate
```

Use the tag of the installed version (2.9.7 when this was written); `--source` is
required. The tag must match because
key sets and types come from the source, defaults from the installed CLI. New keys get PrusaSlicer's defaults, so `diff` should stay clean unless
a default changed.

### After an OrcaSlicer update

`presetgen/schema/orca.json` holds the Orca keys every listed version agrees on (the
oldest first: its types decide the JSON shape). With the sources checked out:

```
uv run presetgen harvest-orca-schema v2.4=~/src/OrcaSlicer-2.4 main=~/src/OrcaSlicer
PRESETGEN_ORCA_SOURCES="v2.4=~/src/OrcaSlicer-2.4 main=~/src/OrcaSlicer" uv run pytest -q -m "not slicer"
uv run presetgen validate --target orca
```

Each directory is a checkout (or a folder holding `PrintConfig.cpp` and `Preset.cpp`).
With `PRESETGEN_ORCA_SOURCES` set, the tests also check that the committed table equals
a fresh harvest; without it that test is skipped.

### Tests

`uv run pytest -q -m "not slicer"` runs everything that does not need the PrusaSlicer
CLI; `uv run pytest -q` also runs the CLI checks.
