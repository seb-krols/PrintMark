import io
import json
import xml.etree.ElementTree as ET
from dataclasses import replace
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pytest
from test_model3d import block, cylinder, facing

from basemark.model3d import ModelError, Stamp
from basemark.project3mf import (
    CONFIG,
    MANIFEST,
    ROOT_MODEL,
    Project,
    tag,
    transform,
    xml,
    xml_bytes,
)


def packed(entries):
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return output.getvalue()


def stamp_for(project, **kwargs):
    obj = project.objects[0]
    return Stamp(obj.mesh.fingerprint, 4, (40, 10, 15), **kwargs)


def test_native_negative_volume_round_trip_and_replacement_are_idempotent():
    source = Project.from_mesh(block())
    first, _ = source.export("2", stamp_for(source))
    project = Project.load(first, "marked.3mf")
    assert project.objects[0].mesh.fingerprint == source.objects[0].mesh.fingerprint
    updated, _ = project.export("2", replace(stamp_for(project), text="(PETG)", height=4))
    restored = Project.load(updated, "updated.3mf")
    assert len(restored.root.find(tag("resources"))) == 3
    parts = restored.config.find("object[@id='2']").findall("part")
    assert len(parts) == 2 and parts[1].get("subtype") == "negative_part"
    assert restored.manifest["marks"]["2"]["stamp"]["text"] == "(PETG)"
    assert len(source.root.find(tag("resources"))) == 2  # source remains immutable
    raised, _ = restored.export("2", replace(stamp_for(restored), operation="raise"))
    assert (
        Project.load(raised, "raised.3mf").config.findall(".//part")[1].get("subtype")
        == "normal_part"
    )


def test_preserves_external_mesh_settings_paint_and_unknown_archive_entries():
    source = Project.from_mesh(block())
    root = xml(source.entries[ROOT_MODEL])
    resources = root.find(tag("resources"))
    body = resources.find(f"{tag('object')}[@id='1']")
    body.find(f"{tag('mesh')}/{tag('triangles')}/{tag('triangle')}").set("paint_supports", "1")
    external = ET.Element(tag("model"), {"unit": "millimeter"})
    ET.SubElement(external, tag("resources")).append(body)
    resources.remove(body)
    component = root.find(f".//{tag('component')}")
    component.set(
        "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path",
        "/3D/Objects/body.model",
    )
    settings = b'{"filament_type":["PETG"],"profile":"preserve me"}'
    entries = source.entries | {
        ROOT_MODEL: xml_bytes(root),
        "3D/Objects/body.model": xml_bytes(external),
        "Metadata/project_settings.config": settings,
        "Metadata/custom-profile.bin": b"\x00keep exact\xff",
    }
    project = Project.load(packed(entries), "orca.3mf")
    output, _ = project.export("2", stamp_for(project))
    with ZipFile(io.BytesIO(output)) as archive:
        for name, data in entries.items():
            if name not in {ROOT_MODEL, CONFIG}:
                assert archive.read(name) == data
    assert project.material == "PETG"


@pytest.mark.parametrize(
    "matrix",
    [
        "0 1 0 -1 0 0 0 0 1 80 10 0",
        "-1 0 0 0 1 0 0 0 1 80 10 0",
        "2 0 0 0 1 0 0 0 0.5 10 10 0",
    ],
)
def test_world_placement_survives_rotated_scaled_and_mirrored_build_transforms(matrix):
    source = Project.from_mesh(block())
    root = xml(source.entries[ROOT_MODEL])
    root.find(f"{tag('build')}/{tag('item')}").set("transform", matrix)
    project = Project(source.entries | {ROOT_MODEL: xml_bytes(root)}, "transformed.3mf")
    obj = project.objects[0]
    point = (transform(matrix) @ np.array([30, 0, 15, 1]))[:3]
    stamp = Stamp(obj.mesh.fingerprint, 4, tuple(map(float, point)), height=4)
    output, _ = project.export(obj.id, stamp)
    restored = Project.load(output, "marked.3mf")
    assert restored.objects[0].mesh.fingerprint == obj.mesh.fingerprint
    assert restored.manifest["marks"][obj.id]["stamp"]["anchor"] == pytest.approx(point)


@pytest.mark.parametrize("change", ["geometry", "component", "missing", "manifest", "operation"])
def test_external_changes_to_owned_stamp_never_get_silently_overwritten(change):
    project = Project.from_mesh(block())
    data, _ = project.export("2", stamp_for(project))
    with ZipFile(io.BytesIO(data)) as z:
        entries = {name: z.read(name) for name in z.namelist()}
    root, config = xml(entries[ROOT_MODEL]), xml(entries[CONFIG])
    if change == "geometry":
        vertex = root.find(
            f"{tag('resources')}/{tag('object')}[@id='3']/{tag('mesh')}/{tag('vertices')}/{tag('vertex')}"
        )
        vertex.set("x", str(float(vertex.get("x")) + 1))
    elif change == "component":
        root.find(f".//{tag('component')}[@objectid='3']").set(
            "transform", "1 0 0 0 1 0 0 0 1 2 0 0"
        )
    elif change == "missing":
        obj = root.find(f".//{tag('object')}[@id='2']/{tag('components')}")
        obj.remove(obj.find(f"{tag('component')}[@objectid='3']"))
    elif change == "manifest":
        del entries[MANIFEST]
    else:
        config.find("object/part[@id='3']").set("subtype", "normal_part")
    entries.update({ROOT_MODEL: xml_bytes(root), CONFIG: xml_bytes(config)})
    with pytest.raises(ModelError):
        Project.load(packed(entries), "changed.3mf")


@pytest.mark.parametrize("name", ["../escape", "/absolute", "bad\\path", "Metadata/plate_1.gcode"])
def test_unsafe_or_sliced_packages_are_rejected(name):
    entries = Project.from_mesh(block()).entries | {name: b"not executed"}
    with pytest.raises(ModelError):
        Project.load(packed(entries), "unsafe.3mf")


def test_entities_and_unknown_manifest_schemas_are_rejected():
    with pytest.raises(ModelError):
        xml(b'<!DOCTYPE x [<!ENTITY y "expanded">]><x>&y;</x>')
    entries = Project.from_mesh(block()).entries | {
        MANIFEST: json.dumps({"schema": 2, "marks": {}}).encode()
    }
    with pytest.raises(ModelError, match="metadata"):
        Project.load(packed(entries), "newer.3mf")


def test_shared_instances_and_preexisting_negative_volumes_are_explicitly_rejected():
    source = Project.from_mesh(block())
    root = xml(source.entries[ROOT_MODEL])
    build = root.find(tag("build"))
    ET.SubElement(build, tag("item"), {"objectid": "2"})
    with pytest.raises(ModelError, match="individual objects"):
        Project(source.entries | {ROOT_MODEL: xml_bytes(root)}, "copies.3mf")
    config = xml(source.entries[CONFIG])
    config.find("object/part").set("subtype", "negative_part")
    with pytest.raises(ModelError, match="negative parts"):
        Project(source.entries | {CONFIG: xml_bytes(config)}, "negative.3mf")


def test_overlapping_positive_parts_are_unioned_for_the_preview_only():
    from basemark.project3mf import merge_meshes

    left = block(width=20, depth=20, height=20)
    matrix = np.eye(4)
    matrix[0, 3] = 10
    combined = merge_meshes([left, left.transformed(matrix)])
    assert combined.volume == pytest.approx(30 * 20 * 20)
    assert combined.validated() is combined


@pytest.mark.parametrize("change", ["duplicate-resource", "future-part-type", "invalid-schema"])
def test_ambiguous_or_future_project_contracts_are_refused(change):
    project = Project.from_mesh(block())
    root = xml(project.entries[ROOT_MODEL])
    config = xml(project.entries[CONFIG])
    entries = dict(project.entries)
    if change == "duplicate-resource":
        resources = root.find(tag("resources"))
        ET.SubElement(resources, tag("object"), {"id": "1", "type": "model"})
    elif change == "future-part-type":
        config.find("object/part").set("subtype", "unknown-new-physical-volume")
    else:
        entries[MANIFEST] = json.dumps({"schema": True, "marks": {}}).encode()
    entries.update({ROOT_MODEL: xml_bytes(root), CONFIG: xml_bytes(config)})
    with pytest.raises(ModelError):
        Project.load(packed(entries), "ambiguous.3mf")


@pytest.mark.parametrize("operation", ["recess", "raise"])
def test_curved_stamp_exports_as_native_part_and_reopens_editable(operation):
    project = Project.from_mesh(cylinder(), "bottle.stl")
    obj = project.objects[0]
    face, anchor = facing(obj.mesh, (0, -1, 0), obj.mesh.points.mean(axis=0) + (0, -15, 0))
    stamp = Stamp(obj.mesh.fingerprint, face, anchor, height=5, operation=operation)
    data, compiled = project.export(obj.id, stamp)
    assert compiled.surface == "curved"
    reopened = Project.load(data, "bottle.3mf")
    assert reopened.objects[0].mesh.fingerprint == obj.mesh.fingerprint
    assert Stamp.from_dict(reopened.manifest["marks"][obj.id]["stamp"]) == replace(
        stamp, anchor=list(stamp.anchor)
    )
    expected = "negative_part" if operation == "recess" else "normal_part"
    assert reopened.config.find(f".//part[@subtype='{expected}']") is not None
    # Re-exporting replaces the generated part instead of stacking another cutter.
    again, _ = reopened.export(obj.id, replace(stamp, text="(ABS)"))
    assert len(Project.load(again, "bottle.3mf").config.findall(".//part")) == 2
