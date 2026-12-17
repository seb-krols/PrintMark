# Counter and audit recovery

Normal skips, cancelled popups and failed replacements do not consume an ID. A JSON journal
handles the interval between replacing G-code and committing its counter/CSV record.

Close any placement/settings window before inspecting state. Keep a backup of `counter.json`,
`log.csv` and any surviving exported G-code. **Settings → Identity & records → Back up
records…** (or `basemark --backup FOLDER`) writes a dated ZIP of all three while holding the
counter lock. Do not delete a pending journal just to clear an error.

## Automatic recovery

On the next run, BaseMark acquires the counter lock and inspects `pending` in `counter.json`:

- Input hash equals `before`: replacement did not happen; clear pending, retain the next ID.
- Input hash equals `after`: stamping happened; append the CSV record once, advance the ID.
- Missing temporary file, but a recorded absolute final path matches `after`: finish the audit.
- Missing file without a matching final export, or either hash differs: stop stamping with a
  warning; retain pending for review.

A missing temporary file is possible because PrusaSlicer copies its result to the final export
destination and then removes the temporary file. The journal retains the final name inside
`pending.row.gcode_filename`, the output hash and the proposed CSV row.

## Missing temporary file / unresolved transaction

Open **Settings → Diagnostics → Recover from exported G-code** and select the surviving
stamped export. BaseMark requires an exact SHA-256 match, then records the original result
and advances the counter without modifying the selected file. A mismatch preserves the journal.
The CLI equivalent is `basemark --recover-from "path/to/final.gcode"` (plus `--config` if used).

Opening or saving settings and performing a dry-run/check keep pending audits intact.
Use **Advance Next ID…** in Settings for a separate confirmed forward-only change.
An open settings window refreshes the counter when saving preferences. Resolve a pending
audit before advancing or changing its counter path.

Settings displays the file and parse error for unreadable configurations. Copy the original
to a backup before explicitly repairing from a valid settings file. The separate 0.9.x pilot's
configuration is read-only in the preview. Open it with the pilot release.
Normal stamping runs still recover a known transaction before assigning another ID.

If the result cannot be established, preserve the journal backup and retire the uncertain ID:
set `next` to at least `pending.next`, then set `pending` to `null`. Keep a separate written
audit note explaining the retired ID. Do not fabricate a successful stamp row in the CSV.
This deliberately allows a gap in numbering rather than possible duplicate identity.

For a read-only or locked CSV, close the spreadsheet or correct file permissions and retry.
In interactive mode a "Stamped, audit pending" dialog appears when this happens.
An existing CSV with incompatible columns must be preserved/renamed and a fresh log created
at the journal's log path before recovery. Keep both logs together as an audit history.

Never move a live counter between computers or put it on a network share in this release.
For a fresh numbering series, choose a new prefix and a new local counter file.

## Missing or reset counter

Before changing G-code, BaseMark checks the selected CSV for the proposed ID. If the ID
already exists, the export is skipped unchanged. Restore a trusted counter backup or set
**Identity & records → Next ID number** above the highest used number for that series.
Review the entire history, including archived logs, when choosing a number. Do not delete
the audit log to bypass this check. If both counter and history are lost, start a distinct
prefix/series; the software cannot reconstruct IDs from parts already in the lab.

Malformed CSV headers/rows also block stamping before file replacement. Preserve the file
and restore a backup. **Find part** and `--lookup ID` are read-only ways to inspect valid
history; conflicting duplicate entries are displayed together rather than silently selecting one.


## Uncertain file replacement

A **Verify output** result means the final bytes could not be established after a failed
write. Preserve the journal and candidate G-code. Once the file can be read, compare its
exact hash through the recovery path above. Record an unresolved export as uncertain
until the file's state is established.

The Orca companion stores reversible placement drafts separately from the hook's audit
records. See [3D editing and persistence](3d-editor.md#editing-and-persistence).
