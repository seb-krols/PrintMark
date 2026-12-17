# Changes

## 0.10.0b1 — 3D labels and underside labels in one app

The 3D editor, developed as a separate preview (0.10.0a1 and a2, below), is now part of
BaseMark together with everything from 0.9.2. One installer, one app, one set of settings; it
upgrades 0.9.x in place. Beta because neither kind of label has been confirmed in print yet.

**New**

- **3D editor** (BaseMark → *3D editor*, or *PrintMark 3D* in the Start menu): put a recessed
  or raised label on any face of an STL or OrcaSlicer project before slicing, including
  slopes and gentle curves. Drafts are kept on this PC; the original file is never changed.
- **Find part** accepts `?` for a character you can't read and finds numbers typed without
  their leading zeros.
- **Back up records** (Advanced, or `--backup FOLDER`) saves settings, counter and log as a ZIP.
- `--preview-output file.svg --preview-layer N` draws a layer's real toolpaths, stamped or
  (`--preview-original`) unstamped.
- `allowed_commands` in `config.toml` lets a lab accept extra non-motion M-codes it has reviewed.

**3D labels: changed since 0.10.0a2**

- Exporting the same label again always gives an identical file.
- A recess that would leave less than 0.2 mm of wall is refused, and one that leaves less than
  0.4 mm gets a clear warning. Before, a deep label on a thin tube could come out as holes.

**Underside labels: changed**

- **Official MK3S presets now stamp.** The stock QUALITY, DETAIL, SPEED and DRAFT presets
  use `M907`, which BaseMark refused.
- **The label can no longer show on top of a thin part.** A part needs one more layer above the
  solid layer that closes the letters, so a 2-layer label needs 4 layers (it was 3). Labels
  also stay clear of thin flanges and open pockets, where the part does not continue above.
- Every label must remove plastic in each stamped layer, or the export is left unchanged.
- A check lists every unsupported command at once instead of only the first.
- Unusual characters in filament notes no longer block an export.
- The background export check no longer crashes now and then when it is told to stop, and no
  longer quits while starting because BaseMark looked at it at that moment.

**License**

- The free allowance is now **30 stamped exports a month** (it was 100), still for underside
  labels only: 3D editor labels are not counted. A license key removes the limit as before.
- The 3D editor is under the same license as the rest: PolyForm Noncommercial, free for
  hobbyists and noncommercial groups, paid for print farms, print shops and other businesses.

**Records**

- A recovered export never moves the part counter backwards, a damaged counter or journal is
  reported and kept as it is, and numbered labels refuse to keep their counter on a network
  drive.
- If writing the exported file fails halfway, BaseMark says *Check this export* instead of
  claiming the file is unchanged.

## 3D preview history (developed separately from 0.4)

### 0.10.0a2 — local engineering preview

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

#### 3D surfaces and controls

- Stamps now work on curved and uneven 3D surfaces, not just exactly flat faces. Text is
  projected onto the solid along the smoothed surface normal; depth follows the surface.
  Wrapping past 45°, overhanging text, steps and holes are refused; stretch above 20° and
  nearby edges warn. Flat faces keep the exact planar stamp (#1, #3).
- Orange changed-geometry highlight uses Boolean provenance, correct on any surface (#2).
- The editor reports flat versus curved placement and the maximum surface slope (#4).
- **Fit** suggests a validated text height at the current position (`api/fit`) (#5).
- Undo/redo (Ctrl+Z, Ctrl+Shift+Z/Ctrl+Y), arrow-key nudging and `[`/`]` rotation (#6).
- Faster mesh validation (vectorised edge check).

### 0.10.0a1 — Orca 3D preview (2026-11-28)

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

## 0.9.2 — try sizes and depths per print

- **Depth in the export window.** Choose 1, 2 or 3 layers (or press **1**–**3**) for this
  print. It applies to every part on the plate, and the window shows how deep that is in mm
  (0.35 mm for 2 layers at 0.2 + 0.15 mm). BaseMark works out the solid area again for the
  new depth and moves a label that no longer fits. A depth the part can't take, because it
  has no solid layer left above it, is refused with the reason. The default stays as it is.
- **Text height and depth on the Overview.** Both defaults can now be set from the front page
  of the BaseMark app as well as from the Stamp page. The export window still changes the
  size for one print with **+** / **−**.
- The export window puts *Rotate* and *Auto place* side by side, so the depth choice fits
  on a plate of several parts.
- The notice says "1 layer", not "1 layers".

## 0.9.1 — letters that stay empty

- **The letters are now really empty.** A test print of 0.9.0 showed the walls, but the
  letters had filled in. BaseMark stopped asking for plastic inside a letter, but the nozzle
  kept moving across at print speed, still under pressure: a crossing takes about 60 ms and
  melted plastic keeps flowing far longer, so each line dragged a strand over the letter.
  Now the letters print like real cutouts: the slicer's lines are cut at each letter and
  rejoined around it, the way a slicer fills around a hole, so the nozzle no longer crosses
  them. Print time stays about the same, and nothing lifts.
- **Letters are full cutouts.** The holes in letters are gone: *P*, *A*, *0* and the like
  are one solid cutout, because the nozzle could only reach an island inside a letter by
  crossing it. `0` and `8` are told apart by their outline only.
- **Strokes at least 0.8 mm wide.** At 3 mm they were 0.55 mm, about one line width, which the
  squashed first layer closes up. Text under about 4.3 mm is thickened to 0.8 mm.
- **Default text is 4 mm**; parts too small for that get 3 mm, as before. `PLA` is 11.3 mm
  wide at 4 mm and 9.6 mm at 3 mm. A size you chose yourself is kept.
- A piece of line shorter than one line width between two letters is left out instead of
  printed as a blob.

## 0.9.0 — printing over the network, letters you can see

- **Letters with walls.** A test print showed the old stamp was invisible: it only left the
  plastic out of the letters, and at 3 mm a letter stroke is about one line wide, so the
  lines beside it squashed into the gap. Now each letter is an empty pocket with its own
  wall line around it, printed like the part's perimeters, before the infill; the slicer's
  lines stop at the wall with the usual small overlap so they bond to it. A hole inside a
  letter too small for a wall stays solid. Letters are spaced at least 1 mm apart so each
  has room for its wall, which makes labels about 20% wider (`PLA` at 3 mm: 8.8 mm).
- **Send to printer is covered by the warning too.** BaseMark already stamped jobs sent to
  OctoPrint, PrusaLink and other printer hosts when the print preset runs it (PrusaSlicer
  runs post-processing scripts before the upload). New: the background check also watches
  the temporary copy PrusaSlicer uploads, so a job sent from a print preset without BaseMark
  now gives *Sent to the printer without BaseMark* instead of going out unlabelled silently.
- **Physical printers in setup.** When **Set up PrusaSlicer** makes a `… + BaseMark` printer
  preset, it is added to the network printers that use the original, so selecting the
  printer no longer switches back. The Overview check names the selected network printer
  and flags one that would switch presets.
- Notices and the Overview say where a job went, e.g. *part.gcode (sent to OctoPrint)*.
- Safer file replacement on Windows: BaseMark waits up to 2 s instead of failing when
  another program (a virus scanner, the background check) briefly has the file open.

## 0.8.0 — license: free for noncommercial use

- **License: PolyForm Noncommercial 1.0.0.** Free for hobbyists, student groups, schools,
  universities, charities and public bodies; commercial use needs a paid license.
  [LICENSING.md](LICENSING.md) explains it in plain language.
- **Free monthly allowance: 100 stamped exports per calendar month.** From 20 left, the
  *Stamped* notice counts down. Over the limit, exports are left unchanged and the notice
  *Free monthly limit reached* says whom to contact. Previews, checks and skipped exports
  don't count; a plate counts once.
- **License keys** remove the limit: free for noncommercial groups that need more, paid for
  businesses. Enter one under **Advanced → License** or with `--license-key`; `--license`
  prints the status. Keys are signed and checked offline; nothing is sent anywhere.
- The Overview shows this month's count or the license holder.
- Release archives now include LICENSING.md and Pillow's license text.

## 0.7.0 — every part on the plate, export warning

- **Every part on the plate gets a label.** Parts are told apart by PrusaSlicer's
  *Label objects* (on in Prusa's printer profiles; `; printing object` comments or `M486`
  firmware labels), otherwise by separate first-layer islands. Parts without room are left
  unstamped and the notice says *Stamped PLA on 2 of 3 parts*. With part numbers on, all
  parts of one export carry the same number and the log lists every object. **Every part on
  the plate** (Stamp page, `every_part = false`) goes back to the largest part only.
- **The export window shows the whole plate**: click a part or press Tab to select it,
  switch off **Stamp this part** to leave one out, **Zoom to this part** (Z or
  double-click) for small parts. The green button says how many parts get a label.
- **Warning for exports without BaseMark.** A small background check, started at login by
  the installer, looks at new G-code files in PrusaSlicer's export folders, Downloads and
  Desktop. A notice, *Exported without BaseMark*, names the print preset that doesn't run
  BaseMark, or flags binary G-code. Turn it off on the Overview (*Warn about exports without
  BaseMark*, `warn_unstamped = false`). The installer stops it before upgrades and on
  uninstall. New `--watch` and `--stop-watcher`.
- README rewritten for shop staff, with current screenshots; settings, command line and
  supported G-code moved to [docs/reference.md](docs/reference.md).
- Fixed: the export window's side panel no longer cuts off its last line on a plate.

## 0.6.0 — material-only labels, small text, Save button

- **Labels show just the material** (`PLA`) by default. **Add a part number** (Overview or
  Stamp) switches to `PLA 001`, `PLA 002`, …; numbers are only used, counted and logged
  when it is on. Existing installs that kept the old `>{material}< {id}` default get
  the new one; a template you chose yourself is kept.
- **Smaller default text: 3 mm** (was 6 mm, minimum 4 mm), the smallest that keeps Lato
  Bold strokes (~0.55 mm) wider than one first-layer line. Text may be set to 2–12 mm;
  the placement window's **−** goes to 2 mm by hand. Edge margin 1.5 mm (was 2 mm).
  Smallest part for `PLA`: about 10 × 6 mm (`>PLA< A001` needed about 34 × 8 mm).
- **Save button:** settings are no longer saved when a field loses focus (which missed
  edits when the window was closed, and silently rejected invalid values). Changes show
  *Unsaved changes*; **Save changes** (Ctrl+S or Enter) saves, **Discard** reverts, and
  closing with unsaved changes asks to save. Invalid values keep the window open.
- **No computer prefix:** removed from the installer, the Overview and the setup check
  (the shop has one PC). `counter_prefix` still works in `config.toml`. Removed
  `--set-prefix` and the installer's `/PREFIX`.
- The config file now stores only values that differ from the defaults
  (`config_version = 2`).
- Notices and *Recent exports* show the exported file name instead of PrusaSlicer's
  temporary `.gcode.pp` name.

## 0.5.0 — export notices and faster large files

- After each export a small notice in the screen corner says **Stamped >PLA< A001** or
  **Export not stamped** with the reason (arc moves, binary G-code, part too small, …).
  PrusaSlicer only shows a script's output when it fails, so safe skips used to be
  silent. It runs detached, so the export never waits for it. Turn it off on the
  Overview (*Show a notice after each export*) or with `notify = false`.
- Large files are about twice as fast: the parser has a fast path for plain moves and
  no longer builds temporary sets per line (6 MB job: 1.95 s → 0.86 s parsing; same
  checks, identical results on all fixtures). Slicer metadata is no longer re-scanned
  when PrusaSlicer already provides it.
- An open BaseMark window follows exports: Recent exports and the next ID update by
  themselves. Before, changing a setting after an export failed with *Next ID must be
  at least …* until the window was reopened.
- The Overview highlights a missing computer prefix.
- **One-page installer:** type this PC's prefix, keep *Connect PrusaSlicer now*
  ticked, click Install. It asks you to close PrusaSlicer if needed and leaves an
  already-working setup alone. Silent deployment for shop PCs:
  `setup.exe /VERYSILENT /PREFIX=B` (`/CONNECT=no` to skip PrusaSlicer). New CLI
  `--set-prefix`; `--setup-prusaslicer` exits 3 while PrusaSlicer is open.
- **Smooth placement preview:** the label and part outline are anti-aliased (Pillow)
  instead of jagged canvas shapes, and dragging only redraws the label, not ~5,000
  grid dots and the part outline on every mouse move. Toggles are smooth too.

## 0.4.1 — clearer export step

- The Overview says that BaseMark runs on **Export G-code** (Ctrl+G) or **Send to
  printer**, not when slicing; slicing without exporting looked like a broken setup.
- The export window takes keyboard focus when Windows would otherwise keep it behind
  another app, and flashes its taskbar button if it still cannot.

## 0.4.0 — redesigned app

- New BaseMark app layout with a sidebar: **Overview** (PrusaSlicer status with one-click
  setup and the result of every check, this PC's prefix and next ID, stamping on/off, ask vs.
  automatic placement, label preview, recent exports), **Stamp**, **Find part** (result as a
  card) and **Advanced** (numbering, record files, manual hook, check/recover tools).
- Settings save automatically when a field is left or a toggle changes; there is no Save
  button to forget. Invalid values are reported in the status bar and not saved.
- The export window (*Stamp this export*) names the G-code file, material and ID, shows a
  clear fit badge and keyboard hints, and keeps controls visible on small screens.
- Crisp text at 150–200% Windows display scaling (DPI aware, layout scaled to match).
- The export window restores itself if Windows leaves it minimized; it was seen minimized
  while PrusaSlicer waited, which looks like a hung export.
- The Start menu entry is now **BaseMark**.

## 0.3.1 — easier PrusaSlicer setup

- **Set up PrusaSlicer for me** and **Check my setup** in settings (and
  `--setup-prusaslicer` / `--check-prusaslicer`): BaseMark writes complete
  `… + BaseMark` copies of the selected print/printer presets (hook on, arc fitting and
  binary G-code off) and selects them, then lists anything the saved presets still lack.
- Firmware object labels (`M486 A…`, used by Prusa MK4/XL/MINI profiles) fill the CSV's
  object names.
- Settings and placement windows fit the usable screen area (taskbar excluded) and use a
  compact header on short screens, so Save/Apply stay visible at 150–200% scaling.
- Release checksum files use LF line endings, so `sha256sum -c` works.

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
- Windows now ships as a one-folder install (`basemark.exe` and `basemark-desktop.exe` share
  one runtime) instead of one-file executables. One-file builds unpacked ~70 MB to `%TEMP%`
  on every export: about 11 s per PrusaSlicer export on the build PC versus 1.6–2.5 s now.
  The installer drops from 59 MB to 23 MB and replaces the runtime folder on upgrade.
- Prusa Buddy-firmware printers (MK4/MK4S, MK3.9, CORE One, XL, MINI) no longer skip every
  export: their non-motion start/end commands `M74`, `M141`, `M142`, `M555`, `M569`, `M572`,
  `M591` and `M593` are now recognised. Stock PrusaSlicer 2.7.4 and 2.9.6 profiles stamp.
- On Windows, messages written to PrusaSlicer or other pipes are UTF-8 (no garbled `·`/`—`).
- Windows build scripts work in Windows PowerShell 5.1 and with per-user Inno Setup installs;
  the install test also runs outside GitHub Actions.
- 133 local tests pass. A native Windows build, install/upgrade/uninstall test and real
  PrusaSlicer 2.7.4 exports with the stock MK3S profiles passed on 2026-10-22. Physical
  printer qualification remains pending.

## 0.2.0 — initial repository pilot

- Conservative PrusaSlicer G-code parsing, mirrored text subtraction, placement UI, settings,
  local counters, CSV records and interrupted-export recovery.
- Windows installer/portable build scripts, cross-platform CI, installation guide and coupon.
- Export diagnostics and a compatibility check that does not consume an ID.
