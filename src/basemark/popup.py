from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from datetime import UTC, datetime
from tkinter import ttk

from shapely import union_all

from .errors import SafeSkip
from .footprint import polygons
from .placement import (
    MIN_TEXT_HEIGHT_MM,
    Placement,
    interactive_placements,
    placement_problem,
    placement_warnings,
)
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
        self, root, footprint, regions, placed, settings, material, part_id, *, demo=False
    ):
        # regions: one safe area per labelled part (a part's area may be in pieces).
        self.regions = list(regions)
        self.root, self.footprint = root, footprint
        self.surface = union_all(self.regions)
        self.recommended_surface = self.surface.intersection(footprint.buffer(-settings.margin_mm))
        self.parts = len(list(polygons(footprint)))
        self.placements, self.settings = list(placed), settings
        self.selected = 0
        self.result = None
        self.drag_anchor = None
        self.demo = demo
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
            "Give this part an identity.",
            "A small mark on the bottom. A material you can identify long after printing.",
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
        )
        self.canvas.pack(fill="both", expand=True)
        ttk.Label(
            drawing,
            text="UNDERSIDE VIEW: as you will read it from below; the G-code is mirrored "
            "automatically.\nClick a stamp to select it  •  Drag or arrow keys to move "
            "(Shift = 2 mm)  •  R rotate  •  +/− size  •  Del remove  •  Tab next",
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
            ("Part ID", part_id),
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
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _: setattr(self, "drag_anchor", None))
        root.bind("<Return>", lambda _: self.accept())
        root.bind("<KP_Enter>", lambda _: self.accept())
        root.bind("<Escape>", lambda _: self.skip())
        for key in ("<Key-plus>", "<Key-equal>", "<KP_Add>"):
            root.bind(key, lambda _: self.resize(0.5))
        for key in ("<Key-minus>", "<KP_Subtract>"):
            root.bind(key, lambda _: self.resize(-0.5))
        for key in ("<Key-r>", "<Key-R>"):
            root.bind(key, lambda _: self.rotate())
        for key in ("<Key-a>", "<Key-A>"):
            root.bind(key, lambda _: self.auto())
        for key in ("<Delete>", "<BackSpace>"):
            root.bind(key, lambda _: self.remove())
        root.bind("<Tab>", self.next_stamp)
        # Underside view: screen-left is +X in machine coordinates.
        for key, dx, dy in [("Left", 1, 0), ("Right", -1, 0), ("Up", 0, 1), ("Down", 0, -1)]:
            root.bind(f"<{key}>", lambda _, dx=dx, dy=dy: self.nudge(dx * 0.5, dy * 0.5))
            root.bind(f"<Shift-{key}>", lambda _, dx=dx, dy=dy: self.nudge(dx * 2, dy * 2))
        root.protocol("WM_DELETE_WINDOW", self.skip)
        center(root, 1100, 760)
        # PrusaSlicer is waiting on this window; bring it in front of the slicer.
        root.attributes("-topmost", True)
        root.lift()
        root.after(50, root.focus_force)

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
        left, bottom, right, top = self.footprint.bounds
        w, h = max(self.canvas.winfo_width(), 100), max(self.canvas.winfo_height(), 100)
        scale = min((w - 80) / max(right - left, 1), (h - 80) / max(top - bottom, 1))
        return scale, (left + right) / 2, (bottom + top) / 2, w / 2, h / 2

    def screen(self, x, y):
        scale, cx, cy, sx, sy = self.transform()
        return sx - (x - cx) * scale, sy - (y - cy) * scale

    def world(self, x, y):
        scale, cx, cy, sx, sy = self.transform()
        return cx - (x - sx) / scale, cy - (y - sy) / scale

    def geometry(self, geometry, fill, holes, outline=""):
        for poly in polygons(geometry):
            coords = [v for x, y in poly.exterior.coords for v in self.screen(x, y)]
            self.canvas.create_polygon(coords, fill=fill, outline=outline, width=1)
            for ring in poly.interiors:
                coords = [v for x, y in ring.coords for v in self.screen(x, y)]
                self.canvas.create_polygon(coords, fill=holes, outline=outline, width=1)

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

    def draw(self, _event=None):
        self.canvas.delete("all")
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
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
        for index, placement in enumerate(self.placements):
            color = ACCENT if self.valid(index) else DANGER
            self.geometry(placement.geometry, color, "#e4eae0")
            left, bottom, right, top = placement.geometry.bounds
            a, b = self.screen(left, bottom), self.screen(right, top)
            if index == self.selected:
                self.canvas.create_rectangle(*a, *b, outline=color, dash=(4, 3), width=1)
                for x, y in [a, b, (a[0], b[1]), (b[0], a[1])]:
                    self.canvas.create_rectangle(x - 3, y - 3, x + 3, y + 3, fill=BG, outline=color)
        scale, *_ = self.transform()
        self.canvas.create_line(26, h - 28, 26 + 10 * scale, h - 28, fill=INK, width=2)
        self.canvas.create_text(26, h - 40, text="10 mm", anchor="w", fill=MUTED, font=(FONT, 9))
        problem = placement_problem(self.placements, self.surface)
        warnings = placement_warnings(self.placements, self.footprint, self.settings)
        self.height_label.configure(text=f"{self.placed.height:g} mm" if self.placed else "—")
        self.parts_label.configure(text=f"{len(self.placements)} of {self.parts} parts")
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
            self.draw()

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
        if not placement_problem(self.placements, self.surface):
            self.result = None if self.demo else list(self.placements)
            self.root.destroy()

    def skip(self):
        self.result = None
        self.root.destroy()


def choose_placement(footprint, regions, placed, settings, material, part_id, *, demo=False):
    dpi_aware()
    try:
        root = tk.Tk()
    except tk.TclError:
        raise SafeSkip(
            "no display available for manager review; use auto mode for unattended exports"
        ) from None
    try:
        window = PlacementWindow(
            root, footprint, regions, placed, settings, material, part_id, demo=demo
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
