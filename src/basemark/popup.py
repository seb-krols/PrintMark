from __future__ import annotations

import math
import string
import tkinter as tk
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import PurePath
from tkinter import ttk

from shapely import union_all

from .errors import SafeSkip
from .footprint import MAX_PARTS, polygons
from .placement import (
    MIN_TEXT_HEIGHT_MM,
    Placement,
    auto_place,
    interactive_placements,
    placement_problem,
    placement_warnings,
)
from .preview import layer_toolpaths
from .ui_common import (
    ACCENT,
    BG,
    DANGER,
    FONT,
    INK,
    LINE,
    MUTED,
    brand,
    center,
    divider,
    dpi_aware,
    style,
)


class PlacementWindow:
    def __init__(
        self,
        root,
        footprint,
        regions,
        placed,
        settings,
        material,
        part_id,
        *,
        demo=False,
        coverage=None,
        program=None,
        job_name="",
        surface_problem="",
    ):
        # regions: one safe area per labelled part (a part's area may be in pieces).
        self.regions = list(regions)
        self.root, self.footprint = root, footprint
        self.surface = union_all(self.regions)
        self.recommended_surface = self.surface.intersection(footprint.buffer(-settings.margin_mm))
        self.islands = sorted(polygons(footprint), key=lambda island: island.area, reverse=True)
        self.parts = len(self.islands)
        self.island_notes = []
        self.removed = {}
        self.bounds = footprint.bounds
        self.static_size = None
        self.stamp_items = {}
        self.layer_items_key = None
        self.redraw_pending = None
        self.surface_problem = surface_problem
        self.program = program
        self.extrusion_width = (
            next((move.width for move in program.moves if move.part and move.layer == 0), None)
            if program is not None
            else None
        )
        self.placements, self.settings = list(placed), settings
        self.selected = 0
        self.result = None
        self.drag_anchor = None
        self.demo = demo
        self.coverage = coverage
        self.path_review = None
        self.text = (
            placed[0].text
            if placed
            else settings.template.format(
                material=material,
                id=part_id,
                prefix=settings.counter_prefix,
                date=datetime.now(UTC).date().isoformat(),
            )
        )
        root.title("BaseMark · Place your stamp" + (" · Demo" if demo else ""))
        root.minsize(820, 590)
        style(root)
        brand(
            root,
            "PLACEMENT / DEMO" if demo else "PLACEMENT / EXPORT",
            PurePath(job_name).name if job_name else "Underside placement",
            f"{material} · viewed from below",
        )
        divider(root)
        body = ttk.Frame(root)
        body.pack(fill="both", expand=True, padx=28, pady=20)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        drawing = ttk.Frame(body)
        drawing.grid(row=0, column=0, sticky="nsew", padx=(0, 22))
        ttk.Label(
            drawing,
            text=f"Recommendations: text ≥ {settings.min_text_height_mm:g} mm; "
            f"edge margin ≥ {settings.margin_mm:g} mm. Managers may apply with warnings.",
            wraplength=650,
        ).pack(anchor="w", pady=(0, 10))
        self.status = ttk.Label(drawing, text="", wraplength=650, font=(FONT, 10, "bold"))
        self.status.pack(anchor="w", fill="x", pady=(0, 8))
        self.canvas = tk.Canvas(
            drawing,
            background="#ecefe9",
            highlightthickness=1,
            highlightbackground=LINE,
            cursor="hand2",
            takefocus=True,
        )
        self.canvas.pack(fill="both", expand=True)
        controls = ttk.Frame(drawing)
        controls.pack(fill="x", pady=(8, 0))
        self.island_list = ttk.Combobox(controls, state="readonly", width=38)
        self.island_list.pack(side="left")
        self.island_list.bind("<<ComboboxSelected>>", self.select_island)
        ttk.Button(controls, text="Restore stamp", command=self.restore_island).pack(side="left")
        self.layer = None
        if program is not None:
            self.layer = ttk.Combobox(
                controls,
                state="readonly",
                width=15,
                values=("Stamp outline", *(f"Layer {n}" for n in range(1, settings.layers + 2))),
            )
            self.layer.current(0)
            self.layer.pack(side="left", padx=(8, 0))
            self.layer.bind("<<ComboboxSelected>>", self.draw)
            self.original = tk.BooleanVar(value=False)
            ttk.Checkbutton(
                controls, text="Original", variable=self.original, command=self.draw
            ).pack(side="left")
        ttk.Label(
            drawing,
            text="UNDERSIDE VIEW: as you will read it from below; the G-code is mirrored "
            "automatically.\nClick a stamp to select it  •  Drag or arrow keys to move "
            "(Shift = 2 mm)  •  R rotate  •  +/− size  •  Del remove  •  Ctrl+Tab next stamp",
            font=(FONT, 9),
            foreground=MUTED,
        ).pack(anchor="w", pady=(10, 0))
        sidebar = ttk.Frame(body, width=250)
        sidebar.grid(row=0, column=1, sticky="ns")
        sidebar.grid_propagate(False)
        ttk.Label(sidebar, text="YOUR STAMP", foreground=MUTED, font=(FONT, 9, "bold")).pack(
            anchor="w"
        )
        text = self.text
        ttk.Label(sidebar, text=text, font=(FONT, 18, "bold"), wraplength=245).pack(
            anchor="w", pady=(10, 14)
        )
        for label, value in [
            ("Material", material),
            (
                "Printed ID"
                if any(key == "id" for _, key, _, _ in string.Formatter().parse(settings.template))
                else "Internal ID",
                part_id,
            ),
            ("Depth", f"{settings.layers} layers"),
            ("Suggested margin", f"{settings.margin_mm:g} mm"),
            ("Stamps", None),
        ]:
            row = ttk.Frame(sidebar)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label, foreground=MUTED).pack(side="left")
            if value is None:
                self.parts_label = ttk.Label(row, text="", font=(FONT, 10, "bold"))
                self.parts_label.pack(side="right")
            else:
                ttk.Label(row, text=value, font=(FONT, 10, "bold")).pack(side="right")
        ttk.Separator(sidebar).pack(fill="x", pady=12)
        ttk.Label(sidebar, text="Selected stamp", style="Heading.TLabel").pack(anchor="w")
        sizing = ttk.Frame(sidebar)
        sizing.pack(fill="x", pady=(8, 10))
        ttk.Button(sizing, text="−", width=3, command=lambda: self.resize(-0.5)).pack(side="left")
        self.height_label = ttk.Label(sizing, text="", anchor="center", width=10)
        self.height_label.pack(side="left", expand=True)
        ttk.Button(sizing, text="+", width=3, command=lambda: self.resize(0.5)).pack(side="right")
        actions = ttk.Frame(sidebar)
        actions.pack(fill="x", pady=(0, 8))
        actions.columnconfigure((0, 1), weight=1)
        ttk.Button(actions, text="↻ Rotate", command=self.rotate).grid(
            row=0, column=0, sticky="ew", padx=(0, 4)
        )
        self.remove_button = ttk.Button(actions, text="Remove", command=self.remove)
        self.remove_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        ttk.Button(sidebar, text="Auto place all", command=self.auto).pack(fill="x")
        ttk.Button(sidebar, text="Add stamp", command=self.add).pack(fill="x", pady=(6, 0))
        separator = tk.Frame(root, background=LINE, height=1)
        separator.pack(side="bottom", fill="x", before=body)
        footer = ttk.Frame(root)
        footer.pack(side="bottom", fill="x", padx=28, pady=18, before=separator)
        ttk.Label(
            footer,
            text="Demo only · no file or counter changes"
            if demo
            else "Sealing face or delicate part? Remove that stamp or skip the label.",
            foreground=MUTED,
        ).pack(side="left")
        self.ok = ttk.Button(
            footer,
            text="Close preview" if demo else "Apply stamp  →",
            style="Accent.TButton",
            command=self.accept,
        )
        self.ok.pack(side="right", padx=(10, 0))
        ttk.Button(footer, text="Skip label", command=self.skip).pack(side="right")
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<ButtonPress-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _: setattr(self, "drag_anchor", None))
        self.canvas.bind("<Return>", lambda _: self.accept())
        self.canvas.bind("<KP_Enter>", lambda _: self.accept())
        root.bind("<Escape>", lambda _: self.skip())
        for key in ("<Key-plus>", "<Key-equal>", "<KP_Add>"):
            self.canvas.bind(key, lambda _: self.resize(0.5))
        for key in ("<Key-minus>", "<KP_Subtract>"):
            self.canvas.bind(key, lambda _: self.resize(-0.5))
        for key in ("<Key-r>", "<Key-R>"):
            self.canvas.bind(key, lambda _: self.rotate())
        for key in ("<Key-a>", "<Key-A>"):
            self.canvas.bind(key, lambda _: self.auto())
        for key in ("<Delete>", "<BackSpace>"):
            self.canvas.bind(key, lambda _: self.remove())
        self.canvas.bind("<Control-Tab>", self.next_stamp)
        # Underside view: screen-left is +X in machine coordinates.
        for key, dx, dy in [("Left", 1, 0), ("Right", -1, 0), ("Up", 0, 1), ("Down", 0, -1)]:
            self.canvas.bind(f"<{key}>", lambda _, dx=dx, dy=dy: self.nudge(dx * 0.5, dy * 0.5))
            self.canvas.bind(f"<Shift-{key}>", lambda _, dx=dx, dy=dy: self.nudge(dx * 2, dy * 2))
        root.protocol("WM_DELETE_WINDOW", self.skip)
        center(root, 1100, 760)
        # PrusaSlicer is waiting on this window; bring it in front of the slicer.
        root.attributes("-topmost", True)
        root.lift()
        root.after(50, self.canvas.focus_force)

    @property
    def placed(self):
        """The selected stamp, or None when every stamp was removed."""
        if not self.placements:
            return None
        return self.placements[self.selected]

    @placed.setter
    def placed(self, value):
        self.placements[self.selected] = value

    def transform(self):
        left, bottom, right, top = self.bounds
        w, h = max(self.canvas.winfo_width(), 100), max(self.canvas.winfo_height(), 100)
        scale = min((w - 80) / max(right - left, 1), (h - 80) / max(top - bottom, 1))
        return scale, (left + right) / 2, (bottom + top) / 2, w / 2, h / 2

    def screen(self, x, y):
        scale, cx, cy, sx, sy = self.transform()
        return sx - (x - cx) * scale, sy - (y - cy) * scale

    def world(self, x, y):
        scale, cx, cy, sx, sy = self.transform()
        return cx - (x - sx) / scale, cy - (y - sy) / scale

    def geometry(self, geometry, fill, holes, outline="", *, tags=()):
        for poly in polygons(geometry):
            coords = [v for x, y in poly.exterior.coords for v in self.screen(x, y)]
            self.canvas.create_polygon(coords, fill=fill, outline=outline, width=1, tags=tags)
            for ring in poly.interiors:
                coords = [v for x, y in ring.coords for v in self.screen(x, y)]
                self.canvas.create_polygon(coords, fill=holes, outline=outline, width=1, tags=tags)

    def valid(self, index):
        placement = self.placements[index]
        if not placement.fits(self.surface):
            return False
        box = placement.geometry.envelope
        return not any(
            box.intersects(other.geometry.envelope)
            for n, other in enumerate(self.placements)
            if n != index
        )

    def queue_draw(self, _event=None):
        if self.redraw_pending is None:
            self.redraw_pending = self.root.after_idle(self.draw)

    def draw_static(self, w, h):
        self.canvas.delete("all")
        self.stamp_items.clear()
        self.layer_items_key = None
        for x in range(16, w, 24):
            for y in range(16, h, 24):
                self.canvas.create_oval(x, y, x + 1, y + 1, fill="#cdd6cc", outline="")
        self.geometry(self.footprint, "#d3dcd2", "#ecefe9", "#9caca0")
        self.geometry(self.surface, "#dce5d8", "#d3dcd2")
        self.geometry(self.recommended_surface, "#e4eae0", "#dce5d8")
        # The eroded region's holes are wider than the real part's holes. Restore
        # actual voids after drawing the margin band so they cannot look solid.
        for poly in polygons(self.footprint):
            for ring in poly.interiors:
                coords = [v for x, y in ring.coords for v in self.screen(x, y)]
                self.canvas.create_polygon(coords, fill="#ecefe9", outline="#9caca0")
        scale, *_ = self.transform()
        raw = max(1e-9, min(90, w / 4) / scale)
        power = 10 ** math.floor(math.log10(raw))
        distance = max(step for step in (power, 2 * power, 5 * power) if step <= raw)
        self.canvas.create_line(26, h - 28, 26 + distance * scale, h - 28, fill=INK, width=2)
        self.canvas.create_text(
            26, h - 40, text=f"{distance:g} mm", anchor="w", fill=MUTED, font=(FONT, 9)
        )
        self.canvas.addtag_all("static")

    def draw(self, _event=None):
        if self.redraw_pending is not None:
            self.root.after_cancel(self.redraw_pending)
            self.redraw_pending = None
        size = self.canvas.winfo_width(), self.canvas.winfo_height()
        if size != self.static_size:
            self.draw_static(*size)
            self.static_size = size
        diagnostic = self.layer is not None and self.layer.current() > 0
        visible_placements = () if diagnostic else self.placements
        for index in self.stamp_items.keys() - set(range(len(visible_placements))):
            self.canvas.delete(f"stamp-{index}")
            del self.stamp_items[index]
        self.canvas.delete("stamp-selection")
        for index, placement in enumerate(visible_placements):
            color = ACCENT if self.valid(index) else DANGER
            key = placement, color
            if self.stamp_items.get(index) != key:
                name = f"stamp-{index}"
                self.canvas.delete(name)
                self.geometry(placement.geometry, color, "#e4eae0", tags=(name,))
                self.stamp_items[index] = key
            if index == self.selected:
                left, bottom, right, top = placement.geometry.bounds
                a, b = self.screen(left, bottom), self.screen(right, top)
                self.canvas.create_rectangle(
                    *a, *b, outline=color, dash=(4, 3), width=1, tags=("stamp-selection",)
                )
                for x, y in [a, b, (a[0], b[1]), (b[0], a[1])]:
                    self.canvas.create_rectangle(
                        x - 3,
                        y - 3,
                        x + 3,
                        y + 3,
                        fill=BG,
                        outline=color,
                        tags=("stamp-selection",),
                    )
        problem = placement_problem(self.placements, self.surface)
        warnings = placement_warnings(
            self.placements, self.footprint, self.settings, extrusion_width=self.extrusion_width
        )
        self.height_label.configure(text=f"{self.placed.height:g} mm" if self.placed else "—")
        path_issue, affected = self.path_result() if not problem else ("", 0)
        self.parts_label.configure(text=f"{affected} of {self.parts} parts")
        self.refresh_islands()
        if diagnostic:
            self.draw_layer()
        elif self.layer_items_key is not None:
            self.canvas.delete("toolpaths")
            self.layer_items_key = None

        if not problem:
            count = len(self.placements)
            text = "✓  Fits the solid surface" if count == 1 else f"✓  All {count} stamps fit"
        elif not self.placements:
            text = "No stamps placed. Use Add stamp or Auto place all."
        elif problem == "two stamps overlap":
            text = "Stamps overlap. Move the red stamp apart."
        else:
            text = "Move the red stamp inside the solid area."
        if self.surface.is_empty:
            text = (
                "No solid area through this depth and roof. Reduce depth in Settings "
                "and export again, or export without a stamp."
            )
        if path_issue:
            problem, text = path_issue, path_issue
        if not problem and warnings:
            text = "Warning: " + " ".join(warnings)
        self.status.configure(text=text, foreground=DANGER if problem or warnings else ACCENT)
        self.ok.configure(
            text="Close preview"
            if self.demo
            else ("Apply with warnings →" if warnings and not problem else "Apply stamp →")
        )
        self.ok.configure(state="disabled" if problem else "normal")
        self.remove_button.configure(state="normal" if self.placements else "disabled")

    def path_result(self):
        if self.coverage is None:
            return "", len(self.placements)
        key = tuple(self.placements)
        if self.path_review is None or self.path_review[0] != key:
            try:
                result, count = self.coverage(self.placements)
                self.path_review = key, "", count, result
            except SafeSkip as exc:
                self.path_review = key, str(exc), 0, None
        return self.path_review[1:3]

    def draw_layer(self):
        layer = self.layer.current() - 1
        output = (
            self.path_review[3]
            if self.path_review and self.path_review[0] == tuple(self.placements)
            else None
        )
        key = layer, self.original.get(), id(output)
        if self.layer_items_key == key:
            return
        self.layer_items_key = key
        self.canvas.delete("toolpaths")
        for start, end, retained in layer_toolpaths(
            self.program, output, layer, original=self.original.get()
        ):
            self.canvas.create_line(
                *self.screen(*start),
                *self.screen(*end),
                fill="#2b6258" if retained else "#8c392d",
                dash=() if retained else (3, 2),
                tags=("toolpaths",),
            )
        self.canvas.create_text(
            26,
            20,
            anchor="w",
            text="Toolpath diagnostic · solid: extrusion · dashed: omitted · outline: part",
            tags=("toolpaths",),
            fill=INK,
            font=(FONT, 9),
        )

    def island_index(self, placement):
        envelope = placement.geometry.envelope
        return next(
            (index for index, island in enumerate(self.islands) if island.covers(envelope)), None
        )

    def refresh_islands(self):
        placed = {self.island_index(mark) for mark in self.placements}
        selection = self.island_list.current()
        values = []
        for index, island in enumerate(self.islands):
            if index in placed:
                status = "stamp placed"
            elif index in self.removed:
                status = "removed"
            elif index >= MAX_PARTS:
                status = "beyond part limit"
            elif self.surface.is_empty or not island.intersects(self.surface):
                status = "too thin" if "too thin" in self.surface_problem else "no safe surface"
            else:
                status = "unmarked or too small"
            values.append(f"Island {index + 1} · {status}")
        self.island_list.configure(values=values)
        if values:
            self.island_list.current(max(0, selection))

    def select_island(self, _event=None):
        index = self.island_list.current()
        for selected, mark in enumerate(self.placements):
            if self.island_index(mark) == index:
                self.selected = selected
                self.draw()
                break

    def restore_island(self):
        index = self.island_list.current()
        if index < 0 or index in {self.island_index(mark) for mark in self.placements}:
            return
        try:
            stamp = self.removed.get(index) or auto_place(
                self.text,
                self.surface.intersection(self.islands[index]),
                self.settings.text_height_mm,
                MIN_TEXT_HEIGHT_MM,
            )
        except SafeSkip as exc:
            self.status.configure(text=f"Island {index + 1}: {exc}", foreground=DANGER)
            return
        self.removed.pop(index, None)
        self.placements.append(stamp)
        self.selected = len(self.placements) - 1
        self.draw()

    def hit(self, x, y):
        from shapely.geometry import Point

        point = Point(x, y)
        # Prefer the selected stamp when stamps are close together.
        order = [self.selected] + [n for n in range(len(self.placements)) if n != self.selected]
        for index in order:
            if index < len(self.placements):
                if self.placements[index].geometry.envelope.buffer(2).covers(point):
                    return index
        return None

    def start_drag(self, event):
        self.canvas.focus_set()
        x, y = self.world(event.x, event.y)
        index = self.hit(x, y)
        if index is not None:
            self.selected = index
            self.drag_anchor = (x - self.placed.x, y - self.placed.y)
            self.draw()

    def drag(self, event):
        if self.drag_anchor and self.placed:
            x, y = self.world(event.x, event.y)
            self.placed = replace(self.placed, x=x - self.drag_anchor[0], y=y - self.drag_anchor[1])
            self.queue_draw()

    def nudge(self, dx, dy):
        if self.placed:
            self.placed = replace(self.placed, x=self.placed.x + dx, y=self.placed.y + dy)
            self.draw()
        return "break"

    def next_stamp(self, _event=None):
        if self.placements:
            self.selected = (self.selected + 1) % len(self.placements)
            self.draw()
        return "break"

    def resize(self, delta):
        if self.placed:
            height = min(12.0, max(MIN_TEXT_HEIGHT_MM, self.placed.height + delta))
            self.placed = replace(self.placed, height=height)
            self.draw()

    def rotate(self):
        if self.placed:
            self.placed = replace(self.placed, angle=(self.placed.angle + 90) % 360)
            self.draw()

    def remove(self):
        if self.placements:
            index = self.island_index(self.placed)
            if index is not None:
                self.removed[index] = self.placed
            del self.placements[self.selected]
            self.selected = max(0, min(self.selected, len(self.placements) - 1))
            self.draw()

    def auto(self):
        self.placements = interactive_placements(
            self.text, self.footprint, self.regions, self.settings
        )
        self.selected = 0
        self.draw()

    def add(self):
        point = (
            self.surface if not self.surface.is_empty else self.footprint
        ).representative_point()
        self.placements.append(Placement(self.text, self.settings.text_height_mm, point.x, point.y))
        self.selected = len(self.placements) - 1
        self.draw()

    def accept(self):
        if not placement_problem(self.placements, self.surface) and not self.path_result()[0]:
            self.result = None if self.demo else list(self.placements)
            self.root.destroy()

    def skip(self):
        self.result = None
        self.root.destroy()


def choose_placement(
    footprint,
    regions,
    placed,
    settings,
    material,
    part_id,
    *,
    demo=False,
    coverage=None,
    program=None,
    job_name="",
    surface_problem="",
):
    dpi_aware()
    try:
        root = tk.Tk()
    except tk.TclError:
        raise SafeSkip(
            "no display available for manager review; use auto mode for unattended exports"
        ) from None
    try:
        window = PlacementWindow(
            root,
            footprint,
            regions,
            placed,
            settings,
            material,
            part_id,
            demo=demo,
            coverage=coverage,
            program=program,
            job_name=job_name,
            surface_problem=surface_problem,
        )
        root.mainloop()
        return window.result
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def notify_skip(message: str, *, stamped: bool = False) -> None:
    """Tell an operator who expected the placement window what happened.

    PrusaSlicer on Windows does not show a post-processor's stderr, so without this
    a skipped job looks exactly like a stamped one until the part is printed.
    """
    dpi_aware()
    try:
        root = tk.Tk()
    except tk.TclError:
        return
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        from tkinter import messagebox

        if stamped:
            title = "BaseMark · Stamped, audit pending"
            text = (
                f"{message}\n\nThe G-code IS stamped. Open BaseMark Settings → Diagnostics "
                "before the next export to complete its record."
            )
        else:
            title = "BaseMark · Not stamped"
            text = (
                "This export was NOT stamped. The G-code was exported unchanged and no ID "
                f"was used.\n\nReason: {message}\n\nDetails: BaseMark Settings → Diagnostics."
            )
        messagebox.showwarning(title, text, parent=root)
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
