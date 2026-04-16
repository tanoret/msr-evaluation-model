from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_em import (  # noqa: E402
    Step3Config,
    applicable_scenarios,
    build_step3_default_config,
    build_step3_export_bundle,
    build_variant_profile,
    bundle_to_json,
    bundle_to_yaml,
    run_step3_analysis,
    step3_scenario_description,
    step3_scenario_label,
    synthesize_design,
)
from msr_em.page_helpers import get_scope_payload, scope_badges, validate_scope_payload, validation_error_text  # noqa: E402
from msr_em.step3_plotly import figures_for_bundle  # noqa: E402
from msr_em.ui_theme import inject_pro_theme, render_card_grid, render_hero, render_kpi_row, render_contextual_help, render_help_box  # noqa: E402
from msr_em.help_system import render_global_help_sidebar  # noqa: E402

# Inject professional theme
inject_pro_theme()

# Add global help to sidebar
render_global_help_sidebar()

PLOTLY_CONFIG = {
    "displaylogo": False,
    "responsive": True,
    "toImageButtonOptions": {
        "format": "png",
        "filename": "neutronics_results",
        "height": 1000,
        "width": 1600,
        "scale": 2
    }
}

render_hero(
    "Step 3: Neutronics & Kinetics",
    "Run the Step 3 reduced-order neutronics, flowing-fuel kinetics, depletion, off-gas, and precipitation analysis with production-style dashboards and an OpenMC-ready export path.",
    ["Flowing Fuel", "OpenMC Ready", "Depletion", "Off-Gas Chemistry"],
)

render_contextual_help("neutronics")

# Demonstration Disclaimer
st.warning("""
⚠️ **DEMONSTRATION PURPOSES ONLY** - This neutronics analysis uses reduced-order models for exploration and scoping studies.
Results are NOT qualified for licensing or safety analysis. All neutronics calculations must be independently verified
using qualified Monte Carlo codes and methods before use in engineering or regulatory contexts.
""")

payload = get_scope_payload(st.session_state)
try:
    scope = validate_scope_payload(payload)
except ValidationError as exc:
    st.error("The active Step 1 scope is not valid. Fix the scope on the main page before running Step 3.")
    st.code(validation_error_text(exc), language="text")
    st.stop()

package = synthesize_design(scope)
default_cfg = build_step3_default_config(scope)
allowed_scenarios = applicable_scenarios(scope)
profile = build_variant_profile(scope)

render_hero(
    "Flowing-fuel neutronics and kinetics",
    "This page auto-activates precursor transport, feedback tracking, off-gas, precipitation, and depletion models from the active Step 1 configuration.",
    scope_badges(scope) + profile.recommended_transients[:2],
)
render_card_grid(
    [
        {"title": "Neutronics emphasis", "detail": ", ".join(profile.emphasized_metrics[:5])},
        {"title": "Flowing-fuel flags", "detail": ", ".join(flag for flag in profile.modeling_flags if "kinetics" in flag or "chemistry" in flag or "precursor" in flag) or ", ".join(profile.modeling_flags[:4])},
        {"title": "Scenario cue", "detail": ", ".join(profile.recommended_transients[:4])},
    ],
    columns_per_row=3,
)

render_help_box(
    "Step 3 Analysis Overview",
    "This page runs neutronics with flowing-fuel effects including delayed-neutron precursor transport, temperature feedback, depletion burnup, off-gas removal, and fission product precipitation. Engine selection: 'surrogate' uses fast reduced-order models, 'openmc_if_available' upgrades to Monte Carlo if OpenMC is installed, 'openmc_required' enforces full Monte Carlo.",
    "☢️"
)

st.markdown("### Analysis Configuration")
st.caption("Configure neutronics solver, kinetics parameters, chemistry models, and transient scenario")
row1 = st.columns(4)
mode = row1[0].selectbox("Runtime mode", ["exploratory", "engineering", "review", "custom"], index=["exploratory", "engineering", "review", "custom"].index(default_cfg.mode))
engine = row1[1].selectbox("Engine", ["surrogate", "openmc_if_available", "openmc_required"], index=["surrogate", "openmc_if_available", "openmc_required"].index(default_cfg.monte_carlo.engine))
scenario = row1[2].selectbox("Transient scenario", allowed_scenarios, format_func=step3_scenario_label, index=allowed_scenarios.index(default_cfg.transient.scenario) if default_cfg.transient.scenario in allowed_scenarios else 0)
tally_resolution = row1[3].selectbox("Flux mesh resolution", ["low", "medium", "high"], index=["low", "medium", "high"].index(default_cfg.monte_carlo.tally_resolution))

row2 = st.columns(5)
particles_per_batch = int(row2[0].number_input("Particles / batch", min_value=1_000, value=int(default_cfg.monte_carlo.particles_per_batch), step=10_000))
inactive_batches = int(row2[1].number_input("Inactive batches", min_value=1, value=int(default_cfg.monte_carlo.inactive_batches), step=5))
active_batches = int(row2[2].number_input("Active batches", min_value=1, value=int(default_cfg.monte_carlo.active_batches), step=5))
seed = int(row2[3].number_input("Random seed", min_value=1, value=int(default_cfg.monte_carlo.seed), step=1))
rel_err = float(row2[4].number_input("Relative error target (0 disables)", min_value=0.0, max_value=0.5, value=0.0 if default_cfg.monte_carlo.relative_error_target is None else float(default_cfg.monte_carlo.relative_error_target), step=0.001, format="%.3f"))

row3 = st.columns(5)
delayed_groups = int(row3[0].selectbox("Delayed-neutron groups", [1, 2, 3, 6, 8], index=[1, 2, 3, 6, 8].index(default_cfg.kinetics.delayed_groups)))
time_step_min_s = float(row3[1].number_input("Minimum time step (s)", min_value=0.001, value=float(default_cfg.kinetics.time_step_min_s), step=0.01, format="%.3f"))
time_step_max_s = float(row3[2].number_input("Maximum time step (s)", min_value=0.01, value=float(default_cfg.kinetics.time_step_max_s), step=0.1))
branch_refresh_threshold_pcm = float(row3[3].number_input("Branch refresh threshold (pcm)", min_value=1.0, value=float(default_cfg.kinetics.branch_refresh_threshold_pcm), step=25.0))
end_time_s = float(row3[4].number_input("Transient end time (s)", min_value=10.0, value=float(default_cfg.transient.end_time_s), step=60.0))

row4 = st.columns(5)
event_time_s = float(row4[0].number_input("Event time (s)", min_value=1.0, value=float(default_cfg.transient.event_time_s), step=10.0))
load_follow_target_frac = float(row4[1].number_input("Load-follow target fraction", min_value=0.05, max_value=1.25, value=float(default_cfg.transient.load_follow_target_frac), step=0.05))
reactivity_step_pcm = float(row4[2].number_input("Reactivity step (pcm)", min_value=-2500.0, max_value=2500.0, value=float(default_cfg.transient.reactivity_step_pcm), step=25.0))
operator_action_time_s = float(row4[3].number_input("Operator action time (s)", min_value=1.0, value=float(default_cfg.transient.operator_action_time_s), step=10.0))
minimum_output_dt_s = float(row4[4].number_input("Minimum output cadence (s)", min_value=0.1, value=float(default_cfg.transient.minimum_output_dt_s), step=0.1))

with st.expander("Chemistry, depletion, and advanced settings"):
    c1, c2, c3, c4 = st.columns(4)
    depletion_enabled = bool(c1.checkbox("Enable depletion", value=bool(default_cfg.depletion.enabled)))
    depletion_steps = int(c2.number_input("Depletion steps", min_value=1, value=int(default_cfg.depletion.steps), step=1))
    depletion_step_days = float(c3.number_input("Days per depletion step", min_value=1.0, value=float(default_cfg.depletion.step_days), step=1.0))
    depletion_power_fraction = float(c4.number_input("Depletion power fraction", min_value=0.05, max_value=1.2, value=float(default_cfg.depletion.power_fraction), step=0.05))

    c5, c6, c7, c8 = st.columns(4)
    include_online_processing = bool(c5.checkbox("Include online processing", value=bool(default_cfg.depletion.include_online_processing)))
    offgas_model = c6.selectbox("Off-gas model", ["disabled", "simple", "dynamic"], index=["disabled", "simple", "dynamic"].index(default_cfg.chemistry.offgas_model))
    precipitation_model = c7.selectbox("Precipitation model", ["none", "solubility", "gibbs_pseudo_equilibrium"], index=["none", "solubility", "gibbs_pseudo_equilibrium"].index(default_cfg.chemistry.precipitation_model))
    enable_gibbs_backend = bool(c8.checkbox("Enable Gibbs-style backend", value=bool(default_cfg.chemistry.enable_gibbs_backend)))

    c9, c10, c11, c12 = st.columns(4)
    offgas_stripping_factor = float(c9.number_input("Off-gas stripping factor", min_value=0.0, value=float(default_cfg.chemistry.offgas_stripping_factor), step=0.05))
    holdup_volume_m3 = float(c10.number_input("Holdup volume (m3)", min_value=0.0, value=float(default_cfg.chemistry.holdup_volume_m3), step=0.1))
    cleanup_factor = float(c11.number_input("Cleanup factor", min_value=0.0, value=float(default_cfg.chemistry.cleanup_factor), step=0.05))
    line_blockage_fraction = float(c12.number_input("Line blockage fraction", min_value=0.0, max_value=1.0, value=float(default_cfg.transient.line_blockage_fraction), step=0.05))

    c13, c14, c15 = st.columns(3)
    air_ingress_rate_frac_per_s = float(c13.number_input("Air ingress rate fraction / s", min_value=0.0, value=float(default_cfg.transient.air_ingress_rate_frac_per_s), step=0.0001, format="%.4f"))
    trip_logic_enabled = bool(c14.checkbox("Trip logic enabled", value=bool(default_cfg.controls.trip_logic_enabled)))
    operator_actions_enabled = bool(c15.checkbox("Operator actions enabled", value=bool(default_cfg.controls.operator_actions_enabled)))

st.info(step3_scenario_description(scenario) or "Scenario description unavailable.")

run_cols = st.columns([1, 1, 4])
run_clicked = run_cols[0].button("Run Step 3", type="primary", use_container_width=True)
clear_clicked = run_cols[1].button("Clear results", use_container_width=True)
if clear_clicked:
    st.session_state.pop("step3_bundle", None)

if run_clicked:
    try:
        cfg = Step3Config(
            mode=mode,
            monte_carlo={
                "engine": engine,
                "particles_per_batch": particles_per_batch,
                "inactive_batches": inactive_batches,
                "active_batches": active_batches,
                "seed": seed,
                "tally_resolution": tally_resolution,
                "relative_error_target": None if rel_err == 0.0 else rel_err,
            },
            depletion={
                "enabled": depletion_enabled,
                "steps": depletion_steps,
                "step_days": depletion_step_days,
                "power_fraction": depletion_power_fraction,
                "include_online_processing": include_online_processing,
            },
            kinetics={
                "delayed_groups": delayed_groups,
                "time_step_min_s": time_step_min_s,
                "time_step_max_s": time_step_max_s,
                "branch_refresh_threshold_pcm": branch_refresh_threshold_pcm,
            },
            controls={
                "reactivity_control_mode": default_cfg.controls.reactivity_control_mode,
                "trip_logic_enabled": trip_logic_enabled,
                "operator_actions_enabled": operator_actions_enabled,
            },
            chemistry={
                "offgas_model": offgas_model,
                "precipitation_model": precipitation_model,
                "redox_basis": default_cfg.chemistry.redox_basis,
                "offgas_stripping_factor": offgas_stripping_factor,
                "holdup_volume_m3": holdup_volume_m3,
                "cleanup_factor": cleanup_factor,
                "enable_gibbs_backend": enable_gibbs_backend,
            },
            transient={
                "scenario": scenario,
                "end_time_s": end_time_s,
                "event_time_s": event_time_s,
                "minimum_output_dt_s": minimum_output_dt_s,
                "load_follow_target_frac": load_follow_target_frac,
                "reactivity_step_pcm": reactivity_step_pcm,
                "operator_action_time_s": operator_action_time_s,
                "line_blockage_fraction": line_blockage_fraction,
                "air_ingress_rate_frac_per_s": air_ingress_rate_frac_per_s,
            },
        )
        with st.spinner("Running Step 3 analysis..."):
            bundle = run_step3_analysis(scope, package, cfg)
        st.session_state["step3_bundle"] = bundle
        st.success("Step 3 analysis completed.")
    except ValidationError as exc:
        st.error("Step 3 configuration is invalid.")
        st.code(validation_error_text(exc), language="text")
    except Exception as exc:  # noqa: BLE001
        st.error(f"Step 3 failed: {exc}")

bundle = st.session_state.get("step3_bundle")
if bundle is None:
    st.warning("No Step 3 results yet. Configure the analysis and click Run Step 3.")
    st.stop()

figures = figures_for_bundle(bundle)
export_bytes = build_step3_export_bundle(scope, package, bundle)
metadata_json = bundle_to_json(bundle)
metadata_yaml = bundle_to_yaml(bundle)

render_kpi_row([
    {"label": "k-eff", "value": f"{bundle.state_point.keff:.5f}", "detail": f"±{bundle.state_point.keff_sigma_pcm:.0f} pcm statistical proxy"},
    {"label": "beta-eff", "value": f"{bundle.state_point.beta_eff:.5f}", "detail": "Effective delayed-neutron fraction"},
    {"label": "Peak power", "value": f"{bundle.transient_summary.peak_power_frac:.2f} pu", "detail": bundle.transient_summary.scenario.replace("_", " ")},
    {"label": "Peak fuel temp", "value": f"{bundle.transient_summary.peak_fuel_temp_c:.1f} C", "detail": "Transient maximum"},
])

if bundle.warnings:
    with st.expander("Warnings and execution notes", expanded=True):
        for warning in bundle.warnings:
            st.markdown(f"- {warning}")

st.download_button(
    "Download Step 3 export bundle (.zip)",
    data=export_bytes,
    file_name=f"{package.variant_id}_step3_bundle.zip",
    mime="application/zip",
    use_container_width=True,
)

tabs = st.tabs(["State point", "Flux maps", "Transient dashboard", "Precursor & chemistry", "Depletion", "Raw exports"])

with tabs[0]:
    st.plotly_chart(figures["state_point_tradeoff"], use_container_width=True, config=PLOTLY_CONFIG)
    st.plotly_chart(figures["branch_library"], use_container_width=True, config=PLOTLY_CONFIG)
    st.dataframe(pd.DataFrame([bundle.state_point.model_dump(mode="json")]), use_container_width=True)

with tabs[1]:
    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(figures["radial_flux"], use_container_width=True, config=PLOTLY_CONFIG)
    with c2:
        st.plotly_chart(figures["axial_flux"], use_container_width=True, config=PLOTLY_CONFIG)
    if bundle.flux_snapshots:
        st.write("Additional snapshots")
        cols = st.columns(min(3, len(bundle.flux_snapshots)))
        for idx, (key, array) in enumerate(bundle.flux_snapshots.items()):
            with cols[idx % len(cols)]:
                from msr_em.step3_plotly import flux_heatmap  # local import to avoid clutter  # noqa: E402
                st.plotly_chart(flux_heatmap(array, key.replace("_", " ").title(), "x", "y"), use_container_width=True, config=PLOTLY_CONFIG)

with tabs[2]:
    st.plotly_chart(figures["transient_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.subheader("Event log")
    st.dataframe(pd.DataFrame(bundle.event_log), use_container_width=True, hide_index=True)

with tabs[3]:
    st.plotly_chart(figures["precursor_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.plotly_chart(figures["chemistry_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    c3, c4 = st.columns(2)
    with c3:
        st.dataframe(bundle.precursor_history.head(60), use_container_width=True, hide_index=True)
    with c4:
        st.dataframe(bundle.chemistry_history.head(60), use_container_width=True, hide_index=True)

with tabs[4]:
    st.plotly_chart(figures["depletion_dashboard"], use_container_width=True, config=PLOTLY_CONFIG)
    st.dataframe(bundle.depletion_history, use_container_width=True, hide_index=True)

with tabs[5]:
    st.download_button("Download OpenMC starter deck", bundle.openmc_script, file_name=f"{package.variant_id}_openmc_step3.py", mime="text/x-python", use_container_width=True)
    st.text_area("Step 3 metadata YAML", metadata_yaml, height=280)
    st.text_area("Step 3 metadata JSON", metadata_json, height=280)
    st.download_button("Download transient history CSV", bundle.transient_history.to_csv(index=False), file_name=f"{package.variant_id}_step3_transient_history.csv", mime="text/csv", use_container_width=True)
    st.download_button("Download depletion history CSV", bundle.depletion_history.to_csv(index=False), file_name=f"{package.variant_id}_step3_depletion_history.csv", mime="text/csv", use_container_width=True)
