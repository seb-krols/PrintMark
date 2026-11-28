from dataclasses import replace

import numpy as np
import pytest

from basemark.model3d import (
    Mesh,
    ModelError,
    Stamp,
    compile_stamp,
    read_stl,
    surface_frame,
    write_stl,
)
from basemark.text_geom import text_polygons


def block(width=60, depth=40, height=30):
    vertices = (
        (0, 0, 0),
        (width, 0, 0),
        (width, depth, 0),
        (0, depth, 0),
        (0, 0, height),
        (width, 0, height),
        (width, depth, height),
        (0, depth, height),
    )
    faces = (
        (0, 2, 1),
        (0, 3, 2),
        (4, 5, 6),
        (4, 6, 7),
        (0, 1, 5),
        (0, 5, 4),
        (1, 2, 6),
        (1, 6, 5),
        (2, 3, 7),
        (2, 7, 6),
        (3, 0, 4),
        (3, 4, 7),
    )
    return Mesh(vertices, faces).validated()


def front_stamp(mesh, **kwargs):
    return Stamp(mesh.fingerprint, 4, (30, 0, 15), **kwargs)


def test_stl_round_trip_and_global_inversion():
    mesh = block()
    restored = read_stl(write_stl(mesh))
    assert restored.volume == pytest.approx(72000)
    inverted = Mesh(mesh.vertices, tuple((a, c, b) for a, b, c in mesh.triangles))
    assert read_stl(write_stl(inverted)).volume == pytest.approx(mesh.volume)


@pytest.mark.parametrize("operation", ["recess", "raise"])
@pytest.mark.parametrize("angle", [0, 35, 90])
def test_watertight_stamp_volume_on_vertical_face_preserves_letter_holes(operation, angle):
    mesh = block()
    stamp = front_stamp(mesh, text="(B8)", operation=operation, angle=angle)
    compiled = compile_stamp(mesh, stamp)
    shape = text_polygons(stamp.text, stamp.height, mirrored=False)
    assert sum(len(poly.interiors) for poly in getattr(shape, "geoms", [shape])) >= 4
    assert compiled.mesh.volume == pytest.approx(shape.area * (stamp.depth + 0.02), rel=1e-8)
    assert compiled.thickness == pytest.approx(40)
    assert compiled.mesh.validated() is compiled.mesh
    y = compiled.mesh.points[:, 1]
    if operation == "recess":
        assert y.min() == pytest.approx(-0.02)
        assert y.max() == pytest.approx(0.4)
    else:
        assert y.min() == pytest.approx(-0.4)
        assert y.max() == pytest.approx(0.02)


@pytest.mark.parametrize(
    "face, anchor",
    [(0, (30, 20, 0)), (2, (30, 20, 30)), (6, (60, 20, 15)), (8, (30, 40, 15)), (10, (0, 20, 15))],
)
def test_surface_frames_remain_right_handed_on_all_sides(face, anchor):
    mesh = block()
    stamp = Stamp(mesh.fingerprint, face, anchor, text="PLA", height=4)
    _, u, v, n = surface_frame(mesh, stamp)
    assert np.cross(u, v) == pytest.approx(n)
    assert compile_stamp(mesh, stamp).mesh.volume > 0


def test_offsets_can_cross_triangles_but_not_face_edges():
    mesh = block()
    stamp = front_stamp(mesh, offset_u=5, offset_v=2)
    assert compile_stamp(mesh, stamp).mesh.volume > 0
    with pytest.raises(ModelError, match="crosses an edge"):
        compile_stamp(mesh, replace(stamp, offset_u=30))


def test_stale_model_anchor_and_through_cut_are_rejected():
    mesh = block()
    stamp = front_stamp(mesh)
    for invalid in [
        replace(stamp, mesh_hash="stale"),
        replace(stamp, anchor=(300, 0, 15)),
        replace(stamp, anchor=(30, 1, 15)),
        replace(stamp, face=100),
    ]:
        with pytest.raises(ModelError):
            compile_stamp(mesh, invalid)
    thin = block(depth=0.3)
    with pytest.raises(ModelError, match="cut through"):
        compile_stamp(thin, front_stamp(thin))


def test_small_near_edge_stamp_warns_without_blocking():
    mesh = block()
    result = compile_stamp(mesh, front_stamp(mesh, height=1, offset_v=-13))
    assert any("4 mm" in warning for warning in result.warnings)
    assert any("2 mm" in warning for warning in result.warnings)


@pytest.mark.parametrize(
    "changes",
    [
        {"height": float("nan")},
        {"depth": -1},
        {"face": True},
        {"anchor": [0, 0, float("inf")]},
        {"operation": "unknown"},
        {"unexpected": 1},
    ],
)
def test_untrusted_stamp_definitions_rejected(changes):
    with pytest.raises(ModelError):
        Stamp.from_dict(front_stamp(block()).to_json() | changes)


def test_open_mesh_is_not_silently_repaired():
    mesh = block()
    with pytest.raises(ModelError, match="closed"):
        Mesh(mesh.vertices, mesh.triangles[:-1]).validated()


def test_boolean_result_removes_only_recess_and_adds_only_raised_depth():
    mesh = block()
    for operation in ("recess", "raise"):
        stamp = front_stamp(mesh, operation=operation)
        result = compile_stamp(mesh, stamp)
        expected = text_polygons(stamp.text, stamp.height, mirrored=False).area * stamp.depth
        delta = (
            mesh.volume - result.result.volume
            if operation == "recess"
            else result.result.volume - mesh.volume
        )
        assert delta == pytest.approx(expected, rel=1e-7)
        assert result.result.validated() is result.result
        assert result.marked_faces


def test_boolean_containment_catches_small_cavity_between_thickness_samples():
    from manifold3d import Manifold

    from basemark.model3d import mesh_from_solid

    base = block()
    pocket = Manifold.cube((0.1, 0.1, 0.1)).translate((30.05, 0.15, 15.95))
    mesh = mesh_from_solid(base.solid - pocket)
    face = next(
        i
        for i, n in enumerate(mesh.normals)
        if n[1] < -0.99 and np.abs(mesh.points[mesh.faces[i], 1]).max() < 1e-7
    )
    stamp = Stamp(mesh.fingerprint, face, (30, 0, 15), text="I")
    with pytest.raises(ModelError, match="cavity"):
        compile_stamp(mesh, stamp)
