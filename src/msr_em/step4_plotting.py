from __future__ import annotations

from typing import Any

import matplotlib.pyplot as plt
import pandas as pd

from .step4_models import Step4ExecutionBundle


def _new_figure() -> tuple[plt.Figure, plt.Axes]:
    fig, ax = plt.subplots(figsize=(8.6, 4.9))
    fig.tight_layout()
    return fig, ax


def plot_loop_temperatures(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col, label in [
        ("core_temp_c", "core salt"),
        ("graphite_temp_c", "graphite"),
        ("vessel_temp_c", "vessel"),
        ("intermediate_temp_c", "intermediate"),
        ("bop_temp_c", "balance of plant"),
        ("drain_tank_temp_c", "drain tank"),
    ]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=label)
    ax.set_title("Thermal response of salts and structures")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Temperature (C)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_hot_cold_legs(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in [
        "primary_hot_temp_c",
        "primary_cold_temp_c",
        "intermediate_hot_temp_c",
        "intermediate_cold_temp_c",
        "bop_hot_temp_c",
        "bop_cold_temp_c",
    ]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Representative hot- and cold-leg temperatures")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Temperature (C)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_flows_and_availability(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in [
        "primary_flow_kg_s",
        "intermediate_flow_kg_s",
        "secondary_flow_kg_s",
        "pump_availability",
        "sink_availability",
    ]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Loop flows and availability signals")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Flow / fraction")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_regime_map(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    ax.scatter(frame["primary_re"], frame["primary_ri"], s=18)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_title("Primary-loop regime trajectory")
    ax.set_xlabel("Reynolds number")
    ax.set_ylabel("Richardson number")
    ax.grid(True, which="both", alpha=0.25)
    fig.tight_layout()
    return fig


def plot_nusselt_and_pressure(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    if "primary_nu" in frame.columns:
        ax.plot(frame["time_s"], frame["primary_nu"], label="primary Nu")
    if "secondary_nu" in frame.columns:
        ax.plot(frame["time_s"], frame["secondary_nu"], label="secondary Nu")
    if "primary_pressure_drop_bar" in frame.columns:
        ax.plot(frame["time_s"], frame["primary_pressure_drop_bar"], label="primary dp (bar)")
    if "primary_buoyancy_head_bar" in frame.columns:
        ax.plot(frame["time_s"], frame["primary_buoyancy_head_bar"], label="primary buoyancy head (bar)")
    ax.set_title("Heat-transfer and hydraulic driving indicators")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Dimensionless / bar")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_phase_change(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in ["freeze_plug_temp_c", "freeze_plug_liquid_frac", "line_solid_frac", "drain_frac"]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Phase change, plugging, and drain progression")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Temperature / fraction")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_mechanical_screening(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in ["vessel_stress_mpa", "hx_stress_mpa", "graphite_stress_mpa"]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Thermal-mechanical screening stresses")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Stress (MPa)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_usage_ratios(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in ["vessel_usage_ratio", "hx_usage_ratio", "graphite_usage_ratio"]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Stress-to-allowable usage ratios")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Usage ratio")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_energy_balance(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in [
        "q_core_gen_mw",
        "q_drain_gen_mw",
        "q_primary_to_intermediate_mw",
        "q_bop_to_sink_mw",
        "q_vessel_to_ambient_mw",
        "q_drain_to_ambient_mw",
        "energy_imbalance_mw",
    ]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Thermal power paths and balance closure")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Power (MW)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def plot_creep_and_damage(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in ["vessel_creep_usage", "hx_creep_usage", "graphite_damage_proxy"]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Accumulated creep and damage indicators")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Damage proxy")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    return fig


def figures_for_bundle(bundle: Step4ExecutionBundle) -> dict[str, plt.Figure]:
    figures: dict[str, plt.Figure] = {}
    plotting_order: list[tuple[str, Any]] = [
        ("loop_temperatures", plot_loop_temperatures(bundle.thermal_history)),
        ("hot_cold_legs", plot_hot_cold_legs(bundle.thermal_history)),
        ("flows_and_availability", plot_flows_and_availability(bundle.thermal_history)),
        ("regime_map", plot_regime_map(bundle.regime_history)),
        ("nusselt_and_pressure", plot_nusselt_and_pressure(bundle.regime_history)),
        ("phase_change", plot_phase_change(bundle.thermal_history)),
        ("mechanical_screening", plot_mechanical_screening(bundle.mechanics_history)),
        ("usage_ratios", plot_usage_ratios(bundle.mechanics_history)),
        ("energy_balance", plot_energy_balance(bundle.energy_history)),
        ("creep_and_damage", plot_creep_and_damage(bundle.mechanics_history)),
    ]
    for key, figure in plotting_order:
        if figure is not None:
            figures[key] = figure
    return figures
