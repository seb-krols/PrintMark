# From lab pilot to a useful shared tool

## Current direction: OrcaSlicer first, PrusaSlicer retained

Owner direction, 2026-11-27: default to material-only `(PLA)` stamps, let shop managers
accept height/margin warnings, and prioritize output quality, customization and resilience
over ease of implementation for 3D placement. The original G-code hook remains Prusa-only.
The [3D companion prototype](3d-editor.md) now implements planar and curved placement, Boolean solid
validation/preview, and native Orca 3MF volume export, verified with Orca 2.5.0.
Atomic local draft recovery and portable 3D packaging are now implemented.
Remaining integration work below is planned; arc-length wrapping and shop qualification are pending.
This supersedes the earlier brief's exclusion of Orca research and 3D marking, without
loosening the existing G-code interpreter. The 3D path adds a separate solid-geometry kernel.

The [engineering checklist](engineering-plan.md) tracks the next preview milestones and
verification status. Production models with unknown filament assignments now require
an explicit label choice. The sample PLA label is reserved for the 3D demo.

### Research findings

- OrcaSlicer 2.5 introduced Python plugins, including scripts, pages/panels and slicing
  hooks. An Orca extension need not start as a maintained fork. See the official
  [release notes](https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.5.0).
- The documented [host API](https://github.com/OrcaSlicer/OrcaSlicer/wiki/host) exposes
  objects, instances, volume meshes and transforms for inspection, but is read-only.
  It does not currently promise an undoable command to attach an editable negative text
  volume. Reading the mesh is not sufficient to claim that a complete marking editor
  can be built against the public plugin API today.
- [Host UI](https://github.com/OrcaSlicer/OrcaSlicer/wiki/host_ui) supports HTML panels
  and windows. Plugins must use the host UI rather than running Tkinter inside Orca.
  A shared geometry/data core should therefore be independent of the present Tk window.
- The [slicing API](https://github.com/OrcaSlicer/OrcaSlicer/wiki/slicing) can modify the
  live sliced graph before later operations generate toolpaths. It is experimental,
  and its worker-thread callbacks must not open host UI. Placement must be prepared
  beforehand. Re-entrant slicing and file/upload exports require idempotent behavior.
- Orca already has an [Emboss tool](https://github.com/OrcaSlicer/OrcaSlicer/wiki/prepare_emboss)
  for raised or engraved text. PrusaSlicer's [text tool](https://help.prusa3d.com/article/text-tool_399460)
  and [SVG tool](https://help.prusa3d.com/article/svg-embossing-tool_686167) provide a
  counterpart. These are the first integration points to investigate, rather than
  duplicating each slicer's entire model editor.
- Project formats need separate adapters. Orca's [import/export documentation](https://github.com/OrcaSlicer/OrcaSlicer/wiki/import_export)
  explicitly allows incompatible 3MF settings to be ignored. A generic 3MF export is
  not evidence that modifiers, painted supports or profiles round-trip correctly.

### Options and recommendation

| Approach | Quality and customization | Resilience and limitations |
| --- | --- | --- |
| Editable positive/negative stamp volumes in the native model, before slicing | Preferred: complete walls, infill, supports and preview can be generated around the mark; raised/recessed, planar and curved placement can share a surface-based definition | Best fit for saved projects, native undo and object edits. Orca needs a supported model-edit API or a small native integration; investigate/upstream that bridge rather than assume it exists. |
| Subtract layer cross-sections of the stamp during Orca's slicing pipeline, before perimeter generation | Potentially high quality: later wall/infill operations can rebuild around the cut | Feasible plugin route worth prototyping, but experimental. Prove correct support generation, modifiers, layer heights and invalidation. The visible source model may not contain the cut; persistent placement metadata and an explicit preview are required. |
| Companion editor writing a slicer-specific project copy | Can produce the same mark geometry before slicing for both slicers | Avoids a fork but requires versioned format adapters and exhaustive preservation tests. Never overwrite the source project or flatten it to STL as the only deliverable. |
| Clip finished G-code | Reuses today's export hook | Cannot rebuild walls/roof/supports around side cuts or support general raised marks. Keep for the existing underside feature, not the primary 3D engine. |
| Raster texture/displacement or a destructive mesh-only workflow | Useful for decorative surface relief | Not the default for precise, editable text. Resolution/tessellation, model repair and preservation of project annotations become additional failure boundaries. |

Recommendation: target **editable native stamp geometry before toolpath generation**, with
Orca as the primary integration and Prusa as a separately tested adapter. First investigate
whether the existing native Emboss tool can be driven through a small supported extension.
If it needs native work, pursue a narrow undoable model-edit bridge; difficulty alone is
not a reason to accept inferior toolpaths. Prototype the early-outline slicing approach
in parallel development stages as a comparison, not as a claim that its experimental API
already provides equal project-editing resilience. No slicer fork is created by this work.

### Design requirements for the 3D implementation

1. A stamp definition stores material text, optional ID, font/style, size, spacing, depth
   in millimetres, raised/recessed operation, and the target object's local placement frame.
   Keep this authoritative definition alongside generated geometry so stamps remain editable.
2. Select a face, drag/rotate on its tangent plane, and preview actual recessed/raised
   geometry. Add curved-surface projection with distortion/seam feedback after planar
   placement. Correctly account for instances, scaling, handedness and outward text reading;
   underside mirroring is not a universal rule for side faces.
3. Keep source meshes and projects intact. Use undoable native volumes where possible;
   validate closed stamp meshes and letter counters. Persist through save/reopen. Rebind or
   flag placements after mesh replacement; never silently attach a mark to a different face.
4. Warn about local wall thickness, small strokes, overhangs, and support contact. Verify
   the sliced result, since nozzle width and layer height can erase a geometrically valid
   letter. Manager overrides must be distinct from invalid geometry or unsupported output.
5. Bind material to the actual object's/volume's filament assignment. Invalidate stale
   text after profile/assignment changes; do not infer it from an unrelated selected spool.
6. Material-only stamps need no visible serial number. If numbering is enabled, reserve
   IDs durably before geometry generation and finalize records on export. Repeated slices,
   file exports and network uploads must not duplicate geometry or allocate a new ID each
   time. Do not hold the current counter lock across a long model-editing session.
7. Keep shared logic separate from slicer dialects, UI and storage adapters. Retain the
   qualified Prusa hook while new adapters are developed. An Orca plugin must not call the
   existing Prusa-specific parser on arbitrary Orca/Bambu output and claim compatibility.

### Implementation gates

1. Pin an Orca release and inspect its shipped bindings. Demonstrate mesh/transform access,
   plugin lifecycle, persistence, and whether native editable volumes can be added with undo.
   Compare a native negative text volume with early-outline subtraction on the same coupon.
2. Save/reopen, undo/redo, move/rotate/scale/mirror, duplicate and replace meshes. Check
   multi-plate projects, per-object modifiers, variable layers and painted supports. Confirm
   plugin failure leaves the source project usable and prevents unmarked output masquerading
   as successful marked output.
3. Generate and inspect actual final toolpaths for flat vertical, inclined and curved faces,
   thin walls, counters in letters, and support-contact surfaces. Verify minimum resolvable
   strokes with each nozzle/layer profile. Raised and recessed marks need separate checks.
4. Physically compare Orca and Prusa samples for legibility, intact walls and roof, adhesion,
   support removal and dimensional error. Software tests alone do not qualify print quality.
5. Release Orca support only after these gates; keep the legacy G-code limits explicit until
   its own Orca dialect/profile fixtures and export/upload tests exist.

## Implemented in v0.4

- Official MK3S print presets (`M907` and other Prusa profile commands) stamp; regression
  fixtures are sliced with the real presets.
- A stamp on every separate part of a plate; per-stamp remove/rotate/resize; keyboard placement.
- "Not stamped" dialogs, forgiving lookup with `?` wildcards, one-click record backups.
- One-folder Windows build, antivirus-tolerant file replacement, network-storage guard, DPI
  awareness, optional all-users install. Step-by-step Windows qualification in
  [Windows handoff](windows-handoff.md).

## Implemented in v0.3

- Find a part by printed ID in settings or the CLI, using the existing CSV history.
- Try 90° placement before reducing text size on narrow parts.
- Check logged IDs and CSV integrity before changing G-code; serialize the check and commit.
- Protect hard-linked storage collisions and accept Windows UTF-8 BOM configuration files.

The next priority is a native Windows build, then the [pilot checklist](pilot-checklist.md) on
real MK3S prints. Add arc support and Bambu dialect support only after real shop exports show
which cases are needed.

## Pilot

- Qualify MK3S PLA/smooth and PETG/textured settings with the supplied matrix.
- Capture the actual Windows environment and Bambu profile outputs; turn compatibility fixes
  into regression fixtures, with permission to redistribute any model/profile data.
- Measure Windows cold-start time and confirm the portable exe runs without Python installed.
- Collect real underside photos, failed-print examples, skip reasons and operator feedback.

## First public release

- Review the private `seb-krols/PrintMark` repository and inspect locally built artifacts.
  If the repository becomes public, the manual release workflow can stage draft releases.
- Add verified physical results and a short recording of a real placement/export interaction.
- Keep release notes explicit about tested slicer/printer combinations and known safe skips.
- Add signing/notarization when distribution scale warrants it.
- Review existing projects and discussions before making novelty claims. Publish measured
  recycling/identification improvements instead of asserting that no similar tool exists.

Possible places to share results: Printables, Prusa's forum and relevant slicer feature
discussions, then other communities that allow project posts. No posts or messages are sent
by this implementation task.

## Adoption and paid services

Keep the offline marking engine open and useful. Plausible paid work includes installation,
profile qualification, staff onboarding, maintenance/support and deployment for larger labs.
Measure whether other labs actually need these services before building billing or a cloud app.

A later optional shared registry could provide globally unique part IDs, jobs, reprints and
material provenance. It needs offline reservations, authentication, backups and conflict
handling; a shared `counter.json` on a network drive is not an adequate substitute.

## Technical follow-ups

- Per-object (rather than per-island) labels using PrusaSlicer's `; printing object` and
  `M486` labels, so a part with several feet gets exactly one stamp.
- A shared, read-only history view across PCs (merge copied CSVs by prefix).
- Arc linearization with bounded error and firmware-aware E behavior.
- Qualified OrcaSlicer dialect support and Bambu transfer/packaging research.
- Better bead-width compensation and slicer-generated roof bridging.
- A native upstream slicer implementation using its text/negative-volume tools, allowing
  material-aware labels before toolpath generation and a true 3D preview.

MIT is the chosen project license for easy reuse. Commercial positioning, naming and any
institutional ownership questions should be settled by the owner before public branding.

## Next after the 0.10.0a1 preview

1. Review and reconcile the separate 0.9.x legacy branch, including its license and
   licensing subsystem, before replacing any existing release.
2. Preserve editable text through Orca native saves; local recovery is implemented but
   does not solve native model editing or merge changes from Orca.
3. Curved placement by projection is done (slope limits, containment, chordal error);
   add arc-length wrapping for cylinders and print curved coupons.
4. Bind text to actual per-volume filament assignments and qualify material changes.
5. Test native Windows/macOS packages and physical raised/recessed coupons before shop use.
