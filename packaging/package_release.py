"""Smoke-test the frozen binary, then package it with licenses and lab instructions."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from basemark import __version__
from basemark.editor3d import demo_project
from basemark.model3d import Stamp
from basemark.project3mf import Project

PACKAGES = (
    "shapely",
    "numpy",
    "fonttools",
    "tomli-w",
    "filelock",
    "pillow",
    "manifold3d",
    "pyinstaller",
)
ROOT = Path(__file__).resolve().parents[1]


def verify_editor_http(editor, temp, placement):
    with (
        subprocess.Popen(
            [str(editor), "--demo", "--no-browser", "--recovery-dir", str(temp / "drafts")],
            cwd=temp,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        try:
            line = pool.submit(process.stdout.readline).result(timeout=25)
            url = line.removeprefix("PrintMark 3D: ").strip()
            if urlsplit(url).hostname != "127.0.0.1":
                raise RuntimeError("The packaged editor did not start on loopback.")

            def get(path):
                with urlopen(url + path, timeout=20) as response:
                    return response.read()

            for asset in (
                "",
                "editor.js",
                "editor-api.js",
                "editor-form.js",
                "editor-state.js",
                "editor-viewport.js",
                "style.css",
                "vendor/three.module.min.js",
                "vendor/three.core.min.js",
                "vendor/OrbitControls.js",
                "vendor/THREE-LICENSE.txt",
                "licenses",
            ):
                if not get(asset):
                    raise RuntimeError(f"Packaged editor asset is empty: {asset}")

            state = json.loads(get("api/scene"))

            def post(path, values):
                version = {key: state[key] for key in ("generation", "revision")}
                request = Request(url + "api/" + path, json.dumps(values | version).encode())
                with urlopen(request, timeout=25) as response:
                    return response.read()

            response = json.loads(post("preview", placement))
            if response["result_version"] != 2 or not response["result"]["triangles"]:
                raise RuntimeError("The packaged font or Boolean preview did not load.")
            state = json.loads(post("edit", {"ticket": response["ticket"]}))
            intent = {
                oid: {key: mark[key] for key in ("action", "stamp")}
                for oid, mark in state["working"].items()
            }
            post("review", {"intent": intent})
            master = Project.load(post("export", {}), "packaged-master.3mf")
            if master.manifest["marks"][placement["object_id"]]["stamp"] != placement["stamp"]:
                raise RuntimeError("Packaged HTTP export did not preserve the editable placement.")
        finally:
            process.terminate()
            process.wait(timeout=10)


def main(platform: str):
    if os.environ.get("GITHUB_REF_TYPE") == "tag":
        if os.environ.get("GITHUB_REF_NAME") != f"v{__version__}":
            raise RuntimeError("Release tag must match the package version in pyproject.toml")
    # One-folder build from packaging/basemark.spec: the executables and their runtime.
    app_dir = ROOT / "dist" / "basemark"
    if not (app_dir / "_internal").is_dir():
        raise RuntimeError("Build with: pyinstaller --noconfirm --clean packaging/basemark.spec")
    binary = app_dir / ("basemark.exe" if os.name == "nt" else "basemark")
    subprocess.run([str(binary), "--version"], check=True, timeout=30)
    editor = app_dir / ("printmark-3d.exe" if os.name == "nt" else "printmark-3d")
    subprocess.run([str(editor), "--version"], check=True, timeout=30)
    with tempfile.TemporaryDirectory(prefix="basemark-smoke-") as folder:
        temp = Path(folder) / "Lab files – test"
        temp.mkdir()
        obj = demo_project().objects[0]
        placement = temp / "placement.json"
        placement.write_text(
            json.dumps(
                {
                    "object_id": obj.id,
                    "stamp": Stamp(obj.mesh.fingerprint, 4, (40, 10, 15)).to_json(),
                }
            )
        )
        placement_data = json.loads(placement.read_text())
        verify_editor_http(editor, temp, placement_data)
        marked = temp / "marked.3mf"
        subprocess.run(
            [
                str(editor),
                "--demo",
                "--placement",
                str(placement),
                "--output",
                str(marked),
            ],
            check=True,
            timeout=60,
        )
        if not Project.load(marked.read_bytes(), marked.name).manifest["marks"]:
            raise RuntimeError("Frozen 3D editor did not export an editable stamp")
        source = ROOT / "tests/fixtures/prusaslicer-2.8.1-petg-relative.gcode"
        target = temp / "coupon.gcode"
        shutil.copyfile(source, target)
        # Part numbers on: exercises the counter, audit log and lookup too.
        result = subprocess.run(
            [
                str(binary),
                *("--config", str(temp / "config.toml"), "--mode", "auto"),
                *("--template", "{material} {id}", str(target)),
            ],
            check=True,
            timeout=30,
            capture_output=True,
            text=True,
        )
        if (
            not target.read_text(encoding="utf-8").startswith("; BASEMARK stamp")
            or "Stamped" not in result.stdout
        ):
            raise RuntimeError(
                f"Frozen stamping smoke test failed: {result.stdout} {result.stderr}"
            )
        if not (temp / "log.csv").exists():
            raise RuntimeError("Frozen binary did not produce the audit log")
        # Official MK3S presets (M907 in their start and end G-code) must stamp too.
        official = temp / "mk3s.gcode"
        shutil.copyfile(ROOT / "tests/fixtures/prusaslicer-2.8.1-mk3s-quality-pla.gcode", official)
        subprocess.run(
            [str(binary), "--config", str(temp / "mk3s.toml"), "--mode", "auto", str(official)],
            check=True,
            timeout=30,
        )
        if not official.read_text(encoding="utf-8").startswith("; BASEMARK stamp PLA"):
            raise RuntimeError("Frozen build did not stamp the official MK3S preset's output")
        lookup = subprocess.run(
            [str(binary), "--config", str(temp / "config.toml"), "--lookup", "001", "--json"],
            check=True,
            timeout=30,
            capture_output=True,
            text=True,
        )
        records = json.loads(lookup.stdout)
        if len(records) != 1 or records[0]["material"] != "PETG":
            raise RuntimeError("Frozen part-ID lookup did not find the stamped export")
    archive = ROOT / "dist" / f"basemark-{__version__}-{platform}.zip"
    app_files = sorted(p for p in app_dir.rglob("*") if p.is_file())
    files = [
        ROOT / "README.md",
        ROOT / "INSTALL.md",
        ROOT / "CHANGELOG.md",
        ROOT / "LICENSE.md",
        ROOT / "LICENSING.md",
        ROOT / "THIRD_PARTY_NOTICES.md",
        ROOT / "src/basemark/assets/OFL.txt",
        ROOT / "examples/config.toml",
        ROOT / "examples/basemark-coupon.stl",
        ROOT / "examples/lab-results.csv",
    ]
    desktop = app_dir / "basemark-desktop.exe"
    if os.name == "nt" and not desktop.is_file():
        raise RuntimeError("Windows package requires the desktop settings launcher")
    files += sorted(p for p in (ROOT / "docs").rglob("*") if p.is_file())
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in app_files:
            bundle.write(path, path.relative_to(app_dir).as_posix())
        for path in files:
            bundle.write(path, path.relative_to(ROOT).as_posix())
        for package in PACKAGES:
            dist = importlib.metadata.distribution(package)
            for entry in dist.files or []:
                if any(word in entry.name.lower() for word in ("license", "copying", "notice")):
                    bundle.write(dist.locate_file(entry), f"licenses/{package}/{entry}")
        for path in sorted((ROOT / "licenses").glob("*")):
            bundle.write(path, f"licenses/{path.name}")
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    # LF endings so `sha256sum -c` also works on macOS/Linux.
    archive.with_suffix(".sha256").write_bytes(f"{sha}  {archive.name}\n".encode("ascii"))
    print(f"Verified and packaged {archive.name}")


if __name__ == "__main__":
    main(sys.argv[1])
