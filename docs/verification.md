# Verification record

This document distinguishes software checks from tests on physical printers. It is not a
certificate of print quality or blanket firmware compatibility.

## v0.10.0b1 (Windows 11, 2026-12-17)

The first version with underside labels and the 3D editor together. The 3D previews' own
record is in [verification-3d.md](verification-3d.md).

- 391 automated tests passed in the release build. The 9 that need a real slicer were run
  separately: 7 of 7 with OrcaSlicer 2.5.2 (3D labels imported, resaved and sliced) and 2 of 2
  with PrusaSlicer 2.7.4 (the tests were written for 2.8.1).
- 7 of 7 Chromium tests of the 3D editor passed, and 1 more against the packaged
  `printmark-3d.exe`.
- Installer, with a separate app ID so the PC's real BaseMark stayed untouched: install, stamp,
  3D editor, settings window, reinstall and uninstall. Upgrading 0.9.2 to 0.10.0b1 in place
  kept the settings and log, and the counter continued from 001 to 002.
- Three awkward shapes went through the packaged apps, PrusaSlicer 2.7.4 with the stock MK4IS
  0.15 mm STRUCTURAL profile (underside, `PLA`) and OrcaSlicer 2.5.2 (3D, `B80`). The sliced
  files were measured, not printed:

  | Shape | Underside label | 3D label |
  | --- | --- | --- |
  | Tube, 1.6 mm wall | No room: refused, file unchanged | Recessed 0.4 mm around the curve, wall stays closed; 1.5 mm deep is refused |
  | 45° wedge with a pocket underneath | Placed beside the pocket; 2 and 3 layers deep, next layer closed | Raised on the slope; too large a text is refused |
  | 0.65 mm plate with two holes | 2 layers stamped, layers above unchanged; 3 layers refused | Recessed 0.3 mm in the top, no plastic in the letters, layers below closed; cutting through is refused |

- Found with the tube and fixed: a 1.5 mm deep label was accepted with only 0.1 mm of wall
  behind it, and OrcaSlicer printed the letters as holes.
- Found and fixed while testing: the background check could crash when told to stop, or quit
  while starting if BaseMark looked at it at that moment; two exports of the same 3D label
  could differ in their stored time.
- Not yet tested: any print of 0.10, either kind of label. No print of 0.9.1 or 0.9.2 is on
  record either. The [first print test](pilot-checklist.md) covers both.

## v0.9.2 (Windows 11, 2026-11-02)

- Depth chosen in the export window, on a real PrusaSlicer 2.7.4 slice with the owner's
  `0.15mm STRUCTURAL @MK4IS 0.4 + BaseMark` preset: stamping at 1, 2 and 3 layers chosen in
  the window gives byte-identical G-code to the same depth set as the default. At 3 layers
  (0.50 mm deep) every stamped layer has walls covering 97.7–98.4% of each letter's edge at
  the part's own outer-perimeter width and flow, 1.1–1.2% plastic at the letter edges, no fill
  printed before a wall it touches, no primed move over a letter, no Z move added, and every
  layer above the stamp byte-identical.
- New automated tests: a depth chosen in the window is stamped, logged and reported without
  changing the saved default; a depth with no solid roof layer above is refused and the file
  left unchanged; the window works the solid area out again at the new depth and refuses an
  impossible one; text height and depth saved from the Overview.
- Window screenshots at this PC's display scaling: one part and a two-part plate both show every control,
  with the Apply button visible.
- 238 automated tests passed; one Tk window test was skipped because Tk failed to start
  a new window on this PC. It is a different test each run and the same happens
  without this change; each skipped test passes when run alone.
- Not yet tested: a print. 0.9.1's open item still stands.

## v0.9.1 (Windows 11, 2026-10-31)

- Cause of the 0.9.0 print with filled-in letters, found by reading the stamped G-code of a
  real PrusaSlicer 2.8.1 fixture: 30 of the 33 moves over a letter on the first layer were
  print-speed moves without a retraction, about 60 ms each. The explanation that the plastic
  dragged across is reasoned from this and the print's appearance, not measured.
- New tests stamp `PLA` at 3 mm and 8 mm on all four combinations of absolute/relative E and
  XYZ: the few moves left over a letter are all retracted, no filament is primed over a
  letter, print moves stay at layer height. Others check that BaseMark adds no Z moves, that
  fill keeps its feed rate, and that separate lines with retracted, lifted travels between
  them are rejoined with the filament count intact. The three real 2.8.1 fixtures pass the
  crossing checks.
- No printable ASCII character has an inner hole at 2, 3, 4 or 8 mm.
- End to end through the export path, judged on the final file against the exact label: the
  four PrusaSlicer fixtures (one a three-part plate) and real slices of the coupon with
  monotonic and rectilinear bottom fill, each stamped with `PLA`, `ABS-086`, `PETG-CF` and a
  3-layer `PLA` at 3 mm. All 24 had no plastic in the letters, no primed level move over them,
  the filament count matching, and every layer above the stamp byte-identical.
- Retractions added by BaseMark, on both stamped layers together: 17 to 24 for a `PLA` label,
  33 to 38 for a seven-character label. The slicer's own are unchanged.
- Print time of the stamped layers is the same or slightly shorter than the unstamped file on
  the real fixtures, up to about 5 s shorter for `PLA 001` (estimated from the file's feed
  rates, ignoring acceleration, not timed).
- 233 automated tests passed.
- Not yet tested: a print of 0.9.1. Whether 0.8 mm strokes are enough, and how the rejoined
  line ends look, has to be judged on a real print.

## v0.9.0 (Windows 11, 2026-10-30)

- New automated tests for uploads: an upload copy from a preset without BaseMark is reported
  once, hooked and stamped copies are not, a copy still being written is read again, copies
  older than the check are ignored, binary copies wait for BaseMark's own report, reading
  never blocks PrusaSlicer's delete, and BaseMark's replace waits for a briefly open file.
  The hook stamps an extension-less upload copy and records host and target name. Setup adds
  the `+ BaseMark` printer preset to physical printers (also the old single-preset format)
  without touching their host settings; the check flags a physical printer that would switch
  presets.
- Real PrusaSlicer 2.7.4 **Send to printer** (sandboxed copy of the owner's settings, MK4IS
  `+ BaseMark` presets, a physical printer of type OctoPrint pointing at a local test server
  that answers like OctoPrint): the uploaded file arrived stamped (*Stamped PLA · 2 layers ·
  3 mm · 32 moves*, host OctoPrint) and PrusaSlicer removed its temporary copy. With the hook
  removed, the background check showed *Sent to the printer without BaseMark* naming the
  print preset. With the hook and the background check both running, the upload was stamped
  and no warning appeared.
- Letters with walls, after a 0.8.0 test print showed no visible label. New tests stamp `PLA`
  at 3 mm and 8 mm on relative- and absolute-E coupons and check both stamped layers:
  nothing is printed inside the letters; wall lines cover at least 95% of the letter edges
  (all but sharp inside corner tips); walls overlap neither each other nor, beyond the 15%
  bonding overlap, the slicer's lines; a hole too small for a wall keeps the slicer's lines;
  the slicer's retractions are unchanged and each added retraction is undone. The three real
  PrusaSlicer 2.8.1 fixtures stamp with walls, upper layers byte-identical. A drawing of a
  real stamped first layer showed empty letters, a continuous wall around each, and a wall
  inside the *P*. Labels are spaced at least 1 mm apart.
- 211 automated tests passed (one Tk test skipped).
- Not yet tested: a real OctoPrint or PrusaLink printer, and a print of the walled letters.

## v0.8.0 (Windows 11, 2026-10-28)

- 199 automated tests, including the license checks: Ed25519 signing and verification
  against RFC 8032 test vectors; keys that round-trip, survive pasting across lines and are
  rejected when signed by another key or edited; free, licensed, expired and invalid states;
  the monthly count rolling over; an export over the limit left byte-identical while a
  preview still works; a key lifting the limit; the countdown; the limit notice; key entry in
  the app and with `--license-key`.
- Frozen 0.8.0 `basemark.exe` in a scratch folder with the PrusaSlicer 2.7.4 three-part
  plate: at 100 of 100 the export was skipped with the contact message and the file kept the
  same checksum; after `--license-key` with a real owner key, *Stamped PLA · 3 parts ·
  2 layers · 3 mm · 102 moves*.
- Install test as for 0.7.0: install, background check, stamping, settings window, upgrade,
  uninstall, settings and history preserved.

## v0.7.0 (Windows 11, 2026-10-28)

- 189 automated tests, including new plate tests: synthetic plates with OctoPrint-style and
  M486 object labels and without labels, a part too small for a label, an operator leaving
  parts out, one number per numbered plate, and a real PrusaSlicer 2.7.4 three-part plate with
  firmware labels (upper layers byte-identical). Background-check tests cover unhooked,
  hooked, stamped, non-PrusaSlicer and binary files, the off switch, no duplicate notice, and
  a single background process that stops on request. Two Tk tests skip now and then on this
  PC because the development Python intermittently fails to read its Tcl files; each passed
  in other runs. The frozen app bundles its own Tcl.
- Install test: install, the background check started and listed in Startup, stamping,
  settings window, upgrade (exactly one new background check replaces the old), uninstall
  (check stopped, Startup entry removed), settings and history preserved.
- Real PrusaSlicer 2.7.4 export of a three-part plate through the installed 0.7.0 with the
  owner's own MK4IS `+ BaseMark` presets (hook given `--mode auto` and a scratch config):
  *Stamped PLA · 3 parts · 2 layers · 3 mm · 96 moves*.
- The installed background check, run with a sandboxed home folder, warned about a real
  PrusaSlicer export made with the hook removed (*Exported without BaseMark*), and stopped on
  `--stop-watcher`.
- A 20-part plate (PrusaSlicer 2.7.4, regression profile) stamps in about 3 s.

## Executed during implementation

Environment: Linux x86-64, Python 3.12.15; desktop interaction also exercised with Python
3.14.7 and Tk 8.6.16 on a virtual X display. The source checkout's managed Python uses Tk 9;
that build only exposed the fixed bitmap font on this machine, so native Tk 8.6 was used to
inspect typography and capture the actual UI screenshots. No desktop configuration was changed.

Latest automated run (Windows, 2026-10-23): **133 tests, 88% statement coverage** (one Tk
test skipped intermittently on that PC; see below). Coverage is
a description of exercised code, not a claim of complete safety or printer qualification.

- Automated tests cover relative/absolute E, relative XYZ, G92, retraction conservation,
  unchanged original upper-layer lines, CRLF preservation and malformed/unsupported commands.
- Geometry checks cover mirrored text, glyph holes, concave footprints, auto-shrink, tiny-part
  skip and a required solid roof. Removed volume is checked as filament length × filament
  cross-sectional area, rather than comparing filament length directly to cubic millimeters.
- File tests cover cancellation, disabled mode, duplicate stamping, path collisions, binary
  input, atomic-replace failure, a post-replace durability failure and audit recovery.
- Counter tests cover locking, monotonic IDs, interruption before/after replacement, missing
  pending files, exact-hash recovery from surviving final exports and idempotent CSV replay.
- Diagnostics checks cover nonmutating profile inspection, skip exit codes, last-export reports
  and protection of G-code/config/counter/log/lock paths against accidental collisions.
- Tk tests exercise drag direction in underside view, resize, rotation, invalid placement,
  Apply/Skip behavior, visible action buttons, settings persistence and part lookup.
- New v0.3 regressions cover rotation before shrinking, exact-ID lookup with Unicode/multiline
  CSV fields, JSON CLI results, missing/malformed history, lost counters, serialized ID checks,
  conflicting transaction recovery, hard-linked file collisions, UTF-8 BOM configs and escaped
  template placeholders. No malformed-log or reused-ID test changes its input G-code.
- Ruff lint/format and PyInstaller one-file build were run locally. Frozen CLI version and
  an actual stamping/audit round trip are smoke-tested by the packaging script.
- The v0.3 Linux one-file executable also passed the new JSON part-ID lookup smoke test;
  `dist/basemark-0.3.0-linux-x64.zip` was generated with documentation, licenses and checksum.
  The updated settings, diagnostics and Find part screens were inspected on a virtual Tk display.

## Real PrusaSlicer checks

PrusaSlicer `2.8.1+linux-x64-GTK3-202409181416` was downloaded from the upstream release.
Three actual generated fixtures (PLA relative E, PETG relative E, PLA absolute E) are in
`tests/fixtures/`, with provenance and a regeneration script.

The bundled `Original Prusa i3 MK3S & MK3S+` + `0.20mm QUALITY @MK3` + `Prusament PLA`
profile inheritance was resolved for a separate local integration check, with binary G-code
and arc fitting disabled. Its output successfully completed a dry run.

The actual post-processing hook was then invoked by PrusaSlicer itself:

1. `--dump-env` confirmed `SLIC3R_FILAMENT_TYPE`, quoted `SLIC3R_FILAMENT_NOTES`, layer/width
   values, `SLIC3R_PP_HOST=File`, and the final `SLIC3R_PP_OUTPUT_NAME`.
2. An auto export stamped `>PLA< T001`, consumed one ID, and wrote its final exported filename
   and object name to CSV. Both stamped G-code and underside SVG were produced.

This exercised the hook and profile syntax, not the MK3S hardware or firmware.

## Native Windows checks (2026-10-22)

Environment: Windows 11 Home 26200 x64, Windows PowerShell 5.1, uv-managed CPython 3.12.13
(Tk 8.6.12), Inno Setup 6.7.3, PrusaSlicer `2.7.4+win64-202404050928`.

- `scripts/build_windows.ps1` passed: ruff, 133 tests (one Tk test can skip intermittently
  on this PC when Tcl transiently cannot read its own script files; the reason is printed),
  one-folder PyInstaller build, frozen stamping/lookup smoke test, ZIP and installer.
- `scripts/test_windows_install.ps1` passed: silent install to a path with spaces and `é`,
  installed stamping, counter advance, settings window launch, upgrade and uninstall with
  config/counter/log preserved.
- Real PrusaSlicer 2.7.4 called the **installed** `basemark.exe` (path with spaces) as its
  post-processing script, stored in the profile as the GUI saves it. The coupon was sliced
  with the bundled `Original Prusa i3 MK3S & MK3S+` + `0.20mm QUALITY @MK3` profile
  (inheritance flattened, binary G-code and arc fitting off) with `Prusament PLA` and
  `Prusament PETG`. Both exports were stamped (`>PLA<`, `>PETG<`) with object names in
  the CSV. `--check`, `--lookup`, `--dump-env` and the minimal regression profile also
  worked from the Windows build.
- Startup: the earlier one-file executables took ~9.5 s for `--version` and ~11 s per
  export on this PC because each launch unpacked the runtime to `%TEMP%`. The one-folder
  build adds **1.6–2.5 s** per PrusaSlicer export (source run of the same check: 1.9 s).

- Prusa Buddy-firmware profiles first skipped every export on unrecognised setup commands
  (`M555` etc.). After allowing the non-motion commands `M74`, `M141`, `M142`, `M555`,
  `M569`, `M572`, `M591` and `M593`, the coupon was sliced and stamped (copies, auto mode)
  with stock profiles from **PrusaSlicer 2.9.6** (portable build): MK4S PLA and PETG,
  CORE One, MK4 Input Shaper, MK3.9S, XL Input Shaper, MINI Input Shaper and i3 MK3S.
  With PrusaSlicer 2.7.4: MK4 Input Shaper (PLA, PETG), MK4, MK3.9, XL and MINI. These
  profiles default to binary G-code and arc fitting; with either enabled, BaseMark skips
  with an explicit message (`binary/packaged G-code…`, `G2 is unsupported…`).

- Preset setup (2026-10-23): `--setup-prusaslicer` was run on a copy of a real PrusaSlicer
  2.7.4 settings folder (MK4 Input Shaper, `0.15mm STRUCTURAL @MK4IS 0.4`). PrusaSlicer
  2.9.6 then loaded the generated presets **by name** (`--datadir`, `--print-profile`,
  `--printer-profile`) and ran the installed hook (`Stamped >PLA< T001`). Its embedded
  config differed from the stock preset only in `arc_fitting`, `post_process`, the preset
  name and the inheritance chain, which named the stock preset as parent.
- With the setup applied to the real settings (copied for the test), PrusaSlicer 2.9.6
  exported the coupon in interactive mode. The placement window appeared on top, was later
  found minimized while PrusaSlicer waited (fixed in 0.4.0), and once restored and applied it
  produced `Stamped >PLA< 001` with the object name taken from `M486` labels.

This did not involve the GUI's interactive popup inside PrusaSlicer, a lab PC, or a printer.

- Pipeline check on the pilot PC (2026-10-24): a copy of the real PrusaSlicer settings
  (selected `0.15mm STRUCTURAL @MK4IS 0.4 + BaseMark` and `…MK4 Input Shaper 0.4 nozzle +
  Basemark` presets, `Generic PLA @PGIS`), the installed PrusaSlicer 2.7.4 and the installed
  BaseMark 0.4.0 exported the coupon: automatic mode stamped `>PLA< T001` with slicing
  and stamping together taking 2.4 s; interactive mode opened the export window after
  3.6 s (visible, not minimized) and stamped after the operator applied it. A reported
  “nothing happened” had no export: the part was sliced but **Export G-code** was not used.

## Performance observations

Representative single-run core timings on this development machine, using real generated
files in auto dry-run mode (includes reading, parsing, geometry and rewrite; excludes process
startup, file commit and UI):

| Input | Size | Observed core time |
| --- | ---: | ---: |
| Minimal coupon, PLA | 139,534 bytes | about 0.48 s |
| Bundled MK3S profile coupon | 188,229 bytes | about 0.50 s |
| 40 mm tall stress coupon | 717,671 bytes | about 0.79 s |
| 200 mm tall stress coupon, after parser optimization | 3,158,617 bytes | about 1.65 s |

These are observations, not cross-platform guarantees. The first version of the 3.2 MB case
took 2.6 seconds; keeping only the affected/roof move records while still interpreting the
whole file reduced it. Antivirus scanning can add time. On the Windows build PC the
one-folder build measured 1.6–2.5 s per export (see above); the **under-two-second
end-to-end target on the shop's own PCs remains to be measured**.

The locally built one-file executable completed full-process dry runs in **1.36 s** for
the minimal coupon and **1.46 s** for the MK3S-profile coupon, including extraction/startup.
The 36.8 MiB Linux archive passed a separate real write/counter/CSV smoke test. This local
development build was tested on this host; release CI builds Linux on Ubuntu 22.04 for a
more conservative runtime baseline.

## Still to be verified

- Windows and macOS CI execution and fresh-machine standalone tests. While the repository
  was private, every GitHub Actions run (CI, Windows and the manual `Runner availability
  check`, which has no checkout or third-party actions) ended in `startup_failure` before any
  job was created; the API did not identify the cause. Local actionlint validation passed and
  both PowerShell scripts pass the native PowerShell parser. Native Windows builds succeed
  locally (above), not yet in CI.
- The owner's exact Windows/PrusaSlicer version and both MK3S and Bambu printer profiles.
  PrusaSlicer 2.7.4 with stock MK3S profiles is covered above; Bambu is not.
- Interactive export (placement popup) from the PrusaSlicer GUI on the actual Windows PCs;
  no-display fallback on their automation hosts.
- Manual inspection of the exported file in PrusaSlicer G-code Viewer on the shop PC.
- All physical tests: legibility, bead/ooze effects, bridging, adhesion, mechanical and mating
  surface effects, and failed-print material sorting.
- Network counters, proprietary Bambu commands/packaging, OrcaSlicer and arc fitting.

Use `docs/lab-validation.md` and the coupon STL for the remaining lab work.
