# Print-shop pilot checklist (first test day)

The [3D companion](3d-editor.md) has a separate prototype workflow. Its native Orca parts
must be inspected and physically qualified before shop use; this checklist's original
Prusa G-code hook checks do not qualify the new 3D path. Keep a control for each 3D specimen
and compare side-wall detail, letter counters, remaining walls and support removal.

Print this page. Tick each box, write the results into a copy of
[lab-results.csv](../examples/lab-results.csv), and photograph every underside next to a
card showing its ID. Estimated time: half a day, mostly print time.

**Stop at the first failed box** and keep the evidence: the original export, the stamped
export, `last-export.json`, `log.csv` and `counter.json` from `%APPDATA%\BaseMark\`.

## A. Before you start (10 min)

- [ ] BaseMark v0.4 installed on the slicing PC (Start menu → **BaseMark Settings** opens).
- [ ] Record: Windows version · PrusaSlicer version · printer + firmware · nozzle · sheet.
- [ ] Settings → **Identity & records**: prefix set (`A` for this PC); **Save settings**.
- [ ] Settings → **PrusaSlicer setup → Copy command**, pasted into a **copy** of the shop's
      print preset (*Print Settings → Output options → Post-processing scripts*), saved as
      e.g. `0.20mm QUALITY @MK3 + BaseMark`. The original preset stays untouched.
- [ ] In that preset: **binary G-code off**, **arc fitting off**, vase mode off, sequential
      printing off. At least 3 solid bottom layers for a 2-layer stamp (MK3 presets have 4).

## B. Software check, no printing (15 min)

- [ ] Slice `examples\basemark-coupon.stl` (in the BaseMark install folder) and export once
      with the **original** preset (no hook). Keep this file as the unstamped control job.
- [ ] Settings → **Diagnostics → Check G-code…** on that file → "Preview (PLA) …".
      If it says "would be skipped", stop and record the reason.
- [ ] Export again with the **BaseMark preset**. The placement window opens in front of
      PrusaSlicer. Press **Enter**.
- [ ] Diagnostics → Last export: **STAMPED** with the right material and ID.
- [ ] Open the exported file in **G-code Viewer** (*File → G-code preview*):
  - [ ] layers 1–2 show the mirrored text as gaps inside the solid bottom;
  - [ ] layer 3 (the roof) is complete; the skirt, purge line and upper layers look normal.
- [ ] **Skip label** (Esc) on a second export → file unchanged, Find part shows no new ID.
- [ ] **Find part**: type the ID (e.g. `A001`) → material, time and file name appear.
- [ ] Default stamp is `(PLA)` without numbering. For physical part lookup, change the
      template to `({material}) {id}`, export again and verify the printed ID matches the log.
- [ ] A small part opens the editor. Shrink below the recommended height and move inside the
      suggested edge margin: warnings appear and **Apply with warnings** remains enabled
      while the rectangle fits solid material. Inspect the exported G-code before printing.
- [ ] Remove every stamp, then **Add stamp** and resize it. The stamp can be restored.
- [ ] A part too thin for the configured depth opens with an explanation; Apply is disabled.
      Skip it without changing G-code or consuming an ID, or reduce depth and export again.

## C. First prints (≈ 2 h, normal supervision)

Print in this order and watch the first layers of each:

| # | Job | Expected |
| --- | --- | --- |
| 1 | Coupon, **unstamped control** (original preset), PLA, smooth sheet | Reference for adhesion and the top surface |
| 2 | Coupon, BaseMark 6 mm / 2 layers, PLA, smooth | Readable from below, intact top |
| 3 | Coupon, BaseMark 6 mm / 2 layers, PETG, textured | Readable; PETG strings less than the letters' width |
| 4 | A real shop job with 2–3 different parts on one plate | One stamp per part that fits; small parts may be skipped |

For each print record:

- [ ] Label text and Find part record agree; material = spool actually loaded.
- [ ] Two people who did not see the job can read it under normal shop light.
- [ ] Counters in `P`, `A`, `0`, `4` are open (not filled with ooze).
- [ ] No lifting/warping near the label compared with the control.
- [ ] Top surface above the label: no visible text, sag or holes.
- [ ] Export time felt acceptable (note any delay before the placement window).

## D. Decide

- **All boxes ticked:** continue with the full matrix in [lab-validation.md](lab-validation.md)
  (1/2/3 layers × 4/6/8 mm per material/sheet) before routine use. Keep interactive mode.
- **Illegible text:** try 8 mm or 3 layers next; record which settings work.
- **Adhesion or top-surface problems:** stop routine use of that material/sheet; 1 layer or a
  larger margin may help; record it.
- **Any software surprise** (wrong material, wrong ID, file changed when it should not be):
  stop and send the evidence listed above to the developer.

## E. Bambu printers

Only after the MK3S prints pass. Export the coupon with the Bambu workflow the shop really uses
and run **Diagnostics → Check G-code…**. If it lists unsupported commands, do **not** print
with the hook. Send the list and the export to the developer (see
[Windows handoff](windows-handoff.md) §9).

## Afterwards

- [ ] Settings → **Identity & records → Back up records…** to the shop's backup location.
- [ ] Keep the hook only in the BaseMark copy of the preset until the full matrix passes.
