"""Atomic, per-session recovery snapshots, separate from slicer project exports."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .model3d import ModelError, Stamp, compile_stamp
from .project3mf import MAX_PACKAGE, Project

RECOVERY = "Metadata/printmark-recovery.json"


class DraftStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / f"{uuid.uuid4().hex}.pmdraft"

    def save(self, project, pending):
        metadata = {"schema": 1, "filename": project.filename, "pending": pending}
        entries = project.entries | {RECOVERY: json.dumps(metadata, allow_nan=False).encode()}
        if sum(map(len, entries.values())) > MAX_PACKAGE:
            raise ModelError("Recovery snapshot exceeds the project size limit.")
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(prefix=".draft-", dir=self.directory)
        try:
            with os.fdopen(fd, "w+b") as output:
                with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                    for key, data in entries.items():
                        archive.writestr(key, data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)

    def latest(self):
        candidates = [p for p in self.directory.glob("*.pmdraft") if p != self.path]
        return max(candidates, key=lambda p: p.stat().st_mtime_ns, default=None)

    @staticmethod
    def load(path):
        if path.stat().st_size > MAX_PACKAGE:
            raise ModelError("Recovery snapshot exceeds the project size limit.")
        project = Project.load(path.read_bytes(), "recovery.3mf")
        try:
            metadata = json.loads(project.entries.pop(RECOVERY))
            if (
                set(metadata) != {"schema", "filename", "pending"}
                or type(metadata["schema"]) is not int
                or metadata["schema"] != 1
                or not isinstance(metadata["filename"], str)
                or not isinstance(metadata["pending"], dict)
            ):
                raise ValueError("unsupported recovery format")
            pending = {}
            for object_id, raw in metadata["pending"].items():
                obj = project.object(object_id)
                stamp = Stamp.from_dict(raw)
                compile_stamp(obj.mesh, stamp)
                pending[object_id] = stamp.to_json()
            project.filename = Path(metadata["filename"]).name
            return project, pending
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelError(f"Cannot recover this draft: {exc}") from exc


def scene(project, pending):
    data = project.to_json() if project else {"objects": []}
    data["marks"] = data.get("marks", {}) | {
        object_id: {"stamp": stamp} for object_id, stamp in pending.items()
    }
    return data
