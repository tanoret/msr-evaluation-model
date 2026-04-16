from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_em import (  # noqa: E402
    SimulationCaseConfig,
    build_variant_profile,
    scenario_description,
    scenario_labels,
    simulate_case,
    synthesize_design,
)
from msr_em.exports import table_to_csv  # noqa: E402
from msr_em.page_helpers import get_scope_payload, scope_badges, validate_scope_payload, validation_error_text  # noqa: E402
from msr_em.ui_theme import inject_pro_theme, render_card_grid, render_hero, render_kpi_row, render_contextual_help, render_help_box  # noqa: E402
from msr_em.plot_config import PLOTLY_CONFIG, COLOR_SCALE_CATEGORICAL, get_professional_layout  # noqa: E402
from msr_em.help_system import render_global_help_sidebar  # noqa: E402

# Inject professional theme
inject_pro_theme()

# Add global help to sidebar
render_global_help_sidebar()


def make_simulation_dashboard(frame: pd.DataFrame, events: list[dict[str, object]]) -> go.Figure:
    """Create enhanced simulation dashboard with professional styling."""
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=[
            "<b>Thermal Response</b>",
            "<b>Flow and Power</b>",
            "<b>Protection and Support Systems</b>"
        ],
    )

    # Thermal response traces
    trace_idx = 0
    for col, name in [("fuel_temp_c", "Fuel Temperature"), ("secondary_temp_c", "Secondary Temperature"), ("headspace_pressure_bar_g", "Headspace Pressure")]:
        if col in frame:
            fig.add_trace(
                go.Scatter(
                    x=frame["time_s"],
                    y=frame[col],
                    name=name,
                    line={"color": COLOR_SCALE_CATEGORICAL[trace_idx % len(COLOR_SCALE_CATEGORICAL)], "width": 2.5},
                    mode="lines",
                ),
                row=1,
                col=1,
            )
            trace_idx += 1

    # Flow and power traces
    for col, name in [("power_frac", "Power"), ("primary_flow_frac", "Primary Flow"), ("secondary_flow_frac", "Secondary Flow"), ("demand_frac", "Demand")]:
        if col in frame:
            fig.add_trace(
                go.Scatter(
                    x=frame["time_s"],
                    y=frame[col],
                    name=name,
                    line={"color": COLOR_SCALE_CATEGORICAL[trace_idx % len(COLOR_SCALE_CATEGORICAL)], "width": 2.5},
                    mode="lines",
                ),
                row=2,
                col=1,
            )
            trace_idx += 1

    # Protection system traces
    for col, name in [("trip_latched", "Trip Latched"), ("drain_open", "Drain Open"), ("drain_fraction", "Drain Fraction"), ("heat_sink_availability", "Heat Sink"), ("offgas_health", "Off-gas Health"), ("redox_index", "Redox Index")]:
        if col in frame:
            fig.add_trace(
                go.Scatter(
                    x=frame["time_s"],
                    y=frame[col],
                    name=name,
                    line={"color": COLOR_SCALE_CATEGORICAL[trace_idx % len(COLOR_SCALE_CATEGORICAL)], "width": 2.5},
                    mode="lines",
                ),
                row=3,
                col=1,
            )
            trace_idx += 1

    # Add event markers
    for event in events:
        if event.get("time_s") is not None:
            fig.add_vline(
                x=float(event["time_s"]),
                line_dash="dash",
                line_color="rgba(100,116,139,0.6)",
                line_width=2,
            )

    # Apply professional layout
    fig.update_layout(
        title={
            "text": "<b>Reduced-Order Plant Response Dashboard</b>",
            "font": {"size": 20, "color": "#0f172a"},
            "x": 0.02,
        },
        template="plotly_white",
        height=900,
        margin={"l": 70, "r": 40, "t": 90, "b": 70},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.08,
            "xanchor": "left",
            "x": 0,
            "font": {"size": 11},
        },
        hovermode="x unified",
        font={"family": "Inter, sans-serif", "size": 12},
    )

    fig.update_yaxes(title_text="<b>Temperature (°C) / Pressure (bar)</b>", row=1, col=1, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="<b>Normalized Fraction</b>", row=2, col=1, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="<b>State / Index</b>", row=3, col=1, gridcolor="#e2e8f0")
    fig.update_xaxes(title_text="<b>Time (seconds)</b>", row=3, col=1, gridcolor="#e2e8f0")

    return fig


render_hero(
    "Step 5: Simulation Lab",
    "Run reduced-order transient scenarios with the generated control loops, trip logic, drain behavior, and heat-removal dynamics derived from the active Step 1 scope.",
    ["Transient Analysis", "Control Dynamics", "Protection Logic", "Scenario Library"],
)

render_contextual_help("simulation")

# Demonstration Disclaimer
st.warning("""
⚠️ **DEMONSTRATION PURPOSES ONLY** - This simulation lab uses reduced-order dynamic models for control system exploration
and transient scoping. Results are NOT qualified for licensing, safety analysis, or detailed design. All transient and
accident scenarios must be independently verified using qualified system codes before use in engineering or regulatory contexts.
""")

payload = get_scope_payload(st.session_state)
try:
    scope = validate_scope_payload(payload)
except ValidationError as exc:
    st.error("The active Step 1 scope is not valid. Fix the scope on the main page before running simulations.")
    st.code(validation_error_text(exc), language="text")
    st.stop()

package = synthesize_design(scope)
profile = build_variant_profile(scope)

render_hero("Scenario simulation lab", "Quick-turn supervisory and protection simulations generated from the current plant baseline.", scope_badges(scope) + profile.recommended_transients[:2])
render_card_grid([
    {"title": "Recommended transient focus", "detail": ", ".join(profile.recommended_transients[:4])},
    {"title": "Operator focus", "detail": ", ".join(profile.operator_focus[:4])},
    {"title": "Hazard emphasis", "detail": ", ".join(profile.hazards[:4])},
], columns_per_row=3)

render_help_box(
    "Simulation Configuration",
    "Select a transient scenario that aligns with your safety objectives. Duration controls total simulation time. Time step affects resolution vs. computation speed. Event time is when the initiating event occurs (e.g., pump trip, reactivity insertion).",
    "⚙️"
)

st.markdown("### Configuration Parameters")
config_cols = st.columns(4)
scenario = config_cols[0].selectbox("Scenario", scenario_labels(), format_func=lambda item: item.replace("_", " ").title())
duration_s = int(config_cols[1].number_input("Duration (s)", min_value=60, value=1800, step=60))
dt_s = float(config_cols[2].number_input("Time step (s)", min_value=0.5, value=2.0, step=0.5))
event_time_s = float(config_cols[3].number_input("Event time (s)", min_value=1.0, value=300.0, step=10.0))

advanced_cols = st.columns(4)
demand_final_frac = float(advanced_cols[0].number_input("Load-follow final demand", min_value=0.1, max_value=1.2, value=0.8, step=0.05))
reactivity_step_pcm = float(advanced_cols[1].number_input("Reactivity step (pcm)", min_value=-2000.0, max_value=2000.0, value=600.0, step=50.0))
manual_trip_time_s = float(advanced_cols[2].number_input("Manual trip time (s)", min_value=1.0, value=300.0, step=10.0))
show_table_rows = int(advanced_cols[3].number_input("Preview rows", min_value=10, max_value=500, value=100, step=10))

with st.container(border=True):
    st.write(scenario_description(scenario))
    defaults = package.simulation_defaults
    st.write(
        f"Nominal basis: {defaults.nominal_power_mwth:g} MWth, {defaults.nominal_fuel_temp_c:.0f} C primary temperature reference, {defaults.nominal_primary_flow_kg_s:.1f} kg/s nominal primary flow."
    )

config = SimulationCaseConfig(
    scenario=scenario,
    duration_s=duration_s,
    dt_s=dt_s,
    demand_final_frac=demand_final_frac,
    reactivity_step_pcm=reactivity_step_pcm,
    manual_trip_time_s=manual_trip_time_s,
    event_time_s=event_time_s,
)

frame, summary, events = simulate_case(package, config)
dashboard = make_simulation_dashboard(frame, events)

st.markdown("---")
st.markdown("### Simulation Results Summary")
st.caption("Key performance indicators from the transient simulation")

render_kpi_row([
    {"label": "Trip latched", "value": "✓ Yes" if summary.trip_latched else "✗ No", "detail": f"Final mode: {summary.final_mode.replace('_', ' ').title()}"},
    {"label": "Drain opened", "value": "✓ Yes" if summary.drain_opened else "✗ No", "detail": "Protective drain actuation status"},
    {"label": "Max fuel temp", "value": f"{summary.max_fuel_temp_c:.1f} °C", "detail": "Peak temperature during transient"},
    {"label": "Min primary flow", "value": f"{summary.min_primary_flow_frac:.2f} pu", "detail": "Minimum normalized primary flow"},
])

st.markdown("---")
st.plotly_chart(dashboard, use_container_width=True, config=PLOTLY_CONFIG)

plot_tabs = st.tabs(["📋 Event Log", "📊 Data Preview", "💾 Downloads"])
with plot_tabs[0]:
    st.markdown("**Discrete Event Log**")
    st.caption("Chronological log of significant events during the transient (trips, mode changes, threshold crossings)")
    event_df = pd.DataFrame(events)
    if event_df.empty:
        st.info("No discrete events were logged for this run.")
    else:
        st.dataframe(event_df, use_container_width=True, hide_index=True)
with plot_tabs[1]:
    st.markdown("**Time-Series Data Preview**")
    st.caption(f"Showing first {show_table_rows} rows of the complete simulation history")
    st.dataframe(frame.head(show_table_rows), use_container_width=True, hide_index=True)
with plot_tabs[2]:
    st.markdown("**Export Options**")
    st.caption("Download simulation results and event logs for external analysis")
    st.download_button(
        "Download simulation CSV",
        data=frame.to_csv(index=False),
        file_name=f"simulation_{package.variant_id}_{scenario}.csv",
        mime="text/csv",
        use_container_width=True,
    )
    st.download_button(
        "Download event log CSV",
        data=table_to_csv(events),
        file_name=f"simulation_events_{package.variant_id}_{scenario}.csv",
        mime="text/csv",
        use_container_width=True,
    )

with st.expander("Simulation summary notes"):
    for note in summary.notes:
        st.markdown(f"- {note}")
