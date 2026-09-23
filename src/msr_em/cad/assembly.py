"""Place equipment in plant areas and route pipes between their actual nozzles.

The default arrangement groups the reactor, primary and intermediate heat
transport, power conversion, drain tanks, and support systems. Reactor internals
belong to their vessel. The drain cell is below the reactor floor. Open building
cutaways are dimensioned from the equipment and included in CAD exports.

Area adjacency, envelope proportions, and building dimensions are conceptual
arrangement assumptions. Pipe routes are checked against independent equipment
envelopes. Pipe-to-pipe interference and structural penetration design require
separate checks. Functional and internal connections remain in the interface
inventory without being drawn as process piping.

The radial layout is retained through ``LayoutOptions(mode="radial")`` for
reproducing earlier assemblies.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

from msr_em.models import ComponentSpec, InterfaceSpec, PlantDesignPackage
from msr_em.topology import TopologyBuilder

from .arrangement import PlantArea, arrange_equipment, building_solids, compact_accessory, is_reactor_part, reactor_part
from .geometry import ComponentGeometry, ComponentGeometryBuilder, NamedSolid, Port, PortRole, SizingAssumptions
from .primitives import DEFAULT_SEGMENTS, BoundingBox, FloatArray, Mesh, pipe_along_path

__all__ = [
    "LayoutOptions",
    "PipeRun",
    "PlacedComponent",
    "PlantAssembly",
    "PlantAssemblyBuilder",
    "UnroutedInterface",
]


@dataclass(frozen=True, slots=True)
class LayoutOptions:
    """Spacing knobs for the layout. Every one of them is an assumption about plant arrangement."""

    mode: Literal["plant", "radial"] = "plant"
    #: Minimum separation between independent equipment envelopes.
    loop_clearance_m: float = 2.0
    #: Floor on the loop circle radius, so a two-component loop is still a loop.
    minimum_loop_radius_m: float = 6.0
    #: Service corridor width in plant mode; radial ring spacing in legacy mode.
    ring_pitch_m: float = 6.0
    #: Gap between the outermost placed equipment and the containment wall.
    containment_clearance_m: float = 8.0
    #: Straight stub pushed out of a nozzle before the run is allowed to turn.
    pipe_stub_m: float = 0.8
    #: Elevation difference above which a run gets a vertical riser instead of a straight shot.
    riser_threshold_m: float = 0.25
    #: Intermediate points generated along a primary-loop arc, so loop piping is curved.
    loop_arc_points: int = 3

    def __post_init__(self) -> None:
        if self.mode not in ("plant", "radial"):
            raise ValueError("layout mode must be plant or radial")
        for name in ("loop_clearance_m", "minimum_loop_radius_m", "ring_pitch_m", "containment_clearance_m", "pipe_stub_m"):
            value = float(getattr(self, name))
            if not math.isfinite(value) or value <= 0.0:
                raise ValueError(f"LayoutOptions.{name} must be finite and positive, got {value!r}")
        if self.loop_arc_points < 0:
            raise ValueError(f"loop_arc_points cannot be negative, got {self.loop_arc_points}")


@dataclass(frozen=True, slots=True, eq=False)
class PlacedComponent:
    """One component's geometry in world coordinates, plus where it sits in the flow."""

    geometry: ComponentGeometry
    on_primary_loop: bool = False
    flow_index: int | None = None
    parent_tag: str | None = None
    area_id: str = ""

    @property
    def tag(self) -> str:
        return self.geometry.tag

    @property
    def system_id(self) -> str:
        return self.geometry.system_id

    def __str__(self) -> str:
        where = "primary loop" if self.on_primary_loop else self.system_id
        return f"{self.tag} @ ({', '.join(f'{v:.2f}' for v in self.geometry.origin)}) [{where}]"


@dataclass(frozen=True, slots=True, eq=False)
class PipeRun:
    """A routed, swept pipe solid between two nozzles.

    ``path`` is the polyline the sweep followed. ``path[0]`` is exactly the source port position and
    ``path[-1]`` exactly the target port position, so a consumer can check the connection without
    inspecting the mesh.
    """

    interface_tag: str
    source_tag: str
    target_tag: str
    source_port: str
    target_port: str
    medium: str
    bore_m: float
    path: FloatArray
    mesh: Mesh

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", np.asarray(self.path, dtype=np.float64).reshape(-1, 3))

    @property
    def start(self) -> FloatArray:
        return np.asarray(self.path[0], dtype=np.float64)

    @property
    def end(self) -> FloatArray:
        return np.asarray(self.path[-1], dtype=np.float64)

    @property
    def centreline_length_m(self) -> float:
        return float(np.sum(np.linalg.norm(np.diff(self.path, axis=0), axis=1)))

    def __str__(self) -> str:
        return (
            f"{self.interface_tag}: {self.source_tag}.{self.source_port} -> {self.target_tag}.{self.target_port} DN{self.bore_m * 1000:.0f}"
        )


@dataclass(frozen=True, slots=True)
class UnroutedInterface:
    """An interface that has no pipe solid, and why. Never silently dropped."""

    interface_tag: str
    source_tag: str
    target_tag: str
    reason: str

    def __str__(self) -> str:
        return f"{self.interface_tag} ({self.source_tag} -> {self.target_tag}): {self.reason}"


@dataclass(frozen=True, slots=True, eq=False)
class PlantAssembly:
    """A positioned, piped, dimensioned solid model of a whole plant design package.

    Build it with :meth:`from_package`. The object is a snapshot: it holds world-coordinate geometry,
    so exporting it twice gives byte-identical output for the same inputs.
    """

    variant_id: str
    components: tuple[PlacedComponent, ...]
    pipe_runs: tuple[PipeRun, ...]
    unrouted_interfaces: tuple[UnroutedInterface, ...]
    primary_loop_order: tuple[str, ...]
    primary_loop_reason: str
    shared_nozzle_count: int
    segments: int
    areas: tuple[PlantArea, ...] = ()
    structures: tuple[NamedSolid, ...] = ()

    # -- construction ------------------------------------------------------ #

    @classmethod
    def from_package(
        cls,
        package: PlantDesignPackage,
        *,
        segments: int = DEFAULT_SEGMENTS,
        assumptions: SizingAssumptions | None = None,
        layout: LayoutOptions | None = None,
    ) -> PlantAssembly:
        builder = PlantAssemblyBuilder(
            package=package,
            segments=segments,
            assumptions=assumptions or SizingAssumptions(),
            layout=layout or LayoutOptions(),
        )
        return builder.build()

    # -- queries ----------------------------------------------------------- #

    @property
    def component_count(self) -> int:
        return len(self.components)

    @property
    def pipe_run_count(self) -> int:
        return len(self.pipe_runs)

    def __len__(self) -> int:
        return len(self.components)

    def __iter__(self) -> Iterator[PlacedComponent]:
        return iter(self.components)

    def component(self, tag: str) -> PlacedComponent:
        for item in self.components:
            if item.tag == tag:
                return item
        raise KeyError(f"no placed component with tag {tag!r}; known tags include {[c.tag for c in self.components[:8]]}")

    def by_system(self) -> dict[str, tuple[PlacedComponent, ...]]:
        """Placed components grouped by ``system_id``, systems and members both sorted by tag."""
        grouped: dict[str, list[PlacedComponent]] = {}
        for item in self.components:
            grouped.setdefault(item.system_id, []).append(item)
        return {key: tuple(sorted(value, key=lambda item: item.tag)) for key, value in sorted(grouped.items())}

    def component_envelope_clearances(self) -> tuple[tuple[str, str, float], ...]:
        """All component pairs and their envelope gaps, sorted by gap and tag.

        This is a broad-phase layout diagnostic. A zero gap identifies envelopes
        that touch or overlap; it does not establish a solid-to-solid clash.
        """
        components = sorted((item for item in self.components if item.parent_tag is None), key=lambda item: item.tag)
        result: list[tuple[str, str, float]] = []
        for index, first in enumerate(components):
            for second in components[index + 1 :]:
                gap = first.geometry.bounds.clearance_to(second.geometry.bounds)
                result.append((first.tag, second.tag, gap))
        return tuple(sorted(result, key=lambda item: (item[2], item[0], item[1])))

    def pipe_run(self, interface_tag: str) -> PipeRun:
        for item in self.pipe_runs:
            if item.interface_tag == interface_tag:
                return item
        raise KeyError(f"no pipe run for interface {interface_tag!r}")

    @property
    def bounding_box(self) -> BoundingBox:
        boxes = [item.geometry.bounds for item in self.components]
        boxes.extend(item.mesh.bounds for item in self.pipe_runs)
        boxes.extend(item.mesh.bounds for item in self.structures)
        return BoundingBox.union(boxes)

    def total_mesh(self) -> Mesh:
        """Every component solid and every pipe run concatenated into one mesh.

        Multi-shell by construction (see :mod:`msr_em.cad.primitives`), so :meth:`Mesh.is_closed` is
        the meaningful watertightness check on the result and :attr:`Mesh.euler_characteristic` is a
        sum over shells rather than 2.
        """
        parts: list[Mesh] = [item.geometry.mesh() for item in self.components]
        parts.extend(item.mesh for item in self.structures)
        parts.extend(item.mesh for item in self.pipe_runs)
        return Mesh.concatenate(parts)

    def total_material_volume_m3(self) -> float:
        """Sum of component and pipe material volumes. Overlaps are double counted; no booleans."""
        total = sum(item.geometry.material_volume_m3() for item in self.components)
        total += sum(abs(item.mesh.volume()) for item in self.pipe_runs)
        return float(total)

    def iter_solids(self) -> tuple[tuple[str, str, Mesh], ...]:
        """``(name, description, mesh)`` for every solid, in a stable order, for the exporters.

        Flat rather than nested: STL has no concept of assembly structure at all, and the STEP writer
        wants one ``PRODUCT_DEFINITION`` per named solid. Keeping the flattening here means both
        exporters see the same list in the same order.
        """
        rows: list[tuple[str, str, Mesh]] = []
        for placed in self.components:
            geometry = placed.geometry
            for solid in geometry.solids:
                description = f"{geometry.name} [{geometry.kind}] {solid.role}"
                if solid.material:
                    description = f"{description}, {solid.material}"
                rows.append((f"{geometry.tag}_{solid.role}", description, solid.mesh))
        for run in self.pipe_runs:
            rows.append((f"{run.interface_tag}_pipe", f"routed pipe {run.source_tag} to {run.target_tag}, {run.medium}", run.mesh))
        for index, solid in enumerate(self.structures):
            rows.append((f"building_{index}_{solid.role}", f"assumed building arrangement, {solid.material}", solid.mesh))
        return tuple(rows)

    def assumed_dimension_count(self) -> int:
        """How many dimensions across the whole assembly are admissions rather than derivations."""
        return sum(len(item.geometry.assumed_dimensions) for item in self.components)

    def dimension_count(self) -> int:
        return sum(len(item.geometry.dimensions) for item in self.components)

    def describe(self) -> str:
        lines = [
            f"PlantAssembly for variant {self.variant_id}",
            f"  components: {self.component_count}, solids: {len(self.iter_solids())}, tessellation: {self.segments} segments",
            f"  primary loop in flow order: {' -> '.join(self.primary_loop_order) or '(none found)'}",
            f"  pipe runs: {self.pipe_run_count} routed, {len(self.unrouted_interfaces)} unrouted",
            f"  shared nozzles: {self.shared_nozzle_count} (interfaces that reused an already-used port)",
            f"  dimensions: {self.dimension_count()} total, {self.assumed_dimension_count()} assumed",
            f"  extent: {self.bounding_box}",
        ]
        if self.primary_loop_reason:
            lines.append(f"  primary loop not laid out in flow order: {self.primary_loop_reason}")
        for item in self.unrouted_interfaces:
            lines.append(f"  unrouted: {item}")
        return "\n".join(lines)

    def __str__(self) -> str:
        return f"PlantAssembly({self.variant_id}, {self.component_count} components, {self.pipe_run_count} pipe runs)"


class _NozzleAllocator:
    """Hands out ports round-robin and counts how often one had to be reused.

    ``InterfaceSpec`` names two component tags and no nozzles, so which nozzle a line lands on is not
    in the source data. Round-robin spreads lines over the available ports of the right role and the
    reuse count is reported, rather than inventing a nozzle per interface and implying the
    arrangement was designed.
    """

    def __init__(self) -> None:
        self._used: dict[tuple[str, str], int] = {}
        self.shared: int = 0

    def take(self, geometry: ComponentGeometry, role: PortRole) -> Port:
        candidates = geometry.ports_with_role(role)
        if not candidates:
            candidates = geometry.ports
        if not candidates:
            raise ValueError(f"{geometry.tag} has no ports at all, so nothing can be connected to it")
        key = (geometry.tag, role)
        index = self._used.get(key, 0)
        if index >= len(candidates):
            self.shared += 1
        self._used[key] = index + 1
        return candidates[index % len(candidates)]


@dataclass(frozen=True, slots=True)
class PlantAssemblyBuilder:
    """Builds a :class:`PlantAssembly`. Deterministic: same package in, same coordinates out."""

    package: PlantDesignPackage
    segments: int = DEFAULT_SEGMENTS
    assumptions: SizingAssumptions = field(default_factory=SizingAssumptions)
    layout: LayoutOptions = field(default_factory=LayoutOptions)

    # -- layout ------------------------------------------------------------ #

    def _footprint(self, geometry: ComponentGeometry) -> float:
        """Largest horizontal dimension, which is what the circle-packing needs."""
        size = geometry.bounds.size
        return float(max(size[0], size[1]))

    def _loop_radius(self, geometries: Sequence[ComponentGeometry]) -> float:
        """Circle radius such that the loop components fit around it without touching.

        ``sum(footprint + clearance) = 2 pi R`` treats each component as occupying an arc equal to its
        own width. Crude, but it means the loop grows with the equipment instead of being a constant,
        which is the property the hardcoded zone table lacked.
        """
        if not geometries:
            return self.layout.minimum_loop_radius_m
        perimeter = sum(self._footprint(item) + self.layout.loop_clearance_m for item in geometries)
        return max(perimeter / (2.0 * math.pi), self.layout.minimum_loop_radius_m)

    def _place_loop(self, geometries: Sequence[ComponentGeometry]) -> tuple[list[ComponentGeometry], float]:
        """Place loop components on a circle in flow order, each yawed so its outlet faces downstream.

        Flow runs counter-clockwise seen from above, so at polar angle ``theta`` the flow direction is
        the tangent ``(-sin theta, cos theta)``. Local geometry puts the outlet on ``+x``, so the yaw
        that aligns outlet with flow is ``theta + pi/2``. Rotating the solids, not just the ports,
        keeps the picture and the connectivity in agreement.
        """
        radius = self._loop_radius(geometries)
        count = len(geometries)
        # Arc length alone does not bound the gap between unequal equipment envelopes.
        # Check the placed geometry and enlarge the circle until every pair clears.
        for _ in range(128):
            placed = []
            for index, geometry in enumerate(geometries):
                theta = 2.0 * math.pi * index / max(count, 1)
                origin = np.array([radius * math.cos(theta), radius * math.sin(theta), 0.0], dtype=np.float64)
                placed.append(geometry.placed(origin, yaw_rad=theta + math.pi / 2.0))
            bounds = [item.bounds for item in placed]
            if all(a.clearance_to(b) >= self.layout.loop_clearance_m for index, a in enumerate(bounds) for b in bounds[index + 1 :]):
                return placed, radius
            radius *= 1.15
        raise ValueError("could not find a primary loop layout with the requested envelope clearance")

    def _place_outer(
        self,
        geometries: Sequence[ComponentGeometry],
        start_radius_m: float,
        occupied: Sequence[ComponentGeometry] = (),
    ) -> list[ComponentGeometry]:
        """Place non-loop equipment on concentric rings outside the loop.

        Ring capacity is the circumference divided by the ring pitch, so an outer ring holds more than
        an inner one and the plant spreads instead of piling up. Yaw is the polar angle, which points
        each unit's inlet back towards the plant centre.
        """
        placed: list[ComponentGeometry] = []
        ring = 0
        slot = 0
        occupied_bounds = [item.bounds for item in occupied]
        for geometry in geometries:
            for _ in range(10000):
                radius = start_radius_m + ring * self.layout.ring_pitch_m
                capacity = max(4, int(2.0 * math.pi * radius / self.layout.ring_pitch_m))
                if slot >= capacity:
                    ring += 1
                    slot = 0
                    continue
                theta = 2.0 * math.pi * slot / capacity
                origin = np.array([radius * math.cos(theta), radius * math.sin(theta), 0.0], dtype=np.float64)
                candidate = geometry.placed(origin, yaw_rad=theta)
                slot += 1
                bounds = candidate.bounds
                if all(bounds.clearance_to(other) >= self.layout.loop_clearance_m for other in occupied_bounds):
                    placed.append(candidate)
                    occupied_bounds.append(bounds)
                    break
            else:
                raise ValueError(f"could not place {geometry.tag} with the requested envelope clearance")
        return placed

    # -- routing ----------------------------------------------------------- #

    def _arc_waypoints(self, start: FloatArray, end: FloatArray) -> list[FloatArray]:
        """Intermediate points on the loop circle between two stub ends.

        Without these, loop piping is a chord across the circle and cuts the corner through whatever
        is inside it. With them the run follows the loop, which is both what a real hot leg does and
        what makes the swept solid look like piping rather than a strut.
        """
        count = self.layout.loop_arc_points
        if count <= 0:
            return []
        start_radius = float(np.linalg.norm(start[:2]))
        end_radius = float(np.linalg.norm(end[:2]))
        if start_radius < 1.0e-6 or end_radius < 1.0e-6:
            return []
        start_angle = math.atan2(float(start[1]), float(start[0]))
        end_angle = math.atan2(float(end[1]), float(end[0]))
        sweep = (end_angle - start_angle) % (2.0 * math.pi)
        if sweep > math.pi:
            sweep -= 2.0 * math.pi
        points: list[FloatArray] = []
        for step in range(1, count + 1):
            fraction = step / (count + 1)
            angle = start_angle + sweep * fraction
            radius = start_radius + (end_radius - start_radius) * fraction
            height = float(start[2]) + (float(end[2]) - float(start[2])) * fraction
            points.append(np.array([radius * math.cos(angle), radius * math.sin(angle), height], dtype=np.float64))
        return points

    def _route(self, source: Port, target: Port, *, along_loop: bool) -> FloatArray:
        """Polyline from one nozzle to another: stub out, optional riser or arc, stub in.

        The two endpoints are exactly the port positions, which is the contract the sweep relies on to
        make the pipe land on the nozzle. There is no clash avoidance; see the module docstring.
        """
        stub = self.layout.pipe_stub_m
        start = np.asarray(source.position, dtype=np.float64)
        end = np.asarray(target.position, dtype=np.float64)
        start_stub = start + source.direction * stub
        end_stub = end + target.direction * stub

        middle: list[FloatArray] = []
        if along_loop:
            middle = self._arc_waypoints(start_stub, end_stub)
        elif abs(float(start_stub[2]) - float(end_stub[2])) > self.layout.riser_threshold_m:
            middle = [np.array([start_stub[0], start_stub[1], end_stub[2]], dtype=np.float64)]
        return np.asarray(np.vstack([start, start_stub, *middle, end_stub, end]), dtype=np.float64)

    def _build_run(
        self,
        interface: InterfaceSpec,
        source: ComponentGeometry,
        target: ComponentGeometry,
        allocator: _NozzleAllocator,
        *,
        along_loop: bool,
    ) -> PipeRun | UnroutedInterface:
        try:
            source_port = allocator.take(source, "outlet")
            target_port = allocator.take(target, "inlet")
            bore = min(source_port.diameter_m, target_port.diameter_m)
            path = self._route(source_port, target_port, along_loop=along_loop)
            mesh = pipe_along_path(path, bore / 2.0, self.segments)
        except ValueError as error:
            return UnroutedInterface(
                interface_tag=interface.tag,
                source_tag=interface.source_tag,
                target_tag=interface.target_tag,
                reason=f"sweep failed: {error}",
            )
        return PipeRun(
            interface_tag=interface.tag,
            source_tag=interface.source_tag,
            target_tag=interface.target_tag,
            source_port=source_port.name,
            target_port=target_port.name,
            medium=interface.medium,
            bore_m=bore,
            path=path,
            mesh=mesh,
        )

    # -- assembly ---------------------------------------------------------- #

    def build(self) -> PlantAssembly:
        topology = TopologyBuilder(self.package).build()
        flow_order: list[ComponentSpec] = topology.primary_loop_flow_order()
        loop_tags = tuple(item.tag for item in flow_order)
        loop_reason = topology.primary_loop_reason

        builder = ComponentGeometryBuilder(segments=self.segments, assumptions=self.assumptions)
        if self.layout.mode == "plant":
            return self._build_plant(builder, loop_tags, loop_reason)
        loop_specs = list(flow_order)
        deferred = [spec for spec in self.package.components if spec.kind == "containment"]
        deferred_tags = {spec.tag for spec in deferred}
        outer_specs = sorted(
            (spec for spec in self.package.components if spec.tag not in set(loop_tags) and spec.tag not in deferred_tags),
            key=lambda spec: (spec.system_id, spec.tag),
        )

        loop_geometries = [builder.build(spec) for spec in loop_specs]
        placed_loop, loop_radius = self._place_loop(loop_geometries)
        loop_extent = max((self._footprint(item) for item in loop_geometries), default=0.0)
        start_radius = loop_radius + loop_extent / 2.0 + self.layout.ring_pitch_m

        outer_geometries = [builder.build(spec) for spec in outer_specs]
        placed_outer = self._place_outer(outer_geometries, start_radius, occupied=placed_loop)

        placed: list[PlacedComponent] = [
            PlacedComponent(geometry=geometry, on_primary_loop=True, flow_index=index) for index, geometry in enumerate(placed_loop)
        ]
        placed.extend(PlacedComponent(geometry=geometry) for geometry in placed_outer)

        # Containment is sized from what has already been placed. This is the one derived-from-layout
        # dimension in the package, and the reason containment is built after everything else.
        if deferred:
            envelope = BoundingBox.union(item.geometry.bounds for item in placed)
            horizontal = max((float(np.linalg.norm(item.geometry.mesh().vertices[:, :2], axis=1).max()) for item in placed), default=0.0)
            vertical = 0.0 if envelope.is_empty else float(envelope.maximum[2])
            containment_builder = replace(
                builder,
                containment_radius_m=horizontal + self.layout.containment_clearance_m,
                containment_height_m=vertical + self.layout.containment_clearance_m,
            )
            for spec in deferred:
                geometry = containment_builder.build(spec)
                placed.append(PlacedComponent(geometry=geometry.placed(np.zeros(3, dtype=np.float64))))

        geometry_by_tag: Mapping[str, ComponentGeometry] = {item.tag: item.geometry for item in placed}
        adjacent = self._loop_adjacent_pairs(loop_tags)
        allocator = _NozzleAllocator()
        runs: list[PipeRun] = []
        unrouted: list[UnroutedInterface] = []
        for interface in sorted(self.package.interfaces, key=lambda item: item.tag):
            source = geometry_by_tag.get(interface.source_tag)
            target = geometry_by_tag.get(interface.target_tag)
            if source is None or target is None:
                missing = interface.source_tag if source is None else interface.target_tag
                unrouted.append(
                    UnroutedInterface(
                        interface_tag=interface.tag,
                        source_tag=interface.source_tag,
                        target_tag=interface.target_tag,
                        reason=f"no geometry was built for {missing!r}",
                    )
                )
                continue
            along_loop = (interface.source_tag, interface.target_tag) in adjacent
            result = self._build_run(interface, source, target, allocator, along_loop=along_loop)
            if isinstance(result, PipeRun):
                runs.append(result)
            else:
                unrouted.append(result)

        return PlantAssembly(
            variant_id=self.package.variant_id,
            components=tuple(placed),
            pipe_runs=tuple(runs),
            unrouted_interfaces=tuple(unrouted),
            primary_loop_order=loop_tags,
            primary_loop_reason=loop_reason,
            shared_nozzle_count=allocator.shared,
            segments=self.segments,
        )

    def _build_plant(self, builder: ComponentGeometryBuilder, loop_tags: tuple[str, ...], loop_reason: str) -> PlantAssembly:
        specs = {spec.tag: spec for spec in self.package.components}
        vessel_spec = next((s for s in specs.values() if s.kind == "reactor_vessel"), None)
        vessel = builder.build(vessel_spec) if vessel_spec else None
        children = [s for s in specs.values() if vessel and is_reactor_part(s)]
        child_tags = {s.tag for s in children}
        equipment = [
            compact_accessory(builder.build(s), s, self.segments)
            for s in specs.values()
            if s.kind != "containment" and s.tag not in child_tags
        ]
        arranged, areas, assignment = arrange_equipment(equipment, specs, self.layout.loop_clearance_m, self.layout.ring_pitch_m)
        order = {tag: i for i, tag in enumerate(loop_tags)}
        placed = [PlacedComponent(g, g.tag in order, order.get(g.tag), area_id=assignment[g.tag]) for g in arranged]
        if vessel:
            host = next(p.geometry for p in placed if p.tag == vessel.tag)
            for index, spec in enumerate(children):
                geometry = reactor_part(spec, vessel, index, self.segments).placed(host.origin)
                placed.append(PlacedComponent(geometry, parent_tag=host.tag, area_id="reactor"))
        nuclear = [p for p in placed if p.area_id in ("reactor", "primary", "drain")]
        if nuclear:
            bounds = BoundingBox.union(p.geometry.bounds for p in nuclear)
            center = bounds.center.copy()
            center[2] = bounds.minimum[2] - 0.5
            radius = max(float(np.linalg.norm(p.geometry.mesh().vertices[:, :2] - center[:2], axis=1).max()) for p in nuclear)
            containment_builder = replace(
                builder,
                containment_radius_m=radius + self.layout.containment_clearance_m,
                containment_height_m=float(bounds.size[2]) + self.layout.containment_clearance_m,
            )
            placed.extend(
                PlacedComponent(containment_builder.build(s).placed(center), area_id="reactor")
                for s in specs.values()
                if s.kind == "containment"
            )
        placed.sort(key=lambda p: (0, order[p.tag]) if p.tag in order else (1, p.area_id, p.tag))
        by_tag = {p.tag: p for p in placed}
        allocator = _NozzleAllocator()
        runs, unrouted = [], []
        from .routing import route_in_plant

        for interface in sorted(self.package.interfaces, key=lambda i: i.tag):
            source, target = by_tag.get(interface.source_tag), by_tag.get(interface.target_tag)
            medium = interface.medium.lower()
            non_pipe = any(word in medium for word in ("mechanical", "signal", "electrical", "radiation", "heat transfer", "rejected heat"))
            reason = None
            if source is None or target is None:
                reason = "interface endpoint has no placed geometry"
            elif (
                non_pipe
                or source.parent_tag
                or target.parent_tag
                or source.geometry.kind == "containment"
                or target.geometry.kind == "containment"
            ):
                reason = "functional or internal connection; no external pipe is represented"
            if reason:
                unrouted.append(UnroutedInterface(interface.tag, interface.source_tag, interface.target_tag, reason))
                continue
            assert source is not None and target is not None
            try:
                src_role: PortRole = (
                    "drain"
                    if target.area_id == "drain" and source.area_id != "drain" and source.geometry.ports_with_role("drain")
                    else "outlet"
                )
                src = allocator.take(source.geometry, src_role)
                dst = allocator.take(target.geometry, "inlet")
                bore = min(src.diameter_m, dst.diameter_m)
                obstacles = [
                    p.geometry.bounds
                    for p in placed
                    if p.tag not in (source.tag, target.tag) and p.parent_tag is None and p.geometry.kind != "containment"
                ]
                path = route_in_plant(src, dst, obstacles, self.layout.pipe_stub_m, bore, gravity=src_role == "drain")
                runs.append(
                    PipeRun(
                        interface.tag,
                        source.tag,
                        target.tag,
                        src.name,
                        dst.name,
                        medium,
                        bore,
                        path,
                        pipe_along_path(path, bore / 2, self.segments),
                    )
                )
            except ValueError as error:
                unrouted.append(UnroutedInterface(interface.tag, source.tag, target.tag, str(error)))
        return PlantAssembly(
            self.package.variant_id,
            tuple(placed),
            tuple(runs),
            tuple(unrouted),
            loop_tags,
            loop_reason,
            allocator.shared,
            self.segments,
            areas,
            building_solids(areas),
        )

    @staticmethod
    def _loop_adjacent_pairs(loop_tags: Sequence[str]) -> frozenset[tuple[str, str]]:
        """Ordered ``(upstream, downstream)`` pairs of the closed loop, including the wrap-around."""
        if len(loop_tags) < 2:
            return frozenset()
        return frozenset((loop_tags[index], loop_tags[(index + 1) % len(loop_tags)]) for index in range(len(loop_tags)))
