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
            dict.fromkeys(LOG_FIELDS, "") | {"id": "001", "transaction": "interrupted"},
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


def test_settings_save_refreshes_counter_advanced_since_open(root, tmp_path):
    from basemark.counter import Counter
    from basemark.settings_ui import SettingsWindow

    config = tmp_path / "config.toml"
    app = SettingsWindow(root, config)
    with Counter(tmp_path / "counter.json") as counter:
        counter.reset(7)
    app.values["mode"].set("auto")
    app.save()
    assert load_settings(config).mode == "auto"
    assert app.values["counter_next"].get() == "7"


def test_failed_settings_write_leaves_counter_and_config_untouched(root, tmp_path, monkeypatch):
    import basemark.settings_ui as settings_ui
    from basemark.counter import Counter

    config = tmp_path / "config.toml"
    config.write_text('mode = "interactive"\n')
    path = tmp_path / "counter.json"
    with Counter(path) as counter:
        counter.reset(7)
    before = config.read_bytes(), path.read_bytes()
    reports = []
    monkeypatch.setattr(
        settings_ui.messagebox, "showerror", lambda *args, **kw: reports.append(args)
    )

    def fail(*_args):
        raise OSError("test disk full")

    monkeypatch.setattr(settings_ui, "save_settings", fail)
    app = settings_ui.SettingsWindow(root, config)
    app.values["mode"].set("auto")
    app.save()
    assert reports and "disk full" in reports[0][1]
    assert (config.read_bytes(), path.read_bytes()) == before


def test_unreadable_settings_repair_preserves_original_backup(root, tmp_path, monkeypatch):
    import basemark.settings_ui as settings_ui

    config = tmp_path / "config.toml"
    invalid = b"[incomplete"
    config.write_bytes(invalid)
    backup = tmp_path / "config.backup.toml"
    repair = tmp_path / "valid.toml"
    repair.write_text('mode = "auto"\n')
    app = settings_ui.SettingsWindow(root, config)
    assert not hasattr(app, "values")
    assert config.read_bytes() == invalid
    monkeypatch.setattr(settings_ui.filedialog, "askopenfilename", lambda **_: str(repair))
    monkeypatch.setattr(settings_ui.filedialog, "asksaveasfilename", lambda **_: str(backup))
    monkeypatch.setattr(settings_ui.messagebox, "askyesno", lambda *_, **__: True)
    app.repair()
    assert backup.read_bytes() == invalid
    assert config.read_bytes() == repair.read_bytes()
    assert app.values["mode"].get() == "auto"


def test_underside_focus_and_dirty_stamps_on_crowded_plate(root):
    from shapely import union_all
    from shapely.geometry import box

    from basemark.config import Settings
    from basemark.placement import Placement
    from basemark.popup import PlacementWindow

    root.tk.call("tk", "scaling", 1.5)
    islands = [box(30 * i, 0, 30 * i + 26, 24) for i in range(24)]
    stamps = [Placement("B8", 4, 30 * i + 13, 12) for i in range(24)]
    app = PlacementWindow(root, union_all(islands), islands, stamps, Settings(), "PETG", "001")
    root.update()
    app.canvas.focus_force()
    root.update()
    assert root.focus_get() == app.canvas
    app.canvas.event_generate("<Tab>")
    root.update()
    assert root.focus_get() != app.canvas
    app.canvas.focus_force()
    app.canvas.event_generate("<Control-Tab>")
    root.update()
    assert app.selected == 1
    retained = app.canvas.find_withtag("stamp-0")
    moved = app.canvas.find_withtag("stamp-1")
    app.nudge(0.5, 0)
    assert retained and retained == app.canvas.find_withtag("stamp-0")
    assert moved and moved != app.canvas.find_withtag("stamp-1")
    app.skip()
    assert app.result is None


def test_asymmetric_label_and_counter_outlines_match_svg(root):
    import re
    import xml.etree.ElementTree as ET

    from shapely.geometry import box

    from basemark.config import Settings
    from basemark.placement import Placement
    from basemark.popup import PlacementWindow
    from basemark.preview import svg_preview

    surface = box(0, 0, 55, 22)
    placements = [Placement("B80", 6, 22, 10)]
    app = PlacementWindow(root, surface, [surface], placements, Settings(), "PETG", "001")
    root.update()
    svg = ET.fromstring(svg_preview(surface, surface, placements))
    polygon = svg.find(".//{http://www.w3.org/2000/svg}path[@fill='#137d6b']")
    pairs = {
        (float(x), float(y)) for x, y in re.findall(r"(-?\d+\.\d+),(-?\d+\.\d+)", polygon.get("d"))
    }
    canvas_matches = set()
    for item in app.canvas.find_withtag("stamp-0"):
        points = app.canvas.coords(item)
        for x, y in zip(points[::2], points[1::2], strict=True):
            wx, wy = app.world(x, y)
            canvas_matches.add((round(-wx, 4), round(-wy, 4)))
    assert len(app.canvas.find_withtag("stamp-0")) > 3  # outer glyphs and their counters
    assert canvas_matches == pairs
