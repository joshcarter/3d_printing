# Preset decisions to review

Written 2026-12-05, when the filament source was cleaned up. The cleanup asked "what
should differ between these presets?" instead of keeping every difference that existed.
This file lists what changed in what a printer actually does, so you can overturn
anything by editing the YAML under `source/filaments/` and running
`uv run presetgen diff` and `build`.

How to read it:

- **[pick]** means a value was chosen between alternatives with no strong reason either
  way. These are the ones worth your time.
- **[fix]** means the old value was a stale copy of something Prusa has since changed,
  a slicer default left over from before the setting existed, or plainly wrong.
- "Kept different on purpose" lists differences that were examined and left alone.
- "Open questions" are things only you can answer.

The first three sections cover what applies across materials. The per-material
sections after them hold the detail.

The print presets were cleaned up a day later; their part starts at the heading
"Print presets (2026-12-06)" near the end of this file.

## Rules that were applied everywhere

- **Your own tuning was kept.** On the XL and Mk3 a value was changed only if it equalled
  a value Prusa's preset had in an older version (a stale copy), or equalled the slicer's
  built-in default for a setting that did not exist when the preset was made. Anything
  else was treated as yours and left in place.
- **Multi-material and tool-change settings are gone from the source** (ramming, cooling
  moves, loading and unloading speeds, wipe-tower purge, spool weight and similar). The
  Voron and Mk3 do not use them. On the XL they now come from the Prusa preset named as
  `base:` and follow Prusa's updates.
- **Every XL and Mk3 filament has a Prusa `base:`.** Presets that had none got the
  nearest one; it supplies the tool-change settings and anything you never set. Your
  temperatures, flow, retraction and cooling stay in the YAML.
- **Start gcode is one template per printer.** The nozzle and printer-model conditionals
  from Prusa's presets are replaced by `pressure_advance` (per nozzle where it differs)
  and, on the XL, `heatbreak_temp`. Values for hardware you do not own were dropped. On
  the XL the `M900` line that ran before `M572` was dropped (the firmware uses whichever
  comes last). On the Mk3 the second, linear advance 1.0 line was dropped (the firmware
  ignores it once a 1.5 value has been set).

## Picks that cut across materials

- **[pick] Voron retraction speed is now the printer's 40 mm/s for every filament.**
  Twelve Voron presets (PLA, HTPLA, ABS, ABS-CF, ASA, ASA-CF at both nozzles, PP+GF30)
  carried `filament_retract_speed` 20 and `filament_deretract_speed` 20, copied from a
  2023 Mk3 PLA preset, and Easy Nylon carried 50/50. PETG, PETG-CF, PET-CF and the newer
  nylons already used the printer's 40/40. To go back to 20 for everything, set
  `retract_speed: 20` and `deretract_speed: 20` in `source/printers/voron.yaml`; to go
  back for one material, put the two filament keys in its Voron block.
- **[fix] Mk3 linear advance now uses 1.5 values everywhere.** Several Mk3 presets
  (PLA, HTPLA, HIPS, Bridge, Easy Nylon, PC, PC-CF) carried linear advance 1.0 numbers
  (`K10`, `K18`, `K30`); they now use the 1.5 values from Prusa's current presets, per
  nozzle. Four presets that set no linear advance at all (`PLA @Mk3 0.6mm`,
  `PETG @Mk3 0.6mm`, `PETG-CF @Mk3 0.6mm`, `PC-ABS @Mk3`) now do. This needs MK3S
  firmware 3.9 or newer; both printers run 3.13 (confirmed 2026-12-06).
- **[fix] XL pressure advance is seeded from Prusa's current numbers** and is now yours
  to change: it no longer follows Prusa's updates. Two stale values were refreshed
  (PETG family 0.055 -> 0.053 at 0.4mm; PLA family 0.02 -> 0.022 at 0.6mm). `PA6 @XL`
  and `PA612 @XL` emitted no pressure advance or heatbreak temperature and now do.
- **[pick] Voron filaments that had no pressure advance now have seeds**, all
  unverified: Bridge and Easy Nylon 0.03 (from `PA6 @Voron`; you have since set the
  nylons to 0.04), HTPLA 0.0325 (from PLA), PP+GF30 0.02. HTPLA and PP+GF30 previously
  sent a Marlin `M900` command, which Klipper does not understand. (They were also given
  acceleration limits; those are gone for every filament, see below.)
- **[fix] PETG on the XL lost stale copies of old Prusa values:** `PETG @XL` bed
  85 -> 80, first layer temperature 240 -> 250 and max volumetric speed 9.5 -> 12;
  `PETG-CF @XL` bed 85 -> 80. If any of those was your own choice, put it back in the
  XL block.
- **[pick] ASA on the Voron now uses ABS's cooling** (`cooling_slowdown_logic`
  `consistent_surface`, `fan_below_layer_time` 90 -> 30, `max_fan_speed` 30 -> 25,
  `min_print_speed` 20 -> 15, `overhang_fan_speed_1` 35 -> 40). You changed these on ABS in December 2025 and not on ASA.
- **Renamed:** `PA6-CF-GF @Voron 0.6mm` is now `PA6-CF @Voron 0.6mm` (PrusaSlicer and
  Orca). A 3MF project that names the old preset needs it re-selected.

## Answered on 2026-12-06

- **Old hand-made Orca presets for ABS and PLA on the Voron:** almost certainly wrong;
  their numbers are discarded. PrusaSlicer's values stand.
- **PET-CF fan:** off everywhere, as the vendor says. `bridge_fan_speed` 25 -> 0,
  `max_fan_speed` 10 -> 0, dynamic overhang fan (20%/10%) off, on the Voron and the XL.
  Short layers still slow down (`slowdown_below_layer_time` 20, `min_print_speed` 15).
- **`PA6 @Voron` extrusion multiplier:** 0.76 -> 0.97. The 0.76 was measured, but on
  filament that was probably damp; 0.97 is PA6-CF's value, calibrated on dry filament.
  It is a seed for PA6, not a calibration.
- **Voron extruder heater:** `max_power` is 1.0 on purpose (high-temperature filament
  at speed through the 0.6mm nozzle). `CLAUDE.md` said 0.7 and is corrected.

## Answered on 2026-12-06, after your review

Your own edits (committed as you made them): Bridge, Easy Nylon and PA6 on the Voron
pressure advance 0.03 -> 0.04; PLA's `cooling_slowdown_logic: consistent_surface` moved
from the Mk3 block to the family, so the Voron PLA presets get it too; `Normal @XLIS
HF0.6mm` on `0.25mm SPEED @XLIS HF0.6`; `PLA soluble @XL` removed.

Your answers, and what they changed:

- **Voron 0.4mm print presets carry the nozzle in their name:** `Normal @Voron` ->
  `Normal @Voron 0.4mm`, `Slow @Voron` -> `Slow @Voron 0.4mm`, `Structural @Voron` ->
  `Structural @Voron 0.4mm`, `Tensile test @Voron` -> `Tensile test @Voron 0.4mm`, and the
  Orca process `Normal @Voron` -> `Normal @Voron 0.4mm`. A 3MF project that names an old
  preset needs it re-selected. Voron filament names are unchanged (`PLA @Voron` is still
  the 0.4mm preset); say so if you want those to carry `0.4mm` too. It is one line in
  `source/printers/voron.yaml` (`suffix`).
- **Abrasive filaments on the Mk3:** both Mk3 printers have abrasive-safe nozzles, so
  `PETG-CF @Mk3`, `PETG-CF @Mk3 0.6mm` and `PC-CF @Mk3` stay, and the warning is gone from
  their notes. `CLAUDE.md` is corrected.
- **Voron retraction is the printer's for every filament:** 0.6mm on the 0.4mm nozzle and
  0.8mm on the 0.6mm nozzle (already the Voron printer presets' values). The per-filament
  overrides are removed: PLA and HTPLA 1mm -> 0.6 / 0.8, `PETG @Voron` 1mm -> 0.6
  (`PETG-CF @Voron` is back at the 0.6 it had before the cleanup), and **[pick]** `PA6 @Voron` 3mm -> 0.6 / 0.8. PA6's 3mm was the vendor's
  number for that filament; I took your answer to cover it because the PA6-CF notes
  record that long nylon retractions clog this hotend. To restore it, put
  `filament_retract_length: 3` back in PA6's Voron block in `source/filaments/nylon.yaml`.
  PA6-CF keeps its own 0.8mm (it applies on the XL too).
- **Mk3 firmware is 3.13:** linear advance 1.5 is supported, so the values stand. The
  start gcode of the four Mk3 printer presets now says `M115 U3.13.0` (was `U3.8.1`).
  That line makes the printer offer an update when its firmware is older than the
  number, so 3.13.0 keeps it quiet. Prusa's current presets say 3.14.1.
- **PLA Pro:** 10 mm³/s was set because 15 gave extrusion problems on long, fast moves.
  XL and Mk3 keep 10 on any nozzle and get 15 at 0.6mm; the Voron runs 15 (0.4mm) and 20
  (0.6mm). New presets: `PLA Pro @Voron`, `PLA Pro @Voron 0.6mm`, `PLA Pro @XL HF0.6mm`,
  `PLA Pro @Mk3`, `PLA Pro @Mk3 0.6mm`. They take everything else from PLA on that
  printer. Delete a variant under `PLA Pro` in `source/filaments/pla.yaml` to drop one.
- **[pick] `Slow @XLIS HF0.6mm` layer height 0.32 -> 0.25**, following your change to
  Normal. Prusa has no 0.25mm STRUCTURAL preset for that nozzle, so Slow keeps
  `0.32mm STRUCTURAL @XLIS HF0.6` as its base (for the speeds) and sets the layer
  height. It still has one more top and one more bottom layer than Normal.

## Per-filament acceleration limits removed (2026-12-06)

Every Voron filament sent `SET_VELOCITY_LIMIT ACCEL=...` in its start G-code (4000 for
PLA, 3000 for PETG, ABS and ASA, 2000 for the fibre-filled filaments and nylons). It
never limited anything: PrusaSlicer sends `M204` ten lines later and at every feature
change, Klipper keeps one acceleration value, and the last command wins. Every print
ran at the print preset's accelerations, and still does. Your decision: remove the
line. So:

- The line is gone from all 25 Voron filament presets (and from their Orca presets,
  whose filament start G-code is now empty), and the `max_accel` var is gone from the
  filament source. No print changes.
- Mentions of a "ceiling" or `max_accel` further down in this file are history.
- `CLAUDE.md` no longer lists per-filament ceilings, and the comment on `max_accel` in
  `voron/printer.cfg` now says what it is: the startup value, not a cap. (Only the
  comment changed. Your old presets sent 5000 for travel and Klipper ran it.)
- Acceleration is the print preset's: Normal 2500 on perimeters and 3000 on infill;
  Slow and Structural 2000, and 1500 on external perimeters. Use Slow or Structural for
  fibre-filled and nylon filaments, as you already do.

## Filament presets removed in the filament cleanup (2026-12-05)

Not mentioned anywhere else in this file: `FlexPLA @Mk3`, `PETG-PLA @XL` and
`PLA-PETG @XL` were removed. A 3MF project that uses one needs another filament
selected. They can be restored from git (`git show 388bdcc:"prusaslicer_settings/filament/NAME.ini"`).

## Questions only you can answer

- **`PET-CF @Voron 0.6mm` pressure advance** is 0.01; its old notes said 0.04.
- **Easy Nylon** has cooling on for the Mk3 and off for the Voron.
- **Calibration records:** only `PET-CF @Voron 0.6mm` (temperature and flow, 2026-09-05)
  and `ABS @Mk3` (flow, 2019-12-12) had evidence. Every other preset still says "none
  recorded"; add `calibration:` to the ones you trust.


## PLA family

The file went from 181 to 127 lines. PLA Pro, PLA Wood and HTPLA are
`like: PLA` and hold only what differs from PLA. (Since then: `PLA soluble @XL` was
removed and PLA Pro gained Voron and Mk3 presets; see the top of this file.)
No calibration is recorded: no note, commit message or CLAUDE.md line says any PLA value
was calibrated.

The owner's own tuning on the XL and Mk3
presets is kept. A value there was changed only if it was a stale copy of an old Prusa
value, or a PrusaSlicer default left over from before the setting existed.

### PLA

- **[fix]** `PLA @Mk3` and `PLA @Mk3 0.6mm`, linear advance: was `M900 K30` (0.25, 0.4
  and 0.8 nozzles) and `K18` (0.6), which are firmware linear advance 1.0 numbers, and
  the 0.6mm preset emitted no `M900` at all. Both now use Prusa's linear advance 1.5
  values from `Prusament PLA`: 0.05 at 0.25 and 0.4, 0.04 at 0.6, 0.01 at 0.8.
- **[fix]** `PLA @XL` (and the XL children), pressure advance at a 0.6 nozzle: 0.02 ->
  0.022. Prusa's current preset uses 0.022. `PLA @XL HF0.6mm` already had 0.022. It no
  longer overrides the value because the shared per-nozzle list now gives 0.022.
- New base for the Mk3 presets: `Prusament PLA`. This was the preset's parent when it
  was created in 2019, and the XL uses Prusament too. Values that were equal to it are
  now inherited: bed 60, fan settings, 15 mm³/s, 215 °C. It changes one setting:
  `full_fan_speed_layer` 0 -> 4. The 0 was PrusaSlicer's default, written when the key
  first appeared in 2022. On `PLA @Mk3 0.6mm`, `end_filament_gcode` '' -> Prusa's
  comment-only line, which does nothing.
- **[pick]** `PLA @Mk3 0.6mm` `cooling_slowdown_logic` uniform_cooling ->
  consistent_surface. The owner chose consistent_surface on `PLA @Mk3` in 2026. The 0.6mm
  preset predates the setting, so its uniform_cooling was only the default.
- `PLA @Voron`, `PLA @Voron 0.6mm`: `filament_retract_speed` and
  `filament_deretract_speed` 20/20 -> the printer's 40/40. Retraction speeds belong to
  the Voron printer preset, a rule applied to every Voron filament in this review.
- **[pick]** `filament_cost` 20 (Voron, Mk3) -> 25 on every printer. It is one material,
  so it gets one price. 25 was the newer value, typed into the XL preset in 2025 (Prusa's
  is 27.99).
- **[pick]** `filament_colour` '#FF3232' (Voron, Mk3) -> '#FF8000' on every printer.
  The red matched Prusa's PLA colour from bundle 1.0.3, so it was a stale copy and not
  a choice. Orange is Prusa's current colour and what the XL already showed.
- Notes: dropped Prusa's marketing sentence. PLA has no notes now.
- Tool-change settings: removed `filament_minimal_purge_on_wipe_tower` 30,
  `filament_spool_weight` 193 and `filament_unloading_speed` 100 from the XL block. All
  XL PLA presets now take Prusa's 15, 278 and 40. The 100 and 193 matched old Prusa
  versions. The Mk3 spool weight goes from 0 to Prusa's 278.

Kept different on purpose:
- The owner's XL cooling: `min_print_speed` 12 and `slowdown_below_layer_time` 20 on
  every XL PLA preset (Prusa: 15 and 10, or 14 at HF0.6). This is now in the XL block.
- The owner's Mk3 tuning, now in the Mk3 block:
  - `filament_retract_length` 1, with retract and deretract speeds 20/20 (set in 2023);
  - `min_print_speed` 10 (lowered from 15 in 2023);
  - `slowdown_below_layer_time` 20 (set back from 30 in 2025);
  - `cooling_slowdown_logic` consistent_surface (2026);
  - `filament_vendor` "(Unknown)", which the new base would otherwise have turned into
    Prusa Polymers.
- Nozzle temperatures: Voron 230/230 (Rapido), XL 230/225 (Prusa), Mk3 215 and 225 at
  0.6. Different hotends, and the 0.6 Mk3 preset is hotter for flow.
- (`filament_retract_length` 1 on the Voron presets was kept here at first; on 2026-12-06
  it became the printer's 0.6 / 0.8. See the top of this file.)
- Max volumetric speed per printer and nozzle: Voron 20 and 26, XL 15 and 30 at HF0.6
  (Prusa's), Mk3 15.
- Voron cooling policy (fan 100% always, `min_print_speed` 15, slowdown 10 s,
  uniform_cooling). The Voron is enclosed.
- Voron pressure advance 0.0325 and accel ceiling 4000 (CLAUDE.md) on both nozzles.

Open questions:
- `PLA @Voron 0.6mm` got its pressure advance (0.0325) and slowdown by copying the 0.4mm
  preset in Sep 2026. Worth a PA calibration at 0.6.
- `filament_vendor` is "(Unknown)" on the Voron and Mk3 and "Prusa Polymers" on the XL
  (from the base). If the PLA is one brand, set `filament_vendor` in PLA's `values`.

New bases: `PLA @Mk3`, `PLA @Mk3 0.6mm` -> `Prusament PLA`. The XL bases are unchanged
(`Prusament PLA @XLIS`, now on the XL block; `Prusament PLA @XL HF0.6` on HF0.6).

### PLA Pro

- `like: PLA`; max volumetric speed is its only difference. Revised 2026-12-06 with your
  numbers: XL and Mk3 10 mm³/s (15 at 0.6mm), Voron 15 (0.4mm) and 20 (0.6mm). The 10
  is deliberate: 15 gave extrusion problems on long, fast moves.
- Presets: `PLA Pro @XL` (as before), and new on 2026-12-06 `PLA Pro @XL HF0.6mm`,
  `PLA Pro @Voron`, `PLA Pro @Voron 0.6mm`, `PLA Pro @Mk3`, `PLA Pro @Mk3 0.6mm`.
- Its explicit `base: Prusament PLA @XLIS` was dropped because it inherits the same base
  from PLA. Prusa has no generic PLA+ preset that would be closer.
- Notes: Prusa's marketing sentence dropped. No notes.

Kept different on purpose:
- Everything else is PLA's for that printer, including temperatures, pressure advance
  and cooling. Nothing is calibrated for PLA Pro itself.

### PLA Wood

- `cooling_slowdown_logic` uniform_cooling -> consistent_surface and
  `cooling_perimeter_transition_distance` 0 -> 10, the values of PLA @XL and Prusa's wood
  preset. The preset was last saved in PrusaSlicer 2.8, before these settings existed,
  so the old values were only the defaults.
- New base: `Prusament Woodfill @XL` (was `Prusament PLA @XLIS`). It is Prusa's
  wood-filled PLA on the XL, so future Prusa changes for wood (tool-change ramming,
  cooling) reach this preset. Nothing else changes, because PLA Wood or PLA sets every
  value where the two bases differ. The colour stays orange.
- It also gets the PLA changes: pressure advance 0.022 at 0.6, and the tool-change
  settings from Prusa.
- Notes: Prusa's marketing sentence dropped. No notes.

Kept different on purpose:
- 205/205 °C, 7 mm³/s, density 1.15. These are the owner's numbers for this filament
  (Prusa Woodfill: 195 °C, 10 mm³/s, 1.2).
- `filament_cost` 25 (from PLA). Prusa Woodfill is 39.9, but 25 is what this preset
  already used.
- The owner's XL cooling, `min_print_speed` 12 and slowdown 20, inherited from PLA.

### PLA soluble

Removed by you on 2026-12-06.

### HTPLA

- **[fix]** `HTPLA @Voron` start gcode: Marlin `M900 K30`/`K18` (Klipper ignores it, and
  there was no accel ceiling) -> the Voron template `SET_PRESSURE_ADVANCE ADVANCE=0.0325`
  plus `SET_VELOCITY_LIMIT ACCEL=4000`, inherited from PLA. Both numbers are seeds from
  `PLA @Voron` and are unverified. Removed the matching Orca `filament_start_gcode`;
  Orca now enables pressure advance 0.0325 and limits accel to 4000.
- **[pick]** `HTPLA @Voron` `filament_max_volumetric_speed` 0 (unlimited) -> 15. 15 was
  its value until Aug 2025 and is what `HTPLA @Mk3` uses. The preset covers both Voron
  nozzles.
- **[fix]** `HTPLA @Mk3` linear advance K30/K18 (LA 1.0) -> 0.05/0.05/0.04/0.01 (Prusa's
  LA 1.5 values; `Generic PLA` and `Prusament PLA` agree), inherited from PLA.
- HTPLA is now `like: PLA`. It shares PLA's Voron cooling, bed, accel and pressure
  advance, and PLA's Mk3 linear advance and vendor.
- New base for `HTPLA @Mk3`: `Generic PLA` (its parent when created in 2019; it is not a
  Prusament product). It changes one setting: `full_fan_speed_layer` 0 -> 4, where the
  0 was only PrusaSlicer's default. The vendor stays "(Unknown)".
- **[pick]** `HTPLA @Mk3` `cooling_slowdown_logic` uniform_cooling -> consistent_surface,
  from `PLA @Mk3` (the owner's choice there). HTPLA's preset predates the setting.
- **[pick]** `HTPLA @Voron` `slowdown_below_layer_time` 15 -> 10, to agree with
  `PLA @Voron`, which the owner retuned in Aug 2026. The 15 was copied from PLA's value
  of the time.
- **[pick]** `HTPLA @Voron` `filament_colour` '#FF3232' -> '#CC66FF' (HTPLA's Mk3 colour;
  one colour per material, and it tells HTPLA apart from PLA).
- **[pick]** `HTPLA @Voron` `filament_cost` 20 -> 25 (as on the Mk3 and for PLA).
- `HTPLA @Voron`: retraction speeds 20/20 -> the printer's 40/40, and the comment-only
  `end_filament_gcode` removed. Both follow Voron rules applied to every Voron filament.
- Notes: replaced Prusa's list of tested brands (Mk3) and marketing sentence (Voron)
  with one line: "High-temperature (annealable) PLA such as Proto-pasta HTPLA."

Kept different on purpose:
- `HTPLA @Mk3` keeps the owner's 2020 tuning:
  - `extrusion_multiplier` 0.95;
  - `filament_retract_restart_extra` 0.05;
  - `slowdown_below_layer_time` 60;
  - `min_print_speed` 15;
  - the printer's retraction, not PLA @Mk3's 1 mm at 20/20. The YAML resets those three
    keys with `null`.
- Nozzle temperatures: Voron 255, first layer 260; Mk3 245. Different hotends.

Open questions:
- HTPLA on the Voron has never been calibrated. Pressure advance 0.0325, accel 4000 and
  15 mm³/s are seeds. Since it is one preset for both nozzles, a calibration might call
  for splitting it into 0.4 and 0.6 variants (the 0.4 one would keep the name
  `HTPLA @Voron`).
- Vendor: if it is Proto-pasta HTPLA, set `filament_vendor` in HTPLA's `values`.


## PETG and PET

**[fix]** means the old value was stale or wrong. **[pick]** means I chose between values
with no strong reason, so please look at these. Values that come "from the base" follow
Prusa's system preset and will change when Prusa changes it.

### PETG

- **[fix]** `PETG @XL` `filament_max_volumetric_speed` 9.5 -> 12. The 9.5 was Prusa's value
  in 2.0.2; 12 is Prusa's current value for this preset. There is no calibration behind 9.5.
- **[fix]** `PETG @XL` `first_layer_temperature` 240 -> 250. 240 was Prusa's value in 2.1.10.
- **[fix]** `PETG @XL` `bed_temperature` and `first_layer_bed_temperature` 85 -> 80. 85 was
  Prusa's value in 1.12.3.
- **[fix]** `PETG @XL` pressure advance at 0.4mm 0.055 -> 0.053, which is Prusa's current value.
  The 0.25mm (0.18) and 0.6mm (0.032) values and the heatbreak target (36) already matched.
- **[fix]** `PETG @XL` `cooling_slowdown_logic` uniform_cooling -> consistent_surface,
  `cooling_perimeter_transition_distance` 0 -> 10, and `filament_infill_max_crossing_speed`
  0 -> 110. The old values were the defaults from before these settings existed, and the
  preset now follows Prusa's tuning for them.
- **[pick]** The two Mk3 PETG presets now share one set of your Mk3 tuning (in the Mk3
  printer block) where they used to disagree: `slowdown_below_layer_time` 30 on both
  (`PETG @Mk3` had 20, which was Prusa's 1.2.0 value; 30 is yours from the 0.6mm preset);
  `min_fan_speed` 60 on both (`PETG @Mk3 0.6mm` had 50); `full_fan_speed_layer` 3 on both
  (`PETG @Mk3 0.6mm` had Prusa's 5); `bed_temperature` 85 on both (`PETG @Mk3 0.6mm` had
  Prusa's 90).
- **[fix]** `PETG @Mk3 0.6mm` start gcode was empty, so it set no linear advance at all.
  It now gets `M900 K0.04`, Prusa's value for a 0.6mm nozzle.
- **[fix]** `filament_cost` is now 25 on every PETG preset. `PETG @XL` (36.29, Prusa's old
  2.1.1 price) and `PETG @Mk3 0.6mm` (36.29, from its base) change.
- **[pick]** `filament_vendor` is now `Prusa Polymers` on every PETG preset, as on the
  Voron. `PETG @Mk3` changes from `(Unknown)`. The colour, density and type were already
  the same everywhere and now live at family level.
- `PETG @Mk3` base `Generic PET` -> `Generic PETG`. This is the same Prusa preset under its
  current name; the preset's `inherits` line changes and nothing else.
- `PETG @Mk3 0.6mm` dropped an empty `end_filament_gcode`, so it gets the base's comment-only
  end gcode. This has no effect on the print.
- Tool-change settings removed (multi-material only): on the Voron, ramming, cooling moves,
  loading and unloading speeds, minimal purge and spool weight; on the XL, minimal purge
  (50 -> 35), unloading speed (100 -> 60) and spool weight, which now come from the base; on
  `PETG @Mk3 0.6mm`, spool weight.

Kept different on purpose:
- Voron cooling (fan always on, 20-50%, 85% bridges, dynamic overhang fan), bed 85,
  245/250C and flow 0.98: this is the owner's own Voron preset.
- (Voron retraction of 1mm on the 0.4mm nozzle was kept here at first; on 2026-12-06 it
  became the printer's 0.6mm. See the top of this file.)
- `PETG @XL` `extrusion_multiplier` 0.95 (Prusa 1.0) and `PETG @Mk3` 0.97: owner-set flow values.
- Mk3 temperatures: 245C (`PETG @Mk3`) and 250/250C (`PETG @Mk3 0.6mm`). The Mk3 has a Revo
  hotend and its PETG temperatures were tuned by hand in the past ("lower Revo temps",
  2022). The 250 matches a 2019 Prusa value, but it is a common number and a temperature.
- Mk3 retraction 1.5mm with 0.8mm lift (Prusa 1mm and 0.2mm): an owner-set retraction.
- Restored after the first pass had reverted them to Prusa's values: the owner's Mk3 cooling,
  `max_fan_speed` 90, `bridge_fan_speed` 66 and `disable_fan_first_layers` 2 on both Mk3
  presets, `min_fan_speed` 60 and `full_fan_speed_layer` 3 on `PETG @Mk3`, and bed 85.
  The 0.6mm preset's `filament_retract_speed` 20, `filament_deretract_speed` 10 and
  `filament_retract_restart_extra` 0.1 are also back.

Open questions:
- Is your PETG actually Prusament? The Voron preset says Prusa Polymers and Prusament
  orange, but its cost (25) is below Prusament's price and the Mk3 preset said `(Unknown)`
  on a Generic base. If it is generic PETG, change `filament_vendor` in the family values.

### PETG-CF

- Now `like: PETG` and lists only what differs: abrasive, cost, the accel ceiling (2000) and
  pressure advance (0.045) on the Voron, flow, temperatures, and the XL and Mk3 values below.
  Explicit values went from 70 to 18.
- **[fix]** `PETG-CF @XL`, `PETG-CF @Mk3` and `PETG-CF @Mk3 0.6mm` `filament_abrasive`
  false -> true. A CF filament is abrasive on every printer. (Both Mk3 printers have
  abrasive-safe nozzles: confirmed 2026-12-06.)
- **[fix]** `PETG-CF @Mk3` base `Generic PET` -> `Prusament PETG Carbon Fiber`, and
  `PETG-CF @Mk3 0.6mm` base `Generic PET` -> `Prusament PETG Carbon Fiber @0.6 nozzle`.
  These are Prusa's presets for this material on the MK3S. The temperatures, flow, max
  volumetric speed and retraction you set are unchanged.
- **[pick]** PETG-CF on the Mk3 now takes PETG's Mk3 cooling and retraction speeds instead
  of its own, as it already does on the Voron, where the two are identical. `max_fan_speed`
  75 -> 90 and `bridge_fan_speed` 75 -> 66 (both yours; I picked PETG's). The rest were not
  yours: `min_fan_speed` 30 -> 60 and `disable_fan_first_layers` 3 -> 2 (both were the old
  Generic base's values), and `full_fan_speed_layer` 0 -> 3 (0 was the slicer default). On
  `PETG-CF @Mk3 0.6mm` the retraction speeds are now 20/10 with 0.1 restart extra (they were
  the printer's). The bed stays 85 and the slowdown stays 30.
  **Fan speeds changed again on 2026-12-06, at your request:** PETG's fan was too much for
  a carbon-fibre filament, so both PETG-CF Mk3 presets now use the numbers from Prusa's own
  PETG-CF preset: `min_fan_speed` 30, `max_fan_speed` 50, `bridge_fan_speed` 50. Against
  your old preset that is min 30 unchanged, max 75 -> 50 and bridge 75 -> 50. To have your
  old 75s back, change the two values in the PETG-CF Mk3 block of
  `source/filaments/petg.yaml`.
- **[pick]** `PETG-CF @Mk3` `extrusion_multiplier` 1.0 -> 0.97. Nobody chose the 1.0: it is
  the default, which came through the Generic base. It now inherits PETG's Mk3 flow, which is
  yours. The 0.6mm preset keeps its own 0.9.
- `PETG-CF @Voron` (0.4mm) retraction follows `PETG @Voron`: since 2026-12-06 that is the
  printer's 0.6mm.
- **[pick]** `filament_cost` is 40 on every preset (it was 40 on the Voron, 50 on the XL and
  70 on the Mk3). I took the Voron's, as the most recently made.
- **[pick]** `PETG-CF @XL` `filament_colour` #BBBBBB -> #FF8000, matching the Voron and Mk3
  presets. This only changes the colour shown in the slicer.
- **[fix]** `PETG-CF @XL` pressure advance at 0.4mm 0.055 -> 0.053 (Prusa's current value), now
  inherited from PETG.
- **[fix]** `PETG-CF @XL` `bed_temperature` and `first_layer_bed_temperature` 85 -> 80 (85 was
  Prusa's 1.12.3 value). `cooling_slowdown_logic`, `cooling_perimeter_transition_distance` and
  `filament_infill_max_crossing_speed` now follow Prusa, as for PETG.
- **[fix]** `PETG-CF @Mk3 0.6mm` start gcode was empty; it now gets `M900 K0.04`.
- `filament_vendor` on the Mk3 presets `(Unknown)` -> `Prusa Polymers` (inherited from PETG;
  see the PETG open question).
- Notes: dropped Prusa's "manufacturers tested with PET" list from the Mk3 preset. Added one
  line about which nozzles are abrasive-safe.
- Tool-change settings removed: the same set as PETG on the Voron and XL.

Kept different on purpose:
- `filament_type` is `PETG-CF` on the Voron and `PETG` on the XL and Mk3. Prusa types its own
  PETG-CF as PETG so the printer's filament-type check accepts it; the Voron has no such check
  and puts the type in the output file name.
- Voron: flow 0.95 (PETG 0.98), pressure advance 0.045 (PETG 0.05), and temperatures 5C
  (0.4mm) and 10C (0.6mm) above PETG.
- `PETG-CF @XL` max volumetric speed 8 (Prusa 12; not an old Prusa value, so owner-set).
- Mk3: 260C on any nozzle (Prusa 265) and, on 0.6mm, 265C, flow 0.9, 7 mm3/s, retraction
  2mm with 1mm lift. All owner-set.

### PET-CF

- **[fix]** `PET-CF @XL` now has a base, `Prusament PETG Carbon Fiber @XL`, for the tool-change,
  ramming, wipe and travel settings only (a YAML comment says so). Prusa has no PET-CF preset
  for a 0.4mm XL. Every material and cooling value is stated in the family, so none of
  Prusa's PETG-CF material values reach this preset; `extrusion_multiplier` is pinned at 1
  against the base's 1.03. The preset is still not like PETG-CF.
- **[fix]** `PET-CF @XL` pressure advance at 0.4mm 0.055 -> 0.053. The old numbers were copied
  from PETG-CF's stale ones; 0.053 is Prusa's current value for its base.
- **[fix]** `PET-CF @XL` `filament_infill_max_crossing_speed` 0 -> 110 (from the base; 0 was the slicer default). At
  8 mm3/s this preset never prints infill that fast anyway.
- Shared policy moved to the family: the cooling settings (identical on the Voron and XL),
  bed temperature, and the material facts. The printer blocks keep only temperature, max
  volumetric speed, pressure advance and the accel ceiling (and flow on the XL).
- `PET-CF @Voron 0.6mm` calibration recorded: temperature and flow, 2026-09-05 (from its
  notes: 305C, flow 1.0; CLAUDE.md also says the Voron preset was calibrated at 305C). Pressure
  advance, max flow and retraction are not done. Nothing is recorded for the 0.4mm preset:
  its 305C comes from the 0.6mm test.
- Notes cut from about 25 lines to 2 (Voron) and 4 (XL): brand, abrasive warning, vendor
  range, and the XL compromise. Dropped: the TDS restatement, "UNCALIBRATED" lists, the
  Orca counterpart line, and a remark that the extruder heater's max_power is 1.0 (see
  "For the shared files" below).
- Removed an empty `end_filament_gcode` (the Voron gets it from the printer file; the XL now
  gets the base's comment-only one).
- Tool-change settings removed: on the Voron, ramming, cooling moves, loading and unloading
  speeds, minimal purge and spool weight. On the XL, every one of them now comes from the
  base. The ones that change are minimal purge (50 -> 35), unloading speed (100 -> 60),
  unloading start speed (100 -> 60) and spool weight; the rest (ramming, cooling moves,
  loading, stamping, travel lift, retraction 0.8mm with 0.15mm lift, wipe) were already
  the same as the base.

Kept different on purpose:
- Voron 305C against XL 290C: the hotends justify it (CLAUDE.md).
- Max volumetric speed: 10 (Voron 0.4mm), 16 (Voron 0.6mm), 8 (XL). All are uncalibrated seeds.
- The fan: answered 2026-12-06, now off everywhere (see the top of this file). It used to
  run for layers under 20s (up to 10%), bridges (25%) and steep overhangs (20%, 10%).
- `PET-CF @XL` `idle_temperature` 150 (the base has 70). You chose it when you derived the
  preset (PETG-CF @XL has 70), so it stays in the XL block with a comment.
- Pressure advance 0.04 (0.4mm) and 0.01 (0.6mm). Smaller on the bigger nozzle is the expected
  direction. Neither is calibrated.

Open questions:
- `PET-CF @Voron 0.6mm` pressure advance: the PrusaSlicer preset has used 0.01 since it was
  made, but its notes said 0.04, which the Orca preset still had then. I kept 0.01. The pressure
  advance test will settle it.
- `PET-CF @XL` `filament_type` is `PET-CF`. Prusa types its own PET-CF presets `PET`, which the XL
  firmware's filament check recognises. If the printer complains about a type mismatch, use `PET`
  in the XL block.


## ABS, ASA, HIPS

File: `source/filaments/abs_asa.yaml`. Structure change: ASA is now the parent and ABS is
`like: ASA`. ASA holds the Voron temperatures, flow ratio and the one cooling policy
both materials share; ABS changes only its material facts, pressure advance, max flow
and its own Mk3 block. On the Mk3 the two presets keep your own (different) tuning,
so ABS's Mk3 block restates the few values where ASA's would otherwise show through
(bed 110, retraction speeds reset with `null`). ABS-CF stays `like: ABS`, ASA-CF
`like: ASA`.

Mk3 rule used: your own tuning on the Mk3 presets stays. A value was changed only when
it was a stale copy of an old Prusa value, a default left over from before a setting
existed, or a linear advance fix.

New bases: `ASA @Mk3` now has `base: Prusament ASA` (it had none). `ABS @Mk3` keeps
`Prusa ABS`, `HIPS @Mk3` keeps `Prusa HIPS`.

### ASA

- **[pick]** `ASA @Voron`, `ASA @Voron 0.6mm` (and through `like`, both ASA-CF presets):
  cooling now matches ABS. `cooling_slowdown_logic` `uniform_cooling` -> `consistent_surface`,
  `fan_below_layer_time` 90 -> 30, `max_fan_speed` 30 -> 25, `min_print_speed` 20 -> 15,
  `overhang_fan_speed_1` 35 -> 40. The two presets were identical in 2023 apart from
  `max_fan_speed` and `overhang_fan_speed_1`; on 2025-12-17 you re-saved both a minute
  apart and changed these four values on ABS only (ABS also later got its pressure
  advance and max flow retuned). I took ABS's as the newer, deliberate policy. For
  `overhang_fan_speed_1` there was nothing to go on, so ABS's 40 it is.
- **[fix]** All ASA presets: `filament_cost` 42.69 -> 35.28. 42.69 is Prusament ASA's price
  in Prusa's 2.1.1 profiles; 35.28 is the current one. The ASA-CF presets inherit it.
- **[fix]** `ASA @Mk3`: `start_filament_gcode` linear advance `M900 K0.02` for every nozzle
  -> Prusa's current per-nozzle values 0.04 (0.25 and 0.4), 0.02 (0.6), 0.01 (0.8).
- **[fix]** `ASA @Mk3`: `slowdown_below_layer_time` 20 -> 15; 20 is Prusa's value from
  version 1.0.0 of its profiles.
- `ASA @Voron`, `ASA @Voron 0.6mm`: `filament_retract_speed` and `filament_deretract_speed`
  20 -> unset (Voron convention: retraction speeds live in the printer preset).
- Multi-material settings: `filament_ramming_parameters` and `filament_spool_weight` removed; the
  Voron gets PrusaSlicer defaults, `ASA @Mk3` now takes all tool-change keys from its base.

Kept different on purpose:
- Voron `extrusion_multiplier` 0.9 and `ASA @Mk3` 0.95: both set by you (2025-12 and
  2023), and flow ratio is per printer.
- Voron 260C nozzle, 105C bed: your values, shared with ABS.
- Voron max flow 11 (0.4) / 14 (0.6) against ABS's 15 / 19: you lowered ASA 0.6 from 16 to
  14 in 2026-09, so the gap looks deliberate.
- `ASA @Mk3` keeps your 2023 tuning over Prusament ASA: `bridge_fan_speed` 80, dynamic
  overhang fan speeds 80/60/50/30, `fan_below_layer_time` 90, `max_fan_speed` 40, bed 105C,
  retraction speeds 20/20, empty `end_filament_gcode`.

### ASA-CF

- Inherits every Voron cooling change listed under ASA (same values, same reasons) and
  the cost change.
- Retraction speeds 20/20 removed (Voron convention); ramming and spool weight removed.
- Moved the +5C temperatures from family level into the Voron block (no output change).
- Added a one-line note: abrasive, hardened nozzle only.

Kept different on purpose: `filament_abrasive`, 265C nozzle, `max_accel` 2000 (CF ceiling
from CLAUDE.md). Pressure advance and max flow are the same as ASA.

### ABS

- **[fix]** `ABS @Mk3`: `disable_fan_first_layers` 3 -> 4 (Prusa's). 3 is both Prusa's
  value from 1.1.1 and the PrusaSlicer default, and the preset has had it since 2019.
- **[pick]** All ABS presets (Voron 0.4/0.6, Mk3, and both ABS-CF): material facts unified.
  `filament_vendor` "Prusa Polymers" (Voron) / "(Unknown)" (Mk3) -> "(Unknown)",
  `filament_colour` #FFF2EC (Voron) -> #FB0207, `filament_cost` 42.69 (Voron) -> 25.
  The Voron values were copied from ASA (identical vendor, colour and old Prusament ASA
  price; Prusa Polymers makes no ABS in Prusa's profiles). The Mk3's red colour and $25
  were set by you in 2019. Only display and cost estimates change.
- **[fix]** `ABS @Mk3`: linear advance `M900 K0.02` for every nozzle -> Prusa's current 0.04
  (0.25 and 0.4), 0.02 (0.6), 0.01 (0.8), inherited from ASA's Mk3 block (Prusa gives
  ABS and ASA the same numbers).
- **[fix]** `ABS @Mk3`: `filament_infill_max_crossing_speed` 0 -> 140 (Prusa's). The 0 was
  the default filled in because the preset predates the setting.
- `ABS @Mk3`: notes cut entirely (Prusa's old "list of materials tested" text).
  Calibration recorded: `flow: 2019-12-12` (commit "Profile updates for extruder
  calibration" changed `extrusion_multiplier` 1 -> 0.98 that day).
- `ABS @Voron`, `ABS @Voron 0.6mm`: retraction speeds 20/20 removed (Voron convention).
- Multi-material settings: `filament_ramming_parameters`, `filament_spool_weight` removed.

Kept different on purpose:
- Voron pressure advance 0.03 (ASA 0.04) and max flow 15 / 19 (ASA 11 / 14): you changed
  both on ABS in 2026 (0.04 -> 0.03, 11 -> 15, 16 -> 19), so they look tuned.
- `ABS @Mk3`: 245C nozzle (Prusa 255), first-layer bed 110C (Prusa 100; you raised it from
  105 in 2023-11), `extrusion_multiplier` 0.98 (calibrated), retraction 1 mm with 0.8 mm
  lift (set by you in 2023). All are temperature, flow or retraction choices.
- `ABS @Mk3` keeps your 2023 cooling over Prusa ABS: fan always on, `min_fan_speed` 20,
  `max_fan_speed` 40, `bridge_fan_speed` 50, dynamic overhang fan speeds 50/40/20/10,
  `fan_below_layer_time` 120, `slowdown_below_layer_time` 15, empty `end_filament_gcode`.
  `min_fan_speed` 20 happens to equal a 2018 Prusa value, but git shows you raised it
  from 5 in 2023, so it is yours. It differs from `ASA @Mk3` (less bridge and overhang
  fan, longer layer-time threshold), which fits ABS warping more than ASA.

### ABS-CF

- Gets the ABS material facts change (vendor, colour, cost) and drops retraction speeds,
  ramming and spool weight. Cooling was already ABS's, so unchanged.
- Moved the +5C temperatures into the Voron block (no output change); added the
  abrasive note.

Kept different on purpose: `filament_abrasive`, 265C, `max_accel` 2000, max flow 11 / 14
(lower than ABS, plausible for CF), pressure advance 0.04 (see open questions).

### HIPS

- **[fix]** `HIPS @Mk3`: linear advance `M900 K10` (an old linear advance 1.0 value, which
  the firmware only converts approximately) -> Prusa's current linear advance 1.5 values 0.04 (0.25 and 0.4), 0.02 (0.6), 0.01 (0.8).
- **[fix]** `HIPS @Mk3`: `slowdown_below_layer_time` 20 -> 15; 20 was Prusa's 1.2.0 value.
- Temperatures moved from family level into the Mk3 block (no output change).
- Multi-material settings: `filament_spool_weight` 0 removed (now Prusa's 230).

Kept different on purpose: 245C nozzle (Prusa 220) and 105C bed (Prusa 110), set by you
in 2019; purple colour, $30 cost and vendor "(Unknown)" (brand not recorded, same as ABS).

### Open questions

- ABS-CF pressure advance is 0.04 (the seed from the 2026-04 overhaul) while ABS moved to
  0.03. Delete the ABS-CF var to inherit 0.03, or calibrate it.
- What brand is your ABS? If it is a specific product, set `filament_vendor` (and cost)
  in `ABS.values`.


## Nylon

File: `source/filaments/nylon.yaml`. No nylon preset has calibration evidence (the notes call every
value a seed, and no commit says otherwise), so no `calibration:` records were added.

Presets after this change: `Bridge @Voron`, `Bridge @Mk3`, `Easy Nylon @Voron`, `Easy Nylon @Mk3`,
`PA6 @Voron`, `PA6 @XL`, `PA6 @Mk3`, `PA6-CF @XL`, `PA6-CF @Voron 0.6mm`,
`Nuclear Nylon @Voron 0.6mm`, `PA612 @XL`, `PA612 @Mk3`.
The one rename: `PA6-CF-GF @Voron 0.6mm` is now `PA6-CF @Voron 0.6mm` (PrusaSlicer and Orca). The next
build removes the old files. 3MF projects that name the old preset will need it re-selected.

### PA6-CF (merged with PA6-CF-GF)

- `PA6-CF-GF` is folded into `PA6-CF`: one family with an `xl` block (`PA6-CF @XL`) and a `voron`
  block with the 0.6 variant (`PA6-CF @Voron 0.6mm`). The GF25 material uses the same preset.
- New base for `PA6-CF @XL`: `Prusament PA11 Carbon Fiber @XL`. Prusa has no PA6-CF preset. This one
  inherits Prusa's `*PAXL*` and `*PA_PC*` sections, which the old notes name as the source of the
  tool-change values, and Prusa maintains it. `audit` and `explain` confirm that the ramming,
  tool-change retraction, idle temperature, multitool ramming, stamping and travel-lift values now come
  from it unchanged. The one machinery value that changed is `filament_unloading_speed` (and its
  `_start`), 100 -> 60, which is Prusa's value. I did not pick `Tectonic-3D KRATIR PA6.66 CF @XL`, which
  is closer as a material: it also sets retraction-before-travel, layer-change retraction and lift,
  and those would have carried over.
- The shared policy is now at family level: material facts, fan off (`max_fan_speed`/`min_fan_speed` 0,
  `bridge_fan_speed` 0), bed 50, temperature 290, `cooling_slowdown_logic: consistent_surface`,
  `slowdown_below_layer_time` 15, `min_print_speed` 15, and the 0.8mm retraction with its reason in a
  YAML comment.
- `PA6-CF @Voron 0.6mm` and `Nuclear Nylon @Voron 0.6mm`: `cooling_perimeter_transition_distance`
  0 -> 10. The XL preset already used 10 (Prusa's value for PA), and it belongs with the
  consistent-surface logic. **[pick]**
- `PA6-CF @XL`: `fan_below_layer_time` 30 -> 20, to match the Voron. The fan is off, so this changes
  nothing. **[pick]**
- `PA6-CF @XL`: `filament_retract_speed` 35 and `filament_deretract_speed` 25 are removed. They equal
  the XL printer's own 35/25, so the result is the same.
- `PA6-CF @XL`: `end_filament_gcode` '' -> the base's comment-only `; Filament-specific end gcode`. No
  effect.
- `PA6-CF @XL` now gets `disable_fan_first_layers` 3 -> 4 and `filament_infill_max_crossing_speed`
  0 -> 100 from the base. The first has no effect with the fan off. The second is Prusa's tuned value.
- `PA6-CF @XL` keeps `extrusion_multiplier: 1` (the base would give PA11-CF's 1.05),
  `filament_max_volumetric_speed: 6`, its pressure advance (0.14/0.05/0.025, which is also the base's)
  and `heatbreak_temp` 45 (also the base's). It also keeps `filament_spool_weight: 190`, because the old
  notes give a reason (Polymaker's 0.5kg cardboard spool). That reason is now a YAML comment.
- Notes: the two long notes are merged into four lines that fit both printers: the product, the
  abrasive warning, print-dry, and the vendor range. The lists of uncalibrated values, the
  "replaces" history, the Orca counterpart and the retraction explanation are gone. The retraction
  reason is now a YAML comment on the value.
- The Orca nozzle range 280/300 is removed. Orca derives exactly that from 290 ±10.
- Multi-material settings: deleted from the family (16 keys). The Voron gets
  PrusaSlicer's defaults; the XL gets them from the base.

Kept different on purpose:
- `extrusion_multiplier` (XL 1.0, Voron 0.97), `filament_max_volumetric_speed` (XL 6 for every nozzle,
  Voron 0.6mm 12) and pressure advance are per-printer seeds.

`PA6-CF` is not `like: PA6`. As a child it would have to override almost everything: colour, density,
vendor, every cooling value, temperatures, the Voron extrusion multiplier, retraction length,
pressure advance, max flow and the XL base. Inheritance would save almost nothing. The only values the two share are `filament_type: PA` and
`filament_cost: 90`.

### Nuclear Nylon

- Now `like: PA6-CF` (was `like: PA6-CF-GF`). It gets `cooling_perimeter_transition_distance` 10 through
  that (see PA6-CF). Nothing else it prints with changes.
- Notes cut to three lines: the product, the abrasive/0.6mm advice, print-dry, the vendor range and
  bed, the 300C decomposition limit, and brittleness.
- Its Orca nozzle range of 265/285 stays: it differs from the 270/290 that Orca would derive from 280.
- Multi-material settings: none of its own; the deleted PA6-CF values no longer reach it.

### Bridge

- `Bridge @Voron`: the literal `; Filament gcode` start gcode is replaced by the Voron template, with
  `pressure_advance` 0.03 and `max_accel` 2000. The Orca override is dropped too. The 0.03 is an
  unverified seed copied from `PA6 @Voron`; no nylon has calibration. 2000 matches the other Voron
  nylons (CLAUDE.md has no nylon ceiling). Before this, the preset left pressure advance and accel at
  whatever the previous filament had set. **[fix]**
- `Bridge @Mk3`: `pressure_advance` 10 (a linear advance 1.0 value; firmware LA 1.5 reads it as huge)
  -> the base's LA 1.5 values: 0.08 at 0.25/0.4, 0.04 at 0.6, 0.02 at 0.8. **[fix]**
- `Bridge @Voron`: `filament_retract_length` 2.5 -> removed (the printer gives 0.6 on the 0.4 nozzle and
  0.8 on the 0.6). Nothing says why it was set. It looks like a Bowden-era carry-over, and the
  PA6-CF notes explain why long nylon retractions on this hotend cause trouble. **[pick]**
- `Bridge @Mk3`: `filament_type` NYLON -> PA, `filament_vendor` (Unknown) -> Taulman. Both now come
  from family-level facts that also apply to the Voron. NYLON was Prusa's old type name (until 1.5.0).
  **[fix]**
- `Bridge @Mk3`: `max_fan_speed` 5 -> 0 and `slowdown_below_layer_time` 20 -> 15. Both were stale copies
  of old Prusa values (1.1.7 and 1.2.0); it now follows Prusa's current Taulman Bridge preset. Cooling
  was already off on this preset (as in the base), so neither value had any effect. Its
  `min_print_speed` was already the base's 15. **[fix]**
- `Bridge @Voron`: the comment-only `end_filament_gcode` is removed (the Voron printer file gives '').
- Multi-material settings: 8 tool-change/MMU keys deleted from the Voron block.

Kept different on purpose:
- Bed temperatures (Voron 85/75 first layer, Mk3 60/45 first layer, against Prusa's 110/90) look like
  the owner's choices for these beds.
- The Voron cooling block (cooling off, bridge fan 40) stays as it was.

### Easy Nylon

- `Easy Nylon @Voron`: start gcode '' -> the Voron template, with `pressure_advance` 0.03 (unverified
  seed from `PA6 @Voron`) and `max_accel` 2000. The Orca override is dropped. **[fix]**
- `Easy Nylon @Mk3`: `pressure_advance` 10 -> 0.08 at 0.25/0.4, 0.04 at 0.6, 0.02 at 0.8 (the base's
  LA 1.5 values). **[fix]**
- `Easy Nylon @Voron`: `filament_retract_length` 4 -> removed (printer default 0.6/0.8). A 4mm
  retraction is a Bowden-era value and too long for the G2E + Rapido. **[pick]**
- `Easy Nylon @Voron`: retraction speeds 50/50 -> removed, so the printer's 40/40 applies (Voron
  convention).
- `filament_type` NYLON -> PA on both presets. **[fix]**
- `Easy Nylon @Mk3`: `slowdown_below_layer_time` 20 -> 15 (the base's value). The 20 was a stale copy of
  Prusa 1.2.0's Taulman Bridge value. **[fix]**
- `Easy Nylon @Mk3`: `filament_cost` 40 -> 35. Cost is a material fact, now at family level with the
  Voron's value. **[pick]**
- Multi-material settings: none.

Kept different on purpose:
- `Easy Nylon @Mk3` keeps the owner's cooling: `cooling` on, `max_fan_speed` 5, `min_print_speed` 10
  (Prusa's Taulman Bridge has cooling off). This differs from the Voron, which has cooling off.
- `Easy Nylon @Mk3` keeps `filament_retract_length` 2 (the owner set it; it is not an old Prusa
  value).
- `Easy Nylon @Mk3` keeps first-layer bed 60 over bed 50. `audit` matches the 60 to Prusa 1.5.0, but
  it is a common number and a bed choice that goes with the owner's 50. Prusa's 90/110 would be a
  big change.
- `Easy Nylon @Mk3` keeps `filament_vendor: (Unknown)`. Deleting it would show the base's "Taulman",
  which is wrong (see open questions).
- Easy Nylon is not made `like: Bridge`: it is a different product.

### PA6

- New bases: `PA6 @XL` -> `Filatech PA @XL`, `PA6 @Mk3` -> `Filatech PA`. Prusa has no plain PA6.
  Filatech PA is an unfilled PA with the nearest temperature (275C). Its Mk3 linear advance at 0.4
  (0.04) is the number the owner set by hand. The base supplies only the tool-change settings and
  settings the presets never set. The owner's cooling, vendor and calibration-type values stay
  explicit. **[pick]**
- `PA6 @XL`: start gcode '' -> `M572` 0.14/0.05/0.025 (0.25/0.4/0.6) and `M142 S45` from the base.
  Before this, it set no pressure advance and no heatbreak temperature. **[fix]**
- `PA6 @Mk3`: `M900 K0.04` for every nozzle -> 0.04 at 0.25/0.4, 0.02 at 0.6, 0.01 at 0.8 (the base's
  values). The 0.4 value the owner set for PA612 is unchanged. **[fix]**
- `PA6 @XL`: `cooling_slowdown_logic` uniform_cooling -> consistent_surface with
  `cooling_perimeter_transition_distance` 0 -> 10, and `filament_infill_max_crossing_speed` 0 -> 140, all
  from the base. The old values were PrusaSlicer defaults from before these settings existed.
- `PA6 @XL`, `PA6 @Mk3`: `disable_fan_first_layers` 3 -> 4 from the base. The old 3 was PrusaSlicer's
  default, never set.
- `PA6 @XL`: `end_filament_gcode` now comes from the base (comment only, no effect).
- Multi-material settings: none were set explicitly. The XL now gets Prusa's tool-change values from the base (before, it
  had PrusaSlicer defaults: no multitool ramming, no tool-change retraction, no idle temperature).

Kept different on purpose:
- The owner's cooling policy stays at family level on all three printers: `cooling` on, fan 0-10%,
  `bridge_fan_speed` 20, `fan_below_layer_time` 20, `slowdown_below_layer_time` 20,
  `min_print_speed` 10. `filament_vendor: (Unknown)` is stated at family level too, so the base's
  "Filatech" does not show through.
- `PA6 @Voron` keeps 300C and fan up to 10%. On 2026-12-06 its `extrusion_multiplier` went
  0.76 -> 0.97 and its retraction 3mm -> the printer's 0.6 / 0.8 (see the top of this file).
- XL/Mk3 temperatures (285), beds (60 on the XL, 50 on the Mk3), max flow 5, and retraction (XL 3mm at
  40/40; Mk3 2mm at 40/40 with 0.2 lift) are the owner's values, not old Prusa ones.

### PA612

- `like: PA6`. It inherits PA6's new bases and vars, so the same changes apply to `PA612 @XL` and
  `PA612 @Mk3`: pressure advance and heatbreak on the XL, per-nozzle linear advance on the Mk3, and
  PA6's cooling policy and vendor. No separate base: Prusa has no PA612, and its nearest PA12 preset
  (Fiberlogy) is no better a match.
- Multi-material settings: none.

### Open questions

- `PA6 @XL` uses a 3mm retraction. The PA6-CF notes say 3mm is too long for the Nextruder (it pulls
  molten nylon into the heatbreak). Should unfilled PA6/PA612 on the XL also drop to the printer's
  0.8mm?
- What is "Easy Nylon"? The $35 cost matches SUNLU Easy PA (a PA6/66 copolymer). If so, set
  `filament_vendor: SUNLU` at family level and drop the `(Unknown)` override.
- Should PA6's cooling (fan up to 10%, bridge 20%) follow PA6-CF's fan-off policy? It was left
  alone because unfilled nylon may want a little fan.
- `Easy Nylon @Mk3` has cooling on, but `Easy Nylon @Voron` has it off. Which is intended?


## Flexible and other materials

Marks: **[pick]** means I chose between values with no strong reason, so please look
at it. **[fix]** means the old value was clearly stale or wrong. No preset in these
two files has calibration evidence (no notes, and the commit messages say nothing
about calibration), so no `calibration:` was recorded.

### PC-ABS (Mk3)

New base: `Prusament PC Blend` (it had none). Its vendor (`Prusa Polymers`),
colour, temperatures (275) and every cooling value were already exactly Prusament PC
Blend's, so it was evidently made from that preset. On that base it reduces to type,
cost, density, bed temperature and retract lift.

- `PC-ABS @Mk3`: `start_filament_gcode` `''` (no linear advance) -> the Mk3 template
  with `pressure_advance` {0.25: 0.07, 0.4: 0.07, 0.6: 0.04, 0.8: 0.02}, Prusament PC
  Blend's linear advance 1.5 values. **[fix]** An empty start gcode sent no linear
  advance at all. Prusa's own PC-ABS presets (E3D, Filatech, Filament PM) use
  0.04/0.04/0.02/0.01 instead; see Open questions.
- `PC-ABS @Mk3`: `filament_max_volumetric_speed` 0 (unlimited) -> 8, from the base.
  **[fix]** 0 is the PrusaSlicer default, left over because the preset had no base.
- `end_filament_gcode` `''` -> the base's comment-only line (no effect).
- Multi-material keys deleted (they now come from the base): `filament_ramming_parameters`,
  `filament_cooling_*`, `filament_loading_speed*`, `filament_unloading_speed`,
  `filament_minimal_purge_on_wipe_tower`, `filament_spool_weight`. They were copied
  along an ASA lineage.

Kept different on purpose:
- `bed_temperature`/`first_layer_bed_temperature` 105 (Prusa 115/110): the owner's.
- `filament_retract_lift` nil (Prusa 0.2): stated as `null`, so the Mk3 printer
  preset's lift still applies.
- `filament_type` PC-ABS, `filament_cost` 84, `filament_density` 1.17: facts about this
  filament.

### PC (Mk3)

New base: `Prusament PC Blend` (was `E3D PC-ABS`, a PC-ABS preset). It is Prusa's
polycarbonate preset for the MK3S.

- `pressure_advance` {0.25: 30, 0.4: 30, 0.6: 18, 0.8: 30} (linear advance 1.0) ->
  {0.25: 0.07, 0.4: 0.07, 0.6: 0.04, 0.8: 0.02}, the base's linear advance 1.5 values.
  **[fix]**
- `disable_fan_first_layers` 3 -> 4, from the base. **[fix]** 3 is the PrusaSlicer
  default.
- Deleted `bridge_fan_speed` 30 and `slowdown_below_layer_time` 20: stale copies of old
  Prusa values that the new base gives anyway (no effect).

Kept different on purpose:
- Restored the old cooling over the new base's: `cooling` off, `max_fan_speed` 30,
  `fan_below_layer_time` 20. Also restored `first_layer_bed_temperature` 100 and
  `filament_retract_lift` nil (the printer preset's lift; Prusa says 0.2). PC-CF
  inherits all of these.
- `temperature`/`first_layer_temperature` 285 (Prusa 275), `filament_max_volumetric_speed`
  6 (owner set it in October 2019), `bed_temperature` 105 (owner set it in December
  2019).
- `filament_colour`, `filament_cost` 35, `filament_density` 1.2,
  `filament_vendor` (Unknown): facts about this filament.

### PC-CF (Mk3)

Now `like: PC`. New base: `Prusament PC Blend Carbon Fiber` (was `E3D PC-ABS`). It
was a 2019 copy of PC that never got PC's later edits. Marked abrasive.

- `filament_abrasive` false -> true. **[fix]** It is carbon filled. (The audit lists it
  as redundant because the base already says true; it is kept as a stated fact.)
- `pressure_advance` 30/30/18/30 (linear advance 1.0) -> 0.07/0.07/0.04/0.02, inherited
  from PC (the same values as the new base). **[fix]**
- `extrusion_multiplier` 1 -> 1.04, from the new base. **[fix]** 1 is the PrusaSlicer
  default.
- `disable_fan_first_layers` 3 -> 4, from the base. **[fix]** 3 is the PrusaSlicer
  default.

Kept different on purpose:
- Restored over the new base: `filament_max_volumetric_speed` 11, `bed_temperature` 100.
  It inherits PC's restored cooling (off, fan 20-30%, `fan_below_layer_time` 20; Prusa
  has 10 for PC-CF) and first-layer bed 100.
- `temperature`/`first_layer_temperature` 275 (Prusa 285, and PC is 285). The owner set
  these in 2019; I did not move them without a reason.
- `filament_colour` #3A80CA: equal to a 2019 Prusa value, but kept so that PC-CF does
  not show up in PC's purple. `filament_cost` 50.

### PP+GF30 (Voron)

A copy of `ABS @Voron` from January 2024 with PP values typed over it.

- `start_filament_gcode` Marlin `M900 K0.02` -> the Voron template with
  `pressure_advance` 0.02 and `max_accel` 2000; the matching `orca: filament_start_gcode`
  is gone. **[fix]** Klipper ignores `M900`, so until now this filament got whatever
  pressure advance was left set (printer default 0.03) and no accel ceiling.
- `pressure_advance` 0.02 is an unverified seed. **[pick]** No Voron filament has a
  calibrated pressure advance yet, so there was no calibrated relative to seed from. I
  kept the value the old `M900` line meant to set (the glass-filled PA6-CF-GF seed is
  also 0.02).
- `max_accel` 2000: it is glass filled, so it gets the same ceiling as the CF materials.
  It also gets Orca pressure advance enabled at 0.02.
- `filament_abrasive` false -> true. **[fix]** 30% glass fibre.
- `filament_retract_speed`/`filament_deretract_speed` 20/20 deleted, so the Voron printer
  preset's speeds apply (Voron convention).
- Multi-material key deleted: `filament_ramming_parameters` (ABS lineage).

Kept different on purpose:
- The cooling values (fans 20-40%, bridges 60%, dynamic overhang fan, `fan_below_layer_time`
  90, slowdown 30) and temperatures (265, bed 85): this is the Voron's own policy for the
  material.
- `filament_max_volumetric_speed` 11: inherited from the ABS copy, but it is a
  calibration value and there is nothing better to put there.

### Evolv (XL)

Base unchanged: `Verbatim BVOH @XL`. It is a soluble support material (density,
cooling off and volumetric speed all match a BVOH-type support), so the BVOH base fits
better than `Prusament PVB @XL` despite `filament_type` PVB.

- `filament_infill_max_crossing_speed` 0 -> 140, `cooling_slowdown_logic`
  uniform_cooling -> consistent_surface, `cooling_perimeter_transition_distance` 0 -> 10,
  all from the base. **[fix]** These settings appeared in PrusaSlicer 2.9, after the
  preset was made in April 2024, so it got the defaults, not a choice. (Cooling is off
  for this filament, so the two cooling keys have almost no effect.)
- Multi-material keys deleted (they now come from the base): ramming, cooling moves,
  load/unload times and speeds, stamping, `filament_minimal_purge_on_wipe_tower` 50 -> 35
  (`filament_purge_multiplier` was among them and went 100% -> 200%; you set it back to
  100% on 2026-12-06, and it is now stated in the Evolv XL block). Nine of these were
  copies of Prusa's 2.0.2 values.

Kept different on purpose:
- `bed_temperature`/`first_layer_bed_temperature` 80 (Prusa 60), `filament_max_volumetric_speed`
  3 (Prusa 4), `filament_cost` 200, `filament_type` PVB: the owner's settings for this
  brand.
- Pressure advance and heatbreak temperature already equal the base's.

### TPU (Mk3)

Base unchanged: `SainSmart TPU`.

- `disable_fan_first_layers` 3 -> 4. **[fix]** It was a copy of Prusa's 1.2.0 value.
- `full_fan_speed_layer` 0 -> 6, from the base. **[fix]** 0 is the default PrusaSlicer
  filled in when the setting appeared.

Kept different on purpose:
- The owner's cooling, restored: `fan_below_layer_time` 120, `slowdown_below_layer_time`
  30, `min_fan_speed` 50 (Prusa 100/10/80).
- `extrusion_multiplier` 1.05, `filament_max_volumetric_speed` 3, retraction 1.75 mm at
  20/10 mm/s (slow, so the flex does not buckle): the owner's tuning.
- `filament_type` TPU (Prusa says FLEX), `filament_cost` 30.
- Pressure advance 0 equals the base.

### TPU Overture (Mk3)

Still `like: TPU`. It now sets only what makes it different. The repeated `base:` is
gone (it inherits TPU's).

- Same two cooling fixes as TPU, inherited: `disable_fan_first_layers` 3 -> 4,
  `full_fan_speed_layer` 0 -> 6. **[fix]**
- `filament_vendor` SainSmart -> Overture. **[fix]** It is Overture filament.

Kept different on purpose: `extrusion_multiplier` 1.2, `filament_max_volumetric_speed`
2, temperature 240 (lowered from 250 in 2022), fan 35-60%, and
`filament_retract_layer_change` false (set in May 2020): Overture-specific choices. TPU's
restored cooling applies here too.

### FLEX on PETG (XL)

Now `like: FLEX`. It holds only the bed temperature 85/85 (PETG's), for FLEX printed in
the same job as PETG. A one-line note says so.

- `temperature`/`first_layer_temperature` 230 -> 235, inherited from FLEX. **[pick]**
  The owner raised FLEX to 235 in September 2026. FLEX on PETG was copied in April 2026
  at 230 and never followed.

### FLEX (XL)

Base unchanged: `Generic FLEX @XL`. No change in output. Retraction length and
temperatures moved from the family into the XL block. The compatibility condition stays
(0.4 only); a comment explains it.

Kept different on purpose: `filament_retract_length` 3 (Prusa 2.5), temperature 235
(Prusa 230; raised by the owner in September 2026), `filament_cost` 35. Pressure advance
0 and heatbreak temperature 36 equal the base.

### Open questions

- **PC-ABS base and linear advance**: I used Prusament PC Blend because the preset is
  evidently made from it. If the filament really is a PC-ABS, `Filament PM PC-ABS` is the
  PC-ABS alternative (linear advance 0.04/0.04/0.02/0.01, but its cooling is fully off,
  where yours has 20% fan). What brand is it? `filament_vendor` comes from the base and
  says Prusa Polymers.
- **PP+GF30 vendor**: `filament_vendor` says Prusa Polymers, left over from the
  `ABS @Voron` it was copied from. Who makes it? Its colour (#FFF2EC) and volumetric
  speed (11) come from the same copy.
- **PC bed temperatures**: the old values are kept, so they still disagree: PC 105
  (first layer 100), PC-CF 100/100, PC-ABS 105/105, where Prusa uses 115/110. Pick one?
- **PC and PC-CF cooling and PC-CF max volumetric speed (11)**: these were restored as
  the owner's. In the old files they were not set by the source but came from the
  `E3D PC-ABS` base, so they may be E3D's values rather than choices. If so, delete them
  and Prusa's PC Blend values apply.
- **Evolv**: what is the product? `filament_type` is PVB, but every other setting is a
  BVOH-type soluble support.

# Print presets (2026-12-06)

The same sweep for print presets. `Normal` now holds your style once, for every printer;
on the XL and Mk3 each Normal preset sits on a Prusa SPEED preset (`base:`) and follows
it for everything else, the Mk3's `print:` layer keeps your own Mk3 tuning, and the
Voron's `print:` layer carries the rest for the Voron. Every other family is `like:`
Normal or a family built on it. The print source went from 688 explicit values to 239
(Normal 257 -> 38, Structural + Voron parts + Tensile test 156 -> 21, the Mk3 `print:`
layer 60 -> 36); the two print files went from 590 to 150 lines.

Same tags as above: **[pick]** a choice between alternatives with no strong reason,
**[fix]** a stale Prusa copy, a leftover slicer default or a plain mistake.

## Normal: the bases

- `Normal @XLIS 0.25mm`: `0.12mm SPEED @XLIS 0.25` (unchanged).
- `Normal @XLIS 0.4mm`: `0.20mm SPEED @XLIS 0.4` (same 0.20mm layer height as before).
- `Normal @XLIS HF0.6mm`: `0.25mm SPEED @XLIS HF0.6`, Prusa's default for that nozzle
  (your choice on 2026-12-06; I had picked 0.32mm). The preset never set a layer height
  before, so it printed at the slicer default 0.30mm.
- `Normal @Mk3 0.4mm`: `0.20mm SPEED @MK3` (same layer height).
- **[pick]** `Normal @Mk3 0.6mm`: `0.35mm SPEED @0.6 nozzle MK3`, the only SPEED preset
  Prusa has for a 0.6 nozzle on the Mk3. Your layer height 0.25 is kept on top of it.

## Normal: your style, now the same on every printer

These are Normal's family values and apply on all three printers. Most were already
the same everywhere; where they were not, one was picked.

- Kept as they were everywhere: 2 perimeters, gap fill off, scarf seams on contours,
  staggered inner seams, seam "nearest", one perimeter on the first layer, one perimeter
  on top surfaces, supports only where painted (enforcers), 2 support interface layers,
  min skirt length 20, skirt 2 layers high.
- **[pick] Infill 15% rectilinear everywhere.** Four of the seven Normal presets had it
  (`Normal @Voron 0.4mm`, `Normal @Voron 0.6mm`, `Normal @XLIS 0.4mm`, `Normal @Mk3 0.4mm`), and
  you set both Voron presets to it on 2026-04-24 (the 0.6mm one from 50% gyroid). The
  alternatives that existed: 20% gyroid on `Normal @XLIS 0.25mm` (2026-04-13), 30% gyroid
  on `Normal @XLIS HF0.6mm` (2026-11-27), 25% adaptive cubic on `Normal @Mk3 0.6mm`. Those
  three change to 15% rectilinear.
- **[pick] Supports organic.** Was organic on the Voron, `Normal @XLIS HF0.6mm` and
  `Normal @Mk3 0.6mm`, snug on `Normal @XLIS 0.25mm`, `Normal @XLIS 0.4mm` and
  `Normal @Mk3 0.4mm`. Organic was chosen on purpose three times; snug was set on purpose
  only on the Mk3 0.4mm (the XL's snug is Prusa's). With organic supports PrusaSlicer
  ignores the support pattern, its spacing and the sheath (checked by slicing), so those
  are no longer set anywhere (rectilinear-grid with spacing 4, 3 or 2 before).
- **[pick] Supports from the build plate only.** Was on for the Voron, `Normal @XLIS HF0.6mm`
  and `Normal @Mk3 0.4mm` (and Durable and Voron parts); off for `Normal @XLIS 0.25mm`,
  `Normal @XLIS 0.4mm` and `Normal @Mk3 0.6mm`.
- **[pick] Support interface spacing 0.3mm** (was 0.5 on the Voron and Mk3, 0.3 on the
  XL 0.4 and HF0.6, 0.2 on the XL 0.25).
- **[pick] Support XY distance 1mm** (was 1mm on the Voron, XL 0.4 and Mk3 0.4; 150% on the
  XL 0.25, 50% on the XL HF0.6 and the Mk3 0.6).
- **[pick] Avoid crossing curled overhangs on** everywhere: was off on `Normal @XLIS 0.25mm`
  and `Normal @Mk3 0.6mm`.
- **[pick] Skirt: 1 loop, 3mm from the object.** Was 2mm on the Voron and Mk3, 3mm on the
  XL. On the Mk3 the skirt height goes 1 -> 2 layers and `Normal @Mk3 0.4mm`'s minimum
  skirt length 10 -> 20, as elsewhere. (The XL Normal presets keep the skirt they had;
  Prusa's XL presets have none.)
- On `Normal @XLIS 0.25mm`, which already followed Prusa: seam aligned -> nearest,
  staggered inner seams off -> on, gap fill on -> off, support interface layers 3 -> 2.
- On `Normal @Mk3 0.6mm`: scarf seams off -> on, perimeters 3 -> 2 (the 3 was the slicer
  default; the preset never set it).
- **[pick]** `Normal @XLIS 0.25mm` `dont_support_bridges` on -> off (Prusa's value and
  every other Normal preset's).

## Normal: dropped from the XL and Mk3 (they follow Prusa now)

You said most other differences on the XL are accidental, so the XL now follows Prusa
for everything that is not your style. On the Mk3 a value was dropped only if it was a
stale Prusa copy, a leftover default, or now set by Normal's style; your own Mk3 speeds,
widths and shells are kept (see "Mk3" under printer layers).

- **[fix]** Stale copies of old Prusa values: `Normal @XLIS 0.4mm` bottom layers 4 -> 3
  (Prusa 2.0.6), raft first-layer density 80% -> 90% (2.4.2) and expansion 3.5 -> 3
  (2.3.4), support width 0.36 -> 0.4 (2.2.15); `Normal @XLIS HF0.6mm` raft density 80% ->
  90%; `Normal @XLIS 0.25mm` first-layer width 0.32 -> 0.3 (2.5.9) and
  `mmu_segmented_region_max_width` 0 -> 5 (2.4.14); on the Mk3, first-layer acceleration
  1000 -> 800 (1.3.9) and infill acceleration 1250 -> 1000 (1.1.1).
- **[fix]** Slicer defaults the old XL 0.4 and HF0.6 presets had for settings they never
  set, now Prusa's: infill/perimeter overlap 25% -> 15%, first-layer infill speed
  0 -> 100 (0.4) / 70 (HF0.6), speed over bridges 0 -> 50% (0.4), short-travel
  acceleration 0 -> 250, `mmu_segmented_region_max_width` 0 -> 5. On `Normal @XLIS HF0.6mm`
  the wipe tower was off (the default) and is now on, as on the 0.4.
- **[pick] `Normal @XLIS 0.4mm`:** top layers 4 -> 5, solid infill 150 -> 200 mm/s, support
  speed 100 -> 110, overhang speeds 35 / 40% / 60% -> 15 / 25 / 30 mm/s (the 80% band is
  unchanged).
- **[pick] `Normal @XLIS HF0.6mm`** (figures for the 0.25mm base you chose on
  2026-12-06; the walls are now FASTER than your old preset): layer height 0.30 -> 0.25,
  external perimeter 150 -> 180, perimeter 170 -> 200, small perimeter 150 -> 170, solid
  infill 150 -> 190, top 90 -> 110, support 100 -> 120, infill unchanged at 200. Also
  solid infill acceleration 4000 -> 3000, top infill
  acceleration 1500 -> 2000, overhang speeds 25 / 40% / 60% / 80% -> 15 / 20 / 25 / 50,
  first-layer width 0.75 -> 0.68, top infill width 0.6 -> 0.55, raft expansion 5 -> 3,
  organic support slow angle 30 -> 25 and double-wall diameter 3 -> 8.
- **[fix] `Normal @Mk3 0.4mm` and `Normal @Mk3 0.6mm`**, slicer defaults the old presets
  had for settings they never set, now Prusa's: elephant-foot compensation 0 -> 0.2, brim
  gap 0 -> 0.1, top pattern monotonic -> monotonic lines, infill/perimeter overlap
  25% -> 15%, infill anchors 600%/50 -> 2.5/12 (0.6mm: 2.5/15), raft gap 0.1 -> 0.2
  (0.6mm: 0.25), Z travel 0 -> 12 mm/s, support interface speed 100% -> 80%, support
  bottom interface layers "same as top" -> 0, organic-support branch settings Prusa's.
  On `Normal @Mk3 0.6mm` also: external perimeter 50% of 75 -> 35 mm/s, support gap
  0.2 -> 0.25, extra perimeters on -> off, `dont_support_bridges` on -> off.
- Dormant either way (listed so the diff makes sense): support pattern, spacing, sheath
  and threshold (organic supports, enforcers only), the Mk3 wipe tower (single nozzle),
  `thin_walls` (the Arachne wall generator ignores it), gap fill speed (gap fill off).

## Slow

Revised 2026-12-06 after your follow-up: Slow is Normal with slower speeds and
accelerations, on every printer and nozzle Normal has, and Structural is built on it.

- **XL:** each variant takes Prusa's STRUCTURAL preset as `base:` in place of SPEED
  (`0.12mm STRUCTURAL @XLIS 0.25`, `0.20mm STRUCTURAL @XLIS 0.4`,
  `0.32mm STRUCTURAL @XLIS HF0.6`). Against SPEED those change only speeds and
  accelerations (at 0.4mm: external perimeter 170 -> 45, perimeter 170 -> 80, infill
  200 -> 120, solid infill 200 -> 140, top 100 -> 75; accelerations 2500/3000/4000/1500
  -> 1500/2500/3000/1000), plus one more bottom layer at 0.4mm and HF0.6 and one more top
  layer at HF0.6. They follow Prusa's updates.
- **[pick] Voron speeds** are your old Slow preset's, on both nozzles: external perimeter
  50, perimeter, small perimeter, infill and solid infill 75, top 50. The alternative was
  Prusa's STRUCTURAL numbers (45 / 80 / 45 / 120 / 140 / 75).
- **[pick] Voron accelerations** are new (the old Slow had Normal's): default, perimeter,
  infill and solid infill 2000 (Normal: 2500 / 2500 / 3000 / 3000), external perimeter
  1500 (2500). Top (1000), bridge (1500) and travel (4000) are Normal's. 2000 was the
  lowest of the per-filament limits you had noted (they never took effect and are now
  removed), which makes Slow and Structural the presets for fibre-filled and nylon
  filaments.
- **[pick] Mk3:** walls as in Prusa's QUALITY presets for the MK3 (external perimeter
  40 -> 25, perimeter 60 -> 45 at 0.4mm and 75 -> 45 at 0.6mm, small perimeter 25);
  infill speeds stay, since your Mk3 values (75) are already below Prusa's slow ones (80).
  Accelerations: default and infill 1000 -> 800, perimeter 800 -> 600. Prusa has no
  slower-acceleration Mk3 preset; these are my numbers.
- **New presets:** `Slow @Voron 0.6mm`, `Slow @XLIS 0.25mm`, `Slow @XLIS 0.4mm`,
  `Slow @XLIS HF0.6mm`, `Slow @Mk3 0.4mm`, `Slow @Mk3 0.6mm`. Delete a variant line in
  `source/prints/everyday.yaml` to drop one.
- `Slow @Voron 0.4mm` lost what was not speed: perimeters 3 -> 2,
  infill 40% triangles -> Normal's 15% rectilinear, bottom layers 5 -> 3.

## Printer layers

### Voron (`print:` in `source/printers/voron.yaml`)

The layer keeps the Voron's own speeds, accelerations and widths. Your style moved to
Normal. For everything else the question was "why would the Voron differ from the XL's
Normal?", and where there was no answer it now matches the XL. Applies to every Voron
print preset.

- **[fix] Travel acceleration 5000 -> 4000.** Klipper's `max_accel: 4000` is only the
  startup value: PrusaSlicer sends `M204 S5000` before each travel and Klipper takes it,
  so the Voron really did travel at 5000. Now 4000, the value the config calls the ceiling.
- **[fix] Travel speed 400 -> 300** (0.4mm nozzle; the 0.6 already had 300). Klipper's
  `max_velocity` is 300, so the printer never went faster; the time estimate now agrees.
- **[pick] Object labels: OctoPrint comments -> firmware.** `printer.cfg` has
  `[exclude_object]`; with "firmware" PrusaSlicer writes Klipper's `EXCLUDE_OBJECT_DEFINE`
  and `EXCLUDE_OBJECT_START/END`, so Mainsail can cancel single objects (checked in a
  sliced file).
- **[pick] Shells as Prusa's XL presets have them for that nozzle.** 0.4mm: bottom layers
  4 -> 3, minimum bottom thickness 0.7 -> 0.5mm (top 5 layers / 0.7mm unchanged). 0.6mm:
  top layers 3 -> 4, minimum top 0.7 -> 0.9mm, minimum bottom 0.7 -> 0.6mm.
- **[pick] Infill/perimeter overlap 25% -> 15%**, infill anchors 600% / 50mm -> 2 / 12mm
  (0.4) and 2.5 / 20mm (0.6), support bottom interface layers "same as top" (2) -> 0,
  support gap at 0.6mm 0.2 -> 0.25mm, bridge flow 0.95 -> 1. All are the XL's values; the
  Voron's were slicer defaults or Mk3 copies.
- Moved to Normal (no change): seams, gap fill, supports, skirt, first-layer and top
  perimeter options, curled-overhang avoidance. Moved from Normal to this layer (no
  change): the 0.6mm extrusion widths.
- Removed, no effect on a single-nozzle printer: support extruder 0 (now the default 1,
  the same nozzle), single-extruder MMU priming off.

### Mk3 (`print:` in `source/printers/mk3.yaml`)

60 values -> 36: the output file name and your own Mk3 tuning, which applies to every
Mk3 print preset on top of its Prusa base. Each old value was checked against the history
of Prusa's SPEED and QUALITY Mk3 presets: none of the speeds, widths or shells below was
ever Prusa's for those presets, so they are yours and stay.

- Kept (yours): first layer 33%, infill and solid infill 75, top 30, support 25 mm/s,
  max print speed 200, overhang speeds 50% / 50% / 60% / 80% (0.4) and 60 / 50% / 65% /
  80% (0.6), bridges 35 (0.4) / 45 (0.6), external and small perimeters 40 (0.4),
  perimeters 75 and small perimeters 50% (0.6), widths (0.42 / 0.55 / 0.43 / 0.55 at 0.4;
  0.62-0.63 at 0.6), 4 top and bottom layers (0.4) and 4 bottom layers (0.6), minimum
  shells 0.8mm (0.4) and 1mm (0.6).
- **[fix] Dropped as stale Prusa copies:** first-layer acceleration 1000 -> 800 (Prusa
  1.3.9), infill acceleration 1250 -> 1000 (Prusa 1.1.1).
- Dropped because they equal the Prusa base (no change): bridge, default and perimeter
  accelerations, bridge flow 0.95, first-layer height, travel 180, solid-infill threshold,
  `thick_bridges`, extra perimeters off (0.4).
- Dropped as now set by Normal's style: seams, supports, gap fill, skirt (minimum length
  10 -> 20 on the 0.4mm), first-layer and top perimeter options. Dropped as dormant: gap
  fill speed, support threshold, support pattern and spacing, MMU priming, support extruder.

### XL (`print:` in `source/printers/xl.yaml`)

New, holding only the output file name.

## Output file names

**[pick]** One format per printer, in the printer's `print:` layer:
`{input_filename_base}_{nozzle_diameter[0]}n_{printing_filament_types}_XLIS.gcode`, with
`Voron` or `Mk3` in place of `XLIS`. Sliced and checked: `part_0.4n_PETG-CF_Voron.gcode`,
`part_0.6n_PETG_Voron.gcode`, `part_0.4n_PLA_Mk3.gcode`, `part_0.6n_PLA_Mk3.gcode`,
`part_0.25n_PLA_XLIS.bgcode`, `part_0.4n_PLA_XLIS.bgcode`, `part_0.6n_PLA_XLIS.bgcode` (the
XL writes binary G-code, so PrusaSlicer swaps the extension). Before:

- Voron and Mk3: `part [V40,PETG].gcode` style (`V40`, `V60`, `P40`, `P60`).
- XL: `part_0.4n_0.2mm_PETG_XLIS_1h2m.gcode` (layer height and print time dropped).
- `Tensile test 0.4mm`: `Tensile test/Brand PETG.gcode`, a subfolder per test series; now
  the common Voron name. `Tensile test @XLIS 0.4mm` also had the old XL format.

## Removed

- **Arc Welder** post-processing, from `Normal @Mk3 0.6mm` and `Voron parts @Mk3 0.4mm`
  (the only two that had it).
- **Presets:** `Detail @Voron 0.6mm`, `Hoffman @Voron 0.4mm`, `Durable @XLIS 0.4mm`, as you
  asked. `build` deletes their files.

## Renamed

Every preset now has the default name (`<Family> @<Printer><slot>`). A 3MF project that
names an old preset needs it re-selected.

- `Slow @Voron 0.4mm`: name unchanged.
- `Structural` -> `Structural @XLIS 0.4mm`.
- `Tensile test 0.4mm` -> `Tensile test @Voron 0.4mm`.
- `Normal @Voron` -> `Normal @Voron 0.4mm` (2026-12-06: Voron 0.4mm print presets carry
  the nozzle in their name, like every other print preset).
- New: `Structural @Voron 0.4mm`, `Structural @Mk3 0.4mm`.
- **[fix]** `Normal @Mk3 0.6mm` was compatible with any printer with a 0.6mm nozzle
  (`nozzle_diameter[0]==0.6`), so it showed up for the Voron 0.6mm and the XL. It now uses
  the Mk3 0.6mm slot condition. Name unchanged.

## Structural

**Design** (`source/prints/functional.yaml`), revised 2026-12-06 after your follow-up:
`like: Slow`, adding 4 perimeters, 40% gyroid, 5 top and 5 bottom layers. Speeds and
accelerations are Slow's on every printer: on the XL that is Prusa's
`0.20mm STRUCTURAL @XLIS 0.4`, which Slow names as its base; on the Voron and Mk3 see
"Slow" above. An earlier evaluation of building it straight on Prusa's STRUCTURAL preset
found that preset differs from SPEED only in speeds and accelerations, and that both ways
slice to the same print time on the XL.

- **New presets:** `Structural @Voron 0.4mm` and `Structural @Mk3 0.4mm`.
- Voron parts and Tensile test are built on Structural, so they take Slow's speeds and
  accelerations too (on the Mk3: walls 25 / 45, accelerations 600 / 800).
- **Renamed:** `Structural` -> `Structural @XLIS 0.4mm`; its own compatibility condition
  (any XLIS with a 0.4 nozzle) is replaced by the slot condition (same printers).
- **[pick] What the XL preset does differently now:** it was the tensile-test setting
  (7 perimeters, 100% rectilinear, bottom 4 layers) and becomes 4 perimeters, 40% gyroid,
  5 bottom layers; it takes Normal's style (seam aligned -> nearest, staggered seams, scarf
  seams, gap fill off, organic supports from the build plate, skirt 2 loops -> 1 at 3mm).
  Its `wipe_tower: false` is dropped, so the wipe tower is on (as Prusa's preset has it)
  with Normal's 100mm width.

## Voron parts

`like: Structural`, adding only the guide's forced 0.4mm width: general, external
perimeter, perimeter, infill, solid infill and top infill widths, the six the old preset
set. First-layer and support widths are not forced: the old preset left them at the
printer's (0.5 XL, 0.55 Mk3), the guide's forced width is about the part's walls, and a
wider first layer sticks better. Presets: `Voron parts @XLIS 0.4mm`, `Voron parts @Mk3 0.4mm`.

- `Voron parts @XLIS 0.4mm`: speeds now STRUCTURAL's (external perimeter 50 -> 45,
  perimeter 100 -> 80, small perimeter 50 -> 45). **[fix]** automatic supports -> only
  where painted (Normal's); top layers 4 -> 5 and bottom 4 -> 5 (the guide's 5 was not set
  on the XL); fill angle 90 -> 45, wipe tower width 150 -> 100, scarf seams off -> on,
  skirt height 1 -> 2, organic supports and Normal's support spacing. Stale or default:
  raft 80%/3.5 -> 90%/3, first-layer infill speed 0 -> 100, over-bridge speed 0 -> 50%,
  short-travel acceleration 0 -> 250, `mmu_segmented_region_max_width` 0 -> 5.
- `Voron parts @Mk3 0.4mm`: now has `0.20mm SPEED @MK3` under it (through Normal) and
  your Mk3 tuning on top; changes are the forced widths (0.42-0.45 -> 0.4), and the Mk3 and
  Normal changes listed above (supports organic, skirt, Prusa's defaults, stale
  accelerations). Arc Welder is gone.

## Tensile test

`like: Structural` with 7 perimeters and 100% rectilinear infill (gyroid is not allowed at
100%). Everything else comes from Structural.

- **Renamed:** `Tensile test 0.4mm` -> `Tensile test @Voron 0.4mm`. **[fix]** its condition
  `nozzle_diameter[0]==0.4` matched every printer with a 0.4mm nozzle; it now uses the
  Voron 0.4mm slot condition.
- `Tensile test @Voron 0.4mm`: infill 50% gyroid -> 100% rectilinear; speeds 60 everywhere ->
  Slow's (external perimeter 50, perimeter, small perimeter, infill and solid infill 75,
  top 50, support 75); accelerations 2500/3000 -> Slow's 2000, external perimeter 1500; top and bottom layers
  6 -> 5 and minimum shells 1.5mm -> the Voron's 0.7/0.5 (no effect at 100% infill); scarf
  seams off -> on, one perimeter on the first layer off -> on; file name (above); plus
  every Voron layer change.
- `Tensile test @XLIS 0.4mm`: now on `0.20mm STRUCTURAL @XLIS 0.4`. Perimeters 5 -> 7;
  speeds and accelerations STRUCTURAL's (perimeters 50 -> 80, external 50 -> 45, infill
  75 -> 120, solid infill 50 -> 140, top 50 -> 75; accelerations 2500/3000/4000/1500 ->
  1500/2500/3000/1000); widths 0.4-0.42 -> Prusa's 0.45; top and bottom layers 8 -> 5;
  overhang speeds 35 / 40% / 60% / 80% -> 15 / 25 / 30 / 90%; scarf seams on, organic
  supports from the build plate, wipe tower off -> on; the stale XL values as on Normal.

## Kept different on purpose

- `Normal @XLIS 0.25mm` keeps 3 perimeters (Prusa's; two 0.25mm walls are only 0.5mm
  thick), its 0.2mm support gap (Prusa 0.11) and a 120mm wipe tower (0.12mm layers need
  more area for the same purge; the other XL presets use 100, Prusa 60).
- XL wipe tower width 100 (Prusa 60): yours on every XL preset.
- `Normal @Mk3 0.6mm` keeps its 0.25mm layer height (Prusa has no 0.25 preset for it).
- The Mk3 keeps your slower speeds, widths and shells (above), unlike the XL.
- Voron: speeds, accelerations, overhang speeds and widths are its own. Arc fitting stays
  off (Klipper reads short segments without trouble; `[gcode_arcs]` is configured if you
  want it). Elephant-foot compensation stays 0 (the XL's 0.2 is tuned for its bed). Rafts
  and the finer organic-support settings stay at the slicer defaults (Prusa's own values
  for these differ between its 0.4 and 0.6 presets).

## Open questions

- **Mk3 speeds**: kept as yours, though much slower than Prusa's SPEED (infill 75 against
  200). If that was not deliberate (or no longer needed), delete them from
  `source/printers/mk3.yaml` and Prusa's apply.
- **Overhang speeds on the XL**: yours were faster than Prusa's (35 / 40% / 60% against
  15 / 25 / 30). They were dropped as drift; put them in Normal's `xl` block if they were
  deliberate.
- (The per-filament acceleration question is settled: the limits were removed on
  2026-12-06. See the top of this file.)
