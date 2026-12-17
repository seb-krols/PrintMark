"""Compare synthetic editor/import/recovery cases and a copied MK3S hook fixture."""

import argparse
import io
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    "dense-planar",
    "curved-10k",
    "curved-100k",
    "curved-near-limit",
    "import-1",
    "import-8",
    "import-24",
    "long-edge-fit",
    "recovery",
    "hook-plate",
)


def run_case(case, trials):
    # Both revisions use the same synthetic input definitions from this checkout.
    sys.path.insert(0, str(ROOT / "tests"))
    from test_model3d import block, cylinder, facing, front_stamp

    from basemark.drafts import DraftStore
    from basemark.model3d import Mesh, ModelError, Stamp, compile_stamp, fit_height, subdivide
    from basemark.project3mf import ROOT_MODEL, Project, tag, xml_bytes
    from basemark.service import process

    description = {"case": case}
    with tempfile.TemporaryDirectory(prefix="printmark-benchmark-") as folder:
        temp = Path(folder)
        if case.startswith(("curved", "dense")):
            if case == "dense-planar":
                points, faces = block().points, block().faces
                for _ in range(5):
                    points, faces = subdivide(points, faces)
                mesh = Mesh(tuple(map(tuple, points.tolist())), tuple(map(tuple, faces.tolist())))
                face, anchor = facing(mesh, (0, -1, 0), (30, 0, 15))
            else:
                segments = {"curved-10k": 2500, "curved-100k": 25000, "curved-near-limit": 49900}
                mesh = cylinder(segments=segments[case])
                face, anchor = facing(mesh, (0, -1, 0), (0, -15, 20))
            stamp = Stamp(mesh.fingerprint, face, anchor, height=4, text="B80")
            description |= {
                "mesh": mesh.fingerprint,
                "triangles": len(mesh.triangles),
                "stamp": stamp.to_json(),
            }

            def operation():
                return {"result_triangles": len(compile_stamp(mesh, stamp).result.triangles)}

        elif case.startswith("import"):
            from copy import deepcopy
            from xml.etree.ElementTree import SubElement

            from basemark.project3mf import CONFIG

            project = Project.from_mesh(block())
            root, config = project.root, project.config
            count = int(case.split("-")[1])
            for index in range(1, count):
                oid = str(index + 2)
                part = deepcopy(root.find(f".//{tag('object')}[@id='2']"))
                part.set("id", oid)
                root.find(tag("resources")).append(part)
                record = deepcopy(config.find("object[@id='2']"))
                record.set("id", oid)
                config.append(record)
                SubElement(
                    root.find(tag("build")),
                    tag("item"),
                    {
                        "objectid": oid,
                        "transform": f"1 0 0 0 1 0 0 0 1 {75 * index} 10 0",
                    },
                )
            entries = project.entries | {ROOT_MODEL: xml_bytes(root), CONFIG: xml_bytes(config)}
            with io.BytesIO() as buffer:
                with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
                    for name, data in entries.items():
                        archive.writestr(name, data)
                payload = buffer.getvalue()
            description["input_bytes"] = len(payload)

            def operation():
                return {"objects": len(Project.load(payload, "plate.3mf").objects)}

        elif case == "recovery":
            project = Project.from_mesh(block())
            obj = project.objects[0]
            placement = Stamp(obj.mesh.fingerprint, 4, (40, 10, 15)).to_json()
            drafts = DraftStore(temp)

            def operation():
                drafts.save(project, {obj.id: placement})
                DraftStore.load(drafts.path)
                return {"snapshot_bytes": drafts.path.stat().st_size}

        elif case == "hook-plate":
            fixture = ROOT / "tests/fixtures/prusaslicer-2.8.1-mk3s-quality-plate.gcode"
            target = temp / "plate.gcode"
            target.write_bytes(fixture.read_bytes())
            description["input_bytes"] = target.stat().st_size

            def operation():
                output = process(target, temp / "config.toml", {"mode": "auto"}, {}, dry_run=True)
                return {"changed_moves": output.changed_moves, "stamps": output.stamps}

        else:
            mesh = block()
            stamp = front_stamp(mesh, text="W" * 80, offset_u=12)
            description |= {"mesh": mesh.fingerprint, "stamp": stamp.to_json()}

            def operation():
                return {"fit_mm": fit_height(mesh, stamp)}

        print(json.dumps(description), flush=True)
        for trial in range(trials + 1):
            start = time.perf_counter()
            try:
                result = operation()
            except ModelError as exc:
                result = {"rejected": str(exc)}
            print(
                json.dumps(
                    result
                    | {
                        "trial": trial,
                        "ms": (time.perf_counter() - start) * 1000,
                        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    }
                ),
                flush=True,
            )


def collect(source, trials, timeout):
    results = {}
    for case in CASES:
        command = [sys.executable, __file__, "--worker", case, "--trials", str(trials)]
        try:
            child = subprocess.run(
                command,
                env=os.environ | {"PYTHONPATH": str(source / "src")},
                capture_output=True,
                timeout=timeout,
            )
            output, outcome = child.stdout, "complete" if child.returncode == 0 else "failed"
        except subprocess.TimeoutExpired as exc:
            output, outcome = exc.stdout or b"", "timeout"
        rows = [json.loads(line) for line in output.splitlines()]
        warm = [row["ms"] for row in rows[2:]]
        results[case] = {
            "outcome": outcome,
            "rows": rows,
            "median_ms": statistics.median(warm) if warm else None,
            "p95_ms": sorted(warm)[(len(warm) * 95 + 99) // 100 - 1] if warm else None,
        }
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": sys.version,
                "timeout_seconds": timeout,
                "intended_warm_trials": trials,
                "cases": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=12)
    parser.add_argument("--worker", choices=CASES)
    args = parser.parse_args()
    if args.worker:
        run_case(args.worker, args.trials)
    else:
        collect(args.source, args.trials, args.timeout)
