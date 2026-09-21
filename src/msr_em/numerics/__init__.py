"""Stiff-system integrators and the reference solutions used to verify them.

Why this package exists
-----------------------
Point kinetics with a prompt neutron lifetime of 3.5e-4 s and a slowest delayed-neutron decay
constant of 0.0124 1/s has eigenvalues spanning roughly five orders of magnitude. Explicit forward
Euler is stable on that system only for ``dt`` below about ``2 * prompt_lifetime``, i.e. under a
millisecond. ``step3_engine`` integrated it at ``dt = 1.0 s`` — four orders of magnitude past the
stability limit — and the resulting exponential blow-up was contained by clamping power to
``[1e-8, 4.0]`` and clipping ``dT/dt`` to 3-5 C/s. The clamps made the run *finish*; they did not
make it *converge*. The reported transient was the shape of the clamps, not of the reactor.

This package replaces that with an implicit method and, more importantly, ships the analytic check
that says whether the implicit method is right: :func:`inhour_period` solves the inhour equation for
the asymptotic period, which for a step reactivity insertion is an exact result. An integrator that
cannot reproduce it is wrong regardless of how smooth its output looks.

Layout
------
``integrators``
    :func:`solve_point_kinetics` (implicit, adaptive) and :func:`solve_lumped_thermal`.
``inhour``
    :func:`inhour_period` and :func:`inhour_reactivity`, the analytic reference pair.
"""

from __future__ import annotations

from .inhour import inhour_period, inhour_reactivity
from .integrators import (
    IntegrationError,
    PointKineticsResult,
    ThermalResult,
    solve_lumped_thermal,
    solve_point_kinetics,
    verify_against_inhour,
)

__all__ = [
    "IntegrationError",
    "PointKineticsResult",
    "ThermalResult",
    "inhour_period",
    "inhour_reactivity",
    "solve_lumped_thermal",
    "solve_point_kinetics",
    "verify_against_inhour",
]
