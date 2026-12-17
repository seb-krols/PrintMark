"""Separate the small reference cases into stages and profile hook file and audit work."""

import cProfile
import json
import platform
import pstats
import resource
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_model3d import block, cylinder, facing  # noqa: E402

from basemark.drafts import DraftStore  # noqa: E402
from basemark.model3d import Stamp, compile_stamp, fit_height, write_stl  # noqa: E402
from basemark.project3mf import Project  # noqa: E402
from basemark.service import process  # noqa: E402


def geometry(mesh, direction, anchor, temp):
    stl = write_stl(mesh)
    drafts = DraftStore(temp)
    measurements = []
    for trial in range(31):
        start = perf_counter()
        project = Project.load(stl, "reference.stl")
        obj = project.objects[0]
        shift = obj.mesh.points.min(axis=0) - mesh.points.min(axis=0)
        face, point = facing(obj.mesh, direction, shift + anchor)
        stamp = Stamp(obj.mesh.fingerprint, face, point, text="(PLA)")
        spans = {"import_ms": (perf_counter() - start) * 1000}
        result = compile_stamp(obj.mesh, stamp, timings=spans)
        start = perf_counter()
        payload = json.dumps(
            {"result": result.result.to_json(), "marked_faces": result.marked_faces}
        )
        spans["serialization_ms"] = (perf_counter() - start) * 1000
        start = perf_counter()
        drafts.save(project, {obj.id: stamp.to_json()})
        spans["checkpoint_ms"] = (perf_counter() - start) * 1000
        measurements.append(
            spans
            | {
                "trial": trial,
                "preview_bytes": len(payload),
                "checkpoint_bytes": drafts.path.stat().st_size,
            }
        )
    count = 0

    def candidate(placement):
        nonlocal count
        count += 1
        return compile_stamp(obj.mesh, placement)

    fit = fit_height(obj.mesh, stamp, validate=candidate)
    return {
        "fingerprint": obj.mesh.fingerprint,
        "stamp": stamp.to_json(),
        "fit_mm": fit,
        "fit_candidates": count,
        "rows": measurements,
        "warm_median": {
            key: statistics.median(row[key] for row in measurements[1:]) for key in spans
        },
    }


def hook(temp):
    fixture = ROOT / "tests/fixtures/prusaslicer-2.8.1-mk3s-quality-plate.gcode"
    source = temp / "plate.gcode"
    source.write_bytes(fixture.read_bytes())
    profile = cProfile.Profile()
    outcome = profile.runcall(process, source, temp / "config.toml", {"mode": "auto"}, {})
    stats = pstats.Stats(profile)
    stages = {}
    relevant = {
        "read_gcode",
        "metadata",
        "parse",
        "rewrite",
        "read_log",
        "atomic_write",
        "auto_place_all",
        "guard_id",
        "placement_surfaces",
    }
    for (path, _, name), (_, calls, self_time, cumulative, _) in stats.stats.items():
        if name in relevant and "/basemark/" in path:
            stages[f"{Path(path).name}:{name}"] = {
                "calls": calls,
                "self_ms": self_time * 1000,
                "inclusive_ms": cumulative * 1000,
            }
    return {
        "outcome": outcome.status,
        "fixture": fixture.name,
        "input_bytes": fixture.stat().st_size,
        "profile_ms": stats.total_tt * 1000,
        "profile_stages": stages,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="printmark-stage-bench-") as directory:
        temp = Path(directory)
        cases = {
            "flat": geometry(block(), (0, -1, 0), (30, 0, 15), temp),
            "curved": geometry(cylinder(), (0, -1, 0), (0, -15, 20), temp),
            "hook": hook(temp),
        }
        print(
            json.dumps(
                {
                    "machine": platform.machine(),
                    "python": sys.version,
                    "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                    "cases": cases,
                },
                indent=2,
            )
        )
