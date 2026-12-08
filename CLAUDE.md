# PrusaSlicer configs for Voron 2.4 350

## Presets are generated (presetgen)
- The source of truth for Voron, XL and Mk3 presets is the YAML under `source/`
  (`printers/`, `filaments/`, `prints/`). See `README.md` for the format.
- Do not hand-edit the generated files: `prusaslicer_settings/{filament,print,printer}/*.ini`
  for those printers, and their presets under `orcaslicer_presets/user/default/`.
  Edit the YAML, then `uv run presetgen diff` (what would change) and
  `uv run presetgen build`. `uv run presetgen explain NAME [KEY]` shows which
  layer a value comes from.
- `build` refuses to overwrite a preset a slicer has changed since the last build;
  it reports the changed keys so they can be copied into the YAML first.
- The Voron printer presets (and the Voron machine presets for Orca) are machine-local:
  they hold the absolute path of the bed model in `source/bed/`, are git-ignored, and
  are written by `uv run presetgen build` on each machine (README, "Machine-local
  presets"). Run `build` after pulling a change to `source/printers/voron.yaml`.
- PrusaSlicer values are the truth; Orca presets are derived from them (all three printers).
- Printer presets are named `<label> <nozzle>`: `Voron 0.4mm`, `Mk3 0.6mm`, `XL HF0.6mm`
  (in PrusaSlicer the XL uses Prusa's own presets; the name is used in Orca).
- Keep the source minimal: it states what is meant to differ and nothing else. Read
  "What goes where" in `README.md` before adding or changing a filament (material
  facts at family level, the Voron block complete, XL/Mk3 blocks only deliberate
  departures from the Prusa `base:`, no multi-material settings, `like:` for
  variations). `uv run presetgen audit --family F` shows where presets differ.
- `source/decisions-to-review.md` lists the judgement calls made when the source was
  cleaned up; the owner may overturn any of them.
- XL and Mk3 presets derive from Prusa's system presets (`base:`), resolved from
  `prusaslicer_settings/vendor/PrusaResearch.ini` at build time.
- Unmanaged (left alone by presetgen): Taz, Sidekick and Elegoo presets, physical
  printers, and the old hand-made XL presets in Orca (`PLA @XL5T`, `base/`).

## Printer
- Voron 2.4 350mm, Klipper firmware, BTT Octopus V1
- Stealthburner + G2E extruder + Rapido 2 HF hotend (PT1000, max_temp 350)
- Nozzle: Diamondback 0.4mm (polycrystalline diamond) -- abrasive-safe, fine for CF
- LDO kit motors (2A peak XY, 0.9° step)
- Two nozzle variants: 0.4mm and 0.6mm
- Config file is at `voron/printer.cfg`

## Klipper-side constraints
- max_accel: 4000. This is only the startup value: `M204` and `SET_VELOCITY_LIMIT`
  replace it with whatever they say, uncapped.
- max_velocity: 300
- max_z_velocity: 25, max_z_accel: 350
- Acceleration comes from the print preset: PrusaSlicer sends `M204` at every feature
  change. Keep print-preset accelerations at or below 4000.
- There is no per-filament acceleration limit. Filaments used to send
  `SET_VELOCITY_LIMIT ACCEL=...`, but the next `M204` replaced it before anything was
  printed, so it was removed (2026-12-06). Slow and Structural (2000 while extruding,
  1500 on external perimeters) are the presets for fibre-filled and nylon filaments.
- Per-filament pressure advance via SET_PRESSURE_ADVANCE in filament start_gcode
- PRINT_START accepts params: EXTRUDER, BED, CHAMBER, SOAK (minutes)
- Extruder heater runs at `max_power: 1.0` (raised from 0.7 on purpose, for
  high-temp filaments at high flow through the 0.6mm nozzle). Leave it at 1.0.

## PrusaSlicer conventions for this setup
- machine_limits_usage = time_estimate_only. Emitting limits to gcode does not
  work with Klipper; the machine limits in the slicer are only for time
  estimates. Real limits live in `voron/printer.cfg`.
- use_relative_e_distances = 1
- Per-filament start_gcode sets SET_PRESSURE_ADVANCE
- Max volumetric speed matters more than print speed for 0.6mm nozzle

## Prusa XL (5 tool heads)
- Nozzles get swapped around often. Currently: ObXidian 0.4mm on two tool
  heads, brass 0.4mm on the other three.
- Only the ObXidian heads are safe for abrasive filament. Check which head a
  CF/GF filament is assigned to before slicing.

## Prusa MK3S (two printers)
- Both have abrasive-safe nozzles, so CF/GF filaments are fine on them.
- Both run firmware 3.13 (linear advance 1.5; the start gcode says `M115 U3.13.0`).

## Filament/printer restrictions
- **PET-CF is best on the Voron** (Rapido 2 + Diamondback, calibrated at 305C).
  `PET-CF @XL` also exists as a compromise: ObXidian heads only, capped at
  285-290C (the low end of the vendor range), so expect weaker layers and lower
  flow. It was derived from the Voron PET-CF preset (fan off, cooling) with XL
  tool-change settings. Never make a PET-CF preset by copying PETG-CF and
  raising the temperature -- earlier Mk3/XL ones were deleted for exactly that,
  since it's wrong on both cooling and flow. There is no PET-CF preset for the Mk3.
- Siraya Tech Fibreheart PET-CF spec: 280-320C nozzle, 60-80C bed, cooling fan
  OFF, max volumetric 20 mm3/s at 320C (that figure assumes a large nozzle;
  expect 10-14 through a 0.4mm).

## Calibration
- OrcaSlicer is used for calibration tests; PrusaSlicer lacks them. Presets are
  in `orcaslicer_presets/` (on the Mac the Orca data folder is a symlink to it; on Linux
  only `user/default` is linked, see README "Pointing Orca at the repo").
- Every Voron, XL and Mk3 filament in `source/` gets a matching Orca preset from
  presetgen, so there is no separate Orca profile to create or keep in sync. An
  any-nozzle filament with per-nozzle pressure advance becomes one per nozzle in Orca
  (`PLA @XL 0.4mm`); its calibrated value goes in that nozzle's entry of the var.
- Order: temp tower, flow ratio, pressure advance, max flowrate, retraction.
- Getting results back: save the preset in Orca, run
  `uv run presetgen diff --target orca` (it names the YAML key or var each changed
  Orca setting comes from), put the numbers in the YAML, record them under the
  variant's `calibration:` (`temp`, `flow`, `pa`, `max_flow`, `retraction`, each a
  date), then `uv run presetgen build`.
- Pressure advance is the var `pressure_advance` on every filament; presetgen renders it
  as printer gcode for PrusaSlicer and as Orca's native pressure advance.
