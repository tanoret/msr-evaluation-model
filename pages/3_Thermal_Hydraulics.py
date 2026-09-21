from __future__ import annotations

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from msr_em import (
    Step4Config,
    applicable_step4_scenarios,
    build_step4_default_config,
    build_step4_export_bundle,
    build_variant_profile,
    run_step4_analysis,
    step4_bundle_to_json,
    step4_bundle_to_yaml,
    step4_scenario_description,
    step4_scenario_label,
    synthesize_design,
)
from msr_em.analysis_trace import AnalysisTrace, record_step4_entry
from msr_em.help_system import render_global_help_sidebar
from msr_em.page_helpers import get_scope_payload, normalize_records, scope_badges, validate_scope_payload, validation_error_text
from msr_em.sensitivity import (
    plot_sensitivity_bar,
    plot_sensitivity_stack,
    run_step4_sensitivity,
    step4_uncertain_params,
)
from msr_em.step4_plotly import figures_for_bundle
from msr_em.ui_theme import inject_pro_theme, render_card_grid, render_contextual_help, render_help_box, render_hero, render_kpi_row


def _get_trace(ss: dict) -> AnalysisTrace:
    if "analysis_trace_entries" not in ss:
        ss["analysis_trace_entries"] = []
    return AnalysisTrace.from_dict_list(ss["analysis_trace_entries"])


def _save_trace(ss: dict, trace: AnalysisTrace) -> None:
    ss["analysis_trace_entries"] = [e.to_dict() for e in trace.entries]


# Inject professional theme
inject_pro_theme()

# Add global help to sidebar
render_global_help_sidebar()

PLOTLY_CONFIG = {
    "displaylogo": False,
    "responsive": True,
    "toImageButtonOptions": {"format": "png", "filename": "thermal_results", "height": 1000, "width": 1600, "scale": 2},
}

render_hero(
    "Step 4: Thermal-Hydraulics & Heat Transfer",
    "Run reduced-order forced / natural circulation, conjugate heat transfer, phase change, drain transients, and screening mechanical response with production-style dashboards.",
    ["Natural Circulation", "Phase Change", "Heat Transfer", "Flow Analysis"],
)

render_contextual_help("thermal")

# Demonstration Disclaimer
st.warning("""
⚠️ **DEMONSTRATION PURPOSES ONLY** - This thermal-hydraulic analysis uses reduced-order lumped-parameter models.
Results are NOT qualified for licensing, detailed design, or safety analysis. All thermal-hydraulic and mechanical
calculations must be independently verified using qualified CFD and FEA tools before use in engineering or regulatory contexts.
""")

payload = get_scope_payload(st.session_state)
try:
    scope = validate_scope_payload(payload)
except ValidationError as exc:
    st.error("The active Step 1 scope is not valid. Fix the scope on the main page before running Step 4.")
    st.code(validation_error_text(exc), language="text")
    st.stop()

package = synthesize_design(scope)
default_cfg = build_step4_default_config(scope)
allowed_scenarios = applicable_step4_scenarios(scope)
profile = build_variant_profile(scope)
step3_bundle = st.session_state.get("step3_bundle")

render_hero(
    "Thermal-hydraulic and phase-change response",
    "This page synthesizes primary, intermediate, and balance-of-plant heat paths from Step 1 and Step 2, then runs transient thermal, phase-change, and screening mechanics models.",
    scope_badges(scope) + profile.recommended_transients[:2],
)
render_card_grid(
    [
        {"title": "Thermal focus", "detail": ", ".join(profile.emphasized_metrics[:5])},
        {
            "title": "Hazard emphasis",
            "detail": ", ".join(item for item in profile.hazards if "thermal" in item or "drain" in item or "solid" in item)
            or ", ".join(profile.hazards[:4]),
        },
        {"title": "Operator focus", "detail": ", ".join(profile.operator_focus[:4])},
    ],
    columns_per_row=3,
)

render_help_box(
    "Step 4 Thermal-Hydraulic Analysis",
    "This page simulates forced and natural circulation flow, heat transfer through heat exchangers, phase change in freeze plugs and drains, and screening-level mechanical stress/fatigue. Natural circulation credit determines if passive cooling is modeled. Phase-change mode enables freeze-plug modeling. Mechanical screening provides estimates of thermal stress and fatigue damage.",
    "🔥",
)

st.markdown("### Analysis Configuration")
st.caption("Configure hydraulics, thermal transient, phase-change behavior, and mechanical screening")
r1 = st.columns(4)
mode = r1[0].selectbox(
    "Runtime mode",
    ["exploratory", "engineering", "review", "custom"],
    index=["exploratory", "engineering", "review", "custom"].index(default_cfg.mode),
)
scenario = r1[1].selectbox(
    "Scenario",
    allowed_scenarios,
    format_func=step4_scenario_label,
    index=allowed_scenarios.index(default_cfg.thermal.scenario) if default_cfg.thermal.scenario in allowed_scenarios else 0,
)
mechanical_mode = r1[2].selectbox(
    "Mechanical screening",
    ["off", "screening", "detailed_screening"],
    index=["off", "screening", "detailed_screening"].index(default_cfg.mechanics.mode),
)
phase_mode = r1[3].selectbox(
    "Phase-change mode",
    ["disabled", "enthalpy", "enthalpy_with_relocation"],
    index=["disabled", "enthalpy", "enthalpy_with_relocation"].index(default_cfg.phase_change.mode),
)

r2 = st.columns(5)
enable_natural = bool(r2[0].checkbox("Enable natural circulation", value=bool(default_cfg.hydraulics.enable_natural_circulation)))
friction_multiplier = float(
    r2[1].number_input("Friction multiplier", min_value=0.2, value=float(default_cfg.hydraulics.friction_multiplier), step=0.05)
)
fouling_fraction = float(
    r2[2].number_input("Fouling fraction", min_value=0.0, max_value=0.95, value=float(default_cfg.hydraulics.fouling_fraction), step=0.01)
)
roughness_multiplier = float(
    r2[3].number_input("Roughness multiplier", min_value=0.2, value=float(default_cfg.hydraulics.roughness_multiplier), step=0.05)
)
pump_coastdown_time_s = float(
    r2[4].number_input("Pump coastdown time (s)", min_value=5.0, value=float(default_cfg.hydraulics.pump_coastdown_time_s), step=5.0)
)

r3 = st.columns(6)
end_time_s = float(r3[0].number_input("End time (s)", min_value=10.0, value=float(default_cfg.thermal.end_time_s), step=60.0))
dt_s = float(r3[1].number_input("Time step (s)", min_value=0.1, value=float(default_cfg.thermal.dt_s), step=0.1))
event_time_s = float(r3[2].number_input("Event time (s)", min_value=1.0, value=float(default_cfg.thermal.event_time_s), step=10.0))
load_follow_target_frac = float(
    r3[3].number_input(
        "Load-follow target fraction", min_value=0.05, max_value=1.25, value=float(default_cfg.thermal.load_follow_target_frac), step=0.05
    )
)
ambient_temp_c = float(r3[4].number_input("Ambient temperature (C)", value=float(default_cfg.thermal.ambient_temp_c), step=5.0))
ultimate_sink_temp_c = float(
    r3[5].number_input("Ultimate sink temperature (C)", value=float(default_cfg.thermal.ultimate_sink_temp_c), step=5.0)
)

with st.expander("Phase change, mechanical, and logic settings"):
    a1, a2, a3, a4 = st.columns(4)
    startup_heater_power_mw = float(
        a1.number_input(
            "Startup heater power (MW)", min_value=0.0, value=float(default_cfg.thermal.startup_heater_power_mw), step=0.01, format="%.3f"
        )
    )
    decay_heat_multiplier = float(
        a2.number_input("Decay heat multiplier", min_value=0.1, value=float(default_cfg.thermal.decay_heat_multiplier), step=0.05)
    )
    tube_leak_severity = float(
        a3.number_input("Tube leak severity", min_value=0.0, max_value=1.0, value=float(default_cfg.thermal.tube_leak_severity), step=0.05)
    )
    line_plug_severity = float(
        a4.number_input("Line plug severity", min_value=0.0, max_value=1.0, value=float(default_cfg.thermal.line_plug_severity), step=0.05)
    )

    a5, a6, a7, a8 = st.columns(4)
    restraint_factor = float(
        a5.number_input("Restraint factor", min_value=0.0, max_value=1.0, value=float(default_cfg.mechanics.restraint_factor), step=0.05)
    )
    creep_relaxation_factor = float(
        a6.number_input(
            "Creep relaxation factor", min_value=0.0, max_value=1.0, value=float(default_cfg.mechanics.creep_relaxation_factor), step=0.05
        )
    )
    fatigue_damage_scale = float(
        a7.number_input("Fatigue damage scale", min_value=0.1, value=float(default_cfg.mechanics.fatigue_damage_scale), step=0.1)
    )
    restart_heater_power_mw = float(
        a8.number_input(
            "Restart heater power (MW)",
            min_value=0.0,
            value=float(default_cfg.phase_change.restart_heater_power_mw),
            step=0.01,
            format="%.3f",
        )
    )

    a9, a10, a11, a12 = st.columns(4)
    trip_logic_enabled = bool(a9.checkbox("Trip logic enabled", value=bool(default_cfg.controls.trip_logic_enabled)))
    drain_logic_enabled = bool(a10.checkbox("Drain logic enabled", value=bool(default_cfg.controls.drain_logic_enabled)))
    operator_actions_enabled = bool(a11.checkbox("Operator actions enabled", value=bool(default_cfg.controls.operator_actions_enabled)))
    plug_cooling_available = bool(a12.checkbox("Plug cooling available", value=bool(default_cfg.phase_change.plug_cooling_available)))

st.info(step4_scenario_description(scenario) or "Scenario description unavailable.")
if step3_bundle is not None:
    st.caption(
        "Step 4 will automatically use the latest Step 3 bundle when present to stay aligned with the current neutronic and thermal state basis."
    )

run_cols = st.columns([1, 1, 4])
run_clicked = run_cols[0].button("Run Step 4", type="primary", use_container_width=True)
clear_clicked = run_cols[1].button("Clear results", use_container_width=True)
if clear_clicked:
    st.session_state.pop("step4_bundle", None)

if run_clicked:
    try:
        cfg = Step4Config(
            mode=mode,
            hydraulics={
                "enable_natural_circulation": enable_natural,
                "friction_multiplier": friction_multiplier,
                "fouling_fraction": fouling_fraction,
                "roughness_multiplier": roughness_multiplier,
                "pump_coastdown_time_s": pump_coastdown_time_s,
                "pressure_loss_multiplier": default_cfg.hydraulics.pressure_loss_multiplier,
            },
            thermal={
                "scenario": scenario,
                "end_time_s": end_time_s,
                "dt_s": dt_s,
                "event_time_s": event_time_s,
                "output_stride": default_cfg.thermal.output_stride,
                "load_follow_target_frac": load_follow_target_frac,
                "ambient_temp_c": ambient_temp_c,
                "ultimate_sink_temp_c": ultimate_sink_temp_c,
                "startup_heater_power_mw": startup_heater_power_mw,
                "decay_heat_multiplier": decay_heat_multiplier,
                "tube_leak_severity": tube_leak_severity,
                "line_plug_severity": line_plug_severity,
            },
            mechanics={
                "mode": mechanical_mode,
                "restraint_factor": restraint_factor,
                "creep_relaxation_factor": creep_relaxation_factor,
                "fatigue_damage_scale": fatigue_damage_scale,
            },
            phase_change={
                "mode": phase_mode,
                "restart_heater_power_mw": restart_heater_power_mw,
                "line_plug_growth_factor": default_cfg.phase_change.line_plug_growth_factor,
                "plug_cooling_available": plug_cooling_available,
                "allow_relocation_to_drain_tank": default_cfg.phase_change.allow_relocation_to_drain_tank,
            },
            controls={
                "trip_logic_enabled": trip_logic_enabled,
                "drain_logic_enabled": drain_logic_enabled,
                "operator_actions_enabled": operator_actions_enabled,
                "automatic_load_follow_enabled": default_cfg.controls.automatic_load_follow_enabled,
            },
        )
        with st.spinner("Running Step 4 analysis..."):
            bundle = run_step4_analysis(scope, package, cfg, step3_bundle=step3_bundle)
        st.session_state["step4_bundle"] = bundle
        entry = record_step4_entry(package.variant_id, bundle)
        trace = _get_trace(st.session_state)
        trace.append(entry)
        _save_trace(st.session_state, trace)
        st.success("Step 4 analysis completed.")
    except ValidationError as exc:
        st.error("Step 4 configuration is invalid.")
        st.code(validation_error_text(exc), language="text")
    except Exception as exc:
        st.error(f"Step 4 failed: {exc}")

bundle = st.session_state.get("step4_bundle")
if bundle is None:
    st.warning("No Step 4 results yet. Configure the analysis and click Run Step 4.")
    st.stop()

figures = figures_for_bundle(bundle)
export_bytes = build_step4_export_bundle(scope, package, bundle)
metadata_json = step4_bundle_to_json(bundle)
metadata_yaml = step4_bundle_to_yaml(bundle)

render_kpi_row(
    [
        {
            "label": "Peak core temp",
            "value": f"{bundle.summary.peak_core_temp_c:.1f} C",
            "detail": bundle.summary.scenario.replace("_", " "),
        },
        {
            "label": "Min primary flow",
            "value": f"{bundle.summary.min_primary_flow_kg_s:.1f} kg/s",
            "detail": "Flow minimum across the transient",
        },
        {
            "label": "Max vessel stress",
            "value": f"{bundle.summary.max_vessel_stress_mpa:.1f} MPa",
            "detail": f"Usage ratio {bundle.summary.max_vessel_usage_ratio:.2f}",
        },
        {
            "label": "Drain initiated",
            "value": "Yes" if bundle.summary.drain_initiated else "No",
            "detail": "Includes freeze-plug / drain logic",
        },
    ]
)

if bundle.warnings:
    with st.expander("Warnings and execution notes", expanded=True):
        for warning in bundle.warnings:
            st.markdown(f"- {warning}")

st.download_button(
    "Download Step 4 export bundle (.zip)",
    data=export_bytes,
    file_name=f"{package.variant_id}_step4_bundle.zip",
    mime="application/zip",
    use_container_width=True,
)

tabs = st.tabs(
    [
        "Thermal dashboard",
        "Regime & hydraulics",
        "Phase change",
        "Mechanical",
        "Energy balance",
        "Raw exports",
        "📋 Analysis Trace",
        "📉 Sensitivity Analysis",
    ]
)

with tabs[0]:
    st.plotly_chart(figures["thermal_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.subheader("Thermal design basis")
    st.dataframe(pd.DataFrame([bundle.basis.model_dump(mode="json")]), use_container_width=True)
    st.write("Loop specifications")
    loop_records = [bundle.basis.primary_loop]
    if bundle.basis.intermediate_loop is not None:
        loop_records.append(bundle.basis.intermediate_loop)
    loop_records.append(bundle.basis.secondary_loop)
    st.dataframe(normalize_records(loop_records), use_container_width=True, hide_index=True)

with tabs[1]:
    st.plotly_chart(figures["regime_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.dataframe(bundle.regime_history.head(120), use_container_width=True, hide_index=True)

with tabs[2]:
    st.plotly_chart(figures["phase_change_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.dataframe(
        bundle.thermal_history[
            [
                col
                for col in ["time_s", "freeze_plug_temp_c", "freeze_plug_liquid_frac", "line_solid_frac", "drain_frac", "drain_tank_temp_c"]
                if col in bundle.thermal_history.columns
            ]
        ].head(120),
        use_container_width=True,
        hide_index=True,
    )

with tabs[3]:
    st.plotly_chart(figures["mechanical_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.dataframe(bundle.mechanics_history.head(120), use_container_width=True, hide_index=True)
    st.write("Structural screening nodes")
    st.dataframe(normalize_records(bundle.basis.structures), use_container_width=True, hide_index=True)

with tabs[4]:
    st.plotly_chart(figures["energy_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.dataframe(bundle.energy_history.head(120), use_container_width=True, hide_index=True)

with tabs[5]:
    st.text_area("Step 4 metadata YAML", metadata_yaml, height=280)
    st.text_area("Step 4 metadata JSON", metadata_json, height=280)
    st.download_button(
        "Download thermal history CSV",
        bundle.thermal_history.to_csv(index=False),
        file_name=f"{package.variant_id}_step4_thermal_history.csv",
        mime="text/csv",
        use_container_width=True,
    )
    st.download_button(
        "Download mechanics history CSV",
        bundle.mechanics_history.to_csv(index=False),
        file_name=f"{package.variant_id}_step4_mechanics_history.csv",
        mime="text/csv",
        use_container_width=True,
    )

with tabs[6]:
    st.markdown("**Analysis Run Trace — Thermal-Hydraulics**")
    st.caption("All Step 4 runs recorded in this session. Shared trace also receives Simulation Lab and Step 3 entries.")
    current_trace = _get_trace(st.session_state)
    if len(current_trace) == 0:
        st.info("No runs in trace. Run a Step 4 analysis to populate it.")
    else:
        st.dataframe(current_trace.to_dataframe(), use_container_width=True, hide_index=True)
        col_dl, col_clr = st.columns(2)
        col_dl.download_button(
            "Download trace JSON",
            data=current_trace.to_json(),
            file_name="analysis_trace.json",
            mime="application/json",
            use_container_width=True,
        )
        if col_clr.button("Clear trace", use_container_width=True, key="clear_trace_step4"):
            _save_trace(st.session_state, AnalysisTrace())
            st.rerun()
    st.markdown("**Load previous trace**")
    uploaded = st.file_uploader("Upload trace JSON", type="json", key="trace_upload_step4")
    if uploaded is not None:
        try:
            loaded = AnalysisTrace.from_json(uploaded.read().decode())
            _save_trace(st.session_state, loaded)
            st.success(f"Loaded {len(loaded)} trace entries.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not load trace: {exc}")

with tabs[7]:
    st.markdown("### Variance-Based Sensitivity Analysis — Thermal-Hydraulics")
    st.caption(
        "Identifies which uncertain model parameters dominate output variance across the thermal transient. "
        "Re-runs Step 4 N times using Latin Hypercube Sampling. "
        "Normalized SRC² indices (first-order Sobol proxy) sum to 1 at every time step."
    )
    st.info("Sensitivity sweeps force **exploratory** mode regardless of the mode used for the displayed result above.", icon="ℹ️")

    all_params_s4 = step4_uncertain_params(bundle)
    param_names_s4 = [p.name for p in all_params_s4]
    param_labels_s4 = {p.name: f"{p.label} [{p.units}]" if p.units else p.label for p in all_params_s4}

    th4 = bundle.thermal_history
    qoi_candidates_s4 = [
        c
        for c in [
            "core_temp_c",
            "graphite_temp_c",
            "vessel_temp_c",
            "primary_hot_temp_c",
            "primary_cold_temp_c",
            "intermediate_hot_temp_c",
            "intermediate_cold_temp_c",
            "primary_flow_kg_s",
            "intermediate_flow_kg_s",
            "secondary_flow_kg_s",
            "freeze_plug_temp_c",
            "drain_tank_temp_c",
        ]
        if c in th4.columns
    ]

    with st.expander("Configure sensitivity parameters", expanded=True):
        sa_cols_s4 = st.columns([2, 1, 1])
        selected_s4 = sa_cols_s4[0].multiselect(
            "Uncertain parameters",
            options=param_names_s4,
            default=param_names_s4,
            format_func=lambda n: param_labels_s4[n],
            key="s4_sa_params",
        )
        qoi_s4 = sa_cols_s4[1].selectbox(
            "Quantity of interest",
            options=qoi_candidates_s4 if qoi_candidates_s4 else ["core_temp_c"],
            index=0,
            format_func=lambda c: c.replace("_", " ").title(),
            key="s4_sa_qoi",
        )
        n_sa_s4 = int(
            sa_cols_s4[2].number_input(
                "LHS samples (N)",
                min_value=max(len(selected_s4) + 4, 10) if selected_s4 else 10,
                max_value=200,
                value=40,
                step=5,
                key="s4_sa_n",
                help="Each sample re-runs Step 4 in exploratory mode.",
            )
        )
        for p in all_params_s4:
            if p.name in (selected_s4 or []):
                st.caption(f"**{p.label}**: [{p.lower:.3g}, {p.upper:.3g}]{' ' + p.units if p.units else ''} — {p.description}")

    run_s4_sa = st.button("Run Sensitivity Analysis", type="primary", key="run_sa_s4")
    if run_s4_sa:
        st.session_state.pop("s4_sensitivity_result", None)

    if run_s4_sa or "s4_sensitivity_result" in st.session_state:
        if run_s4_sa:
            if not selected_s4:
                st.warning("Select at least one uncertain parameter.")
            else:
                sel_params_s4 = [p for p in all_params_s4 if p.name in selected_s4]
                _prog_bar_s4 = st.progress(0, text="Running LHS samples…")
                result_s4 = run_step4_sensitivity(
                    scope,
                    package,
                    bundle.config,
                    sel_params_s4,
                    qoi_s4,
                    n_sa_s4,
                    step3_bundle=step3_bundle,
                    _basis=bundle.basis,
                    progress_cb=lambda v: _prog_bar_s4.progress(v, text=f"Sample {int(v * n_sa_s4)}/{n_sa_s4}…"),
                )
                _prog_bar_s4.empty()
                if result_s4 is None:
                    st.error("Sensitivity analysis failed — too many failed runs or constant QoI. Try a different QoI or scenario.")
                else:
                    st.session_state["s4_sensitivity_result"] = {
                        "df": result_s4,
                        "params": sel_params_s4,
                        "qoi": qoi_s4,
                        "n": n_sa_s4,
                    }

        cached_s4 = st.session_state.get("s4_sensitivity_result")
        if cached_s4 is not None:
            res_s4 = cached_s4
            st.success(f"Sensitivity computed with N={res_s4['n']} samples. QoI: **{res_s4['qoi'].replace('_', ' ').title()}**")
            st.plotly_chart(
                plot_sensitivity_stack(
                    res_s4["df"], res_s4["params"], "Step 4 — Sensitivity Budget", res_s4["qoi"].replace("_", " ").title()
                ),
                use_container_width=True,
                config=PLOTLY_CONFIG,
            )
            st.plotly_chart(
                plot_sensitivity_bar(res_s4["df"], res_s4["params"], "Step 4", res_s4["qoi"].replace("_", " ").title()),
                use_container_width=True,
                config=PLOTLY_CONFIG,
            )
            with st.expander("Raw sensitivity indices (time series)"):
                st.dataframe(res_s4["df"].round(4), use_container_width=True, hide_index=True)
                st.download_button(
                    "Download sensitivity CSV",
                    data=res_s4["df"].to_csv(index=False),
                    file_name=f"step4_sensitivity_{res_s4['qoi']}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
    else:
        st.info("Configure the parameters above and click **Run Sensitivity Analysis**.")
