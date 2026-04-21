from __future__ import annotations

from dataclasses import dataclass
from math import exp, pi, sqrt
from typing import Any

import pandas as pd

from msr_scope_v1 import ScopeV1

from .models import PlantDesignPackage
from .step4_models import (
    ControlsConfig,
    HeatTransferPath,
    HydraulicLoopSpec,
    MechanicsConfig,
    PhaseChangeConfig,
    RUNTIME_PRESETS,
    SaltPropertyState,
    Step4Config,
    Step4DesignBasis,
    Step4ExecutionBundle,
    Step4Summary,
    StructureNodeSpec,
)


SCENARIO_LIBRARY: dict[str, dict[str, str]] = {
    "steady_state": {"category": "normal_operation", "family": "thermal_hydraulic_events", "label": "Steady-state hold"},
    "startup_heatup": {"category": "normal_operation", "family": "thermal_hydraulic_events", "label": "Startup heatup"},
    "planned_load_follow": {"category": "normal_operation", "family": "thermal_hydraulic_events", "label": "Planned load-follow"},
    "single_pump_coastdown": {"category": "aoo", "family": "thermal_hydraulic_events", "label": "Single pump coastdown"},
    "loss_of_forced_circulation": {"category": "dbe", "family": "thermal_hydraulic_events", "label": "Loss of forced circulation"},
    "loss_of_heat_sink": {"category": "dbe", "family": "thermal_hydraulic_events", "label": "Loss of heat sink"},
    "heat_exchanger_tube_leak": {"category": "dbe", "family": "thermal_hydraulic_events", "label": "Heat exchanger tube leak"},
    "freeze_plug_drain_down": {"category": "dbe", "family": "salt_specific_events", "label": "Freeze-plug drain-down"},
    "line_plugging": {"category": "dbe", "family": "salt_specific_events", "label": "Line plugging"},
    "restart_after_freeze": {"category": "normal_operation", "family": "salt_specific_events", "label": "Restart after freeze"},
    "station_blackout": {"category": "external", "family": "external_hazards", "label": "Station blackout"},
    "seismic_loss_of_power": {"category": "external", "family": "external_hazards", "label": "Seismic loss of power"},
}

SCENARIO_DESCRIPTIONS: dict[str, str] = {
    "steady_state": "Holds the plant near its nominal thermal-hydraulic condition to inspect loop balances and margins.",
    "startup_heatup": "Uses auxiliary heating and gradual flow establishment to warm salts, structures, and freeze-sensitive locations.",
    "planned_load_follow": "Reduces demanded power while coordinated pump and heat-rejection systems follow the power maneuver.",
    "single_pump_coastdown": "A partial-flow event in which one circulating path coasts down but the plant remains in an operational occurrence envelope.",
    "loss_of_forced_circulation": "All forced primary circulation is lost and the model checks whether natural circulation can carry decay heat.",
    "loss_of_heat_sink": "Ultimate heat rejection degrades and the primary, intermediate, and balance-of-plant thermal inventories heat up together.",
    "heat_exchanger_tube_leak": "A heat exchanger upset isolates heat-rejection capacity and penalizes hydraulic performance.",
    "freeze_plug_drain_down": "The freeze plug warms and the active inventory drains to a passive tank where cooldown and re-solidification are tracked.",
    "line_plugging": "A cold-leg or transfer-line solidification event reduces flow area and can force protective action.",
    "restart_after_freeze": "Restart heaters and thermal-management paths reopen a partially frozen line so circulation can be restored.",
    "station_blackout": "Loss of offsite power removes pumps and degrades sink performance, challenging natural circulation and passive drain features.",
    "seismic_loss_of_power": "A harsher loss-of-power case with stronger structural transients and degraded hydraulic margins.",
}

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
    categories = set(scope.safety_basis.event_categories)
    families = set(scope.safety_basis.scenario_families)
    allowed: list[str] = []
    for name, meta in SCENARIO_LIBRARY.items():
        if meta["category"] == "external":
            allowed.append(name)
            continue
        if meta["category"] in categories and meta["family"] in families:
            allowed.append(name)
    if scope.design_variant.drain_system == "none_applicable":
        allowed = [item for item in allowed if item not in {"freeze_plug_drain_down"}]
    if scope.design_variant.fuel_form == "static_salt_fuel":
        allowed = [item for item in allowed if item not in {"freeze_plug_drain_down"}]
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


def _salt_properties(salt_family: str, temp_c: float) -> SaltPropertyState:
    temp_c = max(350.0, float(temp_c))
    if salt_family == "chloride":
        density = 3950.0 - 0.62 * (temp_c - 650.0)
        cp = 1180.0 + 0.18 * (temp_c - 650.0)
        mu = 0.018 * exp(-0.0045 * (temp_c - 500.0))
        k = 0.48 + 0.00010 * (temp_c - 650.0)
        beta = 2.9e-4
    else:
        density = 3400.0 - 0.52 * (temp_c - 600.0)
        cp = 1900.0 + 0.12 * (temp_c - 600.0)
        mu = 0.009 * exp(-0.0040 * (temp_c - 500.0))
        k = 0.80 + 0.00012 * (temp_c - 600.0)
        beta = 3.5e-4
    nu = mu / max(density, 1.0)
    pr = cp * mu / max(k, 1e-6)
    return SaltPropertyState(
        reference_temp_c=temp_c,
        density_kg_m3=max(density, 1500.0),
        cp_j_kg_k=max(cp, 500.0),
        viscosity_pa_s=max(mu, 5e-4),
        conductivity_w_m_k=max(k, 0.05),
        prandtl=max(pr, 0.05),
        thermal_expansion_1_k=beta,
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


def _loop_spec(label: str, fluid: str, nominal_flow_kg_s: float, density_kg_m3: float, length_m: float, elevation_m: float, delta_t_c: float, roughness_mm: float, has_pump: bool = True, active: bool = True) -> HydraulicLoopSpec:
    velocity = max(0.35, min(2.6, nominal_flow_kg_s / max(density_kg_m3, 1.0) / max(1e-6, nominal_flow_kg_s / max(density_kg_m3, 1.0) / 1.25)))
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


def _structure_specs(scope: ScopeV1, power_mw: float) -> list[StructureNodeSpec]:
    moderated = scope.design_variant.moderator != "none"
    graphite_mass = 2400.0 * max(power_mw / 10.0, 1.0) ** 0.82 if moderated else 180.0
    graphite_allowable = 14.0 if moderated else 18.0
    vessel_mass = 1800.0 * max(power_mw / 10.0, 1.0) ** 0.78
    hx_mass = 1300.0 * max(power_mw / 10.0, 1.0) ** 0.82
    drain_shell_mass = 800.0 * max(power_mw / 10.0, 1.0) ** 0.70
    return [
        StructureNodeSpec(
            node_id="graphite",
            label="Graphite / in-core structure",
            material="graphite" if moderated else "reflector structure",
            mass_kg=graphite_mass,
            heat_capacity_j_kg_k=710.0,
            conductivity_w_m_k=35.0 if moderated else 18.0,
            thickness_m=0.12,
            exchange_area_m2=16.0 * max(power_mw / 10.0, 1.0) ** 0.5,
            thermal_expansion_1_k=4.5e-6,
            youngs_modulus_gpa=11.0,
            poisson_ratio=0.18,
            allowable_stress_mpa=graphite_allowable,
        ),
        StructureNodeSpec(
            node_id="vessel",
            label="Primary vessel / pipe wall",
            material="alloy_n_or_equivalent",
            mass_kg=vessel_mass,
            heat_capacity_j_kg_k=520.0,
            conductivity_w_m_k=18.5,
            thickness_m=0.035 if power_mw < 100.0 else 0.065,
            exchange_area_m2=11.0 * max(power_mw / 10.0, 1.0) ** 0.56,
            thermal_expansion_1_k=1.25e-5,
            youngs_modulus_gpa=180.0,
            poisson_ratio=0.30,
            allowable_stress_mpa=110.0 if power_mw < 100.0 else 95.0,
        ),
        StructureNodeSpec(
            node_id="hx_metal",
            label="Heat exchanger metal",
            material="high_temperature_nickel_alloy",
            mass_kg=hx_mass,
            heat_capacity_j_kg_k=520.0,
            conductivity_w_m_k=20.0,
            thickness_m=0.006,
            exchange_area_m2=30.0 * max(power_mw / 10.0, 1.0) ** 0.63,
            thermal_expansion_1_k=1.30e-5,
            youngs_modulus_gpa=175.0,
            poisson_ratio=0.29,
            allowable_stress_mpa=105.0,
        ),
        StructureNodeSpec(
            node_id="drain_tank_shell",
            label="Drain tank shell",
            material="stainless_or_alloy_shell",
            mass_kg=drain_shell_mass,
            heat_capacity_j_kg_k=520.0,
            conductivity_w_m_k=16.0,
            thickness_m=0.028,
            exchange_area_m2=18.0 * max(power_mw / 10.0, 1.0) ** 0.58,
            thermal_expansion_1_k=1.15e-5,
            youngs_modulus_gpa=175.0,
            poisson_ratio=0.30,
            allowable_stress_mpa=95.0,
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
    primary_props = _salt_properties(scope.design_variant.salt_family, primary_temp)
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
        has_pump=scope.design_variant.fuel_form == "circulating_liquid_fuel" or scope.design_variant.primary_configuration != "pool_integral",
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

    core_cap = max(2.0, 0.012 * primary_inventory_kg * primary_props.cp_j_kg_k / 1.0e6)
    graphite_cap = max(0.15, next(node.mass_kg * node.heat_capacity_j_kg_k for node in structures if node.node_id == "graphite") / 1.0e6)
    vessel_cap = max(0.10, next(node.mass_kg * node.heat_capacity_j_kg_k for node in structures if node.node_id == "vessel") / 1.0e6)
    intermediate_cap = max(0.12, 0.40 * core_cap if intermediate_active else 0.18 * core_cap)
    bop_cap = max(0.18, 0.55 * core_cap)
    drain_cap = max(0.15, 0.45 * core_cap)

    ua_primary = package.simulation_defaults.primary_heat_transfer_mw_per_c * (1.00 if intermediate_active else 0.85)
    ua_intermediate = max(0.05, ua_primary * (0.72 if intermediate_active else 0.0))
    ua_sink = package.simulation_defaults.sink_heat_transfer_mw_per_c * (0.95 if scope.design_variant.power_conversion == "rankine" else 1.10)
    ua_core_graphite = 0.030 * nominal_power if scope.design_variant.moderator != "none" else 0.010 * nominal_power
    ua_core_vessel = 0.016 * nominal_power
    ua_graphite_vessel = 0.010 * nominal_power if scope.design_variant.moderator != "none" else 0.004 * nominal_power
    ua_vessel_ambient = 0.006 * nominal_power
    ua_drain_ambient = 0.010 * nominal_power
    ua_plug_salt = 0.004 * nominal_power if drain_enabled else 0.0
    ua_plug_cooler = 0.007 * nominal_power if drain_enabled else 0.0

    heat_paths = [
        HeatTransferPath(path_id="core_to_graphite", hot_side="core_salt", cold_side="graphite", ua_mw_per_k=ua_core_graphite, note="Conjugate salt-to-graphite exchange."),
        HeatTransferPath(path_id="core_to_vessel", hot_side="core_salt", cold_side="vessel", ua_mw_per_k=ua_core_vessel, note="Primary salt to structural metal."),
        HeatTransferPath(path_id="graphite_to_vessel", hot_side="graphite", cold_side="vessel", ua_mw_per_k=ua_graphite_vessel, note="Internal conduction and contact resistance lump."),
        HeatTransferPath(path_id="primary_to_intermediate", hot_side="primary_loop", cold_side="intermediate_loop" if intermediate_active else "bop_loop", ua_mw_per_k=ua_primary, note="Primary heat exchanger duty basis."),
        HeatTransferPath(path_id="intermediate_to_bop", hot_side="intermediate_loop", cold_side="bop_loop", ua_mw_per_k=ua_intermediate, note="Intermediate to power-conversion interface."),
        HeatTransferPath(path_id="bop_to_sink", hot_side="bop_loop", cold_side="ultimate_sink", ua_mw_per_k=ua_sink, note="Ultimate heat rejection path."),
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
        except Exception:  # noqa: BLE001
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
        intermediate_flow = (basis.intermediate_loop.nominal_flow_kg_s if basis.intermediate_loop else basis.secondary_loop.nominal_flow_kg_s) * 0.10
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
        intermediate_flow = (basis.intermediate_loop.nominal_flow_kg_s if basis.intermediate_loop else basis.secondary_loop.nominal_flow_kg_s) * 0.08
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


def _decay_heat_fraction(time_after_trip_s: float) -> float:
    time_after_trip_s = max(0.0, time_after_trip_s)
    return 0.012 + 0.055 * exp(-time_after_trip_s / 350.0) + 0.010 * exp(-time_after_trip_s / 4000.0)


def _friction_factor(reynolds: float) -> float:
    re = max(abs(reynolds), 1.0)
    if re < 2300.0:
        return 64.0 / re
    return 0.3164 / re**0.25


def _nusselt_forced(re: float, pr: float) -> float:
    if re < 2300.0:
        return 4.36
    re_eff = max(min(re, 1.0e8), 1.0)
    pr_eff = max(min(pr, 25.0), 0.7)
    return 0.023 * re_eff**0.8 * pr_eff**0.4


def _nusselt_natural(ra: float, pr: float) -> float:
    ra_eff = max(min(ra, 1.0e18), 1.0)
    pr_eff = max(min(pr, 25.0), 0.1)
    return max(1.0, 0.13 * (ra_eff * pr_eff) ** (1.0 / 3.0))


def _regime(loop: HydraulicLoopSpec, props: SaltPropertyState, flow_kg_s: float, delta_t_c: float, pressure_loss_multiplier: float) -> dict[str, float | str]:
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
    ff = _friction_factor(reynolds)
    nu_forced = _nusselt_forced(reynolds, props.prandtl)
    nu_natural = _nusselt_natural(rayleigh, props.prandtl)
    nu_mixed = (nu_forced**3 + nu_natural**3) ** (1.0 / 3.0)
    pressure_drop_bar = (ff * loop.length_m / max(diameter, 1e-6) * 0.5 * rho * velocity**2 * pressure_loss_multiplier) / 1.0e5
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
        "buoyancy_head_bar": buoyancy_head_bar,
        "regime": regime_name,
    }


def _natural_circulation_flow(loop: HydraulicLoopSpec, props: SaltPropertyState, delta_t_c: float, multiplier: float) -> float:
    if delta_t_c <= 0.0:
        return 0.0
    density = props.density_kg_m3
    buoyancy = density * G_M_S2 * props.thermal_expansion_1_k * delta_t_c * max(loop.elevation_change_m, 0.1)
    re_guess = max(400.0, density * 0.2 * loop.hydraulic_diameter_m / max(props.viscosity_pa_s, 1e-6))
    ff = _friction_factor(re_guess)
    loss_coeff = max(0.6, (ff * loop.length_m / max(loop.hydraulic_diameter_m, 1e-6) + 2.5) * multiplier)
    velocity = sqrt(max(2.0 * buoyancy / max(density * loss_coeff, 1e-9), 0.0))
    return density * loop.flow_area_m2 * velocity


def _flow_target(loop: HydraulicLoopSpec, props: SaltPropertyState, state: _State, config: Step4Config, scenario_data: dict[str, float], delta_t_c: float) -> tuple[float, dict[str, float | str]]:
    loop_regime = _regime(loop, props, max(state.primary_flow_kg_s if loop.loop_id == "primary_loop" else state.secondary_flow_kg_s if loop.loop_id == "balance_of_plant_loop" else state.intermediate_flow_kg_s, 1e-6), delta_t_c, config.hydraulics.pressure_loss_multiplier)
    natural = _natural_circulation_flow(loop, props, delta_t_c, config.hydraulics.pressure_loss_multiplier) if config.hydraulics.enable_natural_circulation else 0.0
    forced = loop.nominal_flow_kg_s * scenario_data.get("pump_availability", 1.0)
    flow_target = sqrt(max(forced, 0.0) ** 2 + max(natural, 0.0) ** 2)
    flow_target *= max(0.03, (1.0 - state.line_solid_frac) ** 2)
    if state.drain_open and loop.loop_id == "primary_loop":
        flow_target *= max(0.05, 1.0 - 0.85 * state.drain_frac)
    return flow_target, loop_regime


def _scenario_effects(basis: Step4DesignBasis, config: Step4Config, state: _State, time_s: float, event_log: list[dict[str, Any]]) -> dict[str, float | bool]:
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
        manual_trip = True if after > 45.0 else False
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


def _cap_temp_step(delta_c: float, dt_s: float, rate_limit_c_per_s: float) -> float:
    limit = max(1.0, rate_limit_c_per_s * max(dt_s, 1e-6))
    return _clip(delta_c, -limit, limit)


def run_step4_analysis(scope: ScopeV1, package: PlantDesignPackage, config: Step4Config | None = None, step3_bundle: Any | None = None, _basis: Any | None = None) -> Step4ExecutionBundle:
    config = config or build_step4_default_config(scope)
    basis = _basis if _basis is not None else synthesize_step4_basis(scope, package, step3_bundle=step3_bundle)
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

    steps = int(config.thermal.end_time_s / config.thermal.dt_s) + 1
    output_stride = max(1, int(config.thermal.output_stride))

    for step_index in range(steps):
        time_s = step_index * config.thermal.dt_s
        state.time_s = time_s

        primary_props = _salt_properties(scope.design_variant.salt_family, state.core_temp_c)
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
            elif state.primary_flow_kg_s < package.simulation_defaults.trip_low_primary_flow_frac * basis.primary_loop.nominal_flow_kg_s and time_s > config.thermal.event_time_s + 10.0:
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
        intermediate_target = primary_target if basis.intermediate_loop is None else basis.intermediate_loop.nominal_flow_kg_s * float(scenario_data["pump_availability"])
        if basis.intermediate_loop is not None and config.hydraulics.enable_natural_circulation:
            intermediate_target = sqrt(intermediate_target**2 + _natural_circulation_flow(basis.intermediate_loop, secondary_props, delta_t_primary * 0.7, config.hydraulics.pressure_loss_multiplier) ** 2)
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
        state.primary_flow_kg_s += (primary_target - state.primary_flow_kg_s) * config.thermal.dt_s / tau_primary
        state.intermediate_flow_kg_s += (intermediate_target - state.intermediate_flow_kg_s) * config.thermal.dt_s / 20.0
        state.secondary_flow_kg_s += (secondary_target - state.secondary_flow_kg_s) * config.thermal.dt_s / tau_secondary
        state.primary_flow_kg_s = max(0.0, state.primary_flow_kg_s)
        state.intermediate_flow_kg_s = max(0.0, state.intermediate_flow_kg_s)
        state.secondary_flow_kg_s = max(0.0, state.secondary_flow_kg_s)

        if not state.natural_circ_established and float(scenario_data["pump_availability"]) < 0.10 and state.primary_flow_kg_s > 0.18 * basis.primary_loop.nominal_flow_kg_s:
            state.natural_circ_established = True
            _append_event(event_log, time_s, "Natural circulation established")

        flow_frac_primary = state.primary_flow_kg_s / max(basis.primary_loop.nominal_flow_kg_s, 1e-9)
        flow_frac_intermediate = state.intermediate_flow_kg_s / max((basis.intermediate_loop.nominal_flow_kg_s if basis.intermediate_loop else basis.primary_loop.nominal_flow_kg_s), 1e-9)
        flow_frac_secondary = state.secondary_flow_kg_s / max(basis.secondary_loop.nominal_flow_kg_s, 1e-9)

        primary_ua = next(path.ua_mw_per_k for path in basis.heat_paths if path.path_id == "primary_to_intermediate")
        intermediate_ua = next(path.ua_mw_per_k for path in basis.heat_paths if path.path_id == "intermediate_to_bop")
        sink_ua = next(path.ua_mw_per_k for path in basis.heat_paths if path.path_id == "bop_to_sink")
        primary_ua *= max(0.15, flow_frac_primary**0.75) * max(0.10, 1.0 - config.hydraulics.fouling_fraction - float(scenario_data["leak_penalty"]) * 0.25)
        intermediate_ua *= max(0.10, flow_frac_intermediate**0.80) if basis.intermediate_loop is not None else 0.0
        sink_ua *= max(0.08, flow_frac_secondary**0.85) * max(0.05, float(scenario_data["sink_availability"]))

        power_scale = basis.nominal_power_mwth
        q_core_graphite = _cap_mw(
            next(path.ua_mw_per_k for path in basis.heat_paths if path.path_id == "core_to_graphite") * (state.core_temp_c - state.graphite_temp_c),
            0.55 * power_scale,
        )
        q_core_vessel = _cap_mw(
            next(path.ua_mw_per_k for path in basis.heat_paths if path.path_id == "core_to_vessel") * (state.core_temp_c - state.vessel_temp_c),
            0.35 * power_scale,
        )
        q_graphite_vessel = _cap_mw(
            next(path.ua_mw_per_k for path in basis.heat_paths if path.path_id == "graphite_to_vessel") * (state.graphite_temp_c - state.vessel_temp_c),
            0.25 * power_scale,
        )
        q_primary_to_intermediate = _cap_mw(primary_ua * max(state.core_temp_c - state.intermediate_temp_c, 0.0), 1.10 * power_scale)
        q_intermediate_to_bop = _cap_mw(
            (intermediate_ua * max(state.intermediate_temp_c - state.bop_temp_c, 0.0)) if basis.intermediate_loop is not None else q_primary_to_intermediate,
            1.05 * power_scale,
        )
        q_bop_to_sink = _cap_mw(sink_ua * max(state.bop_temp_c - config.thermal.ultimate_sink_temp_c, 0.0), 1.05 * power_scale)
        q_vessel_to_ambient = _cap_mw(0.006 * power_scale * max(state.vessel_temp_c - config.thermal.ambient_temp_c, 0.0), 0.10 * power_scale)
        q_drain_to_ambient = _cap_mw(0.010 * power_scale * max(state.drain_tank_temp_c - config.thermal.ambient_temp_c, 0.0), 0.12 * power_scale)
        q_startup_heater = _cap_mw(float(scenario_data["heater_power_mw"]), 0.08 * power_scale)

        # Freeze plug and line state updates.
        plug_cooling_target = basis.freeze_plug_hold_temp_c if bool(scenario_data["plug_cooling_on"]) else config.thermal.ambient_temp_c + 20.0
        q_plug_from_salt = _cap_mw(0.0045 * power_scale * (state.core_temp_c - state.freeze_plug_temp_c), 0.05 * power_scale)
        if config.thermal.scenario == "freeze_plug_drain_down" and time_s >= config.thermal.event_time_s:
            q_plug_from_salt += 0.010 * power_scale
        passive_cooling_factor = 1.0 if bool(scenario_data["plug_cooling_on"]) else 0.18
        q_plug_to_cooler = _cap_mw(passive_cooling_factor * 0.007 * power_scale * max(state.freeze_plug_temp_c - plug_cooling_target, 0.0), 0.05 * power_scale)
        plug_heat_capacity = 0.04 * basis.core_heat_capacity_mj_per_c
        dplug = (q_plug_from_salt - q_plug_to_cooler + q_startup_heater) / max(plug_heat_capacity, 1e-6) * config.thermal.dt_s
        dplug = _cap_temp_step(dplug, config.thermal.dt_s, 2.5)
        state.freeze_plug_temp_c = _clip(state.freeze_plug_temp_c + dplug, config.thermal.ambient_temp_c, basis.liquidus_c + 250.0)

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
                line_growth += float(scenario_data["line_plug_bias"]) * config.phase_change.line_plug_growth_factor * config.thermal.dt_s / 500.0
            if state.core_temp_c - (q_primary_to_intermediate * 1.0e6 / max(state.primary_flow_kg_s * primary_props.cp_j_kg_k, 1.0)) < basis.solidus_c + 8.0:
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
        if config.controls.drain_logic_enabled and basis.drain_enabled and state.trip_latched and not state.drain_open and state.freeze_plug_liquid_frac >= drain_open_threshold:
            state.drain_open = True
            _append_event(event_log, time_s, "Drain path opened")

        if state.drain_open:
            state.drain_frac += (1.0 - state.drain_frac) * config.thermal.dt_s / max(package.simulation_defaults.drain_time_constant_s, 1.0)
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
        drain_rate_frac_s = (state.drain_frac / max(config.thermal.dt_s, 1e-6)) if state.drain_open else 0.0
        q_relocation_to_drain = 0.0
        if state.drain_open:
            core_to_drain_delta = max(state.core_temp_c - state.drain_tank_temp_c, 0.0)
            q_relocation_to_drain = min(
                0.35 * basis.nominal_power_mwth,
                basis.primary_inventory_kg * max(drain_rate_frac_s, 0.0) * primary_props.cp_j_kg_k * core_to_drain_delta / 1.0e6,
            )

        dcore = (q_core_gen - q_primary_to_intermediate - q_core_graphite - q_core_vessel - q_relocation_to_drain) / max(basis.core_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s
        dgraphite = (q_core_graphite - q_graphite_vessel) / max(basis.graphite_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s
        dvessel = (q_core_vessel + q_graphite_vessel - q_vessel_to_ambient) / max(basis.vessel_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s
        if basis.intermediate_loop is not None:
            dintermediate = (q_primary_to_intermediate - q_intermediate_to_bop) / max(basis.intermediate_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s
            dbop = (q_intermediate_to_bop - q_bop_to_sink) / max(basis.bop_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s
        else:
            dintermediate = 0.0
            dbop = (q_primary_to_intermediate - q_bop_to_sink) / max(basis.bop_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s
        ddrain = (q_relocation_to_drain + q_drain_gen - q_drain_to_ambient) / max(basis.drain_heat_capacity_mj_per_c, 1e-6) * config.thermal.dt_s

        dcore = _cap_temp_step(dcore, config.thermal.dt_s, 5.0)
        dgraphite = _cap_temp_step(dgraphite, config.thermal.dt_s, 4.0)
        dvessel = _cap_temp_step(dvessel, config.thermal.dt_s, 3.5)
        dintermediate = _cap_temp_step(dintermediate, config.thermal.dt_s, 4.5)
        dbop = _cap_temp_step(dbop, config.thermal.dt_s, 4.5)
        ddrain = _cap_temp_step(ddrain, config.thermal.dt_s, 3.0)

        state.core_temp_c += dcore
        state.graphite_temp_c += dgraphite
        state.vessel_temp_c += dvessel
        state.intermediate_temp_c += dintermediate
        state.bop_temp_c += dbop
        state.drain_tank_temp_c += ddrain
        core_upper = max(basis.liquidus_c + 850.0, basis.nominal_core_temp_c + 200.0)
        structure_upper = max(basis.liquidus_c + 700.0, basis.nominal_core_temp_c + 150.0)
        drain_upper = max(basis.liquidus_c + 450.0, basis.nominal_core_temp_c)
        state.core_temp_c = _clip(state.core_temp_c, config.thermal.ambient_temp_c, core_upper)
        state.graphite_temp_c = _clip(state.graphite_temp_c, config.thermal.ambient_temp_c, structure_upper)
        state.vessel_temp_c = _clip(state.vessel_temp_c, config.thermal.ambient_temp_c, structure_upper)
        state.intermediate_temp_c = _clip(state.intermediate_temp_c, config.thermal.ambient_temp_c, structure_upper)
        state.bop_temp_c = _clip(state.bop_temp_c, config.thermal.ambient_temp_c, structure_upper)
        state.drain_tank_temp_c = _clip(state.drain_tank_temp_c, config.thermal.ambient_temp_c, drain_upper)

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
            _mark_once(state, event_log, "high_core_temp_margin", time_s, "Core temperature rose far above the normal liquid operating band")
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
                    "q_vessel_to_ambient_mw": q_vessel_to_ambient,
                    "q_drain_to_ambient_mw": q_drain_to_ambient,
                    "q_relocation_to_drain_mw": q_relocation_to_drain,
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
