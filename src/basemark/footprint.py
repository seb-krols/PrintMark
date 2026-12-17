from __future__ import annotations

from dataclasses import dataclass

from shapely import buffer, union_all
from shapely.geometry import LineString, Polygon

from .errors import SafeSkip
from .gcode_parser import SOLID_TYPES, Program


def layer_footprint(program: Program, layer: int, *, solid_only: bool = False, features=None):
    moves = [
        m
        for m in program.moves
        if m.layer == layer
        and m.part
        and (not solid_only or m.feature in SOLID_TYPES)
        and (features is None or m.feature in features)
    ]
    if not moves:
        raise SafeSkip(f"no {'solid ' if solid_only else ''}part paths in layer {layer + 1}")
    paths = [LineString([m.start[:2], m.end[:2]]) for m in moves]
    # Vectorized GEOS work keeps large first layers practical. Do not fill holes or
    # use a convex hull: that could manufacture a false surface over empty space.
    result = union_all(buffer(paths, [m.width / 2 for m in moves], quad_segs=4))
    if result.is_empty or not result.is_valid:
        raise SafeSkip("could not reconstruct a valid deposited footprint")
    return result


def polygons(geometry):
    if geometry.geom_type == "Polygon":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from polygons(part)


def too_thin(layers: int) -> str:
    return (
        f"the part is too thin for a {layers}-layer stamp: it needs at least {layers + 2} "
        "layers (stamp, solid roof and one more), or the roof would show on top; "
        "use fewer layers or print it unlabelled"
    )


# Bounds the work on crowded plates; the largest parts are labelled first.
MAX_PARTS = 24


@dataclass(frozen=True)
class Surfaces:
    footprint: object  # deposited first layer, every part
    regions: list  # safe label region per part, largest part first
    parts: int  # separate first-layer islands on the plate
    problem: str = ""


def placement_surfaces(
    program: Program,
    layers: int,
    margin: float,
    *,
    all_parts: bool = True,
    allow_empty: bool = False,
) -> Surfaces:
    footprint = layer_footprint(program, 0)
    islands = sorted(polygons(footprint), key=lambda p: p.area, reverse=True)
    if not islands:
        raise SafeSkip("no first-layer island")

    def unavailable(message):
        if allow_empty:
            return Surfaces(footprint, [], len(islands), message)
        raise SafeSkip(message)

    if program.layers < layers + 2:
        return unavailable(too_thin(layers))
    # Require deposited solid material through the recess AND the roof. This also
    # avoids putting a two-layer stamp through a thin tab or into sparse infill.
    try:
        solid = [layer_footprint(program, layer, solid_only=True) for layer in range(layers + 1)]
    except SafeSkip as exc:
        return unavailable(str(exc))
    try:
        deposited = layer_footprint(program, layers + 1)
        outlines = [Polygon(part.exterior) for part in polygons(deposited)]
        sparse_samples = [
            LineString([move.start[:2], move.end[:2]]).interpolate(0.5, normalized=True)
            for move in program.moves
            if move.layer == layers + 1 and move.part and move.feature == "Internal infill"
        ]
        # Extend a closed outline only when there is affirmative sparse infill
        # evidence inside it. Pocket floors are excluded by the roof's top skin.
        above = union_all(
            [
                deposited,
                *(
                    outline
                    for outline in outlines
                    if any(outline.contains(sample) for sample in sparse_samples)
                ),
            ]
        )
        if any(
            move.part and move.layer == layers and move.feature == "Top solid infill"
            for move in program.moves
        ):
            exposed = layer_footprint(program, layers, features={"Top solid infill"})
            above = above.difference(exposed)
    except SafeSkip:
        above = None
    regions, thin = [], 0
    for island in islands[:MAX_PARTS] if all_parts else islands[:1]:
        safe = island.buffer(-margin)
        for layer in solid:
            safe = safe.intersection(layer)
        if safe.is_empty or safe.area < (1e-8 if allow_empty else 4):
            continue
        # A roof that is also the visible top skin would show the lettering on top.
        if above is None:
            thin += 1
            continue
        safe = safe.intersection(above)
        if safe.is_empty or safe.area < (1e-8 if allow_empty else 4):
            thin += 1
            continue
        regions.append(safe)
    if not regions:
        if thin:
            return unavailable(too_thin(layers))
        return unavailable(
            "no area is solid through the stamp depth and its roof (bottom too small, narrow "
            "or sparse); try fewer layers or a smaller edge margin, or print it unlabelled"
        )
    return Surfaces(footprint, regions, len(islands))
