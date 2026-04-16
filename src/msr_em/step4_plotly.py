from __future__ import annotations

from typing import Iterable

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .step4_models import Step4ExecutionBundle


def _apply_event_lines(fig: go.Figure, events: Iterable[dict[str, object]]) -> None:
    for event in events:
        time_s = event.get("time_s")
        if time_s is None:
            continue
        fig.add_vline(x=float(time_s), line_dash="dot", line_color="rgba(100,116,139,0.7)")


def thermal_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.thermal_history
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06, subplot_titles=["Core, structure, and drain temperatures", "Loop temperatures", "Flows, availability, and demand"])
    for col, name in [("core_temp_c", "Core salt"), ("graphite_temp_c", "Graphite"), ("vessel_temp_c", "Vessel"), ("drain_tank_temp_c", "Drain tank"), ("freeze_plug_temp_c", "Freeze plug")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=1)
    for col, name in [("primary_hot_temp_c", "Primary hot"), ("primary_cold_temp_c", "Primary cold"), ("intermediate_hot_temp_c", "Intermediate hot"), ("intermediate_cold_temp_c", "Intermediate cold"), ("bop_hot_temp_c", "BOP hot"), ("bop_cold_temp_c", "BOP cold")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=2, col=1)
    for col, name in [("primary_flow_kg_s", "Primary flow"), ("intermediate_flow_kg_s", "Intermediate flow"), ("secondary_flow_kg_s", "Secondary flow"), ("demand_frac", "Demand"), ("pump_availability", "Pump availability"), ("sink_availability", "Sink availability")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=3, col=1)
    _apply_event_lines(fig, bundle.event_log)
    fig.update_layout(title="Step 4 thermal-hydraulic response dashboard", template="plotly_white", height=920, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_yaxes(title_text="Temperature (C)", row=1, col=1)
    fig.update_yaxes(title_text="Temperature (C)", row=2, col=1)
    fig.update_yaxes(title_text="kg/s or fraction", row=3, col=1)
    fig.update_xaxes(title_text="Time (s)", row=3, col=1)
    return fig


def regime_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.regime_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Reynolds–Richardson trajectory", "Nusselt and hydraulic indicators"])
    fig.add_trace(go.Scatter(x=frame["primary_re"], y=frame["primary_ri"], mode="markers+lines", marker=dict(color=frame["time_s"], colorscale="Viridis", colorbar_title="Time (s)"), name="Primary trajectory", hovertemplate="Re: %{x:.1f}<br>Ri: %{y:.3g}<extra></extra>"), row=1, col=1)
    for col, name in [("primary_nu", "Primary Nu"), ("secondary_nu", "Secondary Nu"), ("primary_pressure_drop_bar", "Primary dP"), ("primary_buoyancy_head_bar", "Primary buoyancy head")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=2)
    fig.update_xaxes(type="log", title_text="Reynolds number", row=1, col=1)
    fig.update_yaxes(type="log", title_text="Richardson number", row=1, col=1)
    fig.update_xaxes(title_text="Time (s)", row=1, col=2)
    fig.update_layout(title="Low-Prandtl regime and hydraulic indicators", template="plotly_white", height=460, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    return fig


def phase_change_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.thermal_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Freeze plug and line state", "Drain progression and tank response"])
    for col, name in [("freeze_plug_temp_c", "Freeze plug temp"), ("freeze_plug_liquid_frac", "Freeze plug liquid frac"), ("line_solid_frac", "Line solid frac")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=1)
    for col, name in [("drain_frac", "Drain fraction"), ("drain_tank_temp_c", "Drain tank temp"), ("drain_open", "Drain open")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=2)
    fig.update_layout(title="Solidification, melting, and drain transient dashboard", template="plotly_white", height=460, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_xaxes(title_text="Time (s)")
    return fig


def mechanical_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.mechanics_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Stress screening", "Usage and damage accumulation"])
    for col, name in [("vessel_stress_mpa", "Vessel stress"), ("hx_stress_mpa", "HX stress"), ("graphite_stress_mpa", "Graphite stress")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=1)
    fig.add_hline(y=1.0, row=1, col=2, line_dash="dash", line_color="#dc2626")
    for col, name in [("vessel_usage_ratio", "Vessel usage"), ("hx_usage_ratio", "HX usage"), ("graphite_usage_ratio", "Graphite usage"), ("vessel_creep_usage", "Vessel creep"), ("hx_creep_usage", "HX creep"), ("graphite_damage_proxy", "Graphite damage")]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=name), row=1, col=2)
    fig.update_layout(title="Thermal-mechanical screening dashboard", template="plotly_white", height=460, margin=dict(l=10, r=10, t=45, b=10), legend=dict(orientation="h"))
    fig.update_xaxes(title_text="Time (s)")
    fig.update_yaxes(title_text="MPa", row=1, col=1)
    fig.update_yaxes(title_text="Usage / damage", row=1, col=2)
    return fig


def energy_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.energy_history
    fig = go.Figure()
    for col in ["q_core_gen_mw", "q_primary_to_intermediate_mw", "q_intermediate_to_bop_mw", "q_bop_to_sink_mw", "q_vessel_to_ambient_mw", "q_drain_to_ambient_mw", "energy_imbalance_mw"]:
        if col in frame:
            fig.add_trace(go.Scatter(x=frame["time_s"], y=frame[col], name=col.replace("_", " ")))
    fig.update_layout(title="Heat-path and energy-balance ledger", template="plotly_white", height=420, margin=dict(l=10, r=10, t=45, b=10), xaxis_title="Time (s)", yaxis_title="Power (MW)", legend=dict(orientation="h"))
    return fig


def figures_for_bundle(bundle: Step4ExecutionBundle) -> dict[str, go.Figure]:
    return {
        "thermal_dashboard": thermal_dashboard(bundle),
        "regime_dashboard": regime_dashboard(bundle),
        "phase_change_dashboard": phase_change_dashboard(bundle),
        "mechanical_dashboard": mechanical_dashboard(bundle),
        "energy_dashboard": energy_dashboard(bundle),
    }
