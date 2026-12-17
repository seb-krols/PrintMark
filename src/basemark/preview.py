"""Dependency-free SVG diagnostics, with the same underside view as the popup."""

from __future__ import annotations

from html import escape

from .footprint import polygons


def svg_preview(
    footprint, surface, placements, *, program=None, output=None, layer=None, original=False
) -> str:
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

    if layer is None:
        content = path(surface, "#eaf0e8", "none")
        content += "".join(path(p.geometry, "#137d6b", "none") for p in placements)
        description = ""
    else:
        lines = []
        for (x1, y1), (x2, y2), retained in layer_toolpaths(
            program, output, layer, original=original
        ):
            style = 'stroke="#2b6258"' if retained else 'stroke="#8c392d" stroke-dasharray=".3 .2"'
            lines.append(
                f'<line x1="{-x1:.4f}" y1="{-y1:.4f}" x2="{-x2:.4f}" y2="{-y2:.4f}" '
                f'{style} stroke-width=".1"/>'
            )
        content = "".join(lines)
        mode = "original control" if original else "edited"
        description = (
            f"<desc>Toolpath diagnostic, {mode}, layer {layer + 1}. "
            "Solid lines show retained extrusion. Dashed lines show omitted extrusion. "
            "The outline shows the original part bounds.</desc>"
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="760"
 viewBox="{-right - pad} {-top - pad} {width + 2 * pad} {height + 2 * pad}">
<title>BaseMark — {escape(placements[0].text)} — seen from below</title>
<rect x="{-right - pad}" y="{-top - pad}" width="{width + 2 * pad}" height="{height + 2 * pad}"
 fill="#f5f3ee"/>
{path(footprint, "#d9dfda", "#8d9a92")}
{description}
{content}
</svg>'''


def layer_toolpaths(program, output, layer, *, original=False):
    edits = {} if original or output is None else output.edited_paths
    for move in program.moves:
        if move.layer == layer and move.part:
            if move.index in edits:
                yield from edits[move.index]
            else:
                yield move.start[:2], move.end[:2], True
