"""Real Tk interaction smoke tests; skipped on machines without a display."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from shapely import union_all

from basemark.config import load_settings
from basemark.popup import choose_placement as real_choose_placement
from basemark.service import demo_data


@pytest.fixture
def root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    yield root
    try:
        root.destroy()
    except tk.TclError:
        pass


def test_placement_drag_resize_rotate_invalid_accept_and_skip(root):
    from basemark.popup import PlacementWindow

    footprint, regions, placements, settings = demo_data()
    surface = union_all(regions)
    placed = placements[0]
    app = PlacementWindow(root, footprint, regions, placements, settings, "PETG", "A042", demo=True)
    root.update()
    assert app.status.cget("text").startswith("✓")
    assert app.ok.winfo_viewable()
    assert app.ok.winfo_rooty() + app.ok.winfo_height() <= root.winfo_rooty() + root.winfo_height()
    x, y = app.screen(placed.x, placed.y)
    app.start_drag(SimpleNamespace(x=x, y=y))
    app.drag(SimpleNamespace(x=x + 20, y=y))
    assert app.placed.x < placed.x  # underside view mirrors X
    app.resize(-0.5)
    assert app.placed.height == 5.5
    app.rotate()
    assert app.placed.angle == 90
    app.placed = replace(app.placed, x=999)
    app.draw()
    assert str(app.ok.cget("state")) == "disabled"
    app.accept()
    assert app.result is None
    assert root.winfo_exists()
    app.auto()
    assert all(p.fits(surface) for p in app.placements)
    app.skip()
    assert app.result is None


def test_placement_accept(root):
    from basemark.popup import PlacementWindow

    footprint, regions, placed, settings = demo_data()
    app = PlacementWindow(root, footprint, regions, placed, settings, "PETG", "A042")
    root.update()
    app.accept()
    assert app.result == placed


def test_every_part_gets_a_stamp_and_each_can_be_removed(root):
    from basemark.popup import PlacementWindow

    footprint, regions, placed, settings = demo_data()
    assert len(placed) == 2  # bracket and narrow tab
    assert placed[1].angle == 90  # the tab only fits a quarter-turned label
    app = PlacementWindow(root, footprint, regions, placed, settings, "PETG", "A042")
    root.update()
    assert app.status.cget("text") == "✓  All 2 stamps fit"
    assert app.parts_label.cget("text") == "2 of 2 parts"
    # Select the tab label by clicking it, then remove it.
    x, y = app.screen(placed[1].x, placed[1].y)
    app.start_drag(SimpleNamespace(x=x, y=y))
    assert app.selected == 1
    app.remove()
    assert app.placements == [placed[0]]
    app.remove()
    assert str(app.ok.cget("state")) == "disabled"
    app.accept()
    assert app.result is None and root.winfo_exists()
    app.auto()
    assert len(app.placements) == 2
    app.accept()
    assert app.result == placed


def test_overlapping_stamps_and_keyboard_nudge(root):
    from basemark.popup import PlacementWindow

    footprint, regions, placed, settings = demo_data()
    app = PlacementWindow(root, footprint, regions, placed, settings, "PETG", "A042")
    root.update()
    start = app.placed
    app.nudge(0.5, 0)
    assert app.placed.x == start.x + 0.5
    app.next_stamp()
    assert app.selected == 1
    app.placed = replace(app.placed, x=placed[0].x, y=placed[0].y, angle=0)
    app.draw()
    assert "overlap" in app.status.cget("text")
    assert str(app.ok.cget("state")) == "disabled"


def test_settings_save_and_hook(root, tmp_path):
    from basemark.settings_ui import SettingsWindow

    path = tmp_path / "config.toml"
    app = SettingsWindow(root, path)
    root.update()
    app.values["counter_prefix"].set("B")
    app.values["mode"].set("auto")
    app.save()
    assert load_settings(path).counter_prefix == "B"
    assert load_settings(path).mode == "auto"
    assert str(path) in app.hook.get()
    assert app.feedback.cget("text").startswith("Saved")


def test_desktop_launcher_copies_console_hook(root, tmp_path, monkeypatch):
    import sys

    from basemark.settings_ui import SettingsWindow

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "basemark-desktop.exe"))
    app = SettingsWindow(root, tmp_path / "config.toml")
    assert app.hook.get().startswith(f'"{tmp_path / "basemark.exe"}"')


def test_settings_opens_with_missing_pending_target(root, tmp_path):
    from basemark.counter import LOG_FIELDS, Counter
    from basemark.settings_ui import SettingsWindow

    path = tmp_path / "counter.json"
    with Counter(path) as counter:
        counter.prepare(
            tmp_path / "gone.gcode",
            b"before",
            b"after",
            dict.fromkeys(LOG_FIELDS, ""),
            tmp_path / "log.csv",
        )
    before = path.read_bytes()
    app = SettingsWindow(root, tmp_path / "config.toml")
    assert app.values["counter_next"].get() == "1"
    assert path.read_bytes() == before


def test_find_part_displays_export_without_consuming_id(root, tmp_path, job_file):
    from basemark.service import process
    from basemark.settings_ui import SettingsWindow

    config = tmp_path / "config.toml"
    process(job_file, config, {"mode": "auto", "counter_prefix": "A"}, {})
    before = (tmp_path / "counter.json").read_bytes()
    app = SettingsWindow(root, config)
    app.lookup_value.set("A001")
    app.find_part()
    assert "A001 · PLA" in app.lookup_result.get("1.0", "end")
    assert str(job_file) in app.lookup_result.get("1.0", "end")
    app.lookup_value.set("A999")
    app.find_part()
    assert "No matching ID" in app.lookup_result.get("1.0", "end")
    assert (tmp_path / "counter.json").read_bytes() == before


def test_saving_settings_never_commits_a_pending_journal(root, tmp_path):
    from basemark.counter import LOG_FIELDS, Counter
    from basemark.settings_ui import SettingsWindow

    final = tmp_path / "final.gcode"
    final.write_bytes(b"after")
    row = dict.fromkeys(LOG_FIELDS, "") | {
        "transaction": "t",
        "id": "001",
        "gcode_filename": str(final),
    }
    with Counter(tmp_path / "counter.json") as counter:
        counter.prepare(tmp_path / "gone.gcode", b"before", b"after", row, tmp_path / "log.csv")
    journal = (tmp_path / "counter.json").read_bytes()
    app = SettingsWindow(root, tmp_path / "config.toml")
    app.values["counter_prefix"].set("C")
    app.values["allowed_commands"].set("m991; M1002")
    app.save()
    assert app.feedback.cget("text").startswith("Saved")
    assert load_settings(tmp_path / "config.toml").allowed_commands == ["M991", "M1002"]
    assert (tmp_path / "counter.json").read_bytes() == journal
    assert not (tmp_path / "log.csv").exists()


def test_settings_open_while_an_export_holds_the_counter(root, tmp_path):
    from basemark.counter import Counter
    from basemark.settings_ui import SettingsWindow

    (tmp_path / "counter.json").write_text('{"next": 7, "pending": null}')
    with Counter(tmp_path / "counter.json"):
        app = SettingsWindow(root, tmp_path / "config.toml")
    assert app.values["counter_next"].get() == "7"


def test_manager_can_resize_below_minimum_and_accept_margin_warning(root):
    from shapely.geometry import box

    from basemark.config import Settings
    from basemark.placement import Placement
    from basemark.popup import PlacementWindow

    root.overrideredirect(True)
    footprint = box(0, 0, 40, 20)
    app = PlacementWindow(
        root,
        footprint,
        [footprint],
        [Placement("(PLA)", 4, 8, 8)],
        Settings(),
        "PLA",
        "001",
    )
    root.update()
    app.resize(-2)
    assert app.placed.height == 2
    app.placed = replace(app.placed, x=4)
    app.draw()
    root.update()
    assert "recommended 4 mm" in app.status.cget("text")
    assert "recommended 2 mm edge margin" in app.status.cget("text")
    assert app.status.winfo_height() >= app.status.winfo_reqheight()
    assert str(app.ok.cget("state")) == "normal"
    assert "warnings" in app.ok.cget("text")
    expected = list(app.placements)
    app.accept()
    assert app.result == expected


def test_empty_editor_can_add_resize_and_restore_stamp(root):
    from shapely.geometry import box

    from basemark.config import Settings
    from basemark.popup import PlacementWindow

    footprint = box(0, 0, 5, 5)
    app = PlacementWindow(root, footprint, [footprint], [], Settings(), "PLA", "001")
    root.update()
    assert str(app.ok.cget("state")) == "disabled"
    app.add()
    assert app.placed.text == "(PLA)"
    app.resize(-5)
    assert str(app.ok.cget("state")) == "normal"
    app.remove()
    app.auto()
    assert app.placements and str(app.ok.cget("state")) == "normal"


def test_no_solid_region_is_explained_in_editor(root):
    from shapely.geometry import box

    from basemark.config import Settings
    from basemark.popup import PlacementWindow

    app = PlacementWindow(root, box(0, 0, 40, 20), [], [], Settings(), "PLA", "001")
    root.update()
    assert "Reduce depth" in app.status.cget("text")
    app.add()
    assert str(app.ok.cget("state")) == "disabled"
    app.accept()
    assert app.result is None and root.winfo_exists()


def test_missing_display_never_implicitly_accepts_advisories(monkeypatch):
    import tkinter as tk

    from basemark.config import Settings
    from basemark.errors import SafeSkip

    def unavailable():
        raise tk.TclError("no display")

    monkeypatch.setattr(tk, "Tk", unavailable)
    with pytest.raises(SafeSkip, match="manager review"):
        real_choose_placement(None, [], [], Settings(), "PLA", "001")
