"""Slicer-independent planar stamps. Coordinates and depths are millimetres."""

from __future__ import annotations

import hashlib
import json
import math
import struct
from dataclasses import asdict, dataclass
from functools import cached_property

import numpy as np
from manifold3d import Error, Manifold, Mesh64
from shapely import constrained_delaunay_triangles, contains_xy, union_all
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient

from .errors import SafeSkip
from .footprint import polygons
from .text_geom import text_polygons

MAX_TRIANGLES = 200_000
SURFACE_TOLERANCE = 0.002
OVERLAP = 0.02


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
        edges = {}
        for a, b, c in self.triangles:
            for start, end in ((a, b), (b, c), (c, a)):
                key = (min(start, end), max(start, end))
                count, direction = edges.get(key, (0, 0))
                edges[key] = (count + 1, direction + (1 if start < end else -1))
        if any(count != 2 or direction != 0 for count, direction in edges.values()):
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
    if len(data) > 100_000_000:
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

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) - set(cls.__dataclass_fields__):
            raise ModelError("Unknown stamp fields or incompatible stamp format.")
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
        return asdict(self)


def surface_frame(mesh, stamp):
    normal = mesh.normals[stamp.face]
    up = np.array([0.0, 0.0, 1.0]) if abs(normal[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = unit(np.cross(up, normal))
    v = np.cross(normal, u)
    angle = math.radians(stamp.angle)
    u, v = u * math.cos(angle) + v * math.sin(angle), -u * math.sin(angle) + v * math.cos(angle)
    origin = np.asarray(stamp.anchor) + stamp.offset_u * u + stamp.offset_v * v
    return origin, u, v, normal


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
    return min(hits) if hits else None


@dataclass(frozen=True)
class CompiledStamp:
    mesh: Mesh
    result: Mesh
    marked_faces: tuple[int, ...]
    warnings: tuple[str, ...]
    thickness: float | None


def compile_stamp(mesh: Mesh, stamp: Stamp) -> CompiledStamp:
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
    try:
        shape = text_polygons(stamp.text, stamp.height, mirrored=False)
    except SafeSkip as exc:
        raise ModelError(str(exc)) from exc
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
    if not surface.buffer(1e-6).covers(shape.envelope):
        raise ModelError(
            "The stamp crosses an edge, hole or curved surface. Move it or reduce its size."
        )
    samples = []
    for poly in polygons(shape):
        point = poly.representative_point()
        samples.append(origin + point.x * u + point.y * v)
        coords = list(poly.exterior.coords)
        for x, y in coords[:: max(1, len(coords) // 8)]:
            samples.append(origin + x * u + y * v)
    thickness = ray_thickness(mesh, samples, normal)
    penetration = stamp.depth if stamp.operation == "recess" else OVERLAP
    if thickness is None or penetration >= thickness - 0.005:
        raise ModelError(
            "The stamp would cut through the sampled wall. Reduce its depth or choose another face."
        )
    warnings = []
    if stamp.height < 4:
        warnings.append("Text is below the recommended 4 mm height; small strokes may not print.")
    if shape.envelope.distance(surface.boundary) < 2:
        warnings.append("The stamp is within 2 mm of a face edge or hole.")
    if thickness - penetration < 1:
        warnings.append("Less than 1 mm of wall remains at a sampled point.")
    lower, upper = (
        (-stamp.depth, OVERLAP) if stamp.operation == "recess" else (-OVERLAP, stamp.depth)
    )
    cutter = extrude(shape, lower, upper, origin, u, v, normal)
    inside = extrude(shape, -penetration, -0.0001, origin, u, v, normal)
    escaped = inside.solid - mesh.solid
    if escaped.status() != Error.NoError:
        raise ModelError("The geometry kernel could not check the stamp's solid coverage.")
    if escaped.volume() > max(1e-7, inside.volume * 1e-7):
        raise ModelError("The stamp reaches a cavity or passes through the wall. Reduce its depth.")
    result = mesh.solid - cutter.solid if stamp.operation == "recess" else mesh.solid + cutter.solid
    marked = mesh_from_solid(result)
    centers = marked.points[marked.faces].mean(axis=1) - origin
    depths = centers @ normal
    inside_glyph = contains_xy(shape.buffer(1e-6), centers @ u, centers @ v)
    changed = (
        inside_glyph
        & ((depths < -1e-5) if stamp.operation == "recess" else (depths > 1e-5))
        & (np.abs(depths) <= stamp.depth + 1e-5)
    )
    return CompiledStamp(
        cutter, marked, tuple(map(int, np.flatnonzero(changed))), tuple(warnings), thickness
    )


def mesh_from_solid(solid):
    if solid.status() != Error.NoError:
        raise ModelError("The geometry kernel could not construct the marked solid.")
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
