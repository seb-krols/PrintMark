"""Generate real slicer output from our original models for the regression tests.

Usage:
  python scripts/regenerate_fixtures.py /path/to/prusa-slicer [/path/to/PrusaResearch.ini]

Without the vendor bundle only the minimal-profile fixtures are generated. With it, the
official MK3S presets are resolved (scripts/resolve_prusa_profile.py) so the fixtures
contain the exact start/end G-code the print shop's PrusaSlicer emits, including the
conditional M907 lines selected by the "QUALITY @MK3" preset name.

Do not print these fixtures. Slice examples/basemark-coupon.stl with the shop's own
configured printer instead.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from shapely.geometry import Point, box

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
COUPON = ROOT / "examples/basemark-coupon.stl"
MK3S = "Original Prusa i3 MK3S & MK3S+"
QUALITY = "0.20mm QUALITY @MK3"

sys.path.insert(0, str(ROOT / "scripts"))
from generate_shapes import extrude, write_stl  # noqa: E402
from resolve_prusa_profile import main as resolve  # noqa: E402


def minimal(executable: str) -> None:
    for material, absolute in [("PLA", False), ("PETG", False), ("PLA", True)]:
        mode = "absolute" if absolute else "relative"
        destination = FIXTURES / f"prusaslicer-2.8.1-{material.lower()}-{mode}.gcode"
        args = [
            executable,
            "--load",
            str(FIXTURES / "coupon.ini"),
            "--filament-type",
            material,
            "--export-gcode",
            "--output",
            str(destination),
        ]
        if absolute:
            args += [
                "--no-use-relative-e-distances",
                "--start-gcode",
                "G21\nG90\nM82\nG92 E0\nG1 X0 Y0 Z0.2 F6000",
                "--layer-gcode",
                "",
            ]
        args.append(str(COUPON))
        subprocess.run(args, check=True)


def official(executable: str, bundle: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        temp = Path(folder)
        for material in ("PLA", "PETG"):
            profile = temp / f"{material}.ini"
            resolve(bundle, MK3S, QUALITY, f"Prusament {material}", str(profile))
            destination = FIXTURES / f"prusaslicer-2.8.1-mk3s-quality-{material.lower()}.gcode"
            subprocess.run(
                [executable, "--load", str(profile), "--export-gcode"]
                + ["--output", str(destination), str(COUPON)],
                check=True,
            )
        # A low plate with three parts: a holed bracket, a disc and a clip that is too
        # small to label. Kept flat (six layers) so the fixture stays small.
        parts = {
            "bracket": box(0, 0, 70, 30)
            .difference(Point(8, 15).buffer(3.2, 32))
            .difference(Point(62, 15).buffer(3.2, 32)),
            "disc": Point(0, 0).buffer(22, 64),
            "clip": box(0, 0, 9, 9),
        }
        models = []
        for name, outline in parts.items():
            path = temp / f"{name}.stl"
            write_stl(path, extrude(outline, 1.2))
            models.append(str(path))
        subprocess.run(
            [executable, "--load", str(temp / "PLA.ini"), "--merge", "--export-gcode"]
            + ["--output", str(FIXTURES / "prusaslicer-2.8.1-mk3s-quality-plate.gcode")]
            + models,
            check=True,
        )


def main(executable: str, bundle: str | None = None) -> None:
    minimal(executable)
    if bundle:
        official(executable, bundle)
    print("Fixtures generated. Record slicer version and hashes in tests/fixtures/README.md.")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
