"""Regressions from the official PrusaSlicer MK3S presets the print shop uses.

These fixtures are sliced with "0.20mm QUALITY @MK3", whose start and end G-code
contain the conditional M907 extruder-current commands. Before v0.4 every such
export was skipped as an "unsupported setup command".
"""

from pathlib import Path

import pytest

from basemark.gcode_parser import parse
from basemark.service import process

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("material", ["pla", "petg"])
def test_official_mk3s_quality_preset_is_stamped(material, tmp_path):
    source = (FIXTURES / f"prusaslicer-2.8.1-mk3s-quality-{material}.gcode").read_bytes()
    assert b"\nM907 E430" in source and b"\nM907 E538" in source
    target = tmp_path / "input.gcode"
    target.write_bytes(source)
    original = parse(source.decode())
    result = process(target, tmp_path / "config.toml", {"mode": "auto", "counter_prefix": "A"}, {})
    assert result.status == "stamped"
    assert result.part_id == "A001"
    assert f"({material.upper()})" in result.message
    stamped = target.read_text()
    # Roof and every later layer stay byte-identical; so does the start G-code.
    assert stamped.split(";LAYER_CHANGE")[3:] == source.decode().split(";LAYER_CHANGE")[3:]
    head = source.decode().split(";LAYER_CHANGE")[0]
    assert stamped.split(";LAYER_CHANGE")[0].endswith(head)
    after = parse("\n".join(stamped.splitlines()[1:]))
    assert sum(m.delta_e for m in original.moves) - sum(
        m.delta_e for m in after.moves
    ) == pytest.approx(result.removed_e, abs=1e-5)
    assert [m.delta_e for m in after.moves if m.delta_e < 0] == pytest.approx(
        [m.delta_e for m in original.moves if m.delta_e < 0]
    )


def test_official_plate_stamps_every_part_that_fits(tmp_path):
    source = (FIXTURES / "prusaslicer-2.8.1-mk3s-quality-plate.gcode").read_text()
    target = tmp_path / "plate.gcode"
    target.write_text(source)
    result = process(target, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert result.status == "stamped"
    # Bracket and disc are labelled; the 9 mm clip is too small and stays unchanged.
    assert (result.stamps, result.parts) == (2, 3)
    assert "on 2 of 3 parts" in result.message
    stamped = target.read_text()
    assert stamped.split(";LAYER_CHANGE")[3:] == source.split(";LAYER_CHANGE")[3:]
    original, after = parse(source), parse("\n".join(stamped.splitlines()[1:]))
    assert sum(m.delta_e for m in original.moves) - sum(
        m.delta_e for m in after.moves
    ) == pytest.approx(result.removed_e, abs=1e-5)
    # The second label really cut the second part: compare with largest-part-only.
    target.write_text(source)
    single = process(
        target, tmp_path / "config.toml", {"mode": "auto", "stamp_all_parts": False}, {}
    )
    assert (single.stamps, single.parts) == (1, 3)
    assert result.removed_e > single.removed_e * 1.3
