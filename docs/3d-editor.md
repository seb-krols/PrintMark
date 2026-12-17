# PrintMark 3D: labels on any face, for OrcaSlicer

The 3D editor adds raised or recessed text to 3D model surfaces before slicing: flat faces
(vertical, inclined, underside) and curved or uneven surfaces such as cylinders, domes and
fillets. OrcaSlicer generates the walls, infill, supports and printer instructions. It is
part of BaseMark since 0.10.0b1. It shares the installer, font and settings folder with the
PrusaSlicer underside labels, but works on models instead of G-code. It has not been
confirmed in print yet; see the [first print test](pilot-checklist.md).

On Windows open **BaseMark → 3D editor**, or **PrintMark 3D** in the Start menu.

## From the command line

From the checkout with Python 3.11+ and uv:

```bash
uv run printmark-3d --demo
uv run printmark-3d /path/to/model.stl
uv run printmark-3d /path/to/orca-project.3mf
```

The editor opens in your browser. It runs locally, binds only to `127.0.0.1`, uses a random
session URL, and loads its scripts from the installed package. No account, CDN or upload
service is needed. It requires WebGL 2. Ctrl+C in the terminal stops it. `--no-browser`
prints the address without opening it; `--port 8787` selects a fixed port.

1. Open an STL or an **unsliced Orca 3MF project**. STL coordinates are interpreted as mm.
2. Click the model to place the stamp. Drag to orbit, scroll to zoom, or use Fit view.
   Arrow keys nudge the stamp 0.5 mm (Shift: 5 mm), `[`/`]` rotate it 5°, and
   Ctrl+Z / Ctrl+Shift+Z (or Ctrl+Y) undo and redo placement changes.
3. Check the filament assigned in Orca. Material-linked text uses the confirmed filament.
   Custom labels keep their literal text when the filament field changes. The demo supplies
   sample PLA. An STL or an ambiguous project starts with an unknown assignment.
4. Adjust height, depth, offsets and rotation. **Fit** suggests a height from a bounded
   search up to 12 mm and prefers clearance and lower slope. It checks the exact suggested
   height. Review the changed surface, section and lowest sampled remaining wall.
5. Select **Review job** to validate the whole placement set. Resolve invalid edits or use
   **Discard invalid edit** to return to the last valid placement. Use **Clear stamp** to
   remove a saved mark. The job summary keeps findings for other objects visible.
6. Download an **editable master** for later changes and **Export for Orca** for slicing.
   These options write the same native parts with different filenames. Inspect the sliced
   result with the actual printer, filament and profile.

The source file stays unchanged. An imported Orca project's existing entry contents,
including profiles, external mesh files, painting and modifiers, are copied; only the root
model, part configuration and PrintMark manifest are changed. The browser downloads a new
project. New STL-based projects carry geometry, not a qualified printer profile.

Each object has one editable PrintMark stamp and its own undo/redo history while the
editor is open. Undo can return a new stamp to an empty surface. Clearing a saved stamp
records a removal. A model open or recovery starts a new editor generation. The reviewed
revision controls export across browser tabs. If another tab changes that revision, reload
the current draft before editing again. A browser download is reported as requested.

![Reviewed two-object job with one recessed PETG mark](images/editor-two-object-review.png)

![Section view of the synthetic demo recess](images/editor-section.png)

## Editing and persistence

Choose a previous snapshot from **Recovery drafts** and click **Recover selected draft**,
or run `printmark-3d --recover` for the latest. The list shows time, size, stamp count
and unreadable files. Choose an older snapshot if the latest is damaged. The draft status
reports checkpoint results independently of geometry validation. An invalid edit leaves
the last accepted placement recoverable. Accepted removals survive recovery. Use
**Delete selected draft** to explicitly remove a listed snapshot. The running session's
checkpoint is excluded from the list.

Drafts contain model data and stay on this PC under `~/.config/basemark/3d-recovery`
(`%APPDATA%/BaseMark/3d-recovery` on Windows). `--recovery-dir PATH` chooses another folder;
keep it on local storage. Previous snapshots are retained until you delete the `.pmdraft`
files yourself. To recover an older snapshot, copy it into a separate recovery folder and
start with `--recovery-dir THAT_FOLDER --recover`. Treat drafts as private model files.
They are recovery files, not slicer exports. Download the marked 3MF for Orca.

Local recovery protects the PrintMark session; it does not restore editing parameters
from an Orca re-save by itself or automatically merge model changes made there.

Reopen a **PrintMark-generated** project directly in PrintMark to restore its text and
placement parameters. Source geometry fingerprints prevent attachment to changed meshes.
The adapter checks the owned stamp's mesh, operation and component transform before replacing
it; externally changed stamps are refused rather than silently overwritten.

**Keep this master separately from an Orca re-save.** Orca 2.5.0/2.5.2 preserve the native mesh
part but drops the custom `Metadata/printmark.json` entry when saving. A re-saved file can
still be sliced, and its part moved/resized in Orca, but it is not currently a reliable
PrintMark text-editing master. On reimport, PrintMark detects the missing metadata. Reopen
the original PrintMark master, or remove the old PrintMark part in Orca before adding a new
one. For an unchanged re-save, use the verified rebinding workflow below.

**Save project sidecar** downloads a project-level JSON file with units, generator,
build transforms, fingerprints and owned part definitions. Open an exact matching copy with
`uv run printmark-3d project.3mf --sidecar project.printmark.json`.

Orca 2.5.2 re-saves the native parts with new resource IDs and part-local coordinates.
To recover an otherwise unchanged re-save, use the original editable master and explicitly
select each ID pair. The IDs appear in PrintMark's object list and in each archive's
`Metadata/model_settings.config`. For a one-object pair where the original ID is 2 and the
Orca ID is 3, use:

```bash
uv run printmark-3d resaved.3mf --rebind-from original.printmark.3mf --map-object 2=3
```

Repeat `--map-object` for every object. An optional `--sidecar` must match the original
master. PrintMark checks the objects and parts in build coordinates, including winding,
stamp geometry, original selected face, transform, plate and signed operation. It
accepts differences in mesh storage order and Orca coordinate rounding. A moved,
remeshed, shared or ambiguous part is refused. For a changed model, remove the old native
stamp explicitly in Orca, save a new copy, and select a fresh surface in PrintMark.
After rebinding, save a new editable master from Review job.

Save placement downloads a JSON definition for scripted reproduction against the same model:

```bash
uv run printmark-3d model.stl --placement printmark-placement.json --output marked.3mf
```

The CLI refuses an existing output or the source path. The 3D prototype does not allocate
IDs or append to the underside hook's CSV. Custom text can include a number manually;
automatic ID reservation/auditing needs a dedicated pre-slice transaction design.

## Supported boundaries

- Flat exterior, underside, vertical and inclined planar faces; recessed and raised text.
- Curved and uneven surfaces (cylinders, spheres, fillets, re-meshed "flat" faces). The
  text is projected onto the surface along the smoothed normal at the clicked point; its
  depth follows the surface. The editor reports **flat face** or **follows a curved
  surface** with the maximum slope. Above 20° the text is noticeably stretched (warning);
  above 45° it would wrap round an edge and is refused. Text that hangs off the model,
  or crosses a step, hole or sharp edge, is refused; nearby edges within 2 mm warn.
- Bundled Lato Bold vector outlines, printable ASCII, 1–80 characters. Font size is cap
  height. Letter counters are retained; there is no image/raster conversion.
- A closed, consistently oriented STL or an Orca-style millimetre project with native
  component objects. Limits: 200,000 triangles across the project, 150 MB expanded 3MF.
- A generic single material label is inferred only when the project has one filament type.
  Multiple filament types, unqualified overrides and filament painting require manual
  confirmation. Saved legacy marks retain their original text and require acknowledgement
  before a new export.
- Positive parts in an object are unioned for geometric validation/preview. Their source
  meshes and per-part settings remain unchanged in the exported archive.
- Rotated, scaled and mirrored build transforms are handled in world millimetres, then
  cutter geometry is mapped back into the object's local frame.

Currently refused: true arc-length wrapping round a cylinder (text is projected, so it
stretches towards the sides), shared instances (make individual objects in
Orca first), existing third-party negative volumes, unsupported required 3MF extensions,
non-mm projects, open/non-manifold meshes, and sliced projects containing cached G-code.
Prusa projects need a separate adapter; **do not treat the Orca 3MF output as Prusa-qualified**.
The original PrusaSlicer G-code hook continues to work separately.

Raised text is checked in build coordinates. Additions more than 0.002 mm below
the plate or intersecting another printable object on the same recognized plate are
blocked. A downward-facing raise warns. The slicer still needs to check printer bounds,
supports and first-layer contact.

Mesh closure, orientation, planar coverage and Boolean containment are checked, but this is
not a certification of arbitrary self-intersecting CAD input or mechanical strength. Sampled
wall thickness is additional information, not a minimum-wall guarantee. Preview and native
slicer tolerance/resolution can differ. Physical print qualification remains necessary.

## Architecture and why this route

```mermaid
flowchart LR
    A[STL or Orca project snapshot] --> B[Immutable model and transforms]
    B --> C[Surface placement and stamp definition]
    C --> D[Vector extrusion and solid containment]
    D --> E[Boolean preview]
    D --> F[Native positive or negative part in project copy]
    F --> G[Orca generates walls, infill and supports]
```

`model3d.py` owns geometry and placement, `project3mf.py` owns the Orca file contract, and
`editor3d.py` owns the local transport. The browser is a view/controller. Neither geometry
nor project handling depends on browser state or the old Tk window. No printer connection,
command execution endpoint, cloud account or licensing service is introduced.

Closed text prisms use constrained triangulation, including holes. Manifold performs
Boolean operations in double precision. The recessed volume below the surface must lie
inside the original solid, apart from a numerical tolerance; this detects cavities between
sample rays. A small overlap avoids coplanar Boolean seams.

On non-planar surfaces the glyph triangulation is refined to 0.3–1.5 mm edges and every
vertex is ray-cast onto the solid (Manifold's BVH). The draped prism's top follows the
surface, and its floor sits `depth / cos(slope)` below it along the projection, so depth
measured perpendicular to the surface stays roughly constant. The chordal error is measured
by casting extra rays at triangle centres; it widens the overlap and the containment band
so no skin is left and concave surfaces are not falsely refused. Changed geometry is
highlighted from Boolean provenance, not a depth heuristic. The preview is a computed solid;
the export retains editable native volume operands so Orca can generate its own toolpaths.

A project export upserts an owned volume with a versioned definition and fingerprints. It
does not rewrite original triangle indices, which would invalidate painting. Archives are
read without extraction, bounded before decompression, and reject entities, duplicate paths,
path traversal and cached toolpaths. The local API validates the session, Host and Origin;
callers cannot choose server filesystem read/write paths.

The documented plugin model API in Orca 2.5.0 is read-only. Its early-outline slicing hooks
could regenerate toolpaths but are experimental and do not solve editable model persistence.
Newer Orca development source has native MCP model/text commands; these were absent from
the v2.5.0 and v2.5.2 release trees inspected here. Future integration should negotiate
actual capabilities, use native undo/save and
surface picking when available, and keep the file adapter as a tested fallback. A maintained
slicer fork is not a prerequisite for the current implementation.

Sources: [Orca host API](https://github.com/OrcaSlicer/OrcaSlicer/wiki/host),
[slicing API](https://github.com/OrcaSlicer/OrcaSlicer/wiki/slicing),
[development MCP tools](https://github.com/OrcaSlicer/OrcaSlicer/blob/main/docs/HLSD/mcp-tools.md),
[Manifold](https://github.com/elalish/manifold).

## Distribution and possible commercial use

Since 0.10.0b1 the 3D editor is under BaseMark's license, PolyForm Noncommercial 1.0.0. The
earlier previews (0.10.0a1 and a2) were published under MIT and stay available under it.
Manifold uses Apache 2.0, Three.js uses MIT, and the existing font/dependency licenses still apply. Third-party notices
and the unmodified font license must accompany distributions. The browser assets are pinned
and vendored, with their license and hashes, to avoid CDN availability/version drift.

This implementation uses a separately installed Orca executable and independently written
file-format handling; it does not copy Orca source, link to its libraries, or bundle its
binary. Orca is AGPLv3. A future native modification or tightly integrated plugin needs its
own licensing assessment; a process/file boundary alone is not a blanket legal exemption.
Commercial sale and open-source licensing can coexist, but MIT also permits others to reuse
and redistribute already released code. Confirm ownership and obtain a licensing review
before promising a proprietary-only product or distributing a modified slicer.

Sources: [Orca license](https://github.com/OrcaSlicer/OrcaSlicer/blob/main/LICENSE.txt),
[GNU guidance on sale](https://www.gnu.org/philosophy/selling.html),
[GNU license FAQ](https://www.gnu.org/licenses/gpl-faq.html).

The defensible product value is a dependable workflow: consistent marks across machines,
profile-aware validation, editable portable projects, tested installers, clear failure
recovery, and physical qualification. Paid rollout/support and institution-wide configuration
can add value without requiring a proprietary slicer fork. Billing, DRM and cloud storage
are not part of this prototype.

## Gates before a shop or commercial release

1. Preserve editable definitions through Orca save/reopen/undo, and extend local draft recovery. Qualify multi-object/multi-plate projects and painted supports against
   actual shop files, not just synthetic archives.
2. Add per-volume filament binding, shared-instance semantics and other negative volumes.
   Add the Prusa 3MF adapter through the same core. Keep profile/version compatibility explicit.
3. Curved projection is implemented with slope/distortion limits, solid containment and
   measured chordal error. Add arc-length wrapping for cylinders and qualify curved prints.
4. Print planar/vertical/inclined samples for recessed/raised text across nozzle/layer/material
   combinations. Measure readable stroke sizes, support contact, remaining walls and errors.
5. Build signed, tested Windows/macOS/Linux installers. Run clean-machine and offline
   installation/upgrade tests; review the exact shipped libraries and licenses.

Developer verification:

```bash
uv run pytest
PRINTMARK_ORCA=/path/to/orca-slicer uv run pytest tests/test_orca3d_integration.py
uv run printmark-3d --demo
```

The real-slicer test generates temporary software-only projects, reopens and slices them,
and compares the marked wall with an unmarked control. It never sends a file to a printer.
