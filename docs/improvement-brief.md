# BaseMark improvement brief

**From:** senior review of the whole project at v0.4.0 (branch `v0.4-shop-pilot`, commit `c486286`).
**For:** the engineer or coding agent who will carry out the work.
**Scope reviewed:** every module in `src/basemark/`, the tests, packaging, installer, docs and
the four UI screenshots. The test suite (167 passing, 88 % coverage), Ruff lint and Ruff format
were run and are clean. Findings marked **(measured)** or **(reproduced)** were confirmed by
running the code on Linux; the rest come from reading it.

This brief says what is wrong, why it matters, what to change it to, and how to know it is
done. It does not contain code. Read sections 1 and 2 before starting any task.

---

## 1. Ground rules for whoever executes this

1. **The safety model is not negotiable.** A job BaseMark does not fully understand is exported
   unchanged. Do not add commands to `PASSIVE`/`SETUP_ONLY`, do not loosen the parser, and do
   not catch-and-ignore errors to make a task pass. Several tasks below make the tool
   *stricter*; none make it more permissive.
2. **One task, one commit.** Each task has an ID (`C1`, `P3`, …). Put the ID in the commit
   message. Do not bundle unrelated tasks.
3. **Every behaviour change needs a test** that fails before the change and passes after.
   Before each commit run `uv run ruff check .`, `uv run ruff format --check .` and
   `uv run pytest`.
4. **Keep the docs true.** If a task changes what the user sees or types, update `README.md`,
   `INSTALL.md`, `docs/pilot-checklist.md` and the screenshots in `docs/images/` in the same
   commit. Add an entry under a new `## Unreleased` heading in `CHANGELOG.md`.
5. **Windows cannot be verified from Linux.** When a task needs checking on Windows (marked
   **[Windows check]**), add a numbered step with a pass criterion to
   `docs/windows-handoff.md` in the same commit.
6. **No new runtime dependencies** and no change of GUI toolkit. Tkinter/ttk stays. Two
   dev-only dependencies are permitted where named below (`hypothesis`, `markdown`).
7. **Do not** trigger GitHub Actions, push to `main`, create releases, or print any file from
   `tests/fixtures/`.
8. Section 12 lists decisions that belong to the owner. Do not act on them; if a task depends
   on one, stop and ask.
9. Match the existing code style: small modules, short functions, comments only where the
   reason is not obvious.

**Order of work:** section 3 (bugs) first, in the order listed. Then section 4 (foundations),
because the UI work in sections 5–7 builds on it. Then 5, 6, 7, 8, 9, 10, 11.

---

## 2. Overall assessment

**What is good and must be preserved**

- The conservative parser, the "safe skip" principle, the hash-checked journal and the
  never-reuse-an-ID rule are well thought out and well tested. This is the strongest part of
  the project.
- Regression fixtures are real PrusaSlicer exports from the official presets.
- The documentation is honest about what has and has not been verified.
- The code is small (about 1,800 statements) and readable.

**Where it is weak**

- **One hole in the safety model:** a stamp can be placed where the roof is the visible top
  surface (C1).
- **The settings window can lock the user out or refuse to save** in ordinary situations
  (C2, C3).
- **Failures are invisible in automatic mode** and leave no history or traceback (C5).
- **The UI is written from the developer's point of view.** It shows config key names, raw
  Python errors, JSON fields and marketing headlines, and hides the things an operator needs
  at the moment of export: which job this is, whether the material is right, and why a part
  got no stamp.
- **The visual layer is unfinished:** the tab strip reads inverted, checkboxes render as "X"
  boxes, the safe area is almost invisible, and valid/invalid differ only by hue.
- **The placement window is slow** on crowded plates (4 redraws per second while dragging).
- **Stored formats cannot evolve:** adding one CSV column would make every export skip on
  every installed PC.

---

## 3. Bugs to fix first

### C1. A stamp can be placed where nothing is printed above the roof  (reproduced, safety)

- **Where:** `src/basemark/footprint.py:67-83`.
- **Problem:** the code checks only that the layer above the roof *touches* the part's safe
  area somewhere (`above.intersects(safe)`). It does not restrict the safe area to where that
  layer exists. On a part with a thin flange and a taller boss (a 3-layer, 80 mm wide base
  with a 12 mm wide tower), the whole flange is offered as safe and auto-placement puts the
  stamp in the middle of the flange, where the roof layer is the visible top surface. This is
  exactly the defect v0.4 claimed to fix for thin plates, and it contradicts
  `docs/architecture.md` ("so the roof is never the visible top skin").
- **Change to:** the safe area of each part must be limited to where the part continues above
  the roof. Do **not** simply intersect with the deposited footprint of that layer: with sparse
  infill it is a set of stripes, and no label would ever fit under a 3-layer stamp. Use the
  *filled outline* of the layer above (each polygon's exterior, filled), intersect the safe
  area with that, then apply the existing "empty or under the minimum area → too thin" rule.
- **Known limitation to document, not solve:** a blind pocket that opens from the top and
  reaches down to that layer is not detected by a filled outline. Write this limit into
  `docs/architecture.md`.
- **Done when:** a new test with a synthetic flanged part shows the stamp is confined to the
  area under the boss (or the part is skipped as too thin when the boss is too small); a new
  test with a striped (sparse infill) layer above the roof still stamps; all existing fixtures
  still stamp with unchanged output; the architecture note is corrected.
- **This task needs the owner's review before merge.** It changes the safety model.

### C2. A broken `config.toml` locks the user out of Settings  (reproduced)

- **Where:** `src/basemark/settings_ui.py:30` and `:119`; `src/basemark/desktop.py:35-43`.
- **Problem:** the settings window loads the config in its constructor. Any invalid value
  (for example `layers = 9`) or unknown key raises, and the app shows "BaseMark could not
  open" and exits. The only tool for fixing settings cannot open when settings need fixing.
  Meanwhile every export is skipped.
- **Change to:** the window always opens. If the config cannot be loaded, show the defaults,
  a clearly visible warning banner naming the problem in plain words, and explain that saving
  will replace the file. Before overwriting, keep the old file beside it as a timestamped
  backup. The same applies when the storage paths fail validation.
- **Done when:** tests open the settings window on (a) an invalid value, (b) an unknown key,
  (c) syntactically broken TOML, and in each case the banner is shown, saving works, and the
  backup file exists with the original bytes.

### C3. "Save settings" fails after any export made while Settings was open  (reproduced)

- **Where:** `src/basemark/settings_ui.py:92-93`, `:368-374`.
- **Problem:** the "Next ID number" field is filled once when the window opens. If an export
  then advances the counter, saving *any* setting fails with "Next ID must be at least 5; it
  cannot go backwards", even though the user never touched that field. The value also lives
  in two places (`config.toml` and `counter.json`), which is the root cause.
- **Change to:** show the next ID as a read-only, live value (refresh it when the tab is shown
  and after saving). Changing it becomes an explicit action ("Change next ID…") with its own
  small dialog that explains it can only move forward. An ordinary Save never touches the
  counter and never fails because of it. Keep `counter_next` in the config file format as a
  lower bound so existing files stay valid.
- **Done when:** a test opens Settings, advances the counter behind its back, changes the
  prefix, saves, and the save succeeds without changing the counter.

### C4. A template that can never be stamped is accepted at save time  (reproduced)

- **Where:** `src/basemark/config.py:101-113`; the real limits are in
  `src/basemark/text_geom.py:73`.
- **Problem:** a template with a non-ASCII character or one that renders longer than 80
  characters saves successfully, and then every export is skipped.
- **Change to:** validate the template when settings are validated: literal characters must
  be printable ASCII present in the bundled font, and the template rendered with worst-case
  values (longest allowed material, prefix and digits, a date) must fit the length limit.
- **Done when:** tests show both cases are refused at save time with a message that names the
  offending character or the length.

### C5. Skips are invisible in automatic mode, and nothing keeps a history or a traceback

- **Where:** `src/basemark/__main__.py:100-113`, `:187-204`; `src/basemark/diagnostics.py`.
- **Problem:** in `auto` mode a skip produces no dialog, PrusaSlicer on Windows hides stderr,
  and `last-export.json` holds only the most recent export. A shop can print unlabelled parts
  for weeks after someone turns arc fitting on, and nobody will know. The lab validation plan
  says "log every safe skip and its cause", but the software does not. For unexpected errors
  only the exception message is kept; the traceback is lost, so field bugs cannot be diagnosed.
- **Change to:**
  1. Append every export outcome (stamped, skipped, disabled, error, pending) to a bounded
     local history file in the config folder: time, file name, status, reason, version. Keep
     the most recent few hundred entries. Add the new file and its lock to the path-collision
     check in `validate_paths`. A history failure must never affect the export.
  2. Write unexpected exceptions with their full traceback to a size-limited log file in the
     same folder.
  3. Diagnostics shows the recent history as a list, with a one-line summary such as
     "3 of the last 20 exports were not stamped".
  4. In automatic mode, show a brief self-closing notice for a skip. It must **not** delay
     the export: start it as a separate detached process and return immediately. Make it a
     setting, on by default. **[Windows check]**
- **Done when:** tests cover history append, the bound, a failing history write that does not
  change the outcome, the traceback log, and that the notice is launched without waiting.

### C6. Stored formats cannot change without breaking every installed PC

- **Where:** `src/basemark/audit.py:37-40` (CSV header must match exactly);
  `src/basemark/config.py:187-189` (unknown config keys are fatal).
- **Problem:** there is no versioning or migration. The first release that adds a CSV column
  will make every export on every PC skip with "log header is incompatible" until someone
  renames the file by hand. Removing or renaming a config key has the same effect.
- **Change to:** before any other task changes a stored format, add a migration path: a list
  of known historical CSV headers, upgrade of an old log to the current header under the log
  lock with a timestamped backup, and the same idea for renamed/removed config keys. Unknown
  headers and genuinely unknown keys stay fatal, as today.
- **Then** (separate commit) use it: add the number of stamps, the number of parts and the
  BaseMark version to each CSV record, so a lookup can say "stamped on 2 of 3 parts".
- **Done when:** a test upgrades a v0.4 log in place, keeps a byte-identical backup, and
  stamping and lookup work afterwards; an unknown header is still refused.

---

## 4. Foundations (do these before the UI work)

### A1. Replace free-text statuses and reasons with defined codes

- **Where:** `Outcome.status` in `src/basemark/service.py:30`; every `SafeSkip("…")`;
  `src/basemark/popup.py:244` compares against the literal string `"two stamps overlap"`.
- **Problem:** statuses are magic strings and skip reasons are free text written for
  developers. The UI and the tests match on substrings, so rewording a message can silently
  break behaviour.
- **Change to:** an enumeration for outcome status, and a reason code on every `SafeSkip`.
  Add one central catalogue that maps each reason code to operator-facing text in three
  parts: *what happened*, *why*, *what to do*. The technical detail (line number, command)
  stays available as secondary text. UI code and tests use the codes.
- **Done when:** no UI code or test compares message substrings to decide behaviour, and
  every reason code has catalogue text (enforced by a test).

### A2. One theme module with design tokens

- **Where:** `src/basemark/ui_common.py`; hex colours repeated in `popup.py:60,215-226` and
  `preview.py:30-33`.
- **Change to:** all colours, font families, font sizes and spacing values are named tokens
  in one place. No hex literal or pixel constant elsewhere in UI code. Section 7 defines the
  values.

### A3. Split `process()` into steps

- **Where:** `src/basemark/service.py:56-183` (one 130-line function, four levels of nesting).
- **Change to:** three clearly separated steps: *analyse* the file (read, settings, parse,
  surfaces), *plan* the stamps (auto-place, optional operator choice, validate), *commit*
  (journal, replace, audit). The compatibility check, the SVG preview and the placement
  window should all consume the analysis result rather than re-deriving it. Behaviour and
  output must not change; existing tests must pass untouched.

### A4. Put file-system helpers where they belong

- **Where:** `atomic_write`, `replace_file`, `is_network_path`, `require_local_storage` and
  `validate_paths` live in `config.py`; `audit.py:161` and `config.py:53` import inside
  functions to dodge import cycles; `demo_data` lives in `service.py`.
- **Change to:** a storage module for the file helpers, demo data beside the UI, and no
  function-level imports that exist only to break a cycle.

### A5. Small correctness and hygiene items

| ID | Where | Problem | Change to |
| --- | --- | --- | --- |
| A5a | `__main__.py:128`, `:138` | `--backup` and `--recover-from` ignore `--counter-file`/`--log-file`; `--lookup` honours them | All actions resolve settings the same way |
| A5b | `__main__.py:42-54` | Most options have no help text | Every option has one line of help |
| A5c | `env.py:88-93` | Unguarded `float()`; the user sees "could not convert string to float" | A skip with a clear reason code |
| A5d | `env.py:52-55` | `Job.nozzle`, `filament_diameter`, `notes` are never read | Remove them |
| A5e | `popup.py:292`, `config.py:77-79`, `footprint.py:77`, `placement.py:41-44` | Limits duplicated or unnamed (12 mm, area 4, grid 24×16) | Named constants, defined once |
| A5f | `popup.py:315` | "Auto place all" swallows every exception | Catch only the expected skip and tell the user |
| A5g | `counter.py:33` | Lock timeout 0.25 s: an export that collides with a 1–2 s Diagnostics check is skipped | Wait a few seconds before giving up; keep the message |
| A5h | `pyproject.toml:8`, `__init__.py:3` | Version defined twice | One source |
| A5i | `__main__.py:153-159`, `desktop.py:24-29` | Demo launch code duplicated | One function |

---

## 5. Placement window (the screen operators see on every export)

Current state: `docs/images/placement.png`, code in `src/basemark/popup.py`.

### P1. Show the job, not a slogan

- **Problem:** the top 140 px say "Give this part an identity. A small mark on the bottom…".
  That is marketing copy on a dialog an operator sees thirty times a day. The window never
  says **which file** is being exported.
- **Change to:** a compact header with the export file name, the material and the ID. Move
  the brand mark to a small corner element. The reclaimed height goes to the canvas.

### P2. Make the material impossible to miss

- **Problem:** the README says "a label is only as accurate as the selected filament
  profile". This window is the last chance to catch a wrong profile, yet the material is one
  small row in a list.
- **Change to:** the material is the largest element in the sidebar, with a short prompt to
  check it against the loaded spool.

### P3. Make the orientation obvious

- **Problem:** "UNDERSIDE VIEW" is 9 pt grey text below the canvas. The mirrored view is the
  single most confusing fact about this screen.
- **Change to:** a permanent badge on the canvas ("Seen from below, mirrored") and a "front
  of printer" marker on the bottom edge of the drawing.

### P4. Explain parts that got no stamp, and allow putting a stamp back

- **Problem:** a part that is too small, too thin or over the 24-part limit is simply drawn
  without a stamp. No reason is shown. After **Remove**, the only way to get a stamp back is
  "Auto place all", which discards every manual adjustment.
- **Change to:** the surface analysis reports a reason for each unstamped part. Draw those
  parts visibly different (hatched or outlined) with a short caption. Clicking a stampable
  part that has no stamp adds its automatic placement. Add single-level-or-better undo
  (Ctrl+Z) for move, resize, rotate and remove.

### P5. One vocabulary

- **Problem:** the same thing is called *stamp*, *label* and *mark* on one screen ("Skip
  label", "Apply stamp", "A small mark").
- **Change to:** "stamp" everywhere in the UI and docs. "Skip label" becomes "Export without
  stamp". "Apply stamp" shows the count when there is more than one ("Apply 2 stamps").
  See also owner decision O1 about "Part ID".

### P6. Controls and feedback

| ID | Problem | Change to |
| --- | --- | --- |
| P6a | Shortcuts are listed in two dense grey lines under the canvas | Put each shortcut on its button ("Rotate  R"); keep one short hint line |
| P6b | The "6 mm" between −/+ has no label | Label it "Text height" |
| P6c | The pointer is a hand everywhere on the canvas | Hand only over a stamp, move cursor while dragging |
| P6d | Status says "Move the red stamp inside the safe area" but nothing says what the safe area is | Name it and add a small legend (part, edge margin, safe area) |
| P6e | Only Tab cycles stamps | Add Shift+Tab for the previous stamp |
| P6f | The window sets always-on-top and never clears it (`popup.py:162`) | Drop always-on-top once the window has focus **[Windows check]** |
| P6g | On a full plate each stamp is a few pixels wide; no zoom | Mouse-wheel zoom, drag-to-pan on empty canvas, a "Fit" control; minimum on-screen hit target for a stamp |

### P7. Performance  (measured)

- **Problem:** `draw()` rebuilds every canvas item on every mouse-move: about **59 ms** per
  redraw with 2 stamps and **248 ms** with 24 (4 frames per second). Causes: each stamp's
  geometry is recomputed many times per frame, validity is checked pairwise for all stamps,
  and about 5,000 background dots are recreated each frame (`popup.py:210-250`).
- **Change to:** compute a placement's geometry once per placement; draw the static scene
  once per resize; during a drag update only the selected stamp and re-validate only it.
  Replace the dot grid with something that costs nothing per frame, or remove it.
- **Done when:** a redraw during drag takes under 16 ms with 24 stamps on the development
  machine. Record the before/after numbers in `docs/verification.md`.

---

## 6. Settings window

Current state: `docs/images/settings.png`, `diagnostics.png`, `find-part.png`; code in
`src/basemark/settings_ui.py`.

### S1. First run

- **Problem:** the prefix defaults to empty, the prefix field is on the second tab, the
  PrusaSlicer command is on the third, and nothing tells a new user what to do first. An
  empty prefix saves silently, producing IDs such as `001` that collide across PCs.
- **Change to:** when no config exists, open on a short setup sequence: choose a prefix, copy
  the PrusaSlicer command, try the demo. Warn before saving an empty prefix. Add a "Try the
  placement demo" button (today the demo is reachable only from the command line).

### S2. Unsaved changes

- **Problem:** **Close** and the window's close button discard edits without asking
  (`settings_ui.py:49`).
- **Change to:** track whether the form differs from the saved settings. Ask before
  discarding. Enable "Save settings" only when there is something to save.

### S3. Controls that fit the data

| Field | Problem | Change to |
| --- | --- | --- |
| Placement mode | Shows raw values `interactive` / `auto` | Plain-language choices ("Ask me where to place each stamp" / "Place automatically, no window") |
| Text height, smallest text, edge margin | Free-text boxes, allowed range not shown | Stepper controls with the unit and range shown |
| Material aliases | A raw JSON text field showing `{}` | A two-column list (slicer name → printed name) with add/remove |
| Counter file, CSV log file | Empty box means "default"; no way to browse | Show the resolved default path as placeholder text; add Browse |
| Label template | No feedback | Live sample beneath it (for example `>PETG< A042`) and immediate validation (C4) |
| "Stamp exported prints" off | Everything else stays editable | Visibly disable the dependent fields |

### S4. Error messages

- **Problem (reproduced):** typing `six` into "Text height" produces a dialog reading
  "could not convert string to float: 'six'". Range errors use config key names
  ("text_height_mm must be a finite number from 4 to 12").
- **Change to:** messages use the on-screen field label, say what is allowed, appear next to
  the field, and the window switches to the tab that contains it. No Python exception text
  reaches the user.

### S5. Separate settings from tools

- **Problem:** "Save settings" is shown on the Diagnostics and Find part tabs, where there is
  nothing to save. The 120 px headline "Material identity, printed in." repeats on every tab.
- **Change to:** hide or disable Save on the tool tabs. Replace the headline with a compact
  title bar and show the BaseMark version in the footer (it is shown nowhere today). Allow
  opening directly on a given tab, so the "Not stamped" dialog can offer "Open Diagnostics".

### S6. Diagnostics tab

- **Problem:** only the last export is shown, as plain text with the status in capitals. The
  "Recover an interrupted export" section is always present, even when nothing is pending,
  and when something *is* pending the tab does not say so. INSTALL.md repeatedly tells users
  to "send the list and the export to the developer", but there is no way to collect that.
  "Check G-code…" silently uses the *saved* settings, not what is on screen, and freezes the
  window while it runs.
- **Change to:** recent history list (from C5) with a clear status indicator per row. A
  status line for the journal: "No interrupted export" or a warning with the ID and file
  involved; the Recover button is enabled only when needed. A "Save support bundle…" button
  that writes one ZIP with the history, last export, error log and the relevant (never the
  full) slicer environment. If the form has unsaved edits, say that the check uses saved
  settings. Run the check without freezing the window.

### S7. Find part tab

- **Problem:** results are a text dump led by technical fields: a UTC timestamp with
  microseconds and a 64-character hash. Only this PC's log can be searched from the UI,
  although parts carry other PCs' prefixes. The entry is not focused when the tab opens.
- **Change to:** each result leads with ID, material, local date and file name; technical
  fields are secondary. Add "Search another log file…". Focus the entry on tab open. Make
  results selectable and copyable on Windows. **[Windows check]**

### S8. Stale copy

- `settings_ui.py:207-208` says "Disable arc fitting for this first release". Reword so it
  does not date itself.

---

## 7. Visual design

Reference: the four screenshots in `docs/images/`.

| ID | Problem | Change to |
| --- | --- | --- |
| V1 | **Tabs read inverted.** The selected tab is smaller and paler; unselected tabs are larger and dark taupe (`ui_common.py:54-55` leaves the theme defaults) | Selected tab: page background, bold or accent underline. Unselected: quiet, muted text. Same height |
| V2 | **Checkboxes render as boxes with an "X"**, which reads as "off/deleted" | A conventional tick indicator in the accent colour |
| V3 | **Read-only dropdowns are grey** and look disabled | White field like the text inputs |
| V4 | **Safe area is nearly invisible** (measured contrast: safe area vs part 1.15:1, vs canvas 1.06:1) | Clearly distinct fills plus an outline for the safe area; margin band visibly different |
| V5 | **Valid and invalid stamps differ only by hue.** Teal and red have identical luminance (1.02:1), so colour-blind users cannot tell them apart | Add a second cue for invalid: dashed or thick outline and a warning symbol; keep the status text |
| V6 | **Text contrast below 4.5:1:** muted grey on background 4.15:1; white on the disabled accent button 1.78:1 | Darken the muted colour to at least 4.5:1; give disabled buttons a readable style |
| V7 | **9 pt grey text carries essential instructions** | Minimum 10 pt for anything the user must read |
| V8 | **Font hard-coded to "Segoe UI"** (`ui_common.py:14`), falls back unpredictably elsewhere | Choose the family per platform |
| V9 | **Pixel sizes do not scale with display scaling.** Padding, the 250 px sidebar, wrap widths and minimum sizes are fixed pixels while fonts scale; label strings contain hand-placed line breaks | Scale pixel values by the display factor through one helper; wrap text to its container; remove manual line breaks from strings **[Windows check at 100/125/150 %, 1366×768]** |
| V10 | **No application icon:** windows show the Tk feather; the executables and installer have none | One icon, used for the windows, both executables and the installer |

**Done when (whole section):** regenerated screenshots show the changes; a test computes the
contrast ratio of each text/background token pair and fails below 4.5:1.

---

## 8. Dialogs and wording

- **"Not stamped" dialog** (`popup.py:350-383`): today it shows a developer sentence such as
  "unsupported in-print command G2 at line 512 (see INSTALL.md troubleshooting)". Use the
  catalogue from A1: a headline in plain words, the fix, the technical detail underneath.
  Add an "Open Diagnostics" button.
- **Repeated skips:** a part that is legitimately too small produces the same blocking dialog
  on every export. Offer "Don't show this again for this reason" (stored per reason code).
- **Unexpected errors** are shown as "unexpected TypeError: …". Show a neutral message, state
  that the file was exported unchanged, and point to the support bundle (S6).
- Review every user-facing string once against P5 (one vocabulary) and for jargon: "safe
  skip", "audit pending", "journal" are internal terms. Prefer "exported unchanged", "record
  not yet saved", "interrupted export".

---

## 9. Performance outside the UI

| ID | Where | Measured | Change to | Target |
| --- | --- | --- | --- | --- |
| F1 | `placement.py:33-64` | 24 parts too small for a stamp: **1.9 s**; 24 parts that fit: 0.9 s. This alone uses the whole 2 s export budget | Reject by bounding box before searching; test all candidate rectangles in one vectorised call instead of one call per candidate | Under 0.2 s for both cases |
| F2 | `text_geom.py:71-105` | 18–33 ms per new text size (the font file is re-parsed each time) | Parse outlines once per text; scale afterwards | Under 2 ms per new size |
| F3 | `service.py:69`, `env.py:59`, `diagnostics.py:26` | The whole G-code is read and regex-scanned up to three times per export | Read and scan once; pass the result along | — |
| F4 | `counter.py:165-181` | The whole CSV is read twice and rewritten on every stamp | No change now. Note it in `docs/architecture.md` as a known cost and revisit past roughly 50,000 rows | — |

Add a small benchmark script under `scripts/` that prints these timings. Do not add timing
assertions to the test suite; they would be flaky.

---

## 10. Tests and tooling

- **T1. Property-based tests for the G-code writer** (dev dependency `hypothesis`). For random
  segments, label shapes, absolute/relative E and relative XYZ: total extrusion outside the
  label is conserved, every unmodified line is byte-identical, split endpoints lie on the
  original segment, and the logical E coordinate after a modified move equals the original.
  This is the safety-critical code and deserves more than example tests.
- **T2. Coverage gaps:** `settings_ui.py` 74 %, `desktop.py` 41 %, `__main__.py` 81 %. Every
  task in sections 5–8 adds UI tests; aim for 85 % on each of these files.
- **T3. No automated gate exists** (Actions is unavailable). Add a pre-commit hook
  configuration and one documented command that runs lint, format check and tests, so the
  gate is at least one keystroke.
- **T4. Type checking:** add a type checker to the dev tools in a lenient mode and fix what it
  finds in `service.py`, `config.py`, `counter.py`, `audit.py`. Replace `object`-typed fields
  (`footprint.py:51`) with real types.
- **T5. Verify the marker line position.** `gcode_writer.py:94-95` inserts `; BASEMARK stamp…`
  as the **first** line, ahead of PrusaSlicer's own `; generated by PrusaSlicer…` header.
  Some viewers and print hosts identify the slicer from the first lines. This is an
  unverified risk, not a confirmed bug. Check PrusaSlicer's G-code Viewer and whatever host
  the shop uses (PrusaLink/OctoPrint) with a stamped file. If either misbehaves, move the
  marker to directly after the original first line and update the "already stamped" check and
  tests. **[Windows check]**

---

## 11. Packaging, installer and docs

| ID | Where | Problem | Change to |
| --- | --- | --- | --- |
| K1 | `packaging/windows_installer.iss` `[Icons]` | The Start-menu "Installation Guide" opens `INSTALL.md`. Windows has no default app for `.md`, so users get an "Open with" prompt | Ship an HTML rendering of the guide (built at package time; dev dependency `markdown`) and link that |
| K2 | `packaging/package_release.py:88` | The end-user package contains developer documents (architecture, Windows handoff, roadmap, verification) | Ship only the user documents: README, INSTALL, pilot checklist, recovery, changelog, images |
| K3 | `packaging/basemark.spec` | Executables carry no icon and no version/publisher metadata | Add both (V10); helps IT and SmartScreen reviews |
| K4 | Installer | After uninstall, the hook left in PrusaSlicer presets makes every export fail | Show a reminder at uninstall to remove the hook from each preset first |
| K5 | Installer | The demo is not reachable from the Start menu | Add a "BaseMark Placement Demo" shortcut |
| D1 | `README.md` | One page serves operators, the shop lead and developers; a new reader faces three dense tables before the quick start | README: what it is, status, one screenshot, quick start, links. Move the settings reference, CLI reference and development notes into `docs/` |
| D2 | `README.md:142`, `CHANGELOG.md`, `INSTALL.md:15-23` | Hard-coded test counts and versioned file names go stale | Remove counts; describe file names by pattern |
| D3 | `docs/lab-validation.md` ("one-file executable startup") | Refers to the old one-file build | Correct it |
| D4 | `docs/README.md` | — | Add this brief to the index, and remove it again once the work is complete |
| D5 | `docs/images/` | Screenshots show the Linux rendering and the old UI | Regenerate after sections 5–7; no personal names or real student file names |

---

## 12. Decisions for the owner (do not implement without an answer)

- **O1. "Part ID" is really a job ID.** Every part on a plate gets the same ID, and every
  reprint of the same G-code prints the same ID again. The UI says "Part ID" and "Find a
  printed part". Options: rename to "Job ID" throughout (recommended: honest and cheap), or
  add a per-part suffix on multi-part plates. This affects wording in sections 5, 6 and 8;
  until decided, keep "Part ID".
- **O2. Two names.** The repository is PrintMark and the application is BaseMark. Every
  document has to explain this. Pick one before any public release.
- **O3. Continuous integration.** With no Actions minutes there is no automatic check on any
  platform. Options: make the repository public (free minutes), a self-hosted runner on the
  Windows PC, or accept local-only checks (T3).
- **O4. Code signing.** Unsigned builds trigger SmartScreen and may be blocked by lab IT.
- **O5. `docs/roadmap.md`** contains commercial notes ("Adoption and paid services"). Decide
  whether they belong in the repository.

---

## 13. Out of scope

Do not start any of these as part of this brief: arc (`G2/G3`) support, Bambu or OrcaSlicer
dialects, `.bgcode`/`.gcode.3mf` handling, a shared or networked counter, replacing CSV with
a database, changing the GUI toolkit, translations, a dark theme, or any change to how
G-code is rewritten other than T5.

---

## 14. Checklist

| Phase | Tasks |
| --- | --- |
| 1. Bugs | C1 (owner review), C2, C3, C4, C5, C6 |
| 2. Foundations | A1, A2, A3, A4, A5a–A5i |
| 3. Placement window | P1, P2, P3, P4, P5, P6a–P6g, P7 |
| 4. Settings window | S1–S8 |
| 5. Visual design | V1–V10 |
| 6. Dialogs and wording | Section 8 |
| 7. Performance | F1, F2, F3 (F4 is a note only) |
| 8. Tests and tooling | T1–T5 |
| 9. Packaging and docs | K1–K5, D1–D5 |

When everything is done: full test suite, lint and format clean; screenshots regenerated;
`CHANGELOG.md`, `docs/verification.md` and `docs/windows-handoff.md` updated; every
**[Windows check]** item has a step in the handoff.
