"""Local, offline companion editor. The HTTP interface never accepts filesystem paths."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import webbrowser
from dataclasses import asdict, dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import __version__
from .config import config_dir
from .drafts import DraftStore
from .model3d import MAX_STL_BYTES, Mesh, ModelError, Stamp, fit_height
from .project3mf import MAX_PACKAGE, Project

MAX_DEFINITION_BYTES = 1_000_000

ASSETS = Path(__file__).parent / "assets" / "editor3d"
ASSET_TYPES = {
    "index.html": "text/html; charset=utf-8",
    "editor.js": "text/javascript",
    "editor-api.js": "text/javascript",
    "editor-form.js": "text/javascript",
    "editor-state.js": "text/javascript",
    "editor-viewport.js": "text/javascript",
    "style.css": "text/css",
    "vendor/three.module.min.js": "text/javascript",
    "vendor/three.core.min.js": "text/javascript",
    "vendor/OrbitControls.js": "text/javascript",
    "vendor/THREE-LICENSE.txt": "text/plain; charset=utf-8",
}


def demo_project():
    points = (
        (0, 0, 0),
        (60, 0, 0),
        (60, 40, 0),
        (0, 40, 0),
        (0, 0, 30),
        (60, 0, 30),
        (60, 40, 30),
        (0, 40, 30),
    )
    faces = (
        (0, 2, 1),
        (0, 3, 2),
        (4, 5, 6),
        (4, 6, 7),
        (0, 1, 5),
        (0, 5, 4),
        (1, 2, 6),
        (1, 6, 5),
        (2, 3, 7),
        (2, 7, 6),
        (3, 0, 4),
        (3, 4, 7),
    )
    project = Project.from_mesh(Mesh(points, faces).validated(), "demo-block.stl")
    project.demo = True
    return project


@dataclass
class WorkingMark:
    base: dict | None
    accepted: dict | None
    warnings: tuple = ()
    error: str | None = None
    validation_revision: int | None = None

    @property
    def action(self):
        if self.accepted == self.base:
            return "keep" if self.base is not None else "absent"
        return "replace" if self.accepted is not None else "remove"

    @property
    def confirmation_required(self):
        return self.action == "keep" and self.base.get("text_mode") is None

    def intent(self):
        return {"action": self.action, "stamp": self.accepted}

    def summary(self):
        return self.intent() | {
            "warnings": self.warnings,
            "error": self.error,
            "confirmation_required": self.confirmation_required,
            "validation_revision": self.validation_revision,
            "dirty": self.action in {"replace", "remove"} or self.error is not None,
        }


def mark_needs_confirmation(mark, stamp):
    return mark.confirmation_required and not stamp.material_confirmed


class RevisionConflict(ModelError):
    pass


class EditorBusy(ModelError):
    pass


class EditorServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address=("127.0.0.1", 0), project=None, recovery_dir=None, pending=None):
        super().__init__(address, EditorHandler)
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.checkpoint_lock = threading.Lock()
        self.geometry = threading.BoundedSemaphore(1)
        self.drafts = DraftStore(recovery_dir) if recovery_dir else None
        self.revision = 0
        self.open(project, pending or {}, recovered=pending is not None)

    @staticmethod
    def working_marks(project, pending):
        marks = {}
        if project:
            for obj in project.objects:
                base = project.manifest["marks"].get(obj.id, {}).get("stamp")
                accepted = pending.get(obj.id, base)
                record = WorkingMark(base, accepted)
                if accepted is not None:
                    try:
                        compiled = project.compile(obj, Stamp.from_dict(accepted))
                        record.warnings = compiled.warnings
                    except ModelError as exc:
                        record.error = str(exc)
                marks[obj.id] = record
        return marks

    def open(self, project, pending, *, recovered=False):
        self.publish(project, self.working_marks(project, pending), recovered=recovered)

    def publish(self, project, marks, *, recovered=False):
        self.project, self.marks = project, marks
        self.generation = secrets.token_urlsafe(16)
        self.revision += 1
        for mark in marks.values():
            if mark.error is None:
                mark.validation_revision = self.revision
        self.reviewed = None
        self.candidate = None
        self.recovery_error = None
        self.recovery_status = "saved locally" if recovered else "no local checkpoint"
        if self.drafts:
            self.drafts = DraftStore(self.drafts.directory)

    def version(self):
        return {"generation": self.generation, "revision": self.revision}

    def require_version(self, request):
        if type(request.get("revision")) is not int or self.version() != {
            key: request.get(key) for key in self.version()
        }:
            raise RevisionConflict(
                "The draft changed in another action. Reload the editor to continue."
            )

    def summary(self):
        return {oid: mark.summary() for oid, mark in self.marks.items()}

    def scene(self):
        data = self.project.to_json() if self.project else {"objects": []}
        drafts = self.drafts.list() if self.drafts else []
        return (
            data
            | self.version()
            | {
                "working": self.summary(),
                "recovery_available": bool(drafts),
                "drafts": drafts,
                "recovery_status": self.recovery_status,
                "recovery_error": self.recovery_error,
            }
        )

    def preview(self, request):
        raw, inspect = request["stamp"], request.get("inspect") is True
        with self.lock:
            project = self.require_project(request)
            obj = project.object(request["object_id"])
            mark = replace(self.marks[obj.id])
        if inspect and mark.accepted != raw:
            raise ModelError("The requested preview differs from the accepted placement.")
        compiled = None
        accepted = None
        error = None
        try:
            if raw is not None:
                stamp = Stamp.from_dict(raw)
                if not inspect and mark_needs_confirmation(mark, stamp):
                    raise ModelError("Confirm the saved label and assigned filament.")
                compiled = project.preview(obj, stamp)
                accepted = stamp.to_json()
        except (ModelError, ValueError, KeyError, TypeError, OverflowError) as exc:
            error = str(exc)
        ticket = secrets.token_urlsafe(16)
        warnings = compiled.warnings if compiled is not None else ()
        with self.lock:
            self.require_version(request)
            if not inspect:
                self.candidate = (ticket, obj.id, accepted, warnings, error)
            result = self.version() | {"ticket": ticket if not inspect else None}
        if compiled is not None:
            result |= {
                "result_version": 2,
                "result": compiled.result.to_json(),
                "marked_faces": compiled.marked_faces,
                "warnings": warnings,
                "findings": [asdict(finding) for finding in compiled.findings],
                "thickness": compiled.thickness,
                "surface": compiled.surface,
                "max_slope": compiled.max_slope,
                "frame": compiled.frame,
            }
        return result

    def accept(self, request):
        # Keep checkpoint order without holding the state lock over disk I/O.
        with self.checkpoint_lock:
            with self.lock:
                project = self.require_project(request)
                if self.candidate is None or self.candidate[0] != request["ticket"]:
                    raise RevisionConflict(
                        "The preview was superseded. Reload the editor to continue."
                    )
                _, oid, accepted, warnings, error = self.candidate
                self.candidate = None
                self.revision += 1
                version = self.version()
                self.reviewed = None
                mark = self.marks[oid]
                mark.error = error
                store, pending = None, None
                if error is None:
                    changed = mark.accepted != accepted
                    mark.accepted = accepted
                    mark.warnings = warnings
                    mark.validation_revision = self.revision
                    if changed or self.recovery_error:
                        self.recovery_status = "unsaved changes"
                        store = self.drafts
                        pending = {
                            oid: record.accepted
                            for oid, record in self.marks.items()
                            if record.action in {"replace", "remove"}
                        }
            failure = None
            if store is not None:
                try:
                    store.save(project, pending)
                except (OSError, ModelError) as exc:
                    failure = f"Draft could not be saved: {exc}."
            with self.lock:
                if store is not None and store is self.drafts:
                    self.recovery_error = failure
                    self.recovery_status = "save failed" if failure else "saved locally"
                self.require_version(version)
                return version | {
                    "working": self.summary(),
                    "recovery_error": self.recovery_error,
                    "recovery_status": self.recovery_status,
                }

    def require_project(self, request):
        self.require_version(request)
        if self.project is None:
            raise ModelError("Open a model before placing a stamp.")
        return self.project

    def review(self, request):
        with self.lock:
            project = self.require_project(request)
            self.reviewed = None
            marks = {oid: replace(mark) for oid, mark in self.marks.items()}
        expected = {oid: mark.intent() for oid, mark in marks.items()}
        if request["intent"] != expected:
            raise ModelError("Review requires the complete current set of object intents.")
        replacements = {}
        compiled_marks = {}
        for oid, mark in marks.items():
            if mark.confirmation_required:
                raise ModelError(f"Confirm the saved label for object {oid}.")
            if mark.error:
                raise ModelError(f"Object {oid} has an invalid edit. Correct or discard it.")
            if mark.action == "remove":
                project.require_exclusive_stamp(oid, project.manifest["marks"][oid]["volume_id"])
                replacements[oid] = None
            elif mark.accepted is not None:
                stamp = Stamp.from_dict(mark.accepted)
                compiled = project.compile(project.object(oid), stamp)
                compiled_marks[oid] = (stamp, compiled)
                if mark.action == "replace":
                    replacements[oid] = (stamp, compiled)
        project.check_raised_pairs(compiled_marks)
        with self.lock:
            self.require_version(request)
            self.reviewed = (self.revision, replacements)
            return self.version() | {"working": self.summary()}

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/{self.token}/"


class EditorHandler(BaseHTTPRequestHandler):
    server: EditorServer

    def log_message(self, *_args):
        pass  # Do not put session tokens or file names into request logs.

    def respond(self, status, data, content_type="application/json", **headers):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self'; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        expected = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in expected:
            self.respond(403, {"error": "Use the local editor address."})
            return None
        origin = self.headers.get("Origin")
        if origin and origin not in {"http://" + host for host in expected}:
            self.respond(403, {"error": "Cross-site editor requests are not accepted."})
            return None
        path = urlsplit(self.path).path
        prefix = f"/{self.server.token}/"
        if not path.startswith(prefix):
            self.respond(404, {"error": "Editor session not found."})
            return None
        return path[len(prefix) :]

    def do_GET(self):
        route = self.route()
        if route is None:
            return
        if route == "api/scene":
            with self.server.lock:
                data = self.server.scene()
            self.respond(200, data)
        elif route == "licenses":
            notices = ASSETS.parent / "THIRD_PARTY_NOTICES.md"
            if not notices.exists():
                notices = Path(__file__).resolve().parents[2] / "THIRD_PARTY_NOTICES.md"
            self.respond(200, notices.read_bytes(), "text/plain; charset=utf-8")
        elif (name := route or "index.html") in ASSET_TYPES:
            self.respond(200, (ASSETS / name).read_bytes(), ASSET_TYPES[name])
        else:
            self.respond(404, {"error": "Editor resource not found."})

    def do_POST(self):
        route = self.route()
        if route is None:
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            limit = MAX_DEFINITION_BYTES
            if route == "api/model":
                filename = unquote(self.headers.get("X-Filename", "model.stl"))
                limit = MAX_STL_BYTES if filename.lower().endswith(".stl") else MAX_PACKAGE
            if not 0 <= length <= limit:
                self.respond(413, {"error": "Request is missing its length or is too large."})
                return
            expensive = route in {
                "api/model",
                "api/recover",
                "api/preview",
                "api/fit",
                "api/review",
                "api/export",
                "api/sidecar",
            }
            if expensive and not self.server.geometry.acquire(blocking=False):
                raise EditorBusy("Another model operation is running. Try again shortly.")
            try:
                body = self.rfile.read(length)
                status, data, content_type = self.action(route, body)
            finally:
                if expensive:
                    self.server.geometry.release()
        except EditorBusy as exc:
            status, data, content_type = 503, {"error": str(exc)}, "application/json"
        except RevisionConflict as exc:
            status, data, content_type = 409, {"error": str(exc)}, "application/json"
        except (ModelError, ValueError, TypeError, KeyError, OverflowError, OSError) as exc:
            status, data, content_type = 400, {"error": str(exc)}, "application/json"
        try:
            self.respond(status, data, content_type)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The guarded draft state is independent of the response socket.

    def action(self, route, body):
        server = self.server
        content_type = "application/json"
        if route == "api/model":
            request = {
                "generation": self.headers.get("X-Generation"),
                "revision": int(self.headers.get("X-Revision", "-1")),
            }
            with server.lock:
                server.require_version(request)
            filename = unquote(self.headers.get("X-Filename", "model.stl"))
            project = Project.load(body, filename)
            marks = server.working_marks(project, {})
            with server.lock:
                server.require_version(request)
                server.publish(project, marks)
                return 200, server.scene(), content_type
        if route not in {
            "api/recover",
            "api/remove-draft",
            "api/preview",
            "api/edit",
            "api/fit",
            "api/review",
            "api/export",
            "api/sidecar",
        }:
            return 404, {"error": "Editor action not found."}, content_type
        request = json.loads(body)
        if not isinstance(request, dict):
            raise ModelError("The request has an incompatible format.")
        if route in {"api/recover", "api/remove-draft"}:
            with server.lock:
                server.require_version(request)
                choice = request.get("draft")
                selected = None
                if server.drafts:
                    selected = server.drafts.select(choice) if choice else server.drafts.latest()
                if selected is None:
                    raise ModelError("The selected recovery draft is no longer available.")
                if route == "api/remove-draft":
                    if not choice or request.get("confirm") is not True:
                        raise ModelError("Confirm the specific draft to remove.")
                    selected.unlink()
                    server.revision += 1
                    server.reviewed = None
                    server.candidate = None
                    return 200, server.scene(), content_type
            project, pending = DraftStore.load(selected)
            marks = server.working_marks(project, pending)
            with server.lock:
                server.require_version(request)
                server.publish(project, marks, recovered=True)
                return 200, server.scene(), content_type
        if route == "api/edit":
            return 200, server.accept(request), content_type
        if route == "api/review":
            return 200, server.review(request), content_type
        if route == "api/preview":
            return 200, server.preview(request), content_type
        with server.lock:
            project = server.require_project(request)
            reviewed = server.reviewed
        if route in {"api/export", "api/sidecar"}:
            if reviewed is None or reviewed[0] != request["revision"]:
                raise ModelError("Review the current draft before exporting.")
            data = project.export_marks(reviewed[1])
            if route == "api/sidecar":
                return 200, Project.load(data, "reviewed.3mf").placement_sidecar(), content_type
            return 200, data, "model/3mf"
        obj = project.object(request["object_id"])
        stamp = Stamp.from_dict(request["stamp"])
        height = fit_height(
            obj.mesh, stamp, validate=lambda candidate: project.compile(obj, candidate)
        )
        with server.lock:
            server.require_version(request)
        return 200, {"height": height}, content_type


def read_bounded(path, limit):
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > limit:
            raise ModelError(f"{path.name} exceeds its file size limit.")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ModelError(f"{path.name} exceeds its file size limit.")
    return data


def publish_project(output, data):
    fd, stage = tempfile.mkstemp(prefix=".printmark-", suffix=".3mf", dir=output.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        Project.load(read_bounded(Path(stage), MAX_PACKAGE), output.name)
        os.link(stage, output)
    finally:
        Path(stage).unlink(missing_ok=True)


def launch(recovery_dir, *options):
    """Start the editor beside the settings app, in its own closable console window."""
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        name = "printmark-3d.exe" if sys.platform == "win32" else "printmark-3d"
        command = [str(executable.with_name(name))]
    else:
        console = executable.with_name("python.exe")
        command = [str(console if console.is_file() else executable), "-m", "basemark.editor3d"]
    command += ["--recovery-dir", str(recovery_dir), *options]
    if sys.platform == "win32":
        return subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE)
    return subprocess.Popen(command, start_new_session=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="PrintMark 3D — pre-slice material stamps")
    parser.add_argument("--version", action="version", version=f"PrintMark 3D {__version__}")
    parser.add_argument("model", nargs="?", type=Path, help="STL or unsliced Orca 3MF project")
    parser.add_argument("--demo", action="store_true", help="start with a demonstration block")
    parser.add_argument("--recover", action="store_true", help="restore the latest local draft")
    parser.add_argument(
        "--recovery-dir",
        type=Path,
        default=config_dir() / "3d-recovery",
        help="local draft folder (snapshots contain model data; retain or delete as needed)",
    )
    parser.add_argument("--no-browser", action="store_true", help="print the local editor URL")
    parser.add_argument(
        "--port", type=int, default=0, help="local port (default: choose a free port)"
    )
    parser.add_argument(
        "--placement", type=Path, help="export a saved placement JSON without the UI"
    )
    parser.add_argument(
        "--output", type=Path, help="new marked .3mf for --placement (never overwrites)"
    )
    parser.add_argument("--sidecar", type=Path, help="verify and restore a matching 3MF sidecar")
    parser.add_argument(
        "--rebind-from", type=Path, help="original editable master for an Orca re-save"
    )
    parser.add_argument(
        "--map-object",
        action="append",
        default=[],
        metavar="OLD=NEW",
        help="explicit original-to-re-saved object ID, once per object",
    )
    args = parser.parse_args(argv)
    if bool(args.rebind_from) != bool(args.map_object) or (args.rebind_from and not args.model):
        parser.error("--rebind-from needs a re-saved 3MF and one --map-object OLD=NEW per object")
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    if args.sidecar and not args.model:
        parser.error("--sidecar requires its matching model")
    if args.demo and args.model:
        parser.error("choose a model or --demo")
    if args.recover and (args.model or args.demo or args.placement):
        parser.error("use --recover without a model, --demo or --placement")
    if bool(args.placement) != bool(args.output):
        parser.error("--placement and --output must be used together")
    try:
        project = None
        if args.demo:
            project = demo_project()
        elif args.model:
            sidecar = (
                json.loads(read_bounded(args.sidecar, MAX_DEFINITION_BYTES))
                if args.sidecar
                else None
            )
            model_data = read_bounded(
                args.model,
                MAX_STL_BYTES if args.model.suffix.lower() == ".stl" else MAX_PACKAGE,
            )
            if args.rebind_from:
                mapping = {}
                for pair in args.map_object:
                    old, separator, new = pair.partition("=")
                    if (
                        not separator
                        or not old.isdecimal()
                        or not new.isdecimal()
                        or old in mapping
                    ):
                        raise ModelError("Use distinct object mappings like --map-object 2=3.")
                    mapping[old] = new
                master = Project.load(
                    read_bounded(args.rebind_from, MAX_PACKAGE),
                    args.rebind_from.name,
                    sidecar=sidecar,
                )
                project = master.rebind(model_data, args.model.name, mapping)
            else:
                project = Project.load(model_data, args.model.name, sidecar=sidecar)
        pending = None
        if args.recover:
            latest = DraftStore(args.recovery_dir).latest()
            if latest is None:
                raise ModelError("No recovery draft was found.")
            project, pending = DraftStore.load(latest)
        if args.placement:
            if project is None or args.output.suffix.lower() != ".3mf":
                parser.error("export needs a model and a .3mf output path")
            if args.model and args.model.resolve() == args.output.resolve():
                raise ModelError("The output must be a new file, separate from the source.")
            request = json.loads(read_bounded(args.placement, MAX_DEFINITION_BYTES))
            if not isinstance(request, dict) or set(request) != {"object_id", "stamp"}:
                raise ModelError("The placement needs an object identity and stamp definition.")
            data, compiled = project.export(request["object_id"], Stamp.from_dict(request["stamp"]))
            publish_project(args.output, data)
            print(f"Saved {args.output}. Inspect the sliced result in OrcaSlicer.")
            for warning in compiled.warnings:
                print("Warning:", warning)
            return 0
        with EditorServer(("127.0.0.1", args.port), project, args.recovery_dir, pending) as server:
            print(f"PrintMark 3D: {server.url}", flush=True)
            print(
                "Close this window to stop the editor. Your original files stay unchanged.",
                flush=True,
            )
            print(f"Local recovery drafts: {args.recovery_dir}", flush=True)
            if not args.no_browser:
                try:
                    opened = webbrowser.open(server.url)
                except (OSError, webbrowser.Error):
                    opened = False
                if not opened:
                    print(
                        "The browser could not be launched. Open the local URL shown above.",
                        flush=True,
                    )

            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return 0
    except (OSError, ModelError, ValueError, KeyError) as exc:
        print(f"PrintMark 3D: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
