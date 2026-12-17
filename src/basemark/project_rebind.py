"""Explicitly recover proven marks from a slicer re-save using the original master."""

from dataclasses import replace

import numpy as np

from .model3d import ModelError, Stamp
from .project3mf import (
    CONFIG,
    MANIFEST,
    ROOT_MODEL,
    Project,
    metadata,
    read_archive,
    tag,
    transform,
    xml,
    xml_bytes,
)

# Orca's 3MF coordinates travel through float32. Compare oriented triangles in
# world millimetres at 0.1 micron resolution, independent of storage order.
REBIND_PRECISION = 10_000


def triangle_keys(mesh):
    points = np.rint(mesh.points * REBIND_PRECISION).astype(np.int64)
    keys = []
    for triangle in points[mesh.faces].tolist():
        vertices = tuple(map(tuple, triangle))
        keys.append(min(vertices[i:] + vertices[:i] for i in range(3)))
    return keys


def rebind_project(master, data, filename, mapping):
    if not master.manifest["marks"]:
        raise ModelError("The original PrintMark master has no saved stamps.")
    if set(mapping) != {obj.id for obj in master.objects} or len(set(mapping.values())) != len(
        mapping
    ):
        raise ModelError("Map each original master object ID to a distinct re-saved object ID.")
    if not filename.lower().endswith(".3mf"):
        raise ModelError("Rebinding requires an unsliced Orca 3MF.")
    entries = read_archive(data)
    if MANIFEST in entries:
        raise ModelError("This file already has a PrintMark manifest. Open it normally.")
    if not {ROOT_MODEL, CONFIG} <= entries.keys():
        raise ModelError("Use an unsliced Orca project.")
    root, config = xml(entries[ROOT_MODEL]), xml(entries[CONFIG])
    resources = root.find(tag("resources"))
    if resources is None:
        raise ModelError("The project has no component resources.")
    removed = {}
    expected = {mapping[oid] for oid in master.manifest["marks"]}
    for settings in config.findall("object"):
        oid = settings.get("id")
        generated = [
            part
            for part in settings.findall("part")
            if metadata(part, "name").startswith("PrintMark/")
        ]
        if not generated:
            continue
        if oid in removed or oid not in expected or len(generated) != 1:
            raise ModelError("The re-saved project has unexpected or ambiguous PrintMark parts.")
        part = generated[0]
        vid = part.get("id")
        holder = next((node for node in resources if node.get("id") == oid), None)
        components = holder.find(tag("components")) if holder is not None else None
        if components is None:
            raise ModelError("The re-saved mark has no native component owner.")
        matches = [node for node in components if node.get("objectid") == vid]
        if len(matches) != 1:
            raise ModelError("The re-saved mark has an ambiguous component reference.")
        component = matches[0]
        path = Project.reference_path(ROOT_MODEL, component)
        removed[oid] = (path, vid, transform(component.get("transform")), part)
        components.remove(component)
        settings.remove(part)
    if set(removed) != expected:
        raise ModelError("A mapped object is missing its original native PrintMark part.")

    # Keep archive payloads for external resources, including any now-unused leaf
    # in a shared model part. Only detach the explicitly verified native part.
    base = Project(entries | {ROOT_MODEL: xml_bytes(root), CONFIG: xml_bytes(config)}, filename)
    if set(mapping.values()) != {obj.id for obj in base.objects}:
        raise ModelError("The re-saved object set differs from the master.")
    replacements = {}
    seen_resources = set()
    old_plates, new_plates = master.plate_membership(), base.plate_membership()
    for old_id, new_id in mapping.items():
        old, new = master.object(old_id), base.object(new_id)
        old_faces, new_faces = triangle_keys(old.mesh), triangle_keys(new.mesh)
        if (
            old.printable != new.printable
            or old_plates.get(old_id) != new_plates.get(new_id)
            or sorted(old_faces) != sorted(new_faces)
            or not np.allclose(old.matrix, new.matrix, rtol=0, atol=1 / REBIND_PRECISION)
        ):
            raise ModelError(
                f"Object {new_id} differs in geometry, placement or plate from the master."
            )
        if old_id not in master.manifest["marks"]:
            continue
        mark = master.manifest["marks"][old_id]
        stamp = Stamp.from_dict(mark["stamp"])
        path, vid, local, part = removed[new_id]
        key = path, vid
        if key in seen_resources or base.references.get(key):
            raise ModelError("The re-saved mark shares a native resource.")
        seen_resources.add(key)
        subtype = "negative_part" if stamp.operation == "recess" else "normal_part"
        if part.get("subtype") != subtype or metadata(part, "name") != "PrintMark/" + stamp.text:
            raise ModelError("The re-saved mark's operation or literal differs from the master.")
        if any(
            child.tag not in {"metadata", "mesh_stat"}
            or (child.tag == "metadata" and child.get("key") not in {"name", "matrix"})
            for child in part
        ):
            raise ModelError("The re-saved stamp has extra slicer settings. Keep it in Orca.")
        native = base._resource(path, vid).transformed(new.matrix @ local)
        original = master.mesh_cache[ROOT_MODEL, mark["volume_id"]].transformed(old.matrix)
        original_keys = sorted(triangle_keys(original))
        if sorted(triangle_keys(native)) != original_keys:
            raise ModelError("The re-saved native stamp geometry does not match the master.")
        if stamp.face >= len(old_faces):
            raise ModelError("The original mark references a missing face.")
        choices = [index for index, face in enumerate(new_faces) if face == old_faces[stamp.face]]
        if len(choices) != 1:
            raise ModelError("The original selected face could not be uniquely identified.")
        rebound = replace(stamp, face=choices[0], mesh_hash=new.mesh.fingerprint)
        compiled = base.compile(new, rebound)
        if sorted(triangle_keys(compiled.mesh)) != original_keys:
            raise ModelError("The current generator cannot reproduce the original stamp geometry.")
        replacements[new_id] = rebound, compiled
    base.check_raised_pairs(replacements)
    return Project.load(base.export_marks(replacements), filename)
