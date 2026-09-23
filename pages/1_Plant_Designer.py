from __future__ import annotations

from pathlib import Path

import streamlit as st
import streamlit.components.v1 as stc
from pydantic import ValidationError

from msr_em import (
    activation_matrix,
    build_export_bundle,
    build_variant_profile,
    package_to_json,
    package_to_markdown,
    package_to_yaml,
    readiness_items,
    synthesize_design,
)
from msr_em.cad_ui import render_cad_layout, render_cad_workspace
from msr_em.cad_viz import (
    make_control_simulation_plot,
    make_controls_sankey,
    make_instrumentation_heatmap,
    make_interface_flow_chart,
    make_materials_chart,
    make_system_network,
)
from msr_em.help_system import render_global_help_sidebar
from msr_em.page_helpers import (
    get_scope_payload,
    load_scope_text_into_session,
    normalize_records,
    scope_badges,
    validate_scope_payload,
    validation_error_text,
)
from msr_em.ui_theme import inject_pro_theme, render_card_grid, render_contextual_help, render_hero, render_kpi_row

# Inject professional theme
inject_pro_theme()

# Add global help to sidebar
render_global_help_sidebar()

PLOTLY_CONFIG = {
    "displaylogo": False,
    "responsive": True,
    "toImageButtonOptions": {"format": "png", "filename": "plant_design", "height": 1000, "width": 1600, "scale": 2},
}

render_hero(
    "Step 2: Autonomous Plant Designer",
    "Generate the controlled plant configuration baseline, conceptual PFD/P&ID, interfaces, instrumentation, controls, and a parametric CAD-style layout directly from the active Step 1 scope.",
    ["Autonomous Synthesis", "P&ID Generation", "3D Layout", "Control Loops"],
)

render_contextual_help("plant_designer")

# Demonstration Disclaimer
st.warning("""
⚠️ **DEMONSTRATION PURPOSES ONLY** - This autonomous plant design synthesis generates conceptual engineering artifacts
for exploration and scoping studies. Generated P&IDs, control loops, and specifications are NOT qualified for construction,
licensing, or detailed design. All design outputs must be independently validated and developed using qualified engineering
methods before use in engineering or regulatory contexts.
""")

payload = get_scope_payload(st.session_state)

with st.expander("Load a different Step 1 scope for this page"):
    uploaded = st.file_uploader("Import scope JSON or YAML", type=["json", "yaml", "yml"], key="plant_designer_upload")
    if uploaded is not None:
        try:
            scope = load_scope_text_into_session(
                st.session_state,
                uploaded.getvalue().decode("utf-8"),
                Path(uploaded.name).suffix,
            )
            payload = scope.to_clean_dict()
            st.success("Loaded scope into session state.")
        except Exception as exc:
            st.error(f"Could not load scope: {exc}")

try:
    scope = validate_scope_payload(payload)
except ValidationError as exc:
    st.error("The current Step 1 scope is not valid. Fix the scope on the main page before generating Step 2 artifacts.")
    st.code(validation_error_text(exc), language="text")
    st.stop()

# Detail level selector for component synthesis
st.subheader("Component Detail Level")
st.caption(
    "Select the level of engineering detail for systems and components. Higher detail levels generate more realistic MSR designs with additional subsystems and components."
)

detail_level = st.radio(
    "Select detail level:",
    options=["minimal", "standard", "detailed", "comprehensive"],
    index=1,  # Default to "standard"
    format_func=lambda x: {
        "minimal": "Minimal · Major plant equipment",
        "standard": "Standard · Equipment and reactor assemblies",
        "detailed": "Detailed · Valves, instruments and support systems",
        "comprehensive": "Comprehensive · Expanded equipment inventory",
    }[x],
    horizontal=False,
    help="Higher detail levels provide more realistic MSR plant designs but may take longer to visualize.",
)

package = synthesize_design(scope, detail_level=detail_level)
profile = build_variant_profile(scope)
export_bundle = build_export_bundle(scope, package)

render_hero(
    "Autonomous plant baseline synthesis",
    profile.summary,
    [*scope_badges(scope), profile.layout_mode],
)
render_kpi_row(
    [
        {"label": "Systems", "value": str(len(package.systems)), "detail": "Autonomously synthesized plant systems"},
        {"label": "Components", "value": str(len(package.components)), "detail": "Tagged equipment and boundaries"},
        {"label": "Interfaces", "value": str(len(package.interfaces)), "detail": "Material, heat, and signal connections"},
        {
            "label": "Controls / trips",
            "value": f"{len(package.control_loops)} / {len(package.trips)}",
            "detail": "Generated automatic and protective logic",
        },
    ]
)
render_card_grid([{"title": item["title"], "detail": item["detail"]} for item in readiness_items(scope)], columns_per_row=4)

st.download_button(
    "Download full design bundle (.zip)",
    data=export_bundle,
    file_name=f"msr_em_design_bundle_{package.variant_id}.zip",
    mime="application/zip",
    use_container_width=True,
)

network_fig = make_system_network(package)
instr_fig = make_instrumentation_heatmap(package)
controls_fig = make_controls_sankey(package)
materials_fig = make_materials_chart(package)
flow_fig = make_interface_flow_chart(package)
simulation_fig = make_control_simulation_plot(package)

raw_tabs = st.tabs(
    [
        "Overview",
        "Layout",
        "CAD",
        "Systems & controls",
        "PFD",
        "P&ID",
        "Data tables",
        "Raw exports",
    ]
)

with raw_tabs[0]:
    left, right = st.columns([1.2, 1])
    with left:
        st.subheader("Architecture summary")
        st.caption("AI-generated architectural summary of the synthesized plant design")
        st.write(package.architecture_summary)
        st.markdown("---")
        st.subheader("Control narrative")
        st.caption("Summary of the autonomous control philosophy and protection strategy")
        st.write(package.control_narrative)
        st.markdown("---")
        st.subheader("Variant-driven activation matrix")
        st.caption("Shows which features are active based on your design variant")
        st.dataframe(activation_matrix(scope), use_container_width=True, hide_index=True)
    with right:
        render_card_grid(
            [
                {"title": "Active systems", "detail": ", ".join(profile.active_systems[:6])},
                {"title": "Emphasized metrics", "detail": ", ".join(profile.emphasized_metrics[:6])},
                {"title": "Priority hazards", "detail": ", ".join(profile.hazards[:5])},
            ],
            columns_per_row=1,
        )

with raw_tabs[1]:
    st.subheader("Plant Layout and System Architecture")
    render_cad_layout(package)
    with st.expander("System connections and process flows"):
        d1, d2 = st.columns(2)
        with d1:
            st.plotly_chart(network_fig, use_container_width=True, config=PLOTLY_CONFIG)
        with d2:
            st.plotly_chart(flow_fig, use_container_width=True, config=PLOTLY_CONFIG)

with raw_tabs[2]:
    render_cad_workspace(package)

with raw_tabs[3]:
    e1, e2 = st.columns(2)
    with e1:
        st.plotly_chart(instr_fig, use_container_width=True, config=PLOTLY_CONFIG)
        st.plotly_chart(materials_fig, use_container_width=True, config=PLOTLY_CONFIG)
    with e2:
        st.plotly_chart(controls_fig, use_container_width=True, config=PLOTLY_CONFIG)

    st.markdown("---")
    st.subheader("Interactive Control & Instrument Simulation")
    st.caption(
        "Select a control loop or instrument to simulate its dynamic response to setpoint changes, disturbances, and measurement dynamics"
    )
    st.plotly_chart(simulation_fig, use_container_width=True, config=PLOTLY_CONFIG)

    st.markdown("---")
    st.subheader("Control loops")
    st.dataframe(normalize_records(package.control_loops), use_container_width=True, hide_index=True)
    st.subheader("Trips and protective actuations")
    st.dataframe(normalize_records(package.trips), use_container_width=True, hide_index=True)

with raw_tabs[4]:
    st.subheader("Autonomous process flow diagram")
    st.caption("Interactive PFD - drag components to reposition and avoid text overlap")
    stc.html(package.pfd_svg, height=900, scrolling=True)

with raw_tabs[5]:
    st.subheader("Autonomous simplified P&ID")
    st.caption("Interactive P&ID - drag components to reposition and avoid text overlap")
    stc.html(package.pid_svg, height=1050, scrolling=True)

with raw_tabs[6]:
    subtabs = st.tabs(["Systems", "Components", "Interfaces", "Instruments", "Modes & sequences", "Assumptions"])
    with subtabs[0]:
        st.dataframe(normalize_records(package.systems), use_container_width=True, hide_index=True)
    with subtabs[1]:
        st.dataframe(normalize_records(package.components), use_container_width=True, hide_index=True)
    with subtabs[2]:
        st.dataframe(normalize_records(package.interfaces), use_container_width=True, hide_index=True)
    with subtabs[3]:
        st.dataframe(normalize_records(package.instruments), use_container_width=True, hide_index=True)
    with subtabs[4]:
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Operating modes")
            st.dataframe(normalize_records(package.modes), use_container_width=True, hide_index=True)
        with col2:
            st.subheader("Startup sequence")
            st.dataframe(normalize_records(package.startup_sequence), use_container_width=True, hide_index=True)
            st.subheader("Shutdown sequence")
            st.dataframe(normalize_records(package.shutdown_sequence), use_container_width=True, hide_index=True)
    with subtabs[5]:
        for idx, assumption in enumerate(package.design_assumptions, start=1):
            st.markdown(f"**{idx}.** {assumption}")

with raw_tabs[7]:
    markdown_payload = package_to_markdown(scope, package)
    st.download_button(
        "Download plant package (.json)",
        data=package_to_json(package),
        file_name=f"plant_design_{package.variant_id}.json",
        mime="application/json",
        use_container_width=True,
    )
    st.download_button(
        "Download Markdown baseline",
        data=markdown_payload,
        file_name=f"plant_design_{package.variant_id}.md",
        mime="text/markdown",
        use_container_width=True,
    )
    st.text_area("Plant package YAML", package_to_yaml(package), height=320)
    st.text_area("Plant package JSON", package_to_json(package), height=320)
