from __future__ import annotations

from collections.abc import Iterable
from html import escape

import streamlit as st

PRO_CSS = """
<style>
    /* ========== CSS Variables ========== */
    :root {
        --msr-accent: #1d4ed8;
        --msr-accent-hover: #1e40af;
        --msr-accent-soft: rgba(29,78,216,0.10);
        --msr-ok: #047857;
        --msr-warn: #b45309;
        --msr-danger: #b91c1c;
        --msr-card-bg: linear-gradient(180deg, rgba(15,23,42,0.018), rgba(15,23,42,0.0));
        --msr-info: #0891b2;
        --msr-info-soft: rgba(8,145,178,0.10);
        --msr-gradient-primary: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        --msr-gradient-accent: linear-gradient(135deg, #1d4ed8 0%, #0891b2 100%);
        --msr-shadow-sm: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
        --msr-shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
        --msr-shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
        --msr-shadow-xl: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04);
    }

    /* ========== Hide Streamlit Branding ========== */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .stDeployButton {display: none;}

    /* ========== Global Styles ========== */
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

    * {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    }

    .main {
        background: linear-gradient(to bottom, #f8fafc 0%, #ffffff 100%);
    }

    /* ========== Custom Scrollbar ========== */
    ::-webkit-scrollbar {
        width: 10px;
        height: 10px;
    }

    ::-webkit-scrollbar-track {
        background: #f1f5f9;
        border-radius: 10px;
    }

    ::-webkit-scrollbar-thumb {
        background: linear-gradient(180deg, #94a3b8, #64748b);
        border-radius: 10px;
        border: 2px solid #f1f5f9;
    }

    ::-webkit-scrollbar-thumb:hover {
        background: linear-gradient(180deg, #64748b, #475569);
    }

    /* ========== Container Styling ========== */
    .block-container {
        padding-top: 2rem;
        padding-bottom: 3rem;
        max-width: 1600px;
        padding-left: 3rem;
        padding-right: 3rem;
    }

    /* ========== Sidebar Improvements ========== */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0f172a 0%, #1e293b 100%);
        border-right: 1px solid rgba(148, 163, 184, 0.2);
    }

    [data-testid="stSidebar"] * {
        color: #e2e8f0 !important;
    }

    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3 {
        color: #ffffff !important;
    }

    [data-testid="stSidebar"] .stSelectbox label,
    [data-testid="stSidebar"] .stTextInput label,
    [data-testid="stSidebar"] .stNumberInput label {
        color: #cbd5e1 !important;
        font-weight: 500;
    }

    /* ========== Typography Enhancements ========== */
    h1 {
        font-weight: 800;
        color: #0f172a;
        letter-spacing: -0.025em;
        line-height: 1.2;
        margin-bottom: 1rem;
    }

    h2 {
        font-weight: 700;
        color: #1e293b;
        letter-spacing: -0.015em;
        line-height: 1.3;
        margin-top: 2rem;
        margin-bottom: 1rem;
    }

    h3 {
        font-weight: 600;
        color: #334155;
        line-height: 1.4;
        margin-top: 1.5rem;
        margin-bottom: 0.75rem;
    }

    p {
        line-height: 1.7;
        color: #475569;
    }

    /* ========== Enhanced Hero Section ========== */
    .msr-hero {
        border: 1px solid rgba(148,163,184,0.24);
        border-radius: 24px;
        padding: 2rem 2.5rem;
        background: linear-gradient(135deg, rgba(37,99,235,0.10), rgba(14,165,233,0.05)),
                    linear-gradient(180deg, rgba(255,255,255,0.9), rgba(255,255,255,0.7));
        margin-bottom: 2rem;
        box-shadow: var(--msr-shadow-lg);
        position: relative;
        overflow: hidden;
    }

    .msr-hero::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 4px;
        background: var(--msr-gradient-accent);
        border-radius: 24px 24px 0 0;
    }

    /* ========== Enhanced Card Styling ========== */
    .msr-card {
        border: 1px solid rgba(148,163,184,0.24);
        border-radius: 20px;
        padding: 1.5rem 1.75rem;
        background: linear-gradient(135deg, rgba(255,255,255,0.9), rgba(248,250,252,0.8));
        height: 100%;
        transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        position: relative;
        overflow: hidden;
    }

    .msr-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        width: 4px;
        height: 100%;
        background: var(--msr-gradient-accent);
        transform: scaleY(0);
        transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
    }

    .msr-card:hover {
        box-shadow: var(--msr-shadow-xl);
        border-color: rgba(29,78,216,0.3);
        transform: translateY(-4px);
    }

    .msr-card:hover::before {
        transform: scaleY(1);
    }

    .msr-card h4 {
        margin: 0 0 0.75rem 0;
        font-size: 1.125rem;
        font-weight: 700;
        color: #0f172a;
        letter-spacing: -0.01em;
    }

    /* ========== Enhanced KPI Cards ========== */
    .msr-kpi {
        border: 1px solid rgba(148,163,184,0.2);
        border-radius: 20px;
        padding: 1.5rem 1.75rem;
        background: linear-gradient(135deg, rgba(255,255,255,0.95), rgba(241,245,249,0.8));
        min-height: 140px;
        transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        position: relative;
        overflow: hidden;
    }

    .msr-kpi::after {
        content: '';
        position: absolute;
        top: -50%;
        right: -50%;
        width: 200%;
        height: 200%;
        background: radial-gradient(circle, rgba(29,78,216,0.05) 0%, transparent 70%);
        opacity: 0;
        transition: opacity 0.3s ease;
    }

    .msr-kpi:hover {
        box-shadow: var(--msr-shadow-xl);
        transform: translateY(-6px) scale(1.02);
        border-color: rgba(29,78,216,0.3);
    }

    .msr-kpi:hover::after {
        opacity: 1;
    }

    .msr-kpi .label {
        font-size: 0.875rem;
        color: #64748b;
        text-transform: uppercase;
        letter-spacing: 0.075em;
        font-weight: 700;
        margin-bottom: 0.5rem;
    }

    .msr-kpi .value {
        font-size: 2.25rem;
        font-weight: 800;
        margin-top: 0.5rem;
        background: var(--msr-gradient-accent);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
        letter-spacing: -0.02em;
    }

    .msr-kpi .detail {
        font-size: 0.9rem;
        color: #64748b;
        margin-top: 0.5rem;
        font-weight: 500;
    }

    /* ========== Enhanced Pills/Badges ========== */
    .msr-pill {
        display: inline-block;
        padding: 0.4rem 1rem;
        border-radius: 999px;
        font-size: 0.875rem;
        margin: 0.25rem 0.5rem 0.25rem 0;
        background: linear-gradient(135deg, rgba(29,78,216,0.1), rgba(8,145,178,0.08));
        border: 1.5px solid rgba(29,78,216,0.3);
        font-weight: 600;
        transition: all 0.2s ease;
        color: #1d4ed8;
    }

    .msr-pill:hover {
        background: linear-gradient(135deg, rgba(29,78,216,0.15), rgba(8,145,178,0.12));
        border-color: rgba(29,78,216,0.5);
        transform: translateY(-1px);
        box-shadow: var(--msr-shadow-sm);
    }

    /* ========== Section Headers ========== */
    .msr-section-title {
        margin-top: 1rem;
        margin-bottom: 0.75rem;
        font-weight: 700;
        font-size: 1.125rem;
    }

    .msr-muted {
        color: #64748b;
        line-height: 1.6;
    }

    /* ========== Help Boxes ========== */
    .msr-help-box {
        background: linear-gradient(135deg, rgba(8,145,178,0.08), rgba(8,145,178,0.04));
        border: 1.5px solid rgba(8,145,178,0.3);
        border-radius: 16px;
        padding: 1.25rem 1.5rem;
        margin: 1.5rem 0;
        box-shadow: var(--msr-shadow-sm);
        transition: all 0.2s ease;
    }

    .msr-help-box:hover {
        box-shadow: var(--msr-shadow-md);
        border-color: rgba(8,145,178,0.4);
    }

    .msr-help-icon {
        display: inline-block;
        width: 22px;
        height: 22px;
        background: var(--msr-gradient-accent);
        color: white;
        border-radius: 50%;
        text-align: center;
        line-height: 22px;
        font-size: 14px;
        font-weight: bold;
        cursor: help;
        margin-left: 0.5rem;
        box-shadow: var(--msr-shadow-sm);
    }

    /* ========== Enhanced Section Headers ========== */
    .msr-section-header {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        margin: 2.5rem 0 1.5rem 0;
        padding-bottom: 0.75rem;
        border-bottom: 3px solid transparent;
        border-image: var(--msr-gradient-accent) 1;
        position: relative;
    }

    .msr-section-header::before {
        content: '';
        position: absolute;
        bottom: -3px;
        left: 0;
        width: 60px;
        height: 3px;
        background: var(--msr-gradient-accent);
    }

    .msr-section-header h3 {
        margin: 0;
        font-size: 1.5rem;
        font-weight: 700;
        color: #0f172a;
        letter-spacing: -0.02em;
    }

    /* ========== Description Blocks ========== */
    .msr-description {
        background: linear-gradient(135deg, rgba(241,245,249,0.8), rgba(248,250,252,0.6));
        border-left: 4px solid var(--msr-accent);
        padding: 1.25rem 1.5rem;
        margin: 1.25rem 0;
        border-radius: 12px;
        font-size: 0.95rem;
        line-height: 1.7;
        box-shadow: var(--msr-shadow-sm);
    }

    /* ========== Buttons - Using Streamlit Defaults ========== */
    /* Custom button styling removed to maintain compatibility */

    /* ========== Form Elements - Using Streamlit Defaults ========== */
    /* Custom form styling removed to maintain compatibility with dropdowns */

    /* ========== Streamlit Components - Using Defaults ========== */
    /* All native Streamlit component styling removed for compatibility */
</style>
"""


def inject_pro_theme() -> None:
    st.markdown(PRO_CSS, unsafe_allow_html=True)


def render_hero(title: str, subtitle: str, pills: Iterable[str] | None = None) -> None:
    pill_html = "".join(f"<span class='msr-pill'>{escape(item)}</span>" for item in (pills or []))
    st.markdown(
        "<div class='msr-hero'>"
        f"<h2 style='margin:0 0 0.4rem 0'>{escape(title)}</h2>"
        f"<div class='msr-muted' style='margin-bottom:0.45rem'>{escape(subtitle)}</div>"
        f"<div>{pill_html}</div>"
        "</div>",
        unsafe_allow_html=True,
    )


def render_kpi_row(kpis: list[dict[str, str]]) -> None:
    columns = st.columns(len(kpis))
    for col, kpi in zip(columns, kpis, strict=False):
        with col:
            st.markdown(
                "<div class='msr-kpi'>"
                f"<div class='label'>{escape(kpi.get('label', 'Metric'))}</div>"
                f"<div class='value'>{escape(kpi.get('value', '—'))}</div>"
                f"<div class='detail'>{escape(kpi.get('detail', ''))}</div>"
                "</div>",
                unsafe_allow_html=True,
            )


def render_card_grid(cards: list[dict[str, str]], columns_per_row: int = 3) -> None:
    if not cards:
        return
    for start in range(0, len(cards), columns_per_row):
        row = cards[start : start + columns_per_row]
        cols = st.columns(columns_per_row)
        for col, card in zip(cols, row, strict=False):
            with col:
                st.markdown(
                    "<div class='msr-card'>"
                    f"<h4>{escape(card.get('title', 'Card'))}</h4>"
                    f"<div class='msr-muted'>{escape(card.get('detail', ''))}</div>"
                    "</div>",
                    unsafe_allow_html=True,
                )
        for col in cols[len(row) :]:
            with col:
                st.empty()


def render_section_header(title: str, description: str | None = None) -> None:
    """Render a professional section header with optional description."""
    st.markdown(
        f"<div class='msr-section-header'><h3>{escape(title)}</h3></div>",
        unsafe_allow_html=True,
    )
    if description:
        st.markdown(
            f"<div class='msr-description'>{escape(description)}</div>",
            unsafe_allow_html=True,
        )


def render_help_box(title: str, content: str, icon: str = "ℹ️") -> None:
    """Render an informative help box with icon."""
    st.markdown(
        "<div class='msr-help-box'>"
        f"<strong>{escape(icon)} {escape(title)}</strong><br>"
        f"<div style='margin-top:0.5rem'>{escape(content)}</div>"
        "</div>",
        unsafe_allow_html=True,
    )


def render_contextual_help(page_name: str) -> None:
    """Render contextual help information for the current page."""
    help_content = {
        "scope_builder": {
            "title": "Step 1: Scope Builder",
            "description": "This wizard helps you define the formal scope contract that drives the entire evaluation model. Complete each step to specify mission objectives, design variant, model boundaries, metrics, safety basis, and outputs.",
            "tips": [
                "Start with Mission to define your analysis goals",
                "Design step configures the reactor type and major parameters",
                "Model boundary determines simulation scope and fidelity",
                "Metrics step defines what you want to measure and optimize",
                "Safety basis establishes acceptance criteria",
                "Review step validates and exports your complete scope",
            ],
        },
        "dashboard": {
            "title": "Program Dashboard",
            "description": "Executive overview showing how your Step 1 scope translates into plant design, active systems, and analysis readiness.",
            "tips": [
                "Variant intelligence shows AI-derived insights about your configuration",
                "Activation matrix displays which modules and features are enabled",
                "Component count indicates design synthesis progress",
                "Priority transients suggest recommended analysis scenarios",
            ],
        },
        "plant_designer": {
            "title": "Step 2: Plant Designer",
            "description": "Autonomous generation of plant configuration, P&ID, instrumentation, controls, and 3D layout from your Step 1 scope.",
            "tips": [
                "PFD and P&ID diagrams are automatically synthesized",
                "3D CAD view shows parametric layout",
                "Control loops and trips are generated from design rules",
                "Export bundle includes all design artifacts",
                "System network visualizes major fluid and signal paths",
            ],
        },
        "simulation": {
            "title": "Simulation Lab",
            "description": "Run reduced-order transient scenarios with synthesized control logic, protection systems, and thermal dynamics.",
            "tips": [
                "Select scenario from recommended transients",
                "Adjust duration and time step for resolution vs. speed",
                "Event time controls when the initiating event occurs",
                "Dashboard shows thermal, flow, and protection response",
                "Export CSV for detailed post-processing",
            ],
        },
        "neutronics": {
            "title": "Step 3: Neutronics & Kinetics",
            "description": "Flowing-fuel neutronics with precursor transport, depletion, off-gas, and chemistry models. Can generate OpenMC-ready exports.",
            "tips": [
                "Engine selection: surrogate for speed, OpenMC for accuracy",
                "Delayed-neutron groups: 6 is standard, 8 for high fidelity",
                "Depletion simulates burnup over time",
                "Off-gas and precipitation model fission product behavior",
                "Export bundle includes OpenMC starter deck",
            ],
        },
        "thermal": {
            "title": "Step 4: Thermal-Hydraulics",
            "description": "Forced/natural circulation, heat transfer, phase change, and screening mechanical analysis.",
            "tips": [
                "Natural circulation credit affects passive safety analysis",
                "Phase-change mode enables freeze plug modeling",
                "Mechanical screening provides stress and fatigue estimates",
                "Energy balance tab verifies conservation",
                "Regime dashboard shows flow transition behavior",
            ],
        },
    }

    with st.expander("📚 Help & Guide for This Page", expanded=False):
        if page_name in help_content:
            info = help_content[page_name]
            st.markdown(f"### {info['title']}")
            st.markdown(info["description"])
            st.markdown("#### Key Tips:")
            for tip in info["tips"]:
                st.markdown(f"- {tip}")
        else:
            st.markdown("### General Help")
            st.markdown("Navigate through the pages using the sidebar. Each page builds upon the Step 1 scope definition.")
            st.markdown("- Use the sidebar to load/save scope files")
            st.markdown("- Check validation status before proceeding to later steps")
            st.markdown("- Download results as ZIP bundles or individual files")


def render_top_banner(page_title: str, page_icon: str = "⚛️") -> None:
    """Render a professional top banner with page title and icon."""
    st.markdown(
        f"""
        <div style='
            background: linear-gradient(135deg, #1d4ed8 0%, #0891b2 100%);
            padding: 1.25rem 2rem;
            border-radius: 0 0 20px 20px;
            margin: -1rem -3rem 2rem -3rem;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
        '>
            <h1 style='
                color: white;
                margin: 0;
                font-size: 1.75rem;
                font-weight: 700;
                letter-spacing: -0.02em;
            '>
                {escape(page_icon)} {escape(page_title)}
            </h1>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_badge(status: str, label: str = "Status") -> None:
    """Render a status badge with appropriate styling."""
    status_colors = {
        "success": ("✓", "#047857", "rgba(4, 120, 87, 0.1)"),
        "warning": ("⚠", "#b45309", "rgba(180, 83, 9, 0.1)"),
        "error": ("✗", "#b91c1c", "rgba(185, 28, 28, 0.1)"),
        "info": ("ℹ", "#0891b2", "rgba(8, 145, 178, 0.1)"),
        "pending": ("○", "#64748b", "rgba(100, 116, 139, 0.1)"),
    }

    icon, color, bg_color = status_colors.get(status.lower(), status_colors["info"])

    st.markdown(
        f"""
        <div style='
            display: inline-flex;
            align-items: center;
            gap: 0.5rem;
            padding: 0.5rem 1rem;
            background: {bg_color};
            border: 1.5px solid {color};
            border-radius: 999px;
            font-weight: 600;
            font-size: 0.875rem;
            color: {color};
        '>
            <span style='font-size: 1.1rem;'>{icon}</span>
            <span>{escape(label)}: {escape(status.title())}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_feature_grid(features: list[dict[str, str]], icon_key: str = "icon") -> None:
    """Render a grid of feature cards with icons."""
    cols = st.columns(min(3, len(features)))
    for idx, feature in enumerate(features):
        with cols[idx % 3]:
            icon = feature.get(icon_key, "🔹")
            title = feature.get("title", "Feature")
            detail = feature.get("detail", "")

            st.markdown(
                f"""
                <div class='msr-card' style='text-align: center;'>
                    <div style='
                        font-size: 2.5rem;
                        margin-bottom: 0.75rem;
                        filter: drop-shadow(0 2px 4px rgba(0,0,0,0.1));
                    '>{icon}</div>
                    <h4 style='margin: 0.5rem 0;'>{escape(title)}</h4>
                    <div class='msr-muted'>{escape(detail)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_progress_tracker(steps: list[dict[str, str]], current_step: int = 0) -> None:
    """Render a visual progress tracker for multi-step workflows."""
    total_steps = len(steps)

    progress_html = "<div style='display: flex; align-items: center; margin: 2rem 0;'>"

    for idx, step in enumerate(steps):
        is_completed = idx < current_step
        is_current = idx == current_step

        # Step circle
        if is_completed:
            circle_color = "#047857"
            circle_icon = "✓"
            text_color = "#047857"
        elif is_current:
            circle_color = "#1d4ed8"
            circle_icon = str(idx + 1)
            text_color = "#1d4ed8"
        else:
            circle_color = "#cbd5e1"
            circle_icon = str(idx + 1)
            text_color = "#94a3b8"

        progress_html += f"""
        <div style='flex: 1; text-align: center;'>
            <div style='
                width: 40px;
                height: 40px;
                border-radius: 50%;
                background: {circle_color};
                color: white;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                font-weight: 700;
                font-size: 1rem;
                margin-bottom: 0.5rem;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            '>{circle_icon}</div>
            <div style='
                font-size: 0.75rem;
                font-weight: 600;
                color: {text_color};
                text-transform: uppercase;
                letter-spacing: 0.05em;
            '>{escape(step.get("label", f"Step {idx + 1}"))}</div>
        </div>
        """

        # Connector line (except for last step)
        if idx < total_steps - 1:
            line_color = "#047857" if is_completed else "#e2e8f0"
            progress_html += f"""
            <div style='
                flex: 0.5;
                height: 3px;
                background: {line_color};
                margin: 0 -1rem 2rem -1rem;
            '></div>
            """

    progress_html += "</div>"
    st.markdown(progress_html, unsafe_allow_html=True)


def render_metric_comparison(metrics: list[dict[str, str]]) -> None:
    """Render a comparison view of multiple metrics side by side."""
    cols = st.columns(len(metrics))

    for col, metric in zip(cols, metrics, strict=False):
        with col:
            label = metric.get("label", "Metric")
            value = metric.get("value", "—")
            previous = metric.get("previous", None)
            unit = metric.get("unit", "")

            # Calculate change if previous value exists
            change_html = ""
            if previous:
                try:
                    current_val = float(value.replace(",", ""))
                    prev_val = float(previous.replace(",", ""))
                    change_pct = ((current_val - prev_val) / prev_val) * 100

                    if change_pct > 0:
                        change_html = f"<div style='color: #047857; font-size: 0.85rem; margin-top: 0.25rem;'>▲ {change_pct:.1f}%</div>"
                    elif change_pct < 0:
                        change_html = (
                            f"<div style='color: #b91c1c; font-size: 0.85rem; margin-top: 0.25rem;'>▼ {abs(change_pct):.1f}%</div>"
                        )
                    else:
                        change_html = "<div style='color: #64748b; font-size: 0.85rem; margin-top: 0.25rem;'>─ 0%</div>"
                except (ValueError, ZeroDivisionError):
                    pass

            st.markdown(
                f"""
                <div class='msr-kpi'>
                    <div class='label'>{escape(label)}</div>
                    <div class='value'>{escape(value)}<span style='font-size: 1rem; margin-left: 0.25rem;'>{escape(unit)}</span></div>
                    {change_html}
                </div>
                """,
                unsafe_allow_html=True,
            )
