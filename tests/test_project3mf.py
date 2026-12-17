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
    # zipfile on Windows writes "/" for a backslash, so put the name in afterwards.
    entries = Project.from_mesh(block()).entries | {name.replace("\\", "|"): b"not executed"}
    archive = packed(entries).replace(b"bad|path", b"bad\\path")
    assert name.encode() in archive
    with pytest.raises(ModelError):
        Project.load(archive, "unsafe.3mf")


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


def test_raised_underside_rejects_new_penetration_below_plate():
    project = Project.from_mesh(block())
    obj = project.objects[0]
    stamp = Stamp(obj.mesh.fingerprint, 0, (40, 30, 0), operation="raise")
    with pytest.raises(ModelError, match="0.400 mm below"):
        project.export(obj.id, stamp)
    recessed = Stamp(obj.mesh.fingerprint, 0, (40, 30, 0))
    data, _ = project.export(obj.id, recessed)
    assert Project.load(data, "recessed.3mf").manifest["marks"][obj.id]


def test_raised_top_is_checked_against_finished_solid():
    project = Project.from_mesh(block())
    obj = project.objects[0]
    stamp = Stamp(obj.mesh.fingerprint, 2, (40, 30, 30), operation="raise")
    _, compiled = project.export(obj.id, stamp)
    assert compiled.result.points[:, 2].max() == pytest.approx(30.4)
    assert any("printer bounds" in warning for warning in compiled.warnings)


@pytest.mark.parametrize("change", ["orphan", "text", "base", "shared", "duplicate-config"])
def test_every_saved_mark_has_one_verified_owner(change):
    source = Project.from_mesh(block())
    data, _ = source.export("2", stamp_for(source))
    project = Project.load(data, "master.3mf")
    root, config, manifest = project.root, project.config, project.manifest
    if change == "orphan":
        manifest["marks"]["10"] = manifest["marks"].pop("2")
        owner = config.find("object")
        owner.remove(owner.find("part[@id='3']"))
        components = root.find(f".//{tag('object')}[@id='2']/{tag('components')}")
        components.remove(components.find(f"{tag('component')}[@objectid='3']"))
    elif change == "text":
        manifest["marks"]["2"]["stamp"]["text"] = "tampered"
    elif change == "base":
        item = root.find(f".//{tag('item')}")
        item.set("transform", "1 0 0 0 1 0 0 0 1 11 10 0")
    elif change == "shared":
        components = ET.SubElement(
            ET.SubElement(root.find(tag("resources")), tag("object"), {"id": "9"}),
            tag("components"),
        )
        ET.SubElement(components, tag("component"), {"objectid": "3"})
    else:
        ET.SubElement(config, "object", {"id": "2"})
    entries = project.entries | {
        ROOT_MODEL: xml_bytes(root),
        CONFIG: xml_bytes(config),
        MANIFEST: json.dumps(manifest).encode(),
    }
    with pytest.raises(ModelError):
        Project.load(packed(entries), "changed.3mf")


def test_sidecar_restores_exact_master_and_rejects_changed_identity():
    source = Project.from_mesh(block())
    marked, _ = source.export("2", stamp_for(source))
    master = Project.load(marked, "master.3mf")
    sidecar = master.placement_sidecar()
    geometry = dict(master.entries)
    del geometry[MANIFEST]
    with pytest.raises(ModelError, match="parameters were lost"):
        Project.load(packed(geometry), "resaved.3mf")
    restored = Project.load(packed(geometry), "resaved.3mf", sidecar=sidecar)
    assert restored.manifest == master.manifest
    sidecar["objects"]["2"]["matrix"][0][-1] += 1
    with pytest.raises(ModelError, match="sidecar"):
        Project.load(packed(geometry), "resaved.3mf", sidecar=sidecar)


def test_import_bounds_vertices_before_mesh_arrays(monkeypatch):
    from basemark import project3mf

    source = Project.from_mesh(block())
    root = xml(source.entries[ROOT_MODEL])
    points = root.find(f".//{tag('vertices')}")
    for coordinate in range(5):
        ET.SubElement(points, tag("vertex"), {"x": str(coordinate), "y": "0", "z": "0"})
    monkeypatch.setattr(project3mf, "MAX_EXPANDED_VERTICES", 10, raising=False)
    with pytest.raises(ModelError, match="vertex budget"):
        Project.load(packed(source.entries | {ROOT_MODEL: xml_bytes(root)}), "expanded.3mf")


@pytest.mark.parametrize(
    "other_y, other_plate, collision", [(0.2, False, True), (0.2, True, False), (0.4, False, False)]
)
def test_raised_text_plate_neighbours_and_contact(other_y, other_plate, collision):
    import copy

    source = Project.from_mesh(block())
    root, config = source.root, source.config
    obj = root.find(f".//{tag('object')}[@id='2']")
    neighbour = copy.deepcopy(obj)
    neighbour.set("id", "3")
    root.find(tag("resources")).append(neighbour)
    part = copy.deepcopy(config.find("object"))
    part.set("id", "3")
    config.append(part)
    ET.SubElement(
        root.find(tag("build")),
        tag("item"),
        {"objectid": "3", "transform": f"1 0 0 0 1 0 0 0 1 10 {-30 - other_y} 0"},
    )
    if other_plate:
        for oid in ("2", "3"):
            plate = ET.SubElement(config, "plate")
            instance = ET.SubElement(plate, "model_instance")
            ET.SubElement(instance, "metadata", {"key": "object_id", "value": oid})
    project = Project(
        source.entries | {ROOT_MODEL: xml_bytes(root), CONFIG: xml_bytes(config)}, "pair.3mf"
    )
    stamp = stamp_for(project, operation="raise")
    if collision:
        with pytest.raises(ModelError, match="would intersect"):
            project.export("2", stamp)
    else:
        assert project.export("2", stamp)[0]


@pytest.mark.parametrize(
    "materials, override, expected",
    [
        (["PETG"], None, {"value": "PETG", "source": "single project filament"}),
        (["PETG", "PLA"], None, {"value": "", "source": "unknown"}),
        (["PETG"], "2", {"value": "", "source": "unknown"}),
    ],
)
def test_per_object_filament_suggestion_requires_unambiguous_project_evidence(
    materials, override, expected
):
    source = Project.from_mesh(block())
    if override:
        ET.SubElement(
            source.config.find("object"), "metadata", {"key": "extruder", "value": override}
        )
    entries = source.entries | {
        CONFIG: xml_bytes(source.config),
        "Metadata/project_settings.config": json.dumps({"filament_type": materials}).encode(),
    }
    project = Project(entries, "test.3mf")
    assert project.to_json()["objects"][0]["material_suggestion"] == expected


def test_repeated_mesh_references_are_charged_against_expansion_budget(monkeypatch):
    from basemark import project3mf

    source = Project.from_mesh(block())
    root, config = source.root, source.config
    obj = root.find(f".//{tag('object')}[@id='2']")
    second = ET.SubElement(root.find(tag("resources")), tag("object"), {"id": "3"})
    ET.SubElement(ET.SubElement(second, tag("components")), tag("component"), {"objectid": "1"})
    ET.SubElement(
        obj.find(tag("components")),
        tag("component"),
        {
            "objectid": "3",
            "transform": "1 0 0 0 1 0 0 0 1 80 0 0",
        },
    )
    ET.SubElement(config.find("object"), "part", {"id": "3", "subtype": "normal_part"})
    monkeypatch.setattr(project3mf, "MAX_EXPANDED_TRIANGLES", 20)
    with pytest.raises(ModelError, match="triangle budget"):
        Project(
            source.entries | {ROOT_MODEL: xml_bytes(root), CONFIG: xml_bytes(config)},
            "expanded.3mf",
        )


def test_inclined_side_raise_rejects_new_penetration_in_build_coordinates():
    source = Project.from_mesh(block())
    item = source.root.find(f".//{tag('item')}")
    angle = np.radians(17)
    cos, sin = np.cos(angle), np.sin(angle)
    item.set("transform", f"1 0 0 0 {cos} {sin} 0 {-sin} {cos} 10 10 0")
    project = Project(source.entries | {ROOT_MODEL: xml_bytes(source.root)}, "inclined.3mf")
    obj = project.objects[0]
    anchor = (40, 10 - sin * 0.08, cos * 0.08)
    stamp = Stamp(
        obj.mesh.fingerprint,
        4,
        tuple(map(float, anchor)),
        text="I",
        height=0.1,
        depth=0.6,
        operation="raise",
    )
    with pytest.raises(ModelError, match="below the plate"):
        project.export(obj.id, stamp)


def test_new_owned_volume_cannot_cross_archive_limit(monkeypatch):
    from basemark import project3mf

    source = Project.from_mesh(block())
    before = dict(source.entries)
    monkeypatch.setattr(project3mf, "MAX_PACKAGE", sum(map(len, before.values())) + 100)
    with pytest.raises(ModelError, match="archive size"):
        source.export("2", stamp_for(source))
    assert source.entries == before


def test_relative_external_part_path_resolves_against_model_directory():
    from basemark.project3mf import PRODUCTION

    source = Project.from_mesh(block())
    root = source.root
    resources = root.find(tag("resources"))
    part = resources.find(f"{tag('object')}[@id='1']")
    resources.remove(part)
    external = ET.Element(tag("model"), {"unit": "millimeter"})
    ET.SubElement(external, tag("resources")).append(part)
    root.find(f".//{tag('component')}").set(f"{{{PRODUCTION}}}path", "Objects/part.model")
    entries = source.entries | {
        ROOT_MODEL: xml_bytes(root),
        "3D/Objects/part.model": xml_bytes(external),
    }
    restored = Project.load(packed(entries), "relative.3mf")
    assert restored.objects[0].mesh.fingerprint == source.objects[0].mesh.fingerprint
