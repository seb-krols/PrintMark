from __future__ import annotations

import json
import os
import subprocess
import sys
import tkinter as tk
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .audit import backup_records, find_records, format_records
from .config import (
    PilotConfiguration,
    Settings,
    atomic_write,
    config_dir,
    load_settings,
    require_local_storage,
    save_settings,
    validate_paths,
)
from .counter import Counter
from .diagnostics import read_report
from .errors import SafeSkip
from .ui_common import ACCENT, FONT, MUTED, brand, center, dpi_aware, style


class SettingsWindow:
    def __init__(self, root, path: Path):
        self.root, self.path = root, path
        try:
            self.settings = load_settings(path)
        except SafeSkip as exc:
            self.settings_error(exc)
            return
        self.values = {}
        root.title("BaseMark · Lab settings")
        root.minsize(720, 650)
        style(root)
        brand(
            root,
            "LAB SETTINGS",
            "Material identity, printed in.",
            "Set it once. Every export carries your lab’s material and part ID.",
        )
        # Reserve actions before the expanding notebook, including on small screens.
        footer = ttk.Frame(root)
        footer.pack(side="bottom", fill="x", padx=28, pady=18)
        self.feedback = ttk.Label(footer, text="Settings stay on this computer.", foreground=MUTED)
        self.feedback.pack(side="left")
        ttk.Button(footer, text="Save settings  →", style="Accent.TButton", command=self.save).pack(
            side="right"
        )
        ttk.Button(footer, text="Close", command=root.destroy).pack(side="right", padx=10)
        ttk.Separator(root).pack(side="bottom", fill="x")
        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, padx=28, pady=(4, 20))
        general, identity, integration, diagnostics, records = (
            ttk.Frame(notebook, padding=20) for _ in range(5)
        )
        for name, panel in [
            ("Stamp", general),
            ("Identity & records", identity),
            ("PrusaSlicer setup", integration),
            ("Diagnostics", diagnostics),
            ("Find part", records),
        ]:
            notebook.add(panel, text=name)
            panel.columnconfigure(1, weight=1)
        self.values["enabled"] = tk.BooleanVar(value=self.settings.enabled)
        ttk.Checkbutton(
            general, text="Stamp exported prints", variable=self.values["enabled"]
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 15))
        self.field(general, 1, "mode", "Placement mode", choices=["interactive", "auto"])
        self.field(general, 2, "text_height_mm", "Text height (mm)")
        self.field(general, 3, "min_text_height_mm", "Recommended minimum text (mm)")
        self.field(general, 4, "layers", "Depth (layers)", choices=["1", "2", "3"])
        self.field(general, 5, "margin_mm", "Recommended edge margin (mm)")
        self.field(general, 6, "template", "Label template")
        ttk.Label(
            general,
            text="Available: {material}, {id}, {date}, {prefix}\n"
            "Default: ({material}). Add {id} to print numbering (including the prefix).\n"
            "Height and margin recommendations warn in interactive mode; auto mode follows them.",
            foreground=MUTED,
            wraplength=560,
        ).grid(row=7, column=0, columnspan=2, sticky="w", pady=(14, 8))
        for row, key, text in [
            (8, "stamp_all_parts", "Stamp every separate part on the plate (same ID on each)"),
            (9, "notify_skips", "Explain skipped exports in a pop-up (interactive mode)"),
        ]:
            self.values[key] = tk.BooleanVar(value=getattr(self.settings, key))
            ttk.Checkbutton(general, text=text, variable=self.values[key]).grid(
                row=row, column=0, columnspan=2, sticky="w", pady=4
            )
        self.field(identity, 0, "counter_prefix", "Computer prefix")
        self.field(identity, 1, "counter_digits", "ID digits")
        self.field(identity, 2, "counter_next", "Next ID number")
        self.update_next(self.read_next())
        self.field(identity, 3, "counter_file", "Counter file")
        self.field(identity, 4, "log_file", "CSV log file")
        self.field(identity, 5, "material_map", "Material aliases (JSON)")
        self.values["material_map"].set(json.dumps(self.settings.material_map))
        ttk.Label(
            identity,
            text="Use a unique prefix for each PC, such as A or B.\n"
            "Empty file paths use this config folder. Keep counters on a local disk.\n"
            "The counter can move forward; start a new counter file to restart numbering.",
            foreground=MUTED,
            wraplength=580,
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(16, 0))
        records_actions = ttk.Frame(identity)
        records_actions.grid(row=7, column=0, columnspan=2, sticky="w", pady=(16, 0))
        ttk.Button(records_actions, text="Back up records…", command=self.backup).pack(side="left")
        ttk.Button(records_actions, text="Open records folder", command=self.open_folder).pack(
            side="left", padx=10
        )
        ttk.Button(records_actions, text="Advance Next ID…", command=self.advance).pack(side="left")
        self.example = ttk.Label(general, foreground=MUTED, wraplength=550)
        self.example.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 0))
        for key in ("template", "counter_next", "counter_digits", "counter_prefix"):
            self.values[key].trace_add("write", lambda *_: self.show_example())
        self.show_example()
        self.integration(integration)
        self.diagnostics(diagnostics)
        self.records(records)
        center(root, 860, 760)

    def settings_error(self, error):
        self.root.title("BaseMark · Settings unavailable")
        style(self.root)
        panel = ttk.Frame(self.root, padding=24)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Settings could not be read", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(panel, text=f"{self.path}\n{error}", wraplength=580).pack(anchor="w", pady=12)
        if self.path.is_file():
            ttk.Button(panel, text="Copy settings to backup…", command=self.copy_bad_settings).pack(
                anchor="w", pady=4
            )
            if not isinstance(error, PilotConfiguration):
                ttk.Button(
                    panel, text="Repair from a valid settings file…", command=self.repair
                ).pack(anchor="w", pady=4)
        ttk.Button(panel, text="Close", command=self.root.destroy).pack(anchor="w", pady=10)
        center(self.root, 660, 300)

    def copy_bad_settings(self):
        backup = filedialog.asksaveasfilename(parent=self.root, initialfile="config.backup.toml")
        if not backup:
            return
        try:
            original = self.path.read_bytes()
            with Path(backup).open("xb") as stream:
                stream.write(original)
            return original
        except OSError as exc:
            messagebox.showerror("Backup failed", str(exc), parent=self.root)

    def repair(self):
        replacement = filedialog.askopenfilename(parent=self.root, title="Choose valid settings")
        if not replacement:
            return
        try:
            selected = Path(replacement)
            candidate = selected.read_bytes()
            load_settings(selected)
            if selected.read_bytes() != candidate:
                raise SafeSkip("The replacement changed during validation.")
            if not messagebox.askyesno(
                "Repair settings",
                "Back up and replace the unreadable settings file?",
                parent=self.root,
            ):
                return
            original = self.copy_bad_settings()
            if original is None:
                return
            if self.path.read_bytes() != original:
                raise SafeSkip("Settings changed during repair. Open Settings again.")
            atomic_write(self.path, candidate)
            for widget in self.root.winfo_children():
                widget.destroy()
            self.__init__(self.root, self.path)
        except (OSError, SafeSkip) as exc:
            messagebox.showerror("Repair failed", str(exc), parent=self.root)

    def update_next(self, value):
        self.displayed_next = str(value)
        self.values["counter_next"].set(self.displayed_next)

    def show_example(self):
        try:
            prefix = self.values["counter_prefix"].get()
            part_id = prefix + str(int(self.values["counter_next"].get())).zfill(
                min(12, int(self.values["counter_digits"].get()))
            )
            label = (
                self.values["template"]
                .get()
                .format(material="PETG", id=part_id, prefix=prefix, date=date.today().isoformat())
            )
            self.example.configure(text=f"Example label · {label[:80]}")
        except (ValueError, KeyError, IndexError, AttributeError):
            self.example.configure(text="Enter a valid label template for a sample.")

    def advance(self):
        try:
            saved = load_settings(self.path)
            if any(
                self.values[key].get() != getattr(saved, key)
                for key in ("counter_file", "log_file", "counter_prefix")
            ):
                raise SafeSkip(
                    "Save the numbering series and record paths before advancing Next ID."
                )
            desired = int(self.values["counter_next"].get())
            if not 1 <= desired <= 999_999_999_999:
                raise SafeSkip("Next ID is outside the supported range.")
            if not messagebox.askyesno(
                "Advance Next ID",
                f"Advance the saved numbering series to {desired}?",
                parent=self.root,
            ):
                return
            validate_paths(self.path, saved)
            require_local_storage(self.path, saved)
            counter_path, _ = saved.paths(self.path.parent)
            with Counter(counter_path, saved.counter_next, recover=False) as counter:
                counter.reset(desired)
                self.update_next(counter.next)
            self.feedback.configure(text=f"Next ID advanced to {desired}.", foreground=ACCENT)
        except (OSError, ValueError, SafeSkip) as exc:
            messagebox.showerror("Next ID unchanged", str(exc), parent=self.root)

    def read_next(self) -> int:
        counter_path, _ = self.settings.paths(self.path.parent)
        validate_paths(self.path, self.settings)
        try:
            with Counter(counter_path, self.settings.counter_next, recover=False) as counter:
                return counter.next
        except SafeSkip:
            # An export window holds the lock. Show the stored value read-only.
            try:
                stored = json.loads(counter_path.read_text(encoding="utf-8"))["next"]
                return max(int(stored), self.settings.counter_next)
            except (OSError, ValueError, KeyError, TypeError):
                return self.settings.counter_next

    def backup(self):
        folder = filedialog.askdirectory(parent=self.root, title="Save BaseMark records to…")
        if not folder:
            return
        try:
            settings = load_settings(self.path)
            counter_path, log = settings.paths(self.path.parent)
            with Counter(counter_path, settings.counter_next, recover=False):
                target = backup_records(self.path, counter_path, log, Path(folder))
            messagebox.showinfo("Records saved", f"Saved {target}", parent=self.root)
        except Exception as exc:
            messagebox.showerror("Backup failed", str(exc), parent=self.root)

    def open_folder(self):
        folder = self.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(folder)
            else:
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([opener, str(folder)])
        except OSError as exc:
            messagebox.showerror("Cannot open folder", f"{folder}\n{exc}", parent=self.root)

    def records(self, panel):
        ttk.Label(panel, text="Find a printed part", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            panel,
            text="Enter the ID printed on the part, such as A042. Use ? for a character you\n"
            "cannot read (A0?2). Searches the CSV in your saved settings; no ID is used.",
            foreground=MUTED,
        ).pack(anchor="w", pady=(8, 16))
        row = ttk.Frame(panel)
        row.pack(fill="x")
        self.lookup_value = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.lookup_value)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _: self.find_part())
        ttk.Button(row, text="Find part", command=self.find_part).pack(side="right", padx=(10, 0))
        result = ttk.Frame(panel)
        result.pack(fill="both", expand=True, pady=(16, 0))
        self.lookup_result = tk.Text(
            result, height=12, width=50, wrap="word", font=(FONT, 10), state="disabled"
        )
        scroll = ttk.Scrollbar(result, orient="vertical", command=self.lookup_result.yview)
        scroll.pack(side="right", fill="y")
        self.lookup_result.configure(yscrollcommand=scroll.set)
        self.lookup_result.pack(side="left", fill="both", expand=True)

    def find_part(self):
        try:
            settings = load_settings(self.path)
            _, log = settings.paths(self.path.parent)
            result = format_records(find_records(log, self.lookup_value.get()))
        except Exception as exc:
            result = f"Could not search the log: {exc}"
        self.lookup_result.configure(state="normal")
        self.lookup_result.delete("1.0", "end")
        self.lookup_result.insert("1.0", result)
        self.lookup_result.configure(state="disabled")

    def field(self, parent, row, key, label, choices=None):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 25), pady=6)
        variable = tk.StringVar(value=str(getattr(self.settings, key)))
        self.values[key] = variable
        if choices:
            entry = ttk.Combobox(parent, textvariable=variable, values=choices, state="readonly")
        else:
            entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=row, column=1, sticky="ew", pady=6)

    def integration(self, panel):
        ttk.Label(panel, text="01 / Choose plain G-code", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            panel,
            text="In PrusaSlicer, use Expert mode and turn off binary G-code.\n"
            "Disable arc fitting for this first release.",
            foreground=MUTED,
        ).pack(anchor="w", pady=(7, 22))
        ttk.Label(panel, text="02 / Connect the post-processor", style="Heading.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            panel,
            text="Print Settings → Output options → Post-processing scripts",
            foreground=MUTED,
        ).pack(anchor="w", pady=(7, 10))
        executable = Path(sys.executable)
        if getattr(sys, "frozen", False) and executable.name.lower() == "basemark-desktop.exe":
            executable = executable.with_name("basemark.exe")
        command = (
            f'"{executable}"' if getattr(sys, "frozen", False) else f'"{executable}" -m basemark'
        )
        if self.path != config_dir() / "config.toml":
            command += f' --config "{self.path}"'
        self.hook = tk.StringVar(value=command)
        ttk.Entry(panel, textvariable=self.hook, state="readonly").pack(fill="x")
        ttk.Button(panel, text="Copy command", command=self.copy).pack(anchor="w", pady=10)
        ttk.Label(panel, text="03 / Try a small coupon", style="Heading.TLabel").pack(
            anchor="w", pady=(10, 0)
        )
        ttk.Label(
            panel,
            text="Export, place the stamp, then inspect the exported file in G-code Viewer.\n"
            "Validate readability and adhesion on your lab’s sheets before wider use.",
            foreground=MUTED,
        ).pack(anchor="w", pady=(7, 16))
        ttk.Label(panel, text="Advanced / extra allowed M-codes", style="Heading.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            panel,
            text="Only for a reviewed printer profile whose check reports an unsupported\n"
            "non-motion M-code. Comma separated, e.g. M991. Leave empty normally.",
            foreground=MUTED,
        ).pack(anchor="w", pady=(7, 6))
        self.values["allowed_commands"] = tk.StringVar(
            value=", ".join(self.settings.allowed_commands)
        )
        ttk.Entry(panel, textvariable=self.values["allowed_commands"]).pack(fill="x")
        ttk.Label(
            panel,
            text=f"CONFIG FILE\n{self.path}",
            foreground=ACCENT,
            wraplength=650,
            font=(FONT, 9),
        ).pack(anchor="w", pady=(14, 0))

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.hook.get())
        self.feedback.configure(text="PrusaSlicer command copied.", foreground=ACCENT)

    def diagnostics(self, panel):
        heading = ttk.Frame(panel)
        heading.pack(fill="x")
        ttk.Label(heading, text="Last export", style="Heading.TLabel").pack(side="left")
        ttk.Button(heading, text="Refresh", command=self.refresh_report).pack(side="right")
        report = ttk.Frame(panel)
        report.pack(fill="x", pady=(8, 8))
        self.last_export = tk.Text(report, height=5, width=50, wrap="word", font=(FONT, 9))
        scroll = ttk.Scrollbar(report, orient="vertical", command=self.last_export.yview)
        scroll.pack(side="right", fill="y")
        self.last_export.configure(yscrollcommand=scroll.set)
        self.last_export.pack(side="left", fill="x", expand=True)
        self.refresh_report()
        ttk.Separator(panel).pack(fill="x", pady=10)
        ttk.Label(panel, text="Check a profile without printing", style="Heading.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            panel,
            text="Choose an unstamped PrusaSlicer export. Uses your saved settings.\n"
            "This check does not edit G-code or consume an ID.",
            foreground=MUTED,
        ).pack(anchor="w", pady=8)
        ttk.Button(panel, text="Check G-code…", command=self.check_file).pack(anchor="w")
        ttk.Separator(panel).pack(fill="x", pady=10)
        ttk.Label(panel, text="Recover an interrupted export", style="Heading.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            panel,
            text="If the temporary file is gone, select the surviving stamped export.\n"
            "Recovery requires an exact content match and never modifies the selected file.",
            foreground=MUTED,
        ).pack(anchor="w", pady=8)
        ttk.Button(panel, text="Recover from exported G-code…", command=self.recover_file).pack(
            anchor="w"
        )

    def refresh_report(self):
        self.last_export.configure(state="normal")
        self.last_export.delete("1.0", "end")
        self.last_export.insert("1.0", read_report(self.path))
        self.last_export.configure(state="disabled")

    def check_file(self):
        selected = filedialog.askopenfilename(
            parent=self.root, filetypes=[("G-code", "*.gcode"), ("All files", "*")]
        )
        if not selected:
            return
        from .service import process

        try:
            self.root.configure(cursor="watch")
            self.root.update_idletasks()
            outcome = process(Path(selected), self.path, {}, {}, dry_run=True)
            messagebox.showinfo("Profile check", outcome.message, parent=self.root)
        except Exception as exc:
            messagebox.showwarning("Profile would be skipped", str(exc), parent=self.root)
        finally:
            self.root.configure(cursor="")

    def recover_file(self):
        selected = filedialog.askopenfilename(
            parent=self.root, filetypes=[("G-code", "*.gcode"), ("All files", "*")]
        )
        if not selected:
            return
        try:
            settings = load_settings(self.path)
            validate_paths(self.path, settings, Path(selected))
            counter_path, _ = settings.paths(self.path.parent)
            with Counter(counter_path, settings.counter_next, recover=False) as counter:
                counter.recover_from(Path(selected))
                self.update_next(counter.next)
            messagebox.showinfo(
                "Recovery complete",
                "Audit recorded and counter advanced. G-code was not changed.",
                parent=self.root,
            )
        except Exception as exc:
            messagebox.showerror("Recovery could not complete", str(exc), parent=self.root)

    def save(self):
        try:
            if self.values["counter_next"].get() != self.displayed_next:
                raise SafeSkip("Use Advance Next ID to change the counter separately.")
            data = asdict(self.settings)
            for key, variable in self.values.items():
                value = variable.get()
                if key == "counter_next":
                    continue
                if key in {"layers", "counter_digits"}:
                    value = int(value)
                elif key in {"text_height_mm", "min_text_height_mm", "margin_mm"}:
                    value = float(value)
                elif key == "material_map":
                    value = json.loads(value)
                elif key == "allowed_commands":
                    value = [c.strip().upper() for c in value.replace(";", ",").split(",")]
                    value = [c for c in value if c]
                data[key] = value
            settings = Settings(**data).validate()
            counter_path, _ = settings.paths(self.path.parent)
            validate_paths(self.path, settings)
            require_local_storage(self.path, settings)
            old_counter, old_log = self.settings.paths(self.path.parent)
            if counter_path != old_counter:
                if settings.counter_prefix == self.settings.counter_prefix and (
                    old_counter.exists() or old_log.exists()
                ):
                    raise SafeSkip("Choose a distinct prefix for the new counter file.")
                with Counter(old_counter, self.settings.counter_next, recover=False) as old:
                    if old.state.get("pending"):
                        raise SafeSkip(
                            "Resolve the pending audit before changing the counter path."
                        )
                settings = replace(settings, counter_next=1)
            with Counter(counter_path, settings.counter_next, recover=False) as counter:
                save_settings(self.path, settings)
                self.update_next(counter.next)
            self.settings = settings
            self.feedback.configure(text="Saved. Applies to your next export.", foreground=ACCENT)
        except Exception as exc:
            messagebox.showerror("Settings could not be saved", str(exc), parent=self.root)


def open_settings(path: Path):
    dpi_aware()
    root = tk.Tk()
    try:
        SettingsWindow(root, path)
        root.mainloop()
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
