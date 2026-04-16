"""Comprehensive help and documentation system for MSR EM Platform."""

from __future__ import annotations

import streamlit as st


def render_global_help_sidebar() -> None:
    """Render a comprehensive help sidebar available from any page."""
    with st.sidebar:
        with st.expander("ℹ️ Quick Help & Documentation", expanded=False):
            help_topic = st.selectbox(
                "Select help topic:",
                [
                    "Getting Started",
                    "Scope Builder (Step 1)",
                    "Plant Designer (Step 2)",
                    "Simulation Lab",
                    "Neutronics (Step 3)",
                    "Thermal-Hydraulics (Step 4)",
                    "Understanding Results",
                    "Export & Data Formats",
                    "Troubleshooting",
                    "Best Practices",
                ],
                key="help_topic_selector"
            )

            _render_help_content(help_topic)


def _render_help_content(topic: str) -> None:
    """Render help content for a specific topic."""
    help_database = {
        "Getting Started": {
            "description": "Welcome to the MSR Evaluation Model Platform. This tool provides end-to-end MSR analysis from scope definition through detailed physics simulations.",
            "sections": [
                {
                    "title": "Workflow Overview",
                    "content": [
                        "1. **Step 1 (Scope Builder)**: Define mission, design variant, metrics, and safety basis",
                        "2. **Step 2 (Plant Designer)**: Auto-generate plant configuration, P&ID, controls",
                        "3. **Simulation Lab**: Run quick reduced-order transient scenarios",
                        "4. **Step 3 (Neutronics)**: Detailed neutronics with flowing-fuel effects",
                        "5. **Step 4 (Thermal-Hydraulics)**: Heat transfer, phase change, mechanics"
                    ]
                },
                {
                    "title": "Navigation",
                    "content": [
                        "- Use the **sidebar** to switch between pages",
                        "- **Load/save** scope files to preserve your configuration",
                        "- Check **validation status** before proceeding to later steps",
                        "- Access **contextual help** via expandable sections on each page"
                    ]
                }
            ]
        },
        "Scope Builder (Step 1)": {
            "description": "The Scope Builder establishes the formal analysis contract that drives all downstream automation.",
            "sections": [
                {
                    "title": "Mission Step",
                    "content": [
                        "- **Decision context**: Regulatory, research, or design study",
                        "- **Lifecycle phase**: Design maturity level (pre-conceptual → detailed)",
                        "- **Primary objectives**: Drives module activation and output packages"
                    ]
                },
                {
                    "title": "Design Step",
                    "content": [
                        "- **Fuel form**: Flowing liquid fuel vs. static solid fuel",
                        "- **Salt chemistry**: Fluoride, chloride, or mixed systems",
                        "- **Neutron spectrum**: Thermal, fast, or epithermal",
                        "- **Power class**: Micro, small, medium, or large (or custom MWth)"
                    ]
                },
                {
                    "title": "Tips",
                    "content": [
                        "✓ Complete all 7 steps before exporting",
                        "✓ Use profile presets for acceptance criteria",
                        "✓ Review validation warnings carefully",
                        "✓ Export both JSON and YAML for maximum compatibility"
                    ]
                }
            ]
        },
        "Plant Designer (Step 2)": {
            "description": "Autonomous generation of plant configuration, diagrams, and control systems from your Step 1 scope.",
            "sections": [
                {
                    "title": "Generated Artifacts",
                    "content": [
                        "- **PFD/P&ID diagrams**: Automatically synthesized flow diagrams",
                        "- **3D CAD layout**: Parametric component placement",
                        "- **Control loops**: Auto-generated regulatory control logic",
                        "- **Protection trips**: Safety system actuation logic",
                        "- **Instrumentation**: Sensors and measurement points"
                    ]
                },
                {
                    "title": "Understanding Outputs",
                    "content": [
                        "- **Systems**: Major plant subsystems (primary, intermediate, etc.)",
                        "- **Components**: Individual equipment items (pumps, HXs, vessels)",
                        "- **Interfaces**: Material, thermal, and signal connections",
                        "- **Modes**: Operating states (startup, normal, shutdown)"
                    ]
                }
            ]
        },
        "Simulation Lab": {
            "description": "Run fast reduced-order transient scenarios to evaluate control response and protection logic.",
            "sections": [
                {
                    "title": "Configuration",
                    "content": [
                        "- **Scenario**: Select from variant-recommended transients",
                        "- **Duration**: Total simulation time (seconds)",
                        "- **Time step**: Affects resolution and accuracy",
                        "- **Event time**: When the initiating event occurs"
                    ]
                },
                {
                    "title": "Interpreting Results",
                    "content": [
                        "- **Thermal response**: Fuel/secondary temps, pressure",
                        "- **Flow and power**: Normalized fractions vs. time",
                        "- **Protection**: Trip status, drain actuation",
                        "- **Event log**: Discrete events during transient"
                    ]
                }
            ]
        },
        "Neutronics (Step 3)": {
            "description": "Flowing-fuel neutronics with precursor transport, depletion, chemistry, and OpenMC export capability.",
            "sections": [
                {
                    "title": "Engine Selection",
                    "content": [
                        "- **Surrogate**: Fast reduced-order model (seconds)",
                        "- **OpenMC if available**: Upgrades to Monte Carlo if installed",
                        "- **OpenMC required**: Enforces full Monte Carlo (minutes-hours)"
                    ]
                },
                {
                    "title": "Key Parameters",
                    "content": [
                        "- **Delayed groups**: 6 is standard, 8 for high fidelity",
                        "- **Particles/batch**: Higher = better statistics, slower",
                        "- **Depletion**: Models burnup over time",
                        "- **Off-gas**: Fission product removal via cover gas",
                        "- **Precipitation**: Solid deposition from salt"
                    ]
                },
                {
                    "title": "Results Tabs",
                    "content": [
                        "- **State point**: k-eff, beta-eff, reactivity coefficients",
                        "- **Flux maps**: Radial and axial neutron flux distributions",
                        "- **Transient**: Power, temperature, reactivity vs. time",
                        "- **Precursor & chemistry**: Delayed neutrons, fission products",
                        "- **Depletion**: Burnup progression if enabled"
                    ]
                }
            ]
        },
        "Thermal-Hydraulics (Step 4)": {
            "description": "Forced/natural circulation, conjugate heat transfer, freeze plugs, and screening mechanics.",
            "sections": [
                {
                    "title": "Physics Models",
                    "content": [
                        "- **Hydraulics**: Forced flow with pump coastdown, natural circulation",
                        "- **Heat transfer**: Primary/intermediate/secondary loops",
                        "- **Phase change**: Freeze plug melting/solidification",
                        "- **Mechanical**: Thermal stress, fatigue screening"
                    ]
                },
                {
                    "title": "Configuration Tips",
                    "content": [
                        "✓ Enable natural circulation for passive safety analysis",
                        "✓ Use phase-change mode for freeze-plug scenarios",
                        "✓ Mechanical screening provides stress estimates only",
                        "✓ Check energy balance tab for conservation verification"
                    ]
                }
            ]
        },
        "Understanding Results": {
            "description": "How to interpret key metrics and visualization outputs across all analysis steps.",
            "sections": [
                {
                    "title": "KPI Indicators",
                    "content": [
                        "- **k-eff**: Criticality (1.0 = critical, >1 = supercritical)",
                        "- **beta-eff**: Delayed neutron fraction (~300 pcm typical)",
                        "- **Peak temperatures**: Must stay below acceptance limits",
                        "- **Flow minimums**: Ensure adequate cooling",
                        "- **Trip/drain status**: Protection system activation"
                    ]
                },
                {
                    "title": "Validation Warnings",
                    "content": [
                        "- **Errors**: Must be fixed before export/downstream use",
                        "- **Warnings**: Review carefully, may indicate edge cases",
                        "- **Info**: Helpful notes, not critical"
                    ]
                }
            ]
        },
        "Export & Data Formats": {
            "description": "Available export formats and how to use them.",
            "sections": [
                {
                    "title": "File Formats",
                    "content": [
                        "- **JSON**: Machine-readable structured data",
                        "- **YAML**: Human-readable configuration format",
                        "- **CSV**: Time-series data for Excel/Python",
                        "- **ZIP bundles**: Complete analysis package with all artifacts",
                        "- **SVG**: Vector diagrams (PFD, P&ID)",
                        "- **PNG**: Rasterized plots (via download button)"
                    ]
                },
                {
                    "title": "OpenMC Export",
                    "content": [
                        "Step 3 generates an OpenMC starter deck (Python script) that you can:",
                        "- Run directly with `python openmc_script.py`",
                        "- Customize geometries and materials",
                        "- Use as a template for production runs"
                    ]
                }
            ]
        },
        "Troubleshooting": {
            "description": "Common issues and solutions.",
            "sections": [
                {
                    "title": "Scope Validation Errors",
                    "content": [
                        "**Issue**: \"Schema validation failed\"",
                        "**Solution**: Complete all required fields in Step 1",
                        "",
                        "**Issue**: \"Business-rule warnings\"",
                        "**Solution**: Review compatibility between selections (e.g., fast spectrum + moderator)"
                    ]
                },
                {
                    "title": "Analysis Failures",
                    "content": [
                        "**Issue**: \"OpenMC not found\"",
                        "**Solution**: Use 'surrogate' engine or install OpenMC",
                        "",
                        "**Issue**: \"Convergence warnings\"",
                        "**Solution**: Reduce time step, increase particles/batch, or adjust parameters"
                    ]
                },
                {
                    "title": "Performance",
                    "content": [
                        "- Use **exploratory mode** for fast initial runs",
                        "- Switch to **engineering mode** for production analysis",
                        "- **Surrogate engines** provide 10-100x speedup vs. Monte Carlo"
                    ]
                }
            ]
        },
        "Best Practices": {
            "description": "Recommended workflows for effective use of the platform.",
            "sections": [
                {
                    "title": "Analysis Workflow",
                    "content": [
                        "1. **Start simple**: Use defaults and exploratory mode",
                        "2. **Iterate scope**: Refine Step 1 based on initial results",
                        "3. **Review diagrams**: Verify plant synthesis makes sense",
                        "4. **Run simulations**: Start with Simulation Lab (fast)",
                        "5. **Refine analysis**: Use Step 3/4 for detailed physics",
                        "6. **Export results**: Save ZIP bundles for each configuration"
                    ]
                },
                {
                    "title": "Parameter Selection",
                    "content": [
                        "✓ Match **analysis posture** to your confidence level",
                        "✓ Select **primary objectives** that align with your goals",
                        "✓ Use **profile presets** for acceptance criteria",
                        "✓ Start with **low fidelity**, increase as needed",
                        "✓ Run **multiple scenarios** to bracket uncertainties"
                    ]
                },
                {
                    "title": "Documentation",
                    "content": [
                        "- Save scope files with descriptive names",
                        "- Export analysis bundles for traceability",
                        "- Document assumptions in acceptance criteria notes",
                        "- Use CSV exports for custom post-processing"
                    ]
                }
            ]
        }
    }

    if topic in help_database:
        info = help_database[topic]
        st.markdown(f"**{topic}**")
        st.markdown(info["description"])
        st.markdown("---")
        for section in info["sections"]:
            st.markdown(f"**{section['title']}**")
            for item in section["content"]:
                st.markdown(item)
            st.markdown("")


def render_inline_help_tooltip(text: str, help_text: str) -> str:
    """
    Create an inline help tooltip (returns HTML string).

    Args:
        text: Main text to display
        help_text: Tooltip help text

    Returns:
        HTML string with tooltip
    """
    return f'<span title="{help_text}" style="cursor: help; border-bottom: 1px dotted #64748b;">{text}</span>'
