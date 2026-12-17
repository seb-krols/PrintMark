"""Run local PrintMark checks. Qualification requires the real slicers and Chromium."""

import argparse
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = ["uv", "run", "--frozen"]


def run(*command):
    subprocess.run(command, cwd=ROOT, check=True)


def check_report(report):
    tree = ET.parse(report)
    skipped = tree.findall(".//testcase/skipped")
    if skipped:
        raise SystemExit(f"Qualification requires every test to run. Found {len(skipped)} skips.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification", action="store_true")
    args = parser.parse_args()
    if args.qualification:
        missing = [key for key in ("PRINTMARK_ORCA", "PRINTMARK_PRUSA") if not os.environ.get(key)]
        if missing:
            parser.error(f"configure the temporary-data slicer executables ({', '.join(missing)})")
    run("uv", "sync", "--frozen", "--extra", "dev")
    run(*UV, "ruff", "check", ".")
    run(*UV, "ruff", "format", "--check", ".")
    with tempfile.TemporaryDirectory(prefix="printmark-verify-") as directory:
        report = Path(directory) / "python.xml"
        run(*UV, "pytest", "-q", "-rs", "--junitxml", str(report))
        if args.qualification:
            check_report(report)
        browser_report = Path(directory) / "browser.xml"
        run(
            *UV,
            "--with",
            "playwright==1.58.0",
            "pytest",
            "-q",
            "-rs",
            "--junitxml",
            str(browser_report),
            "tests/browser/journey.py",
        )
        if args.qualification:
            check_report(browser_report)


if __name__ == "__main__":
    main()
