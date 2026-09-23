"""Analytical and conservation checks for the refined physics models."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from msr_em.step3_engine import (
    THERMAL_BETA,
    THERMAL_LAMBDA,
    _advection_operator,
    _condense,
    _precursor_equilibrium,
    build_step3_default_config,
    refine_precursor_regions,
    run_step3_analysis,
)
from msr_em.step3_models import KineticsConfig, RegionSpec
from msr_em.step4_engine import (
    G_M_S2,
    _natural_circulation_flow,
    _regime,
    _updated_surface_ua,
    build_step4_default_config,
    run_step4_analysis,
    synthesize_step4_basis,
)
from msr_em.step4_models import HeatTransferSurface, HydraulicLoopSpec, SaltPropertyState


def plug_flow_case():
    return [
        RegionSpec(region_id="core", label="Core", salt_volume_m3=1.0, residence_time_s=1.8, importance_weight=1.0, is_core=True),
        RegionSpec(region_id="loop", label="External loop", salt_volume_m3=1.0, residence_time_s=1.8, importance_weight=0.0),
    ]


@pytest.mark.parametrize("groups", [1, 2, 3, 6])
def test_group_condensation_preserves_yield_and_equilibrium_inventory(groups):
    beta, decay = _condense(THERMAL_BETA, THERMAL_LAMBDA, groups)
    assert beta.sum() == pytest.approx(THERMAL_BETA.sum(), rel=1e-14)
    assert np.sum(beta / decay) == pytest.approx(np.sum(THERMAL_BETA / THERMAL_LAMBDA), rel=1e-14)
    assert len(beta) == groups


def test_unsupported_eight_group_request_is_rejected():
    with pytest.raises(ValueError):
        KineticsConfig(delayed_groups=8)


def test_precursor_mesh_preserves_volume_transit_time_and_inventory():
    physical = plug_flow_case()
    cells = refine_precursor_regions(physical, 8)
    for region in physical:
        group = [c for c in cells if c.parent_region_id == region.region_id]
        assert sum(c.salt_volume_m3 for c in group) == pytest.approx(region.salt_volume_m3)
        assert sum(c.residence_time_s for c in group) == pytest.approx(region.residence_time_s)
    operator = _advection_operator(cells)
    np.testing.assert_allclose(operator.sum(axis=0), 0.0, atol=1e-14)
    inventory, _ = _precursor_equilibrium(cells, THERMAL_BETA, THERMAL_LAMBDA, 3.5e-4)
    np.testing.assert_allclose(inventory.sum(axis=1), THERMAL_BETA / (THERMAL_LAMBDA * 3.5e-4), rtol=1e-12)
    assert inventory.min() >= 0.0


def test_precursor_retention_converges_to_analytical_plug_flow():
    decay, core, external = THERMAL_LAMBDA, 1.8, 1.8
    reference = 1 - (-np.expm1(-decay * core)) / (decay * core) * (-np.expm1(-decay * external)) / (-np.expm1(-decay * (core + external)))
    errors = []
    for count in (1, 2, 4, 8, 16):
        cells = refine_precursor_regions(plug_flow_case(), count)
        inventory, _ = _precursor_equilibrium(cells, THERMAL_BETA, decay, 3.5e-4)
        core_indices = [i for i, c in enumerate(cells) if c.is_core]
        retention = 3.5e-4 * decay * inventory[:, core_indices].sum(axis=1) / THERMAL_BETA
        errors.append(float(np.max(np.abs(retention - reference))))
    assert all(b < a for a, b in pairwise(errors))
    assert errors[-1] < errors[0] / 8
    assert errors[-1] < 0.014


def test_refined_equilibrium_is_the_initial_transient_state(default_scope, default_package):
    config = build_step3_default_config(default_scope)
    config.transient.end_time_s = 3.3
    config.transient.event_time_s = 1.15
    config.transient.minimum_output_dt_s = 1.0
    config.transient.load_follow_target_frac = 1.0
    result = run_step3_analysis(default_scope, default_package, config)
    history = result.transient_history
    assert history.time_s.tolist() == [0.0, 1.0, 2.0, 3.0, 3.3]
    assert history.power_frac.iloc[0] == 1.0
    assert len(result.basis.precursor_cells) > len(result.basis.regions)
    initial = result.precursor_history.iloc[0]
    assert initial.precursor_core > 0
    assert initial.precursor_drain_tank == 0
    from msr_em.step3_engine import _initial_state, _scenario_disturbance, _update_kinetics

    state = _initial_state(result.basis)
    for _ in range(20):
        _update_kinetics(state, result.basis, config, 5400.0, _scenario_disturbance(config, result.basis, state, 0.0), 0.05)
    assert state.power_frac == pytest.approx(1.0, abs=1e-12)


@pytest.fixture
def hydraulic_case():
    loop = HydraulicLoopSpec(
        loop_id="test",
        label="Test loop",
        fluid="test",
        length_m=10.0,
        hydraulic_diameter_m=0.05,
        flow_area_m2=np.pi * 0.05**2 / 4,
        elevation_change_m=2.0,
        roughness_mm=0.01,
        nominal_flow_kg_s=1.0,
        nominal_delta_t_c=1.0,
        nominal_pressure_drop_bar=0.0,
        local_loss_coefficient=0.0,
    )
    props = SaltPropertyState(
        reference_temp_c=600.0,
        density_kg_m3=2000.0,
        cp_j_kg_k=2000.0,
        viscosity_pa_s=0.01,
        conductivity_w_m_k=1.0,
        prandtl=20.0,
        thermal_expansion_1_k=3e-4,
    )
    return loop, props


def test_laminar_natural_circulation_matches_poiseuille_solution(hydraulic_case):
    loop, props = hydraulic_case
    dt = 0.01
    expected_velocity = (
        props.density_kg_m3
        * G_M_S2
        * props.thermal_expansion_1_k
        * dt
        * loop.elevation_change_m
        * loop.hydraulic_diameter_m**2
        / (32 * props.viscosity_pa_s * loop.length_m)
    )
    solved = _natural_circulation_flow(loop, props, dt, 1.0)
    assert solved == pytest.approx(expected_velocity * props.density_kg_m3 * loop.flow_area_m2, rel=1e-10)


@pytest.mark.parametrize("delta_t", [0.01, 1.0, 10.0, 100.0])
def test_natural_circulation_closes_total_pressure_balance(hydraulic_case, delta_t):
    loop, props = hydraulic_case
    loop.local_loss_coefficient = 4.0
    flow = _natural_circulation_flow(loop, props, delta_t, 1.7)
    state = _regime(loop, props, flow, delta_t, 1.7)
    assert state["pressure_drop_bar"] == pytest.approx(state["buoyancy_head_bar"], rel=2e-9, abs=1e-12)
    assert state["pressure_drop_bar"] == pytest.approx(state["distributed_pressure_drop_bar"] + state["local_pressure_drop_bar"])
    assert _natural_circulation_flow(loop.model_copy(update={"elevation_change_m": 0.0}), props, delta_t, 1.0) == 0.0


def test_dynamic_surface_respects_wall_resistance_and_each_film():
    surface = HeatTransferSurface(
        area_m2=20.0,
        area_source="test",
        wall_thickness_m=0.01,
        wall_conductivity_w_m_k=10.0,
        hot_side_h_w_m2_k=1000.0,
        cold_side_h_w_m2_k=500.0,
    )
    assert _updated_surface_ua(surface, 1.0, 1.0) == pytest.approx(20.0 / (0.001 + 0.001 + 0.002) / 1e6)
    assert _updated_surface_ua(surface, 0.5, 1.0) == pytest.approx(20.0 / (0.002 + 0.001 + 0.002) / 1e6)
    assert _updated_surface_ua(surface, 1.0, 0.5) == pytest.approx(20.0 / (0.001 + 0.001 + 0.004) / 1e6)
    assert _updated_surface_ua(surface, 1e9, 1e9) <= 20.0 * 10.0 / 0.01 / 1e6


def test_thermal_transient_records_dynamic_conductance_and_hydraulic_controls(default_scope, default_package):
    config = build_step4_default_config(default_scope)
    config.thermal.end_time_s = 40.0
    config.thermal.event_time_s = 10.0
    config.thermal.scenario = "loss_of_forced_circulation"
    config.hydraulics.roughness_multiplier = 2.0
    config.hydraulics.friction_multiplier = 1.5
    basis = synthesize_step4_basis(default_scope, default_package)
    result = run_step4_analysis(default_scope, default_package, config, _basis=basis)
    assert result.basis.primary_loop.roughness_mm == 2 * basis.primary_loop.roughness_mm
    assert result.regime_history.primary_ua_mw_per_k.nunique() > 1
    assert result.summary.peak_energy_imbalance_mw < 1e-7
    assert (result.regime_history.primary_local_pressure_drop_bar > 0).all()
