"""Reproducible numerical comparisons used by report tables and figures."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from msr_em import synthesize_design
from msr_em.cad import PlantAssembly
from msr_em.step3_engine import THERMAL_BETA, THERMAL_LAMBDA, _precursor_equilibrium, refine_precursor_regions
from msr_em.step3_models import RegionSpec
from msr_em.step4_engine import G_M_S2, _friction_factor, _natural_circulation_flow, _regime, synthesize_step4_basis
from msr_scope_v1 import ScopeV1, build_default_scope


@lru_cache(maxsize=4)
def cad_case(detail: str) -> PlantAssembly:
    package = synthesize_design(ScopeV1.model_validate(build_default_scope()), detail)
    return PlantAssembly.from_package(package, segments=24)


@lru_cache(maxsize=1)
def precursor_convergence() -> list[dict[str, float]]:
    core_time = external_time = 1.8
    decay, beta, prompt = THERMAL_LAMBDA, THERMAL_BETA, 3.5e-4
    reference = 1 - (-np.expm1(-decay * core_time)) / (decay * core_time) * (-np.expm1(-decay * external_time)) / (
        -np.expm1(-decay * (core_time + external_time))
    )
    physical = [
        RegionSpec(region_id="core", label="Core", salt_volume_m3=1.0, residence_time_s=core_time, importance_weight=1.0, is_core=True),
        RegionSpec(region_id="loop", label="External loop", salt_volume_m3=1.0, residence_time_s=external_time, importance_weight=0.0),
    ]
    rows = []
    for count in (1, 2, 4, 8, 16):
        cells = refine_precursor_regions(physical, count)
        inventory, source = _precursor_equilibrium(cells, beta, decay, prompt)
        core = [i for i, c in enumerate(cells) if c.is_core]
        retention = prompt * decay * inventory[:, core].sum(axis=1) / beta
        rows.append(
            {
                "cells": float(count),
                "beta_pcm": prompt * source * 1e5,
                "reference_beta_pcm": float(np.sum(beta * reference) * 1e5),
                "maximum_group_error": float(np.max(np.abs(retention - reference))),
                "inventory_relative_error": float(np.max(np.abs(inventory.sum(axis=1) / (beta / (decay * prompt)) - 1))),
            }
        )
    return rows


@lru_cache(maxsize=1)
def natural_circulation_results() -> list[dict[str, float]]:
    scope = ScopeV1.model_validate(build_default_scope())
    basis = synthesize_step4_basis(scope, synthesize_design(scope))
    loop, props = basis.primary_loop, basis.primary_properties
    guessed_re = max(400.0, props.density_kg_m3 * 0.2 * loop.hydraulic_diameter_m / props.viscosity_pa_s)
    guessed_f = _friction_factor(guessed_re, loop.roughness_mm, loop.hydraulic_diameter_m)
    rows = []
    for delta in (1.0, 5.0, 20.0, 45.0, 100.0):
        flow = _natural_circulation_flow(loop, props, delta, 1.0)
        state = _regime(loop, props, flow, delta, 1.0)
        buoyancy = props.density_kg_m3 * G_M_S2 * props.thermal_expansion_1_k * delta * loop.elevation_change_m
        previous = (
            props.density_kg_m3
            * loop.flow_area_m2
            * np.sqrt(2 * buoyancy / (props.density_kg_m3 * max(0.6, guessed_f * loop.length_m / loop.hydraulic_diameter_m + 2.5)))
        )
        rows.append(
            {
                "delta_t_k": delta,
                "flow_kg_s": flow,
                "previous_flow_kg_s": float(previous),
                "reynolds": float(state["re"]),
                "relative_pressure_residual": abs(float(state["pressure_drop_bar"]) - float(state["buoyancy_head_bar"]))
                / float(state["buoyancy_head_bar"]),
            }
        )
    return rows


@lru_cache(maxsize=1)
def kinetics_temporal_results() -> list[dict[str, float]]:
    """A constant-coefficient circulating case with an independent matrix exponential."""
    from scipy.linalg import expm

    from msr_em.numerics.precursor import bdf_coefficients, solve_precursor_blocks
    from msr_em.step3_engine import _advection_operator

    regions = refine_precursor_regions(
        [
            RegionSpec(region_id="core", label="Core", salt_volume_m3=1.0, residence_time_s=1.8, importance_weight=1, is_core=True),
            RegionSpec(region_id="loop", label="Loop", salt_volume_m3=1.0, residence_time_s=1.8, importance_weight=0),
        ],
        2,
    )
    n = len(regions)
    prompt = 3.5e-4
    production = np.array([0.5, 0.5, 0, 0])
    importance = np.array([1.0, 1.0, 0, 0])
    inventory, source = _precursor_equilibrium(regions, THERMAL_BETA, THERMAL_LAMBDA, prompt)
    advection = _advection_operator(regions)
    matrix = np.zeros((1 + 6 * n, 1 + 6 * n))
    matrix[0, 0] = (1e-4 - prompt * source) / prompt
    for g in range(6):
        block = slice(1 + g * n, 1 + (g + 1) * n)
        matrix[block, block] = advection - THERMAL_LAMBDA[g] * np.eye(n)
        matrix[block, 0] = THERMAL_BETA[g] / prompt * production
        matrix[0, block] = THERMAL_LAMBDA[g] * importance
    initial = np.r_[1.0, inventory.ravel()]
    reference = expm(2 * matrix) @ initial
    args = {
        "prompt_rate": matrix[0, 0],
        "beta": THERMAL_BETA,
        "decay": THERMAL_LAMBDA,
        "prompt_lifetime": prompt,
        "production": production,
        "importance": importance,
        "advection": advection,
    }
    rows = []
    for h in [0.2, 0.1, 0.05, 0.025, 0.0125]:
        row = {"dt_s": h, "reference_power": float(reference[0])}
        for method in ["backward_euler", "bdf2"]:
            y = initial.copy()
            previous = None
            previous_dt = None
            for _ in range(round(2 / h)):
                a, b, c = bdf_coefficients(h, previous_dt if method == "bdf2" else None)
                rhs = b * y if previous is None else b * y + c * previous
                new = solve_precursor_blocks(rhs=rhs, diagonal=a, dt=h, **args)
                previous, y = y, new
                previous_dt = h
            row[method + "_power"] = float(y[0])
            row[method + "_error"] = abs(float(y[0] / reference[0] - 1))
        rows.append(row)
    return rows


@lru_cache(maxsize=1)
def friction_results() -> list[dict[str, float]]:
    rows = []
    for roughness in [0.0, 1e-5, 1e-3, 0.01]:
        for reynolds in [1e4, 1e5, 1e6, 1e7]:
            factor = _friction_factor(reynolds, 1000 * roughness, 1.0)
            approximate = (-1.8 * np.log10(6.9 / reynolds + (roughness / 3.7) ** 1.11)) ** -2
            residual = 1 / np.sqrt(factor) + 2 * np.log10(roughness / 3.7 + 2.51 / (reynolds * np.sqrt(factor)))
            rows.append(
                {
                    "reynolds": reynolds,
                    "roughness": roughness,
                    "factor": factor,
                    "haaland_factor": float(approximate),
                    "relative_difference": float(approximate / factor - 1),
                    "residual": abs(float(residual)),
                }
            )
    return rows


@lru_cache(maxsize=1)
def relocation_results() -> list[dict[str, float]]:
    from msr_em.step4_engine import _relaxation_step

    rows = []
    mass, cp, delta, period = 1200.0, 2000.0, 100.0, 90.0
    exact_fraction = 1 - np.exp(-100 / period)
    for h in [0.1, 1.0, 5.0, 10.0, 20.0]:
        fraction = energy = legacy_energy = 0.0
        for _ in range(round(100 / h)):
            new = _relaxation_step(fraction, 1.0, h, period)
            energy += mass * (new - fraction) * cp * delta / 1e6
            legacy_energy += mass * new * cp * delta / 1e6
            fraction = new
        rows.append(
            {
                "dt_s": h,
                "mass_kg": mass * fraction,
                "energy_mj": energy,
                "exact_energy_mj": float(mass * exact_fraction * cp * delta / 1e6),
                "cumulative_fraction_energy_mj": legacy_energy,
            }
        )
    return rows
