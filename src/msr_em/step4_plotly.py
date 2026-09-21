from __future__ import annotations

from collections.abc import Iterable

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .plot_config import COLOR_SCALE_CATEGORICAL, add_uncertainty_envelope
from .step4_models import Step4ExecutionBundle

_SUBPLOT_MARGIN = {"l": 60, "r": 25, "t": 90, "b": 60}
_SINGLE_MARGIN = {"l": 60, "r": 25, "t": 65, "b": 55}


def _apply_event_lines(fig: go.Figure, events: Iterable[dict[str, object]]) -> None:
    for event in events:
        time_s = event.get("time_s")
        if time_s is None:
            continue
        fig.add_vline(x=float(time_s), line_dash="dot", line_color="rgba(100,116,139,0.7)")


def thermal_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.thermal_history
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=[
            "Core, structure, and drain temperatures",
            "Loop temperatures",
            "Flows, availability, and demand",
        ],
    )
    x = frame["time_s"]
    ci = 0

    # Row 1: Core and structural temps with ±5 % envelope
    for col_name, name in [
        ("core_temp_c", "Core salt"),
        ("graphite_temp_c", "Graphite"),
        ("vessel_temp_c", "Vessel"),
        ("drain_tank_temp_c", "Drain tank"),
        ("freeze_plug_temp_c", "Freeze plug"),
    ]:
        if col_name in frame:
            y = frame[col_name]
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            add_uncertainty_envelope(fig, x, y * 1.05, y * 0.95, color, row=1, col=1)
            fig.add_trace(go.Scatter(x=x, y=y, name=name, line={"color": color}), row=1, col=1)
            ci += 1

    # Row 2: Loop temperatures with ±4 % envelope
    for col_name, name in [
        ("primary_hot_temp_c", "Primary hot"),
        ("primary_cold_temp_c", "Primary cold"),
        ("intermediate_hot_temp_c", "Intermediate hot"),
        ("intermediate_cold_temp_c", "Intermediate cold"),
        ("bop_hot_temp_c", "BOP hot"),
        ("bop_cold_temp_c", "BOP cold"),
    ]:
        if col_name in frame:
            y = frame[col_name]
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            add_uncertainty_envelope(fig, x, y * 1.04, y * 0.96, color, row=2, col=1)
            fig.add_trace(go.Scatter(x=x, y=y, name=name, line={"color": color}), row=2, col=1)
            ci += 1

    # Row 3: Flows with ±4 % envelope; availability fractions without envelope
    flow_cols = {
        "primary_flow_kg_s": "Primary flow",
        "intermediate_flow_kg_s": "Intermediate flow",
        "secondary_flow_kg_s": "Secondary flow",
    }
    frac_cols = {"demand_frac": "Demand", "pump_availability": "Pump availability", "sink_availability": "Sink availability"}
    for col_name, name in flow_cols.items():
        if col_name in frame:
            y = frame[col_name]
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            add_uncertainty_envelope(fig, x, y * 1.04, y * 0.96, color, row=3, col=1)
            fig.add_trace(go.Scatter(x=x, y=y, name=name, line={"color": color}), row=3, col=1)
            ci += 1
    for col_name, name in frac_cols.items():
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            fig.add_trace(go.Scatter(x=x, y=frame[col_name], name=name, line={"color": color}), row=3, col=1)
            ci += 1

    _apply_event_lines(fig, bundle.event_log)
    fig.update_layout(
        title="Step 4 thermal-hydraulic response dashboard",
        template="plotly_white",
        height=940,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.07, "xanchor": "center", "x": 0.5},
    )
    fig.update_yaxes(title_text="Temperature (°C)", row=1, col=1)
    fig.update_yaxes(title_text="Temperature (°C)", row=2, col=1)
    fig.update_yaxes(title_text="kg/s or fraction", row=3, col=1)
    fig.update_xaxes(title_text="Time (s)", row=3, col=1)
    return fig


def regime_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.regime_history
    fig = make_subplots(
        rows=1,
        cols=2,
        subplot_titles=["Reynolds–Richardson trajectory", "Nusselt and hydraulic indicators"],
    )
    fig.add_trace(
        go.Scatter(
            x=frame["primary_re"],
            y=frame["primary_ri"],
            mode="markers+lines",
            marker={"color": frame["time_s"], "colorscale": "Viridis", "colorbar_title": "Time (s)"},
            name="Primary trajectory",
            hovertemplate="Re: %{x:.1f}<br>Ri: %{y:.3g}<extra></extra>",
        ),
        row=1,
        col=1,
    )
    ci = 0
    for col_name, name in [
        ("primary_nu", "Primary Nu"),
        ("secondary_nu", "Secondary Nu"),
        ("primary_pressure_drop_bar", "Primary dP"),
        ("primary_buoyancy_head_bar", "Primary buoyancy head"),
    ]:
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col_name]
            add_uncertainty_envelope(fig, frame["time_s"], y * 1.05, y * 0.95, color, row=1, col=2)
            fig.add_trace(go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color}), row=1, col=2)
            ci += 1
    fig.update_xaxes(type="log", title_text="Reynolds number", row=1, col=1)
    fig.update_yaxes(type="log", title_text="Richardson number", row=1, col=1)
    fig.update_xaxes(title_text="Time (s)", row=1, col=2)
    fig.update_layout(
        title="Low-Prandtl regime and hydraulic indicators",
        template="plotly_white",
        height=480,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "center", "x": 0.5},
    )
    return fig


def phase_change_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.thermal_history
    fig = make_subplots(
        rows=1,
        cols=2,
        subplot_titles=["Freeze plug and line state", "Drain progression and tank response"],
    )
    ci = 0
    plug_cols = {
        "freeze_plug_temp_c": "Freeze plug temp",
        "freeze_plug_liquid_frac": "Freeze plug liquid frac",
        "line_solid_frac": "Line solid frac",
    }
    drain_cols = {"drain_frac": "Drain fraction", "drain_tank_temp_c": "Drain tank temp", "drain_open": "Drain open"}
    for col_name, name in plug_cols.items():
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col_name]
            if col_name == "freeze_plug_temp_c":
                add_uncertainty_envelope(fig, frame["time_s"], y * 1.05, y * 0.95, color, row=1, col=1)
            fig.add_trace(go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color}), row=1, col=1)
            ci += 1
    for col_name, name in drain_cols.items():
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col_name]
            if col_name == "drain_tank_temp_c":
                add_uncertainty_envelope(fig, frame["time_s"], y * 1.05, y * 0.95, color, row=1, col=2)
            fig.add_trace(go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color}), row=1, col=2)
            ci += 1
    fig.update_layout(
        title="Solidification, melting, and drain transient dashboard",
        template="plotly_white",
        height=480,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "center", "x": 0.5},
    )
    fig.update_xaxes(title_text="Time (s)")
    return fig


def mechanical_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.mechanics_history
    fig = make_subplots(
        rows=1,
        cols=2,
        subplot_titles=["Stress screening", "Usage and damage accumulation"],
    )
    ci = 0
    stress_cols = {"vessel_stress_mpa": "Vessel stress", "hx_stress_mpa": "HX stress", "graphite_stress_mpa": "Graphite stress"}
    usage_cols = {
        "vessel_usage_ratio": "Vessel usage",
        "hx_usage_ratio": "HX usage",
        "graphite_usage_ratio": "Graphite usage",
        "vessel_creep_usage": "Vessel creep",
        "hx_creep_usage": "HX creep",
        "graphite_damage_proxy": "Graphite damage",
    }
    for col_name, name in stress_cols.items():
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col_name]
            add_uncertainty_envelope(fig, frame["time_s"], y * 1.15, y * 0.85, color, row=1, col=1)
            fig.add_trace(go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color}), row=1, col=1)
            ci += 1
    fig.add_hline(y=1.0, row=1, col=2, line_dash="dash", line_color="#dc2626")
    for col_name, name in usage_cols.items():
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col_name]
            add_uncertainty_envelope(fig, frame["time_s"], y * 1.10, y * 0.90, color, row=1, col=2)
            fig.add_trace(go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color}), row=1, col=2)
            ci += 1
    fig.update_layout(
        title="Thermal-mechanical screening dashboard",
        template="plotly_white",
        height=480,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "center", "x": 0.5},
    )
    fig.update_xaxes(title_text="Time (s)")
    fig.update_yaxes(title_text="MPa", row=1, col=1)
    fig.update_yaxes(title_text="Usage / damage", row=1, col=2)
    return fig


def energy_dashboard(bundle: Step4ExecutionBundle) -> go.Figure:
    frame = bundle.energy_history
    fig = go.Figure()
    ci = 0
    for col in [
        "q_core_gen_mw",
        "q_primary_to_intermediate_mw",
        "q_intermediate_to_bop_mw",
        "q_bop_to_sink_mw",
        "q_vessel_to_ambient_mw",
        "q_drain_to_ambient_mw",
        "energy_imbalance_mw",
    ]:
        if col in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col]
            if col != "energy_imbalance_mw":
                add_uncertainty_envelope(fig, frame["time_s"], y * 1.05, y * 0.95, color)
            fig.add_trace(go.Scatter(x=frame["time_s"], y=y, name=col.replace("_", " "), line={"color": color}))
            ci += 1
    fig.update_layout(
        title="Heat-path and energy-balance ledger",
        template="plotly_white",
        height=440,
        margin=_SINGLE_MARGIN,
        xaxis_title="Time (s)",
        yaxis_title="Power (MW)",
        legend={"orientation": "h", "yanchor": "top", "y": -0.14, "xanchor": "center", "x": 0.5},
    )
    return fig


def figures_for_bundle(bundle: Step4ExecutionBundle) -> dict[str, go.Figure]:
    return {
        "thermal_dashboard": thermal_dashboard(bundle),
        "regime_dashboard": regime_dashboard(bundle),
        "phase_change_dashboard": phase_change_dashboard(bundle),
        "mechanical_dashboard": mechanical_dashboard(bundle),
        "energy_dashboard": energy_dashboard(bundle),
    }
