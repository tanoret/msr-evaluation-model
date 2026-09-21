from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .step3_models import Step3ExecutionBundle


def _new_figure() -> tuple[plt.Figure, plt.Axes]:
    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    fig.tight_layout()
    return fig, ax


def snapshot_figure(snapshot: np.ndarray, title: str, xlabel: str, ylabel: str) -> plt.Figure:
    fig, ax = _new_figure()
    image = ax.imshow(snapshot, aspect="auto", origin="lower")
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    cbar = fig.colorbar(image, ax=ax)
    cbar.set_label("Neutron flux surrogate")
    fig.tight_layout()
    return fig


def plot_radial_flux_map(flux_map: np.ndarray) -> plt.Figure:
    return snapshot_figure(flux_map, "Radial mid-plane neutron flux map", "x mesh index", "y mesh index")


def plot_axial_flux_map(axial_map: np.ndarray) -> plt.Figure:
    return snapshot_figure(axial_map, "Axial cross-section neutron flux map", "radial mesh index", "axial mesh index")


def plot_depletion_history(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    x = frame["time_days"]
    inventory_cols = [col for col in frame.columns if col.endswith("_kg") and col != "tritium_proxy_kg"]
    for col in inventory_cols[:6]:
        ax.plot(x, frame[col], label=col.replace("_", " "))
    ax.set_title("Depletion and inventory evolution")
    ax.set_xlabel("Time (days)")
    ax.set_ylabel("Inventory (kg)")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_depletion_keff(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    ax.plot(frame["time_days"], frame["estimated_keff"])
    ax.set_title("Estimated multiplication factor during depletion")
    ax.set_xlabel("Time (days)")
    ax.set_ylabel("Estimated k-eff")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_power_and_temperatures(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    ax.plot(frame["time_s"], frame["power_frac"], label="power (pu)")
    ax.plot(frame["time_s"], frame["fuel_temp_c"], label="fuel temp (C)")
    ax.plot(frame["time_s"], frame["moderator_temp_c"], label="moderator temp (C)")
    ax.plot(frame["time_s"], frame["structure_temp_c"], label="structure temp (C)")
    ax.plot(frame["time_s"], frame["secondary_temp_c"], label="secondary temp (C)")
    ax.set_title("Power and temperatures during transient")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Response")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_reactivity_breakdown(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    rho_cols = [col for col in frame.columns if col.startswith("rho_") and col != "rho_total_pcm"]
    for col in rho_cols:
        ax.plot(frame["time_s"], frame[col], label=col.replace("rho_", "").replace("_pcm", ""))
    if "rho_total_pcm" in frame.columns:
        ax.plot(frame["time_s"], frame["rho_total_pcm"], label="total")
    ax.set_title("Reactivity component breakdown")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Reactivity (pcm)")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_precursor_regions(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    cols = [col for col in frame.columns if col.startswith("precursor_")]
    for col in cols:
        ax.plot(frame["time_s"], frame[col], label=col.replace("precursor_", ""))
    ax.set_title("Delayed-neutron precursor inventory by region")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Precursor inventory (a.u.)")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_precursor_groups(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    cols = [col for col in frame.columns if col.startswith("group_")]
    for col in cols:
        ax.plot(frame["time_s"], frame[col], label=col)
    ax.set_title("Delayed-neutron precursor inventory by group")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Precursor inventory (a.u.)")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_chemistry_history(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    for col in [
        "dissolved_noble_gas_kg",
        "holdup_noble_gas_kg",
        "dissolved_poison_kg",
        "precipitated_poison_kg",
        "precipitated_fissile_kg",
    ]:
        if col in frame.columns:
            ax.plot(frame["time_s"], frame[col], label=col.replace("_", " "))
    ax.set_title("Off-gas and precipitation chemistry response")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Inventory (kg)")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_poison_and_redox(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    if "xenon_poison_frac" in frame.columns:
        ax.plot(frame["time_s"], frame["xenon_poison_frac"], label="xenon poison fraction")
    if "redox_index" in frame.columns:
        ax.plot(frame["time_s"], frame["redox_index"], label="redox index")
    ax.set_title("Poisoning and redox indicators")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Index / fraction")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_flow_and_trip_state(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    ax.plot(frame["time_s"], frame["primary_flow_frac"], label="primary flow")
    ax.plot(frame["time_s"], frame["secondary_flow_frac"], label="secondary flow")
    ax.plot(frame["time_s"], frame["heat_sink_frac"], label="heat sink")
    ax.plot(frame["time_s"], frame["trip_latched"], label="trip latched")
    ax.plot(frame["time_s"], frame["drain_open"], label="drain open")
    ax.plot(frame["time_s"], frame["drain_fraction"], label="drain fraction")
    ax.set_title("Flow state, trip state, and drain progression")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Fraction / state")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_branch_library(frame: pd.DataFrame) -> plt.Figure | None:
    if frame.empty:
        return None
    fig, ax = _new_figure()
    ax.scatter(frame["fuel_temp_c"], frame["keff"], s=18)
    ax.set_title("Branch-state library: k-eff versus fuel temperature")
    ax.set_xlabel("Fuel temperature (C)")
    ax.set_ylabel("k-eff")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def plot_uncertainty_summary(bundle: Step3ExecutionBundle) -> plt.Figure:
    fig, ax = _new_figure()
    sp = bundle.state_point
    x = ["beta-eff", "prompt lifetime"]
    y = [sp.beta_eff, sp.prompt_lifetime_s]
    err = [sp.beta_eff * 0.03, sp.prompt_lifetime_s * 0.05]
    # k-eff is omitted rather than zero-filled when no transport solve produced it; an error bar on
    # an absent value would be a confidence interval around nothing.
    if sp.keff is not None:
        x.insert(0, "k-eff")
        y.insert(0, sp.keff)
        err.insert(0, (sp.keff_sigma_pcm or 0.0) * 1.0e-5)
    ax.bar(x, y, yerr=err, capsize=4)
    ax.set_title("State-point uncertainty summary")
    ax.set_ylabel("Value")
    ax.grid(True, axis="y", alpha=0.25)
    fig.tight_layout()
    return fig


def figures_for_bundle(bundle: Step3ExecutionBundle) -> dict[str, plt.Figure]:
    figures: dict[str, plt.Figure] = {
        "radial_flux": plot_radial_flux_map(np.asarray(bundle.radial_flux_map)),
        "axial_flux": plot_axial_flux_map(np.asarray(bundle.axial_flux_map)),
        "branch_library": plot_branch_library(bundle.branch_states),
        "power_and_temperatures": plot_power_and_temperatures(bundle.transient_history),
        "reactivity_breakdown": plot_reactivity_breakdown(bundle.transient_history),
        "flow_and_trip": plot_flow_and_trip_state(bundle.transient_history),
        "precursor_regions": plot_precursor_regions(bundle.precursor_history),
        "precursor_groups": plot_precursor_groups(bundle.precursor_history),
        "chemistry": plot_chemistry_history(bundle.chemistry_history),
        "poison_and_redox": plot_poison_and_redox(bundle.chemistry_history),
        "uncertainty": plot_uncertainty_summary(bundle),
    }
    depletion_fig = plot_depletion_history(bundle.depletion_history)
    if depletion_fig is not None:
        figures["depletion_inventory"] = depletion_fig
    depletion_keff_fig = plot_depletion_keff(bundle.depletion_history)
    if depletion_keff_fig is not None:
        figures["depletion_keff"] = depletion_keff_fig
    for key, array in bundle.flux_snapshots.items():
        xlabel = "x mesh index"
        ylabel = "y mesh index"
        title = f"Flux snapshot {key.replace('_', ' ')}"
        if key.endswith("_axial"):
            xlabel = "radial mesh index"
            ylabel = "axial mesh index"
        figures[f"snapshot_{key}"] = snapshot_figure(np.asarray(array), title, xlabel, ylabel)
    return figures
