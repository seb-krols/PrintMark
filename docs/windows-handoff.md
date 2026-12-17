# Windows handoff: build, verify and qualify BaseMark v0.4 on Windows

The engineering preview uses a separate **BaseMark Preview** installer identity and
program folder. Keep the 0.9.x pilot program, preset and records intact. Native qualification
must verify both applications side by side, the **PrintMark 3D** shortcut, WebGL startup,
separate temporary state, and preservation of settings and records through uninstall.
See [preview installation and pilot compatibility](../INSTALL.md).
The disposable installer test includes an occupied-folder canary as well as the successful
preview install, scripts, upgrade and uninstall. A native Windows test with the actual
0.9.1 pilot remains separate. Run only in a disposable Windows account or VM.


## 3D companion: new qualification work

Previously released Windows installers do not include `printmark-3d`. The new portable
build recipe includes it, but has only been exercised on Linux. Before offering it for
routine Windows use:

1. Install the wheel into a clean Python 3.11+ environment and run `printmark-3d --demo`.
   Pass: local browser opens, no CDN/internet requests are needed, WebGL 2 works, and the
   model can be orbited and a vertical face selected. On a browser without WebGL, a clear
   message must replace the model view.
2. Recess and raise `(PLA)` on a vertical side; vary height/depth/rotation/offsets. Pass:
   Boolean preview agrees with the geometry imported into Orca, and invalid coverage/depth
   blocks export while size/margin warnings can be accepted.
   Also stamp the side of a cylinder/bottle and a filleted edge. Pass: the status reads
   "follows a curved surface" with its slope, orange text follows the wall, Fit gives a
   sensible size, and text that would wrap past 45° or over a step is refused. Arrow keys,
   `[`/`]` and Ctrl+Z work in the browser.
3. Export/reopen in Orca 2.5.2 and compare with an unmarked control. Pass: stamp is a native
   negative/normal part and Orca regenerates walls around it. Repeat on actual shop projects
   with external meshes, painting, modifiers, multiple plates and chosen profiles. Inspect
   final G-code, then physically qualify specimens under the pilot procedure.
4. Keep the PrintMark master and separately re-save in Orca. Pass: PrintMark master restores
   parameters; the Orca re-save's missing manifest is detected instead of duplicating the
   cutter. This persistence limitation must be resolved before routine shop deployment.
5. Package the dedicated 3D entry point, all static browser/font assets, the Manifold kernel
   and dependency licenses. Pass: clean-machine/offline installation, upgrade/uninstall,
   display scaling, firewall behavior and browser choice are tested. No slicer binary is
   bundled by default. Signing and final license review are release work.

## Unreleased placement changes: additional Windows checks

1. With a new settings file, export a qualified coupon. Pass: stamp text is `(PLA)` with no
   printed ID; Diagnostics and CSV still contain the internal export ID. Set the template
   to `({material}) {id}` and export again. Pass: the ID is now printed and matches the CSV.
   Reopen an older settings file. Pass: its existing template is preserved.
2. Export a small solid part in interactive mode. Pass: the placement editor opens, even
   when configured height/margin recommendations cannot be met. Reduce height below 4 mm
   and place inside the suggested 2 mm margin while remaining inside solid coverage.
   Pass: readable warnings and **Apply with warnings** appear; Apply is enabled. Inspect
   exported G-code; physically qualify legibility/adhesion separately before routine use.
3. Remove all stamps, use **Add stamp**, resize and move it. Pass: a stamp can be restored,
   overlaps/out-of-solid placement disable Apply, height/margin warnings alone do not.
4. Export a three-layer part at two-layer stamp depth. Pass: editor opens with an explanation
   and Apply disabled; skip leaves G-code and counter unchanged. Change depth to one layer
   in Settings and re-export. Pass: placement is available if adequate solid coverage exists.
5. At 100%, 125% and 150% display scaling, check the recommendation banner, warning text and
   Apply button fit on screen and are readable. Test keyboard Enter acceptance and Esc skip.
   Automatic mode must continue to enforce configured height and margin without a dialog.

**Audience:** an engineer or coding agent working on a **Windows 10/11 x64 PC**, ideally one of
the UBC IGEN 3D Print Shop's slicing PCs or an identical image. Everything that could be done
and tested on Linux is already done. This file lists what **only Windows can prove**, in order,
with exact commands, pass criteria and what to report back.

Repository: `https://github.com/seb-krols/PrintMark` (private). Application name: **BaseMark**.
Owner: Sebastians Krols. The shop slices with **PrusaSlicer** for **Original Prusa MK3S/MK3S+**
printers and some **Bambu Lab** printers, and exports plain G-code.

## 0. Ground rules

- **Never weaken the safety model to make something pass.** A job that BaseMark does not
  fully understand must be exported **unchanged** (a "safe skip"). Do not add motion, mode,
  tool or conditional commands to `PASSIVE`, and do not catch-and-ignore parser errors.
- Do not print the G-code files in `tests/fixtures/`. Their start sequences are software
  fixtures. Always slice `examples/basemark-coupon.stl` with the shop's own printer profile.
- Work on a branch (for example `windows-qualification`). Do not push to `main` or create
  releases without the owner's approval. Keep commits small, with the reason in the message.
- Record every result, pass or fail, in `docs/verification.md` (section "Windows") with the
  Windows build number, PrusaSlicer version and date. A failure with a clear log is useful.
- Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest` before any commit.

## 1. Background you need

| Topic | Where |
| --- | --- |
| What BaseMark does and its settings | `README.md` |
| End-user install guide (keep it accurate) | `INSTALL.md` |
| Safety, commit/journal and recovery design | `docs/architecture.md`, `docs/recovery.md` |
| Print-shop test day | `docs/pilot-checklist.md`, `docs/lab-validation.md` |
| Build scripts | `packaging/build_windows.ps1`, `packaging/basemark.spec`, `packaging/windows_installer.iss`, `packaging/package_release.py` |
| Installed-app test | `packaging/test_windows_install.ps1` |
| CI (manual-only, not used) | `.github/workflows/ci.yml`, `windows.yml`, `release.yml` |

Key facts:

- `basemark.exe` is the **console** hook PrusaSlicer runs: `"…\basemark.exe"` plus the G-code
  path, which PrusaSlicer appends as the **last argument**. It edits the temporary file in place.
- `basemark-desktop.exe` is the **windowed** settings app (Start-menu shortcut). Since v0.4 it
  also accepts the full hook command line, so it can be used as a console-free hook (task 6).
- v0.4 builds **one folder** (`dist\BaseMark\` = both executables + `_internal\`), not one-file
  executables. This avoids unpacking about 40 MB to `%TEMP%` on every export. On Linux, start-up
  fell from 0.66 s to 0.11 s.
- Per-user data: `%APPDATA%\BaseMark\` (`config.toml`, `counter.json`, `log.csv`,
  `last-export.json`, `*.lock`). Uninstall must never delete it.
- PrusaSlicer on Windows is believed **not to show a post-processor's stderr**. That is why
  interactive mode now shows a "Not stamped: reason" dialog (`notify_skips`) and every run
  writes `last-export.json`. Verify this belief in task 5.

## 2. Build on Windows

The repository **does not use GitHub Actions**: the account has no Actions billing, so every
run fails before starting (`startup_failure`). The workflow files are manual-only; do **not**
trigger, schedule or "fix" them. Build and test locally:

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.12 -e
winget install --id astral-sh.uv -e
winget install --id JRSoftware.InnoSetup -e
# new terminal, then:
git clone https://github.com/seb-krols/PrintMark.git
cd PrintMark
Set-ExecutionPolicy -Scope Process Bypass
.\packaging\build_windows.ps1        # lint, tests, one-folder build, frozen smoke test, ZIP, installer
.\packaging\test_windows_install.ps1 # install to a path with spaces/é, stamp, upgrade, uninstall
```

Pass: both scripts end without an exception. `dist\` contains
`basemark-0.4.0-windows-x64-setup.exe`, `basemark-0.4.0-windows-x64.zip` and `.sha256` files.
`test_windows_install.ps1` prints the MK3S export time. Report it.

If `build_windows.ps1` fails, fix the cause in the scripts/spec (not by skipping checks) and
note it. Likely spots: Inno Setup path (`ISCC.exe` under `Program Files (x86)\Inno Setup 6`),
`collect_data_files` not finding `Lato-Bold.ttf`, Tcl/Tk data in the one-folder build.

## 3. Native test suite on Windows

```powershell
uv sync --frozen --extra dev
uv run pytest -ra
```

Pass: all tests pass. Tk tests run (not skipped) on a desktop session. Pay attention to:
`test_hardlinked_lock_cannot_truncate_gcode` (NTFS hard links), file-lock tests (`filelock`
uses `msvcrt` on Windows), `test_windows_replace_retries_transient_locks`, CRLF handling
and UI tests at the machine's display scaling. Fix genuine Windows bugs in code with a
regression test. Do not mark tests as skipped to get green.

## 4. Installer behaviour

Using the built `setup.exe` on a normal (non-admin) shop account:

1. Install with defaults. Expect `%LOCALAPPDATA%\Programs\BaseMark\` with `basemark.exe`,
   `basemark-desktop.exe`, `_internal\`, docs and examples, plus a Start-menu entry
   **BaseMark Settings**. Record the SmartScreen/Defender prompts (the build is unsigned).
2. If institutional policy (AppLocker/WDAC) blocks executables under the user profile, test an
   all-users install from an admin prompt: `setup.exe /ALLUSERS` → `C:\Program Files\BaseMark`.
   Both modes are enabled in `windows_installer.iss` (`PrivilegesRequiredOverridesAllowed`).
3. Upgrade: install v0.4 over itself (and over v0.3 if you have it). Settings, counter and log
   must be byte-identical afterwards; `_internal\` must be replaced cleanly (`[InstallDelete]`).
4. Uninstall from Windows Settings. The program folder disappears; `%APPDATA%\BaseMark` stays.

## 5. Real PrusaSlicer integration (the most important task)

Install the PrusaSlicer version the shop uses (record it; 2.8.1 was used on Linux). Select
**Original Prusa i3 MK3S & MK3S+**, print preset **0.20mm QUALITY @MK3**, filament
**Prusament PLA** (then PETG). Set **Expert mode**, binary G-code **off**, arc fitting **off**.

1. Open BaseMark Settings, set prefix `T`, **PrusaSlicer setup → Copy command**, paste it into
   *Print Settings → Output options → Post-processing scripts*. Save the preset.
2. Slice `examples\basemark-coupon.stl` and **Export G-code** to a local folder.
   - The placement window must appear **in front of PrusaSlicer with keyboard focus**: Enter,
     Esc, arrows, R, +/−, Del must work without clicking first.
   - Apply. Then check: the exported file's first line is `; BASEMARK stamp T001…`.
     Diagnostics shows STAMPED with the final file name. `log.csv` has the row.
   - Open the exported file in **G-code Viewer**: mirrored text gaps in layers 1–2, a full
     roof in layer 3, all other layers unchanged.
3. Plate with **three objects** (coupon + two small parts) → one stamp per part that fits,
   message "on N of M parts". Remove one stamp with Del and apply.
4. **Skip paths:** (a) Esc → export unchanged, no ID consumed. (b) Turn arc fitting on →
   export → a **"BaseMark · Not stamped"** dialog names `G2`/`G3`, the file is unchanged.
   (c) Open `log.csv` in **Excel**, export → expect a "Stamped, audit pending" dialog
   mentioning Excel. Close Excel, then the next export or Diagnostics must recover cleanly.
5. Does PrusaSlicer show **stderr** from a post-processor on Windows? Run a hook with an
   invalid option (`--bogus`) and record what PrusaSlicer displays. Update the docstring of
   `notify_skip` in `src/basemark/popup.py` and `INSTALL.md` with the finding.
6. Measure end-to-end export time (Export click → file written) for the coupon and for a
   realistic shop job (≈ 2–5 MB G-code), first export after boot and warm. Target: < 2 s of
   BaseMark time, excluding operator interaction. If Defender scanning dominates, document
   the measured effect. Do **not** add AV exclusions without IT approval.
7. `--dump-env` once through the hook and attach `%APPDATA%\BaseMark\environment.json`
   (review it for personal paths first).

If any step fails, capture: the exported G-code (original and stamped), `last-export.json`,
`log.csv`, `counter.json`, a screenshot, and the PrusaSlicer version.

## 6. Console window and quiet hook

When PrusaSlicer runs `basemark.exe`, does a console window flash or stay open? Record it.
If it is distracting, test the windowed executable as the hook:

```text
"C:\Users\<user>\AppData\Local\Programs\BaseMark\basemark-desktop.exe"
```

It accepts the same arguments (see `src/basemark/desktop.py`). Verify stamping, the
placement window, the "Not stamped" dialog and `last-export.json` all work with it. If it is
reliable, make **Copy command** in `settings_ui.py` offer it on Windows and update `INSTALL.md`
and the tests (`test_desktop_launcher_copies_console_hook`). Otherwise leave `basemark.exe`.

## 7. Windows UI quality

- Check the settings window and placement window at **100 %, 125 % and 150 %** display
  scaling (`dpi_aware()` in `ui_common.py` enables system DPI awareness). Text must be crisp
  and every button visible at 1366×768 and 1920×1080. Fix layouts if something is clipped.
- Fonts: the UI asks for "Segoe UI". The printed stamp uses the bundled Lato Bold and does not
  depend on installed fonts.
- Take new screenshots on Windows for `docs/images/` only if they are clearer than the
  current Linux ones. Do not include personal names or real student file names.

## 8. Lab environment questions (ask the shop, then configure)

1. **Roaming profiles / folder redirection.** Run `echo %APPDATA%` on a shop PC. If it is a
   `\\server\…` path or a mapped network drive, BaseMark refuses to stamp (network storage is
   not supported for the counter). Then set *Identity & records → Counter file* to
   `%LOCALAPPDATA%\BaseMark\counter.json` and *CSV log file* to
   `%LOCALAPPDATA%\BaseMark\log.csv` (environment variables are expanded).
   If profiles roam, the prefix in `config.toml` also roams: every PC would share it. In that
   case put the config on local disk too and add `--config "C:\…\config.toml"` to the hook.
2. **Shared vs personal Windows logins.** Config is per Windows user. If several accounts slice
   on one PC, each needs its own prefix, or all must point at one local `--config` they can write.
3. **How many slicing PCs?** Assign prefixes (`A`, `B`, …) and record them in the lab log.
4. **Backups:** agree where *Back up records…* ZIPs go (for example a weekly copy to the shop share).

## 9. Bambu Lab printers

PrusaSlicer 2.8.1 has **no bundled Bambu profiles**. Find out how the shop slices for Bambu:

- **Bambu Studio / OrcaSlicer:** BaseMark is not integrated; those slicers usually send
  `.gcode.3mf` packages. Out of scope for v0.4. Record what the shop uses.
- **PrusaSlicer with a custom Bambu printer profile:** export a coupon with that profile and
  run `basemark.exe --check file.gcode`. It lists **every** unsupported command at once.
  - Non-motion notifications (for example `M991` layer change): after reading the profile's
    custom G-code, they may be added under *PrusaSlicer setup → Extra allowed M-codes*.
  - `M620/M621/M622/M623` (AMS / conditional blocks), `M1002` with conditional logic, `G29.x`,
    `G380`, or motion inside conditional blocks: **do not** work around these. Report the
    exact start/end/layer-change G-code. Safe support needs a parser change with tests.
  - If the owner permits redistribution, add the exported coupon as a fixture with a test in
    `tests/test_shop_profiles.py`, with provenance in `tests/fixtures/README.md`.
- Confirm how the printed file reaches the Bambu printer (SD card, network, Bambu Handy).
  A plain `.gcode` file must be accepted by that route.

## 10. Physical pilot (with shop staff)

Follow `docs/pilot-checklist.md`: unstamped control plus stamped coupons on MK3S (PLA/smooth,
PETG/textured), then each Bambu model. Record results in a copy of `examples/lab-results.csv`
with photos. Software tasks 2–5 must pass first.

## 11. Report back

Open a pull request from your branch (do not merge it) containing:

- `docs/verification.md`: a "Windows" section with versions, pass/fail per task, timings.
- Code/script fixes with tests. `INSTALL.md` corrections for anything a user would hit.
- A short summary in the PR description: what works, what failed, open questions for the
  owner (signing certificate, lab IT policy, Bambu workflow).

Definition of done for the Windows part: a locally built installer passes
`test_windows_install.ps1`; the full test suite passes natively; tasks 4–7 pass on a shop-like
PC with the real PrusaSlicer MK3S QUALITY preset; findings are documented.
