"""Flatten bundled PrusaSlicer vendor presets into one CLI-loadable .ini file.

Usage:
  python scripts/resolve_prusa_profile.py BUNDLE.ini PRINTER PRINT FILAMENT OUTPUT.ini

Example:
  python scripts/resolve_prusa_profile.py \
    /path/to/resources/profiles/PrusaResearch.ini \
    "Original Prusa i3 MK3S & MK3S+" "0.20mm QUALITY @MK3" "Prusament PLA" mk3s-pla.ini

The *_settings_id values are set to the preset names so conditional start/end G-code
(for example the MK3 `M907` extruder-current lines) is emitted exactly as it would be
when the operator selects those presets in the PrusaSlicer GUI.
"""

from __future__ import annotations

import sys
from pathlib import Path


def read_bundle(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    sections: dict[tuple[str, str], dict[str, str]] = {}
    current = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            kind, _, name = line[1:-1].partition(":")
            current = sections.setdefault((kind, name), {})
        elif current is not None and "=" in line:
            key, _, value = line.partition("=")
            current[key.strip()] = value.strip()
    return sections


def resolve(sections, kind: str, name: str, seen=()) -> dict[str, str]:
    if name in seen:
        raise ValueError(f"inheritance cycle at {kind}:{name}")
    try:
        own = sections[(kind, name)]
    except KeyError:
        raise SystemExit(f"preset not found: [{kind}:{name}]") from None
    result: dict[str, str] = {}
    # Parents apply left to right; the preset's own keys win. Unlisted keys fall back
    # to PrusaSlicer's built-in defaults, as they do in the GUI.
    for parent in filter(None, (p.strip() for p in own.get("inherits", "").split(";"))):
        result.update(resolve(sections, kind, parent, (*seen, name)))
    result.update({k: v for k, v in own.items() if k != "inherits"})
    return result


def main(bundle: str, printer: str, print_: str, filament: str, output: str) -> None:
    sections = read_bundle(Path(bundle))
    merged: dict[str, str] = {}
    for kind, name in (("printer", printer), ("print", print_), ("filament", filament)):
        merged.update(resolve(sections, kind, name))
    for key in list(merged):
        if key.startswith(("compatible_", "renamed_from", "alias")) or key == "inherits":
            del merged[key]
    merged |= {
        "printer_settings_id": printer,
        "print_settings_id": print_,
        "filament_settings_id": filament,
        # Software fixtures must be plain ASCII G-code without arcs.
        "binary_gcode": "0",
        "arc_fitting": "disabled",
    }
    Path(output).write_text(
        "".join(f"{key} = {value}\n" for key, value in sorted(merged.items())), encoding="utf-8"
    )
    print(f"Wrote {output}")


if __name__ == "__main__":
    if len(sys.argv) != 6:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
