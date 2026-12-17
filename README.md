# BaseMark

**Material identity, printed in.** BaseMark writes the material, such as `PLA` or `PETG`, into
the parts you print. Even a failed print or a loose part found on a shelf can then be sorted
into the right recycling bin. It works in two ways:

| | Underside labels | 3D labels |
| --- | --- | --- |
| Slicer | PrusaSlicer | OrcaSlicer |
| Where | Bottom of every part | Any face you choose |
| How | By itself, on every export | You place it in the [3D editor](#3d-labels-for-orcaslicer), before slicing |

Underside labels work on the exported G-code: in the first two layers each letter becomes an empty
pocket with its own wall line around it, so the label is a crisp recess you read from below.
The rest of the print is not changed.

Built at the UBC IGEN 3D Print Shop by Sebastians Krols. PrintMark is the repository;
BaseMark is the application.

> **Status: 0.10 beta.** The software is tested; neither kind of label has been confirmed in
> print yet. Print a test part on each printer and material before relying on it
> ([first print test](docs/pilot-checklist.md)).

![The export window: a plate with three parts; the smallest has no room for a label](docs/images/placement.png)

## What it does

- **Labels every part on the plate.** Each part gets its own `PLA`; parts too small for a
  label are left unstamped, and the notice says so.
- **Runs by itself.** It starts when you click **Export G-code** (or **Send to printer**) in
  PrusaSlicer, not when you slice. A window shows where the labels go; press **Enter** to
  accept. It can also place them automatically without asking.
- **Tells you the result.** A small notice in the screen corner says *Stamped PLA* or why
  an export was left unchanged.
- **Works with OctoPrint and PrusaLink.** Jobs sent with **Send to printer** are stamped
  just like exported files.
- **Warns about missed jobs.** If someone exports or sends a job with a print preset that
  isn't set up for BaseMark, a warning appears, so unlabelled parts aren't missed. It can be
  turned off.
- **Optional part numbers.** Switch them on for `PLA 001`, `PLA 002`, … and look any number
  up later under **Find part**.
- **Fails safe.** If BaseMark cannot handle a file with certainty (unusual G-code, too
  little solid area), it leaves the file exactly as PrusaSlicer made it.
- **Free for noncommercial use.** Hobbyists, student teams and schools use it for free;
  businesses need a license. See [License and commercial use](#license-and-commercial-use).

## Install (Windows)

1. Open [**Releases**](https://github.com/seb-krols/PrintMark/releases) and download the
   newest `basemark-…-windows-x64-setup.exe`.
2. In PrusaSlicer, select the printer and print preset you normally use, then **close
   PrusaSlicer**.
3. Run the installer. Keep **Connect PrusaSlicer now** ticked and click **Install**.

That's it. The installer needs no administrator rights or Python. It installs to
`%LOCALAPPDATA%\Programs\BaseMark`. In PrusaSlicer it adds `… + BaseMark` copies of your
selected presets and selects them. Your own presets are not changed. BaseMark then opens and
should say **Ready to stamp**. Upgrades keep all settings and history.

<details>
<summary>Windows warning, checksums, unattended install, portable ZIP</summary>

The build is not code-signed, so Windows may say *Windows protected your PC*: choose
**More info → Run anyway** after checking the file came from this repository. To verify a
download, `Get-FileHash .\basemark-…-setup.exe` must match the `.sha256` file next to it.

Unattended install: `basemark-…-setup.exe /VERYSILENT` (PrusaSlicer closed; add
`/CONNECT=no` to leave PrusaSlicer alone). A portable ZIP is attached too; keep its `.exe`
files and the `_internal` folder together. The [installation guide](INSTALL.md) covers manual
setup, upgrades and removal.
</details>

## First test (about 10 minutes)

1. **Open BaseMark** from the Start menu. The **Overview** must say **Ready to stamp**.
   If not, close PrusaSlicer and click **Set up PrusaSlicer**.
2. **Slice the test part.** In PrusaSlicer, import
   `%LOCALAPPDATA%\Programs\BaseMark\examples\basemark-coupon.stl`, slice, and click
   **Export G-code**.
3. **Confirm the label.** The *Stamp this export* window opens. Press **Enter**.
4. **Check the result.** A corner notice says *Stamped PLA*. Open the exported file in
   PrusaSlicer's **G-code Viewer** (File → G-code preview): the first layers show the
   mirrored text as gaps. The normal slicer preview still shows the paths from before
   BaseMark.
5. **Print it** under normal supervision and read the label on the underside.

![BaseMark's Overview: ready to stamp, the label, and the stamping options](docs/images/overview.png)

## Everyday use

### The export window

PrusaSlicer waits while this window is open. Everything is shown **from below**, as you will
read it on the part.

| To | Do |
| --- | --- |
| Accept all labels | **Enter** or the green button |
| Move a label | Drag it |
| Make it bigger or smaller | **+** / **−** (4 mm by default, down to 2 mm by hand) |
| Cut it deeper or shallower | **1**, **2** or **3** layers (every part on the plate) |
| Turn it 90° | **R** |
| Let BaseMark choose again | **A** (Auto place) |
| Pick another part | Click it, or **Tab** |
| Leave one part without a label | Select it, switch off **Stamp this part** |
| See a small part up close | **Z** or double-click (Zoom to this part) |
| Export without any label | **Esc** (Skip) |

A label must fit entirely inside the part's solid area (it turns red if not). Prefer no
questions? Choose **Place automatically** on the Overview.

Size and depth chosen here apply to this print only. To change the defaults, set **Text
height** and **Depth** on BaseMark's Overview (or its Stamp page) and click **Save changes**.
To find the best settings, print the same part a few times with different sizes and depths
and compare the undersides; the window shows the depth in mm.

### Plates with several parts

Every part on the plate gets a label, placed on its largest flat area. Parts are told apart
by PrusaSlicer's **Label objects** option (Print Settings → Output options), which Prusa's
own printer profiles have on. Without it, every separate patch of first-layer plastic counts
as a part, so a part with several feet may get several labels. If you prefer one label per
plate, switch off **Every part on the plate** on BaseMark's **Stamp** page; then only the
largest part is labelled.

### Printing over the network (OctoPrint, PrusaLink)

BaseMark runs on **Send to printer** too: PrusaSlicer makes a temporary copy of the job, runs
BaseMark on it (the export window opens as usual) and only then uploads it. Your printer
gets the labelled file; the notice says, for example, *part.gcode (sent to OctoPrint)*.

To set it up, select your network printer (PrusaSlicer's *physical printer*) and its print
preset, close PrusaSlicer, and click **Set up PrusaSlicer** in BaseMark. The Overview then
shows *Send to printer runs BaseMark too*.

- **Several printer models** (say MK3S and MINI) have different print presets. Select each
  printer and its usual print preset once and run **Set up PrusaSlicer** each time; the
  `… + BaseMark` presets from earlier stay.
- **Upload and Print** starts the print right after the upload. If you press **Esc** in the
  export window, the job is printed without a label.
- **Uploading through OctoPrint's web page** works as long as the file was made with
  **Export G-code** from a `… + BaseMark` preset. Slicing inside OctoPrint is not supported.

### Notices

After each export a notice appears in the screen corner for a few seconds:

- **Stamped PLA**: done. With several parts it says how many, e.g. *Stamped PLA on 2 of 3
  parts* when one part had no room.
- **Export not stamped**: the reason is shown (part too small, arc moves, …). The file was
  exported unchanged.
- **Exported without BaseMark** / **Sent to the printer without BaseMark**: the job came
  from a print preset that doesn't run BaseMark, or was binary G-code. Select a
  `… + BaseMark` preset, or set the preset up in BaseMark.

![Warning after an export from a preset without BaseMark](docs/images/notice.png)

The last warning comes from a small background check that starts with Windows. It looks
only at new G-code files in PrusaSlicer's export folders, your Downloads and Desktop, and at
the temporary copy PrusaSlicer uploads on **Send to printer**. It never changes them. Both
kinds of notice can be switched off on the Overview.

### Part numbers and Find part

Switch on **Add a part number** (Overview) for labels like `PLA 001`. Every export then uses
the next number. Every part on that plate carries the same number, and BaseMark records the
export: time, material, file name, objects and a checksum of the file. To identify a part,
open **Find part** and type the number as printed, e.g. `042`, with `?` for a character you
can't read. Without part numbers
nothing is counted or recorded.

![Find part: looking up the number printed under a part](docs/images/find-part.png)

Settings change only when you click **Save changes** (Ctrl+S). Closing with unsaved changes
asks first.

## 3D labels for OrcaSlicer

Open **3D editor** in the BaseMark app (or **PrintMark 3D** in the Start menu). It opens in your
web browser but runs on this PC only.

1. Load an STL or an unsliced OrcaSlicer project (`.3mf`) and click the face for the label.
2. Check the material, height and depth. **Fit** suggests a size. The editor refuses a label
   that hangs off the part, cuts through it or wraps around an edge.
3. **Review job**, then download the marked copy for OrcaSlicer. Keep the *editable master*
   too if you may want to change the label later.
4. Slice the marked copy in OrcaSlicer and look at the label in the preview.

![A reviewed job with one recessed label](docs/images/editor-two-object-review.png)

Close the editor's small text window when you are done. **Continue last draft** picks up
unfinished work. The label becomes a normal part of the OrcaSlicer project, so the slicer
makes its walls. Letters keep their holes here, unlike on the underside. Part numbers and the monthly limit apply to underside labels only.
Details and limits: [3D editor guide](docs/3d-editor.md).

## Text size and small parts

This section is about underside labels.


The default text is **4 mm** tall (capital letters); a part too small for that gets 3 mm.
Each letter is a cutout: in the stamped layers no plastic goes into it, a wall line runs
around it, and the layer above bridges over. The slicer's lines are rejoined around the
letters, as if the model had them as holes, so the nozzle does not cross them and print time
stays about the same. Letters have no inner islands: *P*, *A*, *0* and the like are one full
cutout, so `0` and `8` are told apart by their outline only.

Letter strokes are at least 0.8 mm wide, because a narrower gap closes up when the first
layer is squashed. That is the font's own width from about 4.3 mm; smaller text is thickened
to reach it. Letters are spaced at least 1 mm apart so each one has room for its wall.

| Label | Text size at 4 mm | At 3 mm | Smallest flat bottom (3 mm text, 1.5 mm edge margin) |
| --- | --- | --- | --- |
| `PLA` | 11.3 × 4.1 mm | 9.6 × 3.2 mm | about 13 × 6 mm |
| `PETG` | 15 × 4.1 mm | 12.9 × 3.3 mm | about 16 × 6 mm |
| `PLA 001` | 23.1 × 4.1 mm | 19.3 × 3.3 mm | about 22 × 6 mm |

Smaller parts are left without a label (and the notice says so). For an occasional small
part, the **−** button goes down to 2 mm. Print a test first: below 3 mm the letters may not
be readable. A part with a 1 × 2 mm base cannot carry any letter.

## What BaseMark skips

A skipped export is never changed. The notice and the Overview show the reason.

| Skip reason | What to do |
| --- | --- |
| *G2 is unsupported* | Turn arc fitting off (Print Settings → Advanced). `… + BaseMark` presets already have it off. |
| *binary/packaged G-code* | Use plain G-code (Printer Settings → General → Firmware). `… + BaseMark` printer presets already do. |
| *does not fit* / *no solid surface* | The bottom is too small, has too many holes, or has fewer than 3 solid bottom layers. |
| *too thin for 2 layers* | The part needs 4 layers, or the label would show on top. Use 1 layer of depth, or print it without a label. |
| *multiple tools* | Multi-material and multi-tool prints are not supported yet. |
| *non-increasing layers* / *non-planar* | Sequential printing ("complete objects") and vase mode are not supported. |

The full list of supported G-code is in the [reference](docs/reference.md#supported-g-code).

## Troubleshooting

**Nothing happens on export.** Slicing alone does not run BaseMark: click **Export G-code**
(Ctrl+G). Then click **Check again** on the Overview. It reads PrusaSlicer's *saved* presets
and lists what is missing. Changes in PrusaSlicer only count once the preset is saved, and
opening a `.3mf` project can switch back to the presets stored in it.

**The export window is hidden.** It stays on top and flashes in the taskbar if Windows
doesn't let it take focus. PrusaSlicer waits until you press Enter or Esc.

**Something else.** See the [installation guide](INSTALL.md#troubleshooting) and, for a
stopped export that left a record half-written, [recovery](docs/recovery.md).

## Tested with

Software checks with the test part (plain G-code, arc fitting off) through the real slicer:

| PrusaSlicer | Stock printer profiles that stamp |
| --- | --- |
| 2.9.6 | MK4S (PLA, PETG), CORE One, MK4 Input Shaper, MK3.9S, XL Input Shaper (single tool), MINI Input Shaper, i3 MK3S |
| 2.7.4 | MK4 / MK4 Input Shaper (PLA, PETG, plates of several parts, **Send to printer** to OctoPrint), MK3.9, XL, MINI, i3 MK3S |
| 2.8.1 | Regression fixtures, i3 MK3S hook and the official MK3S QUALITY preset (Linux) |

3D labels were exported, re-opened and sliced with OrcaSlicer 2.5.2 on Windows and Linux.

OctoPrint uploads were tested against a local test server that answers like OctoPrint, not yet a real OctoPrint printer.
Bambu printers have not been tested yet. None of this replaces printing test parts.

## License and commercial use

BaseMark is **free for noncommercial use and paid for commercial use**. It is
*source-available* under the
[PolyForm Noncommercial License 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0/):
anyone may read, use and change the code, but not to make money with it.

| Who | Cost | What to do |
| --- | --- | --- |
| Hobbyists, makers, clubs | Free | Just install it. |
| Student groups and design teams | Free | Just install it; ask for a free key if 30 stamps a month is not enough. |
| Schools, universities, makerspaces, charities, public bodies (noncommercial work) | Free | As above. |
| Businesses, print services and print farms, anyone selling prints or products made with it | Paid license | Contact the author before use. |

**Monthly limit.** Without a license key, BaseMark stamps up to **30 exports per calendar
month**. The *Stamped* notice counts down the last 10. 3D editor labels do not count. After that, exports are saved
**unchanged** and the notice says whom to contact; stamping starts again next month. A
license key removes the limit: enter it under **Advanced → License**. The Overview always
shows the current count.

**Get a key or a commercial license:** email **sebastians.krols@gmail.com** with your
organisation, what you print, and roughly how many exports a month.

The limit is a friendly reminder, not copy protection; the [LICENSE.md](LICENSE.md) is what counts.
[LICENSING.md](LICENSING.md) explains the terms in plain language, with examples.
Contributions are welcome under the terms in [CONTRIBUTING.md](CONTRIBUTING.md).

## More documentation

- [Installation guide](INSTALL.md): manual setup, upgrades, removal, troubleshooting.
- [3D editor guide](docs/3d-editor.md): placement, drafts, editing a saved label, limits.
- [Reference](docs/reference.md): every setting, filament-note overrides, command line,
  record files, supported G-code.
- [Lab test plan](docs/lab-validation.md), [verification record](docs/verification.md),
  [recovery](docs/recovery.md), [architecture](docs/architecture.md),
  [roadmap](docs/roadmap.md), [changes](CHANGELOG.md).

## Development

```sh
uv sync --extra dev
uv run basemark --demo        # the export window with a sample plate
uv run basemark --settings    # the BaseMark app
uv run pytest
uv run ruff check .
```

Python 3.11+ with Tk. Windows installers are built locally with
`scripts\build_windows.ps1` and attached to Releases, because GitHub Actions currently stops
before any job starts (see [verification](docs/verification.md)).

BaseMark works offline: no accounts, cloud service or telemetry; the license check and the
monthly count stay on the PC. The bundled Lato Bold font keeps its
[SIL Open Font License](src/basemark/assets/OFL.txt); see
[third-party notices](THIRD_PARTY_NOTICES.md).
BaseMark subtracts toolpaths; it does not reslice, so very fine lettering can soften. The
label is only as accurate as the filament selected in PrusaSlicer, and is not a material
certification.
