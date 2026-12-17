## 0.10.0a2 3D preview

This preview branches from 0.4 and does not replace the separate 0.9.x Windows releases.
Use `uv run printmark-3d --demo`, or install the preview wheel into a Python 3.11+ environment.
A locally built Linux portable archive includes `printmark-3d`; extract the whole archive,
keep `_internal` beside it, and run `./printmark-3d --demo`. A WebGL 2 browser is required.
The Linux binary is built on Arch Linux; older glibc systems may need the wheel/source.
Recover valid unexported work with `printmark-3d --recover`. See [the guide](docs/3d-editor.md).
Windows/macOS binaries and physical prints have not been qualified for this preview.
The older Windows pilot instructions below describe the 0.4 foundation.

### Separate 0.9.x pilot

The preview Windows build uses **BaseMark Preview** as its own installer identity and
program directory. Keep the pilot and its copied Prusa preset command pointed at the
original `BaseMark\basemark.exe`. Verify the side-by-side installer on native Windows
before distributing this preview. For desktop evaluation use the portable 3D entry point.

| Artifact | 0.9.1 pilot and preview relationship |
| --- | --- |
| Program and preset | Both have `basemark.exe` and `basemark-desktop.exe`. The pilot also has its startup watcher. The preview has `printmark-3d.exe`. |
| Settings | Both discover the existing BaseMark folder. The pilot writes `config_version = 2` and can include `notify`, `every_part` or `warn_unstamped`. The preview refuses these settings before record writes. An alternate config also rejects the pilot prefix and direct or hard-linked paths to its records. |
| Counter and CSV | Default `counter.json` and `log.csv` names, journal shape and audit column names overlap. Matching headers do not establish ownership of a numbering series. |
| Backups | The preview can back up its config, counter and log in one ZIP. Preserve the pilot's original directory and a separate copy of its records for rollback. |

Evaluate the preview hook only with disposable configuration and records, or a separate
approved numbering series. The owner must approve a field-by-field migration and a rollback
trial before any live migration. A native Windows run still needs to confirm refusal of an occupied pilot installation folder before any payload write. The historical instructions below refer to the older
installer and records.

Proposed migration mapping, pending approval:

| Pilot fields | Preview handling to verify |
| --- | --- |
| `enabled`, `mode`, `template`, `text_height_mm`, `min_text_height_mm`, `layers`, `margin_mm`, `material_map`, `label` | Copy the pilot's resolved values and validate the expanded label. The releases have different defaults, so comparing sparse TOML alone is insufficient. |
| `notify`, `every_part` | Review proposed equivalents `notify_skips` and `stamp_all_parts` with the operator. |
| `config_version`, `warn_unstamped` | Record the source schema in migration evidence. The preview has no background watcher. |
| `counter_prefix`, `counter_digits`, `counter_next`, `counter_file`, `log_file` | Preserve the actual saved series and CSV history in the backup. Resolve any pending transaction under the owning release. Run a disposable forward and rollback trial. A separate active preview must use a different series. |
| `allowed_commands` | Begin with the preview's own reviewed command settings. |

# Install BaseMark on Windows

The new [PrintMark 3D companion preview](docs/3d-editor.md) currently runs from Python/source
with `uv run printmark-3d --demo`. The Windows installer described below installs the existing
PrusaSlicer underside utility; it has not yet been extended/qualified for the 3D companion.

BaseMark is the application in the **PrintMark** repository. It targets Windows 10/11 x64,
PrusaSlicer and plain-text G-code. Python is not needed. Printer/profile qualification and
physical coupon tests are still required ([pilot checklist](docs/pilot-checklist.md)).

**Getting the installer:** builds are made locally on a Windows PC with the command at the
end of this guide (the repository does not use GitHub Actions). The first Windows build is still
to be made and verified; see the [Windows handoff](docs/windows-handoff.md).

## 1. Install

A Windows build produces these files in `dist\`:

- `basemark-0.4.0-windows-x64-setup.exe`: the recommended installer.
- `basemark-0.4.0-windows-x64.zip`: portable alternative. Extract the **whole folder** to a
  permanent local location; `basemark.exe` needs the `_internal` folder beside it.
- `.sha256` files: compare with `Get-FileHash <file> -Algorithm SHA256` in PowerShell.

Run the setup. By default it installs **for the current user** to
`%LOCALAPPDATA%\Programs\BaseMark` without administrator rights and adds **BaseMark Settings**
to the Start menu. If lab policy blocks programs in the user profile, an administrator can
install for all users into Program Files: `basemark-0.4.0-windows-x64-setup.exe /ALLUSERS`.

The builds are unsigned, so Windows SmartScreen may warn ("Windows protected your PC" →
**More info → Run anyway**). Check the source and checksum first. If your institution blocks
unsigned software, ask its IT administrator to deploy it.

## 2. Connect PrusaSlicer

1. Open **BaseMark Settings** from Start (portable: `basemark-desktop.exe`).
2. **Identity & records**: choose a unique PC prefix (`A`, `B`, …) and **Save settings**.
3. **PrusaSlicer setup → Copy command**. This copies the quoted path of the installed
   `basemark.exe`, for example:

   ```text
   "C:\Users\Lab\AppData\Local\Programs\BaseMark\basemark.exe"
   ```

4. In PrusaSlicer switch to **Expert mode**, open *Print Settings → Output options →
   Post-processing scripts* and paste the command on its own line. Save the print preset as
   a recognisable copy, e.g. `0.20mm QUALITY @MK3 + BaseMark`.
5. In the same preset: **binary G-code off** (*Printer Settings → General → Firmware*), **arc
   fitting off**, single extruder/filament, no vase mode or sequential printing. The default
   2-layer stamp needs at least 3 solid bottom layers (MK3 presets have 4).

PrusaSlicer adds the temporary G-code file name itself; do not add a file name. Every print
preset that should stamp needs the hook. Optional additions after the quoted path:
`--mode auto` (no placement window) or `--config "D:\BaseMark\config.toml"`.

## 3. Check, then print a coupon

1. Import `examples\basemark-coupon.stl` from the install folder. Use your real printer,
   filament and sheet presets. Export once **without** the hook to keep an unstamped control.
2. BaseMark **Diagnostics → Check G-code…** on that file. It uses your saved settings, changes
   nothing and uses no ID. A problem is shown with every unsupported command listed.
3. Export with the hook. The placement window shows the part(s) **from below**. Each separate
   eligible part gets the material stamp, such as `(PLA)`. **Enter** applies, including any
   visible text-height or edge-margin warnings. Managers make that choice. Diagnostics then
   shows the result. To print numbering too, set **Stamp → Label template** to `({material}) {id}`.
4. Open the **exported file** in PrusaSlicer's G-code Viewer (*File → G-code preview*). The
   normal preview shows the toolpaths from before post-processing.
5. Print under normal supervision: MK3S PLA/smooth first, then PETG/textured. Follow the
   [pilot checklist](docs/pilot-checklist.md) and the [test matrix](docs/lab-validation.md).

For Bambu printers, the transfer route must accept plain `.gcode` exported by PrusaSlicer.
BaseMark does not package `.gcode.3mf` files.

## Daily use

- **Placement window:** drag a stamp or use the arrow keys (Shift = 2 mm). **R** rotates,
  **+/−** resizes, **Del** removes the selected stamp (e.g. on a sealing face), **Ctrl+Tab** selects
  the next one when the canvas has focus, **Esc** skips the whole label (nothing changes, no ID used).
- **Small parts:** the window opens even if the recommended height/margin cannot be met.
  **+/−** can go below the recommended text height; **Apply with warnings** accepts those
  choices. **Add stamp** restores a removed stamp or adds one when automatic placement fails.
  Solid material through the recess and roof remains required. Thin parts open for inspection;
  if there is no solid area, lower **Depth (layers)** in Settings and export again.
- **Existing settings:** upgrades retain your saved template. Change it to `({material})`
  for material only. Internal export IDs and history remain active with either template.
- **"BaseMark · Not stamped" dialog:** the job was exported **unchanged**; the reason is
  shown. Fix it (for example arc fitting) and export again, or print it unlabelled.
  Turn this off with *Stamp → Explain skipped exports*. Automatic mode never shows it.
- **Find part:** *Settings → Find part*, type the printed ID. `?` replaces an unreadable
  character (`A0?2`). Each PC keeps its own history, so search on the PC with that prefix.
- **Back up:** *Identity & records → Back up records…* writes a dated ZIP of `config.toml`,
  `counter.json` and `log.csv`. Do this regularly. **Open records folder** shows the live files.
- **Skip one job in automatic mode:** temporarily add `--off` after the quoted path.
- **Upgrade:** close BaseMark windows and run the newer installer. The install path, settings
  and ID history are kept. Keep a copy of the last qualified installer.
- **Uninstall:** remove the hook from every PrusaSlicer preset first, then uninstall in
  Windows Settings. `%APPDATA%\BaseMark` (settings and records) is deliberately kept.
- **New PC:** install normally and assign a **different** prefix. Never share a live counter
  over a network drive and never reuse another PC's numbering series.

## Storage location and lab IT

Settings and records live in `%APPDATA%\BaseMark\`. The counter and log must be on a
**local disk**: BaseMark refuses to stamp if they resolve to a network share or mapped
network drive. On PCs with roaming profiles or folder redirection, set *Counter file* and
*CSV log file* to `%LOCALAPPDATA%\BaseMark\counter.json` and `%LOCALAPPDATA%\BaseMark\log.csv`
(environment variables are expanded). If the whole profile roams between PCs, also keep the
config locally and add `--config "C:\path\config.toml"` to the hook, so the prefix stays per PC.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| No placement window and no dialog | The hook is missing from the selected print preset, or BaseMark is switched off. Check Diagnostics → Last export. |
| "Not stamped: … does not fit / too thin / no area is solid" | Auto mode enforces configured limits. Interactive mode opens the editor for small/thin understood jobs; a missing roof/solid area still needs fewer depth layers or an unchanged export. |
| "Not stamped: unsupported … command …" | The printer profile emits commands BaseMark does not know. All are listed. Arcs (`G2/G3`): turn off arc fitting. Others: send the list and a small export to the developer. Only reviewed **non-motion M-codes** may go in *PrusaSlicer setup → Extra allowed M-codes*. |
| "Stamped, audit pending … Excel" | The G-code **is** stamped. Close `log.csv` in Excel; the next export (or Diagnostics → Recover) finishes the record. |
| Missing temporary file / pending audit | *Diagnostics → Recover from exported G-code…* with the exact stamped file. See [recovery](docs/recovery.md). |
| "ID already exists in the audit log" | Restore the counter backup or set Next ID above the highest used number. Never delete history to clear this. |
| "… is on a network drive" | See *Storage location and lab IT* above. |
| "another export/settings window is using this counter" | Finish or close the other placement window, then export again. |
| Export fails to launch BaseMark | Re-copy the command from settings; the program may have moved or been uninstalled. |

Command-line check in PowerShell (exit 0 = can stamp or is disabled; exit 2 = cannot stamp):

```powershell
& "$env:LOCALAPPDATA\Programs\BaseMark\basemark.exe" --check "C:\Jobs\original.gcode"
```

`--dump-env` (added to the hook for one export) writes the relevant slicer settings to
`%APPDATA%\BaseMark\environment.json` and does not stamp. Review it before sharing; paths and
file names can identify jobs. `--dump-all-env` may include printer-host credentials.

## Build the Windows packages from source

On Windows with Git, Python 3.12, [uv](https://docs.astral.sh/uv/) and
[Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install` IDs are in
[docs/windows-handoff.md](docs/windows-handoff.md)):

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\packaging\build_windows.ps1         # tests, one-folder build, smoke test, ZIP and installer in dist\
.\packaging\test_windows_install.ps1  # install/stamp/upgrade/uninstall check in a temporary profile
```

PyInstaller builds must run on their target OS. For macOS/Linux use, see the [README](README.md).
