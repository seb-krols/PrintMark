"""Read-only access to the local CSV history. Paths from records are never executed."""

from __future__ import annotations

import csv
import io
import re
import socket
import zipfile
from datetime import datetime
from fnmatch import fnmatchcase
from pathlib import Path

from .errors import SafeSkip

LOG_FIELDS = [
    "transaction",
    "id",
    "timestamp",
    "material",
    "gcode_filename",
    "object_names",
    "computer",
    "layers",
    "text_height_mm",
    "removed_filament_mm",
    "sha256",
]


def read_log(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != LOG_FIELDS:
                raise SafeSkip(
                    "log header is incompatible; preserve it and choose a new CSV log file"
                )
            rows = list(reader)
        if any(
            None in row
            or any(value is None for value in row.values())
            or not row["id"]
            or not row["transaction"]
            for row in rows
        ):
            raise SafeSkip("audit log has incomplete records; restore its backup before stamping")
        return rows
    except (OSError, UnicodeError, csv.Error) as exc:
        raise SafeSkip(f"cannot read audit log: {exc}") from exc


def lookup_id(path: Path, part_id: str) -> list[dict[str, str]]:
    part_id = part_id.strip()
    if not part_id:
        raise SafeSkip("enter the complete printed ID, including its prefix and leading zeros")
    return [row for row in read_log(path) if row["id"] == part_id]


def _loose(part_id: str) -> tuple[str, int] | None:
    match = re.fullmatch(r"(.*?)(\d+)", part_id.strip().upper())
    return (match[1], int(match[2])) if match else None


def find_records(path: Path, query: str) -> list[dict[str, str]]:
    """Exact ID first; otherwise forgiving matches, each row tagged with how it matched.

    A worn or partly printed stamp can be searched with ? (one character) or * (any).
    """
    query = query.strip()
    if not query:
        raise SafeSkip("enter the printed ID, such as A042; use ? for an unreadable character")
    rows = read_log(path)
    if any(c in query for c in "?*"):
        pattern = query.upper()
        return [
            row | {"match": "pattern"} for row in rows if fnmatchcase(row["id"].upper(), pattern)
        ]
    exact = [row | {"match": "exact"} for row in rows if row["id"] == query]
    if exact:
        return exact
    folded = [row | {"match": "case"} for row in rows if row["id"].upper() == query.upper()]
    if folded:
        return folded
    loose = _loose(query)
    return [
        row | {"match": "zeros"} for row in rows if loose is not None and _loose(row["id"]) == loose
    ]


NOTES = {
    "pattern": "Pattern search: every ID matching the pattern is listed.",
    "case": "No exact match. Showing IDs that differ only in upper/lower case.",
    "zeros": "No exact match. Showing IDs that differ only in case or leading zeros.",
}


def local_time(timestamp: str) -> str:
    try:
        return datetime.fromisoformat(timestamp).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return "unknown"


def format_records(rows: list[dict[str, str]], limit: int = 50) -> str:
    if not rows:
        return (
            "No matching ID in this log. Check the prefix and the originating PC; "
            "use ? for a character you cannot read (for example A0?2)."
        )
    records = []
    for row in rows[:limit]:
        records.append(
            f"{row['id']} · {row['material']}\n"
            f"Exported: {local_time(row['timestamp'])} local time (UTC {row['timestamp']})\n"
            f"G-code: {row['gcode_filename']}\n"
            f"Objects: {row['object_names']}\n"
            f"Computer: {row['computer']}\n"
            f"Stamp: {row['layers']} layers, {row['text_height_mm']} mm text\n"
            f"Output SHA-256: {row['sha256']}"
        )
    notes = []
    if rows[0].get("match") in NOTES:
        notes.append(NOTES[rows[0]["match"]])
    if len(rows) > 1 and rows[0].get("match") in (None, "exact"):
        notes.append("Multiple records share this ID; investigate before identifying the part.")
    elif len(rows) > 1:
        notes.append(f"{len(rows)} records match.")
    if len(rows) > limit:
        notes.append(f"Showing the first {limit}; refine the search.")
    prefix = "\n".join(notes) + "\n\n" if notes else ""
    return prefix + "\n\n".join(records)


def backup_records(config: Path, counter: Path, log: Path, destination: Path) -> Path:
    """Write a timestamped ZIP of settings, counter and audit history. Never overwrites."""
    files = {
        "config.toml": config,
        "counter.json": counter,
        "log.csv": log,
        "last-export.json": config.parent / "last-export.json",
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, path in files.items():
            if path.is_file():
                bundle.write(path, name)
        bundle.writestr(
            "README.txt",
            "BaseMark records backup. Restore by copying files back into the BaseMark\n"
            "config folder while BaseMark and PrusaSlicer exports are closed.\n"
            "Original paths:\n" + "".join(f"  {k}: {v}\n" for k, v in files.items()),
        )
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    host = re.sub(r"[^A-Za-z0-9_-]", "_", socket.gethostname()) or "pc"
    target = destination / f"basemark-records-{host}-{stamp}.zip"
    if target.exists():
        raise SafeSkip(f"{target} already exists; try again in a second")
    from .config import atomic_write

    atomic_write(target, stream.getvalue())
    return target
