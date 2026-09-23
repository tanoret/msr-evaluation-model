"""Tabular geometry review and reproducible CAD handoff files."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import asdict

from .assembly import PlantAssembly
from .export_step import assembly_dimension_report, assembly_step_text, validate_step_text
from .export_stl import binary_stl_bytes


def dimension_records(assembly: PlantAssembly, tag: str | None = None) -> list[dict[str, str | float]]:
    return [
        {"Component": placed.tag, "Dimension": name, "Value": value, "Basis": placed.geometry.dimension_basis[name]}
        for placed in assembly.components
        if tag is None or placed.tag == tag
        for name, value in placed.geometry.dimensions.items()
    ]


def port_records(assembly: PlantAssembly, tag: str | None = None) -> list[dict[str, str | float]]:
    return [
        {
            "Component": placed.tag,
            "Port": port.name,
            "Role": port.role,
            "X (m)": float(port.position[0]),
            "Y (m)": float(port.position[1]),
            "Z (m)": float(port.position[2]),
            "Diameter (m)": port.diameter_m,
            "Medium": port.medium,
        }
        for placed in assembly.components
        if tag is None or placed.tag == tag
        for port in placed.geometry.ports
    ]


def clearance_records(assembly: PlantAssembly) -> list[dict[str, str | float]]:
    """Containment intentionally encloses equipment and is excluded from pair review."""
    equipment = {placed.tag for placed in assembly.components if placed.geometry.kind != "containment"}
    return [
        {"Component A": first, "Component B": second, "Envelope gap (m)": gap}
        for first, second, gap in assembly.component_envelope_clearances()
        if first in equipment and second in equipment
    ]


def route_records(assembly: PlantAssembly) -> list[dict[str, str | float]]:
    return [
        {
            "Interface": run.interface_tag,
            "From": f"{run.source_tag}.{run.source_port}",
            "To": f"{run.target_tag}.{run.target_port}",
            "Bore (m)": run.bore_m,
            "Length (m)": run.centreline_length_m,
            "Medium": run.medium,
        }
        for run in assembly.pipe_runs
    ]


def _csv(records: list[dict[str, str | float]]) -> str:
    stream = io.StringIO(newline="")
    if records:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return stream.getvalue()


def cad_export_files(assembly: PlantAssembly) -> dict[str, bytes]:
    """Export the full, unsectioned assembly. Fail before offering invalid STEP."""
    step, entities, solids = assembly_step_text(assembly)
    validation = validate_step_text(step)
    if not validation.is_valid:
        raise ValueError(validation.failure_summary())
    stl, omitted = binary_stl_bytes(assembly.total_mesh())
    manifest = {
        "variant_id": assembly.variant_id,
        "units": "metre",
        "segments": assembly.segments,
        "components": len(assembly.components),
        "building_solids": len(assembly.structures),
        "plant_areas": len(assembly.areas),
        "pipe_runs": len(assembly.pipe_runs),
        "step_entities": entities,
        "step_solids": solids,
        "stl_degenerate_triangles_omitted": omitted,
        "geometry": "Faceted assembly; full solids without display clipping",
        "shared_nozzles": assembly.shared_nozzle_count,
        "unrouted_interfaces": [asdict(item) for item in assembly.unrouted_interfaces],
        "envelope": {"minimum_m": assembly.bounding_box.minimum.tolist(), "maximum_m": assembly.bounding_box.maximum.tolist()},
    }
    return {
        "assembly.step": step.encode(),
        "assembly.stl": stl,
        "dimensions.csv": _csv(dimension_records(assembly)).encode(),
        "ports.csv": _csv(port_records(assembly)).encode(),
        "routes.csv": _csv(route_records(assembly)).encode(),
        "clearances.csv": _csv(clearance_records(assembly)).encode(),
        "assembly_hierarchy.csv": _csv(
            [{"Component": p.tag, "Parent": p.parent_tag or "", "Plant area": p.area_id} for p in assembly.components]
        ).encode(),
        "plant_areas.csv": _csv(
            [
                {
                    "Area": a.name,
                    "Floor (m)": a.floor_m,
                    "East minimum (m)": float(a.bounds.minimum[0]),
                    "East maximum (m)": float(a.bounds.maximum[0]),
                    "North minimum (m)": float(a.bounds.minimum[1]),
                    "North maximum (m)": float(a.bounds.maximum[1]),
                }
                for a in assembly.areas
            ]
        ).encode(),
        "dimension_basis.md": assembly_dimension_report(assembly).encode(),
        "manifest.json": json.dumps(manifest, indent=2, sort_keys=True).encode(),
    }


def cad_export_zip(files: dict[str, bytes]) -> bytes:
    """Stable file order and timestamps allow byte-for-byte comparison between runs."""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload)
    return stream.getvalue()
