"""Implicit block elimination for power coupled to circulating precursor groups."""

from __future__ import annotations

import numpy as np
from scipy.linalg import solve


def solve_precursor_blocks(
    *,
    rhs: np.ndarray,
    diagonal: float,
    dt: float,
    prompt_rate: float,
    beta: np.ndarray,
    decay: np.ndarray,
    prompt_lifetime: float,
    production: np.ndarray,
    importance: np.ndarray,
    advection: np.ndarray,
) -> np.ndarray:
    """Solve ``(diagonal I - dt M)y = rhs`` by exact Schur elimination.

    Only precursor groups are independent. Their feedback through power is retained
    in the scalar Schur complement. No group or region coupling is discarded.
    """
    count = production.size
    constants = np.empty((beta.size, count))
    responses = np.empty_like(constants)
    numerator = float(rhs[0])
    denominator = diagonal - dt * prompt_rate
    eye = np.eye(count)
    for group, (yield_, lam) in enumerate(zip(beta, decay, strict=True)):
        start = 1 + group * count
        block = (diagonal + dt * lam) * eye - dt * advection
        pair = np.column_stack((rhs[start : start + count], dt * yield_ / prompt_lifetime * production))
        result = solve(block, pair, assume_a="gen", check_finite=False)
        constants[group], responses[group] = result[:, 0], result[:, 1]
        numerator += dt * lam * float(importance @ constants[group])
        denominator -= dt * lam * float(importance @ responses[group])
    if not np.isfinite(denominator) or abs(denominator) < 1e-14:
        raise np.linalg.LinAlgError("Singular coupled kinetics Schur complement")
    power = numerator / denominator
    return np.concatenate(([power], (constants + responses * power).ravel()))


def bdf_coefficients(dt: float, previous_dt: float | None) -> tuple[float, float, float]:
    """Return diagonal and two history weights, with bounded step-ratio restart."""
    if dt <= 0 or not np.isfinite(dt):
        raise ValueError("Time step must be finite and positive")
    if previous_dt is None or previous_dt <= 0 or not 0.25 <= dt / previous_dt <= 2.0:
        return 1.0, 1.0, 0.0
    ratio = dt / previous_dt
    return (1 + 2 * ratio) / (1 + ratio), 1 + ratio, -(ratio * ratio) / (1 + ratio)
