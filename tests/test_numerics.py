"""Verification of the stiff integrators against analytic solutions.

These are *verification* tests in the V&V sense: each one compares the code against a closed-form
result, not against a previously recorded output. A regression test pinned to a stored trajectory
would have passed happily on the pre-P3 forward-Euler integrator, because that integrator was
reproducible — it was just wrong. The inhour equation is the thing that can tell the difference.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from msr_em.numerics import (
    IntegrationError,
    inhour_period,
    inhour_reactivity,
    solve_lumped_thermal,
    solve_point_kinetics,
    verify_against_inhour,
)

# U-235 thermal six-group delayed-neutron data, the same set step3_engine carries.
BETA = np.array([0.000215, 0.001424, 0.001274, 0.002568, 0.000748, 0.000273])
LAMBDA = np.array([0.0124, 0.0305, 0.1110, 0.3010, 1.1400, 3.0100])
PROMPT_LIFETIME_S = 3.5e-4


# --------------------------------------------------------------------------- #
# The inhour equation itself
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("period_s", [1.0, 10.0, 30.0, 100.0, 1000.0, -100.0, -200.0, -1000.0])
def test_inhour_round_trips(period_s: float) -> None:
    """period -> reactivity -> period must return the original value.

    The forward direction is a direct evaluation and the reverse is a bisection, so agreement to
    near machine precision exercises the root solve rather than restating the formula.
    """
    rho = inhour_reactivity(
        period_s,
        beta_groups=BETA,
        decay_constants=LAMBDA,
        prompt_lifetime_s=PROMPT_LIFETIME_S,
    )
    recovered = inhour_period(
        rho,
        beta_groups=BETA,
        decay_constants=LAMBDA,
        prompt_lifetime_s=PROMPT_LIFETIME_S,
    )
    assert recovered == pytest.approx(period_s, rel=1.0e-9)


def test_zero_reactivity_gives_infinite_period() -> None:
    assert math.isinf(inhour_period(0.0, beta_groups=BETA, decay_constants=LAMBDA, prompt_lifetime_s=PROMPT_LIFETIME_S))


def test_negative_period_is_bounded_by_the_slowest_precursor() -> None:
    """No amount of negative reactivity produces a period of magnitude below ``1/lambda_min``.

    The physical statement that a reactor cannot be shut down faster than its longest-lived
    precursors decay: ``1/0.0124 = 80.6 s`` here. Checked out to -20 000 pcm, far beyond any real
    scram worth, because it is an asymptote rather than an approximation — the bound must hold at
    every reactivity, not just plausible ones. The period approaches the floor from below in
    magnitude as reactivity grows more negative, and must never cross it.
    """
    floor = -1.0 / float(np.min(LAMBDA))
    previous = -math.inf
    for rho_pcm in (-100.0, -500.0, -2_000.0, -20_000.0):
        period = inhour_period(
            rho_pcm * 1.0e-5,
            beta_groups=BETA,
            decay_constants=LAMBDA,
            prompt_lifetime_s=PROMPT_LIFETIME_S,
        )
        assert period < 0.0
        assert period <= floor, f"period {period:.2f} s is shorter than the {floor:.2f} s precursor floor"
        assert period > previous, "period magnitude must shrink monotonically toward the floor"
        previous = period


def test_unreachable_negative_period_is_rejected() -> None:
    """A -50 s period lies below the pole at ``s = -lambda_min`` and must raise, not return a number.

    Evaluating the inhour formula there succeeds arithmetically and yields a reactivity whose actual
    dominant root is about -91 s. Silently returning that is worse than failing, because the caller
    has no way to notice.
    """
    with pytest.raises(ValueError, match="longest-lived precursor"):
        inhour_reactivity(
            -50.0,
            beta_groups=BETA,
            decay_constants=LAMBDA,
            prompt_lifetime_s=PROMPT_LIFETIME_S,
        )


# --------------------------------------------------------------------------- #
# The integrator against the inhour equation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("rho_pcm", [10.0, 50.0, 100.0, 300.0, -100.0, -500.0, -5_000.0])
def test_point_kinetics_reproduces_the_inhour_period(rho_pcm: float) -> None:
    """The headline verification, spanning +300 to -5000 pcm.

    Forward Euler at the dt the app used could not run this at all: the stability limit is
    ``dt < 2*Lambda = 7e-4 s``, so a 1300 s window needs two million explicit steps. The implicit
    solver matches the analytic root to 0.1 % in a few hundred.
    """
    numerical, analytic = verify_against_inhour(
        beta_groups=BETA,
        decay_constants=LAMBDA,
        prompt_lifetime_s=PROMPT_LIFETIME_S,
        reactivity_step=rho_pcm * 1.0e-5,
    )
    assert numerical == pytest.approx(analytic, rel=1.0e-3), (
        f"rho = {rho_pcm} pcm: integrator gives T = {numerical:.3f} s, inhour gives {analytic:.3f} s"
    )


def test_equilibrium_initial_condition_is_stationary() -> None:
    """At zero reactivity the default initial condition must not drift.

    This is the check that catches a wrong precursor normalisation. If ``C_i`` were initialised as
    ``beta_i P / lambda_i`` instead of ``beta_i P / (Lambda lambda_i)``, the delayed source would be
    off by a factor of ``Lambda`` ~ 3e-4 and the power would collapse immediately.
    """
    result = solve_point_kinetics(
        beta_groups=BETA,
        decay_constants=LAMBDA,
        prompt_lifetime_s=PROMPT_LIFETIME_S,
        reactivity=0.0,
        t_end_s=1_000.0,
    )
    assert result.power_frac == pytest.approx(np.ones_like(result.power_frac), rel=1.0e-6)


def test_prompt_jump_approximation_is_recovered() -> None:
    """Immediately after a step insertion, ``P/P0 -> beta/(beta - rho)``.

    An independent analytic check on a different part of the solution from the asymptotic period:
    the period tests the slow eigenvalue, the prompt jump tests the fast one. Passing both means the
    solver is not trading one for the other.
    """
    beta_total = float(np.sum(BETA))
    rho = 100.0e-5
    result = solve_point_kinetics(
        beta_groups=BETA,
        decay_constants=LAMBDA,
        prompt_lifetime_s=PROMPT_LIFETIME_S,
        reactivity=rho,
        t_end_s=0.5,
        n_output=201,
    )
    expected = beta_total / (beta_total - rho)
    # The window matters and is not arbitrary. The prompt jump itself completes in a few multiples of
    # Lambda ~ 3.5e-4 s, but the approximation also assumes the precursor concentrations have not yet
    # moved, and the fastest group has a time constant of 1/3.01 = 0.33 s. So the trajectory rises
    # *toward* the prompt-jump value and crosses it at around 0.2 s before continuing onto the 55 s
    # asymptotic period. Bracketing the value rather than sampling one point is what keeps this from
    # being a test of where the crossing happens to land.
    window = (result.time_s >= 0.05) & (result.time_s <= 0.4)
    inside = result.power_frac[window]
    assert inside.min() < expected < inside.max(), (
        f"prompt-jump value {expected:.4f} not bracketed by the 0.05-0.4 s response [{inside.min():.4f}, {inside.max():.4f}]"
    )
    index = int(np.argmin(np.abs(result.time_s - 0.2)))
    assert result.power_frac[index] == pytest.approx(expected, rel=0.03)


def test_scram_drops_power_and_then_follows_decay() -> None:
    """A -3000 pcm scram falls to the prompt-jump value and then onto the precursor tail.

    The magnitude of the prompt drop is checked against ``beta/(beta - rho) = 0.178`` rather than
    against a round number, because that is the analytic result and a round number would only
    encode whatever the solver happened to produce. The subsequent fall must be monotone and must
    never reach zero: precursors are still decaying, so there is always residual fission.
    """
    beta_total = float(np.sum(BETA))
    rho = -3_000.0e-5
    result = solve_point_kinetics(
        beta_groups=BETA,
        decay_constants=LAMBDA,
        prompt_lifetime_s=PROMPT_LIFETIME_S,
        reactivity=lambda t: 0.0 if t < 1.0 else rho,
        t_end_s=120.0,
    )
    prompt_jump = beta_total / (beta_total - rho)
    just_after = float(result.power_frac[int(np.argmin(np.abs(result.time_s - 1.2)))])
    assert just_after == pytest.approx(prompt_jump, rel=0.15), (
        f"power fell to {just_after:.4f} shortly after the scram; the prompt-jump value is {prompt_jump:.4f}"
    )
    after_scram = result.power_frac[result.time_s >= 1.5]
    assert np.all(np.diff(after_scram) < 0.0), "power must fall monotonically once the precursor tail takes over"
    assert result.final_power_frac > 0.0, "power must stay positive; the precursors are still decaying"


def test_solver_rejects_inconsistent_group_data() -> None:
    with pytest.raises(ValueError, match="same length"):
        solve_point_kinetics(
            beta_groups=BETA,
            decay_constants=LAMBDA[:-1],
            prompt_lifetime_s=PROMPT_LIFETIME_S,
            reactivity=0.0,
            t_end_s=1.0,
        )


# --------------------------------------------------------------------------- #
# Lumped thermal network
# --------------------------------------------------------------------------- #


def test_two_node_network_relaxes_to_the_analytic_exponential() -> None:
    """Two capacitances coupled by one conductance and no source: an exact exponential.

    ``dT/dt = -UA (1/C1 + 1/C2) T`` for the temperature difference, so the difference decays with
    time constant ``1/(UA (1/C1 + 1/C2))``. Comparing against that rather than against a stored
    trace is what makes this a verification rather than a regression test.
    """
    c1, c2, ua = 4.0, 6.0, 0.5
    result = solve_lumped_thermal(
        node_ids=["hot", "cold"],
        capacities_mj_per_c=[c1, c2],
        initial_temps_c=[600.0, 500.0],
        conductances_mw_per_c=[(0, 1, ua)],
        sources_mw=lambda t, temps: np.zeros_like(temps),
        t_end_s=60.0,
        rtol=1.0e-10,
        atol=1.0e-12,
    )
    tau = 1.0 / (ua * (1.0 / c1 + 1.0 / c2))
    difference = result.series("hot") - result.series("cold")
    expected = 100.0 * np.exp(-result.time_s / tau)
    # Solver tolerance is tightened for this test because the difference decays through five orders of
    # magnitude and a relative comparison at the tail is otherwise dominated by the default rtol.
    assert np.allclose(difference, expected, rtol=1.0e-5)


def test_thermal_network_conserves_energy_without_a_source() -> None:
    """Sum of ``C_n T_n`` is invariant when there is no source.

    Guaranteed by assembling the diagonal as the negative row sum, and asserted here because that
    construction is the single thing standing between the solver and the energy-closure requirement
    in ``step4_engine``.
    """
    capacities = np.array([4.0, 6.0, 2.5])
    result = solve_lumped_thermal(
        node_ids=["a", "b", "c"],
        capacities_mj_per_c=capacities,
        initial_temps_c=[700.0, 500.0, 300.0],
        conductances_mw_per_c=[(0, 1, 0.4), (1, 2, 0.25), (0, 2, 0.05)],
        sources_mw=lambda t, temps: np.zeros_like(temps),
        t_end_s=300.0,
    )
    stored = capacities @ result.temperatures_c
    assert np.allclose(stored, stored[0], rtol=1.0e-8)


def test_thermal_network_reaches_the_source_balanced_steady_state() -> None:
    """A constant source into one node and a fixed sink coupling gives a known steady state.

    One node at 10 MW in, coupled at 0.2 MW/C to a node held near ambient by a strong sink: the hot
    node must settle 50 C above it.
    """
    result = solve_lumped_thermal(
        node_ids=["core", "sink"],
        capacities_mj_per_c=[5.0, 500.0],
        initial_temps_c=[600.0, 600.0],
        conductances_mw_per_c=[(0, 1, 0.2)],
        sources_mw=lambda t, temps: np.array([10.0, -10.0]),
        t_end_s=2_000.0,
    )
    delta = float(result.series("core")[-1] - result.series("sink")[-1])
    assert delta == pytest.approx(50.0, rel=1.0e-3)


def test_thermal_network_rejects_a_self_conductance() -> None:
    with pytest.raises(ValueError, match="itself"):
        solve_lumped_thermal(
            node_ids=["a", "b"],
            capacities_mj_per_c=[1.0, 1.0],
            initial_temps_c=[10.0, 20.0],
            conductances_mw_per_c=[(0, 0, 1.0)],
            sources_mw=lambda t, temps: np.zeros_like(temps),
            t_end_s=1.0,
        )


def test_integration_error_is_raised_not_swallowed() -> None:
    """A malformed request must raise rather than return a partial trajectory."""
    with pytest.raises((IntegrationError, ValueError)):
        solve_point_kinetics(
            beta_groups=BETA,
            decay_constants=LAMBDA,
            prompt_lifetime_s=-1.0,
            reactivity=0.0,
            t_end_s=10.0,
        )
