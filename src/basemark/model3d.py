"""Slicer-independent planar stamps. Coordinates and depths are millimetres."""

from __future__ import annotations

import hashlib
import json
import math
import struct
from dataclasses import asdict, dataclass, replace
from functools import cached_property
from time import perf_counter

import numpy as np
from manifold3d import Error, Manifold, Mesh64
from shapely import constrained_delaunay_triangles, segmentize, union_all
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient

from .errors import SafeSkip
from .footprint import polygons
from .text_geom import text_polygons

MAX_TRIANGLES = 200_000
MAX_STL_BYTES = 100_000_000
SURFACE_TOLERANCE = 0.002
OVERLAP = 0.02
# Curved placement: projected text is refused beyond MAX_SLOPE (it would wrap
# round an edge) and flagged as stretched beyond WARN_SLOPE.
MAX_SLOPE = 45
WARN_SLOPE = 20
FIT_SLOPE = 30
EDGE_MARGIN = 2
MIN_CURVED_EDGE = 0.3
MAX_CURVED_EDGE = 1.5
MAX_REFINEMENT = 4
MAX_STAMP_TRIANGLES = 150_000


# Behind a recess. Less than one layer prints in no orientation; less than one line of a
# 0.4 mm nozzle can leave holes in a side wall (seen in an OrcaSlicer slice of a tube).
THINNEST_WALL = 0.2
THIN_WALL = 0.4


class ModelError(ValueError):
    """An unsupported model or placement; the source is never repaired silently."""


def unit(vector):
    values = np.asarray(vector, dtype=float)
    length = np.linalg.norm(values)
    if values.shape != (3,) or not np.isfinite(values).all() or length < 1e-10:
        raise ModelError("A surface direction must be a finite, non-zero 3D vector.")
    return values / length


@dataclass(frozen=True)
class Mesh:
    vertices: tuple[tuple[float, float, float], ...]
    triangles: tuple[tuple[int, int, int], ...]

    @cached_property
    def points(self):
        return np.asarray(self.vertices, dtype=float)

    @cached_property
    def faces(self):
        return np.asarray(self.triangles, dtype=int)

    @cached_property
    def normals(self):
        triangles = self.points[self.faces]
        normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        return normals / np.linalg.norm(normals, axis=1)[:, None]

    @cached_property
    def fingerprint(self):
        payload = json.dumps(
            [self.vertices, self.triangles], separators=(",", ":"), allow_nan=False
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    @cached_property
    def solid(self):
        solid = Manifold(
            Mesh64(
                vert_properties=np.ascontiguousarray(self.points, dtype=np.float64),
                tri_verts=np.ascontiguousarray(self.faces, dtype=np.uint64),
            )
        )
        if solid.status() != Error.NoError:
            raise ModelError("The geometry kernel could not validate this solid. Repair it first.")
        return solid

    @cached_property
    def shells(self):
        return self.solid.decompose()

    @property
    def volume(self):
        triangles = self.points[self.faces]
        return float(
            np.einsum("ij,ij->i", triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2])).sum()
            / 6
        )

    def validated(self):
        if not self.triangles or len(self.triangles) > MAX_TRIANGLES:
            raise ModelError(f"Use a non-empty model with at most {MAX_TRIANGLES:,} triangles.")
        if self.points.ndim != 2 or self.points.shape[1] != 3:
            raise ModelError("Mesh vertices must have three coordinates.")
        if not np.isfinite(self.points).all() or np.abs(self.points).max() > 1_000_000:
            raise ModelError("Mesh coordinates must be finite and within one million millimetres.")
        if self.faces.ndim != 2 or self.faces.shape[1] != 3:
            raise ModelError("Mesh faces must be triangles.")
        if self.faces.min() < 0 or self.faces.max() >= len(self.points):
            raise ModelError("A mesh triangle references a missing vertex.")
        triangles = self.points[self.faces]
        areas = np.linalg.norm(
            np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1
        )
        if (areas < 1e-12).any():
            raise ModelError(
                "The mesh contains degenerate triangles; repair it in the slicer first."
            )
        directed = np.concatenate(
            [self.faces[:, [0, 1]], self.faces[:, [1, 2]], self.faces[:, [2, 0]]]
        )
        _, inverse, counts = np.unique(
            np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True
        )
        balance = np.bincount(
            inverse.ravel(), weights=np.where(directed[:, 0] < directed[:, 1], 1, -1)
        )
        if (counts != 2).any() or balance.any():
            raise ModelError(
                "Use a closed, consistently oriented mesh; repair it in the slicer first."
            )
        if self.volume <= 1e-9:
            raise ModelError("The model has inverted normals or no positive solid volume.")
        return self

    def transformed(self, matrix):
        matrix = np.asarray(matrix, dtype=float)
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise ModelError("Invalid model transformation.")
        points = (np.c_[self.points, np.ones(len(self.points))] @ matrix.T)[:, :3]
        triangles = self.triangles
        if np.linalg.det(matrix[:3, :3]) < 0:
            triangles = tuple((a, c, b) for a, b, c in triangles)
        return Mesh(tuple(map(tuple, points.tolist())), triangles).validated()

    def to_json(self):
        return {
            "vertices": self.vertices,
            "triangles": self.triangles,
            "fingerprint": self.fingerprint,
        }


def read_stl(data: bytes) -> Mesh:
    if len(data) > MAX_STL_BYTES:
        raise ModelError("The STL is too large; simplify it to fewer than 200,000 triangles.")
    triangles = []
    if len(data) >= 84 and 84 + struct.unpack_from("<I", data, 80)[0] * 50 == len(data):
        count = struct.unpack_from("<I", data, 80)[0]
        if count > MAX_TRIANGLES:
            raise ModelError("The STL exceeds the 200,000 triangle limit.")
        for index in range(count):
            values = struct.unpack_from("<12fH", data, 84 + index * 50)
            triangles.append([values[3:6], values[6:9], values[9:12]])
    else:
        try:
            vertices = []
            for line in data.decode("ascii").splitlines():
                words = line.split()
                if words and words[0].lower() == "vertex":
                    if len(words) != 4:
                        raise ModelError("Malformed ASCII STL vertex.")
                    vertices.append(tuple(map(float, words[1:])))
                    if len(vertices) > MAX_TRIANGLES * 3:
                        raise ModelError("The STL exceeds the 200,000 triangle limit.")
            if len(vertices) % 3:
                raise ModelError("Incomplete ASCII STL triangle.")
            triangles = [vertices[i : i + 3] for i in range(0, len(vertices), 3)]
        except (UnicodeDecodeError, ValueError) as exc:
            raise ModelError("Use a binary or ASCII STL with valid triangle coordinates.") from exc
    points, indices, lookup = [], [], {}
    for triangle in triangles:
        face = []
        for point in triangle:
            key = tuple(float(v) for v in point)
            if key not in lookup:
                lookup[key] = len(points)
                points.append(key)
            face.append(lookup[key])
        indices.append(tuple(face))
    mesh = Mesh(tuple(points), tuple(indices))
    # STL has no orientation convention enforced by its container. Reverse a
    # globally inverted shell, but never fill holes or alter the vertex positions.
    if mesh.triangles and mesh.volume < 0:
        mesh = Mesh(mesh.vertices, tuple((a, c, b) for a, b, c in mesh.triangles))
    return mesh.validated()


def write_stl(mesh: Mesh) -> bytes:
    result = bytearray(b"PrintMark 3D; millimetres".ljust(80, b"\0"))
    result.extend(struct.pack("<I", len(mesh.triangles)))
    for normal, triangle in zip(mesh.normals, mesh.points[mesh.faces], strict=True):
        result.extend(struct.pack("<12fH", *normal, *triangle.reshape(-1), 0))
    return bytes(result)


@dataclass(frozen=True)
class Stamp:
    mesh_hash: str
    face: int
    anchor: tuple[float, float, float]
    text: str = "(PLA)"
    height: float = 6
    depth: float = 0.4
    angle: float = 0
    offset_u: float = 0
    offset_v: float = 0
    operation: str = "recess"
    text_mode: str | None = None
    material: str = ""
    material_confirmed: bool = False

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) - set(cls.__dataclass_fields__):
            raise ModelError("Unknown stamp fields or incompatible stamp format.")
        if "text" not in data:
            raise ModelError("The stamp definition requires explicit text.")
        try:
            stamp = cls(**data)
        except TypeError as exc:
            raise ModelError("The stamp definition is incomplete.") from exc
        stamp.validate()
        return stamp

    def validate(self):
        if type(self.face) is not int or self.face < 0:
            raise ModelError("Choose a model face before placing the stamp.")
        if self.operation not in {"recess", "raise"}:
            raise ModelError("Choose recessed or raised text.")
        if not isinstance(self.text, str) or not isinstance(self.mesh_hash, str):
            raise ModelError("Stamp text and model identity must be strings.")
        if self.text_mode not in (None, "custom", "linked"):
            raise ModelError("Choose custom or material-linked text.")
        if not isinstance(self.material, str) or type(self.material_confirmed) is not bool:
            raise ModelError("The material confirmation is invalid.")
        if self.text_mode == "linked" and (
            not self.material_confirmed
            or not self.material.strip()
            or self.text != f"({self.material})"
        ):
            raise ModelError("Confirm the assigned filament to use material-linked text.")
        for name, low, high in [
            ("height", 0.1, 100),
            ("depth", 0.05, 10),
            ("angle", -360, 360),
            ("offset_u", -10000, 10000),
            ("offset_v", -10000, 10000),
        ]:
            value = getattr(self, name)
            if (
                type(value) not in (float, int)
                or not math.isfinite(value)
                or not low <= value <= high
            ):
                raise ModelError(f"{name} must be a finite number from {low} to {high}.")
        if not isinstance(self.anchor, (list, tuple)) or len(self.anchor) != 3:
            raise ModelError("Choose a point on the model surface.")
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in self.anchor):
            raise ModelError("The surface point must have finite coordinates.")

    def to_json(self):
        data = asdict(self) | {"anchor": list(self.anchor)}
        if self.text_mode is None:
            for key in ("text_mode", "material", "material_confirmed"):
                del data[key]
        return data


def surface_frame(mesh, stamp, normal=None):
    normal = mesh.normals[stamp.face] if normal is None else unit(normal)
    up = np.array([0.0, 0.0, 1.0]) if abs(normal[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = unit(np.cross(up, normal))
    v = np.cross(normal, u)
    angle = math.radians(stamp.angle)
    u, v = u * math.cos(angle) + v * math.sin(angle), -u * math.sin(angle) + v * math.cos(angle)
    origin = np.asarray(stamp.anchor) + stamp.offset_u * u + stamp.offset_v * v
    return origin, u, v, normal


def smoothed_normal(mesh, face, anchor, radius):
    """Area-weighted normal of nearby triangles facing the same way as the picked one."""
    triangles = mesh.points[mesh.faces]
    areas = np.linalg.norm(
        np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1
    )
    near = (np.linalg.norm(triangles.mean(axis=1) - anchor, axis=1) <= radius) & (
        mesh.normals @ mesh.normals[face] > 0.5
    )
    near[face] = True
    return unit((mesh.normals[near] * areas[near, None]).sum(axis=0))


def extrude(shape, lower, upper, origin, u, v, normal):
    points, triangles, lookup = [], [], {}

    def vertex(x, y, z):
        key = (float(x), float(y), float(z))
        if key not in lookup:
            lookup[key] = len(points)
            points.append(tuple((origin + x * u + y * v + z * normal).tolist()))
        return lookup[key]

    for poly in polygons(shape):
        poly = orient(poly, sign=1)
        for triangle in constrained_delaunay_triangles(poly).geoms:
            coords = list(orient(triangle, sign=1).exterior.coords)[:3]
            low = [vertex(x, y, lower) for x, y in coords]
            high = [vertex(x, y, upper) for x, y in coords]
            triangles.extend([(low[0], low[2], low[1]), tuple(high)])
        for ring in (poly.exterior, *poly.interiors):
            for a, b in zip(list(ring.coords)[:-1], list(ring.coords)[1:], strict=True):
                al, bl = vertex(*a, lower), vertex(*b, lower)
                ah, bh = vertex(*a, upper), vertex(*b, upper)
                triangles.extend([(al, bl, bh), (al, bh, ah)])
    return Mesh(tuple(points), tuple(triangles)).validated()


def ray_thickness(mesh, origins, normal):
    """Sample inward surface rays; this is a warning estimate, not a solid proof."""
    triangles = mesh.points[mesh.faces]
    edge1 = triangles[:, 1] - triangles[:, 0]
    edge2 = triangles[:, 2] - triangles[:, 0]
    direction = -normal
    h = np.cross(direction, edge2)
    determinant = np.einsum("ij,ij->i", edge1, h)
    usable = np.abs(determinant) > 1e-10
    inverse = np.zeros(len(determinant))
    inverse[usable] = 1 / determinant[usable]
    hits = []
    for origin in origins:
        relative = origin - triangles[:, 0]
        u = inverse * np.einsum("ij,ij->i", relative, h)
        q = np.cross(relative, edge1)
        v = inverse * (q @ direction)
        distance = inverse * np.einsum("ij,ij->i", edge2, q)
        valid = usable & (u >= -1e-8) & (v >= -1e-8) & (u + v <= 1 + 1e-8) & (distance > 0.005)
        if valid.any():
            hits.append(float(distance[valid].min()))
        else:
            return None
    return hits or None


def subdivide(points, faces):
    """Uniform midpoint subdivision. Shared edges split identically, so the
    refined triangulation stays conforming without T-junctions."""
    midpoints, extra = {}, []

    def midpoint(a, b):
        key = (min(a, b), max(a, b))
        if key not in midpoints:
            midpoints[key] = len(points) + len(extra)
            extra.append((points[a] + points[b]) / 2)
        return midpoints[key]

    refined = []
    for a, b, c in faces.tolist():
        ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
        refined.extend([(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)])
    return np.vstack([points, extra]), np.asarray(refined, dtype=int)


def surface_triangulation(shape, max_edge):
    """Conforming 2D triangulation of the glyphs with edges no longer than ``max_edge``."""
    points, lookup, triangles = [], {}, []

    def vertex(point):
        key = (float(point[0]), float(point[1]))
        if key not in lookup:
            lookup[key] = len(points)
            points.append(key)
        return lookup[key]

    for poly in polygons(shape):
        poly = orient(segmentize(orient(poly, sign=1), max_edge), sign=1)
        for triangle in constrained_delaunay_triangles(poly).geoms:
            coords = list(orient(triangle, sign=1).exterior.coords)[:3]
            triangles.append(tuple(vertex(point) for point in coords))
    points = np.asarray(points, dtype=float)
    faces = np.asarray(triangles, dtype=int)
    for _ in range(MAX_REFINEMENT):
        corners = points[faces]
        if np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2).max() <= max_edge:
            break
        if len(faces) * 4 > MAX_STAMP_TRIANGLES:
            raise ModelError("The text is too large to follow this surface. Reduce its size.")
        points, faces = subdivide(points, faces)
    return points, faces


def boundary_edges(faces):
    """Directed boundary edges (interior on the left) of a counter-clockwise triangulation."""
    directed = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    _, inverse, counts = np.unique(
        np.sort(directed, axis=1), axis=0, return_inverse=True, return_counts=True
    )
    return directed[counts[inverse.ravel()] == 1]


def project_points(solid, starts, direction, length):
    """First entry hit of each segment from ``starts`` along ``-direction``.

    Returns surface points and normals; rays that miss, or first reach a surface
    from inside the solid, are reported as missing.
    """
    hits = np.full((len(starts), 3), np.nan)
    normals = np.full((len(starts), 3), np.nan)
    for index, start in enumerate(starts):
        end = start - direction * length
        found = solid.ray_cast(tuple(start.tolist()), tuple(end.tolist()))
        if found and np.dot(found[0].normal, direction) > 0:
            hits[index] = found[0].position
            normals[index] = found[0].normal
    return hits, normals / np.linalg.norm(normals, axis=1)[:, None]


def drape(shape, origin, u, v, normal, mesh, max_edge, anchor):
    """Project a triangulated stamp onto the surface along ``-normal``."""
    flat, faces = surface_triangulation(shape, max_edge)
    radius = float(np.linalg.norm(flat, axis=1).max()) + EDGE_MARGIN
    clearance = radius * 1.5 + 1
    base = origin + flat[:, :1] * u + flat[:, 1:] * v
    hits, normals = project_points(mesh.solid, base + clearance * normal, normal, 2 * clearance)
    if np.isnan(hits).any():
        raise ModelError(
            "Part of the stamp is off the surface or over an opening. Move it or reduce its size."
        )
    selected = mesh.solid
    if len(mesh.shells) > 1:
        start = anchor + normal * SURFACE_TOLERANCE
        end = anchor - normal * SURFACE_TOLERANCE
        selected = next(
            (shell for shell in mesh.shells if shell.ray_cast(tuple(start), tuple(end))),
            None,
        )
        if selected is None:
            raise ModelError("Could not identify the selected surface patch.")
        same_patch, _ = project_points(selected, base + clearance * normal, normal, 2 * clearance)
        if not np.allclose(hits, same_patch, rtol=0, atol=SURFACE_TOLERANCE):
            raise ModelError("A disconnected surface lies in front of the selected patch.")
    cosine = normals @ normal
    limiting = int(np.argmin(cosine))
    slope = float(np.degrees(np.arccos(np.clip(cosine[limiting], -1, 1))))
    if slope > MAX_SLOPE:
        raise ModelError(
            f"The surface turns {slope:.0f}° under the stamp (limit {MAX_SLOPE}°); "
            "it would wrap round an edge. Move it, rotate it or reduce its size."
        )
    heights = (hits - origin) @ normal
    edges = np.unique(
        np.sort(np.r_[faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]], axis=1), axis=0
    )
    run = np.linalg.norm(flat[edges[:, 0]] - flat[edges[:, 1]], axis=1)
    rise = np.abs(heights[edges[:, 0]] - heights[edges[:, 1]])
    if (rise > run * math.tan(math.radians(MAX_SLOPE)) * 1.5 + 0.01).any():
        raise ModelError(
            "The stamp crosses a step, hole or edge in the surface. Move it or reduce its size."
        )
    # Chordal error: compare the surface under each triangle centre with the
    # planar interpolation between its projected corners.
    centres = flat[faces].mean(axis=1)
    middle_rays = origin + centres[:, :1] * u + centres[:, 1:] * v + clearance * normal
    middle, _ = project_points(
        mesh.solid,
        middle_rays,
        normal,
        2 * clearance,
    )
    if np.isnan(middle).any():
        raise ModelError(
            "Part of the stamp is off the surface or over an opening. Move it or reduce its size."
        )
    if selected is not mesh.solid:
        same_patch, _ = project_points(selected, middle_rays, normal, 2 * clearance)
        if not np.allclose(middle, same_patch, rtol=0, atol=SURFACE_TOLERANCE):
            raise ModelError("A disconnected surface lies in front of the selected patch.")
    sag = float(np.abs((middle - origin) @ normal - heights[faces].mean(axis=1)).max())
    # A ring of rays around the glyphs finds nearby edges, holes and steps that
    # the text itself avoids, matching the planar edge-clearance warning.
    ring = np.asarray(
        [
            point
            for poly in polygons(segmentize(shape.buffer(EDGE_MARGIN), 1.0))
            for boundary in (poly.exterior, *poly.interiors)
            for point in boundary.coords
        ]
    )
    around, _ = project_points(
        selected,
        origin + ring[:, :1] * u + ring[:, 1:] * v + clearance * normal,
        normal,
        2 * clearance,
    )
    near_edge = bool(np.isnan(around).any())
    if not near_edge:
        for start in range(0, len(ring), 64):
            chunk = ring[start : start + 64]
            distance = np.linalg.norm(chunk[:, None] - flat[None], axis=2)
            nearest = distance.argmin(axis=1)
            gap = distance[np.arange(len(chunk)), nearest]
            step = np.abs((around[start : start + 64] - origin) @ normal - heights[nearest])
            if (step > gap * math.tan(math.radians(MAX_SLOPE)) * 1.5 + 0.01).any():
                near_edge = True
                break
    # Offsets are measured along the projection; dividing by the cosine keeps
    # the depth perpendicular to the local surface roughly constant.
    scale = 1 / np.maximum(cosine, math.cos(math.radians(MAX_SLOPE)))
    return flat, faces, heights, scale, hits, sag, slope, hits[limiting], near_edge


def draped_prism(flat, faces, edges, heights, scale, lower, upper, origin, u, v, normal):
    base = origin + flat[:, :1] * u + flat[:, 1:] * v + heights[:, None] * normal
    low = base + (lower * scale)[:, None] * normal
    high = base + (upper * scale)[:, None] * normal
    count = len(flat)
    triangles = [(a, b, c) for a, b, c in (faces + count).tolist()]
    triangles += [(a, c, b) for a, b, c in faces.tolist()]
    for a, b in edges.tolist():
        triangles.extend([(a, b, b + count), (a, b + count, a + count)])
    return Mesh(tuple(map(tuple, np.vstack([low, high]).tolist())), tuple(triangles)).validated()


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    value: float
    units: str
    location: tuple[float, float, float] | None = None


@dataclass(frozen=True)
class CompiledStamp:
    mesh: Mesh
    result: Mesh
    marked_faces: tuple[int, ...]
    warnings: tuple[str, ...]
    thickness: float | None
    surface: str = "planar"
    max_slope: float = 0.0
    findings: tuple[Finding, ...] = ()
    frame: tuple[tuple[float, float, float], ...] = ()


def placement_frame(mesh, stamp):
    stamp.validate()
    if stamp.mesh_hash != mesh.fingerprint:
        raise ModelError("The model changed after placement. Select the surface again.")
    if stamp.face >= len(mesh.triangles):
        raise ModelError("The selected model face no longer exists.")
    origin, u, v, normal = surface_frame(mesh, stamp)
    selected = mesh.points[mesh.faces[stamp.face]]
    anchor = np.asarray(stamp.anchor)
    if abs(np.dot(anchor - selected[0], normal)) > SURFACE_TOLERANCE:
        raise ModelError("The placement point is no longer on the selected face.")
    selected2d = Polygon([(np.dot(p - anchor, u), np.dot(p - anchor, v)) for p in selected])
    if not selected2d.buffer(SURFACE_TOLERANCE).covers(Point(0, 0)):
        raise ModelError("The placement point is outside the selected triangle.")
    return origin, u, v, normal, anchor


def stamp_polygons(stamp):
    try:
        return text_polygons(stamp.text, stamp.height, mirrored=False, cutout=False)
    except SafeSkip as exc:
        raise ModelError(str(exc)) from exc


def compile_stamp(mesh: Mesh, stamp: Stamp, *, timings=None) -> CompiledStamp:
    started = perf_counter() if timings is not None else None
    origin, u, v, normal, anchor = placement_frame(mesh, stamp)
    shape = stamp_polygons(stamp)
    triangles = mesh.points[mesh.faces]
    same_plane = (mesh.normals @ normal > 0.999999) & (
        np.max(np.abs((triangles - origin) @ normal), axis=1) < SURFACE_TOLERANCE
    )
    surface = union_all(
        [
            Polygon([(np.dot(p - origin, u), np.dot(p - origin, v)) for p in triangle])
            for triangle in triangles[same_plane]
        ]
    )
    if timings is not None:
        now = perf_counter()
        timings["frame_and_surface_ms"] = (now - started) * 1000
        started = now
    penetration = stamp.depth if stamp.operation == "recess" else OVERLAP
    warnings = []
    findings = []
    if stamp.height < 4:
        findings.append(Finding("small_text", "warning", stamp.height, "mm"))
        warnings.append("Text is below the recommended 4 mm height; small strokes may not print.")
    if surface.buffer(1e-6).covers(shape.envelope):
        kind, slope = "planar", 0.0
        samples = []
        for poly in polygons(shape):
            point = poly.representative_point()
            samples.append(origin + point.x * u + point.y * v)
            coords = list(poly.exterior.coords)
            for x, y in coords[:: max(1, len(coords) // 8)]:
                samples.append(origin + x * u + y * v)
        edge_distance = shape.envelope.distance(surface.boundary)
        if edge_distance < EDGE_MARGIN:
            findings.append(Finding("edge_clearance", "warning", edge_distance, "mm"))
            warnings.append("The stamp is within 2 mm of a face edge or hole.")
        lower, upper = (
            (-stamp.depth, OVERLAP) if stamp.operation == "recess" else (-OVERLAP, stamp.depth)
        )
        cutter = extrude(shape, lower, upper, origin, u, v, normal)
        inside = extrude(shape, -penetration, -0.0001, origin, u, v, normal)
        sample_depths = np.full(len(samples), penetration)
    else:
        kind = "curved"
        radius = max(1.0, float(np.ptp(np.asarray(shape.envelope.exterior.coords), axis=0).max()))
        normal = smoothed_normal(mesh, stamp.face, anchor, radius / 2)
        origin, u, v, normal = surface_frame(mesh, stamp, normal)
        max_edge = min(MAX_CURVED_EDGE, max(MIN_CURVED_EDGE, stamp.height / 12))
        flat, faces, heights, scale, hits, sag, slope, steepest, near_edge = drape(
            shape, origin, u, v, normal, mesh, max_edge, anchor
        )
        clearance = OVERLAP + sag
        lower, upper = (
            (-stamp.depth, clearance) if stamp.operation == "recess" else (-clearance, stamp.depth)
        )
        edges = boundary_edges(faces)
        cutter = draped_prism(
            flat, faces, edges, heights, scale, lower, upper, origin, u, v, normal
        )
        # Below the chordal error band, the buried part of the stamp must be solid.
        buried = -lower if stamp.operation == "recess" else clearance
        inside = draped_prism(
            flat,
            faces,
            edges,
            heights,
            scale,
            -buried,
            -min(sag + 0.0001, buried / 2),
            origin,
            u,
            v,
            normal,
        )
        boundary = np.unique(edges[:, 0])
        indices = np.r_[
            boundary[:: max(1, len(boundary) // 48)],
            faces[:: max(1, len(faces) // 16), 0],
        ]
        samples = hits[indices]
        sample_depths = buried * scale[indices]
        findings.append(
            Finding(
                "surface_slope",
                "warning" if slope > WARN_SLOPE else "info",
                slope,
                "degrees",
                tuple(map(float, steepest)),
            )
        )
        if near_edge:
            findings.append(Finding("edge_clearance", "warning", EDGE_MARGIN, "mm"))
            warnings.append("The stamp is within 2 mm of an edge, step or hole.")
        if slope > WARN_SLOPE:
            warnings.append(
                f"The surface turns {slope:.0f}° under the stamp; text there is stretched "
                f"by up to {100 / math.cos(math.radians(slope)) - 100:.0f}%."
            )
    thicknesses = ray_thickness(mesh, samples, normal)
    remaining = np.asarray(thicknesses) - sample_depths if thicknesses is not None else None
    if remaining is None or remaining.min() <= 0.005:
        raise ModelError(
            "The stamp would cut through the sampled wall. Reduce its depth or choose another face."
        )
    limiting_sample = int(np.argmin(remaining))
    remaining_mm = float(remaining[limiting_sample])
    if stamp.operation == "recess" and remaining_mm < THINNEST_WALL - 1e-6:
        raise ModelError(
            f"Only {remaining_mm:.2f} mm of wall would remain behind the letters, too thin to "
            "print: they would go right through. Reduce the depth or choose a thicker place."
        )
    findings.append(
        Finding(
            "remaining_wall",
            "warning" if remaining_mm < 1 else "info",
            remaining_mm,
            "mm",
            tuple(map(float, samples[limiting_sample])),
        )
    )
    if stamp.operation == "recess" and remaining_mm < THIN_WALL:
        warnings.append(
            f"Only {remaining_mm:.2f} mm of wall remains behind the letters. On a side wall that "
            "is thinner than a printed line; check the slicer preview for holes."
        )
    elif remaining_mm < 1:
        warnings.append("Less than 1 mm of wall remains at a sampled point.")
    if timings is not None:
        now = perf_counter()
        timings["projection_and_sampling_ms"] = (now - started) * 1000
        started = now
    escaped = inside.solid - mesh.solid
    if escaped.status() != Error.NoError:
        raise ModelError("The geometry kernel could not check the stamp's solid coverage.")
    if escaped.volume() > max(1e-7, inside.volume * 1e-7):
        raise ModelError("The stamp reaches a cavity or passes through the wall. Reduce its depth.")
    if timings is not None:
        now = perf_counter()
        timings["containment_ms"] = (now - started) * 1000
        started = now
    tool = cutter.solid.as_original()
    result = mesh.solid - tool if stamp.operation == "recess" else mesh.solid + tool
    # Triangles whose provenance is the cutter are exactly the changed geometry,
    # on flat and curved surfaces alike.
    if timings is not None:
        result.status()  # Force the lazy Boolean before measuring mesh extraction.
        now = perf_counter()
        timings["boolean_ms"] = (now - started) * 1000
        started = now
    output = result.to_mesh64()
    marked = mesh_from_solid(result, output=output)
    changed = []
    for run, run_id in enumerate(output.run_original_id):
        if run_id == tool.original_id():
            start, stop = output.run_index[run] // 3, output.run_index[run + 1] // 3
            changed.extend(range(int(start), int(stop)))
    if timings is not None:
        timings["conversion_ms"] = (perf_counter() - started) * 1000
    return CompiledStamp(
        cutter,
        marked,
        tuple(changed),
        tuple(warnings),
        min(thicknesses),
        kind,
        round(slope, 1),
        tuple(findings),
        tuple(tuple(map(float, vector)) for vector in (origin, u, v, normal)),
    )


def fit_height(
    mesh: Mesh, stamp: Stamp, maximum: float = 12, minimum: float = 1, *, validate=None
) -> float:
    """Suggest a validated tenth-millimetre height with bounded candidate checks."""
    if not 0.1 <= minimum < maximum <= 100:
        raise ModelError("Choose a text size range from 0.1 to 100 mm.")
    placement_frame(mesh, stamp)
    low, high = math.ceil(minimum * 10), math.floor(maximum * 10)
    if low > high:
        raise ModelError("The size range contains no tenth-millimetre height.")
    smallest = stamp_polygons(replace(stamp, height=low / 10))
    left, bottom, right, top = smallest.bounds
    if max(right - left, top - bottom) > np.linalg.norm(np.ptp(mesh.points, axis=0)):
        raise ModelError("No text size fits within the model bounds. Shorten the text.")
    if validate is None:

        def validate(candidate):
            return compile_stamp(mesh, candidate)

    checks = {}
    budget = 24

    def check(ticks):
        if ticks in checks:
            return checks[ticks]
        if len(checks) >= budget:
            return None
        try:
            result = validate(replace(stamp, height=ticks / 10))
        except ModelError:
            result = None
        checks[ticks] = result
        return result

    def preferred(result):
        return (
            result is not None
            and result.max_slope <= FIT_SLOPE
            and all(item.code != "edge_clearance" for item in result.findings)
        )

    maximum_result = check(high)
    if preferred(maximum_result):
        return high / 10
    current = min(high, max(low, round(stamp.height * 10)))
    current_result = check(current)
    if preferred(current_result):
        return current / 10
    if current_result is not None and current > low:
        slope = current_result.max_slope
        shrink = (
            math.sin(math.radians(FIT_SLOPE)) / math.sin(math.radians(slope))
            if slope > FIT_SLOPE
            else 0.8
        )
        candidate = max(low, min(current - 1, math.floor(current * shrink)))
        if preferred(check(candidate)):
            return candidate / 10
    stride = max(1, math.ceil((high - low) / 14))
    fallback = high if maximum_result is not None else None
    for ticks in [*range(high, low, -stride), low]:
        result = check(ticks)
        if fallback is None and result is not None:
            fallback = ticks
        if preferred(result):
            return ticks / 10
    if fallback is not None:
        return fallback / 10
    raise ModelError("No text size fits in the sampled range. Move the stamp or shorten the text.")


def mesh_from_solid(solid, *, output=None):
    if solid.status() != Error.NoError:
        raise ModelError("The geometry kernel could not construct the marked solid.")
    if output is None:
        output = solid.to_mesh64()
    points, faces, lookup, remap = [], [], {}, []
    for point in output.vert_properties[:, :3]:
        key = tuple(map(float, point))
        if key not in lookup:
            lookup[key] = len(points)
            points.append(key)
        remap.append(lookup[key])
    for face in output.tri_verts:
        faces.append(tuple(remap[int(index)] for index in face))
    return Mesh(tuple(points), tuple(faces)).validated()
