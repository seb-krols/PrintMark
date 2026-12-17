# PrintMark / BaseMark

**Material identity, printed in.** BaseMark is a PrusaSlicer post-processor that stamps the
filament type into the **bottom layers** of every print, for example `(PETG)`.
Numbering is optional: set the stamp template to `({material}) {id}` to print `(PETG) A042`.
The text is recessed into the underside, so even a failed print that kept its
base still says what it is made of when it reaches the recycling bin.

Built at the UBC IGEN 3D Print Shop by Sebastians Krols. PrintMark is the repository;
BaseMark is the application.

## Orca 3D preview

A new local editor places recessed or raised material text on 3D model surfaces **before
slicing**: flat, vertical and inclined faces, and curved surfaces such as cylinders, domes
and fillets, where the text is projected onto the surface. It shows a Boolean solid preview and exports native
Orca parts in a new 3MF project. The source stays unchanged.

```bash
uv run printmark-3d --demo
uv run printmark-3d /path/to/model.stl
uv run printmark-3d /path/to/orca-project.3mf
```

This is the 0.10.0a2 preview, branching from 0.4; the separate 0.9.x legacy work is not
included. Source and portable build recipes include the 3D editor with local draft recovery.
Native Windows/macOS 3D builds remain unqualified. Read the [3D editor guide](docs/3d-editor.md) for supported project types,
text-editing persistence limits, real-slicer checks and the path to a distributable product.
Physical print qualification remains future work.

![Offline 3D editor showing one reviewed mark on a two-object project](docs/images/editor-two-object-review.png)

## Prusa underside hook

Use the separate `basemark` entry point for plain-text PrusaSlicer G-code. It modifies the
temporary export from the slicer and records the job in local counter and CSV files.
See [counter and audit recovery](docs/recovery.md) for the hook and
[installation compatibility](INSTALL.md) for the existing 0.9.x pilot.

![Placement window: every part on the plate gets a stamp, shown as read from below](docs/images/placement.png)

> **Legacy underside status: v0.4 lab pilot foundation.** Real PrusaSlicer 2.8.1 output from the official
> `Original Prusa i3 MK3S & MK3S+` / `0.20mm QUALITY @MK3` presets (PLA, PETG, ASA, FLEX, every
> MK3 layer-height preset, 0.6 mm nozzle) is tested and stamps. Native Windows builds and
> physical printing are **not yet qualified**. See [what still needs Windows](docs/windows-handoff.md)
> and the [print-shop pilot checklist](docs/pilot-checklist.md).

![Layer diagnostic showing retained paths and omitted extrusion on a synthetic coupon](docs/images/underside-toolpaths.png)

The placement window can show actual layer paths and the unchanged control. For a saved
SVG from a disposable export, use `--check --mode auto --preview-output preview.svg
--preview-layer 1`. Add `--preview-original` for the control. **Ctrl+Tab** changes the
selected stamp while the canvas has focus.

## How it works

1. PrusaSlicer exports a job and runs BaseMark on the temporary G-code file.
2. BaseMark reads the selected filament type, finds the first-layer footprint of **each
   separate part** and the area that is solid through the stamp depth plus a roof layer.
3. A placement window shows the stamps **from below** (as you will read them). Drag, resize,
   rotate, add or remove them, or press **Enter**. Recommended text height and edge margin
   produce warnings, which print shop managers can accept. Small or thin understood jobs
   still open the editor, even when no stamp can be placed automatically.
   In automatic mode there is no window and the configured recommendations remain limits.
4. BaseMark removes the extrusion under the mirrored lettering in the first 1–3 layers,
   writes the file atomically, advances the counter and appends a CSV record.

Anything uncertain is a **safe skip**: the export continues **unchanged** and no ID is used.
In interactive mode a dialog tells the operator why ("Not stamped: …").

## Quick start (print shop, Windows)

1. Install BaseMark from the Windows installer (see [INSTALL.md](INSTALL.md); no Python needed).
2. Open **BaseMark Settings** from the Start menu. Give the PC a unique prefix (`A`, `B`, …).
3. Under **PrusaSlicer setup**, click **Copy command** and paste it into PrusaSlicer:
   *Print Settings → Output options → Post-processing scripts* (Expert mode). Save the preset.
4. In PrusaSlicer, export plain `.gcode` (binary G-code **off**, arc fitting **off**).
5. Slice the [test coupon](examples/basemark-coupon.stl), place the stamp, export, and inspect
   the result in PrusaSlicer's **G-code Viewer** before printing.

Follow the [pilot checklist](docs/pilot-checklist.md) for the first day of shop testing.

## Day-to-day use

| Task | How |
| --- | --- |
| Stamp a job | Export as usual; the placement window opens. **Enter** applies, including visible height/margin warnings. |
| Skip one job | **Skip label** / **Esc**. Nothing changes and no ID is used. |
| Skip one part on a plate | Click its stamp, then **Remove** / **Del**. |
| Fine adjustment | Arrow keys move 0.5 mm (Shift: 2 mm), **R** rotates, **+/−** resizes, **Ctrl+Tab** selects the next stamp when the canvas has focus. |
| Print an ID | **Settings → Stamp → Label template**: use `({material}) {id}`. Saved templates are preserved on upgrade. |
| Identify a numbered part | **Settings → Find part**, type the printed ID. `?` stands in for an unreadable character (`A0?2`). |
| Back up the records | **Settings → Identity & records → Back up records…** (ZIP of settings, counter and log). |
| See what happened | **Settings → Diagnostics** shows the last export result. |

![Find a part from its printed ID](docs/images/find-part.png)

Material-only stamps do not uniquely identify a job. An internal ID is still recorded for
each stamped export; include `{id}` in the template if staff need to look up a physical part.
Part lookup is forgiving: an exact match wins, otherwise IDs that differ only in case or
leading zeros are listed with a note. Each PC keeps its own CSV, so search on the PC whose
prefix is printed on the part (or a copy of its log with `--log-file`).

## What is supported

| Supported | Safe skip (export unchanged) |
| --- | --- |
| PrusaSlicer plain-text G-code; PrusaSlicer comments for layers, features and widths | Binary `.bgcode`, `.gcode.3mf`, arcs (`G2/G3`), firmware retraction, volumetric E |
| One extruder and one filament type | Multi-material/tool changes, colour changes (`M600`) mid-print |
| Relative or absolute E, `G90/G91`, `G92 E` | Sequential "complete objects" printing, vase mode |
| Every separate part on the plate, up to 24 (same text on each) | Sparse bottoms; auto mode skips parts below the configured limits |
| Official Prusa printer start/end G-code (`M907`, `M572`, `M593`, `M862.x`, …) | Unknown commands. Each check lists **all** of them at once. |
| A stamp needs solid layers through its depth, a solid roof **and** a layer above the roof | Parts too thin: the roof would be the visible top surface |

Unknown **non-motion** M-codes from a reviewed printer profile (for example a Bambu layer
notification) can be allowed in **PrusaSlicer setup → Extra allowed M-codes**. Motion,
mode, tool, filament and conditional-execution codes can never be allowed.

This is **toolpath subtraction**, not reslicing: no retractions or bridge planning are added.
The bead width and ooze soften the lettering; readability, adhesion and roof quality must be
measured on real prints ([lab validation plan](docs/lab-validation.md)). Material text is
not a claim of ISO certification. A label is only as accurate as the selected filament profile.

Managers can resize below the recommended minimum (down to the 0.1 mm positive geometry
bound, which is not a readability guarantee) and place inside the suggested margin. The
window shows **Apply with warnings**. Solid coverage through the recess and roof, continuing
material above the roof, and non-overlapping stamps are still required. A part without that
coverage opens for inspection but cannot be stamped at the current depth; reduce depth in
Settings and export again. Unsupported G-code is still exported unchanged.

See an [example of manager-accepted warnings](docs/images/placement-warnings.png).
The [OrcaSlicer-first 3D roadmap](docs/roadmap.md#current-direction-orcaslicer-first-prusaslicer-retained)
compares integration options. The new companion supports an initial Orca 3D workflow;
the existing G-code post-processor remains PrusaSlicer-only.

## Settings

The settings window writes `config.toml`. Precedence: **defaults → config file → filament
notes → command-line options**. A commented example is in [examples/config.toml](examples/config.toml).

![Lab settings](docs/images/settings.png)

| Setting | Default | Meaning |
| --- | --- | --- |
| `enabled` | `true` | Master switch |
| `mode` | `"interactive"` | Placement window, or `"auto"` (never asks) |
| `template` | `"({material})"` | Must contain `{material}`; `{id}`, `{date}`, `{prefix}` optional |
| `text_height_mm` / `min_text_height_mm` | `6.0` / `4.0` | Cap height / recommended minimum; managers can shrink further in interactive mode |
| `layers` | `2` | Recess depth, 1–3 layers |
| `margin_mm` | `2.0` | Suggested distance from edges and holes (0–20 mm); warning in interactive mode, limit in auto mode |
| `stamp_all_parts` | `true` | Stamp every separate part; `false` = largest part only |
| `notify_skips` | `true` | Interactive mode: explain a skipped export in a dialog |
| `counter_prefix` | `""` | Unique per slicing PC |
| `counter_digits` / `counter_next` | `3` / `1` | Zero padding (never truncates) / lower bound for the counter |
| `counter_file` / `log_file` | `""` | Default `counter.json` / `log.csv` beside the config. `%VAR%` and `~` expand. **Local disk only.** |
| `material_map` | `{}` | Aliases, e.g. `{ PET = "PETG" }` |
| `label` | `""` | Explicit material override |
| `allowed_commands` | `[]` | Reviewed non-motion M-codes, e.g. `["M991"]` |

Config locations: Windows `%APPDATA%\BaseMark\config.toml`; Linux/macOS
`~/.config/basemark/config.toml`; any OS `--config PATH`. Filament notes may contain a line
such as `basemark: layers=2; size=6; label=PETG` for per-filament settings.

## Records and recovery

Every stamp appends a CSV row: ID, UTC time, material, final file name, object names,
computer, layers, smallest text height, removed filament and the output SHA-256. Before the
G-code is replaced BaseMark checks that the CSV is readable and that the ID is unused, so a
lost counter cannot silently reuse a logged ID. A journal recovers an export interrupted
between replacing the file and writing the record; see [recovery](docs/recovery.md).

![Diagnostics: last export, profile check and recovery](docs/images/diagnostics.png)

## Command line

```sh
basemark job.gcode                            # what PrusaSlicer runs (file is the last argument)
basemark --check job.gcode                    # compatibility check: no change, no ID (exit 2 = cannot stamp)
basemark --mode auto --dry-run --preview-output stamp.svg job.gcode   # SVG of the stamps
basemark --lookup A042 [--json]               # find a part; ? = unreadable character
basemark --backup D:\BaseMarkBackups          # ZIP of settings, counter and log
basemark --recover-from final.gcode           # finish an interrupted audit
basemark --dump-env job.gcode                 # save the slicer's relevant settings (no stamp)
basemark --off job.gcode                      # per-job opt-out, even with a broken config
basemark --settings | --demo | --help
```

Skips exit 0 so a label never blocks a print export. Invalid command-line syntax exits non-zero
so a broken hook is visible. `--dump-all-env` writes every `SLIC3R_` variable and **may contain
printer-host credentials**.

## Development

```sh
uv sync --extra dev
uv run pytest            # 167 tests; Tk tests skip without a display
uv run ruff check . && uv run ruff format --check .
uv run basemark --demo
uv run pyinstaller --noconfirm --clean packaging/basemark.spec   # one-folder build in dist/BaseMark
```

Python 3.11+ with Tk. Regression fixtures are real PrusaSlicer 2.8.1 exports; regenerate them
with `scripts/regenerate_fixtures.py` (the official MK3S presets are resolved by
`scripts/resolve_prusa_profile.py`). `scripts/generate_shapes.py` writes extra test models
(holed bracket, narrow tab, disc, thin plate, small clip). Read the
[architecture notes](docs/architecture.md) and [verification record](docs/verification.md).

The Windows installer is built locally on a Windows PC with `packaging/build_windows.ps1`;
see the [Windows handoff](docs/windows-handoff.md). The repository does not rely on GitHub
Actions (no CI minutes); the workflow files are manual-only.

## Repository layout

```text
src/basemark/      the application: G-code parser/writer, geometry, placement, counter, UI
tests/             pytest suite; tests/fixtures/ holds real PrusaSlicer exports (do not print)
packaging/         PyInstaller spec and entry points, Windows build/installer/install test,
                   release packaging and smoke test
scripts/           developer tools: fixture regeneration, PrusaSlicer profile resolver,
                   test-model generators
examples/          test coupon STL, commented config.toml, lab results sheet
docs/              user and engineering documentation (index: docs/README.md)
licenses/          third-party runtime licences shipped with the builds
.github/workflows/ manual-only CI, Windows installer and release workflows (not run by default)
```

## Licence

MIT for project code. The bundled, unmodified Lato Bold font keeps its
[SIL Open Font License](src/basemark/assets/OFL.txt). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Roadmap and possible extensions: [docs/roadmap.md](docs/roadmap.md).
