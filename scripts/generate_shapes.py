"""Generate original test STLs by extruding 2D outlines (development and lab checks).

Usage: python scripts/generate_shapes.py OUTPUT_DIR

Shapes exercise the cases the lab plan asks about: holes, a narrow tab, round parts,
a thin part that must be skipped and a tall part. They are synthetic and redistributable.
"""

from __future__ import annotations

import sys
from pathlib import Path

from shapely import constrained_delaunay_triangles
from shapely.geometry import Point, Polygon, box
from shapely.geometry.polygon import orient


def extrude(outline: Polygon, height: float) -> list[tuple]:
    outline = orient(outline, 1.0)
    facets = []
    for triangle in constrained_delaunay_triangles(outline).geoms:
        a, b, c = list(orient(triangle, 1.0).exterior.coords)[:3]
        facets.append(((*a, 0), (*c, 0), (*b, 0)))  # bottom faces down
        facets.append(((*a, height), (*b, height), (*c, height)))
    for ring in [outline.exterior, *outline.interiors]:
        coords = list(ring.coords)
        for (x1, y1), (x2, y2) in zip(coords, coords[1:], strict=False):
            facets.append(((x1, y1, 0), (x2, y2, 0), (x2, y2, height)))
            facets.append(((x1, y1, 0), (x2, y2, height), (x1, y1, height)))
    return facets


def write_stl(path: Path, facets: list[tuple]) -> None:
    lines = [f"solid {path.stem}"]
    for facet in facets:
        lines += ["facet normal 0 0 0", "outer loop"]
        lines += [f"vertex {x:.4f} {y:.4f} {z:.4f}" for x, y, z in facet]
        lines += ["endloop", "endfacet"]
    lines.append(f"endsolid {path.stem}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


SHAPES = {
    # Bracket with two bolt holes and a central slot.
    "holed-bracket": (
        box(0, 0, 70, 30)
        .difference(Point(8, 15).buffer(3.2, 32))
        .difference(Point(62, 15).buffer(3.2, 32))
        .difference(box(25, 12, 45, 18)),
        4.0,
    ),
    # 14 mm wide tab: horizontal text does not fit at full size, a quarter turn does.
    "narrow-tab": (box(0, 0, 14, 90), 3.0),
    "round-disc": (Point(0, 0).buffer(25, 64), 3.0),
    # Too small for any label at the minimum size: must skip, unchanged.
    "small-clip": (box(0, 0, 9, 9), 3.0),
    # Bottom solid layers but only 0.6 mm tall: no roof above a 2-layer stamp.
    "thin-plate": (box(0, 0, 60, 30), 0.6),
    "tall-block": (box(0, 0, 40, 25), 30.0),
}


def main(output: str) -> None:
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=True)
    for name, (outline, height) in SHAPES.items():
        write_stl(folder / f"{name}.stl", extrude(outline, height))
    print(f"Wrote {len(SHAPES)} STL files to {folder}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/shapes")
