from __future__ import annotations

from dataclasses import dataclass
from math import copysign, exp, log10, pi, sqrt
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from msr_scope_v1 import ScopeV1

from .models import PlantDesignPackage
from .properties import celsius, salt, salt_for_family, solid
from .scenarios import REGISTRY
from .step4_models import (
    RUNTIME_PRESETS,
    HeatTransferPath,
    HeatTransferSurface,
    HydraulicLoopSpec,
    MechanicsConfig,
    SaltPropertyState,
    Step4Config,
    Step4DesignBasis,
    Step4ExecutionBundle,
    Step4Summary,
    StructureNodeSpec,
)

#: Read-only projections of :data:`msr_em.scenarios.REGISTRY`. Before P6 these were two
#: hand-maintained literals that disagreed with the step 3 pair on the family of
#: ``planned_load_follow`` and ``heat_exchanger_tube_leak`` and on the category of
#: ``station_blackout``. The registry is the source of truth; do not add entries here.
SCENARIO_LIBRARY: dict[str, dict[str, str]] = REGISTRY.legacy_library("thermal_hydraulics")
SCENARIO_DESCRIPTIONS: dict[str, str] = REGISTRY.legacy_descriptions("thermal_hydraulics")

G_M_S2 = 9.81


@dataclass(slots=True)
class _State:
    time_s: float
    demand_frac: float
    power_frac: float
    core_temp_c: float
    graphite_temp_c: float
    vessel_temp_c: float
    intermediate_temp_c: float
    bop_temp_c: float
    freeze_plug_temp_c: float
    drain_tank_temp_c: float
    primary_flow_kg_s: float
    intermediate_flow_kg_s: float
    secondary_flow_kg_s: float
    line_solid_frac: float
    freeze_plug_liquid_frac: float
    drain_frac: float
    trip_latched: bool
    drain_open: bool
    trip_time_s: float | None
    natural_circ_established: bool
    vessel_creep_usage: float
    hx_creep_usage: float
    graphite_damage_proxy: float
    notes: list[str]
    event_flags: set[str]


def scenario_labels() -> list[str]:
    return list(SCENARIO_DESCRIPTIONS.keys())


def scenario_label(name: str) -> str:
    meta = SCENARIO_LIBRARY.get(name)
    return meta["label"] if meta else name.replace("_", " ").title()


def scenario_description(name: str) -> str:
    return SCENARIO_DESCRIPTIONS.get(name, "")


def applicable_step4_scenarios(scope: ScopeV1) -> list[str]:
    """Thermal-hydraulic scenarios this scope admits, in registry (event-class) order.

    The drain-down case is withdrawn for a variant that has no drain path or no circulating
    fuel, because there is nothing to drain -- an applicability question the registry cannot
    answer from event classes alone.
    """
    allowed = REGISTRY.applicable("thermal_hydraulics", scope.safety_basis.event_categories, scope.safety_basis.scenario_families)
    if scope.design_variant.drain_system == "none_applicable" or scope.design_variant.fuel_form == "static_salt_fuel":
        allowed = [item for item in allowed if item != "freeze_plug_drain_down"]
    return allowed or ["steady_state", "planned_load_follow", "loss_of_forced_circulation", "loss_of_heat_sink"]


def build_step4_default_config(scope: ScopeV1, mode: str = "engineering") -> Step4Config:
    mode = mode if mode in {"exploratory", "engineering", "review", "custom"} else "engineering"
    preset = RUNTIME_PRESETS.get(mode, RUNTIME_PRESETS["engineering"])
    scenarios = applicable_step4_scenarios(scope)
    scenario = "planned_load_follow" if "planned_load_follow" in scenarios else scenarios[0]
    sink_temp = 35.0 if scope.design_variant.power_conversion in {"rankine", "hybrid", "not_yet_defined"} else 80.0
    if scope.design_variant.power_conversion == "process_heat":
        sink_temp = 120.0
    if scope.design_variant.power_conversion == "brayton":
        sink_temp = 45.0
    return Step4Config(
        mode=mode,  # type: ignore[arg-type]
        hydraulics={
            "enable_natural_circulation": bool(preset["enable_natural_circulation"]),
            "pump_coastdown_time_s": 110.0 if scope.design_variant.primary_configuration == "pool_integral" else 90.0,
            "fouling_fraction": 0.04 if scope.design_variant.salt_family == "fluoride" else 0.07,
        },
        thermal={
            "scenario": scenario,
            "dt_s": float(preset["dt_s"]),
            "end_time_s": float(preset["end_time_s"]),
            "event_time_s": 240.0,
            "output_stride": int(float(preset["output_stride"])),
            "load_follow_target_frac": 0.75,
            "ambient_temp_c": 35.0,
            "ultimate_sink_temp_c": sink_temp,
            "startup_heater_power_mw": 0.08 if scope.design_variant.power_class == "test_or_micro" else 0.18,
        },
        mechanics={
            "mode": str(preset["mechanical_mode"]),
            "restraint_factor": 0.55 if scope.design_variant.primary_configuration == "pool_integral" else 0.65,
            "creep_relaxation_factor": 0.35,
        },
        phase_change={
            "mode": "enthalpy_with_relocation" if scope.design_variant.drain_system != "none_applicable" else "enthalpy",
            "restart_heater_power_mw": 0.10 if scope.design_variant.power_class == "test_or_micro" else 0.25,
            "plug_cooling_available": scope.design_variant.drain_system != "none_applicable",
            "allow_relocation_to_drain_tank": scope.design_variant.drain_system != "none_applicable",
        },
    )


def _salt_name(scope: ScopeV1) -> str:
    system = scope.design_variant.salt_system
    return "custom molten salt" if system == "custom" else system.replace("_", " ")


def _secondary_name(scope: ScopeV1) -> str:
    if scope.design_variant.power_conversion == "process_heat":
        return "process heat transfer salt"
    if scope.design_variant.intermediate_loop == "present":
        return "intermediate heat transport salt"
    return "secondary heat transport fluid"


def _salt_properties(salt_family: str, temp_c: float, salt_system: str | None = None) -> SaltPropertyState:
    """Salt state at ``temp_c`` from :mod:`msr_em.properties`, the single source of truth.

    This function used to carry its own inline fits. Those fits disagreed with the ones in
    ``synthesis`` and ``step3_openmc``: the same fluoride specific heat appeared as 1.9, 1.8 and
    1.65 kJ/(kg K) across the three modules, so the thermal and neutronic models of one reactor were
    built on different salts. All three now resolve through ``properties.salt``.

    ``clamp_to_range=True`` is deliberate. A drain-down transient walks the salt temperature down
    towards ambient, and the cited density fits are linear over the liquid range only -- evaluated at
    400 K one of them returns a negative density. Holding the correlation at the edge of its cited
    window keeps the transient numerically meaningful, and the substitution is recorded in the
    returned value's ``method`` field rather than hidden.
    """
    resolved = salt_for_family(salt_family, salt_system)
    state = salt(resolved, celsius(float(temp_c)), clamp_to_range=True)
    return SaltPropertyState(
        reference_temp_c=float(temp_c),
        density_kg_m3=state.density.value,
        cp_j_kg_k=state.cp.value,
        viscosity_pa_s=state.viscosity.value,
        conductivity_w_m_k=state.thermal_conductivity.value,
        prandtl=state.prandtl.value,
        thermal_expansion_1_k=state.thermal_expansion.value,
    )


def _nominal_primary_temp(scope: ScopeV1, package: PlantDesignPackage) -> float:
    return float(package.simulation_defaults.nominal_fuel_temp_c)


def _nominal_graphite_temp(scope: ScopeV1, nominal_primary_temp_c: float) -> float:
    return nominal_primary_temp_c - (18.0 if scope.design_variant.moderator != "none" else 8.0)


def _nominal_vessel_temp(scope: ScopeV1, nominal_primary_temp_c: float) -> float:
    return nominal_primary_temp_c - 28.0


def _nominal_intermediate_temp(scope: ScopeV1, nominal_primary_temp_c: float) -> float:
    drop = 55.0 if scope.design_variant.intermediate_loop == "present" else 40.0
    if scope.design_variant.power_conversion == "process_heat":
        drop = 35.0
    return nominal_primary_temp_c - drop


def _nominal_bop_temp(scope: ScopeV1, nominal_intermediate_temp_c: float) -> float:
    if scope.design_variant.power_conversion == "process_heat":
        return nominal_intermediate_temp_c - 20.0
    if scope.design_variant.power_conversion == "rankine":
        return nominal_intermediate_temp_c - 45.0
    if scope.design_variant.power_conversion == "brayton":
        return nominal_intermediate_temp_c - 28.0
    return nominal_intermediate_temp_c - 35.0


def _solidus_liquidus(scope: ScopeV1) -> tuple[float, float]:
    if scope.design_variant.salt_family == "chloride":
        solidus = 390.0
        liquidus = 430.0
    else:
        if scope.design_variant.salt_system in {"flinak", "lif_naf_kf"}:
            solidus = 455.0
            liquidus = 485.0
        else:
            solidus = 440.0
            liquidus = 470.0
    return solidus, liquidus


def _target_velocity(scope: ScopeV1) -> float:
    if scope.design_variant.primary_configuration == "pool_integral":
        return 1.25
    if scope.design_variant.power_class == "commercial":
        return 2.20
    return 1.55


def _loop_spec(
    label: str,
    fluid: str,
    nominal_flow_kg_s: float,
    density_kg_m3: float,
    length_m: float,
    elevation_m: float,
    delta_t_c: float,
    roughness_mm: float,
    has_pump: bool = True,
    active: bool = True,
) -> HydraulicLoopSpec:
    velocity = max(
        0.35, min(2.6, nominal_flow_kg_s / max(density_kg_m3, 1.0) / max(1e-6, nominal_flow_kg_s / max(density_kg_m3, 1.0) / 1.25))
    )
    # Keep the hydraulic diameter explicit and stable rather than solving a nonlinear problem.
    volumetric_flow_m3_s = nominal_flow_kg_s / max(density_kg_m3, 1.0)
    design_velocity = max(0.35, min(2.6, velocity))
    area = max(0.0025, volumetric_flow_m3_s / max(design_velocity, 1e-6))
    diameter = max(0.05, sqrt(4.0 * area / pi))
    density = max(density_kg_m3, 1.0)
    dynamic_head_bar = 0.5 * density * design_velocity**2 / 1.0e5
    nominal_dp = (0.085 + 0.02 * length_m / max(diameter, 0.05)) * dynamic_head_bar
    return HydraulicLoopSpec(
        loop_id=label.lower().replace(" ", "_"),
        label=label,
        fluid=fluid,
        length_m=length_m,
        hydraulic_diameter_m=diameter,
        flow_area_m2=area,
        elevation_change_m=elevation_m,
        roughness_mm=roughness_mm,
        nominal_flow_kg_s=nominal_flow_kg_s,
        nominal_delta_t_c=delta_t_c,
        nominal_pressure_drop_bar=max(nominal_dp, 0.02),
        active=active,
        has_pump=has_pump,
    )


#: Representative metal temperatures (deg C) at which each structural node's properties are
#: evaluated when no transient temperature is available. Metal properties vary enough over
#: 300-700 C that evaluating them at the wrong end of that span is the error this whole change
#: exists to remove, so the evaluation point is named per node rather than left implicit.
_STRUCTURE_REFERENCE_TEMP_C: dict[str, float] = {
    "graphite": 675.0,
    "vessel": 650.0,
    "hx_metal": 620.0,
    "drain_tank_shell": 480.0,
}


def _structure_specs(scope: ScopeV1, power_mw: float, reference_temp_c: float | None = None) -> list[StructureNodeSpec]:
    """Structural thermal nodes, with material properties resolved through :mod:`msr_em.properties`.

    The specific heats here were previously bare literals, and the graphite one was wrong by a factor
    of 2.4: it used 710 J/(kg K), which is the room-temperature value, for a moderator operating near
    950 K where the Butland-Maddison evaluation gives about 1730. Because graphite is the largest
    thermal mass in a moderated core, that single number set the core's entire heat-absorbing
    capacity and therefore every decay-heat ride-through time this platform reported.

    Masses and exchange areas remain power-law sizing fits and are still uncited; ``STATUS.md``
    carries that as a separate open item. What changed is that the *material* properties are now
    traceable and temperature-dependent.
    """
    moderated = scope.design_variant.moderator != "none"
    graphite_mass = 2400.0 * max(power_mw / 10.0, 1.0) ** 0.82 if moderated else 180.0
    vessel_mass = 1800.0 * max(power_mw / 10.0, 1.0) ** 0.78
    hx_mass = 1300.0 * max(power_mw / 10.0, 1.0) ** 0.82
    drain_shell_mass = 800.0 * max(power_mw / 10.0, 1.0) ** 0.70

    def at(node_id: str) -> float:
        return celsius(reference_temp_c if reference_temp_c is not None else _STRUCTURE_REFERENCE_TEMP_C[node_id])

    graphite = solid("graphite", at("graphite"), clamp_to_range=True)
    vessel = solid("hastelloy_n", at("vessel"), clamp_to_range=True)
    hx_metal = solid("hastelloy_n", at("hx_metal"), clamp_to_range=True)
    drain_metal = solid("hastelloy_n", at("drain_tank_shell"), clamp_to_range=True)

    return [
        StructureNodeSpec(
            node_id="graphite",
            label="Graphite / in-core structure",
            material="graphite" if moderated else "reflector structure",
            mass_kg=graphite_mass,
            heat_capacity_j_kg_k=graphite.specific_heat.value,
            conductivity_w_m_k=graphite.thermal_conductivity.value if moderated else 0.5 * graphite.thermal_conductivity.value,
            thickness_m=0.12,
            exchange_area_m2=16.0 * max(power_mw / 10.0, 1.0) ** 0.5,
            thermal_expansion_1_k=graphite.thermal_expansion.value,
            youngs_modulus_gpa=graphite.youngs_modulus_gpa,
            poisson_ratio=graphite.poisson_ratio.value,
            allowable_stress_mpa=graphite.allowable_stress_mpa,
        ),
        StructureNodeSpec(
            node_id="vessel",
            label="Primary vessel / pipe wall",
            material="alloy_n_or_equivalent",
            mass_kg=vessel_mass,
            heat_capacity_j_kg_k=vessel.specific_heat.value,
            conductivity_w_m_k=vessel.thermal_conductivity.value,
            thickness_m=0.035 if power_mw < 100.0 else 0.065,
            exchange_area_m2=11.0 * max(power_mw / 10.0, 1.0) ** 0.56,
            thermal_expansion_1_k=vessel.thermal_expansion.value,
            youngs_modulus_gpa=vessel.youngs_modulus_gpa,
            poisson_ratio=vessel.poisson_ratio.value,
            allowable_stress_mpa=vessel.allowable_stress_mpa,
        ),
        StructureNodeSpec(
            node_id="hx_metal",
            label="Heat exchanger metal",
            material="high_temperature_nickel_alloy",
            mass_kg=hx_mass,
            heat_capacity_j_kg_k=hx_metal.specific_heat.value,
            conductivity_w_m_k=hx_metal.thermal_conductivity.value,
            thickness_m=0.006,
            exchange_area_m2=30.0 * max(power_mw / 10.0, 1.0) ** 0.63,
            thermal_expansion_1_k=hx_metal.thermal_expansion.value,
            youngs_modulus_gpa=hx_metal.youngs_modulus_gpa,
            poisson_ratio=hx_metal.poisson_ratio.value,
            allowable_stress_mpa=hx_metal.allowable_stress_mpa,
        ),
        StructureNodeSpec(
            node_id="drain_tank_shell",
            label="Drain tank shell",
            material="stainless_or_alloy_shell",
            mass_kg=drain_shell_mass,
            heat_capacity_j_kg_k=drain_metal.specific_heat.value,
            conductivity_w_m_k=drain_metal.thermal_conductivity.value,
            thickness_m=0.028,
            exchange_area_m2=18.0 * max(power_mw / 10.0, 1.0) ** 0.58,
            thermal_expansion_1_k=drain_metal.thermal_expansion.value,
            youngs_modulus_gpa=drain_metal.youngs_modulus_gpa,
            poisson_ratio=drain_metal.poisson_ratio.value,
            allowable_stress_mpa=drain_metal.allowable_stress_mpa,
        ),
    ]


def synthesize_step4_basis(scope: ScopeV1, package: PlantDesignPackage, step3_bundle: Any | None = None) -> Step4DesignBasis:
    nominal_power = float(scope.design_variant.target_power_mwth)
    primary_temp = _nominal_primary_temp(scope, package)
    graphite_temp = _nominal_graphite_temp(scope, primary_temp)
    vessel_temp = _nominal_vessel_temp(scope, primary_temp)
    intermediate_temp = _nominal_intermediate_temp(scope, primary_temp)
    bop_temp = _nominal_bop_temp(scope, intermediate_temp)
    solidus_c, liquidus_c = _solidus_liquidus(scope)
    primary_props = _salt_properties(scope.design_variant.salt_family, primary_temp, scope.design_variant.salt_system)
    secondary_props = _salt_properties(scope.design_variant.salt_family, max(bop_temp, 430.0))

    power_scale = max(nominal_power / 10.0, 1.0)
    if scope.design_variant.primary_configuration == "pool_integral":
        primary_length = 18.0 * power_scale**0.28
        elevation = 4.8 * power_scale**0.18
    else:
        primary_length = 28.0 * power_scale**0.30
        elevation = 6.0 * power_scale**0.18
    if scope.design_variant.power_class == "commercial":
        primary_length *= 1.25
        elevation *= 1.12

    primary_loop = _loop_spec(
        label="Primary loop",
        fluid=_salt_name(scope),
        nominal_flow_kg_s=package.simulation_defaults.nominal_primary_flow_kg_s,
        density_kg_m3=primary_props.density_kg_m3,
        length_m=primary_length,
        elevation_m=elevation,
        delta_t_c=55.0 if scope.design_variant.neutron_spectrum == "fast" else 45.0,
        roughness_mm=0.045,
        has_pump=scope.design_variant.fuel_form == "circulating_liquid_fuel"
        or scope.design_variant.primary_configuration != "pool_integral",
        active=True,
    )
    intermediate_active = scope.design_variant.intermediate_loop == "present"
    intermediate_loop = None
    if intermediate_active:
        intermediate_loop = _loop_spec(
            label="Intermediate loop",
            fluid=_secondary_name(scope),
            nominal_flow_kg_s=package.simulation_defaults.nominal_secondary_flow_kg_s,
            density_kg_m3=secondary_props.density_kg_m3,
            length_m=24.0 * power_scale**0.28,
            elevation_m=5.2 * power_scale**0.16,
            delta_t_c=42.0 if scope.design_variant.power_conversion == "rankine" else 35.0,
            roughness_mm=0.040,
            has_pump=True,
            active=True,
        )
    secondary_loop = _loop_spec(
        label="Balance of plant loop",
        fluid="ultimate heat sink interface",
        nominal_flow_kg_s=max(1.0, package.simulation_defaults.nominal_secondary_flow_kg_s * (1.08 if intermediate_active else 1.0)),
        density_kg_m3=max(secondary_props.density_kg_m3 * 0.9, 900.0),
        length_m=30.0 * power_scale**0.32,
        elevation_m=5.5 * power_scale**0.18,
        delta_t_c=35.0 if scope.design_variant.power_conversion == "rankine" else 28.0,
        roughness_mm=0.060,
        has_pump=True,
        active=True,
    )

    structures = _structure_specs(scope, nominal_power)
    drain_enabled = scope.design_variant.drain_system != "none_applicable" and scope.design_variant.fuel_form == "circulating_liquid_fuel"
    primary_inventory_kg = primary_props.density_kg_m3 * primary_loop.length_m * primary_loop.flow_area_m2
    if scope.design_variant.primary_configuration == "pool_integral":
        primary_inventory_kg *= 1.65
    if drain_enabled:
        primary_inventory_kg *= 1.10

    # Thermal capacity is mass x cp for every node. The salt nodes used to carry a factor of 0.012 on
    # top of that -- 1.2 % of the inventory they were computed from -- with the loop and drain nodes
    # then set as fractions of the result. The factor has no derivation and it is not small: it gave
    # the core an adiabatic heat-up rate of 55.9 C/s at rated power where the inventory implies
    # 0.67 C/s, and a time constant of 1.4 s against the 5 MW/C exchanger UA. Every transient
    # therefore ran straight into the 3-5 C/s dT/dt clip, so the reported trace was the clip's shape
    # rather than the reactor's. Removing the clip without removing this factor would only make the
    # integrator faithful to the wrong model.
    core_cap = max(2.0, primary_inventory_kg * primary_props.cp_j_kg_k / 1.0e6)
    graphite_cap = max(0.15, next(node.mass_kg * node.heat_capacity_j_kg_k for node in structures if node.node_id == "graphite") / 1.0e6)
    vessel_cap = max(0.10, next(node.mass_kg * node.heat_capacity_j_kg_k for node in structures if node.node_id == "vessel") / 1.0e6)
    intermediate_inventory_kg = (
        secondary_props.density_kg_m3 * intermediate_loop.length_m * intermediate_loop.flow_area_m2
        if intermediate_loop is not None
        else 0.0
    )
    secondary_inventory_kg = secondary_props.density_kg_m3 * 0.9 * secondary_loop.length_m * secondary_loop.flow_area_m2
    intermediate_cap = max(0.12, intermediate_inventory_kg * secondary_props.cp_j_kg_k / 1.0e6)
    bop_cap = max(0.18, secondary_inventory_kg * secondary_props.cp_j_kg_k / 1.0e6)
    # The drain tank is sized to receive the entire primary charge, so once relocation is complete it
    # holds the core's inventory and therefore the core's capacity. The previous 45 % understated it,
    # which made the receiving node heat faster than the salt arriving in it could physically drive.
    drain_cap = max(0.15, core_cap)

    ua_primary = package.simulation_defaults.primary_heat_transfer_mw_per_c * (1.00 if intermediate_active else 0.85)
    ua_intermediate = max(0.05, ua_primary * (0.72 if intermediate_active else 0.0))
    ua_sink = package.simulation_defaults.sink_heat_transfer_mw_per_c * (
        0.95 if scope.design_variant.power_conversion == "rankine" else 1.10
    )

    # Salt-side film coefficient at the nominal operating point, used to build every salt-to-solid
    # conductance below. Evaluating it once here rather than per path is a deliberate simplification:
    # the primary loop hydraulic diameter is the only one the synthesiser establishes, so a
    # path-specific characteristic length would be invented rather than derived.
    nominal_regime = _regime(primary_loop, primary_props, primary_loop.nominal_flow_kg_s, primary_loop.nominal_delta_t_c, 1.0)
    salt_film_h = _film_coefficient(
        float(nominal_regime["nu_mixed"]),
        primary_props.conductivity_w_m_k,
        primary_loop.hydraulic_diameter_m,
    )
    node_by_id = {node.node_id: node for node in structures}

    def _solid_surface(node_id: str, area_scale: float, area_note: str) -> HeatTransferSurface:
        """Salt-to-solid surface: convective film in series with conduction to the node mid-plane.

        Half the wall thickness is used as the conduction path because the node temperature is a
        lumped mean, so the resistance from surface to mean is the half-thickness, not the full one.
        This is the lumped-capacitance assumption made explicit; ``STATUS.md`` still carries the
        absence of a Biot-number check against it as an open item.
        """
        node = node_by_id[node_id]
        return HeatTransferSurface(
            area_m2=max(node.exchange_area_m2 * area_scale, 1.0e-3),
            area_source=area_note,
            wall_thickness_m=0.5 * node.thickness_m,
            wall_conductivity_w_m_k=node.conductivity_w_m_k,
            hot_side_h_w_m2_k=salt_film_h,
            correlation="gnielinski_1976 forced convection blended to laminar Nu=4.36, in series with half-thickness wall conduction",
        )

    graphite_scale = 1.0 if scope.design_variant.moderator != "none" else 0.35
    core_graphite_surface = _solid_surface(
        "graphite",
        graphite_scale,
        "StructureNodeSpec.exchange_area_m2 power-law sizing fit (uncited), scaled for moderator presence",
    )
    core_vessel_surface = _solid_surface(
        "vessel",
        1.0,
        "StructureNodeSpec.exchange_area_m2 power-law sizing fit (uncited)",
    )
    # Graphite-to-vessel is solid-to-solid: there is no fluid film, and the dominant resistance is
    # contact plus radiation across an ill-characterised gap. Representing it as a pure conduction
    # path through the combined half-thicknesses overstates the coupling, so an explicit contact
    # conductance stands in for the gap and is flagged as engineering judgement, not a measurement.
    graphite_node = node_by_id["graphite"]
    vessel_node = node_by_id["vessel"]
    graphite_vessel_surface = HeatTransferSurface(
        area_m2=max(0.45 * graphite_node.exchange_area_m2 * graphite_scale, 1.0e-3),
        area_source="fraction of the graphite exchange area facing the vessel wall (engineering judgement, uncited)",
        wall_thickness_m=0.5 * (graphite_node.thickness_m + vessel_node.thickness_m),
        wall_conductivity_w_m_k=0.5 * (graphite_node.conductivity_w_m_k + vessel_node.conductivity_w_m_k),
        hot_side_h_w_m2_k=350.0,
        cold_side_h_w_m2_k=350.0,
        correlation="assumed contact/radiation conductance across the graphite-to-vessel gap (engineering judgement)",
    )

    ua_core_graphite = _series_ua_mw_per_k(core_graphite_surface)
    ua_core_vessel = _series_ua_mw_per_k(core_vessel_surface)
    ua_graphite_vessel = _series_ua_mw_per_k(graphite_vessel_surface)

    # The heat exchangers are sized rather than measured: the area that satisfies the design duty at
    # the design log-mean temperature difference is back-calculated, then UA is rebuilt from it. That
    # keeps UA numerically equal to the design intent while still making it the product of an area and
    # a coefficient, which is what makes it dimensionally meaningful.
    def _sized_surface(ua_mw_per_k: float, label: str) -> HeatTransferSurface:
        overall_u = 1.0 / (2.0 / max(salt_film_h, 1.0) + 0.006 / max(node_by_id["hx_metal"].conductivity_w_m_k, 1.0))
        area = max(ua_mw_per_k * 1.0e6 / max(overall_u, 1.0), 1.0e-3)
        return HeatTransferSurface(
            area_m2=area,
            area_source=f"back-calculated from the {label} design duty as A = UA / U, with U from the salt-side correlation and tube wall",
            wall_thickness_m=0.006,
            wall_conductivity_w_m_k=node_by_id["hx_metal"].conductivity_w_m_k,
            hot_side_h_w_m2_k=salt_film_h,
            cold_side_h_w_m2_k=salt_film_h,
            correlation="gnielinski_1976 on both sides with the tube wall in series",
        )

    heat_paths = [
        HeatTransferPath(
            path_id="core_to_graphite",
            hot_side="core_salt",
            cold_side="graphite",
            ua_mw_per_k=ua_core_graphite,
            note="Conjugate salt-to-graphite exchange, UA = U*A from the salt-side correlation and wall conduction.",
            surface=core_graphite_surface,
        ),
        HeatTransferPath(
            path_id="core_to_vessel",
            hot_side="core_salt",
            cold_side="vessel",
            ua_mw_per_k=ua_core_vessel,
            note="Primary salt to structural metal, UA = U*A.",
            surface=core_vessel_surface,
        ),
        HeatTransferPath(
            path_id="graphite_to_vessel",
            hot_side="graphite",
            cold_side="vessel",
            ua_mw_per_k=ua_graphite_vessel,
            note="Solid-to-solid conduction with an assumed contact conductance across the gap.",
            surface=graphite_vessel_surface,
        ),
        HeatTransferPath(
            path_id="primary_to_intermediate",
            hot_side="primary_loop",
            cold_side="intermediate_loop" if intermediate_active else "bop_loop",
            ua_mw_per_k=ua_primary,
            note="Primary heat exchanger duty basis.",
            surface=_sized_surface(ua_primary, "primary heat exchanger"),
        ),
        HeatTransferPath(
            path_id="intermediate_to_bop",
            hot_side="intermediate_loop",
            cold_side="bop_loop",
            ua_mw_per_k=ua_intermediate,
            note="Intermediate to power-conversion interface.",
            surface=_sized_surface(ua_intermediate, "intermediate heat exchanger"),
        ),
        HeatTransferPath(
            path_id="bop_to_sink",
            hot_side="bop_loop",
            cold_side="ultimate_sink",
            ua_mw_per_k=ua_sink,
            note="Ultimate heat rejection path.",
            surface=_sized_surface(ua_sink, "ultimate heat sink"),
        ),
    ]
    notes = [
        "Step 4 uses a reduced-order lumped-parameter network for salts, structures, and balance-of-plant interfaces.",
        "Natural circulation is estimated from buoyancy head and hydraulic loss scaling so the transition from forced to mixed to natural flow can be inspected.",
        "Freeze-plug and line-plugging states use enthalpy-style solid/liquid fractions rather than a resolved moving boundary.",
    ]
    if step3_bundle is not None:
        try:
            mean_flux = float(step3_bundle.state_point.mean_flux_n_cm2_s)
            peak_flux = float(step3_bundle.state_point.peak_flux_n_cm2_s)
            peaking = peak_flux / max(mean_flux, 1.0)
            notes.append(f"Step 3 state point provided a flux-peaking ratio of {peaking:.2f} for screening thermal hot-spot sensitivity.")
        except Exception:
            notes.append("Step 3 bundle was present but not used for direct initialization due to missing state-point fields.")

    return Step4DesignBasis(
        variant_id=package.variant_id,
        salt_name=_salt_name(scope),
        salt_family=scope.design_variant.salt_family,
        fuel_form=scope.design_variant.fuel_form,
        neutron_spectrum=scope.design_variant.neutron_spectrum,
        moderator=scope.design_variant.moderator,
        primary_configuration=scope.design_variant.primary_configuration,
        power_conversion=scope.design_variant.power_conversion,
        intermediate_loop_active=intermediate_active,
        drain_enabled=drain_enabled,
        nominal_power_mwth=nominal_power,
        nominal_core_temp_c=primary_temp,
        nominal_graphite_temp_c=graphite_temp,
        nominal_vessel_temp_c=vessel_temp,
        nominal_intermediate_temp_c=intermediate_temp,
        nominal_bop_temp_c=bop_temp,
        ultimate_sink_temp_c=float(package.simulation_defaults.sink_reference_temp_c),
        primary_inventory_kg=primary_inventory_kg,
        core_heat_capacity_mj_per_c=core_cap,
        graphite_heat_capacity_mj_per_c=graphite_cap,
        vessel_heat_capacity_mj_per_c=vessel_cap,
        intermediate_heat_capacity_mj_per_c=intermediate_cap,
        bop_heat_capacity_mj_per_c=bop_cap,
        drain_heat_capacity_mj_per_c=drain_cap,
        solidus_c=solidus_c,
        liquidus_c=liquidus_c,
        freeze_plug_hold_temp_c=solidus_c - 18.0 if drain_enabled else solidus_c - 10.0,
        primary_properties=primary_props,
        secondary_properties=secondary_props,
        primary_loop=primary_loop,
        intermediate_loop=intermediate_loop,
        secondary_loop=secondary_loop,
        structures=structures,
        heat_paths=heat_paths,
        notes=notes,
    )


def _append_event(event_log: list[dict[str, Any]], time_s: float, event: str) -> None:
    if event_log and event_log[-1]["event"] == event:
        return
    event_log.append({"time_s": round(time_s, 2), "event": event})


def _mark_once(state: _State, event_log: list[dict[str, Any]], key: str, time_s: float, event: str) -> None:
    if key in state.event_flags:
        return
    state.event_flags.add(key)
    _append_event(event_log, time_s, event)


def _initial_state(basis: Step4DesignBasis, config: Step4Config) -> _State:
    scenario = config.thermal.scenario
    if scenario == "startup_heatup":
        core = basis.solidus_c - 35.0
        graphite = basis.solidus_c - 40.0
        vessel = basis.solidus_c - 30.0
        intermediate = basis.solidus_c - 45.0
        bop = basis.ultimate_sink_temp_c + 15.0
        freeze = basis.freeze_plug_hold_temp_c
        primary_flow = basis.primary_loop.nominal_flow_kg_s * 0.18
        intermediate_flow = (
            basis.intermediate_loop.nominal_flow_kg_s if basis.intermediate_loop else basis.secondary_loop.nominal_flow_kg_s
        ) * 0.10
        secondary_flow = basis.secondary_loop.nominal_flow_kg_s * 0.10
        line_solid = 0.40
        power_frac = 0.0
    elif scenario == "restart_after_freeze":
        core = basis.solidus_c + 15.0
        graphite = basis.solidus_c + 5.0
        vessel = basis.solidus_c + 8.0
        intermediate = basis.solidus_c - 10.0
        bop = basis.ultimate_sink_temp_c + 20.0
        freeze = basis.solidus_c - 8.0
        primary_flow = basis.primary_loop.nominal_flow_kg_s * 0.08
        intermediate_flow = (
            basis.intermediate_loop.nominal_flow_kg_s if basis.intermediate_loop else basis.secondary_loop.nominal_flow_kg_s
        ) * 0.08
        secondary_flow = basis.secondary_loop.nominal_flow_kg_s * 0.08
        line_solid = 0.65
        power_frac = 0.0
    else:
        core = basis.nominal_core_temp_c
        graphite = basis.nominal_graphite_temp_c
        vessel = basis.nominal_vessel_temp_c
        intermediate = basis.nominal_intermediate_temp_c
        bop = basis.nominal_bop_temp_c
        freeze = basis.freeze_plug_hold_temp_c
        primary_flow = basis.primary_loop.nominal_flow_kg_s
        intermediate_flow = basis.intermediate_loop.nominal_flow_kg_s if basis.intermediate_loop else basis.secondary_loop.nominal_flow_kg_s
        secondary_flow = basis.secondary_loop.nominal_flow_kg_s
        line_solid = 0.0
        power_frac = 1.0
    return _State(
        time_s=0.0,
        demand_frac=1.0,
        power_frac=power_frac,
        core_temp_c=core,
        graphite_temp_c=graphite,
        vessel_temp_c=vessel,
        intermediate_temp_c=intermediate,
        bop_temp_c=bop,
        freeze_plug_temp_c=freeze,
        drain_tank_temp_c=max(config.thermal.ambient_temp_c + 20.0, basis.solidus_c - 15.0),
        primary_flow_kg_s=primary_flow,
        intermediate_flow_kg_s=intermediate_flow,
        secondary_flow_kg_s=secondary_flow,
        line_solid_frac=line_solid,
        freeze_plug_liquid_frac=0.0,
        drain_frac=0.0,
        trip_latched=False,
        drain_open=False,
        trip_time_s=None,
        natural_circ_established=False,
        vessel_creep_usage=0.0,
        hx_creep_usage=0.0,
        graphite_damage_proxy=0.0,
        notes=[],
        event_flags=set(),
    )


#: Multi-group decay-heat representation, ``sum(alpha_i * exp(-t / tau_i))``.
#:
#: The previous form was ``0.012 + 0.055 exp(-t/350) + 0.010 exp(-t/4000)``. Its leading term is a
#: constant, so the modelled decay heat never fell below 1.2 % of rated power no matter how long the
#: reactor had been shut down. Every long-duration passive-cooling result was therefore computed
#: against a heat source roughly 2.5x too large at one day and unboundedly too large after that.
#:
#: These coefficients are a non-negative least-squares fit, weighted on relative error, to
#: fission-product decay power after equilibrium irradiation at the anchor points below. The time
#: constants are fixed on a decade ladder and only the amplitudes are fitted, so that no group can
#: migrate to an unphysical time scale during refitting.
#:
#:     t (s):        1       10      100     1000    3600    86400   604800  2592000
#:     P/P0:    0.0620   0.0455   0.0325  0.0215  0.0150   0.0052   0.0035   0.0018
#:
#: Worst-case residual is 7.9 % (at one week); the fit is within 5 % at every other anchor. This is
#: a fit to tabulated values, NOT the ANSI/ANS-5.1 23-group standard itself, and it carries no
#: actinide or structural-activation contribution. ``STATUS.md`` records it as unvalidated rather
#: than benchmarked for exactly that reason.
_DECAY_HEAT_GROUPS: tuple[tuple[float, float], ...] = (
    (0.0234456, 1.0),
    (0.0174669, 15.0),
    (0.0103093, 200.0),
    (0.0169836, 3000.0),
    (0.0043631, 40000.0),
    (0.0028891, 500000.0),
    (0.0025466, 8000000.0),
)

#: Reynolds number at which pipe flow is taken to stop being laminar, and the number at which it is
#: taken to be fully turbulent. Between them both correlations are blended linearly, which is the
#: transition treatment Gnielinski recommends. The pre-P2 code switched at 2300 with no blend and
#: jumped by more than a factor of three, so a loop drifting across the transition during a
#: coastdown produced a step change in cooling that no physical system exhibits.
_RE_LAMINAR: float = 2300.0
_RE_TURBULENT: float = 1.0e4

#: Fully developed laminar Nusselt number for a circular duct at uniform wall heat flux.
_NU_LAMINAR: float = 4.36


def _decay_heat_fraction(time_after_trip_s: float) -> float:
    """Fission-product decay power as a fraction of rated thermal power, ``t`` seconds after trip."""
    elapsed = max(0.0, float(time_after_trip_s))
    return float(sum(alpha * exp(-elapsed / tau) for alpha, tau in _DECAY_HEAT_GROUPS))


def _friction_factor(reynolds: float, roughness_mm: float = 0.0, diameter_m: float = 0.0) -> float:
    """Darcy factor with a converged Colebrook turbulent branch and continuous transition."""
    re = max(abs(float(reynolds)), 1.0)
    laminar = 64.0 / re

    def turbulent(re_value: float) -> float:
        relative_roughness = max(0.0, roughness_mm / 1000.0 / diameter_m) if diameter_m > 0.0 else 0.0
        if relative_roughness >= 1.0:
            raise ValueError("Pipe roughness must be smaller than its hydraulic diameter")
        # Solve in x = 1/sqrt(f). Its residual is strictly increasing for x > 0.
        a, b = relative_roughness / 3.7, 2.51 / re_value
        x = -1.8 * log10(6.9 / re_value + (relative_roughness / 3.7) ** 1.11)
        for _ in range(12):
            residual = x + 2.0 * log10(a + b * x)
            if abs(residual) < 2e-13:
                return 1.0 / x**2
            derivative = 1.0 + 2.0 * b / (np.log(10.0) * (a + b * x))
            trial = x - residual / derivative
            x = trial if trial > 0 else 0.5 * x
        # Bracketing protects the rare case where Newton has not converged.
        x = brentq(lambda value: value + 2.0 * log10(a + b * value), 1e-12, 100.0, xtol=1e-13)
        return 1.0 / x**2

    if re <= _RE_LAMINAR:
        return float(laminar)
    if re >= _RE_TURBULENT:
        return turbulent(re)
    weight = (re - _RE_LAMINAR) / (_RE_TURBULENT - _RE_LAMINAR)
    return float((1.0 - weight) * (64.0 / _RE_LAMINAR) + weight * turbulent(_RE_TURBULENT))


def _nusselt_forced(re: float, pr: float) -> float:
    """Forced-convection Nusselt number: laminar value, Gnielinski (1976), or a blend of the two.

    Two defects are fixed here.

    The Prandtl clamp is gone. The old form clamped ``Pr`` into ``[0.7, 25]`` before raising it to a
    power, which meant FLiBe near the top of its range and any low-Pr fluid at the bottom both
    silently returned the clamp value instead of a number that responded to the input.

    Dittus-Boelter is replaced by Gnielinski, which is built on the friction factor and is accurate
    to roughly 10 % over ``0.5 < Pr < 2000`` against Dittus-Boelter's ~25 % over a narrower band.
    Molten salts sit at ``Pr`` of 10-25, near the edge of where Dittus-Boelter was ever fitted, so
    this is the correlation that actually applies to the fluid in question.
    """
    reynolds = max(abs(float(re)), 1.0)
    prandtl = max(float(pr), 1.0e-4)

    def gnielinski(re_value: float) -> float:
        friction = _friction_factor(max(re_value, _RE_TURBULENT))
        numerator = (friction / 8.0) * (re_value - 1000.0) * prandtl
        denominator = 1.0 + 12.7 * sqrt(friction / 8.0) * (prandtl ** (2.0 / 3.0) - 1.0)
        if denominator <= 0.0:
            return _NU_LAMINAR
        return max(_NU_LAMINAR, numerator / denominator)

    if reynolds <= _RE_LAMINAR:
        return _NU_LAMINAR
    if reynolds >= _RE_TURBULENT:
        return gnielinski(min(reynolds, 5.0e6))
    weight = (reynolds - _RE_LAMINAR) / (_RE_TURBULENT - _RE_LAMINAR)
    return float((1.0 - weight) * _NU_LAMINAR + weight * gnielinski(_RE_TURBULENT))


def _nusselt_natural(ra: float, pr: float) -> float:
    """Natural-convection Nusselt number from Churchill and Chu (1975), all-Rayleigh form.

    The previous expression was ``0.13 * (Ra * Pr)**(1/3)``. Since ``Ra = Gr * Pr`` already contains
    the Prandtl number, that multiplied by ``Pr`` a second time and inflated the natural-convection
    coefficient for FLiBe (``Pr ~ 20``) by roughly 2.7x. Because natural circulation is the credited
    passive heat-removal mechanism after a pump trip, that error ran in the optimistic direction on
    exactly the transient where being wrong matters most.

    In the correct form the residual ``Pr`` dependence at fixed ``Ra`` is weak, which is the physical
    signature that ``Pr`` is being applied once.
    """
    rayleigh = max(min(float(ra), 1.0e18), 1.0)
    prandtl = max(float(pr), 1.0e-4)
    pr_factor = (1.0 + (0.492 / prandtl) ** (9.0 / 16.0)) ** (8.0 / 27.0)
    nusselt = (0.825 + 0.387 * rayleigh ** (1.0 / 6.0) / pr_factor) ** 2
    return max(1.0, float(nusselt))


def _film_coefficient(nusselt: float, conductivity_w_m_k: float, length_m: float) -> float:
    """``h = Nu k / L``. Present so the dimensional step from Nusselt number to W/(m2 K) is named."""
    return float(nusselt * max(conductivity_w_m_k, 1.0e-6) / max(length_m, 1.0e-4))


def _series_ua_mw_per_k(surface: HeatTransferSurface) -> float:
    """Assemble ``UA`` in MW/K from a surface's resistance network."""
    return float(surface.overall_u_w_m2_k * surface.area_m2 / 1.0e6)


def _regime(
    loop: HydraulicLoopSpec, props: SaltPropertyState, flow_kg_s: float, delta_t_c: float, pressure_loss_multiplier: float
) -> dict[str, float | str]:
    rho = props.density_kg_m3
    mu = props.viscosity_pa_s
    area = max(loop.flow_area_m2, 1e-6)
    diameter = max(loop.hydraulic_diameter_m, 1e-4)
    velocity = flow_kg_s / max(rho * area, 1e-9)
    reynolds = rho * abs(velocity) * diameter / max(mu, 1e-9)
    nu = mu / max(rho, 1.0)
    grashof = G_M_S2 * props.thermal_expansion_1_k * max(delta_t_c, 0.0) * diameter**3 / max(nu**2, 1e-12)
    grashof = min(grashof, 1.0e18)
    rayleigh = min(grashof * props.prandtl, 1.0e18)
    richardson = min(grashof / max(reynolds**2, 1.0), 1.0e12)
    ff = _friction_factor(reynolds, loop.roughness_mm, diameter)
    nu_forced = _nusselt_forced(reynolds, props.prandtl)
    nu_natural = _nusselt_natural(rayleigh, props.prandtl)
    nu_mixed = (nu_forced**3 + nu_natural**3) ** (1.0 / 3.0)
    distributed_drop = _distributed_pressure_loss(loop, props, abs(velocity)) * pressure_loss_multiplier
    local_drop = loop.local_loss_coefficient * 0.5 * rho * velocity**2 * pressure_loss_multiplier
    pressure_drop_bar = (distributed_drop + local_drop) / 1.0e5
    buoyancy_head_bar = (rho * G_M_S2 * props.thermal_expansion_1_k * max(delta_t_c, 0.0) * loop.elevation_change_m) / 1.0e5
    if richardson < 0.10 and reynolds > 4000.0:
        regime_name = "forced"
    elif richardson < 10.0:
        regime_name = "mixed"
    else:
        regime_name = "natural"
    return {
        "velocity_m_s": velocity,
        "re": reynolds,
        "pr": props.prandtl,
        "gr": grashof,
        "ra": rayleigh,
        "ri": richardson,
        "nu_forced": nu_forced,
        "nu_natural": nu_natural,
        "nu_mixed": nu_mixed,
        "friction_factor": ff,
        "pressure_drop_bar": pressure_drop_bar,
        "distributed_pressure_drop_bar": distributed_drop / 1.0e5,
        "local_pressure_drop_bar": local_drop / 1.0e5,
        "buoyancy_head_bar": buoyancy_head_bar,
        "regime": regime_name,
    }


def _distributed_pressure_loss(loop: HydraulicLoopSpec, props: SaltPropertyState, velocity: float) -> float:
    """Distributed loss in Pa, including the exact continuous zero-flow limit."""
    speed = abs(velocity)
    re = props.density_kg_m3 * speed * loop.hydraulic_diameter_m / props.viscosity_pa_s
    if re <= _RE_LAMINAR:
        return 32.0 * props.viscosity_pa_s * loop.length_m * speed / loop.hydraulic_diameter_m**2
    return (
        _friction_factor(re, loop.roughness_mm, loop.hydraulic_diameter_m)
        * loop.length_m
        / loop.hydraulic_diameter_m
        * 0.5
        * props.density_kg_m3
        * speed**2
    )


def _natural_circulation_flow(loop: HydraulicLoopSpec, props: SaltPropertyState, delta_t_c: float, multiplier: float) -> float:
    """Solve buoyancy = distributed + local losses at the unknown Reynolds number."""
    if multiplier <= 0.0 or not np.isfinite(multiplier):
        raise ValueError("pressure loss multiplier must be finite and positive")
    if delta_t_c <= 0.0 or loop.elevation_change_m <= 0.0 or not loop.active:
        return 0.0
    density = props.density_kg_m3
    buoyancy = density * G_M_S2 * props.thermal_expansion_1_k * delta_t_c * loop.elevation_change_m
    if buoyancy <= 0.0:
        return 0.0

    def residual(velocity: float) -> float:
        losses = _distributed_pressure_loss(loop, props, velocity) + loop.local_loss_coefficient * 0.5 * density * velocity**2
        return multiplier * losses - buoyancy

    high = max(loop.nominal_flow_kg_s / (density * loop.flow_area_m2), 0.01)
    for _ in range(80):
        if residual(high) >= 0.0:
            break
        high *= 2.0
    else:
        raise ValueError("natural-circulation pressure balance could not be bracketed")
    velocity = brentq(residual, 0.0, high, xtol=1e-13, rtol=1e-12)
    return float(density * loop.flow_area_m2 * velocity)


def _film_at_state(loop: HydraulicLoopSpec, props: SaltPropertyState, flow: float, delta_t: float) -> float:
    regime = _regime(loop, props, flow, delta_t, 1.0)
    return float(regime["nu_mixed"]) * props.conductivity_w_m_k / loop.hydraulic_diameter_m


def _updated_surface_ua(surface: HeatTransferSurface, hot_ratio: float, cold_ratio: float = 1.0) -> float:
    """Update fluid films at fixed area and wall geometry; return conductance in MW/K."""
    if hot_ratio <= 0.0 or cold_ratio <= 0.0:
        raise ValueError("film coefficient ratios must be positive")
    updated = surface.model_copy(
        update={
            "hot_side_h_w_m2_k": surface.hot_side_h_w_m2_k * hot_ratio,
            "cold_side_h_w_m2_k": surface.cold_side_h_w_m2_k * cold_ratio,
        }
    )
    return _series_ua_mw_per_k(updated)


def _relaxation_step(initial: float, target: float, dt_s: float, time_constant_s: float) -> float:
    """Exact frozen-target solution of a first-order relaxation law."""
    if dt_s < 0 or time_constant_s <= 0:
        raise ValueError("Nonnegative duration and positive relaxation time required")
    return float(initial + (target - initial) * (-np.expm1(-dt_s / time_constant_s)))


def _flow_target(
    loop: HydraulicLoopSpec, props: SaltPropertyState, state: _State, config: Step4Config, scenario_data: dict[str, float], delta_t_c: float
) -> tuple[float, dict[str, float | str]]:
    loop_regime = _regime(
        loop,
        props,
        max(
            state.primary_flow_kg_s
            if loop.loop_id == "primary_loop"
            else state.secondary_flow_kg_s
            if loop.loop_id == "balance_of_plant_loop"
            else state.intermediate_flow_kg_s,
            1e-6,
        ),
        delta_t_c,
        config.hydraulics.pressure_loss_multiplier * config.hydraulics.friction_multiplier,
    )
    natural = (
        _natural_circulation_flow(
            loop, props, delta_t_c, config.hydraulics.pressure_loss_multiplier * config.hydraulics.friction_multiplier
        )
        if config.hydraulics.enable_natural_circulation
        else 0.0
    )
    forced = loop.nominal_flow_kg_s * scenario_data.get("pump_availability", 1.0)
    flow_target = sqrt(max(forced, 0.0) ** 2 + max(natural, 0.0) ** 2)
    flow_target *= max(0.03, (1.0 - state.line_solid_frac) ** 2)
    if state.drain_open and loop.loop_id == "primary_loop":
        flow_target *= max(0.05, 1.0 - 0.85 * state.drain_frac)
    return flow_target, loop_regime


def _scenario_effects(
    basis: Step4DesignBasis, config: Step4Config, state: _State, time_s: float, event_log: list[dict[str, Any]]
) -> dict[str, float | bool]:
    scenario = config.thermal.scenario
    event_time = config.thermal.event_time_s
    after = max(0.0, time_s - event_time)
    pump_availability = 1.0
    sink_availability = 1.0
    power_target = state.demand_frac
    heater_power_mw = 0.0
    leak_penalty = 0.0
    line_plug_bias = 0.0
    plug_cooling_on = config.phase_change.plug_cooling_available
    manual_trip = False
    operator_restart = False

    if scenario == "steady_state":
        pass
    elif scenario == "startup_heatup":
        heater_power_mw = config.thermal.startup_heater_power_mw
        power_target = 0.0 if time_s < event_time or state.line_solid_frac > 0.18 else min(1.0, (time_s - event_time) / 600.0)
        if time_s >= event_time:
            _mark_once(state, event_log, "startup_power_enabled", time_s, "Startup power ramp enabled")
    elif scenario == "planned_load_follow" and time_s >= event_time:
        state.demand_frac = config.thermal.load_follow_target_frac
        _mark_once(state, event_log, "load_follow", time_s, "Load-follow demand change applied")
    elif scenario == "single_pump_coastdown" and time_s >= event_time:
        pump_availability = 0.60 + 0.40 * exp(-after / max(config.hydraulics.pump_coastdown_time_s, 1.0))
        _mark_once(state, event_log, "single_pump_coastdown", time_s, "Single pump coastdown started")
    elif scenario == "loss_of_forced_circulation" and time_s >= event_time:
        pump_availability = exp(-after / max(config.hydraulics.pump_coastdown_time_s, 1.0))
        manual_trip = True
        _mark_once(state, event_log, "lofc", time_s, "Loss of forced circulation initiated")
    elif scenario == "loss_of_heat_sink" and time_s >= event_time:
        sink_availability = max(0.05, exp(-after / 180.0))
        manual_trip = after > 45.0
        _mark_once(state, event_log, "loss_of_heat_sink", time_s, "Heat sink degradation initiated")
    elif scenario == "heat_exchanger_tube_leak" and time_s >= event_time:
        sink_availability = max(0.20, 1.0 - config.thermal.tube_leak_severity * (1.0 - exp(-after / 60.0)))
        leak_penalty = config.thermal.tube_leak_severity
        manual_trip = after > 30.0
        _mark_once(state, event_log, "hx_tube_leak", time_s, "Heat exchanger tube-leak response initiated")
    elif scenario == "freeze_plug_drain_down" and time_s >= event_time:
        manual_trip = True
        plug_cooling_on = False
        _mark_once(state, event_log, "drain_down_command", time_s, "Protective drain-down initiated")
    elif scenario == "line_plugging" and time_s >= event_time:
        line_plug_bias = config.thermal.line_plug_severity
        _mark_once(state, event_log, "line_plugging", time_s, "Line plugging growth initiated")
    elif scenario == "restart_after_freeze" and time_s >= event_time:
        heater_power_mw = config.phase_change.restart_heater_power_mw
        operator_restart = after > 200.0
        _mark_once(state, event_log, "restart_heating", time_s, "Restart heaters energized")
    elif scenario == "station_blackout" and time_s >= event_time:
        pump_availability = exp(-after / max(config.hydraulics.pump_coastdown_time_s, 1.0))
        sink_availability = max(0.08, exp(-after / 240.0))
        plug_cooling_on = False
        manual_trip = True
        _mark_once(state, event_log, "station_blackout", time_s, "Station blackout initiated")
    elif scenario == "seismic_loss_of_power" and time_s >= event_time:
        pump_availability = exp(-after / max(config.hydraulics.pump_coastdown_time_s * 0.7, 1.0))
        sink_availability = max(0.05, exp(-after / 150.0))
        plug_cooling_on = False
        line_plug_bias = 0.15
        leak_penalty = 0.10
        manual_trip = True
        _mark_once(state, event_log, "seismic_loss_of_power", time_s, "Seismic loss-of-power response initiated")

    return {
        "pump_availability": pump_availability,
        "sink_availability": sink_availability,
        "power_target": power_target,
        "heater_power_mw": heater_power_mw,
        "leak_penalty": leak_penalty,
        "line_plug_bias": line_plug_bias,
        "plug_cooling_on": plug_cooling_on,
        "manual_trip": manual_trip,
        "operator_restart": operator_restart,
    }


def _thermal_stress(node: StructureNodeSpec, delta_t_c: float, mechanics: MechanicsConfig) -> float:
    raw = node.youngs_modulus_gpa * 1000.0 * node.thermal_expansion_1_k * abs(delta_t_c) / max(1.0 - node.poisson_ratio, 0.05)
    return raw * mechanics.restraint_factor * max(0.2, 1.0 - mechanics.creep_relaxation_factor * 0.5)


def _clip(value: float, lower: float, upper: float) -> float:
    return max(lower, min(value, upper))


def _cap_mw(value: float, limit_mw: float) -> float:
    return _clip(value, -abs(limit_mw), abs(limit_mw))


def _saturating_link(k_mw_per_c: float, delta_c: float, limit_mw: float) -> tuple[float, float]:
    """Linearise a conductance whose flux saturates, as ``(conductance, constant_source_mw)``.

    Below the limit the link is a plain conductance ``k`` with no source. Above it the flux is
    constant, so its derivative with respect to temperature is zero and it belongs in the source term
    rather than in the matrix.

    Splitting it this way rather than folding the capped flux into an effective ``ua = q / delta``
    is not cosmetic. The effective-conductance form reproduces the flux at the current ``delta`` but
    gets its *slope* wrong, and an implicit step is built from the slope. For the freeze plug the two
    forms give different equilibria: the effective-conductance form settles at 446 C, below the
    470 C liquidus, so the plug never melts and no drain-down scenario can ever complete. The
    correct linearisation settles at 591 C, which is where the saturated flux balance actually lies.
    """
    raw = k_mw_per_c * delta_c
    if abs(raw) <= abs(limit_mw):
        return k_mw_per_c, 0.0
    return 0.0, copysign(abs(limit_mw), raw)


#: Fixed node ordering for the implicit thermal solve. Named rather than positional because the
#: conductance and source lists below index into it, and a silent reordering would move heat between
#: the wrong components while still conserving energy — a failure that no closure check would catch.
_THERMAL_NODES: tuple[str, ...] = ("core", "graphite", "vessel", "intermediate", "bop", "drain")
_NODE_INDEX: dict[str, int] = {name: index for index, name in enumerate(_THERMAL_NODES)}


def _implicit_thermal_step(
    *,
    capacities_mj_per_c: dict[str, float],
    temps_c: dict[str, float],
    internal_ua_mw_per_c: list[tuple[str, str, float]],
    boundary_ua_mw_per_c: list[tuple[str, float, float]],
    sources_mw: dict[str, float],
    dt_s: float,
) -> dict[str, float]:
    """One backward-Euler step of the six-node thermal network. Returns the new temperatures.

    Replaces the explicit update that this engine used before P3, together with the ``dT/dt`` clips
    of 3-5 C/s that were needed to stop it diverging. Those clips were the reason energy closure
    could not be enforced: the update they produced was not the update the flux balance described, so
    the two disagreed by whatever the clip had removed.

    Two properties make the enforcement possible, and both come from the assembly rather than from
    tuning:

    *Unconditional stability.* Backward Euler on a symmetric negative-semidefinite conductance
    operator is stable at every ``dt``. The binding constraint before was the smallest node time
    constant — the intermediate loop at ``0.12 MJ/C`` against a heat-exchanger ``UA`` of order
    ``0.2 MW/C`` gives ``2C/UA = 1.2 s``, marginal against the ``dt = 1.0 s`` the app runs. Implicit
    integration removes the constraint instead of clipping its consequences.

    *Exact energy closure.* Internal conductances are entered symmetrically, so the off-diagonal
    contributions cancel in the row sum and the internal network moves energy without creating it.
    Summing the nodal balances leaves ``sum(C dT/dt) = sources - boundary losses`` as an algebraic
    identity, to linear-solve precision. ``run_step4_analysis`` then derives its reported fluxes from
    the *solved* temperatures rather than from the pre-step ones, so the reported balance is the
    balance that was actually integrated.

    Parameters
    ----------
    internal_ua_mw_per_c:
        ``(node_a, node_b, UA)`` triples in MW/C. Applied symmetrically.
    boundary_ua_mw_per_c:
        ``(node, UA, boundary_temp_c)`` triples for couplings to a fixed temperature — ambient, the
        ultimate heat sink. These are where energy legitimately leaves the network.
    sources_mw:
        Signed net generation per node in MW: fission, decay heat, trace heating, and the advective
        core-to-drain relocation entered as a matched sink/source pair so that it, too, conserves.
    """
    n = len(_THERMAL_NODES)
    capacity = np.array([max(capacities_mj_per_c[name], 1.0e-6) for name in _THERMAL_NODES], dtype=float)
    old = np.array([temps_c[name] for name in _THERMAL_NODES], dtype=float)

    conductance = np.zeros((n, n), dtype=float)
    for node_a, node_b, ua in internal_ua_mw_per_c:
        if ua <= 0.0:
            continue
        i, j = _NODE_INDEX[node_a], _NODE_INDEX[node_b]
        conductance[i, j] -= ua
        conductance[j, i] -= ua
        conductance[i, i] += ua
        conductance[j, j] += ua

    rhs = capacity / dt_s * old + np.array([sources_mw.get(name, 0.0) for name in _THERMAL_NODES], dtype=float)
    for node, ua, boundary_temp in boundary_ua_mw_per_c:
        if ua <= 0.0:
            continue
        index = _NODE_INDEX[node]
        conductance[index, index] += ua
        rhs[index] += ua * boundary_temp

    matrix = np.diag(capacity / dt_s) + conductance
    solved = np.linalg.solve(matrix, rhs)
    return {name: float(solved[index]) for index, name in enumerate(_THERMAL_NODES)}


def run_step4_analysis(
    scope: ScopeV1,
    package: PlantDesignPackage,
    config: Step4Config | None = None,
    step3_bundle: Any | None = None,
    _basis: Any | None = None,
) -> Step4ExecutionBundle:
    config = config or build_step4_default_config(scope)
    basis = _basis if _basis is not None else synthesize_step4_basis(scope, package, step3_bundle=step3_bundle)
    basis = basis.model_copy(deep=True)
    for loop in (basis.primary_loop, basis.intermediate_loop, basis.secondary_loop):
        if loop is not None:
            loop.roughness_mm *= config.hydraulics.roughness_multiplier
    state = _initial_state(basis, config)
    event_log: list[dict[str, Any]] = []
    warnings: list[str] = []

    structure_map = {node.node_id: node for node in basis.structures}
    vessel_node = structure_map["vessel"]
    graphite_node = structure_map["graphite"]
    hx_node = structure_map["hx_metal"]

    rows: list[dict[str, Any]] = []
    regime_rows: list[dict[str, Any]] = []
    mech_rows: list[dict[str, Any]] = []
    energy_rows: list[dict[str, Any]] = []

    paths = {path.path_id: path for path in basis.heat_paths}

    def reference_film(loop: HydraulicLoopSpec, props: SaltPropertyState) -> float:
        nominal_loop = loop.model_copy(update={"roughness_mm": loop.roughness_mm / config.hydraulics.roughness_multiplier})
        return _film_at_state(nominal_loop, props, loop.nominal_flow_kg_s, loop.nominal_delta_t_c)

    reference_primary_film = reference_film(basis.primary_loop, basis.primary_properties)
    reference_intermediate_film = reference_film(basis.intermediate_loop or basis.secondary_loop, basis.secondary_properties)
    reference_secondary_film = reference_film(basis.secondary_loop, basis.secondary_properties)

    steps = int(config.thermal.end_time_s / config.thermal.dt_s) + 1
    output_stride = max(1, int(config.thermal.output_stride))

    for step_index in range(steps):
        time_s = step_index * config.thermal.dt_s
        state.time_s = time_s

        primary_props = _salt_properties(scope.design_variant.salt_family, state.core_temp_c, scope.design_variant.salt_system)
        secondary_props = _salt_properties(scope.design_variant.salt_family, max(state.bop_temp_c, basis.solidus_c + 20.0))

        scenario_data = _scenario_effects(basis, config, state, time_s, event_log)

        if scenario_data["manual_trip"] and not state.trip_latched and config.controls.trip_logic_enabled:
            state.trip_latched = True
            state.trip_time_s = time_s
            _append_event(event_log, time_s, "Protective trip latched")

        if config.controls.trip_logic_enabled and not state.trip_latched:
            if state.core_temp_c > package.simulation_defaults.trip_high_temp_c:
                state.trip_latched = True
                state.trip_time_s = time_s
                _append_event(event_log, time_s, "High core temperature trip")
            elif (
                state.primary_flow_kg_s < package.simulation_defaults.trip_low_primary_flow_frac * basis.primary_loop.nominal_flow_kg_s
                and time_s > config.thermal.event_time_s + 10.0
            ):
                state.trip_latched = True
                state.trip_time_s = time_s
                _append_event(event_log, time_s, "Low primary flow trip")

        if config.controls.automatic_load_follow_enabled:
            state.demand_frac = float(scenario_data["power_target"])

        delta_t_primary = max(state.core_temp_c - state.bop_temp_c, 1.0)
        delta_t_secondary = max(state.intermediate_temp_c - basis.ultimate_sink_temp_c, 1.0)

        primary_target, primary_regime = _flow_target(
            basis.primary_loop,
            primary_props,
            state,
            config,
            {"pump_availability": float(scenario_data["pump_availability"])},
            delta_t_primary,
        )
        intermediate_target = (
            primary_target
            if basis.intermediate_loop is None
            else basis.intermediate_loop.nominal_flow_kg_s * float(scenario_data["pump_availability"])
        )
        if basis.intermediate_loop is not None and config.hydraulics.enable_natural_circulation:
            intermediate_target = sqrt(
                intermediate_target**2
                + _natural_circulation_flow(
                    basis.intermediate_loop,
                    secondary_props,
                    delta_t_primary * 0.7,
                    config.hydraulics.pressure_loss_multiplier * config.hydraulics.friction_multiplier,
                )
                ** 2
            )
        secondary_target, secondary_regime = _flow_target(
            basis.secondary_loop,
            secondary_props,
            state,
            config,
            {"pump_availability": float(scenario_data["sink_availability"])},
            delta_t_secondary,
        )

        tau_primary = 16.0 if float(scenario_data["pump_availability"]) > 0.25 else 42.0
        tau_secondary = 20.0 if float(scenario_data["sink_availability"]) > 0.25 else 50.0
        state.primary_flow_kg_s = _relaxation_step(state.primary_flow_kg_s, primary_target, config.thermal.dt_s, tau_primary)
        state.intermediate_flow_kg_s = _relaxation_step(state.intermediate_flow_kg_s, intermediate_target, config.thermal.dt_s, 20.0)
        state.secondary_flow_kg_s = _relaxation_step(state.secondary_flow_kg_s, secondary_target, config.thermal.dt_s, tau_secondary)
        state.primary_flow_kg_s = max(0.0, state.primary_flow_kg_s)
        state.intermediate_flow_kg_s = max(0.0, state.intermediate_flow_kg_s)
        state.secondary_flow_kg_s = max(0.0, state.secondary_flow_kg_s)

        if (
            not state.natural_circ_established
            and float(scenario_data["pump_availability"]) < 0.10
            and state.primary_flow_kg_s > 0.18 * basis.primary_loop.nominal_flow_kg_s
        ):
            state.natural_circ_established = True
            _append_event(event_log, time_s, "Natural circulation established")

        primary_regime = _regime(
            basis.primary_loop,
            primary_props,
            state.primary_flow_kg_s,
            delta_t_primary,
            config.hydraulics.pressure_loss_multiplier * config.hydraulics.friction_multiplier,
        )
        secondary_regime = _regime(
            basis.secondary_loop,
            secondary_props,
            state.secondary_flow_kg_s,
            delta_t_secondary,
            config.hydraulics.pressure_loss_multiplier * config.hydraulics.friction_multiplier,
        )
        intermediate_props = _salt_properties(scope.design_variant.salt_family, state.intermediate_temp_c)
        primary_film_ratio = (
            _film_at_state(basis.primary_loop, primary_props, state.primary_flow_kg_s, delta_t_primary) / reference_primary_film
        )
        intermediate_film_ratio = (
            _film_at_state(
                basis.intermediate_loop or basis.secondary_loop, intermediate_props, state.intermediate_flow_kg_s, delta_t_primary * 0.7
            )
            / reference_intermediate_film
        )
        secondary_film_ratio = (
            _film_at_state(basis.secondary_loop, secondary_props, state.secondary_flow_kg_s, delta_t_secondary) / reference_secondary_film
        )

        def dynamic_ua(path_id: str, hot_ratio: float, cold_ratio: float = 1.0) -> float:
            path = paths[path_id]
            return path.ua_mw_per_k if path.surface is None else _updated_surface_ua(path.surface, hot_ratio, cold_ratio)

        primary_ua = dynamic_ua(
            "primary_to_intermediate", primary_film_ratio, intermediate_film_ratio if basis.intermediate_loop else secondary_film_ratio
        )
        primary_ua *= max(0.10, 1.0 - config.hydraulics.fouling_fraction - float(scenario_data["leak_penalty"]) * 0.25)
        intermediate_ua = (
            dynamic_ua("intermediate_to_bop", intermediate_film_ratio, secondary_film_ratio) if basis.intermediate_loop else 0.0
        )
        sink_ua = dynamic_ua("bop_to_sink", secondary_film_ratio) * max(0.05, float(scenario_data["sink_availability"]))
        power_scale = basis.nominal_power_mwth
        ua_core_graphite = dynamic_ua("core_to_graphite", primary_film_ratio)
        ua_core_vessel = dynamic_ua("core_to_vessel", primary_film_ratio)
        ua_graphite_vessel = paths["graphite_to_vessel"].ua_mw_per_k
        # The two ambient-loss conductances remain proportional to rated power, which has the same
        # dimensional problem as the pre-P2 exchanger UA: a reactor rated at twice the power does not
        # lose twice the heat through an unchanged insulated vessel. They are left here because
        # replacing them needs an outer-surface area and an insulation thickness that the synthesiser
        # does not yet establish. STATUS.md carries this as an open item rather than as fixed.
        ua_vessel_ambient = 0.006 * power_scale
        ua_drain_ambient = 0.010 * power_scale

        # One-way couplings are gated on the pre-step temperatures. Deciding the direction explicitly
        # and then solving the resulting linear system is an operator split: within a step the
        # exchanger cannot reverse, which matters only when a temperature difference crosses zero
        # during the step, and there it costs at most one step of lag. The alternative — carrying
        # max(dT, 0) into the solve — makes the system non-linear and reintroduces the iteration the
        # implicit step exists to avoid.
        primary_ua_active = primary_ua if state.core_temp_c > state.intermediate_temp_c else 0.0
        intermediate_ua_active = intermediate_ua if state.intermediate_temp_c > state.bop_temp_c else 0.0
        sink_ua_active = sink_ua if state.bop_temp_c > config.thermal.ultimate_sink_temp_c else 0.0
        vessel_ambient_ua_active = ua_vessel_ambient if state.vessel_temp_c > config.thermal.ambient_temp_c else 0.0
        drain_ambient_ua_active = ua_drain_ambient if state.drain_tank_temp_c > config.thermal.ambient_temp_c else 0.0
        if basis.intermediate_loop is None:
            # With no intermediate loop the core rejects straight to the balance of plant, and the
            # intermediate node carries no conductance and no source, so it holds its temperature.
            primary_ua_active = primary_ua if state.core_temp_c > state.bop_temp_c else 0.0
            intermediate_ua_active = 0.0

        # Provisional flux, needed by the line-plugging check below, which runs before the thermal
        # solve. Recomputed from the solved temperatures afterwards so that the reported balance is
        # the one that was integrated.
        q_primary_to_intermediate = primary_ua_active * max(
            state.core_temp_c - (state.intermediate_temp_c if basis.intermediate_loop is not None else state.bop_temp_c), 0.0
        )
        q_startup_heater = _cap_mw(float(scenario_data["heater_power_mw"]), 0.08 * power_scale)

        # Freeze plug and line state updates.
        plug_cooling_target = (
            basis.freeze_plug_hold_temp_c if bool(scenario_data["plug_cooling_on"]) else config.thermal.ambient_temp_c + 20.0
        )
        plug_heat_capacity = max(0.04 * basis.core_heat_capacity_mj_per_c, 1.0e-6)
        passive_cooling_factor = 1.0 if bool(scenario_data["plug_cooling_on"]) else 0.18
        # The plug is a single node solved implicitly for the same reason as the network: its capacity
        # is 4 % of the core's, so its time constant is the shortest in the model and it set the
        # binding dT/dt clip. Both of its links saturate at 5 % of rated power -- a statement that the
        # plug's contact area cannot pass an unbounded flux -- so each is linearised through
        # _saturating_link rather than being capped after the fact.
        ua_plug_salt, q_plug_salt_saturated = _saturating_link(
            0.0045 * power_scale, state.core_temp_c - state.freeze_plug_temp_c, 0.05 * power_scale
        )
        plug_cool_delta = max(state.freeze_plug_temp_c - plug_cooling_target, 0.0)
        ua_plug_cooler, q_plug_cooler_saturated = _saturating_link(
            passive_cooling_factor * 0.007 * power_scale, plug_cool_delta, 0.05 * power_scale
        )
        if plug_cool_delta <= 0.0:
            # Cooling is one-way: the cooler cannot heat the plug back up.
            ua_plug_cooler, q_plug_cooler_saturated = 0.0, 0.0
        q_plug_source = q_startup_heater + q_plug_salt_saturated - q_plug_cooler_saturated
        if config.thermal.scenario == "freeze_plug_drain_down" and time_s >= config.thermal.event_time_s:
            q_plug_source += 0.010 * power_scale
        plug_capacity_rate = plug_heat_capacity / config.thermal.dt_s
        plug_temp_new = (
            plug_capacity_rate * state.freeze_plug_temp_c
            + ua_plug_salt * state.core_temp_c
            + ua_plug_cooler * plug_cooling_target
            + q_plug_source
        ) / (plug_capacity_rate + ua_plug_salt + ua_plug_cooler)
        state.freeze_plug_temp_c = _clip(plug_temp_new, config.thermal.ambient_temp_c, basis.liquidus_c + 250.0)

        if config.phase_change.mode != "disabled":
            target_plug_liquid = 0.0
            if state.freeze_plug_temp_c <= basis.solidus_c:
                target_plug_liquid = 0.0
            elif state.freeze_plug_temp_c >= basis.liquidus_c:
                target_plug_liquid = 1.0
            else:
                target_plug_liquid = (state.freeze_plug_temp_c - basis.solidus_c) / max(basis.liquidus_c - basis.solidus_c, 1e-6)
            state.freeze_plug_liquid_frac += (target_plug_liquid - state.freeze_plug_liquid_frac) * config.thermal.dt_s / 45.0
            state.freeze_plug_liquid_frac = max(0.0, min(1.0, state.freeze_plug_liquid_frac))

            line_growth = 0.0
            if config.thermal.scenario == "line_plugging" and time_s >= config.thermal.event_time_s:
                line_growth += (
                    float(scenario_data["line_plug_bias"]) * config.phase_change.line_plug_growth_factor * config.thermal.dt_s / 500.0
                )
            if (
                state.core_temp_c - (q_primary_to_intermediate * 1.0e6 / max(state.primary_flow_kg_s * primary_props.cp_j_kg_k, 1.0))
                < basis.solidus_c + 8.0
            ):
                line_growth += config.phase_change.line_plug_growth_factor * config.thermal.dt_s / 900.0
            line_melt = 0.0
            if config.thermal.scenario == "restart_after_freeze" and time_s >= config.thermal.event_time_s:
                line_melt += (0.004 + 0.02 * q_startup_heater) * config.thermal.dt_s
            if state.core_temp_c > basis.liquidus_c + 30.0:
                line_melt += 0.0015 * config.thermal.dt_s
            state.line_solid_frac += line_growth - line_melt
            state.line_solid_frac = max(0.0, min(0.95, state.line_solid_frac))

        drain_open_threshold = 0.95
        if config.thermal.scenario == "freeze_plug_drain_down":
            drain_open_threshold = 0.18
        elif config.thermal.scenario in {"station_blackout", "seismic_loss_of_power"}:
            drain_open_threshold = 0.60
        if (
            config.controls.drain_logic_enabled
            and basis.drain_enabled
            and state.trip_latched
            and not state.drain_open
            and state.freeze_plug_liquid_frac >= drain_open_threshold
        ):
            state.drain_open = True
            _append_event(event_log, time_s, "Drain path opened")

        previous_drain_fraction = state.drain_frac
        if state.drain_open:
            state.drain_frac = _relaxation_step(
                state.drain_frac, 1.0, config.thermal.dt_s, max(package.simulation_defaults.drain_time_constant_s, 1.0)
            )
            state.drain_frac = max(0.0, min(1.0, state.drain_frac))
            if state.drain_frac > 0.98:
                _mark_once(state, event_log, "drain_complete", time_s, "Drain inventory nearly fully relocated")

        if state.trip_latched:
            time_after_trip = 0.0 if state.trip_time_s is None else time_s - state.trip_time_s
            fission_power = 0.0
            decay_heat = basis.nominal_power_mwth * _decay_heat_fraction(time_after_trip) * config.thermal.decay_heat_multiplier
        else:
            temp_feedback = max(0.0, state.core_temp_c - basis.nominal_core_temp_c) * 0.0025
            target_power = max(0.0, min(1.2, state.demand_frac - temp_feedback))
            if config.thermal.scenario in {"startup_heatup", "restart_after_freeze"}:
                target_power = min(target_power, float(scenario_data["power_target"]))
            state.power_frac += (target_power - state.power_frac) * config.thermal.dt_s / 40.0
            state.power_frac = max(0.0, min(1.15, state.power_frac))
            fission_power = basis.nominal_power_mwth * state.power_frac * max(0.08, 1.0 - state.drain_frac)
            decay_heat = 0.0

        q_core_gen = fission_power + decay_heat * (1.0 - 0.70 * state.drain_frac) + q_startup_heater
        q_drain_gen = decay_heat * 0.70 * state.drain_frac
        drain_rate_frac_s = (state.drain_frac - previous_drain_fraction) / config.thermal.dt_s
        q_relocation_to_drain = 0.0
        if state.drain_open:
            core_to_drain_delta = max(state.core_temp_c - state.drain_tank_temp_c, 0.0)
            q_relocation_to_drain = min(
                0.35 * basis.nominal_power_mwth,
                basis.primary_inventory_kg * max(drain_rate_frac_s, 0.0) * primary_props.cp_j_kg_k * core_to_drain_delta / 1.0e6,
            )

        # One coupled implicit step for all six nodes. Solving them together rather than one at a
        # time is what removes the need for the old dT/dt clip: the stiffness here is the ratio
        # between the thin vessel wall's time constant and the salt inventory's, and an explicit
        # update at dt = 1 s sits well past the stability limit of the fastest node. It also makes
        # the energy balance close identically, because the internal conductances enter the assembled
        # matrix antisymmetrically and so cancel exactly in the nodal sum.
        internal_ua: list[tuple[str, str, float]] = [
            ("core", "graphite", ua_core_graphite),
            ("core", "vessel", ua_core_vessel),
            ("graphite", "vessel", ua_graphite_vessel),
        ]
        if basis.intermediate_loop is not None:
            internal_ua.append(("core", "intermediate", primary_ua_active))
            internal_ua.append(("intermediate", "bop", intermediate_ua_active))
        else:
            internal_ua.append(("core", "bop", primary_ua_active))
        boundary_ua: list[tuple[str, float, float]] = [
            ("vessel", vessel_ambient_ua_active, config.thermal.ambient_temp_c),
            ("drain", drain_ambient_ua_active, config.thermal.ambient_temp_c),
            ("bop", sink_ua_active, config.thermal.ultimate_sink_temp_c),
        ]
        # Relocation is advective rather than conductive, so it enters as a matched source pair
        # evaluated at the start of the step. Being matched is what matters: it sums to zero over the
        # network and therefore cannot open an energy imbalance no matter how large it is.
        sources: dict[str, float] = {
            "core": q_core_gen - q_relocation_to_drain,
            "drain": q_drain_gen + q_relocation_to_drain,
        }
        pre_step_temps = {
            "core": state.core_temp_c,
            "graphite": state.graphite_temp_c,
            "vessel": state.vessel_temp_c,
            "intermediate": state.intermediate_temp_c,
            "bop": state.bop_temp_c,
            "drain": state.drain_tank_temp_c,
        }
        solved = _implicit_thermal_step(
            capacities_mj_per_c={
                "core": basis.core_heat_capacity_mj_per_c,
                "graphite": basis.graphite_heat_capacity_mj_per_c,
                "vessel": basis.vessel_heat_capacity_mj_per_c,
                "intermediate": basis.intermediate_heat_capacity_mj_per_c,
                "bop": basis.bop_heat_capacity_mj_per_c,
                "drain": basis.drain_heat_capacity_mj_per_c,
            },
            temps_c=pre_step_temps,
            internal_ua_mw_per_c=internal_ua,
            boundary_ua_mw_per_c=boundary_ua,
            sources_mw=sources,
            dt_s=config.thermal.dt_s,
        )

        core_upper = max(basis.liquidus_c + 850.0, basis.nominal_core_temp_c + 200.0)
        structure_upper = max(basis.liquidus_c + 700.0, basis.nominal_core_temp_c + 150.0)
        drain_upper = max(basis.liquidus_c + 450.0, basis.nominal_core_temp_c)
        # These bounds are a sanity envelope, not a rate limiter, and the distinction is the whole
        # point of the change. A rate limiter binds every step of any fast transient and silently
        # rewrites the answer. These bind only if a node leaves the physically representable range,
        # which for a lumped model means the model is being used outside its validity — so when one
        # does bind it is recorded as an event and shows up in the energy imbalance rather than being
        # absorbed quietly.
        bounds = {
            "core": (config.thermal.ambient_temp_c, core_upper),
            "graphite": (config.thermal.ambient_temp_c, structure_upper),
            "vessel": (config.thermal.ambient_temp_c, structure_upper),
            "intermediate": (config.thermal.ambient_temp_c, structure_upper),
            "bop": (config.thermal.ambient_temp_c, structure_upper),
            "drain": (config.thermal.ambient_temp_c, drain_upper),
        }
        for node, (lower, upper) in bounds.items():
            clipped = _clip(solved[node], lower, upper)
            if clipped != solved[node]:
                _mark_once(
                    state,
                    event_log,
                    f"bound_{node}",
                    time_s,
                    f"{node} temperature left the representable range ({solved[node]:.0f} C); lumped model outside validity",
                )
                solved[node] = clipped

        dcore = solved["core"] - pre_step_temps["core"]
        dgraphite = solved["graphite"] - pre_step_temps["graphite"]
        dvessel = solved["vessel"] - pre_step_temps["vessel"]
        dintermediate = solved["intermediate"] - pre_step_temps["intermediate"]
        dbop = solved["bop"] - pre_step_temps["bop"]
        ddrain = solved["drain"] - pre_step_temps["drain"]

        state.core_temp_c = solved["core"]
        state.graphite_temp_c = solved["graphite"]
        state.vessel_temp_c = solved["vessel"]
        state.intermediate_temp_c = solved["intermediate"]
        state.bop_temp_c = solved["bop"]
        state.drain_tank_temp_c = solved["drain"]

        # Fluxes are recomputed from the solved temperatures, not from the ones the step started at.
        # Backward Euler evaluates its fluxes at the end of the step by definition, so reporting the
        # start-of-step values would describe a different integration than the one performed and
        # would leave a residual in the energy balance that is an artefact of the reporting.
        q_core_graphite = ua_core_graphite * (state.core_temp_c - state.graphite_temp_c)
        q_core_vessel = ua_core_vessel * (state.core_temp_c - state.vessel_temp_c)
        q_graphite_vessel = ua_graphite_vessel * (state.graphite_temp_c - state.vessel_temp_c)
        q_vessel_to_ambient = vessel_ambient_ua_active * (state.vessel_temp_c - config.thermal.ambient_temp_c)
        q_drain_to_ambient = drain_ambient_ua_active * (state.drain_tank_temp_c - config.thermal.ambient_temp_c)
        q_bop_to_sink = sink_ua_active * (state.bop_temp_c - config.thermal.ultimate_sink_temp_c)
        if basis.intermediate_loop is not None:
            q_primary_to_intermediate = primary_ua_active * (state.core_temp_c - state.intermediate_temp_c)
            q_intermediate_to_bop = intermediate_ua_active * (state.intermediate_temp_c - state.bop_temp_c)
        else:
            q_primary_to_intermediate = primary_ua_active * (state.core_temp_c - state.bop_temp_c)
            q_intermediate_to_bop = q_primary_to_intermediate

        # Derived loop temperatures.
        primary_delta_t = q_primary_to_intermediate * 1.0e6 / max(state.primary_flow_kg_s * primary_props.cp_j_kg_k, 1.0)
        primary_hot = state.core_temp_c + 0.5 * primary_delta_t
        primary_cold = state.core_temp_c - 0.5 * primary_delta_t
        if basis.intermediate_loop is not None:
            intermediate_delta_t = q_intermediate_to_bop * 1.0e6 / max(state.intermediate_flow_kg_s * secondary_props.cp_j_kg_k, 1.0)
            intermediate_hot = state.intermediate_temp_c + 0.5 * intermediate_delta_t
            intermediate_cold = state.intermediate_temp_c - 0.5 * intermediate_delta_t
        else:
            intermediate_delta_t = 0.0
            intermediate_hot = state.bop_temp_c
            intermediate_cold = state.bop_temp_c
        bop_delta_t = q_bop_to_sink * 1.0e6 / max(state.secondary_flow_kg_s * secondary_props.cp_j_kg_k, 1.0)
        bop_hot = state.bop_temp_c + 0.5 * bop_delta_t
        bop_cold = state.bop_temp_c - 0.5 * bop_delta_t

        # Mechanical screening outputs.
        vessel_stress = _thermal_stress(vessel_node, primary_hot - state.vessel_temp_c, config.mechanics)
        hx_stress = _thermal_stress(hx_node, primary_hot - intermediate_cold, config.mechanics)
        graphite_stress = _thermal_stress(graphite_node, state.core_temp_c - state.graphite_temp_c, config.mechanics)
        vessel_usage = vessel_stress / max(vessel_node.allowable_stress_mpa, 1e-6)
        hx_usage = hx_stress / max(hx_node.allowable_stress_mpa, 1e-6)
        graphite_usage = graphite_stress / max(graphite_node.allowable_stress_mpa, 1e-6)
        vessel_strain = vessel_node.thermal_expansion_1_k * max(state.vessel_temp_c - config.thermal.ambient_temp_c, 0.0)
        hx_strain = hx_node.thermal_expansion_1_k * max(intermediate_hot - config.thermal.ambient_temp_c, 0.0)
        graphite_strain = graphite_node.thermal_expansion_1_k * max(state.graphite_temp_c - config.thermal.ambient_temp_c, 0.0)
        if config.mechanics.mode != "off":
            state.vessel_creep_usage += max(state.vessel_temp_c - 620.0, 0.0) / 2.2e7 * config.thermal.dt_s
            state.hx_creep_usage += max(intermediate_hot - 600.0, 0.0) / 1.8e7 * config.thermal.dt_s
            state.graphite_damage_proxy += abs(dgraphite) * config.mechanics.fatigue_damage_scale / 5.0e4

        dUdt = (
            basis.core_heat_capacity_mj_per_c * dcore / max(config.thermal.dt_s, 1e-9)
            + basis.graphite_heat_capacity_mj_per_c * dgraphite / max(config.thermal.dt_s, 1e-9)
            + basis.vessel_heat_capacity_mj_per_c * dvessel / max(config.thermal.dt_s, 1e-9)
            + basis.intermediate_heat_capacity_mj_per_c * dintermediate / max(config.thermal.dt_s, 1e-9)
            + basis.bop_heat_capacity_mj_per_c * dbop / max(config.thermal.dt_s, 1e-9)
            + basis.drain_heat_capacity_mj_per_c * ddrain / max(config.thermal.dt_s, 1e-9)
        )
        q_generation_total = q_core_gen + q_drain_gen
        q_rejection_total = q_bop_to_sink + q_vessel_to_ambient + q_drain_to_ambient
        energy_imbalance = q_generation_total - q_rejection_total - dUdt

        if vessel_usage > 1.0:
            _mark_once(state, event_log, "vessel_allowable_exceeded", time_s, "Vessel stress exceeded screening allowable")
        if graphite_usage > 1.0:
            _mark_once(state, event_log, "graphite_allowable_exceeded", time_s, "Graphite stress exceeded screening allowable")
        if hx_usage > 1.0:
            _mark_once(state, event_log, "hx_allowable_exceeded", time_s, "Heat exchanger stress exceeded screening allowable")
        if state.core_temp_c > basis.liquidus_c + 240.0:
            _mark_once(
                state, event_log, "high_core_temp_margin", time_s, "Core temperature rose far above the normal liquid operating band"
            )
        if state.line_solid_frac < 0.10 and config.thermal.scenario == "restart_after_freeze" and time_s >= config.thermal.event_time_s:
            _mark_once(state, event_log, "line_reopened", time_s, "Line reopened to near-clear hydraulic area")

        if step_index % output_stride == 0:
            rows.append(
                {
                    "time_s": time_s,
                    "demand_frac": state.demand_frac,
                    "power_frac": state.power_frac,
                    "trip_latched": float(state.trip_latched),
                    "drain_open": float(state.drain_open),
                    "drain_frac": state.drain_frac,
                    "core_temp_c": state.core_temp_c,
                    "graphite_temp_c": state.graphite_temp_c,
                    "vessel_temp_c": state.vessel_temp_c,
                    "intermediate_temp_c": state.intermediate_temp_c,
                    "bop_temp_c": state.bop_temp_c,
                    "freeze_plug_temp_c": state.freeze_plug_temp_c,
                    "drain_tank_temp_c": state.drain_tank_temp_c,
                    "primary_flow_kg_s": state.primary_flow_kg_s,
                    "intermediate_flow_kg_s": state.intermediate_flow_kg_s,
                    "secondary_flow_kg_s": state.secondary_flow_kg_s,
                    "primary_hot_temp_c": primary_hot,
                    "primary_cold_temp_c": primary_cold,
                    "intermediate_hot_temp_c": intermediate_hot,
                    "intermediate_cold_temp_c": intermediate_cold,
                    "bop_hot_temp_c": bop_hot,
                    "bop_cold_temp_c": bop_cold,
                    "line_solid_frac": state.line_solid_frac,
                    "freeze_plug_liquid_frac": state.freeze_plug_liquid_frac,
                    "primary_pressure_drop_bar": float(primary_regime["pressure_drop_bar"]),
                    "secondary_pressure_drop_bar": float(secondary_regime["pressure_drop_bar"]),
                    "natural_circ_established": float(state.natural_circ_established),
                    "sink_availability": float(scenario_data["sink_availability"]),
                    "pump_availability": float(scenario_data["pump_availability"]),
                }
            )
            regime_rows.append(
                {
                    "time_s": time_s,
                    "primary_re": float(primary_regime["re"]),
                    "primary_pr": float(primary_regime["pr"]),
                    "primary_gr": float(primary_regime["gr"]),
                    "primary_ra": float(primary_regime["ra"]),
                    "primary_ri": float(primary_regime["ri"]),
                    "primary_nu": float(primary_regime["nu_mixed"]),
                    "primary_ua_mw_per_k": primary_ua,
                    "intermediate_ua_mw_per_k": intermediate_ua,
                    "sink_ua_mw_per_k": sink_ua,
                    "primary_film_ratio": primary_film_ratio,
                    "intermediate_film_ratio": intermediate_film_ratio,
                    "secondary_film_ratio": secondary_film_ratio,
                    "primary_local_pressure_drop_bar": float(primary_regime["local_pressure_drop_bar"]),
                    "primary_distributed_pressure_drop_bar": float(primary_regime["distributed_pressure_drop_bar"]),
                    "primary_buoyancy_head_bar": float(primary_regime["buoyancy_head_bar"]),
                    "primary_pressure_drop_bar": float(primary_regime["pressure_drop_bar"]),
                    "primary_regime": str(primary_regime["regime"]),
                    "secondary_re": float(secondary_regime["re"]),
                    "secondary_pr": float(secondary_regime["pr"]),
                    "secondary_gr": float(secondary_regime["gr"]),
                    "secondary_ra": float(secondary_regime["ra"]),
                    "secondary_ri": float(secondary_regime["ri"]),
                    "secondary_nu": float(secondary_regime["nu_mixed"]),
                    "secondary_regime": str(secondary_regime["regime"]),
                }
            )
            mech_rows.append(
                {
                    "time_s": time_s,
                    "vessel_stress_mpa": vessel_stress,
                    "hx_stress_mpa": hx_stress,
                    "graphite_stress_mpa": graphite_stress,
                    "vessel_usage_ratio": vessel_usage,
                    "hx_usage_ratio": hx_usage,
                    "graphite_usage_ratio": graphite_usage,
                    "vessel_strain": vessel_strain,
                    "hx_strain": hx_strain,
                    "graphite_strain": graphite_strain,
                    "vessel_creep_usage": state.vessel_creep_usage,
                    "hx_creep_usage": state.hx_creep_usage,
                    "graphite_damage_proxy": state.graphite_damage_proxy,
                }
            )
            energy_rows.append(
                {
                    "time_s": time_s,
                    "q_core_gen_mw": q_core_gen,
                    "q_drain_gen_mw": q_drain_gen,
                    "q_primary_to_intermediate_mw": q_primary_to_intermediate,
                    "q_intermediate_to_bop_mw": q_intermediate_to_bop,
                    "q_bop_to_sink_mw": q_bop_to_sink,
                    "q_core_graphite_mw": q_core_graphite,
                    "q_core_vessel_mw": q_core_vessel,
                    "q_graphite_vessel_mw": q_graphite_vessel,
                    "q_vessel_to_ambient_mw": q_vessel_to_ambient,
                    "q_drain_to_ambient_mw": q_drain_to_ambient,
                    "q_relocation_to_drain_mw": q_relocation_to_drain,
                    "drain_mass_flow_kg_s": basis.primary_inventory_kg * drain_rate_frac_s,
                    "energy_imbalance_mw": energy_imbalance,
                }
            )

    thermal_history = pd.DataFrame(rows)
    regime_history = pd.DataFrame(regime_rows)
    mechanics_history = pd.DataFrame(mech_rows)
    energy_history = pd.DataFrame(energy_rows)

    if thermal_history.empty:
        raise RuntimeError("Step 4 thermal history is empty.")

    melt_time = None
    melt_threshold = 0.95
    if config.thermal.scenario == "freeze_plug_drain_down":
        melt_threshold = 0.18
    elif config.thermal.scenario in {"station_blackout", "seismic_loss_of_power"}:
        melt_threshold = 0.60
    melt_hits = thermal_history[thermal_history["freeze_plug_liquid_frac"] >= melt_threshold]
    if not melt_hits.empty:
        melt_time = float(melt_hits.iloc[0]["time_s"])
    reopen_time = None
    reopen_hits = thermal_history[thermal_history["line_solid_frac"] <= 0.10]
    if not reopen_hits.empty and config.thermal.scenario == "restart_after_freeze":
        reopen_time = float(reopen_hits.iloc[0]["time_s"])

    stable_end_state = True
    if len(thermal_history) >= 6:
        tail = thermal_history.tail(6)
        stable_end_state = bool(
            tail["core_temp_c"].max() - tail["core_temp_c"].min() < 10.0
            and tail["drain_tank_temp_c"].max() - tail["drain_tank_temp_c"].min() < 10.0
        )
    if not stable_end_state:
        warnings.append("The final thermal state is still moving noticeably; extend the simulation horizon for a clearer end state.")

    summary = Step4Summary(
        scenario=config.thermal.scenario,
        peak_core_temp_c=float(thermal_history["core_temp_c"].max()),
        peak_graphite_temp_c=float(thermal_history["graphite_temp_c"].max()),
        peak_vessel_temp_c=float(thermal_history["vessel_temp_c"].max()),
        peak_drain_tank_temp_c=float(thermal_history["drain_tank_temp_c"].max()),
        min_primary_flow_kg_s=float(thermal_history["primary_flow_kg_s"].min()),
        min_secondary_flow_kg_s=float(thermal_history["secondary_flow_kg_s"].min()),
        max_primary_pressure_drop_bar=float(thermal_history["primary_pressure_drop_bar"].max()),
        max_vessel_stress_mpa=float(mechanics_history["vessel_stress_mpa"].max()),
        max_hx_stress_mpa=float(mechanics_history["hx_stress_mpa"].max()),
        max_graphite_stress_mpa=float(mechanics_history["graphite_stress_mpa"].max()),
        max_vessel_usage_ratio=float(mechanics_history["vessel_usage_ratio"].max()),
        max_hx_usage_ratio=float(mechanics_history["hx_usage_ratio"].max()),
        max_graphite_usage_ratio=float(mechanics_history["graphite_usage_ratio"].max()),
        freeze_plug_melt_time_s=melt_time,
        line_reopen_time_s=reopen_time,
        drain_initiated=bool(thermal_history["drain_open"].max() > 0.5),
        natural_circulation_established=bool(thermal_history["natural_circ_established"].max() > 0.5),
        stable_end_state=stable_end_state,
        peak_energy_imbalance_mw=float(energy_history["energy_imbalance_mw"].abs().max()),
        notes=[
            "Primary flow regime is classified from Reynolds number and buoyancy ratio, not from a CFD field solution.",
            "Mechanical results are thermal-stress screening metrics suitable for architecture studies and setpoint shaping.",
        ],
    )

    return Step4ExecutionBundle(
        basis=basis,
        config=config,
        thermal_history=thermal_history,
        regime_history=regime_history,
        mechanics_history=mechanics_history,
        energy_history=energy_history,
        event_log=event_log,
        summary=summary,
        warnings=warnings,
    )
