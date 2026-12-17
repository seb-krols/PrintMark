from __future__ import annotations

import json
import math
import os
import re
import string
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import tomli_w

from .errors import SafeSkip


def config_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "BaseMark"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "basemark"


@dataclass(frozen=True)
class Settings:
    enabled: bool = True
    mode: str = "interactive"
    template: str = "({material})"
    text_height_mm: float = 6.0
    min_text_height_mm: float = 4.0
    layers: int = 2
    margin_mm: float = 2.0
    counter_prefix: str = ""
    counter_digits: int = 3
    counter_next: int = 1
    counter_file: str = ""
    log_file: str = ""
    material_map: dict[str, str] = field(default_factory=dict)
    label: str = ""
    stamp_all_parts: bool = True
    notify_skips: bool = True
    allowed_commands: list[str] = field(default_factory=list)

    def validate(self) -> Settings:
        if type(self.enabled) is not bool or self.mode not in {"auto", "interactive"}:
            raise SafeSkip("enabled must be true/false; mode must be auto or interactive")
        for name in ("stamp_all_parts", "notify_skips"):
            if type(getattr(self, name)) is not bool:
                raise SafeSkip(f"{name} must be true or false")
        if not isinstance(self.allowed_commands, list):
            raise SafeSkip('allowed_commands must be a list such as ["M991"]')
        from .gcode_parser import NEVER_ALLOWED

        for command in self.allowed_commands:
            if not isinstance(command, str) or not re.fullmatch(
                r"M(0|[1-9]\d{0,3})(\.\d{1,2})?", command
            ):
                raise SafeSkip(
                    f"allowed_commands entry {command!r} must be one uppercase M-code such as "
                    "M991; G-codes affect motion and cannot be allowed"
                )
            if NEVER_ALLOWED.match(command):
                raise SafeSkip(
                    f"{command} moves the printer, changes modes or selects tools; "
                    "it cannot be added to allowed_commands"
                )
        for name, low, high in [
            ("layers", 1, 3),
            ("counter_digits", 1, 12),
            ("counter_next", 1, 999_999_999_999),
        ]:
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise SafeSkip(f"{name} must be an integer from {low} to {high}")
        for name, low, high in [
            ("text_height_mm", 0.1, 12),
            ("min_text_height_mm", 0.1, 12),
            ("margin_mm", 0, 20),
        ]:
            value = getattr(self, name)
            if (
                type(value) not in (float, int)
                or not math.isfinite(value)
                or not low <= value <= high
            ):
                raise SafeSkip(f"{name} must be a finite number from {low} to {high}")
        if self.mode == "auto" and self.min_text_height_mm > self.text_height_mm:
            raise SafeSkip("minimum text height must not exceed text height")
        for name in ("template", "counter_prefix", "counter_file", "log_file", "label"):
            if not isinstance(getattr(self, name), str):
                raise SafeSkip(f"{name} must be text")
        if not re.fullmatch(r"[A-Za-z0-9_-]{0,12}", self.counter_prefix):
            raise SafeSkip(
                "prefix must contain at most 12 letters, numbers, underscores or hyphens"
            )
        if not isinstance(self.material_map, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in self.material_map.items()
        ):
            raise SafeSkip("material_map must map text keys to text values")
        try:
            placeholders = set()
            literal_size = 0
            for literal, key, spec, conv in string.Formatter().parse(self.template):
                if any(not 32 <= ord(char) <= 126 for char in literal):
                    raise SafeSkip("label template literals must be printable ASCII")
                literal_size += len(literal)
                literal_size += {
                    "material": 1,
                    "date": 10,
                    "id": self.counter_digits + len(self.counter_prefix),
                    "prefix": len(self.counter_prefix),
                }.get(key, 0)
                if key is not None:
                    placeholders.add(key)
                if key is not None and (
                    key not in {"material", "id", "date", "prefix"} or spec or conv
                ):
                    raise ValueError("only {material}, {id}, {date}, {prefix} are supported")
        except ValueError as exc:
            raise SafeSkip(f"invalid template: {exc}") from exc
        if literal_size > 80:
            raise SafeSkip("the label template already exceeds 80 characters at minimum length")
        from .text_geom import validate_label

        for value in self.material_map.values():
            validate_label(value)
        if "material" not in placeholders:
            raise SafeSkip("template must include {material}; {id} is optional")
        return self

    def paths(self, directory: Path) -> tuple[Path, Path]:
        def resolve(value: str, fallback: str) -> Path:
            # %LOCALAPPDATA%\BaseMark\counter.json and ~/... both work.
            p = Path(os.path.expandvars(value)).expanduser() if value else Path(fallback)
            return p if p.is_absolute() else directory / p

        return resolve(self.counter_file, "counter.json"), resolve(self.log_file, "log.csv")


ALIASES = {"size": "text_height_mm", "margin": "margin_mm", "prefix": "counter_prefix"}
NOTE_KEYS = {
    "enabled",
    "mode",
    "layers",
    "size",
    "margin",
    "template",
    "label",
    "text_height_mm",
    "min_text_height_mm",
    "margin_mm",
}


def notes_overrides(notes: str) -> dict:
    result = {}
    if notes.startswith('"'):
        try:
            notes = json.loads(notes, strict=False)
        except ValueError:
            # PrusaSlicer's C-style escaping is close to, but not exactly, JSON.
            # Notes are free text; an unusual character must not block the export.
            notes = notes[1:-1] if notes.endswith('"') and len(notes) > 1 else notes[1:]
            notes = notes.replace('\\"', '"').replace("\\\\", "\\")
        if not isinstance(notes, str):
            raise SafeSkip("filament notes must describe a single material")
    # PrusaSlicer serializes newlines as literal backslash-n in some versions.
    for line in notes.replace("\\n", "\n").splitlines():
        if not line.strip().lower().startswith("basemark:"):
            continue
        for item in line.split(":", 1)[1].split(";"):
            if not item.strip():
                continue
            key, sep, value = item.strip().partition("=")
            if not sep or key not in NOTE_KEYS:
                raise SafeSkip(f"unknown filament-note setting: {key}")
            key = ALIASES.get(key, key)
            value = value.strip()
            try:
                if key == "enabled":
                    if value.lower() not in ("true", "false"):
                        raise ValueError("use true or false")
                    result[key] = value.lower() == "true"
                elif key == "layers":
                    result[key] = int(value)
                elif key in {"text_height_mm", "min_text_height_mm", "margin_mm"}:
                    result[key] = float(value)
                else:
                    result[key] = value
            except ValueError as exc:
                raise SafeSkip(f"invalid filament-note setting {key}: {value}") from exc
    return result


class PilotConfiguration(SafeSkip):
    """The separate 0.9.x installation owns these settings and records."""


PILOT_KEYS = {"config_version", "notify", "every_part", "warn_unstamped"}


def protect_pilot(config: Path, settings: Settings, extra=()):
    pilot = config_dir() / "config.toml"
    if not pilot.is_file():
        return
    try:
        foreign = tomllib.loads(pilot.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        # Settings belonging to older releases can be unreadable. Keep
        # their known default storage paths reserved even without a prefix.
        foreign = None
    if foreign is None and config.resolve() == pilot.resolve():
        return
    if foreign is not None and not (foreign.keys() & PILOT_KEYS):
        return
    known = foreign or {}
    prefix = known.get("counter_prefix", "")
    owned = {
        key: known[key] for key in ("counter_file", "log_file") if isinstance(known.get(key), str)
    }
    counter, log = Settings(**owned).paths(pilot.parent)
    reserved = [pilot, counter, log, Path(str(counter) + ".lock"), Path(str(log) + ".lock")]
    paths = (config, *settings.paths(config.parent), *extra)
    for path in paths:
        for entry in reserved:
            try:
                shared = path.resolve() == entry.resolve() or path.samefile(entry)
            except FileNotFoundError:
                shared = False
            if shared:
                raise PilotConfiguration(
                    f"{entry} belongs to the separate BaseMark 0.9.x pilot. "
                    "Use a separate preview configuration and records."
                )
    if foreign is not None and settings.counter_prefix == prefix:
        raise PilotConfiguration(
            "The preview prefix matches the separate BaseMark 0.9.x pilot. "
            "Use a different prefix and separate records for preview work."
        )


def load_settings(path: Path, notes: str = "", overrides: dict | None = None) -> Settings:
    data = {}
    if path.exists():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SafeSkip(f"cannot read config {path}: {exc}") from exc
    if data.keys() & PILOT_KEYS:
        raise PilotConfiguration(
            f"{path} belongs to the separate BaseMark 0.9.x pilot. Open it with that release. "
            "The preview does not migrate the pilot settings or numbering series."
        )
    unknown = data.keys() - {f.name for f in fields(Settings)}
    if unknown:
        raise SafeSkip(f"unknown config keys: {', '.join(sorted(unknown))}")
    data.update(notes_overrides(notes))
    data.update({k: v for k, v in (overrides or {}).items() if v is not None})
    settings = Settings(**data).validate()
    protect_pilot(path, settings)
    return settings


def replace_file(source: str, target: Path, *, attempts: int = 20) -> None:
    """os.replace, retried briefly on Windows.

    Antivirus scanners, search indexers and backup tools commonly hold a just-written
    file for a fraction of a second, which makes MoveFileEx fail with access denied.
    A file genuinely held open (for example a CSV open in Excel) still fails after
    about two seconds and is reported to the operator.
    """
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == attempts - 1:
                raise
            time.sleep(0.1)


def atomic_write(path: Path, data: bytes, *, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(name, mode)
        replace_file(name, path)
        if os.name != "nt":
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def save_settings(path: Path, settings: Settings) -> None:
    protect_pilot(path, settings)
    atomic_write(path, tomli_w.dumps(asdict(settings.validate())).encode("utf-8"))


def is_network_path(path: Path) -> bool:
    """True for UNC paths and mapped network drives on Windows."""
    if os.name != "nt":
        return False
    text = str(path)
    if text.startswith(("\\\\", "//")):
        return True
    drive = os.path.splitdrive(text)[0]
    if not drive:
        return False
    import ctypes

    drive_remote = 4
    return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == drive_remote


def require_local_storage(config: Path, settings: Settings) -> None:
    """The counter lock and atomic replacement are only qualified on local disks.

    Roaming profiles and folder redirection can silently put %APPDATA% on a server.
    """
    for path in settings.paths(config.parent):
        if is_network_path(path):
            raise SafeSkip(
                f"{path} is on a network drive; set the counter and log files to a local "
                "disk, for example %LOCALAPPDATA%\\BaseMark\\counter.json (see INSTALL.md)"
            )


def validate_paths(config: Path, settings: Settings, *extra: Path | None) -> None:
    """Locks are files too: creating one must never truncate input or another store."""
    counter, log = settings.paths(config.parent)
    paths = [
        config,
        counter,
        log,
        Path(str(counter) + ".lock"),
        Path(str(log) + ".lock"),
        config.parent / "last-export.json",
        config.parent / "last-export.json.lock",
    ]
    paths.extend(path for path in extra if path is not None)
    protect_pilot(config, settings, paths)
    resolved = [path.resolve() for path in paths]
    if len(set(resolved)) != len(resolved):
        raise SafeSkip("input, config, counter, log, locks and reports must use different paths")
    # resolve() detects symlinks, but two names can still be hard links to one file.
    identities = set()
    for path in resolved:
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        identity = (stat.st_dev, stat.st_ino)
        if identity in identities:
            raise SafeSkip(
                "input, config, counter, log, locks and reports must use different paths"
            )
        identities.add(identity)
