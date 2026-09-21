from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots
from pydantic import ValidationError

from msr_em import (
    SimulationCaseConfig,
    build_variant_profile,
    scenario_description,
    scenario_labels,
    simulate_case,
    synthesize_design,
)
from msr_em.analysis_trace import AnalysisTrace, record_simulation_entry
from msr_em.exports import table_to_csv
from msr_em.help_system import render_global_help_sidebar
from msr_em.page_helpers import get_scope_payload, scope_badges, validate_scope_payload, validation_error_text
from msr_em.plot_config import COLOR_SCALE_CATEGORICAL, PLOTLY_CONFIG, add_uncertainty_envelope
from msr_em.sensitivity import (
    plot_sensitivity_bar,
    plot_sensitivity_stack,
    run_simulation_sensitivity,
    simulation_uncertain_params,
)
from msr_em.ui_theme import inject_pro_theme, render_card_grid, render_contextual_help, render_help_box, render_hero, render_kpi_row

inject_pro_theme()
render_global_help_sidebar()


def _get_trace(ss: dict) -> AnalysisTrace:
    if "analysis_trace_entries" not in ss:
        ss["analysis_trace_entries"] = []
    return AnalysisTrace.from_dict_list(ss["analysis_trace_entries"])


def _save_trace(ss: dict, trace: AnalysisTrace) -> None:
    ss["analysis_trace_entries"] = [e.to_dict() for e in trace.entries]


def make_simulation_dashboard(frame: pd.DataFrame, events: list[dict]) -> go.Figure:
    """Simulation dashboard with uncertainty envelopes and non-overlapping title/legend."""
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=[
            "<b>Thermal Response</b>",
            "<b>Flow and Power</b>",
            "<b>Protection and Support Systems</b>",
        ],
    )

    ci = 0

    # Row 1: Thermal traces with ±5 % envelope on continuous physical quantities
    for col_name, name, add_env in [
        ("fuel_temp_c", "Fuel Temperature", True),
        ("secondary_temp_c", "Secondary Temperature", True),
        ("headspace_pressure_bar_g", "Headspace Pressure", False),
    ]:
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % len(COLOR_SCALE_CATEGORICAL)]
            y = frame[col_name]
            if add_env:
                add_uncertainty_envelope(fig, frame["time_s"], y * 1.05, y * 0.95, color, row=1, col=1)
            fig.add_trace(
                go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color, "width": 2.5}, mode="lines"),
                row=1,
                col=1,
            )
            ci += 1

    # Row 2: Flow and power with ±4 % envelope on continuous quantities
    for col_name, name, add_env in [
        ("power_frac", "Power", True),
        ("primary_flow_frac", "Primary Flow", True),
        ("secondary_flow_frac", "Secondary Flow", True),
        ("demand_frac", "Demand", False),
    ]:
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % len(COLOR_SCALE_CATEGORICAL)]
            y = frame[col_name]
            if add_env:
                add_uncertainty_envelope(fig, frame["time_s"], y * 1.04, y * 0.96, color, row=2, col=1)
            fig.add_trace(
                go.Scatter(x=frame["time_s"], y=y, name=name, line={"color": color, "width": 2.5}, mode="lines"),
                row=2,
                col=1,
            )
            ci += 1

    # Row 3: Protection / state signals (no envelopes – discrete/index values)
    for col_name, name in [
        ("trip_latched", "Trip Latched"),
        ("drain_open", "Drain Open"),
        ("drain_fraction", "Drain Fraction"),
        ("heat_sink_availability", "Heat Sink"),
        ("offgas_health", "Off-gas Health"),
        ("redox_index", "Redox Index"),
    ]:
        if col_name in frame:
            color = COLOR_SCALE_CATEGORICAL[ci % len(COLOR_SCALE_CATEGORICAL)]
            fig.add_trace(
                go.Scatter(x=frame["time_s"], y=frame[col_name], name=name, line={"color": color, "width": 2.5}, mode="lines"),
                row=3,
                col=1,
            )
            ci += 1

    for event in events:
        if event.get("time_s") is not None:
            fig.add_vline(x=float(event["time_s"]), line_dash="dash", line_color="rgba(100,116,139,0.6)", line_width=2)

    fig.update_layout(
        title={
            "text": "<b>Reduced-Order Plant Response Dashboard</b>",
            "font": {"size": 17, "color": "#0f172a"},
            "x": 0.5,
            "xanchor": "center",
            "y": 0.995,
            "yanchor": "top",
        },
        template="plotly_white",
        height=960,
        # Larger top margin for figure title + first subplot title; legend moved below
        margin={"l": 70, "r": 40, "t": 130, "b": 140},
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.10,
            "xanchor": "center",
            "x": 0.5,
            "font": {"size": 11},
            "bgcolor": "rgba(255,255,255,0.9)",
            "bordercolor": "#e2e8f0",
            "borderwidth": 1,
        },
        hovermode="x unified",
        font={"family": "Inter, sans-serif", "size": 12},
    )

    fig.update_yaxes(title_text="<b>Temp (°C) / Pressure (bar)</b>", row=1, col=1, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="<b>Normalized Fraction</b>", row=2, col=1, gridcolor="#e2e8f0")
    fig.update_yaxes(title_text="<b>State / Index</b>", row=3, col=1, gridcolor="#e2e8f0")
    fig.update_xaxes(title_text="<b>Time (seconds)</b>", row=3, col=1, gridcolor="#e2e8f0")

    return fig


# ── Sidebar: Analysis Trace panel ─────────────────────────────────────────────
with st.sidebar:
    st.markdown("---")
    with st.expander("📋 Analysis Trace", expanded=False):
        trace = _get_trace(st.session_state)
        if len(trace) == 0:
            st.caption("No runs recorded yet. Runs are logged automatically.")
        else:
            st.caption(f"{len(trace)} run(s) recorded in this session.")
            df = trace.to_dataframe()
            preview_cols = [c for c in ["timestamp", "step", "scenario", "variant_id"] if c in df.columns]
            st.dataframe(df[preview_cols], use_container_width=True, hide_index=True)
            st.download_button(
                "Download trace JSON",
                data=trace.to_json(),
                file_name="simulation_trace.json",
                mime="application/json",
                use_container_width=True,
            )
        st.markdown("**Load previous trace**")
        uploaded = st.file_uploader("Upload trace JSON", type="json", key="trace_upload_sim")
        if uploaded is not None:
            try:
                loaded = AnalysisTrace.from_json(uploaded.read().decode())
                _save_trace(st.session_state, loaded)
                st.success(f"Loaded {len(loaded)} trace entries.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not load trace: {exc}")
        if len(trace) > 0 and st.button("Clear trace", use_container_width=True):
            _save_trace(st.session_state, AnalysisTrace())
            st.rerun()

# ── Page content ──────────────────────────────────────────────────────────────
render_hero(
    "Step 5: Simulation Lab",
    "Run reduced-order transient scenarios with the generated control loops, trip logic, drain behavior, and heat-removal dynamics derived from the active Step 1 scope.",
    ["Transient Analysis", "Control Dynamics", "Protection Logic", "Scenario Library"],
)

render_contextual_help("simulation")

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

render_hero(
    "Scenario simulation lab",
    "Quick-turn supervisory and protection simulations generated from the current plant baseline.",
    scope_badges(scope) + profile.recommended_transients[:2],
)
render_card_grid(
    [
        {"title": "Recommended transient focus", "detail": ", ".join(profile.recommended_transients[:4])},
        {"title": "Operator focus", "detail": ", ".join(profile.operator_focus[:4])},
        {"title": "Hazard emphasis", "detail": ", ".join(profile.hazards[:4])},
    ],
    columns_per_row=3,
)

render_help_box(
    "Simulation Configuration",
    "Select a transient scenario that aligns with your safety objectives. Duration controls total simulation time. Time step affects resolution vs. computation speed. Event time is when the initiating event occurs (e.g., pump trip, reactivity insertion).",
    "⚙️",
)

st.markdown("### Configuration Parameters")
config_cols = st.columns(4)
scenario = config_cols[0].selectbox("Scenario", scenario_labels(), format_func=lambda item: item.replace("_", " ").title())
duration_s = int(config_cols[1].number_input("Duration (s)", min_value=60, value=1800, step=60))
dt_s = float(config_cols[2].number_input("Time step (s)", min_value=0.5, value=2.0, step=0.5))
event_time_s = float(config_cols[3].number_input("Event time (s)", min_value=1.0, value=300.0, step=10.0))

advanced_cols = st.columns(4)
demand_final_frac = float(advanced_cols[0].number_input("Load-follow final demand", min_value=0.1, max_value=1.2, value=0.8, step=0.05))
reactivity_step_pcm = float(
    advanced_cols[1].number_input("Reactivity step (pcm)", min_value=-2000.0, max_value=2000.0, value=600.0, step=50.0)
)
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

# Auto-record to analysis trace
entry = record_simulation_entry(package.variant_id, scenario, summary, config)
trace = _get_trace(st.session_state)
trace.append(entry)
_save_trace(st.session_state, trace)

dashboard = make_simulation_dashboard(frame, events)

st.markdown("---")
st.markdown("### Simulation Results Summary")
st.caption("Key performance indicators from the transient simulation")

render_kpi_row(
    [
        {
            "label": "Trip latched",
            "value": "✓ Yes" if summary.trip_latched else "✗ No",
            "detail": f"Final mode: {summary.final_mode.replace('_', ' ').title()}",
        },
        {"label": "Drain opened", "value": "✓ Yes" if summary.drain_opened else "✗ No", "detail": "Protective drain actuation status"},
        {"label": "Max fuel temp", "value": f"{summary.max_fuel_temp_c:.1f} °C", "detail": "Peak temperature during transient"},
        {"label": "Min primary flow", "value": f"{summary.min_primary_flow_frac:.2f} pu", "detail": "Minimum normalized primary flow"},
    ]
)

st.markdown("---")
st.plotly_chart(dashboard, use_container_width=True, config=PLOTLY_CONFIG)

plot_tabs = st.tabs(["📋 Event Log", "📊 Data Preview", "📈 Analysis Trace", "💾 Downloads", "📉 Sensitivity Analysis"])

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
    st.markdown("**Analysis Run Trace**")
    st.caption("All runs performed in this session. Download as JSON to reload in a future session.")
    current_trace = _get_trace(st.session_state)
    if len(current_trace) == 0:
        st.info("No runs in trace yet.")
    else:
        st.dataframe(current_trace.to_dataframe(), use_container_width=True, hide_index=True)
        col_dl, col_clr = st.columns(2)
        col_dl.download_button(
            "Download trace JSON",
            data=current_trace.to_json(),
            file_name="simulation_trace.json",
            mime="application/json",
            use_container_width=True,
        )
        if col_clr.button("Clear trace", use_container_width=True, key="clear_trace_tab"):
            _save_trace(st.session_state, AnalysisTrace())
            st.rerun()
    st.markdown("**Load previous trace**")
    uploaded_tab = st.file_uploader("Upload trace JSON to restore", type="json", key="trace_upload_tab")
    if uploaded_tab is not None:
        try:
            loaded_tab = AnalysisTrace.from_json(uploaded_tab.read().decode())
            _save_trace(st.session_state, loaded_tab)
            st.success(f"Loaded {len(loaded_tab)} trace entries.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not load trace: {exc}")

with plot_tabs[3]:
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

with plot_tabs[4]:
    st.markdown("### Variance-Based Sensitivity Analysis")
    st.caption(
        "Quantifies how uncertainty in physical model parameters distributes across the transient. "
        "Uses Latin Hypercube Sampling (LHS) with normalized squared Standardized Regression "
        "Coefficients (SRC²) — a first-order Sobol proxy that is guaranteed to sum to 1, making "
        "it suitable for a sensitivity-budget stacked-area chart."
    )

    all_params = simulation_uncertain_params(package)
    param_names = [p.name for p in all_params]
    param_labels = {p.name: f"{p.label} [{p.units}]" if p.units else p.label for p in all_params}

    qoi_candidates = [
        c
        for c in [
            "fuel_temp_c",
            "secondary_temp_c",
            "power_frac",
            "primary_flow_frac",
            "secondary_flow_frac",
            "headspace_pressure_bar_g",
            "redox_index",
            "radiation_index",
        ]
        if c in frame.columns
    ]

    with st.expander("Configure sensitivity parameters", expanded=True):
        sa_cols = st.columns([2, 1, 1])
        selected_names = sa_cols[0].multiselect(
            "Uncertain parameters",
            options=param_names,
            default=param_names,
            format_func=lambda n: param_labels[n],
        )
        qoi_col_sa = sa_cols[1].selectbox(
            "Quantity of interest",
            options=qoi_candidates,
            index=0,
            format_func=lambda c: c.replace("_", " ").title(),
        )
        n_samples_sa = int(
            sa_cols[2].number_input(
                "LHS samples (N)",
                min_value=max(len(selected_names) + 4, 10) if selected_names else 10,
                max_value=300,
                value=60,
                step=10,
                help="More samples → more accurate indices but longer compute time.",
            )
        )

        for p in all_params:
            if p.name in (selected_names or []):
                st.caption(f"**{p.label}**: [{p.lower:.3g}, {p.upper:.3g}] {p.units} — {p.description}")

    run_sa = st.button("Run Sensitivity Analysis", type="primary", key="run_sa_sim")
    if run_sa:
        st.session_state.pop("sim_sensitivity_result", None)

    if run_sa or "sim_sensitivity_result" in st.session_state:
        if run_sa:
            if not selected_names:
                st.warning("Select at least one uncertain parameter.")
            else:
                sel_params = [p for p in all_params if p.name in selected_names]
                _prog_bar_sim = st.progress(0, text="Running LHS samples…")
                result = run_simulation_sensitivity(
                    package,
                    config,
                    sel_params,
                    qoi_col_sa,
                    n_samples_sa,
                    progress_cb=lambda v: _prog_bar_sim.progress(v, text=f"Sample {int(v * n_samples_sa)}/{n_samples_sa}…"),
                )
                _prog_bar_sim.empty()
                if result is None:
                    st.error("Sensitivity analysis failed — check that the selected QoI column is non-trivial for this scenario.")
                else:
                    st.session_state["sim_sensitivity_result"] = {
                        "df": result,
                        "params": sel_params,
                        "qoi": qoi_col_sa,
                        "n": n_samples_sa,
                    }

        cached = st.session_state.get("sim_sensitivity_result")
        if cached is not None:
            res_df = cached["df"]
            res_params = cached["params"]
            res_qoi = cached["qoi"]
            res_n = cached["n"]

            st.success(f"Sensitivity computed with N={res_n} samples. QoI: **{res_qoi.replace('_', ' ').title()}**")
            st.plotly_chart(
                plot_sensitivity_stack(res_df, res_params, "Simulation Lab — Sensitivity Budget", res_qoi.replace("_", " ").title()),
                use_container_width=True,
                config=PLOTLY_CONFIG,
            )
            st.plotly_chart(
                plot_sensitivity_bar(res_df, res_params, "Simulation Lab", res_qoi.replace("_", " ").title()),
                use_container_width=True,
                config=PLOTLY_CONFIG,
            )

            with st.expander("Raw sensitivity indices (time series)"):
                st.dataframe(res_df.round(4), use_container_width=True, hide_index=True)
                st.download_button(
                    "Download sensitivity CSV",
                    data=res_df.to_csv(index=False),
                    file_name=f"sensitivity_sim_{res_qoi}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
    else:
        st.info("Configure the parameters above and click **Run Sensitivity Analysis** to compute the Sobol sensitivity budget.")

with st.expander("Simulation summary notes"):
    for note in summary.notes:
        st.markdown(f"- {note}")
