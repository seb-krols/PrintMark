"""Fresh, software-only PrusaSlicer coverage for pocket and sparse continuation."""

import os
import subprocess
from pathlib import Path

import pytest
from manifold3d import Manifold
from shapely.geometry import Point

from basemark.errors import SafeSkip
from basemark.footprint import layer_footprint, plate_parts
from basemark.gcode_parser import parse
from basemark.model3d import mesh_from_solid, write_stl

PRUSA = os.environ.get("PRINTMARK_PRUSA")
pytestmark = pytest.mark.skipif(not PRUSA, reason="set PRINTMARK_PRUSA to PrusaSlicer 2.8.1")
PROFILE = Path(__file__).parent / "fixtures" / "coupon.ini"


@pytest.mark.parametrize("pocket", [False, True], ids=["sparse", "open-pocket"])
def test_real_layer_annotations_distinguish_sparse_infill_from_an_open_pocket(tmp_path, pocket):
    solid = Manifold.cube((70, 36, 4))
    if pocket:
        solid -= Manifold.cube((64, 31, 4)).translate((3, 2.5, 0.6))
    stl = tmp_path / "coupon.stl"
    stl.write_bytes(write_stl(mesh_from_solid(solid)))
    output = tmp_path / "coupon.gcode"
    result = subprocess.run(
        [
            PRUSA,
            "--datadir",
            str(tmp_path / "data"),
            "--load",
            str(PROFILE),
            "--bottom-solid-layers",
            "3",
            "--top-solid-layers",
            "3",
            "--export-gcode",
            "--output",
            str(output),
            str(stl),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    program = parse(output.read_text(), 0.45)
    footprint = layer_footprint(program, 0)
    left, bottom, right, top = footprint.bounds
    center = Point((left + right) / 2, (bottom + top) / 2)
    try:
        _, parts = plate_parts(program, 2, 0.0)
        surfaces = [part.surface for part in parts]
    except SafeSkip:
        surfaces = []
    assert any(region.covers(center) for region in surfaces) is not pocket
