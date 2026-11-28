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

from basemark.model3d import Stamp, write_stl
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
    report = json.loads((marked_dir / "result.json").read_text())
    assert report["return_code"] == 0
    with ZipFile(marked_dir / "marked.3mf") as archive:
        config = ET.fromstring(archive.read("Metadata/model_settings.config"))
        assert any(part.get("subtype") == "negative_part" for part in config.findall(".//part"))
    z = round(float(anchor[2]), 1)
    baseline = outer_front_values(control_dir / "plate_1.gcode", z)
    changed = outer_front_values(marked_dir / "plate_1.gcode", z)
    assert baseline == {0}
    assert len(changed) > 3 and any(abs(value - 0.4) < 0.03 for value in changed)
    assert source.read_bytes() == marked
