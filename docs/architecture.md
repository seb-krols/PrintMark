# Architecture decisions

## 3D companion boundary

The new `printmark-3d` entry point is separate from the underside G-code writer. Its
immutable mesh/placement core (`model3d.py`) uses vector text and double-precision Manifold
Boolean operations for solid containment and a real cut/union preview. `project3mf.py`
copies Orca projects and upserts native positive/negative volumes; `editor3d.py` exposes a
loopback-only session to a vendored Three.js view. No external asset host or printer API is
required. Original mesh files and triangle painting are preserved in project exports.

This is a deliberate extension beyond the old brief's no-new-dependencies/Tk-only limits.
The existing Tk utility stays in place; the new 3D surface editor needs a 3D-capable view and
solid kernel. Numerical geometry code is independent of both interfaces and can support a
future native Orca adapter and a separate Prusa project adapter. See the
[3D editor guide](3d-editor.md) for persistence limitations, tested boundaries and licensing.

## A local desktop post-processor

BaseMark should be a small native utility launched by the slicer. The workflow does not need
a browser, an application server, authentication or a hosted database. Keeping material
selection inside PrusaSlicer avoids another source of truth about what filament will print.

| Choice | Decision and trade-off |
| --- | --- |
| Python 3.11+ | Readable interpreter and geometry code; distributable as native executables. Native bindings do the expensive polygon work. |
| Shapely 2.x / GEOS | Buffer actual deposited paths, retain holes, intersect layers, and split line segments. No convex-hull approximation. |
| fontTools + bundled Lato Bold | Stable outlines across computers; no installed-font dependency for the actual printed stamp. Curves are flattened to 0.008 mm. |
| Tkinter / ttk | Native windows with a canvas; small dependency footprint. Limited visual polish compared with Qt, adequate for a focused export decision. |
| TOML | Hand-editable configuration with an explicit precedence chain and strict validation. |
| filelock + atomic JSON journal | One local counter with recoverable G-code/log commits. SQLite alone cannot atomically commit a separate G-code file. A small journal makes that failure boundary explicit. |
| CSV | Portable audit records that a lab lead can inspect in a spreadsheet. Written via atomic replacement to avoid partial rows. |
| PyInstaller (one folder) | Native Windows/macOS/Linux builds from `packaging/basemark.spec`. The console hook and the windowed settings app share one `_internal` runtime; no per-export unpacking to `%TEMP%`. A console may briefly appear on Windows; the windowed exe accepts the hook arguments as an alternative. |
| pytest + real slicer fixtures | Compare motion and E conservation; test skips, interrupted writes, locking, configuration and the actual Tk interaction model. |
| uv lockfile | Dependency versions and wheel hashes fixed for CI. This does not make OS-native binaries bit-reproducible. |

Rust would offer fast parsing and a small runtime, but implementing and distributing the
font/geometry/UI stack would cost substantially more for this pilot. Qt/PySide would be
reasonable if the application grows into a multi-pane lab manager; it is unnecessary for
two focused dialogs. Electron/Tauri or a web service would introduce a separate runtime or
local-server boundary without improving the slicer hook.

## Motion model

The parser interprets **the complete file** and rejects uncertain commands; the export path
only retains move records for the stamped layers plus the roof. This reduces memory and
allocation cost without trusting an unvalidated tail. It tracks XYZ modes, E modes, resets,
features, wipe regions, layer Z and extrusion widths. Known pre-layer purge moves are preserved.

The original spec's cumulative absolute-E subtraction conflicts with byte-identical upper
layers. BaseMark instead emits split moves and then `G92 E<original endpoint>` for each
modified absolute-E move. That command resets a logical coordinate; it does not push filament.
Later original commands, including retracts and E-mode switches, remain unchanged.

Commands outside motion/mode handling are accepted only from an explicit list of
non-positional codes (`PASSIVE`, plus `SETUP_ONLY` before the first layer). The list was
derived from every command PrusaSlicer 2.8.1's bundled Prusa profiles can emit; for example the
MK3 QUALITY presets' `M907` motor-current lines. Unknown commands are collected so that one
check reports all of them. A lab may add reviewed **M-codes** (`allowed_commands`); a fixed
deny-list refuses E-mode, offset, levelling, filament, macro, conditional (`M62x`) and tool
codes, and G-codes cannot be added at all.

`G90/G91` invalidate our knowledge of E mode until explicit `M82/M83`. Prusa MK3 firmware
leaves E mode intact, whereas other firmware versions/dialects have different behavior.
Requiring an explicit mode prevents a cross-firmware assumption.

Arcs and firmware retraction currently skip the file. Linearization would need tolerances,
plane selection, full-circle/radius handling and new tests. It is deliberately deferred.

## Geometry and physical limits

Only annotated part extrusions contribute to the footprint. Skirt/brim/support/wipe/purge
paths are excluded. Each separate first-layer island (up to the 24 largest) is treated as a
part and auto-placed independently. Automatic mode enforces the configured minimum height
and margin; interactive mode first tries those recommendations, then offers a smaller stamp
or reduced margin with visible warnings for manager acceptance. Jobs with no eligible region
still open an empty editor for inspection. Islands that join above the first
layer (a part with two feet) may therefore get two stamps with the same ID. Every stamp's full
rectangle must fit solid deposited coverage through depth N plus a roof in layer N+1,
and stamps may not overlap. The region is intersected with the filled exterior outlines of
layer N+2, so a thin flange beneath a taller boss is not offered as stampable merely because
the boss touches it somewhere. Filling those outlines avoids treating sparse infill stripes
as isolated safe strips. Known limitation: this does not detect a blind pocket opening from
the top and reaching that continuation layer; it is not a complete solid-model thickness test.

The default text is `({material})`. `{id}` remains optional in the template; internal IDs,
the counter and CSV records still track stamped exports. Existing saved templates are kept.
Interactive placement validates against the physical region with zero extra edge margin.
The configured margin is separately drawn and checked for warnings, as is text below the
recommended minimum. Auto mode and dry runs remain conservative. A missing display cannot
implicitly approve relaxed placements; the interactive export stays unchanged instead.

Text outlines are mirrored in machine X. The UI mirrors the **entire scene** into an underside
view, so holes, dragging and text stay in agreement. Rotations happen in machine coordinates.

The auto-placer searches the pole of inaccessibility, centroid, representative points and a
bounded grid; it ranks valid positions by rectangle-to-boundary clearance. It is a heuristic,
not a proof of globally optimal placement. It shrinks in 0.5 mm steps, with the exact minimum
as a final candidate. A difficult concave surface may be skipped even if some placement exists.

The removed geometry follows extrusion **centerlines**. A physical bead has width and residual
pressure; it will not perfectly match the vector glyph. Layer N+1 retains its original speed,
fan and bridge strategy. Font thickness can grow beyond an easy bridging span at large sizes.
These are reasons to measure physical results, not claims that a nominal six-millimeter font
guarantees readability or negligible mechanical change.

## Failure and identity model

Before replacement: read the file, validate settings/profile, parse, find a fit, allow the
operator to decide, generate output, and check that input bytes have not changed. Then:

1. Hold a per-counter OS lock. After placement, acquire the CSV lock, validate its structure
   and check that the proposed ID is unused. Persist a journal with old/new hashes, ID and CSV record.
2. Write a same-directory temporary G-code file, flush/fsync, and atomically replace the input.
3. Write the CSV atomically, advance the counter, and clear the journal. Hold the CSV lock
   from the unused-ID check through the commit; nested recovery reuses that same lock object.

The counter increments after file replacement. Recovery checks hashes to distinguish an
uncommitted replacement from a committed one. If the slicer has already deleted a temporary
file, the operator must reconcile it; an uncertain ID is never automatically reused. A failure
after replacement is reported as **stamped, audit pending**, not “unchanged.”

Saving settings opens the counter without recovery: a pending journal is only completed by
an export or an explicit Diagnostics recovery, and Next ID cannot change while one is pending.
Completing a journal never lowers the counter. On Windows the final `os.replace` is retried
for about two seconds because antivirus scanners briefly hold new files; a file that stays
locked (for example `log.csv` open in Excel) is reported as "stamped, audit pending". Counter
and log paths on UNC shares or mapped network drives are refused before any change.

Holding the counter lock while a popup is open prevents concurrent previews from showing
the same ID. Another export using that counter skips promptly instead of blocking indefinitely.
Assign one prefix per PC. Network filesystem locking/rename guarantees are not qualified.

## Source checks

- [Prusa post-processing documentation](https://help.prusa3d.com/article/post-processing-scripts_283913):
  temporary file path, uppercase environment, final filename and preview limitations.
- [Prusa firmware source](https://github.com/prusa3d/Prusa-Firmware/blob/MK3/Firmware/Marlin_main.cpp):
  G90/G91 and M82/M83 behavior; coordinate reset semantics.
- [Shapely manual](https://shapely.readthedocs.io/en/stable/manual.html): buffer, union, containment, polylabel.
- [fontTools BasePen](https://fonttools.readthedocs.io/en/latest/pens/basePen.html): outline traversal.
- [PyInstaller usage](https://pyinstaller.org/en/stable/usage.html): native platform builds and one-file behavior.
- [GitHub runner images](https://github.com/actions/runner-images): supported release-build targets.

These decisions were checked against available documentation during implementation. The
actual hook was also exercised using PrusaSlicer 2.8.1; the lab's installed version remains to
be recorded. No “first ever” or novelty claim is made without a separate prior-art review.
