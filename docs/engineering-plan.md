# PrintMark engineering review and implementation plan

> Historical plan for 0.10.0a2. In 0.10.0b1 the preview was merged with 0.9.x, which settles
> B1: there is one product and one installer, and no separate pilot to protect.

Reviewed 2026-12-12 on `printmark-3d-preview`, commit `f3a5c01`, two commits past `v0.10.0a1`. Paths below start at the repository root, with Python module names relative to `src/basemark/`. This is an engineering assessment and proposed work. Checkboxes track future implementation.

## Recommendation

Keep the Orca-first direction in [the roadmap](roadmap.md). Make the offline companion reliable enough that an operator can tell **which objects will change, which material the text represents, and whether the file can still be edited**. Prioritize recessed marks and the existing native 3MF volume path. Keep raised and curved marks available for evaluation with explicit limits. Maintain the Prusa hook separately. Defer a full Rust rewrite, an Orca fork, automatic 3D numbering and new slicer adapters.

The fastest useful milestone is a two-object project where the operator marks A, undoes it, marks B, exports, reopens, and finds exactly B marked. Repeat with an interrupted preview and a recovered draft. Today an invisible mark on A can survive that sequence. This is more consequential than a slow preview.

### What the evidence covers

- **Run** on Linux with the existing Python 3.12.15 environment. `.venv/bin/python -m pytest -q -rs` returned 241 passed and 1 skipped in 40.43 s. `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` passed. The skipped test was the real Orca import, re-save and slice contract. No Orca executable was configured. Tests exercise the HTTP API and Tk, but do not drive the Three.js UI.
- **Reproduced** below means a focused in-memory check using existing modules and synthetic cases. **Inspection** means the behavior follows from source or repository history. Proposed user flows still need end-to-end tests. Visual review used the editor source, CSS and the existing [warning screenshot](images/placement-warnings.png). No live browser, native Windows/macOS, physical printer or fresh slicer qualification was performed.
- [The previous brief](improvement-brief.md) describes `c486286`. Reuse individual ideas after checking HEAD. C1's flange intersection, the blind-pocket documentation and Windows replacement retry already exist. C2–C4 still need attention. Its exclusion of Orca is superseded by the roadmap. Do not replay its checklist wholesale.
- Preserve the strict interpreter, untouched source projects, exclusive CLI outputs, mesh identity checks, native Boolean validation, local-only assets, journal-before-replace order, exact-hash recovery and duplicate-ID guards. The fixtures and separate recovery snapshots are valuable regression controls.

## Delivery order

| Milestone | Work | Exit condition |
|---|---|---|
| 1 · Trust the output | A1–A5, with B1–B2 before distributing the hook | No silent extra marks, guessed filament, below-bed additions, or false success |
| 2 · Preserve projects | C1–C4 | Realistic multi-part masters reopen, unrelated data survives, recovery failures are visible |
| 3 · Make review usable | D1–D3, B3–B4 | Operator can inspect, correct and explain every marked or skipped object |
| 4 · Reduce latency | E1–E3 | Comparable before/after traces, identical accepted geometry, bounded work |
| 5 · Qualify a build | F1–F3 | Versioned package, documented evidence and explicit unsupported cases |

Start baseline measurement and fixture collection alongside milestone 1. Land independent changes separately. A1 defines the contract for A2, C2, D1 and E2. A3 and A4 can proceed independently. A5 precedes reusable warning overlays. B and F gates apply to any bundle that includes BaseMark. P0 items block shop use of the affected path. P1 items block broader pilot rollout. P2 items improve usability or cost after correctness.

## A · 3D output integrity

### [x] A1 · P0 · Make the reviewed set the exported set

**Inspection.** In `assets/editor3d/editor.js`, a successful preview updates `project.marks`. Undo to an empty placement clears the overlay but never removes that entry. In `editor3d.py`, preview also writes `server.pending` and export silently loops through the other pending objects. Only the active object's overlay and warnings are visible. Exported marks live in a third place, the manifest. There is no explicit removal operation. Invalid changes can leave an older valid mark eligible for export.

1. Add a failing two-object regression in `tests/test_editor3d.py` using the existing pending-placements setup. Drive the browser sequence in F1 as well. Include A with warnings, B valid, A undone, A invalid and A already present in a reloaded master.
2. Define one per-object working record with a stable object ID, base mark, current intent (keep, replace, remove or absent), validation revision, warnings and dirty state. Separate the last recoverable snapshot from current export eligibility. Undo, redo, clear, object switch, reload and recovery must use the same transition rules. Preserve object history across selection changes.
3. Have preview validate a candidate. Commit only current accepted changes to the draft. Represent deleting a saved mark explicitly. In `project3mf.py` remove only the verified owned resource, component, part and manifest entry together. Refuse a shared or ambiguous reference. Undoing a new placement restores absence. Undoing an edit restores its prior mark.
4. Send a complete versioned export intent, including unchanged and removed objects. Validate all included objects against one project snapshot, return a review summary, and require that exact revision on export. Block unresolved invalid edits until corrected or explicitly discarded. Allow exporting only removals. Reopen the archive and compare owned IDs, operations, text, hashes and transforms with the reviewed set before returning bytes.

**Pass** when the panel, draft after restart and exported archive agree for each sequence. No warning can disappear by selecting B. Repeated export creates no duplicate parts. A failed export preserves the editable state.

### [x] A2 · P0 · Prevent stale actions and cross-tab changes

**Inspection.** The browser checks a revision after preview returns, after the server has mutated its state. Fit, import, recovery and export lack equivalent checks. A late Fit can change another object's height. Export reads mutable `active` and `project` after awaiting and always schedules another preview, which can replace an error. The server lock serializes work but does not express user intent.

- Issue a project generation on open/recover and a monotonically increasing draft revision. Check both under the lock before publishing changes. Use a conflict response for stale edits with a reload option. Bind requests to captured object, fingerprint, input revision and filename. Make identical model reloads distinct generations. Either serialize open/recover actions or reject older completions before replacing the active project.
- Coalesce edits to one running and one latest preview. Cancel obsolete fetches and discard stale successes **and errors** on both sides. Export a fixed snapshot, prevent duplicate clicks, persist failed or interrupted download status and offer retry. A browser download can be described as requested, never confirmed saved.
- Test delayed Fit followed by selection, reversed preview completions, two tabs editing one revision, open during export and a dropped response. Assert that the latest accepted intent, filename and recovery file stay consistent. Gate Export and Save placement on a matching successful validation.

### [x] A3 · P0 · Stop assigning PLA to unknown models

**Reproduced.** `Project.__init__` sets PLA when project settings are absent, including STL-derived projects. `loadScene` turns it into printable text. One listed filament is a suggestion, multiple types produce a blank, and the material field is separate from restored stamp text. Editing material overwrites custom text. `Stamp` also defaults to `(PLA)` for incomplete scripted input.

- Return a per-object material suggestion with provenance (demo, single project filament, verified assignment, manual or unknown). Leave STL and missing/ambiguous assignments unconfirmed. Reserve sample PLA for demo. Resolve object and part overrides only for fixture-backed Orca dialects. Flag mixed or painted objects when attribution is uncertain.
- Separate linked material text from custom text. Store that choice and confirmation with the working record. Changing filament refreshes linked text, preserves custom text and flags conflicts. On a legacy master, show the saved literal and ask for confirmation if provenance is missing. Require an explicit text field in external placement requests. Keep intentional custom labels possible.
- Test STL, missing settings, one PETG spool, multiple spools, conflicting part assignment, switching objects, editing custom text, CLI omission and recovery. No production input acquires PLA by fallback. Export review shows the final literal for each object.

### [x] A4 · P0 · Check raised geometry in plate coordinates

**Reproduced.** On `demo_project()`, object 2, face 0, anchor (40, 30, 0), raised default 0.4 mm text, `compile_stamp` produced a solid with minimum Z of −0.4 mm and no warnings. This establishes an out-of-plane result. How Orca handles it needs a real slice.

- Add project-level validation shared by preview, Fit, scripted export, recovery and multi-object export. Compare the **finished solid** against the original in build coordinates. Reject newly introduced penetration below the plate beyond an explicit numeric tolerance. Keep the source transform unchanged. Show the amount and suggest recessing or selecting a different face.
- Check new raised volume against other printable objects on the same plate using bounding boxes then solid intersection on candidates. Distinguish existing overlap from a new collision. Reject ambiguous plate membership until supported. Warn about downward-facing relief and unknown printer bounds. Do not claim supports or printable area have been checked without profile evidence.
- Test top, underside, sloped side near Z=0, rotated/scaled builds, two nearby parts, an unrelated plate and legal edge contact. Confirm the validation uses the result rather than the cutter's deliberate overlap. Include a real slice comparing contact area to a control.

### [x] A5 · P1 · Make Fit and thickness claims accurate

**Inspection.** `model3d.py:fit_height` uses bisection on a non-monotone predicate, tests hundredths then floors to tenths without checking the returned size, and infers edge clearance from the English phrase “2 mm”. The UI and guide promise the largest fit. Curved prisms scale penetration by local slope while the remaining-wall estimate subtracts a constant from a ray distance along the projection direction.

- Return structured findings with code, severity, measurements, units and sampling location. Use codes for Fit and localize copy separately. Choose a “Suggested fit” contract with bounded search on integer tenths, prefer clearance and slope, revalidate the exact returned candidate, and report no suggestion when the budget expires. Preserve specific fatal errors such as stale mesh or empty text. A guaranteed maximum requires checking all larger candidates.
- At each curved sample compare the wall ray and actual buried depth in the same frame, including slope scaling and overlap. Report the lowest sampled remaining distance with its location. Keep the solid containment check independent. Avoid claiming a global minimum. Check whether projected rays hit a disconnected foreground surface instead of the selected patch.
- Cover a narrow hole with disjoint valid size ranges, threshold rounding, changed warning wording, invalid text, a thin curved shell, two stacked surfaces and a stepped face. Every suggestion must pass the normal validator. Verify the reported limiting sample against analytical shapes.

## B · PrusaSlicer hook and workstation records

### [ ] B1 · P0 · Separate the preview from installed pilots

**Inspection.** The local tag `pilot-0.9.1-2026-10-31` at `306fad7` uses the same BaseMark config directory and default counter/log names. Its `notify`, `every_part` and `warn_unstamped` keys are unknown to this branch's `config.load_settings`. Its changelog reports physically filled lettering with earlier paths and describes a different cutout writer. HEAD's `gcode_writer.rewrite` still traverses the lettering with extrusion omitted. This is a plausible print-quality risk here, not a measured print failure on HEAD. The tag also describes different licensing and product features.

- Inventory both releases' entry points, install location, preset command, settings, journal, CSV and backup formats. Compare via `git show pilot-0.9.1-2026-10-31:CHANGELOG.md` and targeted diffs. Document compatibility in `INSTALL.md`. Keep the preview side-by-side or distribute a 3D-only bundle until compatibility is proven. Keep any new data location discoverable and preserve existing recovery paths.
- In disposable directories test old config, pending transaction, nonempty CSV and same prefix. Detect incompatible state before writes, explain which app owns it, and support explicit backed-up migration only after a field-by-field mapping is approved. Never silently reset the sequence or fork a live prefix across two counters. Verify rollback opens the original data unchanged.
- Compare newly sliced coupons, toolpath crossings, minimum strokes, filled counters in B/8/0 and actual legibility before promoting the hook. Treat the other tag as evidence. Do not merge its implementation, licensing, quotas or background services as part of this plan.

### [x] B2 · P0 · Prove each claimed stamp affects the intended paths

**Reproduced.** With `tests/conftest.py:coupon()` at 0.4 mm spacing, a 0.1 mm “I” at (50, 20.2) fits between rows. Alone it produces no edits. Combined with a 6 mm “I” at (20, 20), the two-layer rewrite succeeds with 30 changed moves. `service.process` counts placements and `popup.draw` calls that number parts. Two stamps on one island can also inflate the count.

1. Keep stable island IDs and each placement's geometry through validation and rewrite. Track positive removed extrusion per placement and requested layer, including cases where one move crosses multiple stamps. Account for output rounding. Count distinct affected islands separately from stamp count.
2. Disable Apply for a zero-effect stamp and name the object and layer. In automatic mode omit explicitly rejected placements with a reason or skip the job when uncertain. Never silently report success for them. Keep manual height and margin warnings overridable where actual coverage exists. Add a separate feature-width warning for partial glyph loss.
3. In `footprint.placement_surfaces`, the filled exterior above the roof masks a top-open pocket. A synthetic fourth layer with only a rectangular perimeter reports the center safe despite no deposited path there. This is the documented tradeoff for sparse infill. Add paired real pocket and sparse-interior fixtures. Use explicit perimeter nesting and roof top-skin annotations where reliable. Where a pocket cannot be distinguished, exclude the uncertain region or safely skip. Require review of behavior changes against the real fixture set.
4. Add replay tests in `test_gcode.py`, `test_geometry.py` and `test_service.py` covering the two I's, differing row alignment by layer, multiple stamps on one island, 25 islands, a boss and pocket, unknown deposition features and malformed mode lines with parameters. Check untouched upper layers and nonpart moves, XYZ and logical E at original boundaries, extrusion accounting, and unchanged bytes/ID/log on rejection. Do not broaden command acceptance to pass fixtures.

### [x] B3 · P1 · Make settings and audit recovery robust

- `settings_ui.py:__init__` loads settings before a repair UI can appear. Offer a read-only error screen with file location and parse reason, copy-to-backup and explicit repair. Detect foreign-version files separately. Never auto-save defaults over unreadable files.
- `read_next` populates a number that `save` later treats as intentional. Track whether the operator actually changed it. Under the counter lock refresh untouched values, reject explicit decreases, and handle counter path changes independently. `counter.reset` currently precedes `save_settings`. Separate advancing an ID into a confirmed action or make partial failure recoverable. Test another export while Settings stays open, a failed settings write and a pending audit.
- `Settings.validate` accepts non-ASCII literals such as 🔥{material} that `text_polygons` rejects. Validate literal characters and impossible lengths on save, show a sample expanded label, and validate the actual expanded value before placement. Check map outputs, variable ID growth and the 80-character boundary.
- Validate the complete pending journal schema before recovery, including field types, row keys, digest formats, absolute paths and a sane next value. Retain legacy readers and unknown newer states unchanged. Add fault tests for damaged pending data, a locked CSV, ambiguous target and interrupted audit commit. A write whose final state cannot be determined must report “verify output” and preserve its journal. Diagnostics should distinguish skipped, failed, committed and pending.

### [x] B4 · P2 · Make the underside view explain the toolpath

- In `popup.py` replace the generic heading with actual job, material and view orientation. Label the audit ID as internal when omitted from printed text. Add an island list with reasons (too thin, too small, beyond limit, removed) and a per-island restore action. Keep the mirrored underside orientation explicit. Use an adaptive 1/2/5 scale bar short enough to fit small parts.
- In `preview.py` and the popup offer an optional layer view of **actual edited paths**. Separate retained extrusion, omitted extrusion travel and outer bounds by line style and legend. Toggle layers 1 through the roof and show an unchanged control. Mark the view as a toolpath diagnostic. Match the writer's intervals exactly.
- Cache static canvas layers and transformed glyphs, coalesce pointer events with Tk idle callbacks, update only dirty stamps and compute bounds once per change. Test Tab navigation, Enter with warnings, Escape, overlap correction, 150% scaling and a crowded plate. Compare a known asymmetric word and hole orientation between SVG and popup.

## C · Project fidelity and recovery

### [x] C1 · P0 · Validate ownership and project structure before replacement

**Inspection.** `Project._objects` checks a generated volume's hash and subtype, but walks build items rather than validating every manifest key against a unique owner. An externally changed base can leave an old mark on an inactive object. Checking a stored volume hash alone does not prove that the saved editable parameters describe that volume. External resource lookup and root component path handling differ.

- Index package models by normalized package path and resource ID. Validate root and external units, required extensions, unique resource/config IDs, references, build flags and plate membership. Resolve relative paths consistently against the referring model. Reject unsupported or ambiguous layouts with a precise reason. Preserve untouched archive entry payloads.
- Require a bijection between manifest marks and owned volumes. Build a reverse-reference index before deletion. Check every base fingerprint and owned part, including inactive objects. For current-schema masters verify that stamp parameters regenerate equivalent geometry in the correct frame, or flag it as unverified. Version the generator and tolerance policy so upgrades never silently change old marks.
- Add fixtures for orphan metadata, duplicate config objects, changed text only, moved base, shared owned volume, external component paths, reflection, nonuniform scaling, painting, modifiers and nonprintable items. Reopen and compare mesh coordinates, transforms, object counts, part settings and unrelated entry hashes. Refusal leaves the input and active project unchanged.

### [x] C2 · P1 · Keep a reliable editable master

The [3D guide](3d-editor.md) records loss of the custom manifest after Orca re-save. Preserve that warning until a real contract test proves otherwise.

- Offer “Save editable master” and “Export for Orca” with filenames that distinguish purpose. An unchanged master may serve both when labeled clearly. Provide an optional full-project placement sidecar with schema, generator, units, object identities, fingerprints, transforms and mark definitions. Existing single-placement JSON remains readable.
- Restore only after verifying all identity and transform evidence. Offer manual reselection when a slicer renumbers or remeshes objects. Avoid matching by name or index alone. Never layer a second mark over an orphaned generated volume. Distinguish intact master, re-saved geometry only, damaged metadata and unrelated source.
- Test master → reopen → edit → replace and master → Orca save → reopen with and without a matching sidecar. Verify the native part remains sliceable and unrelated objects are preserved. Record which exact Orca builds retained which metadata. Continue to document unsupported cases.

### [x] C3 · P1 · Make recovery status and file saves truthful

- `EditorHandler` discards the post-export checkpoint error. `DraftStore.latest` offers only the newest other snapshot. List drafts by original filename, time, size and mark count, with corrupt entries isolated and an explicit older selection. Display “saved locally”, “unsaved changes” or “save failed” independently of geometry status. Warn that snapshots contain the source model. Provide explicit per-file cleanup with confirmation. Preserve previous drafts by default.
- `editor3d.main` writes directly to an exclusive final path. Stage in the destination directory, flush, validate by reopening, then publish with no-replace semantics even if another process creates the destination. Clean only this operation's staging file on failure. Normalize malformed CLI placement shapes to concise errors. Check size before reading model and placement files.
- Test disk full, interrupted write, existing destination race, damaged newest snapshot, vanished draft during listing, post-export checkpoint failure and recovery after removal. Verify previous good data survives and CLI exits nonzero on failure.

### [x] C4 · P1 · Bound work throughout import and export

- `Project.load` limits ZIP bytes and entry count. `_resource` recursively rebuilds referenced meshes. Combined triangle count is checked after object construction. Set cumulative limits on expanded references, vertices, triangles and intermediate merges before allocating large arrays. Cache parsed resources by path and ID, charging repeated instances against the expansion budget. Preserve cycle and depth checks.
- Apply the same size, count and mesh constraints to generated 3MFs and snapshots, including metadata added at the limit. Validate outputs before exposing them. Enforce consistent STL limits across HTTP and CLI. Reject unsupported encodings and malformed archives as user-facing model errors.
- Add small synthetic fixtures with reduced test budgets for repeated references, unused vertices, excessive nesting and output crossing the limit. Assert bounded work counters, a useful error, preserved previous scene and no partial output. Keep loopback binding, token, origin checks and path-free requests intact.

## D · Review and visualization design

### [x] D1 · P1 · Show the whole job and the active edit together

Proposed desktop layout, with illustrative values only.

```text
bracket.3mf       3 objects · 2 marks       Draft saved     Open   Recover
┌──────────────────────────────────────┬────────────────────────────────┐
│ Original / Marked / Section         │ ✓ A  (PETG)   Recess  0.40 mm │
│ Front   Top   Bottom   Face   Fit    │ ! B  (PETG)   Raise   0.30 mm │
│                                      │ – C  No stamp                 │
│      All marked solids visible       ├────────────────────────────────┤
│      B selected with U/V arrows      │ B · Manual material confirmed │
│      and a wall sample marker        │ Text   Size   Depth   Rotation │
│                                      │ Undo   Redo   Remove stamp    │
│ 10 mm    +Z    Changed / Selected    ├────────────────────────────────┤
│                                      │ 1 warning · Inspect B         │
└──────────────────────────────────────┴────────────────────────────────┘
                Review 2 marks → export a new project
```

- Render all validated results by object ID. Keep original mesh picking separate from the visible result and disclose when editing the base surface. Clicking another marked object should select it before changing its placement. Maintain camera and selection when switching. Provide isolate, fit selection, face-normal view and reset. Size the grid to bounds and replace static “Z ↑” with a camera-aware axis widget.
- Keep the object list and review summary reachable while scrolling. Each row shows shape status, literal text, operation, depth and warnings. Link a finding to the precise object, view and affected geometry. Use shape, text and line styles as well as color. Mark stale geometry visibly while computing. Include Undo, Redo, Clear and shortcut help as visible controls.
- Verify the two-object sequence in A1, a dense plate with duplicate names, underside text and a rotated side. The displayed count and export contents must agree after every change.

### [x] D2 · P1 · Explain why a mark is printable or risky

- Provide Original / Marked comparison with a fixed camera, an optional section plane through the anchor and a depth dimension going inward or outward. Compute section intersections from the same validated result used for export. Distinguish source outline, changed surface and voids. Keep B and 8 counters visible.
- Add a local U/V/normal gizmo matching `surface_frame`. Display sampled wall locations, lowest remaining wall and slope warning locations from A5. Draw only measured locations. Label unmeasured areas. Add a scale legend with units and explain that toolpath, support and adhesion still require slicer review.
- Test a 0.4 mm recess in the known block, a hollow cylinder, a hole, a thin shell, clipping through a letter counter and a failed placement. Compare dimensions numerically to the model and inspect screenshots in front, underside and oblique views. Keep overlays out of the output archive.

### [x] D3 · P1 · Make the editor usable without precision pointing

- In `index.html` replace the hidden-file-input label with a keyboard-operable Open button. Add focusable viewport controls, visible focus rings, a selectable face or patch list with centered placement, keyboard nudges and numeric edits. Scope shortcuts to the workspace. Retain native form undo and announce status through the existing live region.
- Align input constraints with `Stamp.validate`. Blank numeric fields currently become zero through `Number('')`. HTML steps can invalidate legal restored values such as 12° or 0.25 mm offsets. Validate required values, precision and ranges consistently and retain shortcut increments separately.
- Format `style.css` and split editor responsibilities into state, API, viewport and form modules while retaining offline imports and the server asset allowlist. Check 1366×768, 1024×768, 390 px width and 200% zoom. Wrap header actions, avoid hint/axis overlap, and keep warnings and export accessible. Verify keyboard-only open → place → adjust → review → download and WebGL failure fallback.

## E · Performance and the Rust decision

### [x] E1 · P1 · Establish repeatable measurements

Local observations, medians of three calls after one warm compile per shape. Same Python process and cached geometry. Timed with `time.perf_counter`. These small samples identify work worth measuring, not product-wide latency or a Python versus Rust benchmark.

| Case from `tests/test_model3d.py` | Input → result triangles | Compile | Fit | JSON encode | Approx. payload |
|---|---:|---:|---:|---:|---:|
| `block()`, `front_stamp`, 6 mm, 0.4 mm recess | 12 → 928 | 66 ms | 55 ms | 2 ms | 75,921 B |
| `cylinder()`, 96 segments, 6 mm, 0.6 mm recess | 380 → 7,768 | 514 ms | 2,736 ms | 29 ms | 1,120,650 B |

For the cylinder use `facing(mesh, (0,-1,0), (0,-15,20))`. Both use `(PLA)`. The block accepts 12 mm immediately. The cylinder returns 4.7 mm after multiple checks. Payload is UTF-8 JSON of cutter, result and changed face indices only. Timings exclude debounce (180 ms), HTTP, checkpoint, browser and actual slicing. A separate warm cylinder cProfile run took 482 ms, including 199 ms in drape, 126 ms across mesh validation and 99 ms in point projection. These are nested cumulative times and must not be added.

- Add a local benchmark command with pinned environment, hardware, mesh fingerprint, operation, candidate count, cold start and at least 30 warm trials. Record median, p95, peak resident memory, transferred bytes and end-to-end input-to-frame latency. Include dense planar meshes, 10k/100k/near-limit curved meshes, 1/8/24 objects, long text, failed edge fits, recovery and a large hook fixture. Record timeouts as outcomes.
- Split spans into import, projection, containment, Boolean, output conversion, checkpoint, serialization, browser decode and frame. Also measure idle CPU/GPU, burst edits and stale responses. Store raw summaries without user geometry. Use generous regression thresholds on a fixed reference machine, not absolute timing assertions on every CI runner.
- Proposed targets on the selected reference workstation for these two small cases are visible input feedback within 100 ms, warm p95 final preview within 350 ms flat and 1 s curved, and curved Fit within 2 s. Establish heavy-case budgets from measurements. These are proposed targets, not observed guarantees.

### [x] E2 · P1 · Remove redundant work before changing languages

1. In `editor3d.py` stop sending the cutter mesh to a client that renders only the result. Version the response and update API tests. In `editor.js` avoid nested-array flattening and per-face JS color arrays where profiling justifies typed buffers. Render on dirty frames during controls damping, resize and model changes. Dispose replaced geometry and materials. Verify idle rendering stops and resumes.
2. In `model3d.py` compute boundary edges once per triangulation, reuse the kernel output for both remapping and face provenance, and reuse already validated immutable inputs. Cache fit candidates within a request. Evaluate an exact repeated-preview cache keyed by fingerprint, all normalized stamp parameters, generator and policy version, with a byte bound. Invalidate on project change. Never bypass final validation.
3. In `project3mf.py` add one batch export transaction. Validate all intents first, clone XML once, assign unique IDs once, serialize and reopen once. The current pending loop recompresses and reloads the project per object. In `drafts.py` measure full ZIP writes per preview. Skip unchanged snapshots and consider an immutable base plus an atomic intent file if crash tests prove equivalent recovery.
4. In `editor3d.py` hold the state lock only for snapshot and guarded publication. Keep socket writes outside it. Bound concurrent geometry work, keep immutable snapshots and test thread behavior before parallelizing kernel calls. In the hook, measure repeated metadata parsing, full-file copies, label searches and CSV rewrites before storage changes. Keep the journal and lock ordering intact.

**Pass** with before/after traces, bounded queued work and unchanged acceptance decisions, warnings, world geometry, face highlights, draft guarantees and slicer contract. Do not trade geometry checks for faster timings.

### [x] E3 · P2 · Decide on Rust from a profile

| Option | Likely leverage | Cost and decision |
|---|---|---|
| Python orchestration, Three.js, Manifold, GEOS/Shapely and NumPy | Existing geometry and array operations already use native implementations. Preserve mature adapters and fixtures. | Recommended now. Improve state, algorithm, copies and batching first. |
| Small compiled extension | A measured Python loop such as batched ray queries, mesh remapping or very large G-code tokenization | Conditional experiment. Prefer an existing kernel batch API if available. Rust via PyO3 is reasonable for an isolated array or parsing function. Crossing into another native kernel per ray can erase the gain. |
| Rust desktop shell or WebAssembly | Possible future packaging or browser-only deployment goals | Defer. A shell still needs a geometry backend and reliable WebGL. Browser-only changes memory, recovery and file access. Neither fixes project semantics. |
| Full Rust rewrite | Could consolidate ownership and streaming if future evidence points there | Reject for this cycle. Requires parity for fonts, solids, transforms, Tk behavior, firmware state, audit recovery and installers. No comparative measurement currently justifies that cost. |

After E2, open a separate experiment only if a representative workflow still misses its budget and a replaceable stage consumes at least 30% of elapsed time. Keep the Python reference. Pass contiguous arrays or byte slices across one coarse boundary, return typed results and preserve double precision and error categories. Compare cold load, peak memory, wheel and frozen builds on supported platforms. Require at least 25% end-to-end median improvement on affected cases, no material p95 regression elsewhere and differential parity on accepted/rejected cases, glyph counters, transforms and replay state. These are proposed investment thresholds. If unmet, record the result and keep one implementation. Do not port the journal or the whole UI to validate a kernel hypothesis.

## F · Evidence and release gates

### [x] F1 · P1 · Test the user journey

- Add browser coverage under `tests/browser/` with a dev-only runner and real offline assets. Start the editor on an ephemeral loopback port with a temporary recovery directory. Cover file choice, actual face pick, rotate vs click, numeric input, undo/redo, stale Fit, warning selection, multi-object removal, failed recovery and download. Parse downloads independently to assert part subtype, manifest, transforms and ownership. Keep a few screenshot baselines with fixed camera, viewport and device scale. Assert state and geometry separately from pixels.
- Expand `tests/test_orca3d_integration.py` beyond one planar negative wall. Use control and marked pairs for raised, recessed, curved, underside, rotated, multiple parts, modifiers and painted settings. Compare several layer sections, wall positions, unchanged regions, part settings and reload behavior. Record executable version, profile and result. Require the real executable for a qualified build. A skip counts as missing evidence.
- Run `uv sync --frozen --extra dev`, `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .` and `uv run --frozen pytest -q -rs`. Use a real Tk display or Xvfb. Run the slicer suite with `PRINTMARK_ORCA` pointing to a verified executable and a disposable data directory. Add the browser command to the verification guide when implemented. Respect the current manual Actions policy. Provide one local verification command and a separate qualification command that fails on required skips.

### [ ] F2 · P1 · Qualify the exact artifact

- HEAD and the older tag both identify as 0.10.0a1. Give the next distributed build a new version after owner approval. Cross-check `pyproject.toml`, `__version__`, tag, changelog and packaged CLI. Include commit and dependency versions in diagnostics. The current portable smoke test already exercises a scripted export. Extend it to load packaged JS, CSS, font, Three.js modules, notices and a downloaded editable master offline.
- Check `packaging/basemark.spec`, `package_release.py`, Windows build, installer and install test together. Verify fresh install, upgrade isolation from B1, uninstall with user data preserved, paths with spaces/non-ASCII, blocked writes, browser launch failure, clean shutdown and restart. Add a discoverable 3D launcher when shipping the editor. Test Windows and macOS natively before claiming support.
- Put separate “Orca 3D preview” and “Prusa underside hook” entry points in the README, each with supported inputs, output, recovery path, screenshot and qualification status. Keep archived pilot guidance labeled. Update [verification](verification.md), Windows handoff, [recovery](recovery.md) and changelog with evidence or outstanding checks.

### [ ] F3 · P1 · Validate physical output before shop rollout

Use [lab validation](lab-validation.md) for the hook and extend it with a separate 3D matrix. Use freshly sliced approved coupon models only. Never print repository G-code fixtures or send files to a printer during automated work. Have a shop operator approve physical trials separately.

1. Start with an unmarked control and a planar recessed coupon. Include PLA and PETG, 4/6 mm text, 0.2/0.4/0.6 mm target depths and an asymmetric test string with B, 8 and 0. Then add side, curved, underside recess and raised cases that pass A4. Vary one factor at a time.
2. Record exact build, slicer, machine/profile, nozzle, layer height, material, orientation, photos and measured results. Check correct reading direction, material accuracy, open counters, roof visibility, support scarring, first-layer contact, and dimensional change vs control. Require independent correct readings and no new holes, unintended marks or contact loss. Agree on dimensional tolerances before trials.
3. Record failures in a qualification table, restrict supported combinations to those demonstrated, preserve masters and controls, and document rollback to the previous working release. Leave native or physical gates open until supporting evidence exists.

## Completion record

For each item record the ID, failing case, change, automated evidence, manual evidence, remaining risks and affected docs. Check a box only after its pass conditions are met. If a required external tool or platform is unavailable, mark that part blocked and continue independent work. Keep the evidence for each path separate. A green Python suite alone does not qualify a build.


### Local engineering preview evidence

The starting checkout was `printmark-3d-preview` at `f3a5c01fe9fe76921c8693cdff290193db611f38`.
The only initial working-tree additions were this plan and the implementation prompt.
The plan remains the checklist. Detailed commands, measurements and native slicer
provenance are in the [verification record](verification.md#engineering-preview).

| ID | Reproduction, implementation and evidence |
| --- | --- |
| A1 | The first red regression received HTTP 400 for undo-to-absence. The accepted intent now carries keep/replace/remove/absent, per-object validation revision and dirty state. The archive is rebuilt from the reviewed revision and independently reopened. HTTP tests cover invalid and interrupted edits. Chromium marks and undoes A, verifies B alone in the archive, reopens B, and exports a removal-only archive. |
| A2 | The earlier preview route published before the client could discard a response. Validation now produces an accept ticket. Version guards detect cross-tab edits, and one bounded geometry worker limits queued work. Tests cover delayed Fit, a dropped edit response, stale tickets, identical model reloads and an attempted open during export. |
| A3 | STL acquired PLA and omitted scripted text exported successfully before the fix. Production suggestions carry provenance and ambiguous assignments are unknown. Tests cover PETG, multiple spools, conflicting overrides, explicit scripted text, legacy label confirmation and preserving a custom label during a filament edit. |
| A4 | The underside raised cutter added 0.4 mm below the bed before the fix. World-space finished-solid checks cover flat and inclined faces, overlap, unrelated plates and legal contact. Orca 2.5.2 compared top raise and underside recess with controls. The raised coupon's layer-1 contact envelope was compared geometrically because Orca moved the perimeter seam. |
| A5 | Fit now checks integer tenths and returns a bounded suggestion. Structured clearance, slope and sampled remaining-wall findings drive review. The curved-shell ray and disconnected-foreground tests pass. A real narrow hole yields valid small and large labels separated by a rejected height. Changed warning copy leaves Fit decisions dependent on finding codes. |
| B1 | Alternate configurations reject the installed pilot prefix and aliased counter/CSV paths before writes. The native Windows installer script has a disposable occupied-folder canary. A native side-by-side run and an owner-approved migration mapping remain pending. |
| B2 | Two I's reproduced false success, and mode commands with arguments were accepted before the fix. The writer attributes omitted extrusion per stamp and layer, reports unique affected islands, and blocks unsupported deposition. Fresh PrusaSlicer pocket and sparse coupons, the 25-island cap, strict replay and unchanged audit/upper-layer checks pass. The separate pilot's physical crossing/ooze behavior is still an F3 gate. |
| B3 | Damaged journal data reached recovery as a KeyError, impossible templates passed settings validation, and a stale Next ID blocked unrelated settings saves. Validation, explicit advancement, repair, and uncertain-output reporting are implemented. The Tk repair test preserves the unreadable original in an exclusive backup. Native Windows installer and file-lock behavior remain in F2. |
| B4 | The popup updates dirty stamp items, retains normal Tab traversal and scopes placement shortcuts to the canvas. Tk tests cover 24 islands at 1.5 scaling and compare the outlines and counters of B80 against the SVG. Edited-layer and original-control SVGs share the writer's intervals. |
| C1 | Orphan metadata, duplicate config objects, changed stamp text, changed base transform and an additional volume reference all loaded on the reviewed implementation. Current imports require unique ownership, normalized references and generator-specific regeneration. Native Orca verifies a negative part alongside modifier settings and support paint. |
| C2 | The original master and explicit object map can restore an Orca 2.5.2 re-save. The native contract test verifies recovery, editing, one remaining owned negative part, and rejection of a moved native part. An exact sidecar still refuses changed IDs without a verified original and explicit map. Changed or remeshed sources require manual removal and fresh surface selection. |
| C3 | Atomic no-replace CLI publication, corrupt/older draft selection and explicit checkpoint status are verified. Disk failure, a vanishing draft, an output race and recovery after removal preserve previous data. Export no longer changes the editable draft and therefore has no post-export checkpoint to lose. |
| C4 | Per-resource vertex, triangle, reference and intermediate budgets run before expanding piece meshes. Tests cover repeated references and generated archives crossing the limit. Near-limit curved input can exceed the output triangle budget safely. |
| D1 | Accepted marks render by object ID. The axis widget follows the camera. Review rows preserve focus and distinguish duplicate names by IDs. The dense 24-object journey selects a rotated face, inspects its warning, and verifies the resulting archive contains only that object. |
| D2 | Original/marked/section views use the validated mesh. The purple dimension is the specified stamp depth. Crosses display measured samples. The existing curved/letter-counter software tests and new section screenshot are available. Chromium checks the 0.4 mm section through an O and verifies the counter stays open. The analytic thin-shell sample checks the reported remaining wall against its bore. |
| D3 | A temporary Chromium extension invokes the real browser zoom API at 200%. The keyboard journey opens a file, places on a selectable surface, nudges, reviews and downloads a parsed master. Prior viewport and WebGL failure tests remain active. |
| E1 | The 30-trial extended matrix, per-stage timings, renderer idle CPU and GPU-process CPU, input feedback, decode and burst request count are recorded. The short-batch timeouts remain in the historical traces. Reference evaluation budgets are documented in the verification record. |
| E2 | The debounce is now 65 ms and the checkpoint writer serializes saves independently of the editor state lock. A fault test opens a fresh project during a prior generation's save and verifies recovery stays scoped. Thirty-trial browser timing and coalescing meet the small reference budgets. The existing atomic ZIP remains the tested snapshot format. |
| E3 | Retain Python orchestration, Three.js and the existing native kernels. The small curved Fit now meets the proposed budget after reducing candidate work. Flat input-to-frame latency still misses the target, but the measured flat geometry stage is under 50 ms. No separately measured replaceable stage met the 30% trigger. Defer a Rust experiment until the heavy cases have an attributable bottleneck. |
| F1 | Locked source checks, Chromium, and fresh native Orca and Prusa tests pass in isolation. The rotated two-object control/marked pair, native modifier and support-paint round trip, and several curved layer comparisons were added. Source software verification stays separate from F2 and F3. |
| F2 | Owner approved 0.10.0a2 for the local preview. Linux software and frozen package checks are recorded. Windows/macOS installer, native pilot isolation and clean-machine browser and uninstall trials remain external gates. |
| F3 | The hook and Orca companion have separate physical matrices. No physical runs were authorized or performed. The shop operator must approve coupons and profile/tolerance values and record control comparisons before rollout. |

The earlier flange/boss intersection, blind-pocket documentation and Windows sharing-violation
retry were present on `f3a5c01`. Evidence is the flange and transient replacement tests and
the prior [architecture note](architecture.md). The new pocket fixture addresses the remaining
documented software gap. No paid workflow, publish, printer connection, legacy implementation
import or license change was part of this work.
