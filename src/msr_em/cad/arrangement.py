"""Equipment areas and reactor subassemblies for a conceptual plant arrangement.

Area order and elevations are layout assumptions. Dimensions come from the
component geometry. Internal parts are sized relative to their host vessel.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from msr_em.models import ComponentSpec

from .geometry import ComponentGeometry, NamedSolid
from .primitives import BoundingBox, Mesh, annular_cylinder, box, cylinder, elliptical_head, pipe_along_path, torus


@dataclass(frozen=True, slots=True)
class PlantArea:
    area_id: str
    name: str
    bounds: BoundingBox
    floor_m: float
    equipment_tags: tuple[str, ...]


AREA_NAMES = {
    "reactor": "Reactor cell",
    "primary": "Primary heat transport",
    "secondary": "Intermediate heat transport",
    "power": "Power conversion",
    "rejection": "Heat rejection yard",
    "drain": "Drain tank cell",
    "fuel": "Fuel and salt services",
    "offgas": "Off-gas treatment",
    "electrical": "Electrical and control",
    "services": "Auxiliary services",
}


def equipment_area(spec: ComponentSpec) -> str:
    system, zone = spec.system_id, spec.zone.lower()
    if spec.kind == "ultimate_heat_sink" or "heat rejection" in zone or system == "service_water":
        return "rejection"
    if "drain" in system or "freeze" in system or spec.kind in ("drain_tank", "freeze_plug"):
        return "drain"
    if system.startswith(("secondary", "intermediate")):
        return "secondary"
    if system.startswith("primary"):
        return "primary"
    if system == "power_conversion":
        return "power"
    if system.startswith(("offgas", "cover_gas")):
        return "offgas"
    if system.startswith(("fuel", "salt_sampling", "redox", "chemistry", "corrosion", "waste")):
        return "fuel"
    if system in ("reactor", "reactor_core", "moderator_reflector", "reactivity_control", "reactor_auxiliary"):
        return "electrical" if "control room" in zone and "reactor" not in zone else "reactor"
    if system in (
        "normal_power",
        "emergency_power",
        "ups_system",
        "grounding_lightning",
        "electrical_power",
        "control_system",
        "protection_system",
        "instrumentation_controls",
        "nuclear_instrumentation",
    ):
        return "electrical"
    if "primary" in zone or zone == "heat exchanger cell":
        return "primary"
    if "secondary" in zone or "intermediate" in zone:
        return "secondary"
    return "services"


def is_reactor_part(spec: ComponentSpec) -> bool:
    return spec.kind in {
        "core_internals",
        "moderator",
        "reflector",
        "moderator_support",
        "hold_down",
        "thermal_shield",
        "neutron_shield",
        "biological_shield",
        "vessel_head",
        "control_rod",
        "control_rod_drive",
        "instrumentation_penetration",
    } or (spec.kind == "support_structure" and spec.system_id == "reactor_core")


def reactor_part(spec: ComponentSpec, vessel: ComponentGeometry, index: int, segments: int) -> ComponentGeometry:
    """Closed geometric envelopes, dimensioned relative to the actual vessel.

    These are arrangement envelopes, without internal material/channel detail.
    The dimension basis explicitly records every assumed ratio.
    """
    radius = float(vessel.dimensions.get("inside_radius_m", vessel.bounds.size[0] / 2))
    height = float(vessel.bounds.size[2])
    kind = spec.kind
    r, h, z = radius * 0.72, height * 0.65, height * 0.18
    x = y = 0.0
    if kind in ("control_rod", "control_rod_drive"):
        theta = 2 * math.pi * (index % 3) / 3
        x, y = 0.45 * radius * math.cos(theta), 0.45 * radius * math.sin(theta)
        r = radius * (0.07 if kind == "control_rod" else 0.13)
        h = height * (0.75 if kind == "control_rod" else 0.4)
        z = height * (0.25 if kind == "control_rod" else 1.0)
        mesh = cylinder(r, h, segments).translate(np.array([x, y, z + h / 2]))
    elif kind == "vessel_head":
        h, z = height * 0.12, height * 0.9
        mesh = elliptical_head(radius, h, segments).translate(np.array([0.0, 0.0, z]))
    elif kind in ("thermal_shield", "neutron_shield", "biological_shield"):
        inner, outer = {"thermal_shield": (1.08, 1.16), "neutron_shield": (1.25, 1.48), "biological_shield": (1.65, 2.25)}[kind]
        r, h, z = radius * outer, height * 0.93, 0.0
        mesh = annular_cylinder(radius * inner, r, h, segments).translate(np.array([0.0, 0.0, h / 2]))
    elif kind in ("reflector", "hold_down", "moderator_support", "support_structure"):
        r, h = radius * 0.88, height * 0.1
        z = height * (0.06 if "bottom" in spec.name.lower() or "support" in kind else 0.8)
        mesh = annular_cylinder(radius * 0.55, r, h, segments).translate(np.array([0.0, 0.0, z + h / 2]))
    else:
        mesh = cylinder(r, h, segments).translate(np.array([0.0, 0.0, z + h / 2]))
    dims = {"envelope_radius_m": r, "envelope_height_m": h, "base_elevation_above_vessel_m": z}
    return ComponentGeometry(
        spec.tag,
        spec.kind,
        spec.system_id,
        spec.name,
        (NamedSolid("arrangement_envelope", mesh, spec.material or ""),),
        dims,
        dict.fromkeys(
            dims, f"assumed_layout: {kind} arrangement envelope scaled to host {vessel.tag}; internal construction is unspecified"
        ),
    )


def compact_accessory(geometry: ComponentGeometry, spec: ComponentSpec, segments: int = 32) -> ComponentGeometry:
    """Keep instrument/valve envelopes at equipment scale instead of room scale."""
    if "transmitter" in spec.kind or spec.kind in ("radiation_monitor", "position_indicator"):
        target = 0.45
    elif "valve" in spec.kind:
        target = max(0.65, max((p.diameter_m for p in geometry.ports), default=0.1) * 3)
    elif spec.kind in ("controller", "electrical_panel"):
        target = 1.8
    elif spec.kind in ("cooling_system", "scram_actuator", "access_equipment"):
        target = 2.4
    else:
        return _equipment_solids(geometry, spec, segments)
    scale = min(1.0, target / float(max(geometry.bounds.size)))

    def dimensional_scale(key: str) -> float:
        return scale ** (3 if key.endswith("_m3") else 2 if key.endswith("_m2") else 1) if key.endswith(("_m", "_m2", "_m3")) else 1.0

    scaled = replace(
        geometry,
        solids=tuple(replace(s, mesh=s.mesh.scale(scale)) for s in geometry.solids),
        ports=tuple(replace(p, position=p.position * scale, diameter_m=p.diameter_m * scale) for p in geometry.ports),
        dimensions={k: v * dimensional_scale(k) for k, v in geometry.dimensions.items()},
        dimension_basis={k: f"assumed_layout: {target:g} m maximum {spec.kind} envelope; {v}" for k, v in geometry.dimension_basis.items()},
        wall_thickness_m=geometry.wall_thickness_m * scale,
    )
    return _equipment_solids(scaled, spec, segments)


def _equipment_solids(geometry: ComponentGeometry, spec: ComponentSpec, segments: int = 32) -> ComponentGeometry:
    """Recognizable arrangement shapes within each existing equipment envelope."""
    process = {
        "cooling_system",
        "chemistry_skid",
        "fuel_feed",
        "decay_heat_remover",
        "redox_controller",
        "shield_cooler",
        "service_water_system",
        "instrument_air_system",
        "offgas_compressor",
        "power_block",
        "diesel_generator",
    }
    accessory = "valve" in spec.kind or "transmitter" in spec.kind
    if spec.kind not in process and not accessory:
        return geometry
    length, width, height = map(float, geometry.bounds.size)
    solids = []

    def add(role: str, mesh: Mesh, material: str = "steel") -> None:
        solids.append(NamedSolid(role, mesh, material))

    if accessory:
        diameter = max((p.diameter_m for p in geometry.ports), default=0.05)
        radius = min(width * 0.28, max(diameter * 0.75, 0.08))
        z = height * 0.45
        body = cylinder(radius, length, segments).rotate(np.array([0.0, 1.0, 0.0]), math.pi / 2)
        add("valve_body" if "valve" in spec.kind else "instrument_body", body.translate(np.array([0.0, 0.0, z])))
        add("stem", cylinder(radius * 0.22, height * 0.5, segments).translate(np.array([0.0, 0.0, height * 0.6])))
        if "valve" in spec.kind:
            add(
                "handwheel",
                torus(radius * 1.5, radius * 0.12, segments, max(8, segments // 2)).translate(np.array([0.0, 0.0, height * 0.85])),
            )
        else:
            add("instrument_head", box(width * 0.45, width * 0.5, height * 0.3).translate(np.array([0.0, 0.0, height * 0.8])))
    else:
        add("skid_base", box(length, width, height * 0.05).translate(np.array([0.0, 0.0, height * 0.025])), "structural steel")
        for y in (-width * 0.25, width * 0.25):
            radius = min(width * 0.18, height * 0.3)
            body = cylinder(radius, length * 0.72, segments).rotate(np.array([0.0, 1.0, 0.0]), math.pi / 2)
            role = "turbomachinery_envelope" if spec.kind == "power_block" else "heat_transfer_or_process_vessel"
            add(role, body.translate(np.array([0.0, y, height * 0.48])))
            for x in (-length * 0.24, length * 0.24):
                add(
                    "saddle", box(length * 0.1, radius * 1.5, height * 0.27).translate(np.array([x, y, height * 0.185])), "structural steel"
                )
        add("local_panel", box(length * 0.17, width * 0.12, height * 0.7).translate(np.array([-length * 0.36, 0.0, height * 0.4])))
    for port in geometry.ports:
        inner = port.position - port.direction * min(length, width) * 0.2
        add(f"nozzle_{port.name}", pipe_along_path(np.array([inner, port.position]), port.radius_m, segments))
    return replace(
        geometry,
        solids=tuple(solids),
        dimension_basis={
            key: f"assumed_layout: conceptual {spec.kind} equipment envelope and internal proportions; {basis}"
            for key, basis in geometry.dimension_basis.items()
        },
    )


def arrange_equipment(
    geometries: list[ComponentGeometry],
    specs: dict[str, ComponentSpec],
    gap: float,
    aisle: float,
) -> tuple[list[ComponentGeometry], tuple[PlantArea, ...], dict[str, str]]:
    """Pack related equipment in rows separated by service aisles.

    Process bays occupy the north row in flow order. Salt and electrical services
    occupy the south row. Drain tanks have a separate floor below the reactor.
    """
    grouped: dict[str, list[ComponentGeometry]] = {}
    for geometry in geometries:
        grouped.setdefault(equipment_area(specs[geometry.tag]), []).append(geometry)
    local: dict[str, tuple[list[ComponentGeometry], float, float, float]] = {}
    margin = max(1.5, gap / 2)
    for area_id, items in grouped.items():
        items.sort(key=lambda g: (g.kind != "reactor_vessel", g.system_id, g.tag))
        floor = -max(float(g.bounds.size[2]) for g in items) - 3.0 if area_id == "drain" else 0.0
        area = sum((g.bounds.size[0] + gap) * (g.bounds.size[1] + gap) for g in items)
        row_limit = max(8.0, math.sqrt(float(area)) * 1.2, max(float(g.bounds.size[0]) for g in items) + 2 * margin)
        row_x = row_y = margin
        row_height = max_x = 0.0
        placed = []
        for geometry in items:
            width, depth = float(geometry.bounds.size[0]), float(geometry.bounds.size[1])
            if row_x > margin and row_x + width + margin > row_limit:
                row_x = margin
                row_y += row_height + gap
                row_height = 0.0
            offset = np.array([row_x - geometry.bounds.minimum[0], row_y - geometry.bounds.minimum[1], floor - geometry.bounds.minimum[2]])
            placed.append(geometry.placed(offset))
            row_x += width + gap
            row_height = max(row_height, depth)
            max_x = max(max_x, row_x - gap + margin)
        local[area_id] = placed, max_x, row_y + row_height + margin, floor
    placed_all = []
    areas = []
    assignments = {}
    for row, area_ids in enumerate(
        (("reactor", "primary", "secondary", "power", "rejection"), ("drain", "fuel", "offgas", "electrical", "services"))
    ):
        x = 0.0
        for area_id in area_ids:
            if area_id not in local:
                continue
            equipment, width, depth, floor = local[area_id]
            y = 0.0 if row == 0 else -aisle - depth
            offset = np.array([x, y, 0.0])
            placed = [replace(g.placed(offset), origin=g.origin + offset) for g in equipment]
            high = max(float(g.bounds.maximum[2]) for g in placed)
            areas.append(
                PlantArea(
                    area_id,
                    AREA_NAMES[area_id],
                    BoundingBox(np.array([x, y, floor]), np.array([x + width, y + depth, high + 2.0])),
                    floor,
                    tuple(g.tag for g in placed),
                )
            )
            assignments.update({g.tag: area_id for g in placed})
            placed_all.extend(placed)
            x += width + gap
    return placed_all, tuple(areas), assignments


def building_solids(areas: tuple[PlantArea, ...]) -> tuple[NamedSolid, ...]:
    """Open building cutaways: foundation, rear wall, corner columns, and roof beams."""
    solids = []
    for area in areas:
        low, high = area.bounds.minimum, area.bounds.maximum
        width, depth = high[0] - low[0], high[1] - low[1]
        cx, cy = (low[0] + high[0]) / 2, (low[1] + high[1]) / 2

        def add(
            role: str, size: tuple[float, float, float], center: tuple[float, float, float], material: str, area_id: str = area.area_id
        ) -> None:
            solids.append(NamedSolid(f"{area_id}_{role}", box(*size).translate(np.asarray(center)), material))

        add("foundation", (width, depth, 0.35), (cx, cy, area.floor_m - 0.175), "concrete")
        if area.area_id == "rejection":
            continue
        h = high[2] - area.floor_m
        add("rear_wall", (width, 0.25, h * 0.65), (cx, high[1], area.floor_m + h * 0.325), "concrete")
        for xi in (low[0], high[0]):
            for yi in (low[1], high[1]):
                add("column", (0.22, 0.22, h), (xi, yi, area.floor_m + h / 2), "structural steel")
            add("roof_beam", (0.22, depth, 0.3), (xi, cy, high[2]), "structural steel")
        add("roof_beam", (width, 0.22, 0.3), (cx, high[1], high[2]), "structural steel")
    return tuple(solids)
