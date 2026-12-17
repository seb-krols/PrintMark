"""Copy-on-write Orca 3MF adapter. Never extracts an archive or rewrites source meshes."""

from __future__ import annotations

import copy
import io
import json
import posixpath
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo
from zlib import error as CompressionError

import numpy as np
from manifold3d import Error

from .model3d import (
    MAX_TRIANGLES,
    Mesh,
    ModelError,
    Stamp,
    compile_stamp,
    mesh_from_solid,
    read_stl,
)

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
ROOT_MODEL = "3D/3dmodel.model"
CONFIG = "Metadata/model_settings.config"
MANIFEST = "Metadata/printmark.json"
GENERATOR = "printmark-volume-1"
IDENTITY = np.eye(4)
PLATE_TOLERANCE_MM = 0.002
COLLISION_TOLERANCE_MM3 = 1e-7
MAX_PACKAGE = 150_000_000
MAX_ENTRIES = 5_000
MAX_EXPANDED_REFERENCES = 10_000
MAX_EXPANDED_VERTICES = 600_000
MAX_EXPANDED_TRIANGLES = 400_000
MAX_INTERMEDIATE_TRIANGLES = 1_200_000
MAX_PREVIEW_CACHE_BYTES = 16_000_000


def tag(name):
    return f"{{{CORE}}}{name}"


def xml(data):
    if b"\0" in data or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ModelError("XML document types and entities are unsupported in model files.")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise ModelError("The 3MF contains malformed XML.") from exc


def xml_bytes(root):
    ET.register_namespace("", CORE)
    ET.register_namespace("p", PRODUCTION)
    ET.register_namespace("BambuStudio", "http://schemas.bambulab.com/package/2021")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def transform(text=None):
    if text is None:
        return IDENTITY.copy()
    try:
        values = np.asarray(list(map(float, text.split())))
    except ValueError as exc:
        raise ModelError("Invalid 3MF transform.") from exc
    if len(values) != 12 or not np.isfinite(values).all():
        raise ModelError("3MF transforms need twelve finite values.")
    matrix = np.eye(4)
    matrix[:3, :] = values.reshape(4, 3).T
    if abs(np.linalg.det(matrix[:3, :3])) < 1e-12:
        raise ModelError("Zero-scale model transforms are unsupported.")
    return matrix


def mesh_element(mesh):
    node = ET.Element(tag("mesh"))
    vertices = ET.SubElement(node, tag("vertices"))
    for point in mesh.vertices:
        ET.SubElement(
            vertices,
            tag("vertex"),
            dict(
                zip(("x", "y", "z"), (format(float(value), ".12g") for value in point), strict=True)
            ),
        )
    triangles = ET.SubElement(node, tag("triangles"))
    for face in mesh.triangles:
        ET.SubElement(
            triangles, tag("triangle"), dict(zip(("v1", "v2", "v3"), map(str, face), strict=True))
        )
    return node


def read_mesh(node):
    try:
        points = tuple(
            tuple(float(v.attrib[k]) for k in ("x", "y", "z")) for v in node.find(tag("vertices"))
        )
        faces = tuple(
            tuple(int(f.attrib[k]) for k in ("v1", "v2", "v3")) for f in node.find(tag("triangles"))
        )
        return Mesh(points, faces).validated()
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelError(f"Invalid 3MF mesh: {exc}") from exc


def metadata(node, key, default=""):
    for item in node.findall("metadata"):
        if item.get("key") == key:
            return item.get("value", default)
    return default


def add_metadata(node, key, value):
    return ET.SubElement(node, "metadata", {"key": key, "value": str(value)})


@dataclass(frozen=True)
class ModelObject:
    id: str
    name: str
    mesh: Mesh
    matrix: np.ndarray
    printable: bool = True

    def to_json(self):
        return {"id": self.id, "name": self.name, **self.mesh.to_json()}


def check_entries(entries):
    if len(entries) > MAX_ENTRIES or sum(map(len, entries.values())) > MAX_PACKAGE:
        raise ModelError("The expanded project exceeds the archive size or entry limit.")


def read_archive(data):
    if len(data) > MAX_PACKAGE:
        raise ModelError("The project exceeds the 150 MB prototype limit.")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_PACKAGE:
                raise ModelError("The expanded project is too large.")
            names = [i.filename for i in infos]
            if len(names) != len(set(names)):
                raise ModelError("The project contains duplicate archive entries.")
            for info, name in zip(infos, names, strict=True):
                clean = name.rstrip("/")
                if (
                    not clean
                    # Python on Windows turns "\\" into "/" in filename, not in orig_filename.
                    or "\\" in info.orig_filename
                    or name.startswith("/")
                    or ".." in PurePosixPath(name).parts
                    or posixpath.normpath(clean) != clean
                ):
                    raise ModelError("The project contains an unsafe archive path.")
                if name.lower().endswith((".gcode", ".bgcode")):
                    raise ModelError(
                        "Save an unsliced project first. Cached printer instructions "
                        "cannot be carried into a changed model."
                    )
            return {info.filename: archive.read(info) for info in infos}
    except (BadZipFile, RuntimeError, NotImplementedError, EOFError, CompressionError) as exc:
        raise ModelError("The 3MF archive is damaged, encrypted or unsupported.") from exc


class Project:
    def __init__(self, entries, filename):
        check_entries(entries)
        self.entries = entries
        self.filename = filename
        if ROOT_MODEL not in entries or CONFIG not in entries:
            raise ModelError(
                "Use an Orca project saved as 3MF, or load an STL. "
                "Other 3MF dialects are not yet supported."
            )
        self.root = xml(entries[ROOT_MODEL])
        self.config = xml(entries[CONFIG])
        if self.config.tag != "config":
            raise ModelError("The Orca part configuration is invalid.")
        config_ids = [node.get("id") for node in self.config.findall("object")]
        if len(set(config_ids)) != len(config_ids):
            raise ModelError("The Orca configuration contains duplicate objects.")
        self.models = {
            path: self.root if path == ROOT_MODEL else xml(data)
            for path, data in entries.items()
            if path.lower().endswith(".model")
        }
        self.resources = {}
        self.references = defaultdict(list)
        for path, model in self.models.items():
            if model.tag != tag("model") or model.get("unit", "millimeter") != "millimeter":
                raise ModelError(f"The model {path} must use 3MF millimetres.")
            if set(model.get("requiredextensions", "").split()) - {"p"}:
                raise ModelError(f"The model {path} requires an unsupported extension.")
            nodes = model.findall(f"{tag('resources')}/*")
            identities = [node.get("id") for node in nodes]
            if any(not oid or not oid.isascii() or not oid.isdigit() for oid in identities) or len(
                identities
            ) != len(set(identities)):
                raise ModelError(f"The model {path} has invalid or duplicate resource identities.")
            self.resources.update(
                ((path, node.get("id")), node) for node in nodes if node.tag == tag("object")
            )
            for reference in (*model.iter(tag("item")), *model.iter(tag("component"))):
                target = self.reference_path(path, reference)
                self.references[target, reference.get("objectid")].append(reference)
        if sum(map(len, self.references.values())) > MAX_EXPANDED_REFERENCES:
            raise ModelError("The project exceeds the component reference budget.")
        if self.references.keys() - self.resources.keys():
            raise ModelError("A build item or component references a missing object.")
        self.manifest = {"schema": 1, "marks": {}}
        if MANIFEST in entries:
            try:
                self.manifest = json.loads(entries[MANIFEST])
                if (
                    type(self.manifest["schema"]) is not int
                    or self.manifest["schema"] != 1
                    or self.manifest.get("generator", GENERATOR) != GENERATOR
                    or not isinstance(self.manifest["marks"], dict)
                ):
                    raise ValueError("schema")
                for oid, mark in self.manifest["marks"].items():
                    if not oid.isdigit() or not isinstance(mark, dict):
                        raise ValueError("mark identity")
                    if set(mark) != {"volume_id", "volume_hash", "stamp"}:
                        raise ValueError("mark fields")
                    if not isinstance(mark["volume_id"], str) or not mark["volume_id"].isdigit():
                        raise ValueError("volume identity")
                    mark["stamp"] = Stamp.from_dict(mark["stamp"]).to_json()
                owned = [mark["volume_id"] for mark in self.manifest["marks"].values()]
                if len(owned) != len(set(owned)):
                    raise ValueError("shared stamp identity")
            except (ValueError, KeyError, TypeError) as exc:
                raise ModelError("Unsupported or damaged PrintMark project metadata.") from exc
        self.mesh_cache = {}
        self.preview_cache = None
        self.expanded_references = self.expanded_vertices = self.expanded_triangles = 0
        self.intermediate_triangles = 0
        self.objects = self._objects()
        objects = {obj.id: obj for obj in self.objects}
        for oid, mark in self.manifest["marks"].items():
            if oid not in objects:
                raise ModelError("A PrintMark definition has no unique build owner.")
            obj = objects[oid]
            stamp = Stamp.from_dict(mark["stamp"])
            if stamp.mesh_hash != obj.mesh.fingerprint:
                raise ModelError(
                    "A saved stamp no longer matches its base mesh or build transform."
                )
            self.require_exclusive_stamp(oid, mark["volume_id"])
            if self.manifest.get("generator") == GENERATOR:
                generated = compile_stamp(obj.mesh, stamp).mesh.transformed(
                    np.linalg.inv(obj.matrix)
                )
                if read_mesh(mesh_element(generated)).fingerprint != mark["volume_hash"]:
                    raise ModelError("The saved definition does not generate its owned volume.")
        declared = {
            (settings.get("id"), part.get("id"))
            for settings in self.config.findall("object")
            for part in settings.findall("part")
            if metadata(part, "name").startswith("PrintMark/")
        }
        if declared != {(oid, mark["volume_id"]) for oid, mark in self.manifest["marks"].items()}:
            raise ModelError("The owned parts and saved PrintMark definitions do not match.")
        if not self.objects:
            raise ModelError("The project has no printable model objects.")
        if sum(len(obj.mesh.triangles) for obj in self.objects) > MAX_TRIANGLES:
            raise ModelError("The combined project exceeds the 200,000 triangle prototype limit.")
        self.demo = False
        self.material = ""
        self.has_filament_paint = any(
            b"paint_color=" in data or b"paint_material=" in data
            for key, data in self.entries.items()
            if key.lower().endswith(".model")
        )
        if "Metadata/project_settings.config" in entries:
            try:
                settings = json.loads(entries["Metadata/project_settings.config"])
                types = settings.get("filament_type", []) if isinstance(settings, dict) else []
                self.material = (
                    types[0]
                    if isinstance(types, list) and len(types) == 1 and isinstance(types[0], str)
                    else ""
                )
            except (ValueError, TypeError):
                self.material = ""

    @classmethod
    def load(cls, data, filename, *, sidecar=None):
        filename = PurePosixPath(filename.replace("\\", "/")).name
        if filename.lower().endswith(".stl"):
            if sidecar is not None:
                raise ModelError("A project sidecar requires its matching 3MF.")
            return cls.from_mesh(read_stl(data), filename)
        if not filename.lower().endswith(".3mf"):
            raise ModelError("Open an STL or an unsliced Orca 3MF project.")
        entries = read_archive(data)
        if sidecar is None:
            return cls(entries, filename)
        try:
            if MANIFEST not in entries:
                entries = entries | {
                    MANIFEST: json.dumps(sidecar["manifest"], allow_nan=False).encode()
                }
            project = cls(entries, filename)
            if sidecar != project.placement_sidecar():
                raise ModelError("Object identities, transforms or owned marks differ.")
        except (TypeError, KeyError, ValueError) as exc:
            raise ModelError(f"Cannot restore this placement sidecar: {exc}") from exc
        return project

    def rebind(self, data, filename, mapping):
        from .project_rebind import rebind_project

        return rebind_project(self, data, filename, mapping)

    def placement_sidecar(self):
        return {
            "schema": 1,
            "units": "millimeter",
            "generator": self.manifest.get("generator", "legacy"),
            "objects": {
                obj.id: {"fingerprint": obj.mesh.fingerprint, "matrix": obj.matrix.tolist()}
                for obj in self.objects
            },
            "manifest": copy.deepcopy(self.manifest),
        }

    @classmethod
    def from_mesh(cls, mesh, filename="model.stl"):
        root = ET.Element(tag("model"), {"unit": "millimeter"})
        ET.SubElement(root, tag("metadata"), {"name": "Application"}).text = "PrintMark 3D"
        ET.SubElement(root, tag("metadata"), {"name": "BambuStudio:3mfVersion"}).text = "1"
        resources = ET.SubElement(root, tag("resources"))
        body = ET.SubElement(resources, tag("object"), {"id": "1", "type": "model"})
        body.append(mesh_element(mesh))
        obj = ET.SubElement(resources, tag("object"), {"id": "2", "type": "model"})
        components = ET.SubElement(obj, tag("components"))
        ET.SubElement(components, tag("component"), {"objectid": "1"})
        minimum = mesh.points.min(axis=0)
        shift = np.array([10.0, 10.0, 0.0]) - minimum
        ET.SubElement(
            ET.SubElement(root, tag("build")),
            tag("item"),
            {"objectid": "2", "transform": "1 0 0 0 1 0 0 0 1 " + " ".join(map(str, shift))},
        )
        config = ET.Element("config")
        obj_config = ET.SubElement(config, "object", {"id": "2"})
        add_metadata(obj_config, "name", filename)
        part = ET.SubElement(obj_config, "part", {"id": "1", "subtype": "normal_part"})
        add_metadata(part, "name", filename)
        content = b"""<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
<Default Extension="config" ContentType="application/xml"/>
<Default Extension="json" ContentType="application/json"/></Types>"""
        rels = b"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"""
        return cls(
            {
                ROOT_MODEL: xml_bytes(root),
                CONFIG: xml_bytes(config),
                "[Content_Types].xml": content,
                "_rels/.rels": rels,
            },
            filename,
        )

    @staticmethod
    def reference_path(path, reference):
        raw = reference.get(f"{{{PRODUCTION}}}path")
        if raw is None:
            return path
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), raw)).lstrip("/")
        if target in {"", ".", ".."} or target.startswith("../") or "\\" in target:
            raise ModelError("An unsupported 3MF component path was found.")
        return target

    def _resource(self, path, object_id, chain=()):
        if not isinstance(object_id, str) or not object_id.isdigit():
            raise ModelError("Invalid 3MF component identity.")
        key = (path, object_id)
        if key in chain or len(chain) > 16 or path not in self.entries:
            raise ModelError("Unsupported cyclic, missing or deeply nested 3MF component.")
        self.expanded_references += 1
        if self.expanded_references > MAX_EXPANDED_REFERENCES:
            raise ModelError("The project exceeds the expanded component reference budget.")
        node = self.resources.get(key)
        if node is None:
            raise ModelError("A 3MF component references a missing object.")
        mesh = node.find(tag("mesh"))
        if mesh is not None:
            vertices = mesh.find(tag("vertices"))
            faces = mesh.find(tag("triangles"))
            if vertices is None or faces is None:
                raise ModelError("A mesh has missing vertex or triangle data.")
            self.expanded_vertices += len(vertices)
            self.expanded_triangles += len(faces)
            if self.expanded_vertices > MAX_EXPANDED_VERTICES:
                raise ModelError("The project exceeds the expanded vertex budget.")
            if self.expanded_triangles > MAX_EXPANDED_TRIANGLES or len(faces) > MAX_TRIANGLES:
                raise ModelError("The project exceeds the expanded triangle budget.")
            if key not in self.mesh_cache:
                self.mesh_cache[key] = read_mesh(mesh)
            return self.mesh_cache[key]
        components = node.find(tag("components"))
        if components is None:
            raise ModelError("A 3MF object has neither a mesh nor components.")
        meshes = []
        for component in components:
            target = self.reference_path(path, component)
            meshes.append(
                self._transform_resource(
                    self._resource(target, component.get("objectid"), (*chain, key)),
                    transform(component.get("transform")),
                )
            )
        return self._merge_resources(meshes)

    def _charge_intermediate(self, triangles):
        self.intermediate_triangles += triangles
        if self.intermediate_triangles > MAX_INTERMEDIATE_TRIANGLES:
            raise ModelError("The project exceeds the intermediate mesh budget.")

    def _transform_resource(self, mesh, matrix):
        self._charge_intermediate(len(mesh.triangles))
        return mesh.transformed(matrix)

    def _merge_resources(self, meshes):
        self._charge_intermediate(sum(len(mesh.triangles) for mesh in meshes))
        return merge_meshes(meshes)

    def _objects(self):
        build = self.root.find(tag("build"))
        if build is None:
            raise ModelError("The project has no build plate.")
        counts = Counter(item.get("objectid") for item in build)
        if any(value != 1 for value in counts.values()):
            raise ModelError(
                "Shared object instances are not yet supported. "
                "In Orca, make them individual objects before saving."
            )
        objects = []
        for item in build:
            oid = item.get("objectid")
            if (
                item.tag != tag("item")
                or self.reference_path(ROOT_MODEL, item) != ROOT_MODEL
                or item.get("printable", "1") not in {"0", "1", "false", "true"}
            ):
                raise ModelError("This project has an unsupported build item.")
            if not oid or not oid.isdigit():
                raise ModelError("Invalid model object identity.")
            settings = self.config.find(f"object[@id='{oid}']")
            node = self.root.find(f"{tag('resources')}/{tag('object')}[@id='{oid}']")
            if settings is None or node is None or node.find(tag("components")) is None:
                raise ModelError("Use an Orca project containing native component objects.")
            marked = self.manifest["marks"].get(oid)
            parts = {part.get("id"): part for part in settings.findall("part")}
            if len(parts) != len(settings.findall("part")):
                raise ModelError("The project contains ambiguous duplicate part identities.")
            meshes = []
            found_mark = False
            for component in node.find(tag("components")):
                pid = component.get("objectid")
                part = parts.get(pid)
                if part is None:
                    raise ModelError("A component has no Orca part metadata.")
                name = metadata(part, "name")
                if name.startswith("PrintMark/"):
                    if not marked or str(marked.get("volume_id")) != pid:
                        raise ModelError(
                            "PrintMark parameters were lost or changed. Remove the old "
                            "PrintMark part in Orca before placing a new stamp."
                        )
                    if name != "PrintMark/" + marked["stamp"]["text"]:
                        raise ModelError("The generated part name disagrees with the saved text.")
                    if found_mark or self.reference_path(ROOT_MODEL, component) != ROOT_MODEL:
                        raise ModelError(
                            "The generated stamp has an unexpected component reference."
                        )
                    expected_type = (
                        "negative_part"
                        if marked["stamp"]["operation"] == "recess"
                        else "normal_part"
                    )
                    part_transform = metadata(part, "matrix")
                    if part_transform and part_transform != "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1":
                        raise ModelError("The generated part has a changed local matrix.")
                    if part.get("subtype") != expected_type or not np.array_equal(
                        transform(component.get("transform")), IDENTITY
                    ):
                        raise ModelError(
                            "The generated stamp was moved or changed in Orca. "
                            "Reopen the original PrintMark project to edit it."
                        )
                    found_mark = True
                    generated = self._resource(ROOT_MODEL, pid)
                    if generated.fingerprint != marked.get("volume_hash"):
                        raise ModelError(
                            "The generated stamp was edited outside PrintMark. "
                            "Remove it in Orca before replacing it."
                        )
                    continue
                subtype = part.get("subtype", "normal_part")
                if subtype == "negative_part":
                    raise ModelError(
                        "Existing negative parts require a Boolean-aware preview "
                        "and are not supported yet."
                    )
                if subtype != "normal_part":
                    if subtype not in {
                        "modifier_part",
                        "support_enforcer",
                        "support_blocker",
                        "precise_seam_center",
                        "precise_seam_left",
                        "precise_seam_right",
                        "precise_seam_enforced",
                        "precise_seam_blocked",
                        "precise_seam_neutral",
                    }:
                        raise ModelError("The project contains an unsupported part type.")
                    continue
                path = self.reference_path(ROOT_MODEL, component)
                meshes.append(
                    self._transform_resource(
                        self._resource(path, pid), transform(component.get("transform"))
                    )
                )
            if marked and not found_mark:
                raise ModelError("The saved stamp is missing. Reopen the original source project.")
            if not meshes:
                continue
            matrix = transform(item.get("transform"))
            objects.append(
                ModelObject(
                    oid,
                    metadata(settings, "name", f"Object {oid}"),
                    self._transform_resource(self._merge_resources(meshes), matrix),
                    matrix,
                    item.get("printable", "1") not in {"0", "false"},
                )
            )
        return objects

    def object(self, object_id):
        for obj in self.objects:
            if obj.id == str(object_id):
                return obj
        raise ModelError("The selected object no longer exists.")

    def export(self, object_id, stamp):
        obj = self.object(object_id)
        compiled = self.compile(obj, stamp)
        return self.export_marks({obj.id: (stamp, compiled)}), compiled

    def preview(self, obj, stamp):
        key = obj.id, json.dumps(stamp.to_json(), sort_keys=True), GENERATOR
        if self.preview_cache is not None and self.preview_cache[0] == key:
            return self.preview_cache[1]
        compiled = self.compile(obj, stamp)
        meshes = compiled.mesh, compiled.result
        # Include Python tuples, array views and native copies in the estimate.
        estimated_bytes = 256 * sum(len(mesh.vertices) + len(mesh.triangles) for mesh in meshes)
        if estimated_bytes <= MAX_PREVIEW_CACHE_BYTES:
            self.preview_cache = key, compiled
        return compiled

    def compile(self, obj, stamp):
        compiled = compile_stamp(obj.mesh, stamp)
        if not obj.printable:
            raise ModelError("The selected object is disabled for printing.")
        if stamp.operation == "recess":
            return compiled
        added = self.raised_delta(obj, compiled)
        minimum_z = added.bounding_box()[2]
        if minimum_z < -PLATE_TOLERANCE_MM:
            raise ModelError(
                f"Raised text adds material {abs(minimum_z):.3f} mm below the plate. "
                "Choose recessed text or another face."
            )
        plates = self.plate_membership()
        if obj.id not in plates:
            raise ModelError("The selected object's plate membership is ambiguous.")
        for other in self.objects:
            if obj.id == other.id or not other.printable or plates[other.id] != plates[obj.id]:
                continue
            if self.overlap(added, other.mesh.solid):
                raise ModelError(f"Raised text would intersect {other.name} (object {other.id}).")
        warnings = (
            *compiled.warnings,
            "Raised text: printer bounds and supports need slicer review.",
        )
        if obj.mesh.normals[stamp.face, 2] < -0.01:
            warnings += ("The raised text faces downward. Inspect support and layer contact.",)
        return replace(compiled, warnings=warnings)

    @staticmethod
    def raised_delta(obj, compiled):
        added = compiled.result.solid - obj.mesh.solid
        if added.status() != Error.NoError or added.is_empty():
            raise ModelError("The geometry kernel could not verify added raised material.")
        return added

    @staticmethod
    def overlap(first, second):
        a, b = first.bounding_box(), second.bounding_box()
        if any(a[i + 3] <= b[i] or b[i + 3] <= a[i] for i in range(3)):
            return False
        intersection = first ^ second
        if intersection.status() != Error.NoError:
            raise ModelError("The geometry kernel could not check for a new collision.")
        return intersection.volume() > COLLISION_TOLERANCE_MM3

    def plate_membership(self):
        plates = self.config.findall("plate")
        printable = {obj.id for obj in self.objects if obj.printable}
        if not plates:
            return dict.fromkeys(printable, 0)
        membership = {}
        for index, plate in enumerate(plates):
            for instance in plate.findall("model_instance"):
                oid = metadata(instance, "object_id")
                if oid in membership or not oid:
                    raise ModelError("The project contains ambiguous plate membership.")
                membership[oid] = index
        if not printable <= membership.keys():
            raise ModelError("The project contains ambiguous plate membership.")
        return membership

    def check_raised_pairs(self, marks):
        raised = [
            (self.object(oid), compiled)
            for oid, (stamp, compiled) in marks.items()
            if stamp.operation == "raise"
        ]
        if len(raised) < 2:
            return
        plates = self.plate_membership()
        deltas = [(obj, self.raised_delta(obj, compiled)) for obj, compiled in raised]
        for index, (obj, first) in enumerate(deltas):
            for other, second in deltas[index + 1 :]:
                if plates[obj.id] == plates[other.id] and self.overlap(first, second):
                    raise ModelError(
                        f"Raised marks on objects {obj.id} and {other.id} would collide."
                    )

    def export_marks(self, replacements):
        root, config = copy.deepcopy(self.root), copy.deepcopy(self.config)
        manifest = copy.deepcopy(self.manifest)
        if set(manifest["marks"]) <= replacements.keys():
            manifest["generator"] = GENERATOR
        resources = root.find(tag("resources"))
        ids = [int(n.get("id")) for n in resources if n.get("id", "").isdigit()]
        ids.extend(int(p.get("id")) for p in config.findall(".//part") if p.get("id", "").isdigit())
        next_id = max(ids, default=0) + 1
        for oid, replacement in replacements.items():
            obj = self.object(oid)
            node = resources.find(f"{tag('object')}[@id='{oid}']")
            settings = config.find(f"object[@id='{oid}']")
            prior = manifest["marks"].pop(oid, None)
            if prior:
                vid = prior["volume_id"]
                self.require_exclusive_stamp(oid, vid)
                resources.remove(resources.find(f"{tag('object')}[@id='{vid}']"))
                node.find(tag("components")).remove(
                    node.find(f"{tag('components')}/{tag('component')}[@objectid='{vid}']")
                )
                settings.remove(settings.find(f"part[@id='{vid}']"))
            else:
                vid = str(next_id)
                next_id += 1
            if replacement is None:
                continue
            stamp, compiled = replacement
            local = compiled.mesh.transformed(np.linalg.inv(obj.matrix))
            volume = ET.SubElement(resources, tag("object"), {"id": vid, "type": "model"})
            volume.append(mesh_element(local))
            ET.SubElement(node.find(tag("components")), tag("component"), {"objectid": vid})
            part = ET.SubElement(
                settings,
                "part",
                {
                    "id": vid,
                    "subtype": "negative_part" if stamp.operation == "recess" else "normal_part",
                },
            )
            add_metadata(part, "name", "PrintMark/" + stamp.text)
            add_metadata(part, "matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1")
            serialized_mesh = read_mesh(volume.find(tag("mesh")))
            manifest["marks"][oid] = {
                "volume_id": vid,
                "volume_hash": serialized_mesh.fingerprint,
                "stamp": stamp.to_json(),
            }
        entries = self.entries | {
            ROOT_MODEL: xml_bytes(root),
            CONFIG: xml_bytes(config),
            MANIFEST: json.dumps(manifest, allow_nan=False).encode(),
        }
        check_entries(entries)
        result = io.BytesIO()
        with ZipFile(result, "w", ZIP_DEFLATED) as archive:
            for name, data in entries.items():
                # A fixed time (the ZIP epoch): the same label always gives the same file.
                info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.external_attr = 0o600 << 16
                archive.writestr(info, data, ZIP_DEFLATED)
        data = result.getvalue()
        restored = Project.load(data, "verified.3mf")
        if restored.manifest != manifest or len(restored.objects) != len(self.objects):
            raise ModelError("The exported project does not match the reviewed marks.")
        for obj in self.objects:
            reopened = restored.object(obj.id)
            if reopened.mesh.fingerprint != obj.mesh.fingerprint or not np.array_equal(
                reopened.matrix, obj.matrix
            ):
                raise ModelError("An object changed while writing the project.")
        return data

    def require_exclusive_stamp(self, oid, vid):
        """Reject any additional reference to a volume before mutating its owner."""
        references = self.references[ROOT_MODEL, vid]
        owners = [
            obj.get("id")
            for obj in self.config.findall("object")
            if obj.find(f"part[@id='{vid}']") is not None
        ]
        if len(references) != 1 or owners != [oid]:
            raise ModelError("The generated stamp is shared or ambiguously owned.")

    def material_suggestion(self, obj):
        if self.demo:
            return {"value": "PLA", "source": "demo"}
        settings = self.config.find(f"object[@id='{obj.id}']")
        # Orca assignments and paint can override the project-level spool list.
        # Without qualified attribution, require review for these objects.
        overrides = [
            value
            for item in settings.iter("metadata")
            if item.get("key") == "extruder"
            and (value := item.get("value", "")) not in {"", "0", "1"}
        ]
        if self.material and not overrides and not self.has_filament_paint:
            return {"value": self.material, "source": "single project filament"}
        return {"value": "", "source": "unknown"}

    def to_json(self):
        return {
            "filename": self.filename,
            "objects": [
                obj.to_json() | {"material_suggestion": self.material_suggestion(obj)}
                for obj in self.objects
            ],
            "marks": self.manifest["marks"],
        }


def merge_meshes(meshes):
    if len(meshes) > 1:
        solid = meshes[0].solid
        for mesh in meshes[1:]:
            solid = solid + mesh.solid
        return mesh_from_solid(solid)
    points, faces = [], []
    for mesh in meshes:
        offset = len(points)
        points.extend(mesh.vertices)
        faces.extend(tuple(v + offset for v in face) for face in mesh.triangles)
    return Mesh(tuple(points), tuple(faces)).validated()
