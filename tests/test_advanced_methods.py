"""Independent numerical references for the second refinement pass."""

import numpy as np
import pytest
from scipy.linalg import expm

from msr_em.numerics.precursor import bdf_coefficients, solve_precursor_blocks
from msr_em.step3_engine import THERMAL_BETA, THERMAL_LAMBDA, _advection_operator, _precursor_equilibrium, refine_precursor_regions
from msr_em.step3_models import RegionSpec
from msr_em.step4_engine import _friction_factor, _relaxation_step


def kinetics_problem(cells=3, rho=1e-4):
    physical = [
        RegionSpec(region_id="core", label="Core", salt_volume_m3=1, residence_time_s=1.8, importance_weight=1, is_core=True),
        RegionSpec(region_id="loop", label="Loop", salt_volume_m3=1, residence_time_s=1.8, importance_weight=0),
    ]
    regions = refine_precursor_regions(physical, cells)
    production = np.array([1 / cells if r.is_core else 0 for r in regions])
    importance = np.array([r.importance_weight for r in regions])
    adv = _advection_operator(regions)
    inventory, source = _precursor_equilibrium(regions, THERMAL_BETA, THERMAL_LAMBDA, 3.5e-4)
    args = {
        "prompt_rate": (rho - 3.5e-4 * source) / 3.5e-4,
        "beta": THERMAL_BETA,
        "decay": THERMAL_LAMBDA,
        "prompt_lifetime": 3.5e-4,
        "production": production,
        "importance": importance,
        "advection": adv,
    }
    n = len(regions)
    matrix = np.zeros((1 + 6 * n, 1 + 6 * n))
    matrix[0, 0] = args["prompt_rate"]
    for g in range(6):
        block = slice(1 + g * n, 1 + (g + 1) * n)
        matrix[block, block] = adv - THERMAL_LAMBDA[g] * np.eye(n)
        matrix[block, 0] = THERMAL_BETA[g] / 3.5e-4 * production
        matrix[0, block] = THERMAL_LAMBDA[g] * importance
    return args, matrix, np.r_[1, inventory.ravel()]


@pytest.mark.parametrize("cells", [1, 4, 16])
@pytest.mark.parametrize("diagonal", [1, 1.5])
def test_block_elimination_matches_independent_dense_solve(cells, diagonal):
    args, matrix, old = kinetics_problem(cells)
    rhs = old * np.linspace(0.9, 1.1, len(old))
    dt = 0.037
    actual = solve_precursor_blocks(rhs=rhs, diagonal=diagonal, dt=dt, **args)
    expected = np.linalg.solve(diagonal * np.eye(len(old)) - dt * matrix, rhs)
    np.testing.assert_allclose(actual, expected, rtol=3e-13, atol=2e-12)
    residual = (diagonal * np.eye(len(old)) - dt * matrix) @ actual - rhs
    assert np.linalg.norm(residual, np.inf) / np.linalg.norm(rhs, np.inf) < 1e-13


def integrate_reference(dt, method):
    args, matrix, state = kinetics_problem(2)
    exact = expm(matrix * 2) @ state
    previous = None
    previous_dt = None
    for _ in range(round(2 / dt)):
        a, b, c = bdf_coefficients(dt, previous_dt if method == "bdf2" else None)
        rhs = b * state if previous is None else b * state + c * previous
        result = solve_precursor_blocks(rhs=rhs, diagonal=a, dt=dt, **args)
        previous, state = state, result
        previous_dt = dt
    return abs(state[0] - exact[0]) / exact[0]


def test_second_order_kinetics_converges_against_matrix_exponential():
    errors = [integrate_reference(h, "bdf2") for h in [0.1, 0.05, 0.025, 0.0125]]
    orders = np.log2(np.array(errors[:-1]) / errors[1:])
    assert np.all(orders > 1.85)
    assert errors[-1] < integrate_reference(0.0125, "backward_euler") / 20


def test_variable_step_bdf_reproduces_quadratic_derivative():
    for h, old_h in [(0.1, 0.2), (0.1, 0.1), (0.2, 0.1)]:
        a, b, c = bdf_coefficients(h, old_h)
        # y(t)=t² at t=1, its previous two time nodes.
        assert (a - b * (1 - h) ** 2 - c * (1 - h - old_h) ** 2) / h == pytest.approx(2, abs=1e-13)
    assert bdf_coefficients(0.1, None) == (1, 1, 0)
    assert bdf_coefficients(0.1, 0.01) == (1, 1, 0)


@pytest.mark.parametrize("re", [4000.0, 1e4, 1e5, 1e6, 1e8])
@pytest.mark.parametrize("relative_roughness", [0, 1e-6, 1e-4, 0.01, 0.05])
def test_turbulent_friction_satisfies_colebrook(re, relative_roughness):
    # Turbulent branch begins at 10000; use its endpoint in the transition case.
    re = max(re, 1e4)
    f = _friction_factor(re, relative_roughness * 1000, 1)
    residual = 1 / np.sqrt(f) + 2 * np.log10(relative_roughness / 3.7 + 2.51 / (re * np.sqrt(f)))
    assert abs(residual) < 1e-11


def test_exact_relaxation_and_incremental_relocation_are_time_step_independent():
    for h in [0.1, 1, 10, 100]:
        flow = 4.0
        fraction = 0.0
        relocated = 0
        for _ in range(round(100 / h)):
            flow = _relaxation_step(flow, 1, h, 20)
            new_fraction = _relaxation_step(fraction, 1, h, 90)
            relocated += 1200 * (new_fraction - fraction)
            fraction = new_fraction
        assert flow == pytest.approx(1 + 3 * np.exp(-5), rel=2e-14)
        assert relocated == pytest.approx(1200 * (1 - np.exp(-100 / 90)), rel=2e-14)
