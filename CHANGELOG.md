# Changes

## 0.10.0a2 — local engineering preview

- Review all object intents before exporting. Undo, redo and saved-mark removal persist in
  the draft. The editor keeps invalid edits and warnings visible by object and checks the
  reviewed revision on export.
- Leave unknown production filament assignments blank. Confirm material-linked labels or
  enter custom text. Reject raised geometry that adds material below the plate or collides
  with another printable object.
- Download an editable master, Orca file or strict project sidecar. Choose earlier
  recovery snapshots and inspect the original solid, marked result or a section.
- The Prusa hook checks for extrusion removed by each stamp in every requested layer and
  uses continuation and exposed roof evidence to protect open pockets. The popup offers
  layer toolpaths and distinguishes the internal audit ID.
- Protect the installed 0.9.x pilot from preview installer replacement and settings
  writes. Preview configurations also reject reuse of the pilot prefix and linked records.

- Rebind an unchanged Orca 2.5.2 re-save to its original master with explicit object IDs
  and verified stamp and base geometry. The operation keeps both input files intact.
- Verify the editor at real 200% Chromium zoom, retain dense job review rows, and show build
  axes in camera orientation. The Prusa hook also exports edited-layer and control SVGs.

### 3D surfaces and controls

- Stamps now work on curved and uneven 3D surfaces, not just exactly flat faces. Text is
  projected onto the solid along the smoothed surface normal; depth follows the surface.
  Wrapping past 45°, overhanging text, steps and holes are refused; stretch above 20° and
  nearby edges warn. Flat faces keep the exact planar stamp (#1, #3).
- Orange changed-geometry highlight uses Boolean provenance, correct on any surface (#2).
- The editor reports flat versus curved placement and the maximum surface slope (#4).
- **Fit** suggests a validated text height at the current position (`api/fit`) (#5).
- Undo/redo (Ctrl+Z, Ctrl+Shift+Z/Ctrl+Y), arrow-key nudging and `[`/`]` rotation (#6).
- Faster mesh validation (vectorised edge check).

## 0.10.0a1 — Orca 3D preview (2026-11-28)

- Atomic local recovery snapshots keep valid placements, including work not yet exported.
  Recover the latest draft in the editor or with `printmark-3d --recover`. Each session/model
  has its own snapshot; previous drafts remain until manually removed.
- Portable packaging now includes the 3D editor with a real frozen Boolean/export smoke test.
- This preview branches from 0.4; it does not include the separate 0.9.x legacy release work.
- Initial **PrintMark 3D** companion: `printmark-3d`, local offline browser editor, planar
  face selection, material/custom text, depth/height/rotation/offsets, raised/recessed marks.
  Double-precision Boolean containment and solid preview; native Orca 3MF volume export.
- Orca project copies preserve existing mesh entry contents, settings and painting; generated
  stamp volumes are replaced rather than duplicated. Source projects are never overwritten.
- Real OrcaSlicer 2.5.0 import/re-save/slice contract test checks regenerated side-wall
  perimeters against an unmarked control. Physical qualification and standalone 3D installers
  remain pending; retain the PrintMark master because Orca drops the extra editing manifest.
- Default stamps contain only the material in parentheses, such as `(PLA)`. Numbering stays
  available through `{id}` in Settings; saved templates and export records are preserved.
- Interactive placement treats minimum text height and edge margin as recommendations.
  Managers can apply smaller/closer stamps with visible warnings. Auto mode retains its limits.
- Small and thin understood jobs open the editor even without an automatic placement.
  Add stamp restores removed stamps. Missing solid coverage/roof and overlaps still block Apply.
- Fix C1: constrain stamp regions to the filled continuation outline above the roof,
  preventing placement on thin flanges outside a continuing boss.
- Document the OrcaSlicer-first 3D direction, API limitations and distribution considerations.
  The original G-code post-processor remains Prusa-specific.

## 0.4.0 — ready for the shop pilot

**Fixes**

- **Official MK3S presets were always skipped.** The `0.20mm QUALITY @MK3` (and DETAIL, SPEED,
  DRAFT) presets emit `M907` extruder-current commands in their start and end G-code, which the
  parser rejected. `M907` and the other non-motion commands used by PrusaSlicer's bundled Prusa
  profiles (`M572`, `M593`, `M142`, `M74`, `M75–M77`, `M555`, `M569`) are now understood.
  Regression fixtures are sliced with the real presets.
- A stamp whose roof would also be the part's **visible top layer** is now skipped (thin
  plates showed the lettering on top). Parts need one more layer above the roof.
- `Counter` never moves backwards when a pending journal completes after Next ID was raised.
  Next ID cannot be changed while a journal is pending, and **saving settings no longer
  commits a pending journal** (recovery stays an explicit Diagnostics step).
- A damaged `counter.json` reports a clear "restore its backup" message.
- Filament notes with characters PrusaSlicer escapes differently from JSON no longer block exports.

**Shop features**

- **Every separate part on the plate gets a stamp** (same ID, up to 24 parts; parts too small
  are left unlabelled). The placement window selects, moves, rotates, resizes and **removes**
  individual stamps; overlapping stamps are rejected. `stamp_all_parts = false` restores the
  largest-part-only behaviour.
- **"Not stamped" dialog** in interactive mode explains why an export was left unchanged
  (PrusaSlicer on Windows hides post-processor output). A "Stamped, audit pending" dialog
  points to Excel when `log.csv` is locked. Setting: `notify_skips`.
- **Forgiving part lookup:** exact match first, then case/leading-zero variants; `?` and `*`
  wildcards for worn or partly printed stamps. Local times are shown alongside UTC.
- **Back up records** (settings button and `--backup DIR`) writes a dated ZIP while holding
  the counter lock. **Open records folder** button.
- Keyboard placement: arrow keys (Shift for 2 mm), Tab, Del, R, A, keypad +/−. The window takes
  focus in front of PrusaSlicer.
- A compatibility check now lists **every** unsupported command, not just the first.
- `allowed_commands`: reviewed non-motion **M-codes** for a specific printer profile (for
  example Bambu notifications). Motion, mode, tool, filament, macro and conditional codes are
  refused.

**Windows**

- One-folder PyInstaller build (`packaging/basemark.spec`): no 40 MB unpacking to `%TEMP%` on
  every export. Start-up fell from 0.66 s to 0.11 s on Linux.
- `os.replace` is retried briefly when antivirus or indexers hold a fresh file.
- Counter/log on a network drive or UNC path is refused with guidance; `%VAR%` expansion in
  storage paths (for example `%LOCALAPPDATA%`).
- DPI awareness for crisp text at 125–200 % display scaling.
- `basemark-desktop.exe` also accepts the hook command line (a console-free hook to evaluate).
- Installer: optional all-users install (`/ALLUSERS`), clean `_internal` replacement on
  upgrade, setup logging. `test_windows_install.ps1` stamps the official MK3S output, reports
  export time and runs outside GitHub Actions.
- GitHub workflows are manual-only (no Actions minutes on this repository); the runner
  diagnostic workflow was removed. Builds are made locally with `packaging/build_windows.ps1`.

**Docs and tooling:** rewritten README and INSTALL, [pilot checklist](docs/pilot-checklist.md),
[Windows handoff](docs/windows-handoff.md), `scripts/resolve_prusa_profile.py` (flattens bundled
vendor presets for CLI slicing), `scripts/generate_shapes.py` (holed bracket, narrow tab, disc,
thin plate, small clip). 167 tests pass on Linux.

## 0.3.0 — lab workflow improvements

- Added **Find part** to settings and `--lookup ID [--json]` to the CLI. Searches local or
  explicitly selected CSV history without changing G-code or consuming an ID.
- Automatic placement tries a 90° rotation before shrinking the text.
- Existing IDs, incompatible CSV headers and incomplete rows stop stamping before file
  replacement. The log lock covers the ID check through the commit; recovery detects
  conflicting transactions instead of silently accepting them.
- Config validation now detects hard-linked file collisions, accepts UTF-8 BOMs commonly
  written by Windows tools, and requires real material/ID template placeholders.
- CLI actions are mutually exclusive to prevent lookup/recovery from being mistaken for
  post-processing. Frozen package smoke tests now verify ID lookup as well as stamping.
- 132 local tests pass. Native Windows builds and physical printer qualification remain pending.

## 0.2.0 — initial repository pilot

- Conservative PrusaSlicer G-code parsing, mirrored text subtraction, placement UI, settings,
  local counters, CSV records and interrupted-export recovery.
- Windows installer/portable build scripts, cross-platform CI, installation guide and coupon.
- Export diagnostics and a compatibility check that does not consume an ID.
