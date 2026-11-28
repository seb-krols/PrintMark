from __future__ import annotations

import csv
import json
from dataclasses import replace

import pytest
from conftest import coupon

from basemark.__main__ import main
from basemark.config import Settings, save_settings
from basemark.counter import Counter
from basemark.errors import SafeSkip
from basemark.service import process


def test_full_export_id_log_and_duplicate_protection(job_file, tmp_path):
    result = process(
        job_file,
        tmp_path / "config.toml",
        {"mode": "auto", "counter_prefix": "A"},
        {"SLIC3R_PP_OUTPUT_NAME": "final-output.gcode"},
    )
    assert result.status == "stamped"
    assert result.part_id == "A001"
    assert json.loads((tmp_path / "counter.json").read_text())["next"] == 2
    rows = list(csv.DictReader((tmp_path / "log.csv").open()))
    assert rows[0]["id"] == "A001"
    assert rows[0]["gcode_filename"] == "final-output.gcode"
    assert "coupon.stl" in rows[0]["object_names"]
    stamped = job_file.read_bytes()
    with pytest.raises(SafeSkip, match="already"):
        process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert job_file.read_bytes() == stamped


def test_dry_run_preview_does_not_consume_id(job_file, tmp_path):
    original = job_file.read_bytes()
    svg = tmp_path / "preview.svg"
    result = process(job_file, tmp_path / "config.toml", {}, {}, dry_run=True, preview=svg)
    assert result.status == "preview"
    assert "seen from below" in svg.read_text()
    assert job_file.read_bytes() == original
    assert not (tmp_path / "counter.json").exists()
    assert not (tmp_path / "log.csv").exists()


def test_cancel_and_invalid_drag_preserve_input(job_file, tmp_path):
    original = job_file.read_bytes()
    result = process(job_file, tmp_path / "config.toml", {}, {}, choose=lambda *args: None)
    assert result.status == "skipped"
    assert job_file.read_bytes() == original
    assert not (tmp_path / "counter.json").exists()
    with pytest.raises(SafeSkip, match="outside"):
        process(
            job_file,
            tmp_path / "config.toml",
            {},
            {},
            choose=lambda f, s, p, *args: [replace(p[0], x=9999)],
        )
    assert job_file.read_bytes() == original


def test_failure_before_replace_keeps_source_and_counter(job_file, tmp_path, monkeypatch):
    import basemark.service as service

    original = job_file.read_bytes()
    monkeypatch.setattr(
        service, "atomic_write", lambda *a, **k: (_ for _ in ()).throw(OSError("disk"))
    )
    with pytest.raises(OSError):
        process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert job_file.read_bytes() == original
    assert json.loads((tmp_path / "counter.json").read_text())["next"] == 1


def test_audit_failure_is_reported_as_stamped_not_unchanged(job_file, tmp_path, monkeypatch):
    original_finish = Counter.finish
    monkeypatch.setattr(Counter, "finish", lambda _: (_ for _ in ()).throw(OSError("log locked")))
    result = process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert result.status == "stamped-pending-audit"
    assert job_file.read_text().startswith("; BASEMARK stamp")
    monkeypatch.setattr(Counter, "finish", original_finish)
    with Counter(tmp_path / "counter.json") as counter:
        assert counter.next == 2


def test_failure_after_replace_retains_recoverable_journal(job_file, tmp_path, monkeypatch):
    import basemark.service as service

    real_write = service.atomic_write

    def replace_then_fail(path, data, **kwargs):
        real_write(path, data, **kwargs)
        raise OSError("directory fsync failure")

    monkeypatch.setattr(service, "atomic_write", replace_then_fail)
    result = process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert result.status == "stamped-pending-audit"
    assert job_file.read_text().startswith("; BASEMARK stamp")
    with Counter(tmp_path / "counter.json") as recovered:
        assert recovered.next == 2


def test_standalone_serialized_filament_notes(job_file, tmp_path):
    job_file.write_text(job_file.read_text() + '; filament_notes = "basemark: enabled=false"\n')
    result = process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert result.status == "disabled"


@pytest.mark.parametrize("bad", [b"GCDEbinary", b"PK\x03\x04zip", b"G1 X1\0oops", b"\xff"])
def test_binary_or_invalid_encoding_is_nonfatal(job_file, tmp_path, bad, capsys):
    job_file.write_bytes(bad)
    assert main(["--config", str(tmp_path / "config.toml"), "--mode", "auto", str(job_file)]) == 0
    assert job_file.read_bytes() == bad
    assert "skipped" in capsys.readouterr().err


def test_too_small_nonfatal(job_file, tmp_path, capsys):
    job_file.write_text(coupon(width=5, depth=5))
    original = job_file.read_bytes()
    assert main(["--config", str(tmp_path / "config.toml"), "--mode", "auto", str(job_file)]) == 0
    assert job_file.read_bytes() == original
    assert "skipped" in capsys.readouterr().err
    assert not (tmp_path / "counter.json").exists()


def test_off_bypasses_invalid_config(job_file, tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("invalid!!!!!")
    original = job_file.read_bytes()
    assert main(["--config", str(config), "--off", str(job_file)]) == 0
    assert job_file.read_bytes() == original


def test_notes_disable_and_cli_enable(job_file, tmp_path):
    config = tmp_path / "config.toml"
    save_settings(config, Settings(mode="auto"))
    env = {"SLIC3R_FILAMENT_NOTES": "basemark: enabled=false"}
    assert process(job_file, config, {}, env).status == "disabled"
    assert process(job_file, config, {"enabled": True}, env).status == "stamped"


def test_path_collisions_never_overwrite_source(job_file, tmp_path):
    original = job_file.read_bytes()
    with pytest.raises(SafeSkip, match="different paths"):
        process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {}, preview=job_file)
    with pytest.raises(SafeSkip, match="different paths"):
        process(job_file, tmp_path / "config.toml", {"counter_file": str(job_file)}, {})
    assert job_file.read_bytes() == original


def test_hardlinked_lock_cannot_truncate_gcode(job_file, tmp_path):
    import os

    original = job_file.read_bytes()
    try:
        os.link(job_file, tmp_path / "counter.json.lock")
    except OSError:
        pytest.skip("hard links are not available on this filesystem")
    with pytest.raises(SafeSkip, match="different paths"):
        process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert job_file.read_bytes() == original


def test_interactive_skip_explains_itself_but_auto_mode_stays_silent(job_file, tmp_path, notices):
    job_file.write_text(coupon() + "G2 X20 Y20 I1 J0 E1\n")
    config = str(tmp_path / "config.toml")
    assert main(["--config", config, "--mode", "auto", str(job_file)]) == 0
    assert notices == []
    assert main(["--config", config, str(job_file)]) == 0
    ((message, options),) = notices
    assert "G2" in message and not options.get("stamped")
    save_settings(tmp_path / "config.toml", Settings(notify_skips=False))
    assert main(["--config", config, str(job_file)]) == 0
    assert len(notices) == 1


def test_operator_hears_about_a_pending_audit(job_file, tmp_path, monkeypatch, notices):
    import basemark.popup as popup

    monkeypatch.setattr(popup, "choose_placement", lambda f, s, placed, *a, **k: placed)
    monkeypatch.setattr(Counter, "finish", lambda _: (_ for _ in ()).throw(PermissionError("x")))
    assert main(["--config", str(tmp_path / "config.toml"), str(job_file)]) == 0
    ((message, options),) = notices
    assert options == {"stamped": True}
    assert "Excel" in message


def test_network_storage_is_refused_before_any_change(job_file, tmp_path, monkeypatch):
    import basemark.config as config

    original = job_file.read_bytes()
    monkeypatch.setattr(config, "is_network_path", lambda path: path.name == "counter.json")
    with pytest.raises(SafeSkip, match="network drive"):
        process(job_file, tmp_path / "config.toml", {"mode": "auto"}, {})
    assert job_file.read_bytes() == original
    assert not (tmp_path / "counter.json").exists()


def test_unc_paths_count_as_network_storage(monkeypatch):
    from pathlib import Path

    import basemark.config as config

    assert not config.is_network_path(Path("/home/lab/counter.json"))
    monkeypatch.setattr(config.os, "name", "nt")
    assert config.is_network_path(Path(r"\\fileserver\lab\counter.json"))


def test_environment_variables_in_storage_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("BASEMARK_TEST_DIR", str(tmp_path / "local"))
    counter, log = Settings(counter_file="$BASEMARK_TEST_DIR/counter.json").paths(tmp_path)
    assert counter == tmp_path / "local" / "counter.json"
    assert log == tmp_path / "log.csv"


def test_quiet_desktop_executable_can_be_the_slicer_hook(job_file, tmp_path):
    from basemark.desktop import main as desktop

    config = str(tmp_path / "config.toml")
    assert desktop(["--config", config, "--mode", "auto", str(job_file)]) == 0
    assert job_file.read_text().startswith("; BASEMARK stamp 001")


@pytest.mark.parametrize("dimensions", [{"width": 5, "depth": 5}, {"layers": 3}])
def test_small_and_thin_parts_reach_manager_review(job_file, tmp_path, dimensions):
    from shapely import union_all

    from basemark.placement import placement_problem, placement_warnings

    job_file.write_text(coupon(**dimensions))
    original = job_file.read_bytes()
    reviewed = []

    def choose(footprint, regions, placed, settings, *args):
        reviewed.append(True)
        if "layers" in dimensions:
            assert not regions and not placed
            return None
        assert placed
        assert not placement_problem(placed, union_all(regions))
        warnings = placement_warnings(placed, footprint, settings)
        assert any("Text is below" in warning for warning in warnings)
        assert any("edge margin" in warning for warning in warnings)
        return placed

    result = process(job_file, tmp_path / "config.toml", {}, {}, choose=choose)
    assert reviewed == [True]
    assert result.status == ("skipped" if "layers" in dimensions else "stamped")
    assert (job_file.read_bytes() == original) == ("layers" in dimensions)
    if "layers" in dimensions:
        assert not (tmp_path / "counter.json").exists()
        assert not (tmp_path / "log.csv").exists()


def test_manager_can_accept_inside_recommended_margin(job_file, tmp_path):
    from basemark.placement import Placement

    def choose(footprint, regions, placed, settings, *args):
        # The coupon begins around X=10. This is within solid coverage but less
        # than the default 2 mm from the edge, at a height below recommendation.
        return [Placement("(PLA)", 1, 12, 20)]

    result = process(job_file, tmp_path / "config.toml", {}, {}, choose=choose)
    assert result.status == "stamped"


def test_manager_still_cannot_stamp_a_through_cut(job_file, tmp_path):
    from basemark.placement import Placement

    job_file.write_text(coupon(layers=3))
    original = job_file.read_bytes()
    with pytest.raises(SafeSkip, match="outside"):
        process(
            job_file,
            tmp_path / "config.toml",
            {},
            {},
            choose=lambda *args: [Placement("(PLA)", 1, 40, 20)],
        )
    assert job_file.read_bytes() == original
    assert not (tmp_path / "counter.json").exists()
