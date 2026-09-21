from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .plot_config import COLOR_SCALE_CATEGORICAL, add_uncertainty_envelope
from .step3_models import Step3ExecutionBundle

_SUBPLOT_MARGIN = {"l": 60, "r": 25, "t": 90, "b": 60}
_SINGLE_MARGIN = {"l": 60, "r": 25, "t": 65, "b": 55}


def _apply_event_lines(fig: go.Figure, events: Iterable[dict[str, object]], xref: str = "x") -> None:
    for event in events:
        time_s = event.get("time_s")
        if time_s is None:
            continue
        fig.add_vline(x=float(time_s), line_dash="dot", line_color="rgba(100,116,139,0.7)")


def flux_heatmap(data: np.ndarray, title: str, x_label: str, y_label: str) -> go.Figure:
    fig = go.Figure(data=go.Heatmap(z=data, colorscale="Turbo", colorbar_title="Flux"))
    fig.update_layout(
        title=title,
        template="plotly_white",
        xaxis_title=x_label,
        yaxis_title=y_label,
        margin=_SINGLE_MARGIN,
    )
    return fig


def state_point_tradeoff(bundle: Step3ExecutionBundle) -> go.Figure:
    mc = bundle.config.monte_carlo
    particles = mc.particles_per_batch * (mc.inactive_batches + mc.active_batches)
    est_runtime = max(1.0, particles / 2.5e6)
    sp = bundle.state_point
    bars = {
        "beta-eff": sp.beta_eff,
        "prompt lifetime (s)": sp.prompt_lifetime_s,
        "shutdown margin (pcm)": sp.shutdown_margin_pcm,
    }
    errors = {
        "beta-eff": sp.beta_eff * 0.03,
        "prompt lifetime (s)": sp.prompt_lifetime_s * 0.05,
        "shutdown margin (pcm)": sp.shutdown_margin_pcm * 0.05,
    }
    # k-eff only appears when a transport solve produced it. Plotting a placeholder bar with an
    # error bar attached would assert both a value and a confidence interval that do not exist.
    if sp.keff is not None:
        bars = {"k-eff": sp.keff, **bars}
        errors = {"k-eff": (sp.keff_sigma_pcm or 0.0) * 1e-5, **errors}
    fig = make_subplots(
        rows=1,
        cols=2,
        column_widths=[0.58, 0.42],
        specs=[[{"type": "xy"}, {"type": "indicator"}]],
    )
    fig.add_trace(
        go.Bar(
            x=list(bars.keys()),
            y=list(bars.values()),
            error_y={"type": "data", "array": list(errors.values()), "visible": True, "color": "rgba(100,116,139,0.6)"},
            text=[f"{v:.4g}" for v in bars.values()],
            textposition="outside",
            marker_color=COLOR_SCALE_CATEGORICAL[0],
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Indicator(
            mode="gauge+number",
            value=est_runtime,
            title={"text": "Relative MC cost index"},
            gauge={"axis": {"range": [0, max(10.0, est_runtime * 1.25)]}},
        ),
        row=1,
        col=2,
    )
    fig.update_layout(
        title="State-point quality and Monte Carlo cost trade-off",
        template="plotly_white",
        margin=_SUBPLOT_MARGIN,
        showlegend=False,
    )
    return fig


def branch_library(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.branch_states
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=frame["fuel_temp_c"],
            y=frame["keff"],
            mode="markers",
            marker={
                "size": 10,
                "color": frame["control_insertion_frac"],
                "colorscale": "Viridis",
                "colorbar_title": "Control frac",
            },
            customdata=frame[["moderator_temp_c", "density_frac", "beta_eff"]],
            hovertemplate=(
                "Fuel T: %{x:.1f} C<br>k-eff: %{y:.5f}<br>"
                "Moderator T: %{customdata[0]:.1f} C<br>"
                "Density frac: %{customdata[1]:.3f}<br>"
                "beta-eff: %{customdata[2]:.5f}<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        title="Branch-state library and reactivity surface samples",
        template="plotly_white",
        xaxis_title="Fuel temperature (C)",
        yaxis_title="k-eff",
        margin=_SINGLE_MARGIN,
    )
    return fig


def transient_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.transient_history
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=["Power and temperatures", "Reactivity balance", "Flow, trip, and drain state"],
    )
    x = frame["time_s"]
    ci = 0

    # Row 1: Power with ±5 % envelope
    y = frame["power_frac"]
    add_uncertainty_envelope(fig, x, y * 1.05, y * 0.95, COLOR_SCALE_CATEGORICAL[ci], row=1, col=1)
    fig.add_trace(
        go.Scatter(x=x, y=y, name="Power (pu)", line={"color": COLOR_SCALE_CATEGORICAL[ci]}),
        row=1,
        col=1,
    )
    ci += 1

    # Row 1: Temperatures with ±5 % envelope
    for col_name, name in [
        ("fuel_temp_c", "Fuel temp"),
        ("moderator_temp_c", "Moderator temp"),
        ("structure_temp_c", "Structure temp"),
        ("secondary_temp_c", "Secondary temp"),
    ]:
        if col_name in frame:
            y = frame[col_name]
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            add_uncertainty_envelope(fig, x, y * 1.05, y * 0.95, color, row=1, col=1)
            fig.add_trace(go.Scatter(x=x, y=y, name=name, line={"color": color}), row=1, col=1)
            ci += 1

    # Row 2: Reactivity components (no envelope – values can be signed)
    for col_name in [c for c in frame.columns if c.startswith("rho_") and c.endswith("_pcm")]:
        color = COLOR_SCALE_CATEGORICAL[ci % 8]
        fig.add_trace(
            go.Scatter(
                x=x,
                y=frame[col_name],
                name=col_name.replace("rho_", "").replace("_pcm", "").replace("_", " "),
                line={"color": color},
            ),
            row=2,
            col=1,
        )
        ci += 1

    # Row 3: Flows with ±4 % envelope; boolean/discrete states without envelope
    flow_map = {"primary_flow_frac": "Primary flow", "secondary_flow_frac": "Secondary flow", "heat_sink_frac": "Heat sink"}
    state_map = {"trip_latched": "Trip latched", "drain_fraction": "Drain fraction"}
    for col_name, name in flow_map.items():
        if col_name in frame:
            y = frame[col_name]
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            add_uncertainty_envelope(fig, x, y * 1.04, y * 0.96, color, row=3, col=1)
            fig.add_trace(go.Scatter(x=x, y=y, name=name, line={"color": color}), row=3, col=1)
            ci += 1
    for col_name, name in state_map.items():
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            fig.add_trace(go.Scatter(x=x, y=frame[col_name], name=name, line={"color": color}), row=3, col=1)
            ci += 1

    _apply_event_lines(fig, bundle.event_log)
    fig.update_layout(
        title="Step 3 transient response dashboard",
        template="plotly_white",
        height=920,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.07, "xanchor": "center", "x": 0.5},
    )
    fig.update_yaxes(title_text="pu / °C", row=1, col=1)
    fig.update_yaxes(title_text="pcm", row=2, col=1)
    fig.update_yaxes(title_text="fraction / state", row=3, col=1)
    fig.update_xaxes(title_text="Time (s)", row=3, col=1)
    return fig


def precursor_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.precursor_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Regional precursor inventory", "Delayed groups"])
    ci = 0
    for col in [c for c in frame.columns if c.startswith("precursor_")]:
        color = COLOR_SCALE_CATEGORICAL[ci % 8]
        y = frame[col]
        add_uncertainty_envelope(fig, frame["time_s"], y * 1.10, y * 0.90, color, row=1, col=1)
        fig.add_trace(
            go.Scatter(x=frame["time_s"], y=y, name=col.replace("precursor_", "").replace("_", " "), line={"color": color}),
            row=1,
            col=1,
        )
        ci += 1
    for col in [c for c in frame.columns if c.startswith("group_")]:
        color = COLOR_SCALE_CATEGORICAL[ci % 8]
        y = frame[col]
        add_uncertainty_envelope(fig, frame["time_s"], y * 1.10, y * 0.90, color, row=1, col=2)
        fig.add_trace(
            go.Scatter(x=frame["time_s"], y=y, name=col, line={"color": color}),
            row=1,
            col=2,
        )
        ci += 1
    fig.update_layout(
        title="Delayed-neutron precursor transport dashboard",
        template="plotly_white",
        height=480,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "center", "x": 0.5},
    )
    fig.update_xaxes(title_text="Time (s)")
    fig.update_yaxes(title_text="Inventory (a.u.)")
    return fig


def chemistry_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.chemistry_history
    fig = make_subplots(
        rows=1,
        cols=2,
        subplot_titles=["Off-gas and precipitation inventories", "Poisoning and redox indicators"],
    )
    ci = 0
    for col in [
        "dissolved_noble_gas_kg",
        "holdup_noble_gas_kg",
        "dissolved_poison_kg",
        "precipitated_poison_kg",
        "precipitated_fissile_kg",
    ]:
        if col in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col]
            add_uncertainty_envelope(fig, frame["time_s"], y * 1.10, y * 0.90, color, row=1, col=1)
            fig.add_trace(
                go.Scatter(x=frame["time_s"], y=y, name=col.replace("_", " "), line={"color": color}),
                row=1,
                col=1,
            )
            ci += 1
    for col in ["xenon_poison_frac", "redox_index"]:
        if col in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            fig.add_trace(
                go.Scatter(x=frame["time_s"], y=frame[col], name=col.replace("_", " "), line={"color": color}),
                row=1,
                col=2,
            )
            ci += 1
    fig.update_layout(
        title="Chemistry, off-gas, and precipitation dashboard",
        template="plotly_white",
        height=480,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "center", "x": 0.5},
    )
    fig.update_xaxes(title_text="Time (s)")
    return fig


def depletion_dashboard(bundle: Step3ExecutionBundle) -> go.Figure:
    frame = bundle.depletion_history
    fig = make_subplots(rows=1, cols=2, subplot_titles=["Inventory evolution", "k-eff and reactivity penalty"])
    ci = 0
    inv_cols = ["fissile_equivalent_kg", "fertile_equivalent_kg", "dissolved_poison_kg", "precipitated_poison_kg", "tritium_proxy_kg"]
    for col in inv_cols:
        if col in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % 8]
            y = frame[col]
            add_uncertainty_envelope(fig, frame["time_days"], y * 1.08, y * 0.92, color, row=1, col=1)
            fig.add_trace(
                go.Scatter(x=frame["time_days"], y=y, name=col.replace("_", " "), line={"color": color}),
                row=1,
                col=1,
            )
            ci += 1
    if "estimated_keff" in frame:
        color = COLOR_SCALE_CATEGORICAL[ci % 8]
        y = frame["estimated_keff"]
        add_uncertainty_envelope(fig, frame["time_days"], y + 0.005, y - 0.005, color, row=1, col=2)
        fig.add_trace(
            go.Scatter(x=frame["time_days"], y=y, name="estimated k-eff", line={"color": color}),
            row=1,
            col=2,
        )
        ci += 1
    if "reactivity_penalty_pcm" in frame:
        color = COLOR_SCALE_CATEGORICAL[ci % 8]
        fig.add_trace(
            go.Scatter(x=frame["time_days"], y=frame["reactivity_penalty_pcm"], name="reactivity penalty pcm", line={"color": color}),
            row=1,
            col=2,
        )
        ci += 1
    fig.update_layout(
        title="Depletion and composition tracking",
        template="plotly_white",
        height=480,
        margin=_SUBPLOT_MARGIN,
        legend={"orientation": "h", "yanchor": "top", "y": -0.12, "xanchor": "center", "x": 0.5},
    )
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
