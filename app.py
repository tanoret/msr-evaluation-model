from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_em.ui_theme import (  # noqa: E402
    inject_pro_theme,
    render_hero,
    render_card_grid,
    render_feature_grid,
    render_status_badge,
)

st.set_page_config(
    page_title="MSR Evaluation Model Platform - Home",
    page_icon="⚛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_pro_theme()


def main() -> None:
    # Hero Section
    render_hero(
        "MSR Evaluation Model Platform",
        "A comprehensive digital engineering platform for molten-salt reactor scope definition, autonomous design synthesis, neutronics analysis, and thermal-hydraulic evaluation.",
        ["Digital Twin", "Autonomous Design", "Regulatory Ready", "OpenMC Integration"],
    )

    # Demonstration Disclaimer
    st.warning("""
⚠️ **DEMONSTRATION AND EDUCATIONAL PURPOSES ONLY**

This platform is provided for **demonstration, educational, and research purposes only**.
It is **NOT qualified for licensing, safety analysis, or production nuclear design work**.
All results should be independently verified using qualified codes and methods before
use in any engineering or regulatory context.
    """)

    # Welcome Section
    st.markdown("## Welcome")
    st.markdown("""
    The **MSR Evaluation Model Platform** is a professional-grade tool for nuclear engineers, researchers, and designers
    working with molten-salt reactor (MSR) technology. This platform guides you through a structured 7-step workflow
    from initial scope definition to comprehensive multi-physics analysis.
    """)

    st.markdown("---")

    # Purpose Section
    st.markdown("## 🎯 Purpose & Capabilities")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### What This Platform Does")
        st.markdown("""
        - **Scope Definition**: Define formal evaluation contracts with validated requirements
        - **Autonomous Design**: Generate complete plant designs from high-level specifications
        - **Neutronics Analysis**: OpenMC-ready flowing-fuel neutronics and depletion modeling
        - **Thermal Analysis**: Comprehensive thermal-hydraulic and heat transfer simulation
        - **Controls Synthesis**: Automatic control loop and protection system generation
        - **Validation & Export**: Multi-format export with traceability and validation
        """)

    with col2:
        st.markdown("### Who Should Use This")
        st.markdown("""
        - **Nuclear Engineers**: Design and analyze MSR systems
        - **Reactor Designers**: Evaluate design variants and trade-offs
        - **Researchers**: Conduct parametric studies and sensitivity analysis
        - **Regulatory Analysts**: Generate safety basis documentation
        - **Students & Educators**: Learn MSR design principles
        """)

    st.markdown("---")

    # Workflow Overview
    st.markdown("## 📊 7-Step Workflow")
    st.markdown("""
    The platform follows a structured approach to ensure completeness and traceability:
    """)

    workflow_cards = [
        {
            "title": "Step 1: Scope Builder",
            "detail": "Define mission, design variant, model boundary, metrics, safety basis, and evidence requirements. This creates the formal scope contract that drives all downstream analysis.",
        },
        {
            "title": "Step 2: Plant Designer",
            "detail": "Autonomous synthesis of complete plant design including systems, components, interfaces, control loops, instrumentation, and P&ID diagrams.",
        },
        {
            "title": "Step 3: Neutronics & Kinetics",
            "detail": "Flowing-fuel neutronics modeling with OpenMC integration, delayed-neutron precursor tracking, chemistry simulation, and depletion analysis.",
        },
        {
            "title": "Step 4: Thermal-Hydraulics",
            "detail": "Thermal-hydraulic analysis including phase change, heat transfer, flow regime characterization, and energy balance validation.",
        },
        {
            "title": "Step 5: Simulation Lab",
            "detail": "Reduced-order plant transient simulations for startup, shutdown, load-following, and accident scenarios.",
        },
        {
            "title": "Step 6: Program Dashboard",
            "detail": "Executive overview with variant intelligence, key metrics, and cross-step integration of analysis results.",
        },
        {
            "title": "Step 7: AI Copilot (Optional)",
            "detail": "Optional AI-powered engineering review and recommendations using provider-backed language models.",
        },
    ]

    render_card_grid(workflow_cards, columns_per_row=2)

    st.markdown("---")

    # How to Use Section
    st.markdown("## 🚀 How to Get Started")

    st.markdown("""
    ### 1. **Begin with Scope Builder**
    Navigate to the **Scope Builder** page (Step 1) from the sidebar to define your evaluation scope:
    - Select your mission intent and decision context
    - Choose design variant (fuel form, salt family, neutron spectrum)
    - Define model boundaries and physics modules
    - Select figures of merit and acceptance criteria
    - Configure evidence basis and validation requirements

    ### 2. **Submit Your Scope Contract**
    Once your scope is complete and validated:
    - Review all selections in Step 7 (Review & Export)
    - Check for validation errors and warnings
    - Click **Submit Scope Contract** to finalize
    - Download JSON/YAML exports for documentation

    ### 3. **Progress Through Analysis Steps**
    With a validated scope, proceed through the downstream pages:
    - **Plant Designer**: View and download autonomous plant design
    - **Neutronics & Kinetics**: Configure and run neutronics analysis
    - **Thermal-Hydraulics**: Perform thermal analysis with optional neutronics coupling
    - **Simulation Lab**: Run transient scenarios
    - **Program Dashboard**: Review integrated results

    ### 4. **Refine and Iterate**
    You can return to Scope Builder at any time to refine specifications:
    - Click **Refine Specifications** in Step 7
    - Modify your scope contract
    - Re-submit to propagate changes downstream
    """)

    st.markdown("---")

    # Key Features
    st.markdown("## ✨ Key Features")

    feature_cards = [
        {
            "icon": "🔒",
            "title": "Validation Engine",
            "detail": "Pydantic-based schema validation with business rules, cross-field checks, and actionable error messages.",
        },
        {
            "icon": "📦",
            "title": "Export & Traceability",
            "detail": "Multi-format export (JSON, YAML, Markdown, CSV) with full traceability and configuration management.",
        },
        {
            "icon": "📊",
            "title": "Interactive Visualization",
            "detail": "Plotly-based interactive charts, SVG diagrams (PFD/P&ID), 3D CAD views, and Sankey control-flow diagrams.",
        },
        {
            "icon": "⚛️",
            "title": "OpenMC Integration",
            "detail": "Generates OpenMC input decks for high-fidelity Monte Carlo neutronics with flowing-fuel capabilities.",
        },
        {
            "icon": "🎨",
            "title": "Professional UI",
            "detail": "Modern Streamlit interface with contextual help, KPI dashboards, and responsive design.",
        },
        {
            "icon": "🔧",
            "title": "Extensible Architecture",
            "detail": "Modular Python codebase with clear separation of concerns, easy to extend with custom physics modules.",
        },
    ]

    render_feature_grid(feature_cards)

    st.markdown("---")

    # Call to Action
    st.markdown("## 👉 Ready to Start?")

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown(
            """
            <div style='
                background: linear-gradient(135deg, rgba(29,78,216,0.1), rgba(8,145,178,0.08));
                border: 2px solid rgba(29,78,216,0.3);
                border-radius: 16px;
                padding: 1.5rem 2rem;
                text-align: center;
                box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1);
            '>
                <div style='
                    font-size: 1.125rem;
                    font-weight: 600;
                    color: #1d4ed8;
                    margin-bottom: 0.5rem;
                '>Navigate to the Scope Builder page</div>
                <div style='
                    font-size: 0.95rem;
                    color: #475569;
                '>from the sidebar to begin defining your MSR evaluation scope</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("---")

    # Footer
    st.markdown("### 📚 Additional Resources")
    st.markdown("""
    - **Help System**: Click the help icon in the sidebar on any page for context-sensitive guidance
    - **Validation Feedback**: The platform provides real-time validation with actionable suggestions
    - **Export Formats**: Download complete design packages in JSON, YAML, Markdown, and CSV formats
    - **Documentation**: Detailed help boxes are available throughout each step
    """)

    with st.sidebar:
        st.header("Navigation")
        st.markdown("""
        **Get Started:**
        - 📋 **Scope Builder** - Define your evaluation scope (Step 1)

        **Analysis Pages:**
        - 🏭 **Plant Designer** - Autonomous design synthesis (Step 2)
        - ⚛️ **Neutronics & Kinetics** - Neutronics analysis (Step 3)
        - 🌡️ **Thermal-Hydraulics** - Thermal analysis (Step 4)
        - 🧪 **Simulation Lab** - Transient simulations (Step 5)
        - 📊 **Program Dashboard** - Executive overview (Step 6)
        - 🤖 **AI Copilot** - Optional AI review (Step 7)

        **Quick Access:**
        - Use the page selector above to navigate between steps
        - All pages are accessible from the sidebar menu
        """)

        st.divider()

        st.header("About")
        st.markdown("""
        **Version**: 1.0.0

        **Platform**: MSR Digital Engineering

        **Purpose**: Evaluation model development and validation for molten-salt reactor systems
        """)


if __name__ == "__main__":
    main()
