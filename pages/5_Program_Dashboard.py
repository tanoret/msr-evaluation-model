from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_em import activation_matrix, build_variant_profile, synthesize_design  # noqa: E402
from msr_em.cad_viz import make_blueprint_figure, make_system_network  # noqa: E402
from msr_em.page_helpers import get_scope_payload, scope_badges, validate_scope_payload, validation_error_text  # noqa: E402
from msr_em.ui_theme import (  # noqa: E402
    inject_pro_theme,
    render_card_grid,
    render_hero,
    render_kpi_row,
    render_contextual_help,
    render_help_box,
    render_status_badge,
)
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
        "filename": "msr_dashboard",
        "height": 1000,
        "width": 1600,
        "scale": 2
    }
}

render_hero(
    "Step 6: Program Dashboard",
    "Executive overview of the active Step 1 scope and how it drives the downstream EM workflows.",
    ["Variant Intelligence", "Activation Matrix", "System Status", "Analytics"],
)

render_contextual_help("dashboard")

payload = get_scope_payload(st.session_state)
try:
    scope = validate_scope_payload(payload)
    # Show success status badge
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        render_status_badge("success", "Scope Validation")
except ValidationError as exc:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        render_status_badge("error", "Scope Validation")
    st.error("The active Step 1 scope is not valid yet. Complete the scope before using the dashboard.")
    st.code(validation_error_text(exc), language="text")
    st.stop()

profile = build_variant_profile(scope)
package = synthesize_design(scope)

render_hero("Variant intelligence dashboard", profile.summary, scope_badges(scope) + [profile.layout_mode])
render_kpi_row([
    {"label": "Active systems", "value": str(len(profile.active_systems)), "detail": "Major synthesized plant subsystems"},
    {"label": "Priority transients", "value": str(len(profile.recommended_transients)), "detail": "Variant-driven transient library emphasis"},
    {"label": "Hazard themes", "value": str(len(profile.hazards)), "detail": "Safety and operability focus areas"},
    {"label": "Components", "value": str(len(package.components)), "detail": "Current Step 2 equipment inventory"},
])
render_card_grid(
    [
        {"title": "Modeling flags", "detail": ", ".join(profile.modeling_flags[:6])},
        {"title": "Operator focus", "detail": ", ".join(profile.operator_focus[:5])},
        {"title": "Metric emphasis", "detail": ", ".join(profile.emphasized_metrics[:6])},
    ],
    columns_per_row=3,
)

render_help_box(
    "Plant Visualizations",
    "The blueprint shows the parametric layout generated from your scope. The system network diagram illustrates major fluid and signal pathways between subsystems.",
    "🏗️"
)

col1, col2 = st.columns([1.1, 0.9])
with col1:
    st.markdown("**Parametric Plant Blueprint**")
    st.plotly_chart(make_blueprint_figure(package, scope), use_container_width=True, config=PLOTLY_CONFIG)
with col2:
    st.markdown("**System Network Diagram**")
    st.plotly_chart(make_system_network(package), use_container_width=True, config=PLOTLY_CONFIG)

st.markdown("---")
st.subheader("Cross-step activation matrix")
st.caption("This matrix shows which features and modules are activated based on your Step 1 scope configuration.")
st.dataframe(activation_matrix(scope), use_container_width=True, hide_index=True)

step3_bundle = st.session_state.get("step3_bundle")
step4_bundle = st.session_state.get("step4_bundle")
summary_cards = []
if step3_bundle is not None:
    summary_cards.append({
        "title": "Latest Step 3 result",
        "detail": f"{step3_bundle.transient_summary.scenario.replace('_', ' ')} | peak power {step3_bundle.transient_summary.peak_power_frac:.2f} pu | peak fuel temp {step3_bundle.transient_summary.peak_fuel_temp_c:.1f} C",
    })
if step4_bundle is not None:
    summary_cards.append({
        "title": "Latest Step 4 result",
        "detail": f"{step4_bundle.summary.scenario.replace('_', ' ')} | peak core temp {step4_bundle.summary.peak_core_temp_c:.1f} C | min primary flow {step4_bundle.summary.min_primary_flow_kg_s:.1f} kg/s",
    })
if summary_cards:
    st.subheader("Latest run summaries")
    render_card_grid(summary_cards, columns_per_row=max(1, len(summary_cards)))
else:
    st.info("Run Step 3 or Step 4 to surface latest analysis summaries here.")
