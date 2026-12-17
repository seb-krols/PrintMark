from dataclasses import replace

import numpy as np
import pytest
from manifold3d import Manifold

from basemark.model3d import (
    Mesh,
    ModelError,
    Stamp,
    compile_stamp,
    fit_height,
    mesh_from_solid,
    read_stl,
    smoothed_normal,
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
    shape = text_polygons(stamp.text, stamp.height, mirrored=False, cutout=False)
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
    with pytest.raises(ModelError, match="off the surface|crosses"):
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
        expected = (
            text_polygons(stamp.text, stamp.height, mirrored=False, cutout=False).area * stamp.depth
        )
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


def solid_mesh(solid):
    return mesh_from_solid(solid)


def facing(mesh, direction, near):
    """Index and centre of the triangle facing ``direction`` closest to ``near``."""
    centres = mesh.points[mesh.faces].mean(axis=1)
    score = np.where(
        mesh.normals @ np.asarray(direction, dtype=float) > 0.95,
        np.linalg.norm(centres - np.asarray(near, dtype=float), axis=1),
        np.inf,
    )
    face = int(np.argmin(score))
    return face, tuple(map(float, centres[face]))


def cylinder(radius=15, height=40, segments=96):
    return solid_mesh(Manifold.cylinder(height, radius, radius, segments))


@pytest.mark.parametrize("operation", ["recess", "raise"])
def test_text_follows_a_cylinder_wall(operation):
    mesh = cylinder()
    face, anchor = facing(mesh, (0, -1, 0), (0, -15, 20))
    stamp = Stamp(mesh.fingerprint, face, anchor, height=6, depth=0.6, operation=operation)
    compiled = compile_stamp(mesh, stamp)
    assert compiled.surface == "curved"
    assert 20 < compiled.max_slope <= 45
    assert any("stretched" in warning for warning in compiled.warnings)
    assert compiled.mesh.validated() is compiled.mesh
    change = compiled.result.volume - mesh.volume
    assert (change < 0) if operation == "recess" else (change > 0)
    # Every changed triangle stays within the stamp's depth band around the wall,
    # instead of a flat cut that would leave the edges of the text shallow or deep.
    marked = compiled.result.points[compiled.result.faces[list(compiled.marked_faces)]]
    radii = np.linalg.norm(marked[..., :2], axis=2)
    assert compiled.marked_faces
    if operation == "recess":
        assert radii.min() > 15 - 0.6 / np.cos(np.radians(45)) - 0.01
        assert radii.max() < 15 + 0.05
    else:
        assert radii.max() < 15 + 0.6 / np.cos(np.radians(45)) + 0.05
        assert radii.min() > 15 - 0.1


def test_text_follows_a_sphere_and_a_slightly_uneven_flat_face():
    sphere = solid_mesh(Manifold.sphere(20, 128))
    face, anchor = facing(sphere, (0, -1, 0), (0, -20, 0))
    compiled = compile_stamp(sphere, Stamp(sphere.fingerprint, face, anchor, height=5))
    assert compiled.surface == "curved" and compiled.result.volume < sphere.volume

    plate = solid_mesh(Manifold.cube((60, 40, 10)).refine(8))
    points = np.array(plate.vertices)
    top = points[:, 2] > 9.99
    points[top, 2] += np.random.default_rng(1).uniform(-0.003, 0.003, top.sum())
    uneven = Mesh(tuple(map(tuple, points.tolist())), plate.triangles).validated()
    face, anchor = facing(uneven, (0, 0, 1), (30, 20, 10))
    compiled = compile_stamp(uneven, Stamp(uneven.fingerprint, face, anchor, height=6))
    assert compiled.surface == "curved"
    assert compiled.max_slope < 1
    assert not compiled.warnings


def test_planar_faces_keep_the_exact_planar_stamp():
    mesh = block()
    compiled = compile_stamp(mesh, front_stamp(mesh))
    assert compiled.surface == "planar" and compiled.max_slope == 0
    marked = compiled.result.points[compiled.result.faces[list(compiled.marked_faces)]]
    # Recess walls and floors lie between the face and the recess floor.
    assert marked[..., 1].min() == pytest.approx(0) and marked[..., 1].max() <= 0.4 + 1e-9


def test_curved_placements_refuse_wrapping_steps_holes_and_thin_walls():
    small = cylinder(radius=12)
    face, anchor = facing(small, (0, -1, 0), (0, -12, 20))
    with pytest.raises(ModelError, match="turns"):
        compile_stamp(small, Stamp(small.fingerprint, face, anchor, height=6))

    step = solid_mesh(
        Manifold.cube((60, 40, 10)) + Manifold.cube((30, 40, 3)).translate((30, 0, 10))
    )
    face, anchor = facing(step, (0, 0, 1), (25, 20, 10))
    with pytest.raises(ModelError, match="step|off the surface"):
        compile_stamp(step, Stamp(step.fingerprint, face, anchor, height=6, offset_u=8))

    holed = solid_mesh(
        (
            Manifold.cube((60, 40, 10)) - Manifold.cylinder(20, 1, 1, 32).translate((30, 20, -5))
        ).refine(2)
    )
    face, anchor = facing(holed, (0, 0, 1), (30, 20.5, 10))
    beside = Stamp(holed.fingerprint, face, anchor, height=6)
    # Here the hole falls between letters: allowed, but flagged as nearby.
    assert any("2 mm" in warning for warning in compile_stamp(holed, beside).warnings)
    across = replace(beside, text="MMM", offset_u=30 - anchor[0], offset_v=20 - anchor[1])
    with pytest.raises(ModelError, match="opening|cavity|step"):
        compile_stamp(holed, across)

    tube = solid_mesh(
        Manifold.cylinder(40, 15, 15, 96)
        - Manifold.cylinder(42, 14.5, 14.5, 96).translate((0, 0, -1))
    )
    face, anchor = facing(tube, (0, -1, 0), (0, -15, 20))
    with pytest.raises(ModelError, match="through"):
        compile_stamp(tube, Stamp(tube.fingerprint, face, anchor, height=5, depth=0.8))


def test_curved_stamp_normal_ignores_single_facet_tilt():
    mesh = cylinder(segments=48)
    face, anchor = facing(mesh, (0, -1, 0), (0, -15, 20))
    stamp = Stamp(mesh.fingerprint, face, anchor, height=4)
    normal = smoothed_normal(mesh, face, np.asarray(anchor), 3)
    facet = mesh.normals[face]
    radial = np.array([anchor[0], anchor[1], 0]) / np.hypot(anchor[0], anchor[1])
    assert normal @ radial > facet @ radial - 1e-9
    assert compile_stamp(mesh, stamp).surface == "curved"


def test_fit_height_prefers_edge_clearance_and_reports_impossible_text():
    mesh = block()
    stamp = front_stamp(mesh)
    height = fit_height(mesh, stamp)
    assert 6 < height <= 12
    compiled = compile_stamp(mesh, replace(stamp, height=height))
    assert not any("2 mm" in warning for warning in compiled.warnings)
    with pytest.raises(ModelError, match="No text size fits"):
        fit_height(mesh, replace(stamp, text="W" * 80))


def test_suggested_fit_checks_exact_tenth_and_searches_disjoint_ranges():
    from dataclasses import replace

    from basemark.model3d import fit_height

    mesh = block()
    stamp = front_stamp(mesh)
    compiled = replace(compile_stamp(mesh, stamp), warnings=("Wording mentions 2 mm.",))
    candidates = []

    def validate(candidate):
        candidates.append(candidate.height)
        if 4.1 <= candidate.height <= 4.8 or 8.1 <= candidate.height <= 8.8:
            return compiled
        raise ModelError("A hole crosses the label.")

    height = fit_height(mesh, stamp, validate=validate)
    assert height == 8.8
    assert all(round(candidate, 1) == candidate for candidate in candidates)
    validate(replace(stamp, height=height))


def test_fit_preserves_stale_and_empty_text_errors():
    from basemark.model3d import fit_height

    mesh = block()
    with pytest.raises(ModelError, match="model changed"):
        fit_height(mesh, Stamp("stale", 4, (30, 0, 15)))
    with pytest.raises(ModelError, match="empty|1.80"):
        fit_height(mesh, front_stamp(mesh, text=""))


@pytest.mark.parametrize(
    ("depth", "expected"), [(1.5, None), (1.3, "behind the letters"), (0.9, "Less than 1 mm")]
)
def test_recess_never_leaves_a_wall_too_thin_to_print(depth, expected):
    """A 1.6 mm tube wall: 0.1 mm behind the letters came out of OrcaSlicer as holes."""
    tube = Manifold.cylinder(25, 12, 12, 128) - Manifold.cylinder(25, 10.4, 10.4, 128)
    mesh = solid_mesh(tube)
    face, anchor = facing(mesh, (0, -1, 0), (0, -12, 12))
    stamp = Stamp(mesh.fingerprint, face, anchor, text="B80", height=5, depth=depth)
    if expected is None:
        with pytest.raises(ModelError, match="go right through"):
            compile_stamp(mesh, stamp)
    else:
        assert any(expected in warning for warning in compile_stamp(mesh, stamp).warnings)
        # Raised text leaves the whole wall.
        compile_stamp(mesh, replace(stamp, operation="raise"))


def test_sampled_remaining_wall_has_location_and_depth():
    mesh = block(depth=1)
    compiled = compile_stamp(mesh, front_stamp(mesh, depth=0.4))
    finding = next(item for item in compiled.findings if item.code == "remaining_wall")
    assert finding.value == pytest.approx(0.6)
    assert finding.units == "mm"
    assert finding.location[1] == pytest.approx(0)


def test_curved_wall_reports_the_limiting_projection_sample():
    outer = Manifold.cylinder(40, 15, 15, 96)
    bore = Manifold.cylinder(44, 14.2, 14.2, 96).translate((0, 0, -2))
    mesh = solid_mesh(outer - bore)
    face, anchor = facing(mesh, (0, -1, 0), (0, -15, 20))
    compiled = compile_stamp(mesh, Stamp(mesh.fingerprint, face, anchor, text="B80", height=3))
    assert compiled.surface == "curved"
    wall = next(item for item in compiled.findings if item.code == "remaining_wall")
    point = np.array(wall.location[:2])
    inward = -np.array(compiled.frame[3][:2])
    projection = float(point @ inward)
    bore_distance = -projection - np.sqrt(projection**2 - (point @ point - 14.2**2))
    slope_cosine = -projection / np.linalg.norm(point)
    assert wall.value == pytest.approx(bore_distance - 0.4 / slope_cosine, abs=0.015)


def test_drape_does_not_project_onto_disconnected_foreground():
    curved = Manifold.cylinder(40, 15, 15, 96)
    foreground = Manifold.cube((20, 1, 25)).translate((-10, -18, 9))
    mesh = solid_mesh(curved + foreground)
    centers = mesh.points[mesh.faces].mean(axis=1)
    eligible = (mesh.normals[:, 1] < -0.95) & (centers[:, 1] > -16)
    distances = np.linalg.norm(centers - (0, -15, 20), axis=1)
    face = int(np.argmin(np.where(eligible, distances, np.inf)))
    anchor = tuple(map(float, centers[face]))
    with pytest.raises(ModelError, match="disconnected surface"):
        compile_stamp(mesh, Stamp(mesh.fingerprint, face, anchor, text="B80", height=4))


def test_fit_handles_real_hole_between_disjoint_valid_heights():
    from dataclasses import replace

    from shapely.geometry import Point, Polygon

    from basemark.model3d import fit_height

    hole = Manifold.cylinder(10, 0.2, 0.2, 32).translate((23, 20, -1))
    mesh = solid_mesh(Manifold.cube((40, 40, 8)) - hole)
    anchor = (20, 20, 8)
    face = next(
        index
        for index, normal in enumerate(mesh.normals)
        if normal[2] > 0.999
        and Polygon(mesh.points[mesh.faces[index]][:, :2]).covers(Point(*anchor[:2]))
    )
    stamp = Stamp(mesh.fingerprint, face, anchor, text="O", height=4)
    assert compile_stamp(mesh, stamp).result.triangles
    with pytest.raises(ModelError):
        compile_stamp(mesh, replace(stamp, height=6))
    assert compile_stamp(mesh, replace(stamp, height=11)).result.triangles
    height = fit_height(mesh, stamp, maximum=11, minimum=4)
    assert round(height, 1) == height
    assert compile_stamp(mesh, replace(stamp, height=height)).result.triangles
