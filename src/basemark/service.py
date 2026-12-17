from __future__ import annotations

import socket
import stat
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from shapely import union_all

from .config import (
    Settings,
    atomic_write,
    load_settings,
    require_local_storage,
    validate_paths,
)
from .counter import Counter, digest
from .env import job_from, metadata
from .errors import SafeSkip
from .footprint import placement_surfaces, polygons
from .gcode_parser import parse
from .gcode_writer import rewrite
from .placement import auto_place_all, interactive_placements, placement_problem
from .preview import svg_preview
from .text_geom import validate_label


@dataclass(frozen=True)
class Outcome:
    status: str
    message: str
    part_id: str = ""
    removed_e: float = 0
    changed_moves: int = 0
    stamps: int = 0
    parts: int = 0
    affected_parts: int = 0


def read_gcode(path: Path) -> tuple[bytes, str]:
    if path.is_symlink():
        raise SafeSkip("symlink input is unsupported")
    data = path.read_bytes()
    if (
        path.suffix.lower() == ".bgcode"
        or data.startswith((b"GCDE", b"PK\x03\x04"))
        or b"\0" in data
    ):
        raise SafeSkip("binary/packaged G-code is unsupported; export plain text .gcode")
    try:
        return data, data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SafeSkip("G-code must be UTF-8/ASCII text") from exc


def process(
    path: Path,
    config: Path,
    overrides: dict,
    env: dict[str, str],
    *,
    dry_run: bool = False,
    preview: Path | None = None,
    preview_layer: int | None = None,
    preview_original: bool = False,
    choose=None,
) -> Outcome:
    if overrides.get("enabled") is False:
        return Outcome("disabled", "BaseMark is off; file unchanged.")
    original, text = read_gcode(path)
    notes = env.get("SLIC3R_FILAMENT_NOTES", metadata(text).get("FILAMENT_NOTES", ""))
    settings = load_settings(config, notes, overrides)
    if preview_layer is not None and not 1 <= preview_layer <= settings.layers + 1:
        raise SafeSkip("Choose a diagnostic layer from 1 through the stamp roof.")
    if not settings.enabled:
        return Outcome("disabled", "BaseMark is off; file unchanged.")
    job = job_from(env, text, settings, str(path))
    # Interpret the whole file; keep moves for the stamp, its roof and the layer above.
    program = parse(
        text,
        job.width,
        retain_layers=settings.layers + 2,
        allowed=frozenset(settings.allowed_commands),
    )
    interactive = settings.mode == "interactive" and not dry_run
    surfaces = placement_surfaces(
        program,
        settings.layers,
        0 if interactive else settings.margin_mm,
        all_parts=settings.stamp_all_parts,
        allow_empty=interactive,
    )
    footprint, surface = surfaces.footprint, union_all(surfaces.regions)
    islands = sorted(polygons(footprint), key=lambda island: island.area, reverse=True)
    counter_path, log_path = settings.paths(config.parent)
    validate_paths(config, settings, path, preview)
    require_local_storage(config, settings)
    with Counter(counter_path, settings.counter_next, recover=not dry_run) as counter:
        if counter.state.get("pending"):
            raise SafeSkip("counter recovery is pending; open Settings → Diagnostics to recover")
        part_id = settings.counter_prefix + str(counter.next).zfill(settings.counter_digits)
        now = datetime.now(UTC)
        label = settings.template.format(
            material=job.material,
            id=part_id,
            prefix=settings.counter_prefix,
            date=now.date().isoformat(),
        )
        validate_label(label)
        if interactive:
            placed = interactive_placements(label, footprint, surfaces.regions, settings)
        else:
            placed = auto_place_all(
                label, surfaces.regions, settings.text_height_mm, settings.min_text_height_mm
            )

        def check_paths(placements):
            stamps = [placement.geometry for placement in placements]
            owners = [
                next(i for i, island in enumerate(islands, 1) if island.covers(stamp.envelope))
                for stamp in stamps
            ]
            output = rewrite(program, union_all(stamps), settings.layers, part_id, stamps=stamps)
            for stamp, (owner, depths) in enumerate(zip(owners, output.coverage, strict=True), 1):
                for layer, removed in enumerate(depths, 1):
                    if removed <= 0:
                        raise SafeSkip(
                            f"Stamp {stamp} on island {owner} removes no extrusion "
                            f"in layer {layer}."
                        )
            return output, len(set(owners))

        if interactive:
            if choose is None:
                from .popup import choose_placement

                placed = choose_placement(
                    footprint,
                    surfaces.regions,
                    placed,
                    settings,
                    job.material,
                    part_id,
                    coverage=check_paths,
                    program=program,
                    job_name=job.output_name,
                    surface_problem=surfaces.problem,
                )
            else:
                placed = choose(
                    footprint, surfaces.regions, placed, settings, job.material, part_id
                )
            if not placed:
                return Outcome("skipped", "Label skipped; file unchanged, no ID consumed.")
        problem = placement_problem(placed, surface)
        if problem:
            raise SafeSkip(problem)
        output, affected = check_paths(placed)
        where = f" on {affected} of {surfaces.parts} parts" if surfaces.parts > 1 else ""
        smallest = min(p.height for p in placed)
        summary = Outcome(
            "stamped",
            f"Stamped {label}{where} · {settings.layers} layers · {smallest:g} mm · "
            f"{output.changed_moves} moves.",
            part_id,
            output.removed_e,
            output.changed_moves,
            len(placed),
            surfaces.parts,
            affected,
        )
        with counter.guard_id(log_path, part_id):
            if preview:
                diagnostic = svg_preview(
                    footprint,
                    surface,
                    placed,
                    program=program,
                    output=output,
                    layer=preview_layer - 1 if preview_layer is not None else None,
                    original=preview_original,
                )
                atomic_write(preview, diagnostic.encode("utf-8"))
            if dry_run:
                return replace(
                    summary,
                    status="preview",
                    message=f"Preview {label}{where}: {output.changed_moves} moves; "
                    "no ID consumed.",
                )
            encoded = output.text.encode("utf-8")
            if path.read_bytes() != original:
                raise SafeSkip("G-code changed during placement; export again")
            row = {
                "transaction": uuid.uuid4().hex,
                "id": part_id,
                "timestamp": now.isoformat(),
                "material": job.material,
                "gcode_filename": job.output_name,
                "object_names": " | ".join(program.objects),
                "computer": socket.gethostname(),
                "layers": settings.layers,
                "text_height_mm": smallest,
                "removed_filament_mm": round(output.removed_e, 7),
                "sha256": digest(encoded),
            }
            counter.prepare(path, original, encoded, row, log_path)
            try:
                atomic_write(path, encoded, mode=stat.S_IMODE(path.stat().st_mode))
            except OSError as exc:
                # A directory fsync can fail AFTER os.replace has committed the file.
                # Distinguish that case from failure before replacement.
                try:
                    observed = path.read_bytes()
                except OSError:
                    observed = None
                if observed == encoded:
                    return replace(
                        summary,
                        status="stamped-pending-audit",
                        message=f"Stamped {label}; write durability/audit recovery pending "
                        f"({exc}). See docs/recovery.md.",
                    )
                if observed != original:
                    return replace(
                        summary,
                        status="verify-output",
                        message=f"Verify output manually: write state is uncertain ({exc}). "
                        "The audit journal is preserved.",
                    )
                counter.recover()
                raise
            try:
                counter.finish()
            except Exception as exc:
                # The source is already safely replaced. Retain the persisted journal
                # and report the distinction; do not falsely claim the file is unchanged.
                hint = (
                    " Close log.csv if it is open in Excel or another program."
                    if isinstance(exc, PermissionError)
                    else ""
                )
                return replace(
                    summary,
                    status="stamped-pending-audit",
                    message=f"Stamped {label}; audit recovery pending ({exc}).{hint} "
                    "See docs/recovery.md.",
                )
    return summary


def demo_data():
    from shapely.geometry import Point, box

    bracket = box(20, 20, 110, 80).buffer(5, quad_segs=12)
    bracket = bracket.difference(Point(33, 67).buffer(4)).difference(Point(97, 67).buffer(4))
    tab = box(122, 20, 138, 80).buffer(2, quad_segs=8)
    footprint = union_all([bracket, tab])
    regions = [bracket.buffer(-2), tab.buffer(-2)]
    settings = Settings(counter_prefix="A")
    placed = auto_place_all("(PETG)", regions, settings.text_height_mm, settings.min_text_height_mm)
    return footprint, regions, placed, settings
