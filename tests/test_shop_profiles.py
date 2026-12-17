"""Regressions from the official PrusaSlicer MK3S presets the print shop uses.

These fixtures are sliced with "0.20mm QUALITY @MK3", whose start and end G-code contain
the conditional M907 extruder-current commands.
"""

from pathlib import Path

import pytest
from conftest import outline_lines, retractions_kept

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
    result = process(target, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert result.status == "stamped"
    assert result.message.startswith(f"Stamped {material.upper()} ")
    stamped = target.read_bytes().decode()
    # Roof and every later layer stay byte-identical; so does the start G-code.
    assert stamped.split(";LAYER_CHANGE")[3:] == source.decode().split(";LAYER_CHANGE")[3:]
    head = source.decode().split(";LAYER_CHANGE")[0]
    assert stamped.split(";LAYER_CHANGE")[0].endswith(head)
    body = "\n".join(stamped.splitlines()[1:])
    after = parse(body)
    assert sum(m.delta_e for m in original.moves) - sum(
        m.delta_e for m in after.moves
    ) == pytest.approx(result.removed_e, abs=1e-5)
    assert retractions_kept(original, after)
    assert outline_lines(body)


def test_official_plate_stamps_every_part_that_fits(tmp_path):
    source = (FIXTURES / "prusaslicer-2.8.1-mk3s-quality-plate.gcode").read_bytes()
    target = tmp_path / "plate.gcode"
    target.write_bytes(source)
    result = process(target, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert result.status == "stamped"
    # Bracket and disc are labelled; the 9 mm clip is too small and stays unchanged.
    assert "2 of 3 parts" in result.message
    stamped = target.read_bytes().decode()
    assert stamped.split(";LAYER_CHANGE")[3:] == source.decode().split(";LAYER_CHANGE")[3:]
