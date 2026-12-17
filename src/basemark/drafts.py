"""Atomic, per-session recovery snapshots, separate from slicer project exports."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from .model3d import ModelError, Stamp
from .project3mf import MANIFEST, MAX_PACKAGE, Project, check_entries

RECOVERY = "Metadata/printmark-recovery.json"


class DraftStore:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / f"{uuid.uuid4().hex}.pmdraft"

    def save(self, project, pending):
        metadata = {"schema": 2, "filename": project.filename, "pending": pending}
        entries = project.entries | {RECOVERY: json.dumps(metadata, allow_nan=False).encode()}
        check_entries(entries)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(prefix=".draft-", dir=self.directory)
        try:
            with os.fdopen(fd, "w+b") as output:
                with ZipFile(output, "w", ZIP_DEFLATED) as archive:
                    for key, data in entries.items():
                        archive.writestr(key, data)
                if output.tell() > MAX_PACKAGE:
                    raise ModelError("Recovery snapshot exceeds the project size limit.")
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)

    def candidates(self):
        candidates = []
        for path in self.directory.glob("*.pmdraft"):
            if path == self.path or path.is_symlink():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            candidates.append((path, stat))
        return sorted(candidates, key=lambda pair: pair[1].st_mtime_ns, reverse=True)

    def latest(self):
        return next((path for path, _ in self.candidates()), None)

    def select(self, draft):
        return next((path for path, _ in self.candidates() if path.name == draft), None)

    def list(self):
        result = []
        for path, stat in self.candidates():
            info = {"id": path.name, "time": stat.st_mtime, "size": stat.st_size}
            try:
                if stat.st_size > MAX_PACKAGE:
                    raise ModelError("Snapshot exceeds the project size limit.")
                with ZipFile(path) as archive:
                    recovery = json.loads(self.read_metadata(archive, RECOVERY))
                    pending = recovery["pending"]
                    marks = (
                        json.loads(self.read_metadata(archive, MANIFEST))["marks"]
                        if MANIFEST in archive.namelist()
                        else {}
                    )
                    if not isinstance(pending, dict) or not isinstance(marks, dict):
                        raise ModelError("Invalid snapshot metadata.")
                    info["filename"] = Path(recovery["filename"]).name
                    info["marks"] = sum(mark is not None for mark in (marks | pending).values())
            except (
                BadZipFile,
                OSError,
                RuntimeError,
                ModelError,
                TypeError,
                ValueError,
                KeyError,
            ) as exc:
                info["error"] = str(exc)
            result.append(info)
        return result

    @staticmethod
    def read_metadata(archive, key):
        entry = archive.getinfo(key)
        if entry.file_size > 1_000_000:
            raise ModelError("Snapshot metadata exceeds the size limit.")
        return archive.read(entry)

    @staticmethod
    def load(path):
        with path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_size > MAX_PACKAGE:
                raise ModelError("Recovery snapshot exceeds the project size limit.")
            data = stream.read(MAX_PACKAGE + 1)
        project = Project.load(data, "recovery.3mf")
        try:
            metadata = json.loads(project.entries.pop(RECOVERY))
            if (
                set(metadata) != {"schema", "filename", "pending"}
                or type(metadata["schema"]) is not int
                or metadata["schema"] not in {1, 2}
                or not isinstance(metadata["filename"], str)
                or not isinstance(metadata["pending"], dict)
            ):
                raise ValueError("unsupported recovery format")
            pending = {}
            for object_id, raw in metadata["pending"].items():
                obj = project.object(object_id)
                if raw is None:
                    if metadata["schema"] == 1 or object_id not in project.manifest["marks"]:
                        raise ModelError("Cannot remove a missing saved mark.")
                    pending[object_id] = None
                else:
                    stamp = Stamp.from_dict(raw)
                    project.compile(obj, stamp)
                    pending[object_id] = stamp.to_json()
            project.filename = Path(metadata["filename"]).name
            return project, pending
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelError(f"Cannot recover this draft: {exc}") from exc
