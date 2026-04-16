from __future__ import annotations

from typing import Iterable

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .step3_models import Step3ExecutionBundle


def _apply_event_lines(fig: go.Figure, events: Iterable[dict[str, object]], xref: str = "x") -> None:
    for event in events:
        time_s = event.get("time_s")
        if time_s is None:
            continue
        fig.add_vline(x=float(time_s), line_dash="dot", line_color="rgba(100,116,139,0.7)")


def flux_heatmap(data: np.ndarray, title: str, x_label: str, y_label: str) -> go.Figure:
    fig = go.Figure(data=go.Heatmap(z=data, colorscale="Turbo", colorbar_title="Flux"))
    fig.update_layout(title=title, template="plotly_white", xaxis_title=x_label, yaxis_title=y_label, margin=dict(l=10, r=10, t=45, b=10))
    return fig


def state_point_tradeoff(bundle: Step3ExecutionBundle) -> go.Figure:
    mc = bundle.config.monte_carlo
    particles = mc.particles_per_batch * (mc.inactive_batches + mc.active_batches)
    est_runtime = max(1.0, particles / 2.5e6)
    bars = {
        "k-eff": bundle.state_point.keff,
        "beta-eff": bundle.state_point.beta_eff,
        "prompt lifetime (s)": bundle.state_point.prompt_lifetime_s,
        "shutdown margin (pcm)": bundle.state_point.shutdown_margin_pcm,
    }
    fig = make_subplots(rows=1, cols=2, column_widths=[0.58, 0.42], specs=[[{"type": "xy"}, {"type": "indicator"}]])
    fig.add_trace(go.Bar(x=list(bars.keys()), y=list(bars.values()), text=[f"{v:.4g}" for v in bars.values()], textposition="outside"), row=1, col=1)
    fig.add_trace(go.Indicator(mode="gauge+number", value=est_runtime, title={"text": "Relative MC cost index"}, gauge={"axis": {"range": [0, max(10.0, est_runtime * 1.25)]}}), row=1, col=2)
    fig.update_layout(title="State-point quality and Monte Carlo cost trade-off", template="plotly_white", margin=dict(l=10, r=10, t=45, b=10), showlegend=False)
    return fig


def branch_library(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.branch_states
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=frame["fuel_temp_c"], y=frame["keff"], mode="markers", marker=dict(size=10, color=frame["control_insertion_frac"], colorscale="Viridis", colorbar_title="Control frac"), customdata=frame[["moderator_temp_c", "density_frac", "beta_eff"]], hovertemplate="Fuel T: %{x:.1f} C<br>k-eff: %{y:.5f}<br>Moderator T: %{customdata[0]:.1f} C<br>Density frac: %{customdata[1]:.3f}<br>beta-eff: %{customdata[2]:.5f}<extra></extra>"))
    fig.update_layout(title="Branch-state library and reactivity surface samples", template="plotly_white", xaxis_title="Fuel temperature (C)", yaxis_title="k-eff", margin=dict(l=10, r=10, t=45, b=10))
    return fig


def transient_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.transient_history
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06, subplot_titles=["Power and temperatures", "Reactivity balance", "Flow, trip, and drain state"])
    fig.add_trace(go.Scatter(x=frame["time_s"], y=frame["power_frac"], name="Power (pu)"), row=1, col=1)
    for col, name in [("fuel_temp_c", "Fuel temp"), ("moderator_temp_c", "Moderator temp"), ("structure_temp_c", "Structure temp"), ("secondary_temp_c", "Secondary temp")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=1)
    for col in [c for c in frame.columns if c.startswith("rho_") and c.endswith("_pcm")]:
        fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=col.replace("rho_", "").replace("_pcm", "").replace("_", " ")), row=2, col=1)
    for col, name in [("primary_flow_frac", "Primary flow"), ("secondary_flow_frac", "Secondary flow"), ("heat_sink_frac", "Heat sink"), ("trip_latched", "Trip latched"), ("drain_fraction", "Drain fraction")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=3, col=1)
    _apply_event_lines(fig, bundle.event_log)
    fig.update_layout(title="Step 3 transient response dashboard", template="plotly_white", height=900, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_yaxes(title_text="pu / C", row=1, col=1)
    fig.update_yaxes(title_text="pcm", row=2, col=1)
    fig.update_yaxes(title_text="fraction / state", row=3, col=1)
    fig.update_xaxes(title_text="Time (s)", row=3, col=1)
    return fig


def precursor_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.precursor_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Regional precursor inventory", "Delayed groups"]) 
    for col in [c for c in frame.columns if c.startswith("precursor_")]:
        fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=col.replace("precursor_", "").replace("_", " ")), row=1, col=1)
    for col in [c for c in frame.columns if c.startswith("group_")]:
        fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=col), row=1, col=2)
    fig.update_layout(title="Delayed-neutron precursor transport dashboard", template="plotly_white", height=460, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_xaxes(title_text="Time (s)")
    fig.update_yaxes(title_text="Inventory (a.u.)")
    return fig


def chemistry_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.chemistry_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Off-gas and precipitation inventories", "Poisoning and redox indicators"])
    for col in ["dissolved_noble_gas_kg", "holdup_noble_gas_kg", "dissolved_poison_kg", "precipitated_poison_kg", "precipitated_fissile_kg"]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=col.replace("_", " ")), row=1, col=1)
    for col in ["xenon_poison_frac", "redox_index"]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=col.replace("_", " ")), row=1, col=2)
    fig.update_layout(title="Chemistry, off-gas, and precipitation dashboard", template="plotly_white", height=460, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_xaxes(title_text="Time (s)")
    return fig


def depletion_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.depletion_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Inventory evolution", "k-eff and reactivity penalty"]) 
    for col in ["fissile_equivalent_kg", "fertile_equivalent_kg", "dissolved_poison_kg", "precipitated_poison_kg", "tritium_proxy_kg"]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_days"], y=frame[col], name=col.replace("_", " ")), row=1, col=1)
    if "estimated_keff" in frame:
        fig.add_trace(go.Scatter(x=frame["time_days"], y=frame["estimated_keff"], name="estimated k-eff"), row=1, col=2)
    if "reactivity_penalty_pcm" in frame:
        fig.add_trace(go.Scatter(x=frame["time_days"], y=frame["reactivity_penalty_pcm"], name="reactivity penalty pcm"), row=1, col=2)
    fig.update_layout(title="Depletion and composition tracking", template="plotly_white", height=460, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_xaxes(title_text="Time (days)")
    return fig


def figures_for_bundle(bundle: Step3ExecutionBundle) -> dict[str, go.Figure]:
    figures = {
        "radial_flux": flux_heatmap(np.asarray(bundle.radial_flux_map), "Radial mid-plane flux map", "x mesh", "y mesh"),
        "axial_flux": flux_heatmap(np.asarray(bundle.axial_flux_map), "Axial flux map", "radial mesh", "axial mesh"),
        "state_point_tradeoff": state_point_tradeoff(bundle),
        "branch_library": branch_library(bundle),
        "transient_dashboard": transient_dashboard(bundle),
        "precursor_dashboard": precursor_dashboard(bundle),
        "chemistry_dashboard": chemistry_dashboard(bundle),
        "depletion_dashboard": depletion_dashboard(bundle),
    }
    return figures
