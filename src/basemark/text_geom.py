from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from shapely import affinity, union_all
from shapely.geometry import Polygon

from .config import validate_label
from .errors import SafeSkip

FONT_PATH = Path(__file__).parent / "assets" / "Lato-Bold.ttf"
# Neighbouring letters stay this far apart, so a wall line (~0.45 mm) fits around each
# one; the font's own spacing at 3 mm leaves as little as 0.04 mm.
LETTER_GAP_MM = 1.0
# An empty stroke narrower than this closes up: the first layer is squashed sideways by
# the nozzle's flat tip (~1 mm across). Lato Bold's stem is 0.186 x the cap height, so
# text under about 4.3 mm is thickened to this.
MIN_STROKE_MM = 0.8
STEM_RATIO = 0.186


class FlattenPen(BasePen):
    """Flatten TrueType/CFF outlines to a bounded geometric tolerance."""

    def __init__(self, glyph_set, tolerance=1.0):
        super().__init__(glyph_set)
        self.tolerance = tolerance
        self.contours = []
        self.points = []

    def _moveTo(self, point):
        self.points = [point]

    def _lineTo(self, point):
        self.points.append(point)

    def _curveToOne(self, p1, p2, p3):
        self._flatten([self._getCurrentPoint(), p1, p2, p3])

    def _qCurveToOne(self, p1, p2):
        self._flatten([self._getCurrentPoint(), p1, p2])

    def _flatten(self, points, depth=0):
        # Distance to the chord bounds the flatness of the Bezier control polygon.
        a, b = points[0], points[-1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = (dx * dx + dy * dy) ** 0.5
        distance = max(
            (
                abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / length
                if length
                else ((p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2) ** 0.5
            )
            for p in points[1:-1]
        )
        if distance <= self.tolerance or depth >= 16:
            self.points.append(b)
            return
        levels = [points]
        while len(levels[-1]) > 1:
            row = levels[-1]
            levels.append(
                [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(row, row[1:], strict=False)]
            )
        self._flatten([row[0] for row in levels], depth + 1)
        self._flatten([row[-1] for row in reversed(levels)], depth + 1)

    def _closePath(self):
        if len(self.points) >= 3:
            self.contours.append(self.points)
        self.points = []

    def _endPath(self):
        self._closePath()


@lru_cache(maxsize=128)
def text_polygons(text: str, height: float, mirrored: bool = True, *, cutout: bool = True):
    """Letter outlines, centred on the origin.

    cutout: shapes for the slicer hook, which empties letters into the squashed first
    layers: strokes thickened to MIN_STROKE_MM, letters spread apart, holes filled in.
    The 3D editor passes False for the font's own outlines, because there the slicer
    makes the walls and the islands inside A, B or 0 print like any other detail.
    """
    validate_label(text)
    with TTFont(FONT_PATH) as font:
        glyphs = font.getGlyphSet()
        cmap = font.getBestCmap()
        cap_height = font["OS/2"].sCapHeight
        scale = height / cap_height
        advance = 0.0
        letters = []
        swell = max(0.0, (MIN_STROKE_MM - STEM_RATIO * height) / 2) if cutout else 0.0
        gap = (LETTER_GAP_MM + 2 * swell) / scale if cutout else 0.0
        for char in text:
            name = cmap.get(ord(char))
            if name is None:
                raise SafeSkip(f"font does not contain {char!r}")
            pen = FlattenPen(glyphs, tolerance=0.008 / scale)
            glyphs[name].draw(pen)
            # Bundled Lato has non-overlapping nested contours. Even/odd fill
            # preserves the counters in A, B, P, 0, etc.
            glyph = Polygon()
            for contour in pen.contours:
                ring = Polygon(contour)
                if not ring.is_valid:
                    raise SafeSkip("font outline is invalid")
                glyph = glyph.symmetric_difference(ring)
            if not glyph.is_empty:
                placed = affinity.translate(glyph, xoff=advance)
                # Spread tight pairs (LA, AV) until each letter has room for its wall.
                for _ in range(8):
                    short = gap - placed.distance(letters[-1]) if letters else 0
                    if short <= gap * 1e-3:
                        break
                    advance += short
                    placed = affinity.translate(glyph, xoff=advance)
                letters.append(placed)
            advance += font["hmtx"][name][0]
    if not letters:
        raise SafeSkip("label contains no printable outlines")
    result = affinity.scale(union_all(letters), xfact=scale, yfact=scale, origin=(0, 0))
    if swell:
        result = result.buffer(swell, join_style="mitre", mitre_limit=2.0)
    if cutout:
        # Every letter is one full cutout. A hole in a letter (A, P, 0) would leave an island
        # of plastic, and the nozzle can only get to one by crossing the letter.
        parts = result.geoms if hasattr(result, "geoms") else [result]
        result = union_all([Polygon(part.exterior) for part in parts])
    if mirrored:
        result = affinity.scale(result, xfact=-1, yfact=1, origin=(0, 0))
    left, bottom, right, top = result.bounds
    return affinity.translate(result, xoff=-(left + right) / 2, yoff=-(bottom + top) / 2)
