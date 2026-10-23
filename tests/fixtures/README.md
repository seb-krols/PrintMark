# G-code fixture provenance

These are **actual PrusaSlicer outputs**, generated locally with PrusaSlicer
`2.8.1+linux-x64-GTK3-202409181416` from our original `examples/basemark-coupon.stl` and
the minimal regression profile `coupon.ini`.

| File | Coverage |
| --- | --- |
| `prusaslicer-2.8.1-pla-relative.gcode` | PLA metadata, M83, first-layer paths, skirts and upper layers |
| `prusaslicer-2.8.1-petg-relative.gcode` | PETG metadata and M83 |
| `prusaslicer-2.8.1-pla-absolute.gcode` | M82, coordinate restoration, retractions |
| `prusaslicer-2.8.1-mk3s-quality-pla.gcode` | **Official** `Original Prusa i3 MK3S & MK3S+` + `0.20mm QUALITY @MK3` + `Prusament PLA`: real start/end G-code incl. `M907`, `M862.x`, `G80` mesh levelling, intro line |
| `prusaslicer-2.8.1-mk3s-quality-petg.gcode` | Same presets with `Prusament PETG` |
| `prusaslicer-2.8.1-mk3s-quality-plate.gcode` | Same PLA presets; three 1.2 mm parts on one plate (holed bracket, disc, 9 mm clip that must stay unlabelled) |

The official-preset fixtures were sliced from PrusaSlicer's bundled `PrusaResearch.ini`, with the
inheritance chain flattened by `scripts/resolve_prusa_profile.py` and the `*_settings_id` values
set to the preset names, so conditional custom G-code matches what the GUI emits.

Regenerate with `python scripts/regenerate_fixtures.py /path/to/prusa-slicer [/path/to/PrusaResearch.ini]`. Use the recorded
version; generated comments include timestamps and paths, so regenerating need not be byte-identical.
Synthetic programs in `tests/conftest.py` cover relative XYZ, malformed input, arc safe skips,
wipe exclusion and other edge cases. They are explicitly synthetic, not captured lab jobs.

**Do not print these files.** The minimal-profile fixtures do not heat or home a machine, and
the official-preset fixtures were never checked on hardware. None of them certify MK3S or
Bambu compatibility; slice `examples/basemark-coupon.stl` with the shop's own presets instead.

There is no Bambu lab fixture yet. Add one only after obtaining a real export from the owner's
specific PrusaSlicer profile and confirming redistribution rights for its model/profile data.
