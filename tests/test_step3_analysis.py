from __future__ import annotations

import io
import math
from zipfile import ZipFile

import pytest

from msr_em import (
    Step3Config,
    build_step3_default_config,
    build_step3_export_bundle,
    run_step3_analysis,
    synthesize_design,
)
from msr_em.models import PlantDesignPackage
from msr_scope_v1 import ScopeV1


def _with_transient(config: Step3Config, **transient: object) -> Step3Config:
    return Step3Config.model_validate(
        {
            **config.model_dump(mode="json"),
            "transient": {**config.transient.model_dump(mode="json"), **transient},
        }
    )


def test_default_planned_load_follow_runs(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    config = build_step3_default_config(default_scope)
    assert config.transient.scenario == "planned_load_follow"
    bundle = run_step3_analysis(default_scope, default_package, config)
    assert bundle.state_point.beta_eff > 0.0
    assert not bundle.transient_summary.trip_latched
    assert "precursor_core" in bundle.precursor_history.columns
    compile(bundle.openmc_script, "<openmc_script>", "exec")


@pytest.mark.integration
def test_station_blackout_trips_and_exports(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    config = _with_transient(
        build_step3_default_config(default_scope),
        scenario="station_blackout",
        end_time_s=1200.0,
        event_time_s=100.0,
    )
    bundle = run_step3_analysis(default_scope, default_package, config)
    assert bundle.transient_summary.trip_latched
    assert bundle.transient_summary.drain_opened

    export_bytes = build_step3_export_bundle(default_scope, default_package, bundle)
    assert len(export_bytes) > 5000
    with ZipFile(io.BytesIO(export_bytes), "r") as zf:
        names = set(zf.namelist())
    expected = {
        "step3/metadata.json",
        "step3/openmc_model.py",
        "step3/openmc_manifest.json",
        "tables/transient_history.csv",
        "tables/chemistry_history.csv",
        "arrays/radial_flux_map.npy",
    }
    assert expected.issubset(names)


def test_static_salt_configuration_runs_without_flowing_fuel_requirement(static_salt_scope: ScopeV1) -> None:
    package = synthesize_design(static_salt_scope)
    config = build_step3_default_config(static_salt_scope)
    bundle = run_step3_analysis(static_salt_scope, package, config)
    assert bundle.basis.fuel_form == "static_salt_fuel"
    assert bundle.state_point.beta_eff > 0.0
    assert "drain_tank" not in {region.region_id for region in bundle.basis.regions}


# --------------------------------------------------------------------------- #
# Reported-fidelity regressions
#
# The surrogate path is allowed to be a surrogate. What it is not allowed to do is report a
# transport result it did not compute, which is what each test below was written against. They lived
# in ``tests/test_known_defects.py`` under ``xfail(strict=True)`` until the defects were fixed and
# were moved here, next to the engine they constrain; that file records where each one went.
# --------------------------------------------------------------------------- #


def test_no_fabricated_keff_is_published(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """``keff`` used to be ``1 / (1 - rho * 1e-5)`` with ``rho = worth * (0.25 - rod_frac)``.

    ``rod_frac`` was assigned ``0.25`` two lines earlier, so the expression was identically 1.0 --
    an algebraic identity displayed as a criticality result. The surrogate now declines to report a
    multiplication factor at all.

    The assertion is stated over ``transport_solved`` rather than over the default configuration's
    happening not to solve transport, so it keeps holding, and keeps running, if an OpenMC path is
    wired up later.
    """
    bundle = run_step3_analysis(default_scope, default_package, build_step3_default_config(default_scope))
    sp = bundle.state_point
    if sp.transport_solved:
        assert sp.keff is not None, "transport_solved=True must be accompanied by the keff it solved for"
        assert not math.isclose(sp.keff, 1.0, abs_tol=1e-12), "keff == 1.0 exactly indicates an algebraic identity, not a solution"
    else:
        assert sp.keff is None, f"no transport was solved yet keff = {sp.keff} was published"


def test_no_monte_carlo_sigma_without_monte_carlo(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """``_state_uncertainty_pcm`` returned ``max(4.0, 1.1e5 / sqrt(N))`` from the particle count.

    That is a sampling standard deviation for a deterministic table lookup: it shrank as the user
    raised a particle count that nothing consumed. The function is deleted.
    """
    sp = run_step3_analysis(default_scope, default_package, build_step3_default_config(default_scope)).state_point
    if not sp.transport_solved:
        assert sp.keff_sigma_pcm is None, "a surrogate path must not publish a Monte Carlo standard deviation"


def test_engine_used_reflects_what_executed(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """``engine_used`` was switched to ``"openmc"`` by ``find_spec("openmc")``.

    Importability is not execution: a user with OpenMC installed saw surrogate numbers labelled as
    transport results. It is now the literal name of the thing that produced them, and the claim that
    used to be implied is carried explicitly by ``transport_solved``.
    """
    sp = run_step3_analysis(default_scope, default_package, build_step3_default_config(default_scope)).state_point
    if sp.engine_used == "openmc":
        assert sp.transport_solved, "engine_used='openmc' requires an actual solve"
    # Preparing a deck is not solving it, and neither is having the package installed.
    if sp.transport_solved:
        assert sp.openmc_deck_prepared and sp.openmc_available


def test_circulating_beta_reduction_is_derived_not_fitted(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """The circulating-to-static ratio was the literals 0.55 / 0.75 / 0.45, selected per variant.

    ``flowing_beta_eff`` is now the steady state of the region-resolved precursor balance
    ``(lambda_i I - A) C_i = beta_i / Lambda``, weighted by region importance, so the reduction is a
    consequence of the residence times. It comes out at 0.688 of static, inside the MSRE-measured
    band. The same solve supplies the initial precursor field, which is what makes an undisturbed
    steady state stationary: the old field over-predicted the delayed source by 62 % and put the
    default case at a quasi-equilibrium power of 1.391, tripping on overpower within one time step.
    """
    from msr_em.step3_engine import synthesize_step3_basis

    basis = synthesize_step3_basis(default_scope, default_package)
    ratio = basis.kinetics.flowing_beta_eff / basis.kinetics.static_beta_eff
    assert 0.60 <= ratio <= 0.85, f"circulating/static beta_eff = {ratio:.3f}, outside the MSRE-measured band"
    assert basis.kinetics.beta_eff_source, "the reduction must name its derivation and validation source"


def test_nominal_full_power_state_is_a_fixed_point(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    """The reference state the transient starts from must be a steady state of the model.

    It was not. The primary and sink conductances were tuned literals (``0.018 * P_MW``,
    ``0.015 * P_MW``) set independently of the nominal temperatures, and at the starting state they
    removed 504 MW from a 400 MW core. The fuel then cooled monotonically 610 -> 256 C *while making
    rated power*, and because the fuel temperature coefficient is negative that cooldown was a
    positive reactivity insertion. ``_update_thermal`` now derives ``UA = P_rated / dT_nominal``, so
    full power at nominal temperatures balances identically.

    Requesting a load-follow to 100 % is the way to ask for "no demand change", so any temperature
    excursion here is the model failing to hold its own initial condition.
    """
    config = _with_transient(build_step3_default_config(default_scope), scenario="planned_load_follow", load_follow_target_frac=1.0)
    bundle = run_step3_analysis(default_scope, default_package, config)
    history = bundle.transient_history
    fuel_excursion = (history["fuel_temp_c"] - history["fuel_temp_c"].iloc[0]).abs().max()
    assert fuel_excursion < 15.0, f"fuel temperature moved {fuel_excursion:.1f} C from nominal with no demand change"
    assert history["power_frac"].max() < 1.02, f"power rose to {history['power_frac'].max():.4f} with no demand change"
    assert not bundle.transient_summary.trip_latched, "an undisturbed full-power case must not trip"


@pytest.mark.parametrize("demand", [0.5, 0.8, 1.0])
def test_planned_load_follow_settles_at_the_demanded_power(
    default_scope: ScopeV1, default_package: PlantDesignPackage, demand: float
) -> None:
    """A scenario named "load follow" has to follow the load.

    It did not: an 80 % demand settled at 124 % and anything above 90 % tripped on overpower, because
    the spurious cooldown above fought an open-loop rod feedforward that was itself uncalibrated. With
    the heat balance closed and the feedforward replaced by integral action in the rod controller, the
    settled power is the demanded power.

    The tolerance is on the *settled* value only. The approach still undershoots by a few points on a
    large step, which is a tuning property of the loop rather than a conservation error.
    """
    config = _with_transient(build_step3_default_config(default_scope), scenario="planned_load_follow", load_follow_target_frac=demand)
    bundle = run_step3_analysis(default_scope, default_package, config)
    settled = float(bundle.transient_history["power_frac"].iloc[-1])
    assert abs(settled - demand) < 0.02, f"demanded {demand:.2f} of rated power, settled at {settled:.4f}"
    assert not bundle.transient_summary.trip_latched, f"a planned load-follow to {demand:.0%} must not trip"
