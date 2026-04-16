from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_em import (  # noqa: E402
    build_variant_profile,
    default_provider_model,
    explain_provider_error,
    local_fallback_review,
    provider_key_from_env,
    run_provider_review,
    synthesize_design,
)
from msr_em.page_helpers import get_scope_payload, scope_badges, validate_scope_payload, validation_error_text  # noqa: E402
from msr_em.ui_theme import inject_pro_theme, render_card_grid, render_hero  # noqa: E402
from msr_em.help_system import render_global_help_sidebar  # noqa: E402

# Inject professional theme
inject_pro_theme()

# Add global help to sidebar
render_global_help_sidebar()

render_hero(
    "Step 7: AI Copilot",
    "Optional provider-backed engineering review for the generated plant baseline. The autonomous synthesis, diagrams, and simulations work without any external model key.",
    ["Optional", "AI Review", "Engineering Analysis", "LLM Integration"],
)

payload = get_scope_payload(st.session_state)
try:
    scope = validate_scope_payload(payload)
except ValidationError as exc:
    st.error("The active Step 1 scope is not valid. Fix the scope on the main page before using the copilot.")
    st.code(validation_error_text(exc), language="text")
    st.stop()

package = synthesize_design(scope)
profile = build_variant_profile(scope)
render_hero("Engineering copilot review", "Use deterministic checks first, then optionally add OpenAI or Anthropic review for critique, gap-finding, and polish.", scope_badges(scope) + profile.recommended_transients[:2])
render_card_grid([
    {"title": "Review focus", "detail": ", ".join(profile.hazards[:4])},
    {"title": "Likely operator focus", "detail": ", ".join(profile.operator_focus[:4])},
    {"title": "Plant package basis", "detail": f"{len(package.systems)} systems | {len(package.components)} components | {len(package.interfaces)} interfaces"},
], columns_per_row=3)

focus = st.selectbox(
    "Review focus",
    [
        "overall",
        "control logic",
        "protection setpoints",
        "P&ID completeness",
        "chemistry and materials",
        "drain and shutdown behavior",
        "instrumentation coverage",
        "CAD / interface realism",
    ],
)

st.subheader("Deterministic local review")
st.text_area("Baseline review", local_fallback_review(package, focus=focus), height=320)

st.subheader("Provider-backed review")
provider = st.radio("Provider", ["openai", "anthropic"], horizontal=True)
default_key = provider_key_from_env(provider)
model = st.text_input("Model", value=default_provider_model(provider))
api_key = st.text_input("API key", value=default_key, type="password")

st.info("Enter the key here for the current session, or provide it as an environment variable or Streamlit secret on the server.")

if st.button("Run provider review", type="primary"):
    if not api_key:
        st.warning("Provide an API key to run the provider-backed review.")
    else:
        with st.spinner("Requesting engineering review..."):
            try:
                review_text = run_provider_review(package, provider=provider, api_key=api_key, model=model, focus=focus)
                st.text_area("Provider review", review_text, height=420)
            except Exception as exc:  # noqa: BLE001
                st.error(explain_provider_error(exc))

with st.expander("What the copilot sees"):
    st.write(package.architecture_summary)
    st.write(f"Systems: {len(package.systems)} | Components: {len(package.components)} | Interfaces: {len(package.interfaces)}")
    st.write("Representative assumptions:")
    for item in package.design_assumptions[:8]:
        st.markdown(f"- {item}")
