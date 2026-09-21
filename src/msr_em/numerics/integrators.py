"""Implicit integrators for the two stiff systems this platform actually has.

Point kinetics and lumped thermal capacitance are both linear-ish stiff systems whose fast modes are
of no interest: what matters is the slow envelope. That is exactly the case an implicit method is for.
Both solvers here use ``scipy.integrate.solve_ivp`` with an implicit Runge-Kutta method (``Radau``,
5th order, L-stable) and an analytic Jacobian.

Supplying the Jacobian rather than letting SciPy difference it is not an optimisation. The point
kinetics Jacobian has entries of order ``beta_i / Lambda`` ~ 1e3 alongside entries of order
``lambda_i`` ~ 1e-2. A finite-difference Jacobian of a matrix with that spread loses most of its
significant figures in the small entries, and the small entries are the delayed-neutron physics.

Why not just take smaller explicit steps
----------------------------------------
Forward Euler on point kinetics is stable only for ``dt < 2 * Lambda`` ~ 7e-4 s. A 3600 s transient
would need five million steps per run, and the platform runs a dozen scenarios interactively. The
stability limit is set by the fast mode; the accuracy requirement is set by the slow one. Implicit
methods are what decouple the two.

Diagnostics over silent success
-------------------------------
Every result carries ``solver_message``, ``n_steps`` and ``n_jacobian_evaluations``, and the point
kinetics result carries ``asymptotic_period_s`` measured *from the returned trajectory* rather than
computed from the inhour equation. That way comparing it against
:func:`~msr_em.numerics.inhour.inhour_period` is an independent check and not a restatement of the
same formula. If the solver were subtly wrong, an ``asymptotic_period_s`` copied from the analytic
result would hide it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.integrate import solve_ivp

from .inhour import inhour_period

__all__ = [
    "IntegrationError",
    "PointKineticsResult",
    "ThermalResult",
    "solve_lumped_thermal",
    "solve_point_kinetics",
]

#: Default relative tolerance. 1e-8 rather than SciPy's 1e-3 because the quantity of interest is an
#: exponential growth rate extracted from the trajectory: an error in the amplitude integrates into
#: an error in the fitted rate, so the trajectory has to be tighter than the rate needs to be.
_DEFAULT_RTOL = 1.0e-8
_DEFAULT_ATOL = 1.0e-12

#: Fraction of the trajectory used for the asymptotic-period fit. The first 60 % is discarded because
#: a step reactivity insertion produces a prompt jump plus transient terms from the five faster
#: precursor groups; only after those have decayed is the response a single exponential.
_ASYMPTOTIC_TAIL_FRACTION = 0.4

#: A fitted period beyond this magnitude is reported as ``None``. At 1e6 s the flux is flat to well
#: inside the solver tolerance, so the fitted slope is numerical noise and quoting it as a period
#: would be a false precision.
_MAX_MEANINGFUL_PERIOD_S = 1.0e6


class IntegrationError(RuntimeError):
    """Raised when an integrator fails to reach the requested end time.

    Distinct from a SciPy warning because a failed transient must not quietly return a partial
    trajectory that a caller then summarises as if it were complete. This is the failure mode the
    pre-P3 rate limiters created: the run finished, the numbers were meaningless, nothing said so.
    """


@dataclass(frozen=True, slots=True)
class PointKineticsResult:
    """Solution of the point-kinetics equations on a fixed output grid."""

    time_s: np.ndarray
    power_frac: np.ndarray
    precursors: np.ndarray
    reactivity: np.ndarray
    asymptotic_period_s: float | None
    peak_power_frac: float
    solver_message: str
    n_steps: int
    n_jacobian_evaluations: int

    @property
    def final_power_frac(self) -> float:
        return float(self.power_frac[-1])


@dataclass(frozen=True, slots=True)
class ThermalResult:
    """Solution of a lumped-capacitance thermal network on a fixed output grid."""

    time_s: np.ndarray
    temperatures_c: np.ndarray
    node_ids: tuple[str, ...]
    solver_message: str
    n_steps: int
    peak_temperatures_c: dict[str, float] = field(default_factory=dict)

    def series(self, node_id: str) -> np.ndarray:
        """Temperature history of one node, by id."""
        return np.asarray(self.temperatures_c[self.node_ids.index(node_id)])


def _fit_asymptotic_period(time_s: np.ndarray, power: np.ndarray) -> float | None:
    """Least-squares exponential growth rate over the tail of the trajectory, as a period.

    Fitted from the data rather than taken from the inhour equation so that this value is an
    independent measurement of what the integrator did. Returns ``None`` when the tail is too short
    to fit, when the power is non-positive (so the log is undefined), or when the fitted rate implies
    a period beyond :data:`_MAX_MEANINGFUL_PERIOD_S`.
    """
    if time_s.size < 8:
        return None
    start = int(time_s.size * (1.0 - _ASYMPTOTIC_TAIL_FRACTION))
    tail_t = time_s[start:]
    tail_p = power[start:]
    if tail_t.size < 4 or np.any(tail_p <= 0.0):
        return None
    span = float(tail_t[-1] - tail_t[0])
    if span <= 0.0:
        return None
    slope = float(np.polyfit(tail_t, np.log(tail_p), 1)[0])
    if slope == 0.0:
        return None
    period = 1.0 / slope
    if abs(period) > _MAX_MEANINGFUL_PERIOD_S:
        return None
    return period


def solve_point_kinetics(
    *,
    beta_groups: Sequence[float],
    decay_constants: Sequence[float],
    prompt_lifetime_s: float,
    reactivity: Callable[[float], float] | float,
    t_end_s: float,
    t_start_s: float = 0.0,
    initial_power_frac: float = 1.0,
    initial_precursors: Sequence[float] | None = None,
    n_output: int = 601,
    rtol: float = _DEFAULT_RTOL,
    atol: float = _DEFAULT_ATOL,
    max_step_s: float | None = None,
) -> PointKineticsResult:
    """Integrate point kinetics with an L-stable implicit method.

    .. math::

        \\frac{dP}{dt} = \\frac{\\rho(t) - \\beta}{\\Lambda} P + \\sum_i \\lambda_i C_i
        \\qquad
        \\frac{dC_i}{dt} = \\frac{\\beta_i}{\\Lambda} P - \\lambda_i C_i

    Parameters
    ----------
    reactivity:
        Either a constant or a callable ``t -> rho`` in dimensionless ``dk/k`` (**not** pcm). A
        callable is accepted so that ramps, scrams and feedback-free step insertions all go through
        the same path.
    initial_precursors:
        Defaults to the equilibrium ``C_i = beta_i P / (Lambda lambda_i)``. Starting anywhere else
        injects a spurious prompt transient, so the default is the only non-surprising one.

    Notes
    -----
    Precursor concentrations are carried in the same normalisation as ``P``, i.e. ``C_i`` has units
    of power fraction rather than of a number density. This is the standard reduced form and it is
    what makes the equilibrium condition above dimensionally consistent.
    """
    beta = np.asarray(beta_groups, dtype=float)
    lam = np.asarray(decay_constants, dtype=float)
    if beta.shape != lam.shape:
        raise ValueError(f"beta_groups and decay_constants must have the same length, got {beta.shape} and {lam.shape}.")
    if beta.size == 0:
        raise ValueError("At least one delayed-neutron group is required.")
    if np.any(lam <= 0.0):
        raise ValueError("Decay constants must be positive.")
    prompt = float(prompt_lifetime_s)
    if prompt <= 0.0:
        raise ValueError("prompt_lifetime_s must be positive.")
    if t_end_s <= t_start_s:
        raise ValueError("t_end_s must be greater than t_start_s.")

    beta_total = float(np.sum(beta))
    if callable(reactivity):
        rho_fn: Callable[[float], float] = reactivity
    else:
        _rho_const = float(reactivity)
        rho_fn = lambda _t: _rho_const  # noqa: E731

    n_groups = beta.size
    if initial_precursors is None:
        precursors0 = beta * float(initial_power_frac) / (prompt * lam)
    else:
        precursors0 = np.asarray(initial_precursors, dtype=float)
        if precursors0.shape != beta.shape:
            raise ValueError("initial_precursors must have one entry per delayed-neutron group.")
    y0 = np.concatenate(([float(initial_power_frac)], precursors0))

    def rhs(t: float, y: np.ndarray) -> np.ndarray:
        power = y[0]
        c = y[1:]
        rho = float(rho_fn(t))
        dpdt = (rho - beta_total) / prompt * power + float(np.sum(lam * c))
        dcdt = beta / prompt * power - lam * c
        return np.concatenate(([dpdt], dcdt))

    def jac(t: float, y: np.ndarray) -> np.ndarray:
        # Analytic and exact. The reactivity enters only the (0, 0) entry, so a time-dependent rho
        # costs nothing here.
        rho = float(rho_fn(t))
        matrix = np.zeros((n_groups + 1, n_groups + 1), dtype=float)
        matrix[0, 0] = (rho - beta_total) / prompt
        matrix[0, 1:] = lam
        matrix[1:, 0] = beta / prompt
        np.fill_diagonal(matrix[1:, 1:], -lam)
        return matrix

    t_eval = np.linspace(float(t_start_s), float(t_end_s), int(n_output))
    solution = solve_ivp(
        rhs,
        (float(t_start_s), float(t_end_s)),
        y0,
        method="Radau",
        jac=jac,
        t_eval=t_eval,
        rtol=float(rtol),
        atol=float(atol),
        max_step=np.inf if max_step_s is None else float(max_step_s),
    )
    if not solution.success:
        raise IntegrationError(f"Point-kinetics integration failed: {solution.message}")

    power = np.asarray(solution.y[0], dtype=float)
    return PointKineticsResult(
        time_s=np.asarray(solution.t, dtype=float),
        power_frac=power,
        precursors=np.asarray(solution.y[1:], dtype=float),
        reactivity=np.array([float(rho_fn(float(t))) for t in solution.t], dtype=float),
        asymptotic_period_s=_fit_asymptotic_period(np.asarray(solution.t, dtype=float), power),
        peak_power_frac=float(np.max(power)),
        solver_message=str(solution.message),
        n_steps=int(solution.t.size),
        n_jacobian_evaluations=int(getattr(solution, "njev", 0)),
    )


def solve_lumped_thermal(
    *,
    node_ids: Sequence[str],
    capacities_mj_per_c: Sequence[float],
    initial_temps_c: Sequence[float],
    conductances_mw_per_c: Sequence[tuple[int, int, float]],
    sources_mw: Callable[[float, np.ndarray], np.ndarray],
    t_end_s: float,
    t_start_s: float = 0.0,
    n_output: int = 601,
    rtol: float = 1.0e-6,
    atol: float = 1.0e-9,
) -> ThermalResult:
    """Integrate a lumped-capacitance thermal network implicitly.

    ``C_n dT_n/dt = Q_n(t, T) + sum_m UA_nm (T_m - T_n)``

    Parameters
    ----------
    conductances_mw_per_c:
        ``(node_i, node_j, UA)`` triples. Each is applied symmetrically, which is what makes the
        assembled operator conservative *by construction*: the off-diagonal contributions cancel in
        the row sum, so the network cannot create or destroy energy no matter what the ``UA`` values
        are. Energy imbalance can then only come from the source term, which is the point — it makes
        the closure check in ``step4_engine`` a check on the physics rather than on the algebra.
    sources_mw:
        ``(t, temps_c) -> array of MW per node``. Signed: negative removes heat.

    The implicit method matters more here than the stiffness ratio alone suggests. A thin metal wall
    node next to a large salt volume has a time constant of seconds against the salt's minutes, and
    that is precisely the ratio that forced the pre-P3 ``dT/dt`` clip to 3-5 C/s.
    """
    ids = tuple(str(node) for node in node_ids)
    capacity = np.asarray(capacities_mj_per_c, dtype=float)
    temps0 = np.asarray(initial_temps_c, dtype=float)
    if not (len(ids) == capacity.size == temps0.size):
        raise ValueError("node_ids, capacities_mj_per_c and initial_temps_c must have the same length.")
    if np.any(capacity <= 0.0):
        raise ValueError("Heat capacities must be positive.")
    if t_end_s <= t_start_s:
        raise ValueError("t_end_s must be greater than t_start_s.")

    n = len(ids)
    coupling = np.zeros((n, n), dtype=float)
    for i, j, ua in conductances_mw_per_c:
        if not (0 <= i < n and 0 <= j < n):
            raise ValueError(f"Conductance references node index out of range: ({i}, {j}).")
        if i == j:
            raise ValueError("A conductance from a node to itself is meaningless.")
        value = float(ua)
        if value < 0.0:
            raise ValueError("Conductances must be non-negative.")
        coupling[i, j] += value
        coupling[j, i] += value
    # Row sums on the diagonal: with this construction every row of `coupling` sums to zero, so the
    # network term alone conserves energy exactly.
    np.fill_diagonal(coupling, -coupling.sum(axis=1))
    # capacity is in MJ/C and conductances in MW/C, so the quotient is 1/s with no further factors.
    operator = coupling / capacity[:, None]

    def rhs(t: float, temps: np.ndarray) -> np.ndarray:
        return np.asarray(operator @ temps + np.asarray(sources_mw(t, temps), dtype=float) / capacity)

    def jac(t: float, temps: np.ndarray) -> np.ndarray:
        # The source term's dependence on temperature is not differentiated: sources are trips,
        # pump curves and decay heat, which are piecewise and not usefully linearised. Radau
        # tolerates an approximate Jacobian by falling back on more iterations, and the network term
        # it does get is the stiff part.
        return np.asarray(operator)

    t_eval = np.linspace(float(t_start_s), float(t_end_s), int(n_output))
    solution = solve_ivp(
        rhs,
        (float(t_start_s), float(t_end_s)),
        temps0,
        method="Radau",
        jac=jac,
        t_eval=t_eval,
        rtol=float(rtol),
        atol=float(atol),
    )
    if not solution.success:
        raise IntegrationError(f"Lumped thermal integration failed: {solution.message}")

    temperatures = np.asarray(solution.y, dtype=float)
    return ThermalResult(
        time_s=np.asarray(solution.t, dtype=float),
        temperatures_c=temperatures,
        node_ids=ids,
        solver_message=str(solution.message),
        n_steps=int(solution.t.size),
        peak_temperatures_c={node: float(np.max(temperatures[index])) for index, node in enumerate(ids)},
    )


#: Number of asymptotic periods the verification window spans. The transient terms from the five
#: faster precursor groups decay on their own time constants, not on the asymptotic one, so a window
#: fixed in seconds is asymptotic for a 7 s period and nowhere near it for an 816 s one. Sizing the
#: window in periods makes the comparison converge uniformly: at 16 periods every case in
#: ``tests/test_numerics.py`` matches the inhour root to better than 0.01 %, where at 4 periods the
#: deeply subcritical cases are still 10 % off — an artefact of the measurement window, not of the
#: integrator, and one that would have been easy to misread as solver error.
_VERIFICATION_PERIODS = 16.0

#: Floor on the verification window. A strongly supercritical insertion has a period of a few
#: seconds, and 16 of those is too short for the fit to have any dynamic range.
_MIN_VERIFICATION_WINDOW_S = 60.0


def verify_against_inhour(
    *,
    beta_groups: Sequence[float],
    decay_constants: Sequence[float],
    prompt_lifetime_s: float,
    reactivity_step: float,
    t_end_s: float | None = None,
) -> tuple[float, float]:
    """``(numerical_period_s, analytic_period_s)`` for a step insertion, for verification use.

    Packaged as a function rather than left inline in the test so that the V&V records in
    ``msr_em.vv`` and the test suite exercise the identical comparison. Two implementations of the
    same check drift apart, and the one that drifts is always the one nobody runs.

    ``t_end_s`` defaults to :data:`_VERIFICATION_PERIODS` times the analytic period so that the
    measurement is taken in the asymptotic regime by construction. Pass an explicit value only to
    demonstrate the windowing effect deliberately.
    """
    analytic = inhour_period(
        reactivity_step,
        beta_groups=beta_groups,
        decay_constants=decay_constants,
        prompt_lifetime_s=prompt_lifetime_s,
    )
    if t_end_s is None:
        if not np.isfinite(analytic):
            raise IntegrationError("A zero reactivity step has no finite asymptotic period to verify against.")
        t_end_s = max(_MIN_VERIFICATION_WINDOW_S, _VERIFICATION_PERIODS * abs(analytic))
    result = solve_point_kinetics(
        beta_groups=beta_groups,
        decay_constants=decay_constants,
        prompt_lifetime_s=prompt_lifetime_s,
        reactivity=reactivity_step,
        t_end_s=float(t_end_s),
    )
    if result.asymptotic_period_s is None:
        raise IntegrationError("The numerical solution did not reach an identifiable asymptotic period.")
    return result.asymptotic_period_s, analytic
