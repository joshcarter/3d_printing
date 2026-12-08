# 3D printing settings

Slicer settings for the Voron 2.4 350, the Prusa XL and the Prusa MK3S (see
`CLAUDE.md` for the printers themselves).

## presetgen

The filament, print and printer presets for those three printers are generated.
The source of truth is hand-edited YAML under `source/`; `presetgen` compiles it into
PrusaSlicer 2 preset files in `prusaslicer_settings/`. The YAML says "this preset is
like that one, with these changes", so a value lives in one place instead of being
copied into every material x printer x nozzle combination. Calibration status goes
into each preset's notes. For all three printers it also writes OrcaSlicer presets (used
for calibration prints) into `orcaslicer_presets/user/default/`; see "OrcaSlicer output".
PrusaSlicer 3 output is planned.

Run it with `uv run presetgen <command>` from anywhere in the repo.

### What is in `source/`

```
source/
  presetgen.yaml          where output goes; which Prusa vendor bundles `base:` names come from
  printers/voron.yaml     nozzle slots, layers under every Voron filament/print preset, Voron printer presets,
                          and the `orca:` block (Orca machines, Orca filament layer, the Orca process)
  printers/xl.yaml        nozzle slots, layers under every XL filament/print preset (no printer presets: XL uses
                          Prusa's), and the `orca:` block
  printers/mk3.yaml       nozzle slots, layers under every Mk3 filament/print preset, Mk3 printer presets, `orca:`
  filaments/*.yaml        filament families, grouped by material (pla, petg, abs_asa, nylon, flexible, other)
  prints/*.yaml           print families (everyday, functional)
  defaults.yaml           optional; layers under every preset of a kind on every printer (none yet)
  bed/                    the Voron bed model and texture, named by the Voron printer presets
  manifest.json           written by `build`: what it generated last time (do not edit)
  manifest.local.json     the same for this machine's own presets (not committed; see "Machine-local presets")
  decisions-to-review.md  choices made when the source was cleaned up, for the owner to check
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
`source/filaments/petg.yaml`:

```yaml
PETG:
  values:                          # what the material is, on every printer
    filament_density: 1.27
    filament_type: PETG
    # ...
  printers:
    voron:
      vars: {pressure_advance: 0.05}
      values:                      # the Voron has no Prusa preset under it,
        temperature: 250           # so everything it needs is here
        extrusion_multiplier: 0.98
        max_fan_speed: 50
        # ...
      variants:
        '0.4':
          values:
            filament_max_volumetric_speed: 9
        '0.6':
          values:
            filament_max_volumetric_speed: 12
    xl:
      base: Prusament PETG @XL     # everything not set here comes from Prusa
      vars:
        pressure_advance: {0.25: 0.18, 0.4: 0.053, 0.6: 0.032}
        heatbreak_temp: 36
      values:
        extrusion_multiplier: 0.95
      variants:
        all: {}

PETG-CF:
  like: PETG
  values:
    filament_abrasive: true
    filament_cost: 40
  printers:
    voron:
      vars: {pressure_advance: 0.045}
      values:
        extrusion_multiplier: 0.95
      variants:
        '0.4': {values: {temperature: 255}}
        '0.6': {values: {temperature: 260}}
    xl:
      base: Prusament PETG Carbon Fiber @XL
      values:
        filament_max_volumetric_speed: 8
      variants:
        all: {}
```

This generates `PETG @Voron`, `PETG @Voron 0.6mm`, `PETG @XL`, `PETG-CF @Voron`,
`PETG-CF @Voron 0.6mm` and `PETG-CF @XL`. PETG-CF gets everything from PETG except what
it sets.

- Names default to `<Family> @<printer label><variant suffix>` (labels and suffixes
  are in the printer file; either can be given once or as `{filament: ..., print: ...}`). Give `name:` on a variant to override it. Preset names must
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

### What goes where

The source should say what is meant to differ, and nothing else.

- **Family `values`:** what the material is on any printer: type, vendor, colour, cost,
  density, abrasive, soluble. Also a cooling policy or temperature, but only when it is
  your own and meant for every printer (PA6-CF and PET-CF do this). A family-level value
  overrides Prusa's preset on the XL and Mk3.
- **Voron block:** the Voron has no Prusa preset under it, so its block holds everything
  it needs: temperatures, cooling, flow, and the `pressure_advance` var.
  Max volumetric speed, and anything else that depends on the nozzle, goes on the variant.
- **XL and Mk3 blocks:** a `base:` (the nearest Prusa preset) plus only what you
  deliberately set differently: your calibration results and your own tuning. Everything
  else follows Prusa and changes when Prusa updates it (see "After a PrusaSlicer update").
- **Never in a filament:** tool-change and multi-material settings (ramming, cooling
  moves, loading and unloading speeds, wipe-tower purge, spool weight). The Voron and Mk3
  do not use them; the XL gets them from its base.
- **Retraction speed on the Voron** belongs to the printer preset. A Voron filament sets
  a retraction length only when the material needs one.
- A variation of another filament is `like:` it and lists only the differences.

Print presets follow the same idea. `Normal`'s `values` are your style and apply on every
printer: walls, infill, seams, supports, skirt. On the XL and Mk3 each variant names a Prusa
SPEED preset as `base:` and adds only deliberate departures; the Voron has no base, so the
`print:` layer of `printers/voron.yaml` holds the rest (its speeds, accelerations and widths,
and otherwise the same choices as the XL's Prusa presets). Other print families are `like:`
Normal or a family built on it and state only their difference; Slow swaps the XL `base:` for
Prusa's STRUCTURAL preset (slower speeds and accelerations) and Structural is `like: Slow`. Each printer's `print:` layer sets the output
file name; the Mk3's also holds your own Mk3 speeds, widths and shells.

`uv run presetgen audit --family F` shows where a family's presets differ from each
other and from their Prusa base (see "Auditing the source").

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
  beats a value in the parent's variant. PETG-CF's `filament_cost: 40` wins over
  anything PETG sets, at any level. `like` copies values only: the child generates
  presets only for the printers and variants it lists itself, and `notes` and
  `calibration` are not inherited. A child that must not get one of its parent's values
  sets it itself; `null` sets a key back to "use the printer's value".
- **Family-level values (and the printer-file layers) override a Prusa `base`.** A
  value in a family's top-level `values` applies on every printer, including over the
  value Prusa tuned in the XL or Mk3 system preset. Put values tuned for one printer in
  that printer's block.

`uv run presetgen explain NAME [KEY]` shows which layer each value comes from and what
it overrode.

### Vars and templates

`vars` sit next to `values` at any level and resolve through the same layers. In any
string value, `${name}` is replaced with the var (`$${` gives a literal `${`). An
undefined var is a build error that names the preset, key and var.

Each printer file has the filament start gcode once, as a template, and every filament
sets the vars in its printer block:

```yaml
# printers/voron.yaml (Klipper)
filament:
  values:
    end_filament_gcode: ''
    start_filament_gcode: SET_PRESSURE_ADVANCE ADVANCE=${pressure_advance}

# printers/xl.yaml (input shaper firmware)
filament:
  values:
    start_filament_gcode: |-
      M572 S${pressure_advance} ; pressure advance
      M142 S${heatbreak_temp} ; heatbreak target temperature

# printers/mk3.yaml (linear advance)
filament:
  values:
    start_filament_gcode: M900 K${pressure_advance} ; linear advance
```

`pressure_advance` is the one name for pressure advance / linear advance on every
printer. Keep that name: the Orca output maps it to Orca's own pressure advance, which
Orca sends as `SET_PRESSURE_ADVANCE` on the Voron and `M900 K` on the Prusas (the XL
firmware takes `M900 K` as `M572 S`, same units). A filament that should emit something else can set
`start_filament_gcode` itself (and then also `filament_start_gcode` in its `orca:`
block, see below); none does at present.

**Per-nozzle vars.** In a filament preset a var can be a mapping from nozzle diameter
to value, with an optional `default` for nozzles not listed:

```yaml
PA6-CF:
  printers:
    xl:
      vars:
        pressure_advance: {0.25: 0.14, 0.4: 0.05, 0.6: 0.025}
        heatbreak_temp: 45
      variants:
        all: {}
```

- In a variant with a `nozzle:` (e.g. XL `HF0.6`, Voron `'0.6'`) the var is that
  nozzle's value; a nozzle with no entry takes `default`, and without one it is a
  build error.
- In a variant without a nozzle (`all`: one preset for every nozzle) it becomes a
  PrusaSlicer conditional on the nozzle the filament's tool has, nozzles in ascending
  order: `{if nozzle_diameter[filament_extruder_id]==0.25}0.14{elsif ...==0.4}0.05{elsif
  ...==0.6}0.025{else}0{endif}`. The `{else}` is `default`, or 0.
- A more specific layer replaces the whole mapping, not single nozzles. To change one
  nozzle, repeat the others.
- Use a plain value when it is the same for every nozzle. List only nozzles that are
  in use. Per-nozzle vars work in filament presets only. Orca gets the plain value of
  the variant's nozzle; an `all` variant with a per-nozzle var becomes one Orca filament
  per Orca machine (see "OrcaSlicer output").

### Machine-local presets

PrusaSlicer stores a custom bed model and texture as absolute paths, and the checkout
lives in a different place on each machine. The built-in var `${source_dir}` is the
absolute path of this checkout's `source/` directory:

```yaml
bed_custom_model: ${source_dir}/bed/Voron_350_Build_Plate.stl
```

A generated file that contains that path is right for one machine only, so presetgen
treats it as machine-local:

- it is not committed (list it in `.gitignore`; a test fails if git tracks one);
- its hash goes into `source/manifest.local.json`, also not committed, so the
  committed manifest is the same on every machine.

Today these are the two Voron printer presets and the two Voron machine presets for
Orca. **After cloning, or after pulling a change to `source/printers/voron.yaml`, run
`uv run presetgen build` on that machine**; everything else arrives through git.

Change these presets in the YAML, not in PrusaSlicer. When PrusaSlicer saves a printer
preset it copies the bed files into its own `printer/` folder and rewrites both paths
to point there; `build` reports that as drift and `build --force` undoes it (delete
the two stray copies in `prusaslicer_settings/printer/`).

### OrcaSlicer output

OrcaSlicer is only used for calibration prints, so its presets are derived from the
PrusaSlicer ones; nothing is maintained in Orca. Each printer file's `orca:` block
names the Orca machines (one per nozzle slot, named like the PrusaSlicer printer
presets: `<label> <nozzle>`) and one Orca process per machine:

| machine (parent)                             | process (parent)                                                  |
|----------------------------------------------|-------------------------------------------------------------------|
| `Voron 0.4mm` (Voron 2.4 350 0.4 nozzle)     | `Normal @Voron 0.4mm` (0.20mm Standard @Voron)                    |
| `Voron 0.6mm` (Voron 2.4 350 0.6 nozzle)     | `Normal @Voron 0.6mm` (0.30mm Standard 0.6 nozzle @Voron)         |
| `XL 0.4mm` (Prusa XL 5T 0.4 nozzle)          | `Calibration @XL 0.4mm` (0.20mm Speed @Prusa XL 5T 0.4)           |
| `XL HF0.6mm` (Prusa XL 5T 0.6 nozzle)        | `Calibration @XL HF0.6mm` (0.20mm Speed @Prusa XL 5T 0.6)         |
| `Mk3 0.4mm` (Prusa MK3S 0.4 nozzle)          | `Calibration @Mk3 0.4mm` (0.20mm Speed @MK3S 0.4)                 |
| `Mk3 0.6mm` (Prusa MK3S 0.6 nozzle)          | `Calibration @Mk3 0.6mm` (0.20mm Detail @MK3S 0.6: Orca has no 0.20mm Speed for it) |

Every filament preset on those printers gets an Orca filament: of the same name, or,
for an `all` (any nozzle) preset with per-nozzle vars, one per Orca machine named with
that machine's slot suffix (`PLA @XL` becomes `PLA @XL 0.4mm` and `PLA @XL HF0.6mm`;
`PLA @Mk3` becomes `PLA @Mk3 0.4mm`), since an Orca filament holds one pressure
advance. Where the family has its own preset for that nozzle (`PLA @Mk3 0.6mm`), that
one is used instead. A preset for a nozzle with no Orca machine (e.g. 0.25) has no Orca
filament. A calibrated value for a split filament goes into that nozzle's entry of the
per-nozzle var (`diff` says which).

- **Filaments** are Orca root presets (no parent). Their values are the PrusaSlicer
  values translated by `presetgen/orca_map.yaml`: temperatures (the bed temperature goes
  to every plate type), flow ratio, max volumetric speed, density, cost, type, vendor,
  colour, fan and slowdown settings, retraction overrides, start/end gcode. The
  `pressure_advance` var becomes Orca's own pressure advance (switched off when a
  filament has none). `compatible_printers` lists the Orca machine of the nozzle slot
  (all the printer's machines for an `all` slot).
- A few things have no exact Orca twin and are approximated: Orca's one overhang fan
  speed is the bridge fan speed (or the 0% overlap band if higher), applied down to the
  smallest overhang whose PrusaSlicer band already reaches that speed; the recommended
  nozzle temperature range (Orca warns outside it, and newer versions start the
  temperature tower from it) is 10C either side of the set temperatures.
- PrusaSlicer keys with no trustworthy Orca equivalent are not carried over (e.g.
  `filament_abrasive`, `idle_temperature`, `filament_spool_weight`, the cooling
  slowdown logic, ramping lift). `orca_map.yaml` is the complete list of what is.
- **Machines** inherit Orca's system printers and hold the translated printer
  preset (bed, gcode, machine limits, retraction, layer heights, thumbnails), but only
  for keys the source sets: a value PrusaSlicer would take from its built-in defaults
  is left to the Orca parent. To make such a value reach Orca, set it in the printer
  preset even if it equals the default (`printers/voron.yaml` does this for
  `machine_limits_usage: time_estimate_only`, which becomes Orca's "emit machine limits"
  off). Values from a `base:` count as set (the Mk3 machines carry Prusa's MK3S printer
  preset). The XL has no printer presets in the source, so its Orca machines are the
  parent with only their `orca:` values (none at present).
- **Processes** are written in native Orca keys only, one per machine and compatible
  with that machine alone, since extrusion widths are per nozzle. `orca.process` has the
  shape of `orca.machine` (`values` under all of them, `variants` with `name`,
  `inherits`, `values`) and must name the same variants. The Voron's hold the Normal
  settings (shared values, plus widths, shells and some speeds per nozzle); the XL and
  Mk3 ones are Orca's Prusa processes unchanged.
- **Print host** settings (host type, address, API key, ...) are never in the source and
  never printed. Set them up in Orca: when `build` rewrites a machine file it keeps
  the ones already in it. A `build --out` staging tree does not have them.
- Native Orca values go in `orca:` blocks and always win over translated ones. In
  `printers/voron.yaml`: `orca.machine.values` (and per variant), `orca.filament.values`
  under every Orca filament, and `orca.process.values` (and per variant). In a filament family,
  `orca: {values: {...}}` can sit next to `values` at family, printer block or variant
  level and resolves in the same order. Keys must exist in `presetgen/schema/orca.json`;
  `${var}` works as in `values`. The Orca filament start gcode is empty on the Voron
  and the Mk3 (Orca sets pressure advance itself) and only `M142` (heatbreak
  temperature) on the XL.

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

**Pointing Orca at the repo.** On the Mac the whole Orca data folder
(`~/Library/Application Support/OrcaSlicer`) is a symlink to `orcaslicer_presets/`. On
Linux with the Flatpak (`com.orcaslicer.OrcaSlicer`, whose data folder is
`~/.var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer`), only the presets are linked:
`user/default` there is a symlink to `orcaslicer_presets/user/default`, and Orca keeps
its own `OrcaSlicer.conf` and `system/`, which hold Mac paths and the Mac's Orca version.
The Flatpak can read the link because it has `filesystems=home`. Orca drops a machine
preset whose parent is missing, so the Voron 2.4 350, Prusa XL 5T and Prusa MK3S (0.4
and 0.6 nozzles) must be selected in Orca's printer list (`models` in
`OrcaSlicer.conf`; Orca then copies those vendors' profiles into its `system/`).
`orcaslicer_presets/system/` holds the Voron and Prusa profiles of the Mac's Orca
(2.4.2), which `validate` and the tests check parents against. With Orca closed:

```
O=~/.var/app/com.orcaslicer.OrcaSlicer/config/OrcaSlicer
mv $O/user/default $O/user/default.orig
ln -s "$PWD/orcaslicer_presets/user/default" $O/user/default
```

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
| `diff [--target T] [NAME ...]` | Key-level differences between the preset files on disk and what the source generates. Exits non-zero if any. Run it after every source edit. For an Orca file each difference also says where it comes from in the source; a PrusaSlicer value that comes from the Prusa base (no layer of the source sets it) is marked `(from base: NAME)`. |
| `status` | Every output (both targets) with its slot, calibration, vars and on-disk state, plus preset files in the managed dirs that presetgen does not manage. |
| `explain [--kind KIND] NAME [KEY]` | For one preset (PrusaSlicer and Orca, when both have the name), each value (or one key) with the layer it came from and the layers it overrode; vars too. |
| `audit [NAME ...] [--family F] [--kind K] [--history PATH ...] [--summary]` | Read-only. Per family (or printer-file section): values the source can drop without changing any generated preset, the keys where the family's presets differ, and where presets with a `base:` depart from Prusa's. `--summary` gives counts per block, worst first. See "Auditing the source". |
| `import FILE --printer P --variant V [--family F] [--base B]` | Print the YAML for an existing preset file, relative to what the layers below that variant already give. Leave out `--family` for a printer preset. |
| `validate [--target T] [--no-slice] [--system-printer ID=NAME]` | Run every generated preset through the PrusaSlicer CLI to check it loads unchanged, then slice a test cube per printer. The XL has no generated printer preset, so it is only sliced with e.g. `--system-printer 'xl=Original Prusa XL - 5T Input Shaper 0.4 nozzle'`. Orca presets are checked statically (keys, value types, names, parents) since there is no Orca CLI. |
| `harvest-schema --source DIR [--tag TAG] [--out FILE]` | Rebuild `presetgen/schema/prusaslicer.json` from a PrusaSlicer source checkout and the installed CLI. |
| `harvest-orca-schema LABEL=DIR ... [--out FILE]` | Rebuild `presetgen/schema/orca.json` from OrcaSlicer source checkouts, oldest supported version first; it keeps the keys all of them agree on. |

`--root DIR` (before the command) points at the repo when not running from inside it.
The slicer CLI is taken from `PRESETGEN_PRUSASLICER` (a shell command line), else the
Flatpak, else `prusa-slicer` on PATH.

`diff`, `status` and `build` print one line when Prusa's profiles changed since the last
build (see "After a PrusaSlicer update").

How `build` treats existing files (it records what it wrote in `source/manifest.json`,
per target, along with the `config_version` of each Prusa bundle a `base:` came from):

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
`printers: {voron: {vars: {pressure_advance: 0.04}, variants: {'0.4': {}}}}`.
For XL/Mk3, give a `base:` Prusa preset and the vars of the printer's start gcode
template (see "Vars and templates"): XL
`vars: {pressure_advance: {0.25: ..., 0.4: ..., 0.6: ...}, heatbreak_temp: 36}`, Mk3
`vars: {pressure_advance: ...}`. Take the numbers from the base's start gcode for your
nozzles, not the gcode itself. Run `diff` (the new preset shows as missing on disk),
then `build`.

**New nozzle variant.** In the printer file add the slot under `variants`
(`nozzle`, `suffix`, `condition`), and for the Voron/Mk3 a printer preset under
`printer.variants` with its `name` and values (`nozzle_diameter`, ...). Add
per-nozzle defaults to the printer file's `filament.variants` / `print.variants` if
useful. Then add the variant to each family's printer block that should get a preset
for it, with the nozzle-specific values (typically `filament_max_volumetric_speed`).
A family whose `pressure_advance` is a per-nozzle mapping needs an entry (or `default`)
for the new nozzle.

**Adopt a preset made in the PrusaSlicer GUI.** Decide its family, printer and
variant, then run e.g.
`uv run presetgen import "prusaslicer_settings/filament/Foo @Voron.ini" --family Foo --printer voron --variant 0.4`.
It prints YAML with only the values that differ from the layers below; paste it in
(a new family, or under an existing one, with `like:` if that fits), move values to
the family or printer block where they belong, turn a literal `start_filament_gcode`
into the printer's vars (`pressure_advance` per nozzle where it differs), and check
with `diff NAME`. The next
`build` takes the file over when it is equivalent.

### Not managed

Only presets for the Voron, XL and Mk3 are generated. The Taz,
Sidekick and Elegoo Saturn presets, the physical printer definitions
(`physical_printer/`), and the old
Slic3r/Simplify3D directories are edited by hand as before; presetgen never writes them
(`status` lists the unmanaged preset files it sees).

### After a PrusaSlicer update

PrusaSlicer updates Prusa's system profiles (`prusaslicer_settings/vendor/PrusaResearch.ini`)
on its own, and the XL and Mk3 presets inherit every value the source does not set
from them. `diff`, `status` and `build` then say so in one line, e.g.

```
Prusa profiles changed since the last build: PrusaResearch 2.5.18 -> 2.5.20
```

Run `uv run presetgen diff` to see what Prusa changed in the values you inherit: a
difference whose new value comes from the base is marked, so "Prusa changed this" is
told apart from "I changed this":

```
prusaslicer_settings/print/Normal @XLIS 0.25mm.ini:
  top_one_perimeter_type: disk 'top' | source 'none'
      (from base: 0.12mm SPEED @XLIS 0.25)
```

If a change is not wanted, set the old value in the YAML; otherwise `build`. The
build records the new version and the notice goes away.

When PrusaSlicer itself is updated, the schema must match the installed PrusaSlicer too. With a git checkout of PrusaSlicer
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

### Auditing the source

The source was imported with every value of the old presets reproduced, so it holds
values nobody chose. `uv run presetgen audit` finds them; it changes nothing. Its output
has one block per family (and per section of a printer file), in three parts:

- **redundant**: values that can be deleted without changing any generated preset,
  PrusaSlicer or Orca. Each line gives the location (`file: Family.printers.xl.values.key`)
  and, under `instead:`, what supplies the value once everything listed is deleted: a
  lower layer, the Prusa base, or PrusaSlicer's default. `[overridden everywhere]` means the value never reached a preset.
  Everything listed is safe to delete together, and each block's list is safe on its
  own; after deleting some blocks, run `audit` again before deleting more. A value whose
  `instead:` is the base then follows Prusa's future changes, which is the point.
- **spread**: keys whose value differs between the family's presets (a column per
  printer/variant), and, for a family that is `like` another, keys where it differs from
  the parent on the same printer and variant (`parent -> this`). Use it to judge whether
  the differences are meant. Long values show a prefix, their length and a hash, so equal
  values look equal.
- **departures**: for each preset with a `base:`, the keys where it differs from Prusa's
  system preset, both values, and where the source sets ours. Prusa's value is the one
  you would get by deleting ours (unless a lower layer of the source sets it too).

With `--history`, a departure that equals the value an older version of the same Prusa
preset had is marked `= Prusa 2.4.10` (the newest such version): most likely a copy taken
when the preset was made, not a choice, and a candidate for deletion. Small numbers can
match an old value by chance; the older the version, the weaker the hint.

```
uv run presetgen audit --summary --kind filament     # explicit values, redundant, departures (preset x key), = old Prusa
uv run presetgen audit --family PETG-CF --history prusaslicer_settings/snapshots .cache/prusa-history
```

`--history` takes files or directories, searched for `PrusaResearch.ini` (PrusaSlicer's
snapshots) and `PrusaResearch/<version>.ini` (Prusa's profile repositories). Bundles the
same age as the installed one or newer are ignored, and one that does not parse is
skipped (the first line of the output counts them). To fetch Prusa's published history
(about 240 MB: every PrusaResearch version, 0.1.0 to the current one):

```
mkdir -p .cache/prusa-history && cd .cache/prusa-history
git clone --depth 1 --filter=blob:none --no-checkout https://github.com/prusa3d/PrusaSlicer-settings.git
git -C PrusaSlicer-settings sparse-checkout set --no-cone '/live/PrusaResearch/*.ini'
git -C PrusaSlicer-settings checkout
git clone --depth 1 --filter=blob:none --no-checkout https://github.com/prusa3d/PrusaSlicer-settings-prusa-fff.git
git -C PrusaSlicer-settings-prusa-fff sparse-checkout set --no-cone '/PrusaResearch/*.ini'
git -C PrusaSlicer-settings-prusa-fff checkout
```

The first repository has versions up to 2.0.x (older PrusaSlicer); the second, the
current one, from 1.13 on. To refresh, delete `.cache/prusa-history` and run the commands
again. The files are only read as data.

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
