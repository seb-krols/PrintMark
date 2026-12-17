from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from shapely import affinity, contains_xy, prepare
from shapely.geometry import Point, box
from shapely.ops import polylabel

from .errors import SafeSkip
from .footprint import polygons
from .text_geom import text_polygons

MIN_TEXT_HEIGHT_MM = 0.1  # Positive geometry bound, not a readability recommendation.


def interactive_placements(text, footprint, regions, settings):
    """Prefer recommendations, then offer a smaller/closer stamp for manager review."""
    placements = []
    inset = footprint.buffer(-settings.margin_mm)
    for region in regions:
        for surface, minimum in (
            (region.intersection(inset), settings.min_text_height_mm),
            (region, settings.min_text_height_mm),
            (region, MIN_TEXT_HEIGHT_MM),
        ):
            if surface.is_empty:
                continue
            try:
                placements.append(
                    auto_place(
                        text,
                        surface,
                        settings.text_height_mm,
                        min(minimum, settings.text_height_mm),
                    )
                )
                break
            except SafeSkip:
                pass
    return placements


def placement_warnings(placements, footprint, settings, *, extrusion_width=None):
    warnings = []
    if any(p.height < settings.min_text_height_mm - 1e-6 for p in placements):
        warnings.append(
            f"Text is below the recommended {settings.min_text_height_mm:g} mm; "
            "readability may suffer."
        )
    inset = footprint.buffer(-settings.margin_mm)
    if any(not p.fits(inset) for p in placements):
        warnings.append(
            f"Stamp is inside the recommended {settings.margin_mm:g} mm edge margin; "
            "edges or holes may print poorly."
        )
    if extrusion_width is not None and narrow_strokes(placements, extrusion_width):
        warnings.append("Some glyph strokes are narrower than one extrusion line.")
    return warnings


def narrow_strokes(placements, extrusion_width):
    return any(
        glyph.buffer(-extrusion_width / 2).is_empty
        for placement in placements
        for glyph in polygons(placement.geometry)
    )


@dataclass(frozen=True)
class Placement:
    text: str
    height: float
    x: float
    y: float
    angle: float = 0.0

    @cached_property
    def geometry(self):
        shape = text_polygons(self.text, self.height)
        shape = affinity.rotate(shape, self.angle, origin=(0, 0))
        return affinity.translate(shape, self.x, self.y)

    def fits(self, surface) -> bool:
        # The complete label rectangle must fit; do not weave letters around holes.
        return surface.covers(self.geometry.envelope)


def auto_place(text: str, surface, height: float, minimum: float) -> Placement:
    prepare(surface)
    regions = sorted(polygons(surface), key=lambda p: p.area, reverse=True)[:8]
    candidates = []
    for region in regions:
        pole = polylabel(region, tolerance=0.3)
        candidates.extend([pole, region.centroid, region.representative_point()])
        left, bottom, right, top = region.bounds
        for iy in range(1, 16):
            for ix in range(1, 24):
                x = left + (right - left) * ix / 24
                y = bottom + (top - bottom) * iy / 16
                if contains_xy(region, x, y):
                    candidates.append(Point(x, y))
    sizes = [height]
    while sizes[-1] > minimum + 1e-6:
        sizes.append(max(minimum, round(sizes[-1] - 0.5, 6)))
    for size in sizes:
        shape = text_polygons(text, size)
        # Prefer readable full-size text. Try a quarter turn before shrinking;
        # retain the familiar horizontal layout whenever it fits at this size.
        for angle in (0, 90):
            left, bottom, right, top = affinity.rotate(shape, angle, origin=(0, 0)).bounds
            fits = []
            for point in candidates:
                rect = box(left + point.x, bottom + point.y, right + point.x, top + point.y)
                if surface.covers(rect):
                    fits.append((rect.distance(surface.boundary), point))
            if fits:
                _, best = max(fits, key=lambda item: item[0])
                return Placement(text, size, best.x, best.y, angle)
    raise SafeSkip("label does not fit the largest island at the minimum text height")


def auto_place_all(text: str, regions, height: float, minimum: float) -> list[Placement]:
    """One label per part region; parts too small for the minimum size stay unlabelled."""
    placements = []
    for region in regions:
        try:
            placements.append(auto_place(text, region, height, minimum))
        except SafeSkip:
            continue
    if not placements:
        raise SafeSkip(
            f"the label does not fit on any part, even at {minimum:g} mm; the bottom is too "
            "small or narrow, or holes are in the way"
        )
    return placements


def placement_problem(placements, surface) -> str:
    """Empty when every label sits on the safe surface without touching another label."""
    if not placements:
        return "no stamps are placed"
    boxes = [p.geometry.envelope for p in placements]
    if not all(surface.covers(box) for box in boxes):
        return "placement is outside the solid surface or margin"
    for i, first in enumerate(boxes):
        if any(first.intersects(second) for second in boxes[i + 1 :]):
            return "two stamps overlap"
    return ""
