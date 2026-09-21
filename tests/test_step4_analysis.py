from __future__ import annotations

import io
import math
from collections.abc import Callable
from zipfile import ZipFile

import pytest

from msr_em import (
    Step4Config,
    build_step4_default_config,
    build_step4_export_bundle,
    run_step4_analysis,
    synthesize_design,
)
from msr_em.models import PlantDesignPackage
from msr_em.step4_engine import (
    _decay_heat_fraction,
    _friction_factor,
    _nusselt_forced,
    _nusselt_natural,
    _structure_specs,
    synthesize_step4_basis,
)
from msr_scope_v1 import ScopeV1


def _with_thermal(config: Step4Config, **thermal: object) -> Step4Config:
    return Step4Config.model_validate(
        {
            **config.model_dump(mode="json"),
            "thermal": {**config.thermal.model_dump(mode="json"), **thermal},
        }
    )


def test_default_step4_runs(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    bundle = run_step4_analysis(default_scope, default_package, build_step4_default_config(default_scope))
    assert bundle.summary.peak_core_temp_c > 0.0
    assert len(bundle.thermal_history) > 10
    assert "primary_flow_kg_s" in bundle.thermal_history.columns
    assert "primary_re" in bundle.regime_history.columns
    assert "vessel_stress_mpa" in bundle.mechanics_history.columns
    assert "q_core_gen_mw" in bundle.energy_history.columns


@pytest.mark.integration
def test_loss_of_forced_circulation_trips_and_establishes_natural_circulation(
    default_scope: ScopeV1, default_package: PlantDesignPackage
) -> None:
    cfg = _with_thermal(
        build_step4_default_config(default_scope),
        scenario="loss_of_forced_circulation",
        end_time_s=1800.0,
        event_time_s=100.0,
    )
    bundle = run_step4_analysis(default_scope, default_package, cfg)
    assert bundle.summary.natural_circulation_established or bundle.summary.drain_initiated
    assert bundle.summary.min_primary_flow_kg_s < default_package.simulation_defaults.nominal_primary_flow_kg_s

    export_bytes = build_step4_export_bundle(default_scope, default_package, bundle)
    with ZipFile(io.BytesIO(export_bytes), "r") as zf:
        names = set(zf.namelist())
    expected = {
        "step4/metadata.json",
        "tables/thermal_history.csv",
        "tables/regime_history.csv",
        "tables/mechanics_history.csv",
        "tables/energy_history.csv",
    }
    assert expected.issubset(names)


@pytest.mark.integration
def test_freeze_plug_drain_down_opens_drain_for_circulating_fuel(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    cfg = _with_thermal(
        build_step4_default_config(default_scope),
        scenario="freeze_plug_drain_down",
        end_time_s=3200.0,
        event_time_s=50.0,
    )
    bundle = run_step4_analysis(default_scope, default_package, cfg)
    assert bundle.summary.drain_initiated
    assert bundle.summary.freeze_plug_melt_time_s is not None


def test_static_salt_configuration_runs_without_drain_logic(scope_factory: Callable[..., ScopeV1]) -> None:
    from msr_scope_v1 import build_default_scope

    phenomena = [
        item
        for item in build_default_scope()["safety_basis"]["high_importance_phenomena"]
        if item not in {"freeze_plug_melting", "drain_down"}
    ]
    scope = scope_factory(
        **{
            "design_variant.fuel_form": "static_salt_fuel",
            "design_variant.drain_system": "none_applicable",
            "design_variant.online_processing": "none",
            "design_variant.primary_configuration": "pool_integral",
            "safety_basis.high_importance_phenomena": phenomena,
        }
    )
    package = synthesize_design(scope)
    bundle = run_step4_analysis(scope, package, build_step4_default_config(scope))
    assert not bundle.basis.drain_enabled
    assert not bundle.summary.drain_initiated
    assert bundle.summary.peak_core_temp_c > 0.0


# --------------------------------------------------------------------------- #
# Correlation regressions
#
# Each test below was written against a measured defect and lived in
# ``tests/test_known_defects.py`` under ``xfail(strict=True)`` until the defect was fixed. They were
# moved here, next to the module they constrain, because a fixed defect is no longer a ledger entry
# -- it is a property of ``step4_engine`` that has to keep holding. ``tests/test_known_defects.py``
# records where each one went, so deleting one from this file fails that manifest.
# --------------------------------------------------------------------------- #


def test_decay_heat_decays() -> None:
    """Was a constant floor: the fraction stopped falling and the shutdown case never cooled.

    Now a seven-group exponential sum fitted to ANSI/ANS-5.1 anchor points, with no floor term.
    """
    one_day = _decay_heat_fraction(86_400.0)
    assert one_day < 0.006, f"decay-heat fraction at 1 day = {one_day:.4f}; a non-decaying floor is present"


def test_nusselt_is_continuous_across_laminar_turbulent_transition() -> None:
    """Was a hard switch at Re = 2300, which put a step change in h into every transient.

    Laminar Nu = 4.36 is now blended linearly into Gnielinski across 2300 <= Re <= 1e4.
    """
    pr = 10.0
    below = _nusselt_forced(2299.0, pr)
    above = _nusselt_forced(2301.0, pr)
    assert abs(above - below) / max(below, 1e-9) < 0.10, f"Nu jumps from {below:.2f} to {above:.2f} across Re=2300"


def test_prandtl_is_not_clamped_to_air_like_values() -> None:
    """Was ``Pr = max(Pr, 0.7)``, an air-like floor applied to a salt whose Pr runs 10-30.

    The clamp is gone, so Nu keeps responding to Pr instead of saturating.
    """
    low = _nusselt_forced(1.0e5, 0.4)
    lower = _nusselt_forced(1.0e5, 0.2)
    assert lower < low, "Nu must keep responding below Pr = 0.7 rather than saturating on a clamp"


def test_friction_factor_consumes_roughness() -> None:
    """Was a smooth-pipe Blasius fit, so the roughness the user entered changed nothing.

    Haaland (1983) now consumes relative roughness at both call sites.
    """
    smooth = _friction_factor(1.0e5, roughness_mm=0.001, diameter_m=0.2)
    rough = _friction_factor(1.0e5, roughness_mm=1.0, diameter_m=0.2)
    assert rough > smooth * 1.2


def test_natural_convection_does_not_double_count_prandtl() -> None:
    """Was a Pr correction applied to a Rayleigh number that already contained Pr.

    Churchill-Chu (1975) applies it once, to Ra = Gr*Pr.
    """
    ra = 1.0e9
    nu_low_pr = _nusselt_natural(ra, 1.0)
    nu_high_pr = _nusselt_natural(ra, 20.0)
    assert nu_high_pr / nu_low_pr < 1.5, (
        f"Nu scaled by {nu_high_pr / nu_low_pr:.2f} for a 20x Pr change at fixed Ra — Pr is being applied twice"
    )


def test_ua_is_derived_from_a_named_surface_not_from_power(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """Was ``UA = 0.030 * P_MW``. UA is in W/K and cannot be proportional to a power.

    Every path now carries a :class:`HeatTransferSurface`, and UA is assembled from a series
    resistance network over it, so ``UA`` must equal ``U * A`` to round-off. The area also has to name
    where it came from: an area read off a component dimension and an area back-calculated from a
    required duty are both legitimate but are not the same claim.
    """
    basis = synthesize_step4_basis(default_scope, default_package)
    assert basis.heat_paths, "a basis with no heat paths would pass every assertion below vacuously"
    for path in basis.heat_paths:
        assert path.surface is not None, f"{path.path_id} has no surface, so its UA is asserted rather than derived"
        expected_mw_per_k = path.surface.overall_u_w_m2_k * path.surface.area_m2 * 1.0e-6
        assert math.isclose(path.ua_mw_per_k, expected_mw_per_k, rel_tol=1.0e-9), (
            f"{path.path_id}: UA = {path.ua_mw_per_k:.6g} MW/K but U*A = {expected_mw_per_k:.6g} MW/K"
        )
        assert path.surface.area_source.strip(), f"{path.path_id} has an unsourced area"


def test_graphite_node_specific_heat_is_physical(default_scope: ScopeV1) -> None:
    """Was pinned at the 710 J/(kg K) room-temperature value, ~2.4x low at 650 C.

    ``_structure_specs`` now evaluates the Butland-Maddison fit in ``properties/data/solids.yaml`` at
    the node reference temperature. This is the consumer-side check;
    ``tests/test_properties.py`` covers the correlation itself.
    """
    graphite = next(node for node in _structure_specs(default_scope, 10.0) if node.node_id == "graphite")
    assert 1500.0 <= graphite.heat_capacity_j_kg_k <= 2100.0, (
        f"graphite cp = {graphite.heat_capacity_j_kg_k} J/kg-K is outside the 600-700 C physical range"
    )


def test_temperature_rate_limiters_are_gone() -> None:
    """``_cap_temp_step`` clipped dT/dt to hide an explicit integrator going unstable.

    Removing it also required removing the 0.012 factor on the salt-node heat capacities, which had
    made the core 83x too fast (55.9 C/s adiabatic heat-up at rated power against the 0.67 C/s its own
    inventory implies). The clip and the factor only worked as a pair: with real capacities the
    dynamics no longer need clipping, and with the clip gone the fake capacities would have been
    visible immediately.
    """
    from msr_em import step4_engine

    assert not hasattr(step4_engine, "_cap_temp_step"), "_cap_temp_step still exists; an implicit integrator removes the need to clip dT/dt"


def test_energy_closure_is_enforced(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """The nodal energy balance did not close, so reported temperatures were not conserving anything.

    ``_implicit_thermal_step`` now takes one coupled backward-Euler step over all six thermal nodes.
    The internal conductances enter the assembled matrix antisymmetrically, so they cancel identically
    in the nodal sum and the imbalance is exact rather than merely small: order 1e-10 MW against
    400 MW rated, which is round-off.
    """
    bundle = run_step4_analysis(default_scope, default_package, build_step4_default_config(default_scope))
    peak = bundle.summary.peak_energy_imbalance_mw
    rated = default_scope.design_variant.target_power_mwth
    assert peak / rated < 1.0e-3, f"peak energy imbalance is {100 * peak / rated:.2f}% of rated power"
