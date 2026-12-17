"""Optional real-slicer contract test. Generates test output; never sends it to a printer."""

import io
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from test_model3d import block

from basemark.model3d import ModelError, Stamp, write_stl
from basemark.project3mf import Project

ORCA = os.environ.get("PRINTMARK_ORCA")
pytestmark = pytest.mark.skipif(
    not ORCA, reason="set PRINTMARK_ORCA to an OrcaSlicer 2.5.0 executable"
)


def run_orca(tmp_path, folder, *args):
    output = tmp_path / folder
    output.mkdir(exist_ok=True)
    result = subprocess.run(
        [
            ORCA,
            "--datadir",
            str(tmp_path / "orca-data"),
            "--outputdir",
            str(output),
            *map(str, args),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=output,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return output


def package(entries):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def outer_front_values(path, z):
    text = path.read_text()
    layer = next(part for part in text.split(";LAYER_CHANGE") if part.startswith(f"\n;Z:{z:g}\n"))
    section = layer.split(";TYPE:Outer wall")[1].split(";TYPE:")[0]
    points = []
    for line in section.splitlines():
        if line.startswith("G1 ") and " E" in line:
            words = dict(re.findall(r"([XYE])([-+.0-9]+)", line))
            if "Y" in words and float(words["E"]) > 0:
                points.append(float(words["Y"]))
    minimum = min(points)
    return {round(y - minimum, 3) for y in points if y < minimum + 1}


def test_orca_import_resave_and_slice_rebuilds_wall_around_negative_text(tmp_path):
    model = tmp_path / "control.stl"
    model.write_bytes(write_stl(block()))
    reference = (
        run_orca(tmp_path, "reference", "--export-3mf", "reference.3mf", model) / "reference.3mf"
    )
    with ZipFile(reference) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    settings = json.loads(entries["Metadata/project_settings.config"])
    # Generic software-only slicing settings, NOT a qualified printer profile.
    settings.update(
        layer_change_gcode="G92 E0",
        gcode_comments="1",
        layer_height="0.2",
        sparse_infill_density="15%",
        wall_loops="3",
    )
    entries["Metadata/project_settings.config"] = json.dumps(settings).encode()
    project = Project.load(package(entries), "reference.3mf")
    obj = project.objects[0]
    face = next(i for i, normal in enumerate(obj.mesh.normals) if normal[1] < -0.99)
    anchor = obj.mesh.points[obj.mesh.faces[face]].mean(axis=0)
    stamp = Stamp(obj.mesh.fingerprint, face, tuple(map(float, anchor)), height=6)
    marked, _ = project.export(obj.id, stamp)
    source = tmp_path / "marked.3mf"
    source.write_bytes(marked)
    control = tmp_path / "control.3mf"
    control.write_bytes(package(entries))
    marked_dir = run_orca(
        tmp_path, "marked-out", "--slice", "0", "--export-3mf", "marked.3mf", source
    )
    control_dir = run_orca(
        tmp_path, "control-out", "--slice", "0", "--export-3mf", "control.3mf", control
    )
    report = marked_dir / "result.json"  # Orca writes it on Linux only; run_orca checks the exit
    if report.exists():
        assert json.loads(report.read_text())["return_code"] == 0
    with ZipFile(marked_dir / "marked.3mf") as archive:
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
        assert any(part.get("subtype") == "negative_part" for part in config.findall(".//part"))
    z = round(float(anchor[2]), 1)
    baseline = outer_front_values(control_dir / "plate_1.gcode", z)
    changed = outer_front_values(marked_dir / "plate_1.gcode", z)
    assert baseline == {0}
    assert len(changed) > 3 and any(abs(value - 0.4) < 0.03 for value in changed)
    assert source.read_bytes() == marked


def sliced_layers(path):
    layers = {}
    for section in path.read_text().split(";LAYER_CHANGE")[1:]:
        z = re.search(r"^;Z:(\S+)", section, re.MULTILINE)
        if z:
            paths = re.findall(r"^G1\s+[^;\n]*\bE[-+.0-9]+[^\n]*", section, re.MULTILINE)
            layers[float(z[1])] = paths
    return layers


def first_layer_contact(path):
    from shapely import union_all
    from shapely.geometry import LineString

    section = path.read_text().split(";LAYER_CHANGE")[1]
    assert "\n;Z:0.2\n" in section
    assert re.search(r"^M83(?:\s|$)", path.read_text(), re.MULTILINE)
    feature, width, xy, paths = "", None, None, []
    for line in section.splitlines():
        if line.startswith(";TYPE:"):
            feature = line[6:]
        elif line.startswith(";WIDTH:"):
            width = float(line[7:])
        elif line.startswith("G1 "):
            words = dict(re.findall(r"([XYE])([-+.0-9]+)", line.partition(";")[0]))
            if not {"X", "Y"} <= words.keys():
                continue
            end = float(words["X"]), float(words["Y"])
            if (
                feature in {"Inner wall", "Outer wall", "Bottom surface"}
                and xy is not None
                and width
                and float(words.get("E", "0")) > 0
            ):
                paths.append(LineString([xy, end]).buffer(width / 2))
            xy = end
    assert paths
    return union_all(paths)


@pytest.mark.parametrize("case", ["raised-top", "underside-recess", "curved-recess"])
def test_real_orca_layers_and_native_parts_match_operation(tmp_path, case):
    from test_model3d import cylinder, facing

    mesh = cylinder() if case == "curved-recess" else block()
    source = tmp_path / "coupon.stl"
    source.write_bytes(write_stl(mesh))
    reference = run_orca(tmp_path, "source", "--export-3mf", "base.3mf", source) / "base.3mf"
    with ZipFile(reference) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    profile = json.loads(entries["Metadata/project_settings.config"])
    profile.update(layer_change_gcode="G92 E0", gcode_comments="1", layer_height="0.2")
    entries["Metadata/project_settings.config"] = json.dumps(profile).encode()
    project = Project.load(package(entries), "base.3mf")
    obj = project.objects[0]
    directions = {
        "raised-top": (0, 0, 1),
        "underside-recess": (0, 0, -1),
        "curved-recess": (0, -1, 0),
    }
    direction = directions[case]
    near = obj.mesh.points.mean(axis=0)
    if case == "curved-recess":
        near[1] -= 15
    face, anchor = facing(obj.mesh, direction, near)
    operation = "raise" if case == "raised-top" else "recess"
    stamp = Stamp(obj.mesh.fingerprint, face, anchor, text="B80", height=4, operation=operation)
    marked, _ = project.export(obj.id, stamp)
    master = tmp_path / "master.3mf"
    master.write_bytes(marked)
    control = tmp_path / "control.3mf"
    control.write_bytes(package(entries))
    outputs = {
        key: run_orca(tmp_path, key, "--slice", "0", "--export-3mf", "native.3mf", path)
        for key, path in (("marked", master), ("control", control))
    }
    with ZipFile(outputs["marked"] / "native.3mf") as archive:
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
        expected = "normal_part" if operation == "raise" else "negative_part"
        assert any(
            part.get("subtype") == expected
            and any(item.get("value") == "PrintMark/B80" for item in part.findall("metadata"))
            for part in config.findall(".//part")
        )
    control_layers = sliced_layers(outputs["control"] / "plate_1.gcode")
    marked_layers = sliced_layers(outputs["marked"] / "plate_1.gcode")
    if case == "raised-top":
        assert max(marked_layers) - max(control_layers) == pytest.approx(0.4, abs=0.01)
        assert len(marked_layers) > len(control_layers)
        marked_contact = first_layer_contact(outputs["marked"] / "plate_1.gcode")
        control_contact = first_layer_contact(outputs["control"] / "plate_1.gcode")
        assert marked_contact.bounds == pytest.approx(control_contact.bounds, abs=0.002)
        # Orca can move the perimeter seam while keeping the contact footprint.
        assert marked_contact.symmetric_difference(control_contact).area < 0.2
    else:
        assert marked_layers.keys() == control_layers.keys()
        if case == "underside-recess":
            assert marked_layers[0.2] != control_layers[0.2]
            assert max(marked_layers) == pytest.approx(max(control_layers))
        else:
            near_stamp = [z for z in marked_layers if abs(z - anchor[2]) < 1.8]
            assert len(near_stamp) > 4
            assert sum(marked_layers[z] != control_layers[z] for z in near_stamp) > 2
    assert master.read_bytes() == marked


def test_orca_252_unsliced_resave_requires_explicit_verified_rebinding(tmp_path):
    source = tmp_path / "cube.stl"
    source.write_bytes(write_stl(block()))
    reference = run_orca(tmp_path, "source", "--export-3mf", "source.3mf", source) / "source.3mf"
    project = Project.load(reference.read_bytes(), reference.name)
    obj = project.objects[0]
    face = next(i for i, normal in enumerate(obj.mesh.normals) if normal[1] < -0.99)
    anchor = tuple(map(float, obj.mesh.points[obj.mesh.faces[face]].mean(axis=0)))
    data, _ = project.export(obj.id, Stamp(obj.mesh.fingerprint, face, anchor, text="B80"))
    master = tmp_path / "master.3mf"
    master.write_bytes(data)
    manifest = Project.load(data, master.name).placement_sidecar()
    resaved = run_orca(tmp_path, "resaved", "--export-3mf", "resaved.3mf", master) / "resaved.3mf"
    with ZipFile(resaved) as archive:
        assert "Metadata/printmark.json" not in archive.namelist()
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
        assert any(part.get("subtype") == "negative_part" for part in config.findall(".//part"))
    with pytest.raises(ModelError, match="parameters were lost"):
        Project.load(resaved.read_bytes(), resaved.name)
    with pytest.raises(ModelError, match="sidecar"):
        Project.load(resaved.read_bytes(), resaved.name, sidecar=manifest)
    original = Project.load(data, master.name)
    old_id = original.objects[0].id
    new_id = config.find("object").get("id")
    recovered = original.rebind(resaved.read_bytes(), resaved.name, {old_id: new_id})
    assert list(recovered.manifest["marks"]) == [new_id]
    from dataclasses import replace

    rebound = Stamp.from_dict(recovered.manifest["marks"][new_id]["stamp"])
    changed, _ = recovered.export(new_id, replace(rebound, text="B08"))
    reopened = Project.load(changed, "edited.3mf")
    assert reopened.manifest["marks"][new_id]["stamp"]["text"] == "B08"
    assert len(reopened.config.findall(".//part[@subtype='negative_part']")) == 1
    from basemark.project3mf import ROOT_MODEL, tag, xml, xml_bytes

    resave_bytes = resaved.read_bytes()
    with ZipFile(resaved) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    root = xml(entries[ROOT_MODEL])
    generated = root.findall(f".//{tag('component')}")[-1]
    values = generated.get("transform").split()
    values[-1] = str(float(values[-1]) + 0.01)
    generated.set("transform", " ".join(values))
    with pytest.raises(ModelError, match="native stamp geometry"):
        original.rebind(
            package(entries | {ROOT_MODEL: xml_bytes(root)}), resaved.name, {old_id: new_id}
        )
    assert resaved.read_bytes() == resave_bytes
    assert master.read_bytes() == data


def test_real_orca_preserves_modifier_settings_and_support_paint(tmp_path):
    import numpy as np

    from basemark.project3mf import CONFIG, ROOT_MODEL, mesh_element, tag, xml, xml_bytes

    source = tmp_path / "coupon.stl"
    source.write_bytes(write_stl(block()))
    reference = run_orca(tmp_path, "source", "--export-3mf", "source.3mf", source) / "source.3mf"
    project = Project.load(reference.read_bytes(), reference.name)
    obj = project.objects[0]
    root, config = project.root, project.config
    resources = root.find(tag("resources"))
    holder = resources.find(f"{tag('object')}[@id='{obj.id}']")
    source_part = holder.find(f"{tag('components')}/{tag('component')}")
    source_model_path = project.reference_path(ROOT_MODEL, source_part)
    source_model = project.models[source_model_path]
    triangle = source_model.find(f".//{tag('triangle')}")
    triangle.set("paint_supports", "4")  # Orca: unsplit face, support-enforcer state.

    identifiers = [int(item.get("id")) for item in resources]
    identifiers += [int(part.get("id")) for part in config.findall(".//part")]
    modifier_id = str(max(identifiers) + 1)
    local = np.linalg.inv(obj.matrix) @ np.r_[obj.mesh.points.mean(axis=0), 1.0]
    matrix = np.eye(4)
    matrix[:3, 3] = local[:3] - 4
    modifier = ET.SubElement(resources, tag("object"), {"id": modifier_id, "type": "model"})
    modifier.append(mesh_element(block(8, 8, 8).transformed(matrix)))
    ET.SubElement(holder.find(tag("components")), tag("component"), {"objectid": modifier_id})
    part = ET.SubElement(
        config.find(f"object[@id='{obj.id}']"),
        "part",
        {"id": modifier_id, "subtype": "modifier_part"},
    )
    ET.SubElement(part, "metadata", {"key": "name", "value": "Local infill"})
    ET.SubElement(part, "metadata", {"key": "sparse_infill_density", "value": "30%"})
    entries = project.entries | {
        ROOT_MODEL: xml_bytes(root),
        CONFIG: xml_bytes(config),
        source_model_path: xml_bytes(source_model),
    }
    settings = json.loads(entries["Metadata/project_settings.config"])
    settings.update(layer_change_gcode="G92 E0", gcode_comments="1")
    entries["Metadata/project_settings.config"] = json.dumps(settings).encode()
    project = Project.load(package(entries), "painted.3mf")
    obj = project.objects[0]
    face = next(i for i, normal in enumerate(obj.mesh.normals) if normal[1] < -0.99)
    anchor = tuple(map(float, obj.mesh.points[obj.mesh.faces[face]].mean(axis=0)))
    marked, _ = project.export(obj.id, Stamp(obj.mesh.fingerprint, face, anchor, text="B80"))
    master = tmp_path / "master.3mf"
    master.write_bytes(marked)
    result = run_orca(tmp_path, "native", "--slice", "0", "--export-3mf", "native.3mf", master)
    with ZipFile(result / "native.3mf") as archive:
        config = xml(archive.read(CONFIG))
        part = config.find(".//part[@subtype='modifier_part']")
        assert part is not None
        assert part.find("metadata[@key='sparse_infill_density']").get("value") == "30%"
        assert config.find(".//part[@subtype='negative_part']") is not None
        assert any(
            triangle.get("paint_supports")
            for name in archive.namelist()
            if name.endswith(".model")
            for triangle in xml(archive.read(name)).iter(tag("triangle"))
        )
    assert master.read_bytes() == marked


def test_real_orca_two_objects_with_rotated_build_transform(tmp_path):
    from copy import deepcopy

    import numpy as np
    from test_model3d import facing

    from basemark.project3mf import CONFIG, ROOT_MODEL, tag, xml, xml_bytes

    model = tmp_path / "block.stl"
    model.write_bytes(write_stl(block()))
    reference = run_orca(tmp_path, "source", "--export-3mf", "source.3mf", model) / "source.3mf"
    project = Project.load(reference.read_bytes(), reference.name)
    sheet = project.config.find("plate")
    obj = project.objects[0]
    resources = project.root.find(tag("resources"))
    second_id = str(max(int(item.get("id")) for item in resources) + 1)
    second = deepcopy(resources.find(f"{tag('object')}[@id='{obj.id}']"))
    second.attrib = {"id": second_id, "type": "model"}
    resources.append(second)
    settings = deepcopy(project.config.find(f"object[@id='{obj.id}']"))
    settings.set("id", second_id)
    settings.find("metadata[@key='name']").set("value", "Rotated second block")
    project.config.append(settings)
    center = np.linalg.inv(obj.matrix) @ np.r_[obj.mesh.points.mean(axis=0), 1.0]
    shift = np.array([45, 40, 15]) - np.array([-center[1], center[0], center[2]])
    ET.SubElement(
        project.root.find(tag("build")),
        tag("item"),
        {"objectid": second_id, "transform": "0 1 0 -1 0 0 0 0 1 " + " ".join(map(str, shift))},
    )
    instance = ET.SubElement(sheet, "model_instance")
    ET.SubElement(instance, "metadata", {"key": "object_id", "value": second_id})
    ET.SubElement(instance, "metadata", {"key": "instance_id", "value": "0"})
    entries = project.entries | {
        ROOT_MODEL: xml_bytes(project.root),
        CONFIG: xml_bytes(project.config),
    }
    profile = json.loads(entries["Metadata/project_settings.config"])
    profile.update(layer_change_gcode="G92 E0", gcode_comments="1")
    entries["Metadata/project_settings.config"] = json.dumps(profile).encode()
    control = tmp_path / "control.3mf"
    control.write_bytes(package(entries))
    project = Project.load(control.read_bytes(), control.name)
    marks = {}
    for item, direction, operation in zip(
        project.objects, [(0, -1, 0), (0, 0, 1)], ["recess", "raise"], strict=True
    ):
        face, anchor = facing(item.mesh, direction, item.mesh.points.mean(axis=0))
        stamp = Stamp(
            item.mesh.fingerprint, face, anchor, text="B80", height=4, operation=operation
        )
        marks[item.id] = stamp, project.compile(item, stamp)
    data = project.export_marks(marks)
    master = tmp_path / "master.3mf"
    master.write_bytes(data)
    marked = run_orca(tmp_path, "marked", "--slice", "0", "--export-3mf", "result.3mf", master)
    unmarked = run_orca(tmp_path, "control", "--slice", "0", control)
    assert max(sliced_layers(marked / "plate_1.gcode")) == pytest.approx(
        max(sliced_layers(unmarked / "plate_1.gcode")) + 0.4
    )
    with ZipFile(marked / "result.3mf") as archive:
        config = xml(archive.read(CONFIG))
        objects = config.findall("object")
        assert len(objects) == 2
        assert all(
            any(item.get("value") == "PrintMark/B80" for item in obj.findall("part/metadata"))
            for obj in objects
        )
    assert master.read_bytes() == data
