"""Measure repeatable local geometry cases from the regression fixtures."""

import argparse
import json
import math
import platform
import resource
import statistics
import sys
import time
from importlib.metadata import version
from pathlib import Path

from basemark.model3d import Stamp, compile_stamp, fit_height

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_model3d import block, cylinder, facing, front_stamp  # noqa: E402


def measure(mesh, stamp, *, include_cutter):
    trials = []
    for _ in range(31):
        start = time.perf_counter()
        compiled = compile_stamp(mesh, stamp)
        built = time.perf_counter()
        response = {
            "result": compiled.result.to_json(),
            "marked_faces": compiled.marked_faces,
        }
        if include_cutter:
            response["mesh"] = compiled.mesh.to_json()
        else:
            response["result_version"] = 2
        payload = json.dumps(response).encode()
        encoded = time.perf_counter()
        suggested = fit_height(mesh, stamp)
        end = time.perf_counter()
        trials.append(
            dict(
                compile_ms=(built - start) * 1000,
                json_ms=(encoded - built) * 1000,
                fit_ms=(end - encoded) * 1000,
            )
        )
    warm = trials[1:]
    return {
        "mesh": mesh.fingerprint,
        "stamp": stamp.to_json(),
        "input_triangles": len(mesh.triangles),
        "result_triangles": len(compiled.result.triangles),
        "suggestion_mm": suggested,
        "payload_bytes": len(payload),
        "cold": trials[0],
        "warm": warm,
        "median": {key: statistics.median(row[key] for row in warm) for key in warm[0]},
        "p95": {
            key: sorted(row[key] for row in warm)[math.ceil(len(warm) * 0.95) - 1]
            for key in warm[0]
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--include-cutter", action="store_true", help="measure the historical payload"
    )
    args = parser.parse_args()
    flat = block()
    curved = cylinder()
    face, anchor = facing(curved, (0, -1, 0), (0, -15, 20))
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": sys.version,
                "include_cutter": args.include_cutter,
                "dependencies": {
                    name: version(name) for name in ("manifold3d", "numpy", "shapely", "fonttools")
                },
                "flat": measure(flat, front_stamp(flat), include_cutter=args.include_cutter),
                "curved": measure(
                    curved,
                    Stamp(curved.fingerprint, face, anchor, depth=0.6),
                    include_cutter=args.include_cutter,
                ),
                "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            },
            indent=2,
        )
    )
