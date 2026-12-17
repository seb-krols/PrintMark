"""Safety checks of the slicer hook: which parts may be stamped, and what is never guessed."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from conftest import coupon

import basemark.config as config_module
from basemark.__main__ import main
from basemark.config import NUMBERED, Settings, load_settings, notes_overrides, save_settings
from basemark.counter import Counter
from basemark.errors import SafeSkip
from basemark.footprint import layer_footprint, plate_parts
from basemark.gcode_parser import parse
from basemark.gcode_writer import Rewrite
from basemark.notify import texts
from basemark.service import process
from basemark.text_geom import text_polygons

# ---------- the roof over a label must stay hidden ----------


def test_roof_must_not_be_the_visible_top():
    # Three layers: a two-layer stamp would leave its roof as the part's top surface.
    with pytest.raises(SafeSkip, match="too thin"):
        plate_parts(parse(coupon(layers=3)), 2, 1.5)
    _, parts = plate_parts(parse(coupon(layers=3)), 1, 1.5)
    assert parts[0].usable


def test_label_stays_under_the_boss_of_a_thin_flange():
    base = coupon(width=80, depth=35, layers=4).split(";LAYER_CHANGE")
    boss = coupon(width=12, depth=12, layers=4).split(";LAYER_CHANGE")
    program = parse(";LAYER_CHANGE".join(base[:4] + [boss[4]]))
    _, (part,) = plate_parts(program, 2, 1.5)
    assert part.usable
    assert part.surface.difference(layer_footprint(program, 3)).area < 1e-6
    assert part.surface.bounds[2] < 23


def rim_above(with_infill: bool) -> str:
    """A solid base whose fourth layer is only an outline, with or without sparse infill."""
    lines = [
        ";Z:0.8",
        ";TYPE:Perimeter",
        "G1 X10 Y10 Z0.8",
        "G1 X90 Y10 E1",
        "G1 X90 Y45 E1",
        "G1 X10 Y45 E1",
        "G1 X10 Y10 E1",
    ]
    if with_infill:
        lines += [";TYPE:Internal infill", "G1 X10 Y20", "G1 X90 Y20 E1"]
    base = coupon(layers=4).split(";LAYER_CHANGE")
    return ";LAYER_CHANGE".join(base[:4] + ["\n" + "\n".join([*lines, "M84", ""])])


def test_sparse_infill_counts_as_covered_but_an_open_pocket_does_not():
    _, (part,) = plate_parts(parse(rim_above(True)), 2, 1.5)
    assert part.surface.area > 1000
    with pytest.raises(SafeSkip, match="too thin"):
        plate_parts(parse(rim_above(False)), 2, 1.5)


def test_every_label_must_remove_plastic_in_every_layer(job_file, tmp_path, monkeypatch):
    import basemark.service as service

    original, real = job_file.read_bytes(), service.rewrite

    def first_layer_only(*args):
        output = real(*args)
        return Rewrite(output.text, output.removed_e, output.changed_moves, {0: [output_path]})

    from shapely.geometry import box

    output_path = box(0, 0, 200, 200)
    monkeypatch.setattr(service, "rewrite", first_layer_only)
    with pytest.raises(SafeSkip, match="label 1 removes no plastic in layer 2"):
        process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert job_file.read_bytes() == original


# ---------- G-code the hook must understand or refuse ----------


def test_official_prusa_preset_commands_are_accepted(gcode):
    setup = "M555 X10 Y10 W80 H40\nM569 S1 X Y\nM907 E430\n"
    in_print = "M907 E538\nM572 S0.036\nM593 X T2 F49.4\nM142 S36\nM74 W12.5\nM77\n"
    assert parse(setup + gcode.replace("M104 S0\n", in_print + "M104 S0\n")).layers == 4


def test_every_unknown_command_is_reported_at_once(gcode):
    source = "M1002 gcode_claim_action : 2\n" + gcode.replace(
        ";TYPE:Solid infill", ";TYPE:Solid infill\nM991 S0 P0", 1
    ).replace("M84", "M991 S0 P9\nM84")
    with pytest.raises(SafeSkip) as exc:
        parse(source)
    message = str(exc.value)
    assert "setup command M1002 at line 1" in message
    assert message.count("in-print command M991") == 1


def test_reviewed_commands_can_be_allowed_in_the_config(job_file, tmp_path, gcode):
    job_file.write_text(gcode.replace(";TYPE:Solid infill", ";TYPE:Solid infill\nM991 S0", 1))
    config = tmp_path / "config.toml"
    with pytest.raises(SafeSkip, match="M991"):
        process(job_file, config, {"mode": "auto"}, {})
    save_settings(config, Settings(allowed_commands=["M991"]))
    assert load_settings(config).allowed_commands == ["M991"]
    assert process(job_file, config, {"mode": "auto"}, {}).status == "stamped"


@pytest.mark.parametrize(
    "commands",
    [["G1"], ["M600"], ["M623"], ["M83"], ["T1"], ["m991"], ["M991 S0"], "M991", [7]],
)
def test_motion_and_mode_commands_can_never_be_allowed(commands):
    with pytest.raises(SafeSkip):
        Settings(allowed_commands=commands).validate()


@pytest.mark.parametrize("mode", ["G90", "G91", "M82", "M83"])
def test_mode_commands_refuse_parameters(gcode, mode):
    with pytest.raises(SafeSkip, match="parameters"):
        parse(gcode.replace("G21\n", f"G21\n{mode} X0\n", 1))


def test_unknown_deposition_feature_is_not_ignored(gcode):
    with pytest.raises(SafeSkip, match="Future feature"):
        parse(gcode.replace(";TYPE:Skirt/Brim", ";TYPE:Future feature", 1))


# ---------- settings and records ----------


@pytest.mark.parametrize(
    "notes",
    [
        '"Tab\there\\nbasemark: layers=3"',  # literal control character
        '"Odd \\q escape\\nbasemark: layers=3"',  # not valid JSON escaping
    ],
)
def test_unusual_filament_notes_do_not_block_an_export(notes):
    assert notes_overrides(notes) == {"layers": 3}


@pytest.mark.parametrize("template", ["🔥{material}", "X" * 80 + "{material}"])
def test_templates_that_can_never_print_are_rejected(template):
    with pytest.raises(SafeSkip, match="printable ASCII"):
        Settings(template=template).validate()


def test_environment_variables_in_record_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("BASEMARK_TEST_DIR", str(tmp_path / "local"))
    counter, log = Settings(counter_file="$BASEMARK_TEST_DIR/counter.json").paths(tmp_path)
    assert counter == tmp_path / "local" / "counter.json"
    assert log == tmp_path / "log.csv"


def test_numbered_records_are_refused_on_a_network_drive(job_file, tmp_path, monkeypatch):
    original = job_file.read_bytes()
    monkeypatch.setattr(config_module, "is_network_path", lambda path: path.name == "counter.json")
    config = tmp_path / "config.toml"
    with pytest.raises(SafeSkip, match="network drive"):
        process(job_file, config, {"mode": "auto", "template": NUMBERED}, {})
    assert job_file.read_bytes() == original
    assert not (tmp_path / "counter.json").exists()
    # Material-only labels keep no records, so they do not need a local disk.
    assert process(job_file, config, {"mode": "auto"}, {}).status == "stamped"


def test_unc_paths_count_as_network_storage(monkeypatch):
    path = Path(r"\\fileserver\lab\counter.json")
    monkeypatch.setattr(config_module.os, "name", "nt")
    assert config_module.is_network_path(path)


def test_locked_log_says_what_to_close(job_file, tmp_path, monkeypatch):
    monkeypatch.setattr(Counter, "finish", lambda _: (_ for _ in ()).throw(PermissionError("x")))
    result = process(job_file, tmp_path / "config.toml", {"mode": "auto", "template": NUMBERED}, {})
    assert result.status == "stamped-pending-audit"
    assert "Excel" in result.message


def test_uncertain_write_is_not_reported_as_unchanged(job_file, tmp_path, monkeypatch):
    import basemark.service as service

    real = service.atomic_write

    def torn(path, data, **options):
        if path == job_file:
            path.write_bytes(b"half a file")
            raise OSError("disk error")
        real(path, data, **options)

    monkeypatch.setattr(service, "atomic_write", torn)
    result = process(job_file, tmp_path / "config.toml", {"mode": "auto", "template": NUMBERED}, {})
    assert result.status == "verify-output"
    tone, title, body = texts(result.status, result.message)
    assert tone == "bad" and "unchanged" not in body


# ---------- toolpath drawing ----------


def test_layer_drawing_shows_the_stamped_and_the_original_paths(job_file, tmp_path):
    before = job_file.read_bytes()
    ns = {"svg": "http://www.w3.org/2000/svg"}
    found = {}
    for name, extra in (("stamped", []), ("control", ["--preview-original"])):
        target = tmp_path / f"{name}.svg"
        options = ["--preview-output", str(target), "--preview-layer", "1", *extra]
        config = ["--config", str(tmp_path / "config.toml")]
        assert main([str(job_file), "--check", *config, "--mode", "auto", *options]) == 0
        tree = ET.parse(target)
        found[name] = (
            len(tree.findall("svg:line", ns)),
            len(tree.findall("svg:line[@stroke-dasharray]", ns)),
        )
    rows = len(re.findall(r"Z0.2\d* E", before.decode())) - 2  # less the purge and the skirt
    assert found["control"] == (rows, 0)
    assert found["stamped"][1] == rows  # the original lines, dashed underneath
    assert found["stamped"][0] > 2 * rows  # plus the cut lines and the letter walls
    assert job_file.read_bytes() == before


# ---------- the two kinds of label outline ----------


def test_hook_letters_are_filled_cutouts_and_3d_letters_keep_their_holes():
    hook, solid = text_polygons("B80", 4.0), text_polygons("B80", 4.0, cutout=False)
    assert sum(len(letter.interiors) for letter in hook.geoms) == 0
    assert sum(len(letter.interiors) for letter in solid.geoms) == 5  # B 2, 8 2, 0 1
    assert hook.bounds[2] > solid.bounds[2]  # spread apart and thickened
