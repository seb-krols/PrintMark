# Verification record

This document distinguishes software checks from tests on physical printers. It is not a
certificate of print quality or blanket firmware compatibility.

## 0.10.0a1 (2026-11-28): recovery and preview packaging

- Full Linux suite: **231 passed, 1 skipped**. The optional Orca contract test was skipped
  because the previously used temporary Orca binary was unavailable; previous native checks
  are recorded below. Ruff lint/format and `git diff --check` passed.
- Recovery tests cover unexported valid placements across a fresh session, corrupt snapshots,
  failed atomic replacement preserving the previous file, invalid edits preserving the last
  valid draft, and exporting pending placements on two distinct objects.
- Built a wheel, source archive and Linux x64 portable ZIP. Frozen smoke tests run the real
  Boolean engine, reload its editable 3MF, and exercise the legacy fixture/ID lookup path.
- Browser checks selected a face in the source editor, then stopped it and launched the
  frozen editor. Recover latest draft restored text/selection, regenerated the solid preview,
  and exported a valid 3MF. Frozen offline assets and license endpoint returned successfully.
  Collaborative-browser snapshots worked in this session.
- The isolated wheel command reports the preview version. No Windows/macOS builds or new
  physical/native-slicer qualification is claimed. The Linux build uses this Arch host's
  glibc and is not qualified for older Linux distributions.
- The preview branch starts from 0.4. GitHub's separate 0.9.x legacy releases and license
  changes are not merged or replaced by this release.

## Unreleased (2026-11-27): first Orca 3D companion

- Full Linux suite on an isolated X display: **227 passed**, with `PRINTMARK_ORCA` pointing
  at the official OrcaSlicer **2.5.2** AppImage. The optional native test is skipped when
  that environment variable is absent. Ruff lint/format and `git diff --check` passed.
- Geometry checks cover vertical/top/bottom orientation, letter counters, closed stamp
  meshes, exact recess/raise volume changes, and Boolean containment. A tiny internal
  cavity between the thickness sample rays is rejected by the Boolean check.
- Project tests cover native part replacement without duplicates, preservation of external
  mesh/settings/painting entry contents, mirrored/scaled/rotated builds, union of overlapping
  positive parts, and rejection of stale/tampered stamps and unsafe or sliced archives.
- Local HTTP tests cover the complete offline asset set, preview/export, failed upload
  retaining the current model, source immutability, and session/Host/Origin boundaries.
- Real Orca 2.5.0 import/re-save/slice was also exercised. Native exports retain the negative
  part. At Z=15.2 mm, the control's front outer wall stays at Y=80.225 mm; the marked wall
  includes inset positions up to Y=80.625 mm, matching the 0.4 mm recess. The automated
  native contract test performs the same geometric comparison against an unmarked control.
- The wheel was built and installed in an isolated environment outside the checkout.
  Its command entry point, offline HTML/JS/Three.js assets, notices, Boolean engine and native
  3MF HTTP export passed a smoke test.
- Collaborative-browser interaction checks exercised face selection, the Boolean result
  mesh, valid export enablement, small-text warnings, and invalid-depth rejection. The T3
  snapshot tool returned a capture error, so no new browser screenshot is claimed.
- Test slicer binaries/libraries and generated G-code stayed in temporary directories.
  Nothing was sent to a printer. Physical quality, native project parameter persistence,
  curved wrapping and standalone 3D installers remain unqualified.

Read [3D editor](3d-editor.md) for the current limitations and distribution boundary.

## Unreleased (2026-11-27): material-only stamps and manager review

- Linux, isolated X display: `uv run pytest` — 177 tests passed, including real Tk
  interactions (Tk 9). The 14 UI tests also passed on native Python/Tk 8.6 in an isolated
  environment. Temporary extracted Tk/Xvfb libraries were used without changing the desktop.
- `uv run ruff check .`, `uv run ruff format --check .`, and `git diff --check` passed.
- Regression cases cover optional numbering and preserved saved templates; small-part
  acceptance below height/margin recommendations; thin-part review without file/ID changes;
  rejecting a forced through-cut; add/restore in an empty editor; warning acceptance; and
  refusing implicit acceptance when a display is unavailable.
- C1 is reproduced with a synthetic flange/boss, then checked to constrain the region to
  the boss. A sparse continuation layer with a closed perimeter remains stampable.
- Existing official Prusa fixtures still stamp and retain extrusion conservation and
  byte-identical roof/upper layers. Output lettering intentionally changes with the new
  default template; this is not a byte-for-byte comparison of old and new stamped output.
- Placement/settings screenshots are regenerated from the real Tk 8.6 windows on the
  isolated display. Warning text is checked for clipping at normal window size. The warning example
  is a synthetic 5 × 5 mm solid region, not a physically qualified print.
- Orca's documentation and v2.5.0 slicing-plugin bindings were inspected for the
  [3D direction](roadmap.md#current-direction-orcaslicer-first-prusaslicer-retained).
  Those checks concern the underside utility; the later companion milestone is recorded above.
- Windows behavior and readability of small/edge-adjacent marks still require the checks in
  [Windows handoff](windows-handoff.md) and the pilot checklist.

## v0.4 (2026-10-22): official MK3S presets

**Finding:** the v0.3 parser skipped **every** export from PrusaSlicer's default MK3S print presets.
`0.20mm QUALITY @MK3` (and DETAIL/SPEED/DRAFT) add `M907 E430`/`M907 E538` to the start and
end G-code through a condition on `print_settings_id`. The v0.3 integration check used a
profile with an empty `print_settings_id`, so those lines never appeared. Reproduced with v0.3:
`basemark --check` → `skipped — unsupported setup command M907`, exit 2.

The bundled `PrusaResearch.ini` of PrusaSlicer 2.8.1 was scanned for every command its custom
G-code can emit; the non-motion ones are now accepted (see `PASSIVE`/`SETUP_ONLY` in
`gcode_parser.py`). The presets were then resolved (`scripts/resolve_prusa_profile.py`, with the
real preset names as `*_settings_id`) and sliced by PrusaSlicer 2.8.1's CLI:

| Printer / print preset / filament | Model | v0.4 `--check` result |
| --- | --- | --- |
| MK3S & MK3S+ / 0.20mm QUALITY @MK3 / Prusament PLA, PETG, ASA; Generic PLA, PETG, FLEX | coupon | stamp fits (154–181 moves) |
| MK3S & MK3S+ / 0.10mm DETAIL, 0.15mm QUALITY, 0.15mm SPEED, 0.20mm SPEED, 0.30mm DRAFT @MK3 / Prusament PLA | coupon | stamp fits |
| MK3S & MK3S+ 0.6 nozzle / 0.30mm QUALITY @0.6 nozzle MK3 / Prusament PLA | coupon | stamp fits |
| 0.20mm QUALITY / PLA | holed bracket, 14 mm narrow tab (rotated 90°, full size), Ø50 disc, 30 mm block | stamp fits |
| 0.20mm QUALITY / PLA | 3 copies of the holed bracket | 3 of 3 parts stamped |
| 0.20mm QUALITY / PLA | 9 × 9 mm clip | safe skip: does not fit |
| 0.20mm QUALITY / PLA | 0.6 mm plate (3 layers) | safe skip (new in v0.4): too thin, the roof would be the top surface |
| 0.20mm QUALITY / PLA | bracket + disc + clip on one plate | 2 of 3 parts stamped |

Three of these exports are now regression fixtures (`tests/test_shop_profiles.py`); the frozen
build's smoke test stamps the official PLA export too. The underside SVG previews of the
bracket, tab, disc and plate were inspected. Physical printing is still not implied.

Other v0.4 checks on Linux: 167 tests (88 % statement coverage), Ruff lint and format, both
PowerShell scripts parsed by PowerShell's own parser, one-folder PyInstaller build and packaged
ZIP smoke test (stamp + MK3S stamp + JSON lookup). The UI screenshots in `docs/images/` were
taken from the real windows on a virtual X display with Tk 8.6.

Start-up of the frozen executable on this Linux machine (`--version`, warm):
**0.11 s one-folder vs 0.66 s one-file**. A complete `--check` of the official MK3S coupon
export with the one-folder build took **0.89 s** including start-up; the three-part plate took
1.7 s through `uv run`. Windows timings remain to be measured ([handoff](windows-handoff.md)).

GitHub Actions: every run ended in `startup_failure` with zero jobs because the account has
no Actions billing. The workflows are now manual-only and builds are made locally.

## Executed during implementation (v0.1–v0.3)

Environment: Linux x86-64, Python 3.12.15; desktop interaction also exercised with Python
3.14.7 and Tk 8.6.16 on a virtual X display. The source checkout's managed Python uses Tk 9;
that build only exposed the fixed bitmap font on this machine, so native Tk 8.6 was used to
inspect typography and capture the actual UI screenshots. No desktop configuration was changed.

v0.3 automated run: **132 passing tests, 89% statement coverage**. Coverage is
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
whole file reduced it. Windows one-file extraction and antivirus scanning can add time.
The **under-two-second end-to-end target on shop PCs remains to be measured**.

The locally built one-file executable completed full-process dry runs in **1.36 s** for
the minimal coupon and **1.46 s** for the MK3S-profile coupon, including extraction/startup.
The 36.8 MiB Linux archive passed a separate real write/counter/CSV smoke test. This local
development build was tested on this host; release CI builds Linux on Ubuntu 22.04 for a
more conservative runtime baseline.

## Still to be verified

- **Everything on Windows**: native test run, installer/upgrade/uninstall, the real PrusaSlicer
  hook with the MK3S QUALITY preset, focus of the placement window, the "Not stamped" dialog,
  console-window behaviour, DPI scaling, export timing with Defender. Step by step in
  [Windows handoff](windows-handoff.md).
- The shop's exact Windows/PrusaSlicer versions, print presets and Bambu workflow. PrusaSlicer
  2.8.1 bundles no Bambu profiles; a Bambu export from the shop is needed.
- Manual inspection of exported files in PrusaSlicer G-code Viewer on the shop PC.
- All physical tests: legibility, bead/ooze effects, bridging, adhesion, top-surface effect,
  mechanical and mating surfaces, failed-print sorting. Use the
  [pilot checklist](pilot-checklist.md) and [lab validation plan](lab-validation.md).
- The legacy G-code hook still excludes network counters, proprietary Bambu
  commands/packaging, Orca G-code dialects and arc fitting. The new pre-slice Orca companion
  has its own tested project boundary and limitations, recorded above.
