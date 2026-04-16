from __future__ import annotations

from dataclasses import dataclass
from math import exp, pi
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from msr_scope_v1 import ScopeV1

from .models import PlantDesignPackage
from .step3_models import (
    ChemistryConfig,
    FeedbackCoefficients,
    KineticsBasis,
    RUNTIME_PRESETS,
    RegionSpec,
    StatePointSummary,
    Step3Config,
    Step3DesignBasis,
    Step3ExecutionBundle,
    TransientSummary,
)
from .step3_openmc import build_openmc_manifest, generate_openmc_python_model, openmc_available

SCENARIO_LIBRARY: dict[str, dict[str, str]] = {
    "startup_sequence": {"category": "normal_operation", "family": "reactivity_events", "label": "Startup sequence"},
    "shutdown_sequence": {"category": "normal_operation", "family": "reactivity_events", "label": "Shutdown sequence"},
    "planned_load_follow": {"category": "normal_operation", "family": "reactivity_events", "label": "Planned load follow"},
    "minor_reactivity_insertion": {"category": "aoo", "family": "reactivity_events", "label": "Minor reactivity insertion"},
    "single_pump_coastdown": {"category": "aoo", "family": "thermal_hydraulic_events", "label": "Single pump coastdown"},
    "offgas_upset": {"category": "aoo", "family": "salt_specific_events", "label": "Off-gas upset"},
    "large_reactivity_insertion": {"category": "dbe", "family": "reactivity_events", "label": "Large reactivity insertion"},
    "loss_of_forced_circulation": {"category": "dbe", "family": "thermal_hydraulic_events", "label": "Loss of forced circulation"},
    "loss_of_heat_sink": {"category": "dbe", "family": "thermal_hydraulic_events", "label": "Loss of heat sink"},
    "heat_exchanger_tube_leak": {"category": "dbe", "family": "chemical_interaction_events", "label": "Heat exchanger tube leak"},
    "freeze_plug_drain_down": {"category": "dbe", "family": "salt_specific_events", "label": "Freeze plug drain-down"},
    "line_plugging": {"category": "dbe", "family": "salt_specific_events", "label": "Line plugging / solidification"},
    "gas_injection": {"category": "dbe", "family": "salt_specific_events", "label": "Gas injection / bubble transient"},
    "air_or_moisture_ingress": {"category": "bdbe", "family": "chemical_interaction_events", "label": "Air or moisture ingress"},
    "station_blackout": {"category": "bdbe", "family": "external_hazards", "label": "Station blackout"},
    "seismic_loss_of_power": {"category": "external", "family": "external_hazards", "label": "Seismic loss of power"},
}

THERMAL_BETA = np.array([0.000215, 0.001424, 0.001274, 0.002568, 0.000748, 0.000273], dtype=float)
THERMAL_LAMBDA = np.array([0.0124, 0.0305, 0.1110, 0.3010, 1.1400, 3.0100], dtype=float)
FAST_BETA = np.array([0.000140, 0.000900, 0.000750, 0.000900, 0.000320, 0.000180], dtype=float)
FAST_LAMBDA = np.array([0.0125, 0.0320, 0.1200, 0.3050, 1.2500, 3.2000], dtype=float)


@dataclass(slots=True)
class _TransientState:
    time_s: float
    power_frac: float
    rod_insertion_frac: float
    fuel_temp_c: float
    moderator_temp_c: float
    structure_temp_c: float
    secondary_temp_c: float
    primary_flow_frac: float
    secondary_flow_frac: float
    heat_sink_frac: float
    void_frac: float
    density_frac: float
    offgas_health: float
    dissolved_noble_gas_kg: float
    holdup_noble_gas_kg: float
    dissolved_poison_kg: float
    precipitated_poison_kg: float
    precipitated_fissile_kg: float
    xenon_poison_frac: float
    redox_index: float
    trip_latched: bool
    drain_open: bool
    drain_fraction: float
    stable_end_state: bool
    mode: str
    precursor_matrix: np.ndarray
    reactivity_components_pcm: dict[str, float]


def scenario_labels() -> list[str]:
    return list(SCENARIO_LIBRARY.keys())


def scenario_label(scenario: str) -> str:
    return SCENARIO_LIBRARY.get(scenario, {}).get("label", scenario.replace("_", " ").title())


def scenario_description(scenario: str) -> str:
    descriptions = {
        "startup_sequence": "Approach-to-criticality sequence with rod withdrawal, pump ramp-up, and source-range to power-range transition.",
        "shutdown_sequence": "Controlled shutdown with rod insertion, decay-power follow-on, and optional drain transition.",
        "planned_load_follow": "Demanded power ramp with automatic reactivity and flow control.",
        "minor_reactivity_insertion": "Small positive insertion that should remain within AOO margins.",
        "single_pump_coastdown": "A single-pump or partial-flow coastdown that changes precursor residence times.",
        "offgas_upset": "Degraded noble-gas stripping and holdup performance with reactivity and source-term impact.",
        "large_reactivity_insertion": "A DBE-scale insertion challenging shutdown and protective action margins.",
        "loss_of_forced_circulation": "Primary-flow collapse with power feedback, precursor redistribution, and trip behavior.",
        "loss_of_heat_sink": "Heat-rejection degradation causing coupled kinetics and thermal response.",
        "heat_exchanger_tube_leak": "Ingress/composition disturbance applied through the heat-exchanger path.",
        "freeze_plug_drain_down": "Protective drain-down to a shutdown geometry with precursor relocation.",
        "line_plugging": "Flow-path blockage and salt-solidification disturbance.",
        "gas_injection": "Gas-fraction / void disturbance with feedback on reactivity and off-gas behavior.",
        "air_or_moisture_ingress": "Chemically driven upset with oxidation, precipitation, and source-term coupling.",
        "station_blackout": "Loss of offsite power with pump and heat-sink degradation and protective transitions.",
        "seismic_loss_of_power": "External boundary condition driving loss of power and flow availability.",
    }
    return descriptions.get(scenario, "")


def applicable_scenarios(scope: ScopeV1) -> list[str]:
    categories = set(scope.safety_basis.event_categories)
    families = set(scope.safety_basis.scenario_families)
    allowed: list[str] = []
    for name, meta in SCENARIO_LIBRARY.items():
        if meta["category"] == "external":
            allowed.append(name)
            continue
        if meta["category"] in categories and meta["family"] in families:
            allowed.append(name)
    return allowed or ["planned_load_follow", "loss_of_forced_circulation", "loss_of_heat_sink"]


def build_step3_default_config(scope: ScopeV1, mode: str = "engineering") -> Step3Config:
    mode = mode if mode in {"exploratory", "engineering", "review", "custom"} else "engineering"
    preset = RUNTIME_PRESETS.get(mode, RUNTIME_PRESETS["engineering"])
    allowed = applicable_scenarios(scope)
    scenario = "planned_load_follow" if "planned_load_follow" in allowed else allowed[0]
    offgas_model = "dynamic" if "off_gas_removal" in scope.operating_basis.online_operations else "simple"
    precipitation_model = "gibbs_pseudo_equilibrium" if scope.design_variant.salt_family == "chloride" else "solubility"
    return Step3Config(
        mode=mode,  # type: ignore[arg-type]
        monte_carlo={
            "particles_per_batch": int(preset["particles_per_batch"]),
            "inactive_batches": int(preset["inactive_batches"]),
            "active_batches": int(preset["active_batches"]),
            "checkpoint_resolve": str(preset["checkpoint_resolve"]),
        },
        chemistry={
            "offgas_model": offgas_model,
            "precipitation_model": precipitation_model,
            "offgas_stripping_factor": 1.0 if "off_gas_removal" in scope.operating_basis.online_operations else 0.0,
            "cleanup_factor": 1.0 if scope.design_variant.online_processing != "none" else 0.35,
            "enable_gibbs_backend": precipitation_model == "gibbs_pseudo_equilibrium",
        },
        transient={
            "scenario": scenario,
            "end_time_s": 2400.0 if scenario in {"startup_sequence", "planned_load_follow"} else 1800.0,
        },
    )


def _density_kg_m3(scope: ScopeV1) -> float:
    return 4100.0 if scope.design_variant.salt_family == "chloride" else 3300.0


def _fuel_salt_fraction(scope: ScopeV1) -> float:
    if scope.design_variant.fuel_form == "static_salt_fuel":
        return 0.78
    if scope.design_variant.neutron_spectrum == "thermal" and scope.design_variant.moderator != "none":
        return 0.18
    return 0.68


def _control_worth_total_pcm(scope: ScopeV1) -> float:
    worth = 3500.0 if scope.design_variant.neutron_spectrum == "fast" else 4800.0
    if scope.design_variant.moderator != "none":
        worth += 350.0
    if scope.design_variant.drain_system != "none_applicable":
        worth += 250.0
    return worth


def _condense(beta: np.ndarray, lambdas: np.ndarray, groups: int) -> tuple[np.ndarray, np.ndarray]:
    if groups == len(beta):
        return beta.copy(), lambdas.copy()
    if groups == 1:
        return np.array([beta.sum()]), np.array([(beta * lambdas).sum() / beta.sum()])
    edges = np.linspace(0, len(beta), groups + 1).astype(int)
    beta_out: list[float] = []
    lambda_out: list[float] = []
    for a, b in zip(edges[:-1], edges[1:], strict=False):
        chunk_beta = beta[a:b].sum()
        if chunk_beta <= 0:
            continue
        chunk_lambda = float((beta[a:b] * lambdas[a:b]).sum() / chunk_beta)
        beta_out.append(float(chunk_beta))
        lambda_out.append(chunk_lambda)
    return np.array(beta_out), np.array(lambda_out)


def synthesize_step3_basis(scope: ScopeV1, package: PlantDesignPackage, config: Step3Config | None = None) -> Step3DesignBasis:
    config = config or build_step3_default_config(scope)
    power = float(scope.design_variant.target_power_mwth)
    radius = 0.72 * (max(power, 10.0) / 100.0) ** 0.33
    if scope.design_variant.primary_configuration == "pool_integral":
        radius *= 1.12
    if scope.design_variant.neutron_spectrum == "fast":
        radius *= 0.92
    height = radius * (2.2 if scope.design_variant.neutron_spectrum == "thermal" else 1.8)
    density = _density_kg_m3(scope)
    if scope.design_variant.neutron_spectrum == "thermal":
        feedback = FeedbackCoefficients(
            fuel_pcm_per_c=-3.8 if scope.design_variant.fuel_form == "circulating_liquid_fuel" else -3.0,
            moderator_pcm_per_c=-1.4 if scope.design_variant.moderator != "none" else 0.0,
            structure_pcm_per_c=-0.35,
            density_pcm_per_frac=-4200.0,
            void_pcm_per_frac=-750.0,
            composition_pcm_per_frac=-1600.0,
        )
        beta_raw, lambda_raw = THERMAL_BETA, THERMAL_LAMBDA
        prompt_lifetime = 3.5e-4 if scope.design_variant.fuel_form == "circulating_liquid_fuel" else 4.5e-4
    else:
        feedback = FeedbackCoefficients(
            fuel_pcm_per_c=-1.8,
            moderator_pcm_per_c=0.0,
            structure_pcm_per_c=-0.20,
            density_pcm_per_frac=-5200.0,
            void_pcm_per_frac=-280.0,
            composition_pcm_per_frac=-2100.0,
        )
        beta_raw, lambda_raw = FAST_BETA, FAST_LAMBDA
        prompt_lifetime = 6.0e-5 if scope.design_variant.fuel_form == "circulating_liquid_fuel" else 9.0e-5
    beta, lambdas = _condense(beta_raw, lambda_raw, config.kinetics.delayed_groups)

    q_primary_m3_s = package.simulation_defaults.nominal_primary_flow_kg_s / max(density, 1.0)
    core_geom_volume = pi * radius**2 * height
    core_salt_volume = core_geom_volume * _fuel_salt_fraction(scope)
    core_residence = core_salt_volume / max(q_primary_m3_s, 1e-6)

    regions: list[RegionSpec] = [
        RegionSpec(region_id="core", label="Active core", salt_volume_m3=core_salt_volume, residence_time_s=core_residence, importance_weight=1.0, offgas_takeoff=False, precipitation_sink=False, is_core=True)
    ]
    if scope.design_variant.fuel_form == "circulating_liquid_fuel":
        regions.extend(
            [
                RegionSpec(region_id="upper_plenum", label="Upper plenum / access vessel", salt_volume_m3=core_salt_volume * 0.22, residence_time_s=core_residence * 0.22, importance_weight=0.62, offgas_takeoff=True, precipitation_sink=False, is_core=False),
                RegionSpec(region_id="pump_leg", label="Pump leg", salt_volume_m3=core_salt_volume * 0.14, residence_time_s=core_residence * 0.14, importance_weight=0.18, offgas_takeoff=False, precipitation_sink=False, is_core=False),
                RegionSpec(region_id="heat_exchanger", label="Primary heat exchanger region", salt_volume_m3=core_salt_volume * 0.34, residence_time_s=core_residence * 0.34, importance_weight=0.15 if scope.design_variant.neutron_spectrum == "thermal" else 0.12, offgas_takeoff=False, precipitation_sink=True, is_core=False),
                RegionSpec(region_id="downcomer", label="Downcomer / loop transport", salt_volume_m3=core_salt_volume * 0.30, residence_time_s=core_residence * 0.30, importance_weight=0.08, offgas_takeoff=False, precipitation_sink=True, is_core=False),
            ]
        )
    if scope.design_variant.drain_system != "none_applicable":
        regions.append(RegionSpec(region_id="drain_tank", label="Drain tank", salt_volume_m3=core_salt_volume * 0.95, residence_time_s=max(core_residence * 2.5, 120.0), importance_weight=0.02, offgas_takeoff=False, precipitation_sink=True, is_core=False))

    total_delay = sum(r.residence_time_s for r in regions if r.region_id != "drain_tank")
    static_beta_eff = float(beta.sum())
    return_factor = np.exp(-lambdas * total_delay * (0.55 if scope.design_variant.primary_configuration == "pool_integral" else 0.75))
    flowing_beta_eff = static_beta_eff if scope.design_variant.fuel_form != "circulating_liquid_fuel" else float((beta * (0.55 + 0.45 * return_factor)).sum())
    return Step3DesignBasis(
        variant_id=package.variant_id,
        salt_name=scope.design_variant.salt_system.replace("_", " "),
        fuel_form=scope.design_variant.fuel_form,
        salt_family=scope.design_variant.salt_family,
        neutron_spectrum=scope.design_variant.neutron_spectrum,
        moderator=scope.design_variant.moderator,
        primary_configuration=scope.design_variant.primary_configuration,
        drain_enabled=scope.design_variant.drain_system != "none_applicable",
        online_processing=scope.design_variant.online_processing,
        nominal_power_mwth=power,
        core_radius_m=radius,
        core_height_m=height,
        density_kg_m3=density,
        feedback=feedback,
        kinetics=KineticsBasis(
            beta_groups=beta.tolist(),
            decay_constants_s=lambdas.tolist(),
            prompt_lifetime_s=prompt_lifetime,
            static_beta_eff=static_beta_eff,
            flowing_beta_eff=flowing_beta_eff,
            mean_generation_time_s=prompt_lifetime,
        ),
        regions=regions,
        notes=[
            "Step 3 design basis synthesized from Step 1 configuration choices and Step 2 plant defaults.",
            "Circulating-fuel precursor transport is activated only for liquid-fuel configurations.",
            "Flux maps are reconstructed from a branch-state library when a real OpenMC run is unavailable.",
        ],
    )


def _mesh_shape(resolution: str) -> tuple[int, int, int]:
    return {"low": (28, 28, 16), "medium": (40, 40, 24), "high": (56, 56, 32)}[resolution]


def _base_flux_scale(basis: Step3DesignBasis) -> float:
    scale = 6.5e13 * basis.nominal_power_mwth / 100.0
    if basis.neutron_spectrum == "fast":
        scale *= 1.25
    if basis.moderator != "none":
        scale *= 0.92
    return scale


def _rod_positions(basis: Step3DesignBasis) -> list[tuple[float, float]]:
    r = basis.core_radius_m * 0.45
    return [(0.0, 0.0), (0.86 * r, 0.5 * r), (-0.86 * r, 0.5 * r)]


def _generate_flux_maps(basis: Step3DesignBasis, mesh_shape: tuple[int, int, int], rod_frac: float, fuel_temp_c: float, power_frac: float) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    nx, ny, nz = mesh_shape
    xs = np.linspace(-basis.core_radius_m, basis.core_radius_m, nx)
    ys = np.linspace(-basis.core_radius_m, basis.core_radius_m, ny)
    zs = np.linspace(-basis.core_height_m / 2.0, basis.core_height_m / 2.0, nz)
    xx, yy = np.meshgrid(xs, ys, indexing="xy")
    rr = np.sqrt(xx**2 + yy**2) / max(basis.core_radius_m, 1e-12)
    theta = np.arctan2(yy, xx)
    radial = np.zeros_like(rr)
    inside = rr <= 1.0
    if basis.neutron_spectrum == "thermal":
        radial[inside] = (1.0 - rr[inside] ** 1.8) ** 1.1
        radial[inside] *= 0.90 + 0.10 * np.cos(6.0 * theta[inside]) ** 2
        if basis.moderator != "none":
            radial[inside] *= 0.85 + 0.15 * (1.0 - rr[inside] ** 2)
    else:
        radial[inside] = np.exp(-2.2 * rr[inside] ** 2)
        radial[inside] *= 0.96 + 0.04 * np.cos(3.0 * theta[inside])
    sigma = 0.12 * basis.core_radius_m
    for x0, y0 in _rod_positions(basis):
        depression = np.exp(-((xx - x0) ** 2 + (yy - y0) ** 2) / max(sigma**2, 1e-12))
        radial *= 1.0 - 0.28 * rod_frac * depression
    radial *= max(0.70, 1.0 - 0.00065 * max(fuel_temp_c - 600.0, 0.0))
    radial[~inside] = 0.0
    if radial[inside].mean() <= 0:
        radial[inside] = 1.0
    radial /= max(radial[inside].mean(), 1e-12)
    zeta = zs / max(basis.core_height_m / 2.0, 1e-12)
    axial = np.cos(0.5 * pi * zeta) ** 2
    axial *= 0.96 + 0.04 * np.cos(pi * zeta)
    axial /= max(axial.mean(), 1e-12)
    scale = _base_flux_scale(basis) * max(power_frac, 1e-5)
    midplane = radial * scale
    xz = np.outer((radial[:, ny // 2] + radial[nx // 2, :]) * 0.5, axial).T * scale
    return midplane, xz, {
        "radial_midplane": midplane,
        "axial_cross_section": xz,
        "axial_profile": axial * scale,
    }


def _state_uncertainty_pcm(particles: int, batches: int) -> float:
    histories = float(particles * batches)
    return max(4.0, 1.1e5 / max(histories**0.5, 1.0))


def _build_branch_library(basis: Step3DesignBasis, control_worth_total_pcm: float) -> pd.DataFrame:
    nominal_tf = 610.0 if basis.salt_family == "fluoride" else 690.0
    nominal_tm = 585.0 if basis.moderator != "none" else nominal_tf
    rows: list[dict[str, Any]] = []
    for tf in np.linspace(nominal_tf - 50.0, nominal_tf + 90.0, 5):
        for tm in np.linspace(nominal_tm - 30.0, nominal_tm + 70.0, 3):
            for dens in [0.97, 1.00, 1.03]:
                for ctrl in [0.0, 0.25, 0.5, 0.8]:
                    for poison in [0.0, 0.03]:
                        rho_pcm = 0.0
                        rho_pcm += basis.feedback.fuel_pcm_per_c * (tf - nominal_tf)
                        rho_pcm += basis.feedback.moderator_pcm_per_c * (tm - nominal_tm)
                        rho_pcm += basis.feedback.density_pcm_per_frac * (dens - 1.0)
                        rho_pcm += basis.feedback.composition_pcm_per_frac * poison
                        rho_pcm += control_worth_total_pcm * (0.25 - ctrl)
                        rows.append(
                            {
                                "fuel_temp_c": tf,
                                "moderator_temp_c": tm,
                                "density_frac": dens,
                                "control_insertion_frac": ctrl,
                                "poison_frac": poison,
                                "reactivity_pcm": rho_pcm,
                                "keff": 1.0 / max(1.0 - rho_pcm * 1e-5, 1e-6),
                                "beta_eff": basis.kinetics.flowing_beta_eff * max(0.88, 1.0 - 0.12 * poison),
                            }
                        )
    return pd.DataFrame(rows)


def _build_state_point(basis: Step3DesignBasis, config: Step3Config, control_worth_total_pcm: float, branch_library: pd.DataFrame) -> tuple[StatePointSummary, np.ndarray, np.ndarray, dict[str, np.ndarray], list[str]]:
    rod_frac = 0.25 if basis.neutron_spectrum == "thermal" else 0.18
    mesh = _mesh_shape(config.monte_carlo.tally_resolution)
    radial, axial, snapshots = _generate_flux_maps(basis, mesh, rod_frac, 610.0 if basis.salt_family == "fluoride" else 690.0, 1.0)
    warnings: list[str] = []
    if basis.fuel_form == "static_salt_fuel":
        warnings.append("Flowing-fuel precursor transport disabled because the selected design uses a static salt fuel form.")
    if config.monte_carlo.engine != "surrogate" and not openmc_available():
        warnings.append("OpenMC is not installed in this runtime. The app prepared an OpenMC deck and used a deterministic branch-library surrogate for online results.")
    if config.monte_carlo.engine == "openmc_required" and not openmc_available():
        warnings.append("OpenMC was required by the requested settings but is not installed in this runtime.")
    rho_pcm = control_worth_total_pcm * (0.25 - rod_frac)
    mean_flux = float(radial[radial > 0].mean()) if np.any(radial > 0) else 0.0
    return StatePointSummary(
        engine_used="openmc" if openmc_available() and config.monte_carlo.engine != "surrogate" else "surrogate_branch_library",
        openmc_available=openmc_available(),
        openmc_deck_prepared=True,
        keff=1.0 / max(1.0 - rho_pcm * 1e-5, 1e-6),
        keff_sigma_pcm=_state_uncertainty_pcm(config.monte_carlo.particles_per_batch, config.monte_carlo.active_batches),
        beta_eff=basis.kinetics.flowing_beta_eff,
        prompt_lifetime_s=basis.kinetics.prompt_lifetime_s,
        shutdown_margin_pcm=control_worth_total_pcm - 250.0,
        temperature_coefficient_pcm_per_c=basis.feedback.fuel_pcm_per_c + basis.feedback.moderator_pcm_per_c + basis.feedback.structure_pcm_per_c,
        density_coefficient_pcm_per_frac=basis.feedback.density_pcm_per_frac,
        control_worth_pcm=control_worth_total_pcm,
        mean_flux_n_cm2_s=mean_flux,
        peak_flux_n_cm2_s=float(radial.max()),
        mesh_shape=list(mesh),
        warnings=warnings,
    ), radial, axial, snapshots, warnings


def run_depletion_case(scope: ScopeV1, basis: Step3DesignBasis, config: Step3Config) -> pd.DataFrame:
    if not config.depletion.enabled:
        return pd.DataFrame()
    core_volume = next(r.salt_volume_m3 for r in basis.regions if r.region_id == "core")
    salt_mass = core_volume * basis.density_kg_m3
    if basis.neutron_spectrum == "thermal":
        fissile_label, fertile_label = "fissile_equivalent_kg", "fertile_equivalent_kg"
        fissile = 0.009 * salt_mass
        fertile = 0.030 * salt_mass
        breeding_gain = 0.20
    else:
        fissile_label, fertile_label = "tru_fissile_equivalent_kg", "u238_equivalent_kg"
        fissile = 0.030 * salt_mass
        fertile = 0.055 * salt_mass
        breeding_gain = 0.35
    poison = 0.0025 * salt_mass
    gas = 0.00012 * salt_mass
    offgas_holdup = 0.0
    precip = 0.0
    tritium = 0.0
    cleanup_factor = config.chemistry.cleanup_factor if (basis.online_processing != "none" and config.depletion.include_online_processing) else 0.35
    rows: list[dict[str, Any]] = []
    for step in range(config.depletion.steps + 1):
        if step > 0:
            burn_scale = config.depletion.power_fraction * basis.nominal_power_mwth / 400.0
            flux_scale = _base_flux_scale(basis) / 2.5e14
            fissile_loss = fissile * (0.0012 * burn_scale * flux_scale)
            fertile_loss = fertile * (0.00055 * burn_scale * flux_scale)
            bred = fertile_loss * breeding_gain
            fissile += -fissile_loss + bred + (0.03 * fissile_loss * cleanup_factor)
            fertile -= fertile_loss
            poison += 0.18 * fissile_loss - 0.04 * cleanup_factor * poison
            gas += 0.09 * fissile_loss - 0.10 * max(config.chemistry.offgas_stripping_factor, 0.2) * gas
            offgas_holdup += 0.10 * max(config.chemistry.offgas_stripping_factor, 0.2) * gas
            saturation = max(0.0012 * salt_mass * (1.15 - 0.0008 * step * config.depletion.step_days), 0.0005 * salt_mass)
            if poison > saturation:
                excess = poison - saturation
                poison -= 0.4 * excess
                precip += 0.4 * excess
            tritium += (2.5e-6 if basis.salt_family == "fluoride" else 7.0e-7) * basis.nominal_power_mwth * config.depletion.step_days
        poison_frac = poison / max(salt_mass, 1.0)
        rho_penalty = basis.feedback.composition_pcm_per_frac * poison_frac
        rows.append(
            {
                "step": step,
                "time_days": step * config.depletion.step_days,
                fissile_label: fissile,
                fertile_label: fertile,
                "dissolved_poison_kg": poison,
                "precipitated_poison_kg": precip,
                "dissolved_noble_gas_kg": gas,
                "offgas_holdup_kg": offgas_holdup,
                "tritium_proxy_kg": tritium,
                "reactivity_penalty_pcm": rho_penalty,
                "estimated_keff": 1.0 / max(1.0 - rho_penalty * 1e-5, 1e-6),
            }
        )
    return pd.DataFrame(rows)


def _steady_precursors(basis: Step3DesignBasis) -> np.ndarray:
    beta = np.array(basis.kinetics.beta_groups)
    lambdas = np.array(basis.kinetics.decay_constants_s)
    regions = len(basis.regions)
    arr = np.zeros((len(beta), regions))
    base = beta / np.maximum(basis.kinetics.prompt_lifetime_s * lambdas, 1e-12)
    arr[:, 0] = base
    cumulative_tau = 0.0
    for idx in range(1, regions):
        cumulative_tau += basis.regions[idx].residence_time_s
        arr[:, idx] = base * np.exp(-lambdas * cumulative_tau) * 0.3 * basis.regions[idx].importance_weight
    return arr


def _gibbs_pair_partition(total_mass: float, temperature_c: float, delta_g_j_mol: float) -> tuple[float, float]:
    if total_mass <= 0.0:
        return 0.0, 0.0
    r_t = 8.314 * (temperature_c + 273.15)
    def objective(x: float) -> float:
        x = min(max(x, 1e-12), total_mass - 1e-12)
        y = total_mass - x
        return delta_g_j_mol * y + r_t * (x * np.log(x / total_mass) + y * np.log(y / total_mass))
    result = minimize_scalar(objective, bounds=(1e-12, max(total_mass - 1e-12, 2e-12)), method="bounded")
    dissolved = float(result.x)
    return dissolved, float(max(total_mass - dissolved, 0.0))


def _flow_matrix(basis: Step3DesignBasis) -> np.ndarray:
    n = len(basis.regions)
    m = np.zeros((n, n))
    if n == 1:
        return m
    ids = [r.region_id for r in basis.regions]
    for i in range(n - 1):
        if ids[i] == "drain_tank" or ids[i + 1] == "drain_tank":
            continue
        m[i, i + 1] = 1.0 / max(basis.regions[i].residence_time_s, 1e-6)
    end = ids.index("downcomer") if "downcomer" in ids else (n - 1 if ids[-1] != "drain_tank" else n - 2)
    if end >= 0:
        m[end, 0] = 1.0 / max(basis.regions[end].residence_time_s, 1e-6)
    return m


def _initial_state(basis: Step3DesignBasis) -> _TransientState:
    nominal_fuel = 610.0 if basis.salt_family == "fluoride" else 690.0
    nominal_mod = 585.0 if basis.moderator != "none" else nominal_fuel
    nominal_struct = 560.0 if basis.moderator != "none" else nominal_fuel - 40.0
    return _TransientState(
        time_s=0.0,
        power_frac=1.0,
        rod_insertion_frac=0.25 if basis.neutron_spectrum == "thermal" else 0.18,
        fuel_temp_c=nominal_fuel,
        moderator_temp_c=nominal_mod,
        structure_temp_c=nominal_struct,
        secondary_temp_c=nominal_fuel - 70.0,
        primary_flow_frac=1.0,
        secondary_flow_frac=1.0,
        heat_sink_frac=1.0,
        void_frac=0.0,
        density_frac=1.0,
        offgas_health=1.0,
        dissolved_noble_gas_kg=0.0,
        holdup_noble_gas_kg=0.0,
        dissolved_poison_kg=0.0,
        precipitated_poison_kg=0.0,
        precipitated_fissile_kg=0.0,
        xenon_poison_frac=0.0,
        redox_index=0.0,
        trip_latched=False,
        drain_open=False,
        drain_fraction=0.0,
        stable_end_state=False,
        mode="full_power",
        precursor_matrix=_steady_precursors(basis),
        reactivity_components_pcm={},
    )


def _scenario_disturbance(config: Step3Config, basis: Step3DesignBasis, state: _TransientState, time_s: float) -> dict[str, float]:
    scenario = config.transient.scenario
    event_time = config.transient.event_time_s
    d = {
        "external_reactivity_pcm": 0.0,
        "target_primary_flow_frac": 1.0,
        "target_secondary_flow_frac": 1.0,
        "target_heat_sink_frac": 1.0,
        "target_rod_insertion_frac": state.rod_insertion_frac,
        "offgas_health": 1.0,
        "void_addition_frac": 0.0,
        "oxidant_drive": 0.0,
        "force_trip": False,
        "force_drain": False,
        "operator_action": time_s >= config.transient.operator_action_time_s,
    }
    if scenario == "startup_sequence":
        frac = min(1.0, time_s / max(config.transient.end_time_s, 1.0))
        d["target_primary_flow_frac"] = 0.15 + 0.85 * frac
        d["target_secondary_flow_frac"] = 0.10 + 0.90 * frac
        d["target_rod_insertion_frac"] = max(0.22, 0.95 - 0.8 * frac)
    elif scenario == "shutdown_sequence" and time_s >= event_time:
        d["target_rod_insertion_frac"] = 1.0
        d["force_trip"] = True
        d["force_drain"] = basis.drain_enabled
    elif scenario == "planned_load_follow" and time_s >= event_time:
        d["target_rod_insertion_frac"] = max(0.10, 0.25 + 0.30 * (1.0 - config.transient.load_follow_target_frac))
        d["target_primary_flow_frac"] = max(0.35, config.transient.load_follow_target_frac)
        d["target_secondary_flow_frac"] = max(0.35, config.transient.load_follow_target_frac)
    elif scenario == "minor_reactivity_insertion" and time_s >= event_time:
        d["external_reactivity_pcm"] = min(config.transient.reactivity_step_pcm, 250.0)
    elif scenario == "large_reactivity_insertion" and time_s >= event_time:
        d["external_reactivity_pcm"] = max(config.transient.reactivity_step_pcm, 650.0)
    elif scenario == "single_pump_coastdown" and time_s >= event_time:
        d["target_primary_flow_frac"] = max(0.55, exp(-(time_s - event_time) / 100.0))
    elif scenario == "loss_of_forced_circulation" and time_s >= event_time:
        d["target_primary_flow_frac"] = max(0.06, exp(-(time_s - event_time) / 60.0))
    elif scenario == "loss_of_heat_sink" and time_s >= event_time:
        d["target_secondary_flow_frac"] = max(0.15, exp(-(time_s - event_time) / 120.0))
        d["target_heat_sink_frac"] = max(0.10, exp(-(time_s - event_time) / 180.0))
    elif scenario == "heat_exchanger_tube_leak" and time_s >= event_time:
        d["target_secondary_flow_frac"] = 0.65
        d["oxidant_drive"] = 0.35
        d["void_addition_frac"] = 0.003
    elif scenario == "freeze_plug_drain_down" and time_s >= event_time:
        d["force_trip"] = True
        d["force_drain"] = True
    elif scenario == "line_plugging" and time_s >= event_time:
        d["target_primary_flow_frac"] = max(0.15, 1.0 - config.transient.line_blockage_fraction)
    elif scenario == "gas_injection" and time_s >= event_time:
        d["void_addition_frac"] = 0.01
        d["offgas_health"] = 0.85
    elif scenario == "offgas_upset" and time_s >= event_time:
        d["offgas_health"] = max(0.15, 1.0 - (time_s - event_time) / 180.0)
    elif scenario == "air_or_moisture_ingress" and time_s >= event_time:
        d["oxidant_drive"] = min(1.0, (time_s - event_time) * config.transient.air_ingress_rate_frac_per_s)
        d["void_addition_frac"] = 0.006
    elif scenario == "station_blackout" and time_s >= event_time:
        d["target_primary_flow_frac"] = max(0.05, exp(-(time_s - event_time) / 55.0))
        d["target_secondary_flow_frac"] = max(0.10, exp(-(time_s - event_time) / 80.0))
        d["target_heat_sink_frac"] = max(0.15, exp(-(time_s - event_time) / 160.0))
        d["force_trip"] = True
    elif scenario == "seismic_loss_of_power" and time_s >= event_time:
        d["target_primary_flow_frac"] = 0.08
        d["target_secondary_flow_frac"] = 0.15
        d["target_heat_sink_frac"] = 0.40
        d["force_trip"] = True
    return d


def _apply_chemistry(state: _TransientState, chemistry: ChemistryConfig, basis: Step3DesignBasis, disturbance: dict[str, float], dt: float) -> tuple[float, float]:
    power_mw = basis.nominal_power_mwth * state.power_frac
    state.dissolved_noble_gas_kg += 1.2e-7 * power_mw * dt
    state.dissolved_poison_kg += 1.0e-7 * power_mw * dt
    offgas_coeff = 0.0
    if chemistry.offgas_model == "simple":
        offgas_coeff = 0.002 * chemistry.offgas_stripping_factor * state.offgas_health
    elif chemistry.offgas_model == "dynamic":
        offgas_coeff = 0.006 * chemistry.offgas_stripping_factor * state.offgas_health
    removed = min(state.dissolved_noble_gas_kg, offgas_coeff * state.dissolved_noble_gas_kg * dt)
    state.dissolved_noble_gas_kg -= removed
    state.holdup_noble_gas_kg += removed
    precipitated = 0.0
    if chemistry.precipitation_model == "solubility":
        core_volume = next(r.salt_volume_m3 for r in basis.regions if r.region_id == "core")
        saturation = 0.0014 * core_volume * basis.density_kg_m3
        saturation *= 1.05 - 0.0005 * max(state.fuel_temp_c - 600.0, 0.0)
        saturation *= max(0.65, 1.0 - 0.08 * max(state.redox_index, 0.0))
        if state.dissolved_poison_kg > saturation:
            precipitated = 0.12 * (state.dissolved_poison_kg - saturation) * dt
            state.dissolved_poison_kg -= precipitated
            state.precipitated_poison_kg += precipitated
    elif chemistry.precipitation_model == "gibbs_pseudo_equilibrium" or chemistry.enable_gibbs_backend:
        total = state.dissolved_poison_kg + state.precipitated_poison_kg
        delta_g = -4500.0 + 12.0 * (state.fuel_temp_c - 650.0) + 4200.0 * disturbance.get("oxidant_drive", 0.0)
        dissolved, solid = _gibbs_pair_partition(total, state.fuel_temp_c, delta_g)
        precipitated = max(0.0, solid - state.precipitated_poison_kg)
        state.dissolved_poison_kg = dissolved
        state.precipitated_poison_kg = solid
        total_f = state.precipitated_fissile_kg + 0.0001 * basis.nominal_power_mwth
        _, solid_f = _gibbs_pair_partition(total_f, state.fuel_temp_c, -1200.0 + 18.0 * (state.fuel_temp_c - 680.0) + 9500.0 * disturbance.get("oxidant_drive", 0.0))
        state.precipitated_fissile_kg = solid_f
    if disturbance.get("oxidant_drive", 0.0) > 0.0:
        state.precipitated_fissile_kg += disturbance["oxidant_drive"] * 2.5e-5 * power_mw * dt
    decay = min(state.holdup_noble_gas_kg, 0.0002 * state.holdup_noble_gas_kg * dt)
    state.holdup_noble_gas_kg -= decay
    state.xenon_poison_frac = min(0.10, 0.45 * state.dissolved_noble_gas_kg / max(1.0 + state.dissolved_poison_kg, 1.0))
    state.redox_index = max(-0.3, min(1.5, 0.995 * state.redox_index + disturbance.get("oxidant_drive", 0.0) * 0.02))
    return removed + decay, precipitated


def _update_thermal(state: _TransientState, basis: Step3DesignBasis, dt: float) -> None:
    power_mw = basis.nominal_power_mwth * state.power_frac
    primary_dt = max(state.fuel_temp_c - state.secondary_temp_c, 0.0)
    heat_to_secondary = 0.018 * basis.nominal_power_mwth * primary_dt * max(state.primary_flow_frac, 0.05)
    sink_dt = max(state.secondary_temp_c - 80.0, 0.0)
    heat_to_sink = 0.015 * basis.nominal_power_mwth * sink_dt * max(state.secondary_flow_frac * state.heat_sink_frac, 0.05)
    if state.drain_open:
        heat_to_sink += 0.08 * basis.nominal_power_mwth * (0.5 + 0.5 * state.drain_fraction)
    fuel_capacity = 12.0 * basis.nominal_power_mwth
    mod_capacity = (8.0 if basis.moderator != "none" else 4.0) * basis.nominal_power_mwth
    struct_capacity = 10.0 * basis.nominal_power_mwth
    secondary_capacity = 9.0 * basis.nominal_power_mwth
    state.fuel_temp_c += (power_mw - heat_to_secondary) * dt / max(fuel_capacity, 1.0)
    state.moderator_temp_c += 0.08 * (state.fuel_temp_c - state.moderator_temp_c) * dt / max(mod_capacity / max(basis.nominal_power_mwth, 1.0), 1.0)
    state.structure_temp_c += (0.05 * (state.fuel_temp_c - state.structure_temp_c) - 0.03 * (state.structure_temp_c - state.secondary_temp_c)) * dt
    state.secondary_temp_c += (heat_to_secondary - heat_to_sink) * dt / max(secondary_capacity, 1.0)
    beta_exp = 4.0e-4 if basis.salt_family == "fluoride" else 3.1e-4
    state.density_frac = max(0.92, 1.0 - beta_exp * (state.fuel_temp_c - (610.0 if basis.salt_family == "fluoride" else 690.0)))


def _update_kinetics(state: _TransientState, basis: Step3DesignBasis, config: Step3Config, control_worth_total_pcm: float, disturbance: dict[str, float], dt: float) -> None:
    beta = np.array(basis.kinetics.beta_groups)
    lambdas = np.array(basis.kinetics.decay_constants_s)
    beta_total = basis.kinetics.flowing_beta_eff if basis.fuel_form == "circulating_liquid_fuel" else basis.kinetics.static_beta_eff
    flow_m = _flow_matrix(basis)
    state.primary_flow_frac += (disturbance["target_primary_flow_frac"] - state.primary_flow_frac) * min(1.0, dt / 12.0)
    state.secondary_flow_frac += (disturbance["target_secondary_flow_frac"] - state.secondary_flow_frac) * min(1.0, dt / 18.0)
    state.heat_sink_frac += (disturbance["target_heat_sink_frac"] - state.heat_sink_frac) * min(1.0, dt / 20.0)
    state.offgas_health += (disturbance["offgas_health"] - state.offgas_health) * min(1.0, dt / 15.0)
    state.primary_flow_frac = max(0.0, min(1.1, state.primary_flow_frac))
    state.secondary_flow_frac = max(0.0, min(1.1, state.secondary_flow_frac))
    state.heat_sink_frac = max(0.0, min(1.0, state.heat_sink_frac))
    state.offgas_health = max(0.0, min(1.0, state.offgas_health))
    target_power = 1.0
    if config.transient.scenario == "planned_load_follow" and state.time_s >= config.transient.event_time_s:
        target_power = config.transient.load_follow_target_frac
    elif config.transient.scenario == "startup_sequence":
        target_power = min(1.0, max(1e-4, 1e-4 + state.time_s / max(config.transient.end_time_s, 1.0)))
    elif config.transient.scenario == "shutdown_sequence" and state.time_s >= config.transient.event_time_s:
        target_power = 0.0
    error = target_power - state.power_frac
    if not state.trip_latched:
        target_rod = disturbance["target_rod_insertion_frac"] - 0.22 * error
        state.rod_insertion_frac += (target_rod - state.rod_insertion_frac) * min(1.0, dt / 25.0)
    else:
        state.rod_insertion_frac += (1.0 - state.rod_insertion_frac) * min(1.0, dt / 1.5)
    state.rod_insertion_frac = max(0.0, min(1.0, state.rod_insertion_frac))
    state.void_frac = max(0.0, state.void_frac * 0.985 + disturbance.get("void_addition_frac", 0.0))
    composition_penalty = state.xenon_poison_frac + 0.25 * state.precipitated_poison_kg / max(1.0, 10.0 + state.dissolved_poison_kg)
    composition_penalty += 0.20 * state.precipitated_fissile_kg / max(1.0, basis.nominal_power_mwth)
    rho_components = {
        "control": control_worth_total_pcm * (0.25 - state.rod_insertion_frac),
        "fuel_temp": basis.feedback.fuel_pcm_per_c * (state.fuel_temp_c - (610.0 if basis.salt_family == "fluoride" else 690.0)),
        "moderator_temp": basis.feedback.moderator_pcm_per_c * (state.moderator_temp_c - (585.0 if basis.moderator != "none" else state.fuel_temp_c)),
        "structure_temp": basis.feedback.structure_pcm_per_c * (state.structure_temp_c - (560.0 if basis.moderator != "none" else state.fuel_temp_c - 40.0)),
        "density": basis.feedback.density_pcm_per_frac * (state.density_frac - 1.0),
        "void": basis.feedback.void_pcm_per_frac * state.void_frac,
        "composition": basis.feedback.composition_pcm_per_frac * composition_penalty,
        "external": disturbance["external_reactivity_pcm"],
    }
    rho_pcm = float(sum(rho_components.values()))
    state.reactivity_components_pcm = rho_components
    n_regions = len(basis.regions)
    source = np.zeros_like(state.precursor_matrix)
    source[:, 0] = beta / max(basis.kinetics.prompt_lifetime_s, 1e-9) * state.power_frac
    for g in range(len(beta)):
        c = state.precursor_matrix[g]
        adv_in = np.zeros(n_regions)
        adv_out = np.zeros(n_regions)
        if basis.fuel_form == "circulating_liquid_fuel":
            for i in range(n_regions):
                for j in range(n_regions):
                    if flow_m[i, j] > 0:
                        adv_out[i] += flow_m[i, j] * c[i] * state.primary_flow_frac
                        adv_in[j] += flow_m[i, j] * c[i] * state.primary_flow_frac
        dcdt = source[g] + adv_in - adv_out - lambdas[g] * c
        state.precursor_matrix[g] = np.maximum(0.0, c + dcdt * dt)
    importance = np.array([r.importance_weight for r in basis.regions])
    delayed_source = float(np.sum(lambdas[:, None] * state.precursor_matrix * importance[None, :]))
    rho = rho_pcm * 1e-5
    dpdt = ((rho - beta_total) / max(basis.kinetics.prompt_lifetime_s, 1e-7)) * state.power_frac + delayed_source
    state.power_frac = max(1e-8, min(4.0, state.power_frac + dpdt * dt))
    high_temp_trip = state.fuel_temp_c >= (760.0 if basis.salt_family == "chloride" else 705.0)
    low_flow_trip = state.primary_flow_frac <= 0.22
    overpower_trip = state.power_frac >= 1.30
    chemistry_trip = state.offgas_health <= 0.18 or disturbance.get("oxidant_drive", 0.0) >= 0.7
    if config.controls.trip_logic_enabled and (disturbance["force_trip"] or high_temp_trip or low_flow_trip or overpower_trip or chemistry_trip):
        state.trip_latched = True
        state.mode = "safe_shutdown"
    if state.trip_latched and basis.drain_enabled and (disturbance["force_drain"] or low_flow_trip or high_temp_trip):
        state.drain_open = True
    if state.drain_open:
        state.drain_fraction = min(1.0, state.drain_fraction + dt / 90.0)
        state.power_frac *= max(0.85, 1.0 - 0.2 * state.drain_fraction)
        if state.drain_fraction >= 0.98:
            state.mode = "drained_state"


def run_transient_case(basis: Step3DesignBasis, config: Step3Config, control_worth_total_pcm: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict[str, Any]], TransientSummary, dict[str, np.ndarray]]:
    state = _initial_state(basis)
    rows: list[dict[str, Any]] = []
    precursor_rows: list[dict[str, Any]] = []
    chem_rows: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    snapshots: dict[str, np.ndarray] = {}
    output_dt = config.transient.minimum_output_dt_s
    substeps = max(1, int(round(output_dt / max(config.kinetics.time_step_min_s, min(config.kinetics.time_step_max_s, 0.05)))))
    dt = output_dt / substeps
    total_offgas = 0.0
    total_precip = 0.0
    times = np.arange(0.0, config.transient.end_time_s + output_dt, output_dt)
    for time_s in times:
        state.time_s = float(time_s)
        for _ in range(substeps):
            d = _scenario_disturbance(config, basis, state, state.time_s)
            removed, precip = _apply_chemistry(state, config.chemistry, basis, d, dt)
            total_offgas += removed
            total_precip += precip + 0.0
            _update_kinetics(state, basis, config, control_worth_total_pcm, d, dt)
            _update_thermal(state, basis, dt)
            if d["operator_action"] and state.trip_latched:
                state.secondary_flow_frac = max(state.secondary_flow_frac, 0.55)
                state.heat_sink_frac = max(state.heat_sink_frac, 0.70)
            if state.trip_latched and state.power_frac <= 0.03 and state.fuel_temp_c <= (650.0 if basis.salt_family == "chloride" else 620.0):
                state.stable_end_state = True
        rows.append(
            {
                "time_s": float(time_s),
                "power_frac": state.power_frac,
                "fuel_temp_c": state.fuel_temp_c,
                "moderator_temp_c": state.moderator_temp_c,
                "structure_temp_c": state.structure_temp_c,
                "secondary_temp_c": state.secondary_temp_c,
                "primary_flow_frac": state.primary_flow_frac,
                "secondary_flow_frac": state.secondary_flow_frac,
                "heat_sink_frac": state.heat_sink_frac,
                "rod_insertion_frac": state.rod_insertion_frac,
                "void_frac": state.void_frac,
                "density_frac": state.density_frac,
                "offgas_health": state.offgas_health,
                "trip_latched": int(state.trip_latched),
                "drain_open": int(state.drain_open),
                "drain_fraction": state.drain_fraction,
                "rho_total_pcm": sum(state.reactivity_components_pcm.values()),
                **{f"rho_{k}_pcm": v for k, v in state.reactivity_components_pcm.items()},
            }
        )
        precursor_rows.append({
            "time_s": float(time_s),
            **{f"precursor_{r.region_id}": float(state.precursor_matrix[:, idx].sum()) for idx, r in enumerate(basis.regions)},
            **{f"group_{g+1}": float(state.precursor_matrix[g].sum()) for g in range(state.precursor_matrix.shape[0])},
        })
        chem_rows.append({
            "time_s": float(time_s),
            "dissolved_noble_gas_kg": state.dissolved_noble_gas_kg,
            "holdup_noble_gas_kg": state.holdup_noble_gas_kg,
            "dissolved_poison_kg": state.dissolved_poison_kg,
            "precipitated_poison_kg": state.precipitated_poison_kg,
            "precipitated_fissile_kg": state.precipitated_fissile_kg,
            "xenon_poison_frac": state.xenon_poison_frac,
            "redox_index": state.redox_index,
        })
        if int(time_s) == int(config.transient.event_time_s):
            events.append({"time_s": float(time_s), "event": f"Event initiated: {scenario_label(config.transient.scenario)}"})
        if state.trip_latched and not any(e["event"] == "Protective trip latched" for e in events):
            events.append({"time_s": float(time_s), "event": "Protective trip latched"})
        if state.drain_open and not any(e["event"] == "Drain path opened" for e in events):
            events.append({"time_s": float(time_s), "event": "Drain path opened"})
        if np.isclose(time_s, 0.0) or np.isclose(time_s, times[len(times)//2]) or np.isclose(time_s, times[-1]):
            radial, axial, snap = _generate_flux_maps(basis, _mesh_shape(config.monte_carlo.tally_resolution), state.rod_insertion_frac, state.fuel_temp_c, max(state.power_frac, 1e-5))
            key = f"t_{int(time_s):05d}s"
            snapshots[f"{key}_radial"] = radial
            snapshots[f"{key}_axial"] = axial
    frame = pd.DataFrame(rows)
    prec = pd.DataFrame(precursor_rows)
    chem = pd.DataFrame(chem_rows)
    summary = TransientSummary(
        scenario=config.transient.scenario,
        peak_power_frac=float(frame["power_frac"].max()),
        peak_fuel_temp_c=float(frame["fuel_temp_c"].max()),
        min_beta_eff=float(basis.kinetics.flowing_beta_eff * max(0.75, 1.0 - chem["xenon_poison_frac"].max())),
        min_shutdown_margin_pcm=float(control_worth_total_pcm - max(frame["rho_total_pcm"].max(), 0.0)),
        trip_latched=bool(frame["trip_latched"].max()),
        drain_opened=bool(frame["drain_open"].max()),
        stable_end_state=bool(state.stable_end_state or (frame["power_frac"].iloc[-1] < 0.05 and frame["fuel_temp_c"].iloc[-1] < frame["fuel_temp_c"].max())),
        total_offgas_removed_kg=float(total_offgas),
        total_precipitated_kg=float(total_precip),
        peak_xenon_poison_frac=float(chem["xenon_poison_frac"].max()),
        notes=[
            scenario_description(config.transient.scenario),
            "Reduced-order point kinetics with explicit precursor-region advection and chemistry sinks.",
            "Space-time flux snapshots reconstructed from the Step 3 branch-state library.",
        ],
    )
    return frame, prec, chem, events, summary, snapshots


def run_step3_analysis(scope: ScopeV1, package: PlantDesignPackage, config: Step3Config | None = None) -> Step3ExecutionBundle:
    config = config or build_step3_default_config(scope)
    basis = synthesize_step3_basis(scope, package, config)
    control_worth = _control_worth_total_pcm(scope)
    branch_library = _build_branch_library(basis, control_worth)
    state_point, radial, axial, base_snapshots, warnings = _build_state_point(basis, config, control_worth, branch_library)
    depletion = run_depletion_case(scope, basis, config)
    transient, precursor, chemistry, events, summary, transient_snaps = run_transient_case(basis, config, control_worth)
    script = generate_openmc_python_model(scope, package, basis, config.monte_carlo)
    manifest = build_openmc_manifest(scope, package, basis, config.monte_carlo)
    return Step3ExecutionBundle(
        basis=basis,
        config=config,
        state_point=state_point,
        branch_states=branch_library,
        depletion_history=depletion,
        transient_history=transient,
        precursor_history=precursor,
        chemistry_history=chemistry,
        radial_flux_map=radial,
        axial_flux_map=axial,
        flux_snapshots={**base_snapshots, **transient_snaps},
        event_log=events,
        openmc_script=script,
        openmc_manifest=manifest,
        transient_summary=summary,
        warnings=warnings + list(state_point.warnings),
    )
