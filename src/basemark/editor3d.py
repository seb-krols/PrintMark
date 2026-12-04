"""Local, offline companion editor. The HTTP interface never accepts filesystem paths."""

from __future__ import annotations

import argparse
import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import __version__
from .config import config_dir
from .drafts import DraftStore, scene
from .model3d import Mesh, ModelError, Stamp, compile_stamp, fit_height
from .project3mf import MAX_PACKAGE, Project

ASSETS = Path(__file__).parent / "assets" / "editor3d"
ASSET_TYPES = {
    "index.html": "text/html; charset=utf-8",
    "editor.js": "text/javascript",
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
    return Project.from_mesh(Mesh(points, faces).validated(), "demo-block.stl")


class EditorServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address=("127.0.0.1", 0), project=None, recovery_dir=None, pending=None):
        super().__init__(address, EditorHandler)
        self.token = secrets.token_urlsafe(24)
        self.project = project
        self.lock = threading.Lock()
        self.pending = pending or {}
        self.drafts = DraftStore(recovery_dir) if recovery_dir else None

    def scene(self):
        data = scene(self.project, self.pending)
        data["recovery_available"] = bool(self.drafts and self.drafts.latest())
        return data

    def checkpoint(self):
        if self.drafts:
            try:
                self.drafts.save(self.project, self.pending)
            except (OSError, ModelError) as exc:
                return f"Draft could not be saved: {exc}. Download your marked project now."
        return None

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
                self.respond(200, self.server.scene())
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
            limit = MAX_PACKAGE if route == "api/model" else 100_000
            if not 0 <= length <= limit:
                self.respond(413, {"error": "Request is missing its length or is too large."})
                return
            body = self.rfile.read(length)
            with self.server.lock:
                if route == "api/model":
                    filename = unquote(self.headers.get("X-Filename", "model.stl"))
                    project = Project.load(body, filename)
                    self.server.project = project
                    self.server.pending = {}
                    if self.server.drafts:
                        self.server.drafts = DraftStore(self.server.drafts.directory)
                    self.respond(200, self.server.scene())
                    return
                if route == "api/recover":
                    latest = self.server.drafts.latest() if self.server.drafts else None
                    if latest is None:
                        raise ModelError("No earlier recovery draft was found.")
                    project, pending = DraftStore.load(latest)
                    self.server.project, self.server.pending = project, pending
                    self.server.drafts = DraftStore(self.server.drafts.directory)
                    self.respond(200, self.server.scene())
                    return
                if route not in {"api/preview", "api/export", "api/fit"}:
                    self.respond(404, {"error": "Editor action not found."})
                    return
                project = self.server.project
                if project is None:
                    raise ModelError("Open a model before placing a stamp.")
                request = json.loads(body)
                if not isinstance(request, dict) or set(request) != {"object_id", "stamp"}:
                    raise ModelError("The placement request has an incompatible format.")
                obj = project.object(request["object_id"])
                stamp = Stamp.from_dict(request["stamp"])
                if route == "api/fit":
                    self.respond(200, {"height": fit_height(obj.mesh, stamp)})
                elif route == "api/preview":
                    compiled = compile_stamp(obj.mesh, stamp)
                    self.server.pending[obj.id] = stamp.to_json()
                    recovery_error = self.server.checkpoint()
                    self.respond(
                        200,
                        {
                            "mesh": compiled.mesh.to_json(),
                            "result": compiled.result.to_json(),
                            "marked_faces": compiled.marked_faces,
                            "warnings": compiled.warnings,
                            "thickness": compiled.thickness,
                            "surface": compiled.surface,
                            "max_slope": compiled.max_slope,
                            "recovery_error": recovery_error,
                        },
                    )
                else:
                    filename = project.filename
                    for object_id, raw in self.server.pending.items():
                        if object_id != obj.id:
                            staged, _ = project.export(object_id, Stamp.from_dict(raw))
                            project = Project.load(staged, "draft.3mf")
                    data, _ = project.export(obj.id, stamp)
                    draft = Project.load(data, filename.rsplit(".", 1)[0] + ".3mf")
                    draft.filename = filename
                    self.server.project = draft
                    self.server.pending = {}
                    self.server.checkpoint()
                    # The browser owns the download destination. The server cannot
                    # overwrite a caller-chosen local path or the loaded source.
                    self.respond(
                        200,
                        data,
                        "model/3mf",
                        **{"Content-Disposition": 'attachment; filename="printmark-marked.3mf"'},
                    )
        except (ModelError, ValueError, TypeError, KeyError, OverflowError, OSError) as exc:
            self.respond(400, {"error": str(exc)})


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
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    if args.demo and args.model:
        parser.error("choose a model or --demo")
    if args.recover and (args.model or args.demo or args.placement):
        parser.error("use --recover without a model, --demo or --placement")
    if bool(args.placement) != bool(args.output):
        parser.error("--placement and --output must be used together")
    try:
        project = (
            demo_project()
            if args.demo
            else (Project.load(args.model.read_bytes(), args.model.name) if args.model else None)
        )
        pending = {}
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
            request = json.loads(args.placement.read_text())
            data, compiled = project.export(request["object_id"], Stamp.from_dict(request["stamp"]))
            with args.output.open("xb") as output:
                output.write(data)
            print(f"Saved {args.output}. Inspect the sliced result in OrcaSlicer.")
            for warning in compiled.warnings:
                print("Warning:", warning)
            return 0
        with EditorServer(("127.0.0.1", args.port), project, args.recovery_dir, pending) as server:
            print(f"PrintMark 3D: {server.url}", flush=True)
            print(
                "Local prototype. Ctrl+C stops the editor. Source files stay unchanged.", flush=True
            )
            print(f"Local recovery drafts: {args.recovery_dir}", flush=True)
            if not args.no_browser:
                webbrowser.open(server.url)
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
