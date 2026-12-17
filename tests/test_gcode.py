from __future__ import annotations

import math
import random

import pytest
from conftest import coupon
from shapely.geometry import LineString, Point, box

from basemark.errors import SafeSkip
from basemark.footprint import layer_footprint, placement_surfaces
from basemark.gcode_parser import parse
from basemark.gcode_writer import rewrite
from basemark.placement import Placement, auto_place


def reparsed(output):
    # Duplicate-stamp protection is a service constraint, not an interpreter constraint.
    return parse(
        "\n".join(line for line in output.splitlines() if not line.startswith("; BASEMARK"))
    )


@pytest.mark.parametrize("absolute", [False, True])
@pytest.mark.parametrize("relative_xyz", [False, True])
def test_extrusion_conservation_and_coordinate_restore(absolute, relative_xyz):
    original = coupon(absolute=absolute, relative_xyz=relative_xyz)
    program = parse(original)
    label = box(30, 20, 40, 25).difference(box(33, 21, 37, 24))
    result = rewrite(program, label, 2, "A001")
    after = reparsed(result.text)
    assert sum(m.delta_e for m in program.moves) - sum(
        m.delta_e for m in after.moves
    ) == pytest.approx(result.removed_e, abs=1e-6)
    assert after.moves[-1].end == pytest.approx(program.moves[-1].end, abs=1e-6)
    if absolute:
        assert after.moves[-1].e_end == pytest.approx(program.moves[-1].e_end, abs=1e-7)
    assert [m.delta_e for m in after.moves if m.delta_e < 0] == pytest.approx(
        [m.delta_e for m in program.moves if m.delta_e < 0]
    )
    assert result.text.split(";LAYER_CHANGE")[3:] == original.split(";LAYER_CHANGE")[3:]
    assert result.text.endswith("; spiral_vase = 0\n")
    # E is filament length. Convert to volume before comparing with recess area.
    removed_volume = result.removed_e * math.pi * (1.75 / 2) ** 2
    assert removed_volume == pytest.approx(label.area * 2 * 0.2, rel=0.12)
    for move in after.moves:
        if move.part and move.layer < 2:
            midpoint = Point((move.start[0] + move.end[0]) / 2, (move.start[1] + move.end[1]) / 2)
            assert not label.buffer(-1e-5).contains(midpoint)


def test_purge_skirt_and_upper_layers_are_byte_identical(gcode):
    result = rewrite(parse(gcode), box(0, 0, 60, 25), 2, "001")
    for line in gcode.splitlines(keepends=True):
        if "untouched" in line:
            assert line in result.text
    assert result.text.split(";LAYER_CHANGE")[3:] == gcode.split(";LAYER_CHANGE")[3:]


def test_footprint_excludes_purge_skirt(gcode):
    footprint = layer_footprint(parse(gcode), 0)
    assert not footprint.covers(Point(1, 0))
    assert not footprint.covers(Point(7, 5))
    assert footprint.covers(Point(20, 20))


def test_crlf_preserved(gcode):
    source = gcode.replace("\n", "\r\n")
    result = rewrite(parse(source), box(30, 20, 40, 25), 2, "001")
    assert "\n" not in result.text.replace("\r\n", "")


@pytest.mark.parametrize(
    "command",
    [
        "G2 X40 Y30 I2 J0 E1",
        "G3 X40 Y30 R3 E1",
        "G20",
        "M200 D1.75",
        "G10",
        "M600",
        "G54",
        "T1",
        "G92 X0",
        "G1 XNaN E1",
        "G1 X20 X30 E1",
        "G1 X20 E1 Q2",
        "N20 G1 X20 E1*20",
        "G1 X20 E1e-3",
    ],
)
def test_unknown_motion_fails_closed(gcode, command):
    source = gcode.replace(";TYPE:Solid infill", f";TYPE:Solid infill\n{command}", 1)
    with pytest.raises(SafeSkip):
        parse(source)


def test_missing_e_mode_and_g90_invalidation(gcode):
    with pytest.raises(SafeSkip, match="E mode"):
        parse(gcode.replace("M83\n", ""))
    with pytest.raises(SafeSkip, match="E mode"):
        parse(gcode.replace("M83\n", "M83\nG90\n"))


def test_prusa_decimal_profile_checks_are_untouched(gcode):
    start = 'M862.3 P "MK3S"\nM862.1 P0.4\nM115 U3.14.0\n'
    source = start + gcode
    result = rewrite(parse(source), box(30, 20, 40, 25), 2, "001")
    assert start in result.text


def test_empty_g92_is_ambiguous(gcode):
    with pytest.raises(SafeSkip, match="G92"):
        parse(gcode.replace("G92 E0", "G92"))


def test_unknown_startup_macro_is_not_assumed_harmless(gcode):
    with pytest.raises(SafeSkip, match="setup command M98"):
        parse("M98 Pmystery.g\n" + gcode)


def test_absolute_requires_e_origin():
    with pytest.raises(SafeSkip, match="G92"):
        parse(coupon(absolute=True).replace("G92 E0\n", ""))


def test_sequential_and_vase_fail_closed(gcode):
    with pytest.raises(SafeSkip, match="non-increasing"):
        parse(gcode.replace(";Z:0.4", ";Z:0.2"))
    with pytest.raises(SafeSkip, match="non-planar"):
        parse(gcode.replace("X90.000000 Y10.000000 Z0.200000", "X90 Y10 Z0.3", 1))


def test_requires_roof_and_solid_bottom(gcode):
    with pytest.raises(SafeSkip, match="roof"):
        placement_surfaces(parse(coupon(layers=3)), 2, 2)
    sparse = gcode.replace(";TYPE:Solid infill", ";TYPE:Internal infill")
    with pytest.raises(SafeSkip, match="solid"):
        placement_surfaces(parse(sparse), 2, 2)


def test_wipe_extrusions_are_protected(gcode):
    marker = "G1 X90.000000 Y20.000000 Z0.200000"
    line = next(line for line in gcode.splitlines() if line.startswith(marker))
    source = gcode.replace(line, ";WIPE_START\n" + line + "\n;WIPE_END", 1)
    result = rewrite(parse(source), box(30, 20, 40, 25), 2, "001")
    assert line in result.text


@pytest.mark.parametrize("seed", range(10))
def test_random_rectangles_conserve_e(seed):
    rng = random.Random(seed)
    original = coupon(absolute=bool(seed % 2), relative_xyz=bool(seed % 3))
    program = parse(original)
    label = box(rng.uniform(15, 25), rng.uniform(12, 20), rng.uniform(50, 85), rng.uniform(25, 40))
    result = rewrite(program, label, 2, f"R{seed}")
    after = reparsed(result.text)
    assert sum(m.delta_e for m in program.moves) - sum(
        m.delta_e for m in after.moves
    ) == pytest.approx(result.removed_e, abs=1e-5)
    assert after.moves[-1].end == pytest.approx(program.moves[-1].end, abs=1e-6)


def test_actual_text_can_be_placed_and_stamped(gcode):
    program = parse(gcode)
    surface = placement_surfaces(program, 2, 2).regions[0]
    label = auto_place(">PLA< A001", surface, 6, 4)
    result = rewrite(program, label.geometry, 2, "A001")
    assert result.changed_moves > 10
    assert result.removed_e > 0


def test_memory_optimization_still_validates_entire_tail(gcode):
    limited = parse(gcode, retain_layers=3)
    assert max(move.layer for move in limited.moves) == 2
    assert limited.layers == 4
    with pytest.raises(SafeSkip, match="G2"):
        parse(gcode.replace("M84", "G2 X1 Y2 E1 I1 J0"), retain_layers=3)


def test_prusa_profile_commands_are_accepted(gcode):
    # Commands emitted by PrusaSlicer's bundled Prusa printer profiles.
    setup = "M555 X10 Y10 W80 H40\nM569 S1 X Y\nM907 E430\n"
    in_print = "M907 E538\nM572 S0.036\nM593 X T2 F49.4\nM142 S36\nM74 W12.5\nM77\n"
    source = setup + gcode.replace("M104 S0\n", in_print + "M104 S0\n")
    assert parse(source).layers == 4


def test_every_unknown_command_is_reported_in_one_check(gcode):
    source = "M1002 gcode_claim_action : 2\n" + gcode.replace(
        ";TYPE:Solid infill", ";TYPE:Solid infill\nM991 S0 P0", 1
    ).replace("M84", "M991 S0 P9\nM84")
    with pytest.raises(SafeSkip) as exc:
        parse(source)
    message = str(exc.value)
    assert "setup command M1002 at line 1" in message
    assert "in-print command M991" in message
    assert message.count("M991") == 1  # first occurrence only


def test_reviewed_m_codes_can_be_allowed(gcode):
    source = gcode.replace(";TYPE:Solid infill", ";TYPE:Solid infill\nM991 S0 P0", 1)
    with pytest.raises(SafeSkip):
        parse(source)
    assert parse(source, allowed=frozenset({"M991"})).layers == 4


def test_thin_part_roof_must_not_be_the_top_surface():
    # Three layers: a two-layer stamp would leave the roof as the visible top skin.
    with pytest.raises(SafeSkip, match="too thin"):
        placement_surfaces(parse(coupon(layers=3)), 2, 2)
    assert placement_surfaces(parse(coupon(layers=3)), 1, 2).regions


def test_flange_stamp_is_confined_to_continuing_boss():
    base = coupon(width=80, depth=35, layers=4).split(";LAYER_CHANGE")
    boss = coupon(width=12, depth=12, layers=4).split(";LAYER_CHANGE")
    program = parse(";LAYER_CHANGE".join(base[:4] + [boss[4]]))
    above = layer_footprint(program, 3)
    for interactive in (False, True):
        surfaces = placement_surfaces(program, 2, 0, allow_empty=interactive)
        assert surfaces.regions
        assert all(above.covers(region) for region in surfaces.regions)
        assert max(region.bounds[2] for region in surfaces.regions) < 23


def test_continuation_uses_outline_not_sparse_infill_stripes():
    base = coupon(layers=4).split(";LAYER_CHANGE")
    sparse = "\n" + "\n".join(
        [
            ";Z:0.8",
            ";TYPE:Perimeter",
            "G1 X10 Y10 Z0.8",
            "G1 X90 Y10 E1",
            "G1 X90 Y45 E1",
            "G1 X10 Y45 E1",
            "G1 X10 Y10 E1",
            ";TYPE:Internal infill",
            "G1 X10 Y20",
            "G1 X90 Y20 E1",
            "M84",
            "",
        ]
    )
    program = parse(";LAYER_CHANGE".join(base[:4] + [sparse]))
    surfaces = placement_surfaces(program, 2, 2)
    placed = auto_place("(PLA)", surfaces.regions[0], 6, 4)
    assert placed.fits(surfaces.regions[0])
    assert not placed.fits(layer_footprint(program, 3))


@pytest.mark.parametrize("mode", ["G90", "G91", "M82", "M83"])
def test_mode_commands_refuse_parameters(gcode, mode):
    with pytest.raises(SafeSkip, match="parameters"):
        parse(gcode.replace("G21\n", f"G21\n{mode} X0\n", 1))


def test_layer_diagnostic_reports_exact_writer_segments(gcode):
    from basemark.preview import layer_toolpaths

    program = parse(gcode)
    shape = Placement("I", 6, 20, 20).geometry
    output = rewrite(program, shape, 2, "001", stamps=[shape])
    edited = list(layer_toolpaths(program, output, 0))
    control = list(layer_toolpaths(program, output, 0, original=True))
    omitted = [(start, end) for start, end, retained in edited if not retained]
    assert omitted
    assert all(LineString([start, end]).length > 0 for start, end in omitted)
    assert all(retained for _, _, retained in control)
    assert list(layer_toolpaths(program, output, 2)) == list(
        layer_toolpaths(program, output, 2, original=True)
    )


def test_unknown_deposition_feature_does_not_get_ignored(gcode):
    changed = gcode.replace(";TYPE:Skirt/Brim", ";TYPE:Future deposition feature", 1)
    with pytest.raises(SafeSkip, match="Future deposition feature"):
        parse(changed)


def test_part_limit_preserves_count_of_all_25_islands():
    from dataclasses import replace

    source = parse(coupon(width=20, depth=15))
    stride = len(source.lines) + 1
    moves = [
        replace(
            move,
            index=move.index + stride * island,
            start=(move.start[0] + 35 * island, *move.start[1:]),
            end=(move.end[0] + 35 * island, *move.end[1:]),
        )
        for island in range(25)
        for move in source.moves
        if move.part
    ]
    surfaces = placement_surfaces(replace(source, moves=moves), 2, 0)
    assert surfaces.parts == 25 and len(surfaces.regions) == 24
