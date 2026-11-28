"""Copy-on-write Orca 3MF adapter. Never extracts an archive or rewrites source meshes."""

from __future__ import annotations

import copy
import io
import json
import posixpath
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

import numpy as np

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
IDENTITY = np.eye(4)
MAX_PACKAGE = 150_000_000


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

    def to_json(self):
        return {"id": self.id, "name": self.name, **self.mesh.to_json()}


class Project:
    def __init__(self, entries, filename):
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
        if self.root.tag != tag("model") or self.root.get("unit", "millimeter") != "millimeter":
            raise ModelError("This adapter supports 3MF models in millimetres only.")
        resource_ids = [n.get("id") for n in self.root.findall(f"{tag('resources')}/*")]
        if len(resource_ids) != len(set(resource_ids)):
            raise ModelError("The project has ambiguous duplicate resource identities.")
        if set(self.root.get("requiredextensions", "").split()) - {"p"}:
            raise ModelError("The 3MF requires an unsupported extension; source left unchanged.")
        self.manifest = {"schema": 1, "marks": {}}
        if MANIFEST in entries:
            try:
                self.manifest = json.loads(entries[MANIFEST])
                if (
                    type(self.manifest["schema"]) is not int
                    or self.manifest["schema"] != 1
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
        self.objects = self._objects()
        if not self.objects:
            raise ModelError("The project has no printable model objects.")
        if sum(len(obj.mesh.triangles) for obj in self.objects) > MAX_TRIANGLES:
            raise ModelError("The combined project exceeds the 200,000 triangle prototype limit.")
        self.material = "PLA"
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
    def load(cls, data, filename):
        filename = PurePosixPath(filename.replace("\\", "/")).name
        if filename.lower().endswith(".stl"):
            return cls.from_mesh(read_stl(data), filename)
        if not filename.lower().endswith(".3mf"):
            raise ModelError("Open an STL or an unsliced Orca 3MF project.")
        if len(data) > MAX_PACKAGE:
            raise ModelError("The project exceeds the 150 MB prototype limit.")
        try:
            with ZipFile(io.BytesIO(data)) as archive:
                infos = archive.infolist()
                if len(infos) > 5000 or sum(i.file_size for i in infos) > MAX_PACKAGE:
                    raise ModelError("The expanded project is too large.")
                names = [i.filename for i in infos]
                if len(names) != len(set(names)):
                    raise ModelError("The project contains duplicate archive entries.")
                for name in names:
                    if "\\" in name or name.startswith("/") or ".." in PurePosixPath(name).parts:
                        raise ModelError("The project contains an unsafe archive path.")
                    if name.lower().endswith((".gcode", ".bgcode")):
                        raise ModelError(
                            "Save an unsliced project first. Cached printer instructions "
                            "cannot be carried into a changed model."
                        )
                entries = {info.filename: archive.read(info) for info in infos}
        except (BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise ModelError("The 3MF archive is damaged, encrypted or unsupported.") from exc
        return cls(entries, filename)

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

    def _resource(self, path, object_id, chain=()):
        if not isinstance(object_id, str) or not object_id.isdigit():
            raise ModelError("Invalid 3MF component identity.")
        key = (path, object_id)
        if key in chain or len(chain) > 16 or path not in self.entries:
            raise ModelError("Unsupported cyclic, missing or deeply nested 3MF component.")
        root = self.root if path == ROOT_MODEL else xml(self.entries[path])
        if root.get("unit", "millimeter") != "millimeter":
            raise ModelError("Mixed model units are unsupported.")
        node = root.find(f"{tag('resources')}/{tag('object')}[@id='{object_id}']")
        if node is None:
            raise ModelError("A 3MF component references a missing object.")
        mesh = node.find(tag("mesh"))
        if mesh is not None:
            return read_mesh(mesh)
        components = node.find(tag("components"))
        if components is None:
            raise ModelError("A 3MF object has neither a mesh nor components.")
        meshes = []
        for component in components:
            raw_path = component.get(f"{{{PRODUCTION}}}path", path)
            target = (
                raw_path.lstrip("/")
                if raw_path.startswith("/")
                else (
                    path
                    if raw_path == path
                    else posixpath.normpath(posixpath.join(posixpath.dirname(path), raw_path))
                )
            )
            meshes.append(
                self._resource(target, component.get("objectid"), (*chain, key)).transformed(
                    transform(component.get("transform"))
                )
            )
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
                    if found_mark or component.get(f"{{{PRODUCTION}}}path"):
                        raise ModelError(
                            "The generated stamp has an unexpected component reference."
                        )
                    expected_type = (
                        "negative_part"
                        if marked["stamp"]["operation"] == "recess"
                        else "normal_part"
                    )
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
                path = component.get(f"{{{PRODUCTION}}}path", ROOT_MODEL).lstrip("/")
                meshes.append(
                    self._resource(path, pid).transformed(transform(component.get("transform")))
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
                    merge_meshes(meshes).transformed(matrix),
                    matrix,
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
        compiled = compile_stamp(obj.mesh, stamp)
        local = compiled.mesh.transformed(np.linalg.inv(obj.matrix))
        root, config = copy.deepcopy(self.root), copy.deepcopy(self.config)
        manifest = copy.deepcopy(self.manifest)
        resources = root.find(tag("resources"))
        node = resources.find(f"{tag('object')}[@id='{obj.id}']")
        settings = config.find(f"object[@id='{obj.id}']")
        prior = manifest["marks"].get(obj.id)
        if prior:
            vid = str(prior["volume_id"])
            resources.remove(resources.find(f"{tag('object')}[@id='{vid}']"))
            node.find(tag("components")).remove(
                node.find(f"{tag('components')}/{tag('component')}[@objectid='{vid}']")
            )
            settings.remove(settings.find(f"part[@id='{vid}']"))
        else:
            ids = [int(n.get("id")) for n in resources if n.get("id", "").isdigit()]
            ids.extend(
                int(p.get("id")) for p in config.findall(".//part") if p.get("id", "").isdigit()
            )
            vid = str(max(ids, default=0) + 1)
        volume = ET.SubElement(resources, tag("object"), {"id": vid, "type": "model"})
        volume.append(mesh_element(local))
        ET.SubElement(node.find(tag("components")), tag("component"), {"objectid": vid})
        part = ET.SubElement(
            settings,
            "part",
            {
                "id": vid,
                "subtype": ("negative_part" if stamp.operation == "recess" else "normal_part"),
            },
        )
        add_metadata(part, "name", "PrintMark/" + stamp.text)
        add_metadata(part, "matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1")
        # Fingerprint the serialized form: floating point formatting is part of
        # the file boundary, and should not make our own next load look stale.
        serialized_mesh = read_mesh(xml(xml_bytes(volume)).find(tag("mesh")))
        manifest["marks"][obj.id] = {
            "volume_id": vid,
            "volume_hash": serialized_mesh.fingerprint,
            "stamp": stamp.to_json(),
        }
        entries = self.entries | {
            ROOT_MODEL: xml_bytes(root),
            CONFIG: xml_bytes(config),
            MANIFEST: json.dumps(manifest, allow_nan=False).encode(),
        }
        result = io.BytesIO()
        with ZipFile(result, "w", ZIP_DEFLATED) as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return result.getvalue(), compiled

    def to_json(self):
        return {
            "filename": self.filename,
            "objects": [obj.to_json() for obj in self.objects],
            "material": self.material,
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
