"""The inhour equation: the analytic reference that decides whether an integrator is correct.

For a *step* change in reactivity the point-kinetics system is linear with constant coefficients, so
its asymptotic behaviour is exactly ``exp(t / T)`` where ``T`` is the stable reactor period and the
dominant root ``s = 1/T`` satisfies the inhour equation

.. math::

    \\rho = s \\Lambda + \\sum_i \\frac{\\beta_i s}{s + \\lambda_i}

This is not an approximation, which is the entire point of putting it here. A numerical integrator
can be made to produce a smooth, plausible-looking power trace while being quantitatively wrong by a
large factor; comparing its asymptotic growth rate against this root is what distinguishes the two.
``tests/test_numerics.py`` uses it as the acceptance criterion for
:func:`~msr_em.numerics.integrators.solve_point_kinetics`.

Root structure
--------------
With ``n`` delayed groups the equation has ``n + 1`` real roots. They interlace the negative decay
constants: exactly one root lies above ``-lambda_min``, and it is the dominant one. That interlacing
is what makes a bracketed bisection on ``(-lambda_min, upper)`` unconditionally reliable here, which
is why this module does not reach for a general-purpose polynomial root finder. The bracket is a
property of the physics, not a tuning choice.

Sign conventions, since they are the usual source of error:

* ``rho > 0`` gives ``s > 0``: supercritical, power grows, period positive.
* ``rho < 0`` gives ``-lambda_min < s < 0``: subcritical. The period is bounded below by the
  longest-lived precursor no matter how negative ``rho`` is — the physical statement that you cannot
  shut a reactor down faster than its precursors decay. A scram does not produce an arbitrarily
  short negative period, and an integrator that reports one is wrong.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

__all__ = ["inhour_period", "inhour_reactivity"]

#: Iteration ceiling for the bisection. 200 halvings of any physically meaningful bracket reaches
#: double-precision resolution long before this, so hitting it means the bracket was malformed.
_MAX_ITERATIONS = 200


def _as_arrays(beta_groups: Sequence[float], decay_constants: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    beta = np.asarray(beta_groups, dtype=float)
    lam = np.asarray(decay_constants, dtype=float)
    if beta.shape != lam.shape:
        raise ValueError(f"beta_groups and decay_constants must have the same length, got {beta.shape} and {lam.shape}.")
    if beta.size == 0:
        raise ValueError("At least one delayed-neutron group is required.")
    if np.any(beta < 0.0):
        raise ValueError("Delayed-neutron fractions must be non-negative.")
    if np.any(lam <= 0.0):
        raise ValueError("Decay constants must be positive.")
    return beta, lam


def inhour_reactivity(
    period_s: float,
    *,
    beta_groups: Sequence[float],
    decay_constants: Sequence[float],
    prompt_lifetime_s: float,
) -> float:
    """Reactivity (dimensionless ``dk/k``) that produces an asymptotic period of ``period_s``.

    The forward direction of the inhour relation, and the cheaper one: it is a direct evaluation
    where :func:`inhour_period` needs a root solve. Exposed because it is the natural way to check
    the inverse — round-tripping a period through both functions must return the original value.
    """
    beta, lam = _as_arrays(beta_groups, decay_constants)
    if period_s == 0.0:
        raise ValueError("period_s must be non-zero; an infinite period corresponds to rho = 0.")
    s = 1.0 / float(period_s)
    if np.any(np.isclose(s, -lam)):
        raise ValueError("period_s corresponds to a pole of the inhour equation (s = -lambda_i).")
    lam_min = float(np.min(lam))
    if s <= -lam_min:
        # Below the pole at s = -lambda_min lie the non-dominant roots. The formula still evaluates
        # there, and that is the trap: it returns a reactivity whose *dominant* root is some other
        # number, so a caller round-tripping through inhour_period would silently get a different
        # period back. A negative asymptotic period shorter than 1/lambda_min is not reachable at any
        # reactivity, so asking for one is an error rather than an extrapolation.
        raise ValueError(
            f"A negative period of {period_s} s implies s = {s:.6g} 1/s, at or below the pole "
            f"-lambda_min = {-lam_min:.6g}. No reactivity produces an asymptotic period shorter than "
            f"-{1.0 / lam_min:.3f} s: the longest-lived precursor sets that floor."
        )
    return float(s * float(prompt_lifetime_s) + np.sum(beta * s / (s + lam)))


def inhour_period(
    reactivity: float,
    *,
    beta_groups: Sequence[float],
    decay_constants: Sequence[float],
    prompt_lifetime_s: float,
) -> float:
    """Asymptotic reactor period in seconds for a step ``reactivity``.

    Returns ``+inf`` at exactly zero reactivity, where the flux is asymptotically flat and the
    period is undefined in the limit rather than large.

    Solved by bisection on the dominant root rather than by Newton iteration because the bracket is
    guaranteed by the root-interlacing property described in the module docstring, whereas Newton
    would need a starting guess and can be thrown across a pole at ``s = -lambda_i``. A guaranteed
    method is worth more than a fast one for a function whose job is to be the reference.
    """
    beta, lam = _as_arrays(beta_groups, decay_constants)
    prompt = float(prompt_lifetime_s)
    if prompt <= 0.0:
        raise ValueError("prompt_lifetime_s must be positive.")
    rho = float(reactivity)
    if rho == 0.0:
        return float("inf")

    def residual(s: float) -> float:
        return s * prompt + float(np.sum(beta * s / (s + lam))) - rho

    lam_min = float(np.min(lam))
    if rho > 0.0:
        # The dominant root is positive. Expand upward until the residual changes sign. The ceiling
        # is the prompt-critical asymptote s -> rho/Lambda, so doubling terminates quickly.
        low, high = 0.0, max(1.0e-6, rho / prompt)
        for _ in range(_MAX_ITERATIONS):
            if residual(high) > 0.0:
                break
            high *= 2.0
        else:  # pragma: no cover - would require a non-physical parameter set
            raise ValueError(f"Could not bracket a positive inhour root for rho = {rho}.")
    else:
        # The dominant root lies in (-lambda_min, 0). Approach the pole from above rather than
        # starting on it: the residual diverges to -inf as s -> -lambda_min from above, so a small
        # offset is enough to establish the sign, and shrinking it is guaranteed to succeed.
        high = 0.0
        offset = 0.5 * lam_min
        for _ in range(_MAX_ITERATIONS):
            low = -lam_min + offset
            if residual(low) < 0.0:
                break
            offset *= 0.5
        else:  # pragma: no cover - would require a non-physical parameter set
            raise ValueError(f"Could not bracket a negative inhour root for rho = {rho}.")

    for _ in range(_MAX_ITERATIONS):
        mid = 0.5 * (low + high)
        value = residual(mid)
        if value > 0.0:
            high = mid
        else:
            low = mid
        if high - low < 1.0e-15 * max(1.0, abs(high)):
            break
    s = 0.5 * (low + high)
    if s == 0.0:
        return float("inf")
    return 1.0 / s
