"""Dependency-free SVG diagnostics, with the same underside view as the popup."""

from __future__ import annotations

from html import escape

from .footprint import polygons


def svg_preview(footprint, surface, placements) -> str:
    left, bottom, right, top = footprint.bounds
    width, height = right - left, top - bottom
    pad = max(width, height) * 0.06 + 2

    def path(geometry, fill, stroke, opacity=1):
        commands = []
        for poly in polygons(geometry):
            for ring in [poly.exterior, *poly.interiors]:
                coords = list(ring.coords)
                commands.append("M " + " L ".join(f"{-x:.4f},{-y:.4f}" for x, y in coords) + " Z")
        return (
            f'<path d="{" ".join(commands)}" fill="{fill}" fill-rule="evenodd" '
            f'stroke="{stroke}" stroke-width="0.08" opacity="{opacity}"/>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="760"
 viewBox="{-right - pad} {-top - pad} {width + 2 * pad} {height + 2 * pad}">
<title>BaseMark — {escape(placements[0].text)} — seen from below</title>
<rect x="{-right - pad}" y="{-top - pad}" width="{width + 2 * pad}" height="{height + 2 * pad}"
 fill="#f5f3ee"/>
{path(footprint, "#d9dfda", "#8d9a92")}
{path(surface, "#eaf0e8", "none")}
{"".join(path(p.geometry, "#137d6b", "none") for p in placements)}
</svg>'''


def svg_toolpaths(footprint, program, after, layer: int) -> str:
    """One layer's part lines as they will print, seen from below.

    after: the stamped program, or None for the unstamped control. The slicer's own lines
    stay visible underneath, dashed, so what a label took out shows between the new ones.
    """
    left, bottom, right, top = footprint.bounds
    width, height = right - left, top - bottom
    pad = max(width, height) * 0.06 + 2

    def lines(moves, style):
        return "".join(
            f'<line x1="{-m.start[0]:.4f}" y1="{-m.start[1]:.4f}" '
            f'x2="{-m.end[0]:.4f}" y2="{-m.end[1]:.4f}" {style}/>'
            for m in moves
            if m.layer == layer and m.part
        )

    before = 'stroke="#8c392d" stroke-dasharray=".3 .2" stroke-width=".1"'
    printed = 'stroke="#2b6258" stroke-width=".15"'
    if after is None:
        kind, content = "original control", lines(program.moves, printed)
    else:
        kind, content = "stamped", lines(program.moves, before) + lines(after.moves, printed)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="760"
 viewBox="{-right - pad} {-top - pad} {width + 2 * pad} {height + 2 * pad}">
<title>BaseMark — toolpaths, {kind}, layer {layer + 1} — seen from below</title>
<rect x="{-right - pad}" y="{-top - pad}" width="{width + 2 * pad}" height="{height + 2 * pad}"
 fill="#f5f3ee"/>
{content}
</svg>'''
