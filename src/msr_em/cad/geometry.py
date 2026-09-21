"""Dimensioned solid geometry for a :class:`~msr_em.models.ComponentSpec`.

Why this module exists
---------------------
``cad_viz.make_cad_figure`` decides a component's size like this::

    radius = 2.0 if comp.kind == "reactor_vessel" else 1.1
    height = 10.0 if comp.kind == "reactor_vessel" else 5.0

Those numbers are not dimensions. They do not depend on the component, they are not traceable to
anything, and nothing records that they are inventions — so a 10 MWth core and a 400 MWth core render
identically and a reader cannot tell. This module replaces that with dimensions **derived from the
attributes the component actually carries** (``nominal_flow_kg_s``, ``design_pressure_bar_g``,
``design_temperature_c``, ``fluid``) and, where a dimension genuinely cannot be derived, records the
assumption in :attr:`ComponentGeometry.dimension_basis` so it is visible in the data rather than
buried in a source file.

The basis strings follow the ``method:`` convention already used by
``msr_em/properties/data/salts.yaml``: a value whose basis starts with ``assumed_`` is an
acknowledged gap, not a dimension. :attr:`ComponentGeometry.assumed_dimensions` enumerates them and
``tests/test_cad_geometry.py`` asserts that every dimension has *some* basis, so a new builder cannot
introduce an unlabelled number.

What is derived, and from what
------------------------------
============================  =========================================================
Dimension                     Basis
============================  =========================================================
nozzle / pipe bore            ``nominal_flow_kg_s`` / (density * assumed velocity)
density used in that          :func:`msr_em.properties.salt` when ``fluid`` names a known
                              salt, otherwise an assumed constant
wall thickness                thin-wall hoop stress from ``design_pressure_bar_g``
internal volume               ``nominal_flow_kg_s`` * assumed residence time / density
shell diameter and length     internal volume plus an assumed length/diameter ratio
head height                   assumed 2:1 semi-elliptical proportion
skid envelopes                assumed, entirely
============================  =========================================================

Honest limits
-------------
* The allowable stress used in the wall-thickness calculation is an **assumed** 100 MPa. The formula
  is the standard thin-wall circumferential-stress relation and ASME BPVC III-5 is cited for it
  (:data:`WALL_THICKNESS_CITATION`), but the allowable value itself has not been transcribed from
  Table HBB-I-14.1, so it is marked ``assumed_`` and must not be used for a design calculation.
* Residence times, aspect ratios and every skid envelope are assumptions. A 400 MWth core sized from
  a 4 s residence time comes out small; that is the assumption speaking, and it is labelled.
* No component geometry is a licensing-grade representation of anything. These are dimensioned
  envelopes suitable for layout, clash review by eye, mass-ballpark, and CAD hand-off.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Final, Literal

import numpy as np

from msr_em.models import ComponentSpec
from msr_em.properties import salt, salt_names
from msr_em.properties.citations import CITATIONS

from .primitives import (
    DEFAULT_SEGMENTS,
    BoundingBox,
    FloatArray,
    Mesh,
    annular_cylinder,
    box,
    cylinder,
    elliptical_head,
    frustum,
)

__all__ = [
    "WALL_THICKNESS_CITATION",
    "ComponentGeometry",
    "ComponentGeometryBuilder",
    "NamedSolid",
    "Port",
    "PortRole",
    "SizingAssumptions",
    "build_component_geometry",
    "citation_for_wall_thickness",
]

PortRole = Literal["inlet", "outlet", "drain", "vent", "utility"]

#: Citation for the *formula*, not for the allowable stress fed into it. See the module docstring.
WALL_THICKNESS_CITATION: Final[str] = "asme_bpvc_iii_5_hbb"

_ASSUMED: Final[str] = "assumed_"


@dataclass(frozen=True, slots=True)
class SizingAssumptions:
    """Every number that is not derived from a :class:`~msr_em.models.ComponentSpec` attribute.

    Collected into one object so that the assumptions are countable and overridable rather than
    scattered through the builders. Changing one of these changes the geometry, which is the point:
    the layout is a function of stated assumptions, not of literals in a plotting call.
    """

    #: Bulk velocity used to turn a mass flow into a flow area. 3 m/s is the usual upper bound for
    #: molten salt in Hastelloy-N piping on erosion grounds, but no source is transcribed for it.
    salt_velocity_m_s: float = 3.0
    #: Cover-gas and off-gas lines run far faster than salt lines.
    gas_velocity_m_s: float = 15.0
    #: Fallback density when ``fluid`` does not name a salt in :mod:`msr_em.properties`.
    fallback_density_kg_m3: float = 2000.0
    #: Fallback temperature for the density lookup when ``design_temperature_c`` is absent.
    fallback_temperature_c: float = 650.0
    #: Vessel internal volume = flow * this / density.
    vessel_residence_time_s: float = 4.0
    #: Heat-exchanger shell-side internal volume = flow * this / density.
    exchanger_residence_time_s: float = 1.5
    #: Shell length / shell diameter for a vertical vessel.
    vessel_aspect_ratio: float = 1.5
    #: Head height / shell diameter. 0.25 is the 2:1 semi-elliptical proportion.
    head_depth_ratio: float = 0.25
    #: Allowable stress in the thin-wall formula. ASSUMED — see the module docstring.
    allowable_stress_mpa: float = 100.0
    #: Weld joint efficiency ``E`` in the thin-wall formula.
    joint_efficiency: float = 1.0
    #: Corrosion allowance added to the calculated thickness.
    corrosion_allowance_m: float = 0.0015
    #: Floor on wall thickness, standing in for handling and fabrication minima.
    minimum_wall_thickness_m: float = 0.006
    #: Envelope of a component that has no derivable size at all (skids, switchgear, blocks).
    skid_footprint_m: tuple[float, float] = (4.0, 3.0)
    skid_height_m: float = 3.0
    #: Volumes for vessels whose duty is not expressed as a flow anywhere in the package.
    drain_tank_volume_m3: float = 30.0
    gas_vessel_volume_m3: float = 12.0
    #: Straight run assumed for a component of kind ``piping``/``pipe_segment``.
    pipe_run_length_m: float = 6.0
    #: Pump proportions, as multiples of the suction bore.
    pump_volute_diameter_ratio: float = 2.5
    pump_volute_height_ratio: float = 1.2
    pump_motor_diameter_ratio: float = 1.2
    pump_motor_height_ratio: float = 2.0
    #: Fraction of the exchanger shell diameter occupied by the tube bundle envelope.
    bundle_diameter_fraction: float = 0.8

    def __post_init__(self) -> None:
        for name in (
            "salt_velocity_m_s",
            "gas_velocity_m_s",
            "fallback_density_kg_m3",
            "vessel_residence_time_s",
            "exchanger_residence_time_s",
            "vessel_aspect_ratio",
            "head_depth_ratio",
            "allowable_stress_mpa",
            "joint_efficiency",
            "minimum_wall_thickness_m",
            "skid_height_m",
            "drain_tank_volume_m3",
            "gas_vessel_volume_m3",
            "pipe_run_length_m",
        ):
            value = float(getattr(self, name))
            if not math.isfinite(value) or value <= 0.0:
                raise ValueError(f"SizingAssumptions.{name} must be finite and positive, got {value!r}")
        if not 0.0 < self.bundle_diameter_fraction < 1.0:
            raise ValueError(f"bundle_diameter_fraction must lie in (0, 1), got {self.bundle_diameter_fraction!r}")


@dataclass(frozen=True, slots=True, eq=False)
class Port:
    """A nozzle: where a pipe is allowed to attach to a component, and pointing which way.

    ``direction`` is the **outward** nozzle axis, pointing away from the component body, regardless of
    whether the port is an inlet or an outlet. The router in :mod:`msr_em.cad.assembly` relies on that
    single convention to push a stub out of both ends of a run before joining them; flow direction
    comes from :attr:`role` and from the ``InterfaceSpec``, never from the geometry.
    """

    name: str
    position: FloatArray
    direction: FloatArray
    diameter_m: float
    role: PortRole
    medium: str = ""

    def __post_init__(self) -> None:
        position = np.asarray(self.position, dtype=np.float64).reshape(3)
        direction = np.asarray(self.direction, dtype=np.float64).reshape(3)
        norm = float(np.linalg.norm(direction))
        if norm == 0.0:
            raise ValueError(f"port {self.name!r} has a zero-length direction, so a pipe stub has nowhere to go")
        object.__setattr__(self, "position", position)
        object.__setattr__(self, "direction", direction / norm)
        if not math.isfinite(self.diameter_m) or self.diameter_m <= 0.0:
            raise ValueError(f"port {self.name!r} needs a positive diameter, got {self.diameter_m!r}")

    @property
    def radius_m(self) -> float:
        return self.diameter_m / 2.0

    def transformed(self, rotation: FloatArray, offset: FloatArray) -> Port:
        return replace(
            self,
            position=rotation @ self.position + offset,
            direction=rotation @ self.direction,
        )

    def __str__(self) -> str:
        where = ", ".join(f"{value:.3f}" for value in self.position)
        return f"{self.name} [{self.role}] at ({where}) DN{self.diameter_m * 1000:.0f}"


@dataclass(frozen=True, slots=True, eq=False)
class NamedSolid:
    """One closed solid within a component, labelled so the STEP tree is readable.

    A component is several solids, not one: a vessel is a shell plus two heads. They are kept
    separate rather than merged because there are no booleans here (see
    :mod:`msr_em.cad.primitives`), so merging would only hide the fact that the shell and the head
    interpenetrate at the flange.
    """

    role: str
    mesh: Mesh
    material: str = ""

    def transformed(self, rotation: FloatArray, offset: FloatArray) -> NamedSolid:
        moved = Mesh(vertices=self.mesh.vertices @ rotation.T + offset, faces=self.mesh.faces)
        return replace(self, mesh=moved)


@dataclass(frozen=True, slots=True, eq=False)
class ComponentGeometry:
    """A dimensioned, port-bearing solid model of one component.

    The local frame convention is uniform and deliberate: **origin at the centre of the footprint on
    grade, body extending towards +z**. So ``z`` in the local frame is elevation above the component's
    own base, and placing a component means setting its base point. That removes the class of bug
    where half the catalogue is centred and half is base-referenced.

    ``dimensions`` and ``dimension_basis`` have the same keys. That is enforced by
    :meth:`check_basis_complete`, which the builder calls, so a dimension without a stated basis
    cannot leave this module.
    """

    tag: str
    kind: str
    system_id: str
    name: str
    solids: tuple[NamedSolid, ...]
    dimensions: Mapping[str, float]
    dimension_basis: Mapping[str, str]
    ports: tuple[Port, ...] = ()
    wall_thickness_m: float = 0.0
    origin: FloatArray = field(default_factory=lambda: np.zeros(3, dtype=np.float64))
    yaw_rad: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "dimensions", dict(self.dimensions))
        object.__setattr__(self, "dimension_basis", dict(self.dimension_basis))
        object.__setattr__(self, "origin", np.asarray(self.origin, dtype=np.float64).reshape(3))

    # -- basis bookkeeping ------------------------------------------------- #

    def check_basis_complete(self) -> None:
        """Raise ``ValueError`` if any dimension lacks a basis, or any basis lacks a dimension."""
        missing = sorted(set(self.dimensions) - set(self.dimension_basis))
        extra = sorted(set(self.dimension_basis) - set(self.dimensions))
        problems: list[str] = []
        if missing:
            problems.append(f"dimension(s) with no recorded basis: {missing}")
        if extra:
            problems.append(f"basis entries with no dimension: {extra}")
        if problems:
            raise ValueError(f"{self.tag}: " + "; ".join(problems))

    @property
    def assumed_dimensions(self) -> tuple[str, ...]:
        """Dimension names whose basis is an admission rather than a derivation."""
        return tuple(sorted(key for key, basis in self.dimension_basis.items() if basis.startswith(_ASSUMED)))

    @property
    def derived_dimensions(self) -> tuple[str, ...]:
        return tuple(sorted(key for key, basis in self.dimension_basis.items() if not basis.startswith(_ASSUMED)))

    @property
    def is_fully_derived(self) -> bool:
        return not self.assumed_dimensions

    # -- geometry ---------------------------------------------------------- #

    def mesh(self) -> Mesh:
        """All solids concatenated. Closed but multi-shell; see :meth:`Mesh.shell_count`."""
        return Mesh.concatenate(item.mesh for item in self.solids)

    @property
    def bounds(self) -> BoundingBox:
        return BoundingBox.union(item.mesh.bounds for item in self.solids)

    def material_volume_m3(self) -> float:
        """Sum of solid volumes: the metal, not the enclosed space.

        For a shelled vessel this is much smaller than :meth:`envelope_volume_m3`, which is the
        observable difference between a shell and the slug ``cad_viz`` drew. Where two solids
        interpenetrate the overlap is double counted, because there are no booleans.
        """
        return float(sum(abs(item.mesh.volume()) for item in self.solids))

    def envelope_volume_m3(self) -> float:
        """Volume of the axis-aligned bounding box."""
        return self.bounds.volume

    def port(self, name: str) -> Port:
        for item in self.ports:
            if item.name == name:
                return item
        known = [item.name for item in self.ports]
        raise KeyError(f"{self.tag} has no port {name!r}; it has {known}")

    def ports_with_role(self, role: PortRole) -> tuple[Port, ...]:
        return tuple(item for item in self.ports if item.role == role)

    def placed(self, origin: FloatArray, yaw_rad: float = 0.0) -> ComponentGeometry:
        """Return this geometry rotated about its own z axis then moved so its base sits at ``origin``.

        Yaw only. Equipment in this layout is vertical, and a rotation about any other axis would put
        a nozzle underground without anything noticing. Rotating the solids as well as the ports is
        deliberate: rotating only the ports would make the picture and the connectivity disagree.
        """
        target = np.asarray(origin, dtype=np.float64).reshape(3)
        rotation = np.array(
            [
                [math.cos(yaw_rad), -math.sin(yaw_rad), 0.0],
                [math.sin(yaw_rad), math.cos(yaw_rad), 0.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        return replace(
            self,
            solids=tuple(item.transformed(rotation, target) for item in self.solids),
            ports=tuple(item.transformed(rotation, target) for item in self.ports),
            origin=target,
            yaw_rad=float(yaw_rad),
        )

    def describe(self) -> str:
        lines = [f"{self.tag} ({self.kind}, system {self.system_id}): {self.name}"]
        for key in sorted(self.dimensions):
            flag = "ASSUMED" if self.dimension_basis[key].startswith(_ASSUMED) else "derived"
            lines.append(f"  {key} = {self.dimensions[key]:.4g}  [{flag}: {self.dimension_basis[key]}]")
        for item in self.ports:
            lines.append(f"  port {item}")
        return "\n".join(lines)

    def __str__(self) -> str:
        return f"ComponentGeometry({self.tag}, {len(self.solids)} solid(s), {len(self.ports)} port(s))"


# --------------------------------------------------------------------------- #
# Basis strings
#
# Free text would drift; these constructors keep the vocabulary small enough that a reader can grep
# for `assumed_` and get the complete list of gaps.
# --------------------------------------------------------------------------- #


def _basis_from_flow(density_basis: str, velocity_m_s: float) -> str:
    return f"derived_from_nominal_flow_kg_s_with_{density_basis}_and_assumed_velocity_{velocity_m_s:g}_m_s"


def _basis_from_volume(volume_basis: str, detail: str) -> str:
    """Chain a basis onto an upstream one without stuttering ``derived_from_derived_from_``."""
    if volume_basis.startswith("derived_from_") or volume_basis.startswith(_ASSUMED):
        return f"{volume_basis}_then_{detail}"
    return f"derived_from_{volume_basis}_then_{detail}"


def _basis_from_pressure(allowable_mpa: float) -> str:
    return (
        "derived_from_design_pressure_bar_g_via_thin_wall_hoop_stress_with_"
        f"assumed_allowable_{allowable_mpa:g}_MPa_ref_{WALL_THICKNESS_CITATION}"
    )


def _assumed(reason: str) -> str:
    return f"{_ASSUMED}{reason}"


# --------------------------------------------------------------------------- #
# Builder
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class ComponentGeometryBuilder:
    """Turns one :class:`~msr_em.models.ComponentSpec` into a :class:`ComponentGeometry`.

    ``segments`` is threaded into every revolved primitive, so the whole plant model has a single
    fidelity knob. Raising it refines the geometry and grows the exported file; it does not change any
    dimension. That separation — fidelity independent of dimension — is what the hardcoded 24 in
    ``cad_viz`` made impossible.
    """

    segments: int = DEFAULT_SEGMENTS
    assumptions: SizingAssumptions = field(default_factory=SizingAssumptions)
    #: Set by :class:`msr_em.cad.assembly.PlantAssembly` once it knows how much space the equipment
    #: it placed actually needs. ``None`` means containment falls back to an assumed envelope.
    containment_radius_m: float | None = None
    containment_height_m: float | None = None

    # -- derivations ------------------------------------------------------- #

    def fluid_density(self, spec: ComponentSpec) -> tuple[float, str]:
        """Density for the component's fluid, plus a basis string naming where it came from.

        ``ComponentSpec.fluid`` is free text emitted by ``synthesis.py`` (``'flibe'``, but also
        ``'flibe to clean fluoride secondary salt'`` and ``'air / cooling service / process sink'``), so
        resolution is by substring against :func:`msr_em.properties.salt_names`. First match wins, and
        anything unmatched falls back to an assumed constant that says so. Matching on a substring is
        crude; the alternative of guessing silently is worse.
        """
        text = (spec.fluid or "").strip().lower()
        for name in salt_names():
            if name in text:
                temperature_c = (
                    spec.design_temperature_c if spec.design_temperature_c is not None else self.assumptions.fallback_temperature_c
                )
                state = salt(name, temperature_c + 273.15, clamp_to_range=True)
                return float(state.density.value), f"msr_em_properties_salt_{name}_density_at_{temperature_c:g}C"
        return self.assumptions.fallback_density_kg_m3, _assumed(
            f"density_{self.assumptions.fallback_density_kg_m3:g}_kg_m3_unrecognised_fluid"
        )

    def _velocity(self, spec: ComponentSpec, density_basis: str) -> float:
        gasish = density_basis.startswith(_ASSUMED) and "gas" in (spec.fluid or "").lower()
        return self.assumptions.gas_velocity_m_s if gasish else self.assumptions.salt_velocity_m_s

    def bore_diameter(self, spec: ComponentSpec) -> tuple[float, str]:
        """Nozzle bore from ``nominal_flow_kg_s``: ``d = sqrt(4 m / (pi rho v))``.

        Continuity, nothing more. When the component carries no flow there is nothing to derive from
        and the bore becomes an assumption scaled off the skid footprint.
        """
        if spec.nominal_flow_kg_s is None or spec.nominal_flow_kg_s <= 0.0:
            return 0.15, _assumed("bore_0.15_m_component_declares_no_nominal_flow")
        density, density_basis = self.fluid_density(spec)
        velocity = self._velocity(spec, density_basis)
        area = float(spec.nominal_flow_kg_s) / (density * velocity)
        return math.sqrt(4.0 * area / math.pi), _basis_from_flow(density_basis, velocity)

    def wall_thickness(self, spec: ComponentSpec, inner_radius_m: float) -> tuple[float, str]:
        """Thin-wall circumferential stress: ``t = P R / (S E - 0.6 P) + corrosion allowance``.

        The form is the standard one (ASME BPVC III-5 for the elevated-temperature class; the
        citation is :data:`WALL_THICKNESS_CITATION`). The allowable stress is **assumed**, so the
        result is an envelope thickness for geometry, not a code calculation. The floor exists because
        the formula returns sub-millimetre thicknesses at these pressures, and a sub-millimetre salt
        vessel is not a thing.
        """
        floor = self.assumptions.minimum_wall_thickness_m
        if spec.design_pressure_bar_g is None or spec.design_pressure_bar_g <= 0.0:
            return floor, _assumed(f"wall_{floor * 1000:g}_mm_component_declares_no_design_pressure")
        pressure_pa = float(spec.design_pressure_bar_g) * 1.0e5
        allowable_pa = self.assumptions.allowable_stress_mpa * 1.0e6 * self.assumptions.joint_efficiency
        denominator = allowable_pa - 0.6 * pressure_pa
        if denominator <= 0.0:
            raise ValueError(
                f"{spec.tag}: design pressure {spec.design_pressure_bar_g} bar g exceeds the assumed allowable stress "
                f"{self.assumptions.allowable_stress_mpa} MPa, so the thin-wall formula has no solution"
            )
        calculated = pressure_pa * inner_radius_m / denominator + self.assumptions.corrosion_allowance_m
        if calculated < floor:
            return floor, _assumed(f"wall_{floor * 1000:g}_mm_fabrication_floor_above_calculated_{calculated * 1000:.2f}_mm")
        return calculated, _basis_from_pressure(self.assumptions.allowable_stress_mpa)

    def internal_volume(self, spec: ComponentSpec, residence_time_s: float, fallback_m3: float) -> tuple[float, str]:
        """Internal volume from ``flow * residence_time / density``, or an assumed volume.

        Residence time is the assumption; the flow and the density are not. So the vessel size does
        track the duty the synthesiser assigned, which is the property ``cad_viz``'s literals lacked.
        """
        if spec.nominal_flow_kg_s is None or spec.nominal_flow_kg_s <= 0.0:
            return fallback_m3, _assumed(f"internal_volume_{fallback_m3:g}_m3_component_declares_no_nominal_flow")
        density, density_basis = self.fluid_density(spec)
        volume = float(spec.nominal_flow_kg_s) * residence_time_s / density
        return volume, f"derived_from_nominal_flow_kg_s_with_{density_basis}_and_assumed_residence_time_{residence_time_s:g}_s"

    def shell_diameter(self, internal_volume_m3: float) -> float:
        """Diameter of a cylinder-plus-two-2:1-heads vessel of a given internal volume.

        ``V = pi D^2 / 4 * (aspect D) + 2 * (2/3) pi (D/2)^2 (ratio D)`` solved for ``D``. Doing it
        analytically rather than iterating keeps the geometry a pure function of the volume.
        """
        aspect = self.assumptions.vessel_aspect_ratio
        ratio = self.assumptions.head_depth_ratio
        coefficient = math.pi * (aspect / 4.0 + ratio / 3.0)
        return float((internal_volume_m3 / coefficient) ** (1.0 / 3.0))

    # -- shell construction ------------------------------------------------ #

    def _domed_head_shell(self, outer_radius_m: float, depth_m: float, wall_m: float, *, pointing_up: bool) -> Mesh:
        """A vessel head as a *shell*: an outer dome with an inner dome subtracted by inversion.

        There are no booleans in :mod:`msr_em.cad.primitives`, so the cavity is represented the way a
        B-rep represents a void — as an inward-oriented surface. The inner dome is
        :meth:`Mesh.flipped`, so its contribution to :meth:`Mesh.volume` is negative and the merged
        mesh's volume is exactly ``V_outer - V_inner``, the metal. The two flat base discs overlap and
        their opposite normals cancel over the bore, leaving the correct annular rim. A boolean
        modeller would produce one trimmed rim face instead of two cancelling discs; this is the
        honest cost of not having one.
        """
        inner_radius = max(outer_radius_m - wall_m, outer_radius_m * 0.05)
        inner_depth = max(depth_m - wall_m, depth_m * 0.05)
        outer = elliptical_head(outer_radius_m, depth_m, self.segments)
        inner = elliptical_head(inner_radius, inner_depth, self.segments).flipped()
        shell = outer.merge(inner)
        if pointing_up:
            return shell
        # A pi rotation, not a mirror: rotation preserves the winding, so the volume stays signed the
        # way it was built. A mirror would silently invert every normal.
        return shell.rotate((1.0, 0.0, 0.0), math.pi).translate((0.0, 0.0, depth_m))

    def _vessel_stack(
        self,
        outer_radius_m: float,
        shell_length_m: float,
        head_depth_m: float,
        wall_m: float,
        material: str,
    ) -> tuple[NamedSolid, ...]:
        """Bottom head, cylindrical shell, top head — all shells, stacked from ``z = 0`` upward."""
        inner_radius = max(outer_radius_m - wall_m, outer_radius_m * 0.5)
        barrel = annular_cylinder(inner_radius, outer_radius_m, shell_length_m, self.segments).translate(
            (0.0, 0.0, head_depth_m + shell_length_m / 2.0)
        )
        bottom = self._domed_head_shell(outer_radius_m, head_depth_m, wall_m, pointing_up=False)
        top = self._domed_head_shell(outer_radius_m, head_depth_m, wall_m, pointing_up=True).translate(
            (0.0, 0.0, head_depth_m + shell_length_m)
        )
        return (
            NamedSolid(role="bottom_head", mesh=bottom, material=material),
            NamedSolid(role="cylindrical_shell", mesh=barrel, material=material),
            NamedSolid(role="top_head", mesh=top, material=material),
        )

    # -- per-kind builders ------------------------------------------------- #

    def _vessel(self, spec: ComponentSpec, residence_time_s: float, fallback_volume_m3: float) -> ComponentGeometry:
        volume, volume_basis = self.internal_volume(spec, residence_time_s, fallback_volume_m3)
        diameter = self.shell_diameter(volume)
        shell_length = diameter * self.assumptions.vessel_aspect_ratio
        head_depth = diameter * self.assumptions.head_depth_ratio
        wall, wall_basis = self.wall_thickness(spec, diameter / 2.0)
        outer_radius = diameter / 2.0 + wall
        bore, bore_basis = self.bore_diameter(spec)
        total_height = shell_length + 2.0 * head_depth
        material = spec.material or ""

        geometry_basis = _basis_from_volume(volume_basis, f"assumed_length_over_diameter_{self.assumptions.vessel_aspect_ratio:g}")
        dimensions = {
            "internal_volume_m3": volume,
            "inside_diameter_m": diameter,
            "shell_length_m": shell_length,
            "head_depth_m": head_depth,
            "wall_thickness_m": wall,
            "overall_height_m": total_height,
            "nozzle_bore_m": bore,
        }
        basis = {
            "internal_volume_m3": volume_basis,
            "inside_diameter_m": geometry_basis,
            "shell_length_m": geometry_basis,
            "head_depth_m": _assumed(f"semi_elliptical_head_depth_over_diameter_{self.assumptions.head_depth_ratio:g}"),
            "wall_thickness_m": wall_basis,
            "overall_height_m": geometry_basis,
            "nozzle_bore_m": bore_basis,
        }
        ports = (
            Port(
                name="outlet",
                position=np.array([outer_radius, 0.0, head_depth + 0.85 * shell_length]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="outlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="inlet",
                position=np.array([-outer_radius, 0.0, head_depth + 0.15 * shell_length]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="drain",
                position=np.array([0.0, 0.0, 0.0]),
                direction=np.array([0.0, 0.0, -1.0]),
                diameter_m=max(bore * 0.5, 0.05),
                role="drain",
                medium=spec.fluid or "",
            ),
            Port(
                name="vent",
                position=np.array([0.0, 0.0, total_height]),
                direction=np.array([0.0, 0.0, 1.0]),
                diameter_m=max(bore * 0.3, 0.05),
                role="vent",
                medium="cover gas",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=self._vessel_stack(outer_radius, shell_length, head_depth, wall, material),
            dimensions=dimensions,
            dimension_basis=basis,
            ports=ports,
            wall_thickness_m=wall,
        )

    def _exchanger(self, spec: ComponentSpec) -> ComponentGeometry:
        base = self._vessel(spec, self.assumptions.exchanger_residence_time_s, self.assumptions.gas_vessel_volume_m3)
        diameter = base.dimensions["inside_diameter_m"]
        shell_length = base.dimensions["shell_length_m"]
        head_depth = base.dimensions["head_depth_m"]
        bore = base.dimensions["nozzle_bore_m"]
        bundle_diameter = diameter * self.assumptions.bundle_diameter_fraction
        bundle = cylinder(bundle_diameter / 2.0, shell_length * 0.9, self.segments).translate((0.0, 0.0, head_depth + shell_length / 2.0))
        dimensions = dict(base.dimensions)
        dimensions["tube_bundle_diameter_m"] = bundle_diameter
        basis = dict(base.dimension_basis)
        basis["tube_bundle_diameter_m"] = _assumed(
            f"bundle_occupies_{self.assumptions.bundle_diameter_fraction:g}_of_shell_bore_individual_tubes_not_modelled"
        )
        outer_radius = diameter / 2.0 + base.wall_thickness_m
        total_height = base.dimensions["overall_height_m"]
        ports = (
            *base.ports[:2],
            Port(
                name="secondary_inlet",
                position=np.array([0.0, -outer_radius, head_depth + 0.25 * shell_length]),
                direction=np.array([0.0, -1.0, 0.0]),
                diameter_m=bore,
                role="inlet",
                medium="secondary fluid",
            ),
            Port(
                name="secondary_outlet",
                position=np.array([0.0, outer_radius, head_depth + 0.75 * shell_length]),
                direction=np.array([0.0, 1.0, 0.0]),
                diameter_m=bore,
                role="outlet",
                medium="secondary fluid",
            ),
            Port(
                name="drain",
                position=np.array([0.0, 0.0, 0.0]),
                direction=np.array([0.0, 0.0, -1.0]),
                diameter_m=max(bore * 0.4, 0.05),
                role="drain",
                medium=spec.fluid or "",
            ),
            Port(
                name="vent",
                position=np.array([0.0, 0.0, total_height]),
                direction=np.array([0.0, 0.0, 1.0]),
                diameter_m=max(bore * 0.3, 0.05),
                role="vent",
                medium="cover gas",
            ),
        )
        return replace(
            base,
            solids=(*base.solids, NamedSolid(role="tube_bundle_envelope", mesh=bundle, material=spec.material or "")),
            dimensions=dimensions,
            dimension_basis=basis,
            ports=ports,
        )

    def _pump(self, spec: ComponentSpec) -> ComponentGeometry:
        bore, bore_basis = self.bore_diameter(spec)
        volute_diameter = bore * self.assumptions.pump_volute_diameter_ratio
        volute_height = bore * self.assumptions.pump_volute_height_ratio
        motor_diameter = bore * self.assumptions.pump_motor_diameter_ratio
        motor_height = bore * self.assumptions.pump_motor_height_ratio
        transition_height = max(volute_height * 0.3, 0.05)
        material = spec.material or ""
        proportion_basis = _basis_from_volume("nozzle_bore_m", "assumed_pump_proportions")

        volute = cylinder(volute_diameter / 2.0, volute_height, self.segments).translate((0.0, 0.0, volute_height / 2.0))
        neck = frustum(volute_diameter / 2.0, motor_diameter / 2.0, transition_height, self.segments).translate(
            (0.0, 0.0, volute_height + transition_height / 2.0)
        )
        motor = cylinder(motor_diameter / 2.0, motor_height, self.segments).translate(
            (0.0, 0.0, volute_height + transition_height + motor_height / 2.0)
        )
        total_height = volute_height + transition_height + motor_height
        dimensions = {
            "nozzle_bore_m": bore,
            "volute_diameter_m": volute_diameter,
            "volute_height_m": volute_height,
            "motor_diameter_m": motor_diameter,
            "motor_height_m": motor_height,
            "overall_height_m": total_height,
        }
        basis = {
            "nozzle_bore_m": bore_basis,
            "volute_diameter_m": proportion_basis,
            "volute_height_m": proportion_basis,
            "motor_diameter_m": _assumed("motor_stack_proportions_pending_vendor_datasheet"),
            "motor_height_m": _assumed("motor_stack_proportions_pending_vendor_datasheet"),
            "overall_height_m": proportion_basis,
        }
        ports = (
            Port(
                name="suction",
                position=np.array([-volute_diameter / 2.0, 0.0, volute_height / 2.0]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="discharge",
                position=np.array([volute_diameter / 2.0, 0.0, volute_height / 2.0]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(
                NamedSolid(role="volute", mesh=volute, material=material),
                NamedSolid(role="motor_transition", mesh=neck, material=material),
                NamedSolid(role="motor", mesh=motor, material=material),
            ),
            dimensions=dimensions,
            dimension_basis=basis,
            ports=ports,
            wall_thickness_m=0.0,
        )

    def _pipe_run(self, spec: ComponentSpec) -> ComponentGeometry:
        bore, bore_basis = self.bore_diameter(spec)
        wall, wall_basis = self.wall_thickness(spec, bore / 2.0)
        length = self.assumptions.pipe_run_length_m
        pipe = annular_cylinder(bore / 2.0, bore / 2.0 + wall, length, self.segments)
        pipe = pipe.rotate((0.0, 1.0, 0.0), math.pi / 2.0).translate((0.0, 0.0, bore / 2.0 + wall))
        dimensions = {"nozzle_bore_m": bore, "wall_thickness_m": wall, "run_length_m": length}
        basis = {
            "nozzle_bore_m": bore_basis,
            "wall_thickness_m": wall_basis,
            "run_length_m": _assumed(f"straight_run_{length:g}_m_pending_routed_layout"),
        }
        elevation = bore / 2.0 + wall
        ports = (
            Port(
                name="inlet",
                position=np.array([-length / 2.0, 0.0, elevation]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="outlet",
                position=np.array([length / 2.0, 0.0, elevation]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(NamedSolid(role="pipe", mesh=pipe, material=spec.material or ""),),
            dimensions=dimensions,
            dimension_basis=basis,
            ports=ports,
            wall_thickness_m=wall,
        )

    def _graphite_block(self, spec: ComponentSpec) -> ComponentGeometry:
        """Moderator assembly as a solid graphite cylinder with a central channel.

        Every dimension is assumed: ``ComponentSpec`` carries no core height, no channel pitch and no
        graphite volume fraction, so there is nothing to derive from. The annulus is not a wall — it
        is a stand-in for the channel array, which is not modelled.
        """
        diameter = 2.0
        height = 2.5
        channel_diameter = 0.3
        assumed = _assumed("moderator_envelope_pending_core_lattice_definition")
        mesh = annular_cylinder(channel_diameter / 2.0, diameter / 2.0, height, self.segments).translate((0.0, 0.0, height / 2.0))
        ports = (
            Port(
                name="inlet",
                position=np.array([-diameter / 2.0, 0.0, height / 2.0]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=channel_diameter,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="outlet",
                position=np.array([diameter / 2.0, 0.0, height / 2.0]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=channel_diameter,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(NamedSolid(role="graphite_assembly", mesh=mesh, material=spec.material or ""),),
            dimensions={"assembly_diameter_m": diameter, "assembly_height_m": height, "channel_diameter_m": channel_diameter},
            dimension_basis={"assembly_diameter_m": assumed, "assembly_height_m": assumed, "channel_diameter_m": assumed},
            ports=ports,
            wall_thickness_m=0.0,
        )

    def _rod_drive(self, spec: ComponentSpec) -> ComponentGeometry:
        """Control-rod drive: a thimble with a drive housing on top. Entirely assumed proportions."""
        thimble_diameter = 0.2
        thimble_length = 3.0
        housing = (0.8, 0.8, 1.0)
        assumed = _assumed("rod_drive_envelope_pending_mechanism_datasheet")
        tube = annular_cylinder(thimble_diameter / 2.0 * 0.8, thimble_diameter / 2.0, thimble_length, self.segments).translate(
            (0.0, 0.0, thimble_length / 2.0)
        )
        head = box(*housing).translate((0.0, 0.0, thimble_length + housing[2] / 2.0))
        ports = (
            Port(
                name="inlet",
                position=np.array([-thimble_diameter / 2.0, 0.0, thimble_length * 0.5]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=0.05,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="outlet",
                position=np.array([thimble_diameter / 2.0, 0.0, thimble_length * 0.5]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=0.05,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(
                NamedSolid(role="thimble", mesh=tube, material=spec.material or ""),
                NamedSolid(role="drive_housing", mesh=head, material=spec.material or ""),
            ),
            dimensions={
                "thimble_diameter_m": thimble_diameter,
                "thimble_length_m": thimble_length,
                "housing_height_m": housing[2],
            },
            dimension_basis={"thimble_diameter_m": assumed, "thimble_length_m": assumed, "housing_height_m": assumed},
            ports=ports,
            wall_thickness_m=thimble_diameter * 0.1,
        )

    def _freeze_plug(self, spec: ComponentSpec) -> ComponentGeometry:
        """Freeze section: two frusta meeting at a waist, which is where the salt plug forms.

        The bore is derived from the drain flow the synthesiser assigned; the waist ratio and the
        cooled length are assumed. A real freeze valve is sized by its freeze/thaw time constant, which
        nothing in this package computes, so that is named as the gap rather than papered over.
        """
        bore, bore_basis = self.bore_diameter(spec)
        wall, wall_basis = self.wall_thickness(spec, bore / 2.0)
        waist_ratio = 0.55
        cone_length = max(bore * 1.5, 0.3)
        waist_length = max(bore * 0.8, 0.2)
        outer = bore / 2.0 + wall
        waist_outer = outer * waist_ratio
        assumed = _assumed("freeze_section_proportions_pending_freeze_thaw_time_constant_model")

        lower = frustum(outer, waist_outer, cone_length, self.segments).translate((0.0, 0.0, cone_length / 2.0))
        middle = cylinder(waist_outer, waist_length, self.segments).translate((0.0, 0.0, cone_length + waist_length / 2.0))
        upper = frustum(waist_outer, outer, cone_length, self.segments).translate(
            (0.0, 0.0, cone_length + waist_length + cone_length / 2.0)
        )
        total = 2.0 * cone_length + waist_length
        ports = (
            Port(
                name="inlet",
                position=np.array([0.0, 0.0, total]),
                direction=np.array([0.0, 0.0, 1.0]),
                diameter_m=bore,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="outlet",
                position=np.array([0.0, 0.0, 0.0]),
                direction=np.array([0.0, 0.0, -1.0]),
                diameter_m=bore,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(
                NamedSolid(role="lower_reducer", mesh=lower, material=spec.material or ""),
                NamedSolid(role="freeze_waist", mesh=middle, material=spec.material or ""),
                NamedSolid(role="upper_reducer", mesh=upper, material=spec.material or ""),
            ),
            dimensions={
                "nozzle_bore_m": bore,
                "wall_thickness_m": wall,
                "waist_diameter_m": 2.0 * waist_outer,
                "overall_height_m": total,
            },
            dimension_basis={
                "nozzle_bore_m": bore_basis,
                "wall_thickness_m": wall_basis,
                "waist_diameter_m": assumed,
                "overall_height_m": assumed,
            },
            ports=ports,
            wall_thickness_m=wall,
        )

    def _containment(self, spec: ComponentSpec) -> ComponentGeometry:
        """Containment as a cylindrical concrete shell with a domed roof.

        The radius and height are taken from :attr:`containment_radius_m` /
        :attr:`containment_height_m` when the caller supplies them, which is how
        :class:`msr_em.cad.assembly.PlantAssembly` sizes containment *around the equipment it has
        already placed* rather than guessing. When they are not supplied the fallback is assumed and
        says so.
        """
        derived = self.containment_radius_m is not None and self.containment_height_m is not None
        radius = self.containment_radius_m if self.containment_radius_m is not None else 15.0
        height = self.containment_height_m if self.containment_height_m is not None else 18.0
        wall, wall_basis = self.wall_thickness(spec, radius)
        wall = max(wall, 0.6)  # a 6 mm concrete containment is not a containment
        basis_value = (
            "derived_from_placed_equipment_envelope_plus_assumed_clearance" if derived else _assumed("containment_envelope_15_m_radius")
        )
        dome_depth = radius * 0.5
        shell = annular_cylinder(radius, radius + wall, height, self.segments).translate((0.0, 0.0, height / 2.0))
        roof = self._domed_head_shell(radius + wall, dome_depth, wall, pointing_up=True).translate((0.0, 0.0, height))
        ports = (
            Port(
                name="inlet",
                position=np.array([-(radius + wall), 0.0, height * 0.5]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=0.6,
                role="inlet",
                medium="penetration",
            ),
            Port(
                name="outlet",
                position=np.array([radius + wall, 0.0, height * 0.5]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=0.6,
                role="outlet",
                medium="penetration",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(
                NamedSolid(role="containment_shell", mesh=shell, material=spec.material or ""),
                NamedSolid(role="containment_dome", mesh=roof, material=spec.material or ""),
            ),
            dimensions={
                "inside_radius_m": radius,
                "cylinder_height_m": height,
                "dome_depth_m": dome_depth,
                "wall_thickness_m": wall,
            },
            dimension_basis={
                "inside_radius_m": basis_value,
                "cylinder_height_m": basis_value,
                "dome_depth_m": _assumed("dome_depth_over_radius_0.5"),
                "wall_thickness_m": _assumed(f"concrete_wall_floor_0.6_m_above_thin_wall_result ({wall_basis})"),
            },
            ports=ports,
            wall_thickness_m=wall,
        )

    def _heat_rejection_tower(self, spec: ComponentSpec) -> ComponentGeometry:
        """Ultimate heat sink as a tapered draught tower. Envelope assumed in full."""
        base_radius = 6.0
        throat_radius = 4.0
        height = 14.0
        assumed = _assumed("heat_rejection_tower_envelope_pending_sink_duty_calculation")
        mesh = frustum(base_radius, throat_radius, height, self.segments).translate((0.0, 0.0, height / 2.0))
        ports = (
            Port(
                name="inlet",
                position=np.array([-base_radius, 0.0, height * 0.2]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=0.8,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="outlet",
                position=np.array([base_radius, 0.0, height * 0.2]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=0.8,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(NamedSolid(role="draught_tower", mesh=mesh, material=spec.material or ""),),
            dimensions={"base_radius_m": base_radius, "throat_radius_m": throat_radius, "height_m": height},
            dimension_basis={"base_radius_m": assumed, "throat_radius_m": assumed, "height_m": assumed},
            ports=ports,
            wall_thickness_m=0.0,
        )

    def _skid(self, spec: ComponentSpec) -> ComponentGeometry:
        """Fallback envelope for any component with no derivable size: a labelled box.

        This is the honest representation of "we do not know how big this is". It is deliberately not
        dressed up as a vessel. Every dimension is marked assumed, so a count of assumed dimensions
        across the plant is a direct measure of how much of the model is still an envelope.
        """
        length, width = self.assumptions.skid_footprint_m
        height = self.assumptions.skid_height_m
        assumed = _assumed(f"generic_equipment_envelope_{length:g}x{width:g}x{height:g}_m_no_dimensional_attributes_on_spec")
        mesh = box(length, width, height).translate((0.0, 0.0, height / 2.0))
        bore, bore_basis = self.bore_diameter(spec)
        ports = (
            Port(
                name="inlet",
                position=np.array([-length / 2.0, 0.0, height / 2.0]),
                direction=np.array([-1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="inlet",
                medium=spec.fluid or "",
            ),
            Port(
                name="outlet",
                position=np.array([length / 2.0, 0.0, height / 2.0]),
                direction=np.array([1.0, 0.0, 0.0]),
                diameter_m=bore,
                role="outlet",
                medium=spec.fluid or "",
            ),
        )
        return ComponentGeometry(
            tag=spec.tag,
            kind=spec.kind,
            system_id=spec.system_id,
            name=spec.name,
            solids=(NamedSolid(role="equipment_envelope", mesh=mesh, material=spec.material or ""),),
            dimensions={"length_m": length, "width_m": width, "height_m": height, "nozzle_bore_m": bore},
            dimension_basis={"length_m": assumed, "width_m": assumed, "height_m": assumed, "nozzle_bore_m": bore_basis},
            ports=ports,
            wall_thickness_m=0.0,
        )

    # -- dispatch ---------------------------------------------------------- #

    def build(self, spec: ComponentSpec) -> ComponentGeometry:
        """Geometry for one component, validated before it is returned.

        Unrecognised kinds fall through to :meth:`_skid` rather than raising, because
        ``synthesis.py`` grows new kinds and a missing geometry recipe should degrade to a labelled
        envelope, not break the whole plant model. The envelope's basis records that it happened.
        """
        assumptions = self.assumptions
        match spec.kind:
            case "reactor_vessel":
                geometry = self._vessel(spec, assumptions.vessel_residence_time_s, assumptions.drain_tank_volume_m3)
            case "drain_tank":
                geometry = self._vessel(spec, assumptions.vessel_residence_time_s, assumptions.drain_tank_volume_m3)
            case "cover_gas_vessel" | "offgas_holdup" | "expansion_tank":
                geometry = self._vessel(spec, assumptions.vessel_residence_time_s, assumptions.gas_vessel_volume_m3)
            case "primary_hx" | "heat_exchanger" | "intermediate_hx":
                geometry = self._exchanger(spec)
            case "pump" | "primary_pump" | "secondary_pump":
                geometry = self._pump(spec)
            case "piping" | "pipe_segment":
                geometry = self._pipe_run(spec)
            case "moderator" | "reflector":
                geometry = self._graphite_block(spec)
            case "control_rod_drive":
                geometry = self._rod_drive(spec)
            case "freeze_plug":
                geometry = self._freeze_plug(spec)
            case "containment":
                geometry = self._containment(spec)
            case "ultimate_heat_sink":
                geometry = self._heat_rejection_tower(spec)
            case _:
                geometry = self._skid(spec)

        geometry.check_basis_complete()
        for solid in geometry.solids:
            solid.mesh.validate()
        return geometry


def build_component_geometry(
    spec: ComponentSpec,
    *,
    segments: int = DEFAULT_SEGMENTS,
    assumptions: SizingAssumptions | None = None,
) -> ComponentGeometry:
    """Convenience wrapper around :class:`ComponentGeometryBuilder`."""
    builder = ComponentGeometryBuilder(segments=segments, assumptions=assumptions or SizingAssumptions())
    return builder.build(spec)


def citation_for_wall_thickness() -> str:
    """One-line rendering of the standard the wall-thickness *formula* comes from.

    Resolving through :data:`msr_em.properties.citations.CITATIONS` rather than writing the reference
    out here means the reference cannot drift from the registry the rest of the platform checks.
    """
    return str(CITATIONS[WALL_THICKNESS_CITATION])
