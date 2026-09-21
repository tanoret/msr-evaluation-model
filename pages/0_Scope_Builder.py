from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from msr_em import activation_matrix, build_variant_profile
from msr_em.help_system import render_global_help_sidebar
from msr_em.ui_theme import (
    inject_pro_theme,
    render_card_grid,
    render_contextual_help,
    render_help_box,
    render_hero,
    render_kpi_row,
    render_section_header,
)
from msr_scope_v1 import (
    PROFILE_PRESETS,
    ScopeV1,
    build_default_scope,
    dump_scope_json,
    dump_scope_yaml,
    evaluate_scope_rules,
    findings_by_severity,
    load_scope_data,
)
from msr_scope_v1.catalogs import (
    ACCEPTANCE_BOOLEAN_FIELDS,
    ACCEPTANCE_PROFILES,
    ACCEPTANCE_TYPES,
    ANALYSIS_BASES,
    ANALYSIS_POSTURES,
    AVAILABILITY_STATUSES,
    BASIS_STATUSES,
    CHLORINE_BASES,
    COMPARISON_MODES,
    CONFIGURATION_BASES,
    CONFIGURATION_CONTROL_STATES,
    CONFIGURATION_MATURITY_OPTIONS,
    CONTROLS_REPRESENTATION_OPTIONS,
    COUPLING_LEVEL_OPTIONS,
    DECISION_CONTEXTS,
    DRAIN_SYSTEMS,
    EVENT_CATEGORIES,
    FUEL_FORMS,
    HEAT_SINK_BASES,
    INTERLOCK_OPTIONS,
    INTERMEDIATE_LOOP_OPTIONS,
    LIFECYCLE_PHASES,
    LITHIUM_BASES,
    LOAD_FOLLOW_MODES,
    METRIC_CATALOG,
    METRIC_PRIORITIES,
    METRIC_ROLES,
    MODELED_DOMAINS,
    MODERATORS,
    NATURAL_CIRCULATION_CREDIT_OPTIONS,
    NEUTRON_SPECTRA,
    ONLINE_OPERATIONS,
    ONLINE_PROCESSING_MODES,
    OPERATING_STATES,
    OPERATOR_ACTION_OPTIONS,
    OUTPUT_DETAILS,
    OUTPUT_PACKAGES,
    PHENOMENON_CATALOG,
    PHYSICS_MODULES,
    PIRT_PROFILES,
    POWER_CLASSES,
    POWER_CONVERSION_OPTIONS,
    POWER_RANGE_MODES,
    PRIMARY_CONFIGURATIONS,
    PRIMARY_OBJECTIVES,
    PROTECTION_REPRESENTATION_OPTIONS,
    SALT_FAMILIES,
    SALT_SYSTEMS,
    SCENARIO_FAMILIES,
    SPATIAL_FIDELITY_OPTIONS,
    TEMPORAL_FIDELITY_OPTIONS,
    TIME_HORIZONS,
    UNCERTAINTY_MODES,
    VALIDATION_BASES,
    VALIDATION_DATA_TYPES,
    grouped_catalog,
)

st.set_page_config(
    page_title="Scope Builder - MSR Evaluation Model Platform",
    page_icon="📋",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_pro_theme()


STEP_LABELS = [
    "1. Mission",
    "2. Design",
    "3. Model boundary",
    "4. Metrics",
    "5. Safety basis",
    "6. Evidence & outputs",
    "7. Review & export",
]


# ---------------------------------------------------------------------------
# Session-state helpers
# ---------------------------------------------------------------------------
def init_state() -> None:
    if "scope_data" not in st.session_state:
        st.session_state.scope_data = build_default_scope()
    if "step_index" not in st.session_state:
        st.session_state.step_index = 0
    if "resync_widgets" not in st.session_state:
        st.session_state.resync_widgets = False
    if "scope_submitted" not in st.session_state:
        st.session_state.scope_submitted = False
    if "scope_submission_time" not in st.session_state:
        st.session_state.scope_submission_time = None


def get_scope_data() -> dict[str, Any]:
    return st.session_state.scope_data


def set_scope_data(data: dict[str, Any]) -> None:
    st.session_state.scope_data = data
    st.session_state.resync_widgets = True


def reset_scope_data() -> None:
    set_scope_data(build_default_scope())


def get_nested(path: str, default: Any = None) -> Any:
    data = get_scope_data()
    value: Any = data
    for part in path.split("."):
        if not isinstance(value, dict):
            return default
        value = value.get(part)
        if value is None:
            return default
    return value


def set_nested(path: str, value: Any) -> None:
    data = get_scope_data()
    parts = path.split(".")
    cursor = data
    for part in parts[:-1]:
        cursor = cursor.setdefault(part, {})
    cursor[parts[-1]] = value


def sync_widget_state(widget_key: str, value: Any) -> None:
    if st.session_state.resync_widgets or widget_key not in st.session_state:
        st.session_state[widget_key] = value


def flatten_dict(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(flatten_dict(value, full_key))
        else:
            flat[full_key] = value
    return flat


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def validate_scope_payload() -> tuple[ScopeV1 | None, list[dict[str, Any]], dict[str, list[Any]] | None]:
    data = get_scope_data()
    try:
        scope = ScopeV1.model_validate(data)
    except ValidationError as exc:
        return None, exc.errors(), None
    findings = evaluate_scope_rules(scope)
    return scope, [], findings_by_severity(findings)


def completion_ratio(data: dict[str, Any]) -> float:
    flat = flatten_dict(data)
    non_empty = 0
    total = 0
    for _, value in flat.items():
        total += 1
        if isinstance(value, list):
            non_empty += int(bool(value))
        elif isinstance(value, bool):
            non_empty += 1
        else:
            non_empty += int(value not in (None, ""))
    return non_empty / total if total else 0.0


def count_selected_items(data: dict[str, Any]) -> int:
    flat = flatten_dict(data)
    count = 0
    for value in flat.values():
        if isinstance(value, list):
            count += len(value)
    return count


# ---------------------------------------------------------------------------
# Widget helpers
# ---------------------------------------------------------------------------
def render_single_select(label: str, path: str, options: list, help_text: str | None = None) -> str:
    widget_key = f"widget::{path}"
    current = get_nested(path)
    option_keys = [option.key for option in options]
    if current not in option_keys:
        current = option_keys[0]
    sync_widget_state(widget_key, current)
    value = st.selectbox(
        label,
        options=option_keys,
        format_func=lambda item: next(option.label for option in options if option.key == item),
        key=widget_key,
        help=help_text,
    )
    set_nested(path, value)
    return value


def render_multi_select(label: str, path: str, catalog: dict[str, Any], help_text: str | None = None) -> list[str]:
    widget_key = f"widget::{path}"
    current = get_nested(path, []) or []
    current = [value for value in current if value in catalog]
    sync_widget_state(widget_key, current)
    value = st.multiselect(
        label,
        options=list(catalog.keys()),
        format_func=lambda item: catalog[item].label,
        key=widget_key,
        help=help_text,
    )
    set_nested(path, value)
    return value


def render_grouped_multiselects(title: str, path: str, catalog: dict[str, Any], help_text: str | None = None) -> list[str]:
    st.markdown(f"**{title}**")
    if help_text:
        st.caption(help_text)
    selected = get_nested(path, []) or []
    merged_selection: list[str] = []
    grouped = grouped_catalog(catalog)
    for group_name, items in grouped.items():
        group_keys = [item.key for item in items]
        group_default = [key for key in selected if key in group_keys]
        widget_key = f"widget::{path}::{group_name}"
        sync_widget_state(widget_key, group_default)
        group_value = st.multiselect(
            group_name,
            options=group_keys,
            default=group_default,
            format_func=lambda item, local_catalog=catalog: local_catalog[item].label,
            key=widget_key,
        )
        merged_selection.extend(group_value)
    deduped = list(dict.fromkeys(merged_selection))
    set_nested(path, deduped)
    return deduped


def render_optional_number(label: str, path: str, help_text: str | None = None) -> float | None:
    widget_key = f"widget::{path}"
    current = get_nested(path)
    display_value = "" if current is None else str(current)
    sync_widget_state(widget_key, display_value)
    value_str = st.text_input(label, key=widget_key, help=help_text)
    value_str = value_str.strip()
    if value_str == "":
        set_nested(path, None)
        return None
    try:
        parsed = float(value_str)
    except ValueError:
        st.error(f"{label}: enter a numeric value or leave blank.")
        return current
    set_nested(path, parsed)
    return parsed


def render_toggle(label: str, path: str, help_text: str | None = None) -> bool:
    widget_key = f"widget::{path}"
    current = bool(get_nested(path, False))
    sync_widget_state(widget_key, current)
    value = st.checkbox(label, key=widget_key, help=help_text)
    set_nested(path, value)
    return value


def apply_acceptance_profile(profile_key: str) -> None:
    preset = PROFILE_PRESETS[profile_key]
    for field_name, field_value in preset.items():
        set_nested(f"acceptance_criteria.{field_name}", field_value)
    st.session_state.resync_widgets = True


def apply_loaded_payload(payload: dict[str, Any]) -> None:
    scope = ScopeV1.model_validate(payload)
    set_scope_data(scope.to_clean_dict())


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------
def render_header(scope: ScopeV1 | None, findings: dict[str, list[Any]] | None, errors: list[dict[str, Any]]) -> None:
    data = get_scope_data()
    completion = completion_ratio(data)
    selected_count = count_selected_items(data)
    error_count = len(errors) if errors else len(findings["error"]) if findings else 0
    warning_count = len(findings["warning"]) if findings else 0

    scope_tag = scope.intent.decision_context.replace("_", " ").title() if scope else "Draft"
    mode_tag = data["design_variant"]["fuel_form"].replace("_", " ").title()
    render_hero(
        "Step 1: Scope Builder",
        "Define the formal scope contract that drives autonomous plant design, OpenMC-ready neutronics, thermal-hydraulic assembly, controls, and future deployment workflows.",
        [scope_tag, mode_tag, f"{selected_count} selected list items", f"{completion:.0%} complete"],
    )
    render_kpi_row(
        [
            {"label": "Completion", "value": f"{completion:.0%}", "detail": "Population of the Step 1 scope contract"},
            {"label": "Schema errors", "value": str(error_count), "detail": "Blocking issues for downstream activation"},
            {"label": "Warnings", "value": str(warning_count), "detail": "Business-rule findings to review"},
            {
                "label": "Downstream status",
                "value": "Ready" if not error_count else "Needs fixes",
                "detail": "Whether the current scope can drive Step 2-4 pages",
            },
        ]
    )

    try:
        profile_scope = scope or ScopeV1.model_validate(data)
        profile = build_variant_profile(profile_scope)
        render_card_grid(
            [
                {"title": "Variant profile", "detail": profile.title},
                {"title": "Layout mode", "detail": profile.layout_mode},
                {"title": "Priority transients", "detail": ", ".join(profile.recommended_transients[:3])},
            ],
            columns_per_row=3,
        )
    except Exception:
        pass


def render_sidebar(scope: ScopeV1 | None, findings: dict[str, list[Any]] | None, errors: list[dict[str, Any]]) -> None:
    with st.sidebar:
        st.header("Navigation")
        st.caption("Step 2, Step 3, and Step 4 pages are available from the multipage menu.")
        st.session_state.step_index = STEP_LABELS.index(st.radio("Wizard step", STEP_LABELS, index=st.session_state.step_index))

        st.divider()
        render_global_help_sidebar()
        st.divider()
        st.header("Load / reset")
        uploaded = st.file_uploader("Import scope JSON or YAML", type=["json", "yaml", "yml"])
        if uploaded is not None:
            try:
                raw_text = uploaded.getvalue().decode("utf-8")
                payload = load_scope_data(raw_text, Path(uploaded.name).suffix)
                apply_loaded_payload(payload)
                st.success("Scope file loaded.")
            except Exception as exc:
                st.error(f"Could not load scope file: {exc}")
        if st.button("Reset to default scope", use_container_width=True):
            reset_scope_data()
            st.success("Reset to default scope configuration.")

        st.divider()
        st.header("Validation status")
        if errors:
            st.error(f"Schema validation errors: {len(errors)}")
        elif findings:
            st.success("Schema valid")
            st.write(f"Warnings: {len(findings['warning'])}")
            st.write(f"Info items: {len(findings['info'])}")
        else:
            st.info("Complete the form to validate the scope.")

        if scope:
            st.divider()
            st.header("Quick exports")
            st.download_button(
                "Download JSON",
                data=dump_scope_json(scope),
                file_name="msr_scope_v1.json",
                mime="application/json",
                use_container_width=True,
            )
            st.download_button(
                "Download YAML",
                data=dump_scope_yaml(scope),
                file_name="msr_scope_v1.yaml",
                mime="text/yaml",
                use_container_width=True,
            )


def render_mission_step() -> None:
    render_section_header(
        "Mission and Study Mode",
        "Define the purpose, context, and objectives of your MSR evaluation. These selections establish the analysis framework and activate relevant downstream modules.",
    )

    render_help_box(
        "What is this step?",
        "The Mission step establishes the 'why' of your analysis. Decision context determines regulatory vs. research posture, lifecycle phase affects design maturity assumptions, and primary objectives activate specific physics modules and output packages.",
        "🎯",
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        render_single_select(
            "Decision context", "intent.decision_context", DECISION_CONTEXTS, "Regulatory, research, or conceptual design context"
        )
        render_single_select(
            "Lifecycle phase",
            "intent.lifecycle_phase",
            LIFECYCLE_PHASES,
            "Pre-conceptual, conceptual, preliminary, or detailed design phase",
        )
    with c2:
        render_single_select(
            "Analysis posture", "intent.analysis_posture", ANALYSIS_POSTURES, "Conservative, best-estimate, or optimistic analysis approach"
        )
        render_single_select("Comparison mode", "intent.comparison_mode", COMPARISON_MODES, "Standalone analysis or comparative study mode")
    with c3:
        render_single_select("Time horizon", "intent.time_horizon", TIME_HORIZONS, "Near-term or long-term analysis timeframe")

    st.markdown("---")
    render_grouped_multiselects(
        "Primary objectives",
        "intent.primary_objectives",
        PRIMARY_OBJECTIVES,
        "These objectives drive which modules and outputs the later evaluation model should activate.",
    )


def render_design_step() -> None:
    render_section_header(
        "Design Variant and Plant Basis",
        "Specify the reactor type, fuel chemistry, neutron spectrum, and major plant configuration. This drives the autonomous plant synthesis in Step 2.",
    )

    render_help_box(
        "Understanding Design Configuration",
        "Fuel form determines whether you have flowing liquid fuel or static solid fuel. Salt family (fluoride/chloride) affects neutronics and chemistry. Neutron spectrum (thermal/fast/epithermal) drives moderator requirements. These choices cascade through all downstream analysis.",
        "⚛️",
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        fuel_form = render_single_select("Fuel form", "design_variant.fuel_form", FUEL_FORMS)
        salt_family = render_single_select("Salt family", "design_variant.salt_family", SALT_FAMILIES)
        render_single_select("Salt system", "design_variant.salt_system", SALT_SYSTEMS)
    with c2:
        neutron_spectrum = render_single_select("Neutron spectrum", "design_variant.neutron_spectrum", NEUTRON_SPECTRA)
        render_single_select("Moderator", "design_variant.moderator", MODERATORS)
        render_single_select("Primary configuration", "design_variant.primary_configuration", PRIMARY_CONFIGURATIONS)
    with c3:
        render_single_select("Drain system", "design_variant.drain_system", DRAIN_SYSTEMS)
        render_single_select("Online processing", "design_variant.online_processing", ONLINE_PROCESSING_MODES)
        render_single_select("Intermediate loop", "design_variant.intermediate_loop", INTERMEDIATE_LOOP_OPTIONS)

    c4, c5, c6 = st.columns(3)
    with c4:
        render_single_select("Power conversion / heat use", "design_variant.power_conversion", POWER_CONVERSION_OPTIONS)
        render_single_select("Power class", "design_variant.power_class", POWER_CLASSES)
    with c5:
        if salt_family == "fluoride":
            render_single_select("Lithium isotopic basis", "design_variant.isotopic_basis.lithium_basis", LITHIUM_BASES)
            set_nested("design_variant.isotopic_basis.chlorine_basis", "not_applicable")
        elif salt_family == "chloride":
            render_single_select("Chlorine isotopic basis", "design_variant.isotopic_basis.chlorine_basis", CHLORINE_BASES)
            set_nested("design_variant.isotopic_basis.lithium_basis", "not_applicable")
        else:
            render_single_select("Lithium isotopic basis", "design_variant.isotopic_basis.lithium_basis", LITHIUM_BASES)
            render_single_select("Chlorine isotopic basis", "design_variant.isotopic_basis.chlorine_basis", CHLORINE_BASES)
    with c6:
        if get_nested("design_variant.power_class") == "custom":
            render_optional_number("Target power [MWth]", "design_variant.target_power_mwth")
        else:
            st.caption("Set a custom power class to enter an explicit MWth target.")

    st.markdown("---")
    st.markdown("**Plant baseline**")
    b1, b2, b3, b4 = st.columns(4)
    with b1:
        render_single_select("Configuration basis", "plant_basis.configuration_basis", CONFIGURATION_BASES)
        render_single_select("Configuration maturity", "plant_basis.configuration_maturity", CONFIGURATION_MATURITY_OPTIONS)
    with b2:
        render_single_select("P&ID status", "plant_basis.pid_status", AVAILABILITY_STATUSES)
        render_single_select("Control logic status", "plant_basis.control_logic_status", AVAILABILITY_STATUSES)
    with b3:
        render_single_select("Protection logic status", "plant_basis.protection_logic_status", AVAILABILITY_STATUSES)
        render_single_select("Setpoints status", "plant_basis.setpoints_status", AVAILABILITY_STATUSES)
    with b4:
        render_single_select("Materials basis status", "plant_basis.materials_basis_status", BASIS_STATUSES)
        render_single_select("Instrumentation basis status", "plant_basis.instrumentation_basis_status", BASIS_STATUSES)

    if fuel_form == "static_salt_fuel":
        st.info("Static salt fuel selected. The app will treat flowing-fuel kinetics as optional in later modules.")
    if neutron_spectrum == "fast":
        st.info("Fast spectrum selected. Moderator-related quantities may be reduced or disabled downstream.")


def render_model_boundary_step() -> None:
    render_section_header(
        "Model Boundary and Operating Basis",
        "Define the physical system scope, simulation fidelity, physics coupling, and operating envelope for your evaluation model.",
    )

    render_help_box(
        "Defining Simulation Scope",
        "Modeled domains determine what physical systems are included (core, heat exchangers, etc.). Physics modules select which phenomena are modeled (neutronics, thermal-hydraulics, chemistry). Spatial/temporal fidelity affects resolution and runtime. Coupling level determines how tightly physics are integrated.",
        "🔬",
    )

    c1, c2 = st.columns(2)
    with c1:
        render_grouped_multiselects(
            "Modeled domains",
            "model_boundary.modeled_domains",
            MODELED_DOMAINS,
            "These determine the physical system boundary for future simulation assembly.",
        )
    with c2:
        render_grouped_multiselects(
            "Physics modules",
            "model_boundary.physics_modules",
            PHYSICS_MODULES,
            "These determine which solver or surrogate modules can be activated later.",
        )

    c3, c4, c5 = st.columns(3)
    with c3:
        render_single_select("Spatial fidelity", "model_boundary.spatial_fidelity", SPATIAL_FIDELITY_OPTIONS)
    with c4:
        render_single_select("Coupling level", "model_boundary.coupling_level", COUPLING_LEVEL_OPTIONS)
    with c5:
        render_single_select("Temporal fidelity", "model_boundary.temporal_fidelity", TEMPORAL_FIDELITY_OPTIONS)

    st.markdown("---")
    st.markdown("**Operating basis**")
    o1, o2 = st.columns(2)
    with o1:
        render_grouped_multiselects("Operating states", "operating_basis.operating_states", OPERATING_STATES)
        render_grouped_multiselects("Online operations", "operating_basis.online_operations", ONLINE_OPERATIONS)
    with o2:
        render_single_select("Power range mode", "operating_basis.power_range_mode", POWER_RANGE_MODES)
        render_single_select("Load-follow mode", "operating_basis.load_follow_mode", LOAD_FOLLOW_MODES)
        render_single_select("Heat sink basis", "operating_basis.heat_sink_basis", HEAT_SINK_BASES)
        render_single_select(
            "Natural circulation credit",
            "operating_basis.natural_circulation_credit",
            NATURAL_CIRCULATION_CREDIT_OPTIONS,
        )


def render_metrics_step() -> None:
    render_section_header(
        "Figures of Merit",
        "Select performance metrics and define their roles as constraints, optimization targets, or report-only outputs.",
    )

    render_help_box(
        "Metrics and Performance Tracking",
        "Select metrics that align with your primary objectives. Role determines how each metric is used: constraints define limits, optimization targets drive design search, report-only outputs are tracked but not enforced. Priority helps focus analysis resources.",
        "📊",
    )

    render_grouped_multiselects(
        "Select metrics",
        "figures_of_merit.selected_metrics",
        METRIC_CATALOG,
        "Each selected metric can be tagged as a constraint, optimization target, or report-only output.",
    )
    selected_metrics = get_nested("figures_of_merit.selected_metrics", []) or []
    if not selected_metrics:
        st.warning("Select at least one figure of merit to configure metric roles and priorities.")
        return

    rows: list[dict[str, Any]] = []
    for metric_key in selected_metrics:
        rows.append(
            {
                "metric_key": metric_key,
                "metric": METRIC_CATALOG[metric_key].label,
                "group": METRIC_CATALOG[metric_key].group,
                "role": get_nested("figures_of_merit.metric_role", {}).get(metric_key, "report_only"),
                "priority": get_nested("figures_of_merit.metric_priority", {}).get(metric_key, "medium"),
                "acceptance_type": get_nested("figures_of_merit.acceptance_type", {}).get(metric_key, "informational"),
            }
        )
    metric_df = pd.DataFrame(rows)
    edited_df = st.data_editor(
        metric_df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "metric_key": st.column_config.TextColumn("Metric key", disabled=True),
            "metric": st.column_config.TextColumn("Metric", disabled=True),
            "group": st.column_config.TextColumn("Group", disabled=True),
            "role": st.column_config.SelectboxColumn(
                "Role",
                options=[option.key for option in METRIC_ROLES],
                format_func=lambda item: next(option.label for option in METRIC_ROLES if option.key == item),
                required=True,
            ),
            "priority": st.column_config.SelectboxColumn(
                "Priority",
                options=[option.key for option in METRIC_PRIORITIES],
                format_func=lambda item: next(option.label for option in METRIC_PRIORITIES if option.key == item),
                required=True,
            ),
            "acceptance_type": st.column_config.SelectboxColumn(
                "Acceptance type",
                options=[option.key for option in ACCEPTANCE_TYPES],
                format_func=lambda item: next(option.label for option in ACCEPTANCE_TYPES if option.key == item),
                required=True,
            ),
        },
        key="widget::metric_editor",
    )
    set_nested("figures_of_merit.metric_role", dict(zip(edited_df["metric_key"], edited_df["role"], strict=False)))
    set_nested("figures_of_merit.metric_priority", dict(zip(edited_df["metric_key"], edited_df["priority"], strict=False)))
    set_nested("figures_of_merit.acceptance_type", dict(zip(edited_df["metric_key"], edited_df["acceptance_type"], strict=False)))


def render_safety_basis_step() -> None:
    render_section_header(
        "Safety Basis, PIRT, Scenarios, and Acceptance Criteria",
        "Establish the safety framework, identify important phenomena, select event scenarios, and define acceptance limits.",
    )

    render_help_box(
        "Safety and Acceptance Framework",
        "PIRT (Phenomena Identification and Ranking Table) identifies governing phenomena. Event categories and scenario families determine which transients to analyze. Acceptance criteria define numerical limits for temperatures, pressures, and releases that must not be exceeded.",
        "🛡️",
    )

    c1, c2 = st.columns(2)
    with c1:
        render_single_select("PIRT profile", "safety_basis.pirt_profile", PIRT_PROFILES)
        render_grouped_multiselects(
            "High-importance phenomena",
            "safety_basis.high_importance_phenomena",
            PHENOMENON_CATALOG,
            "These are the governing phenomena the downstream model should trace back to requirements and validation basis.",
        )
    with c2:
        render_grouped_multiselects("Event categories", "safety_basis.event_categories", EVENT_CATEGORIES)
        render_grouped_multiselects("Scenario families", "safety_basis.scenario_families", SCENARIO_FAMILIES)

    st.markdown("---")
    a1, a2 = st.columns([1.2, 1.8])
    with a1:
        profile = render_single_select("Acceptance profile", "acceptance_criteria.profile", ACCEPTANCE_PROFILES)
        if st.button("Apply profile preset", use_container_width=True):
            apply_acceptance_profile(profile)
        st.caption("Profile presets only set boolean requirements and notes. Numerical limits remain user-specified.")
        for field_name, field_label in ACCEPTANCE_BOOLEAN_FIELDS.items():
            render_toggle(field_label, f"acceptance_criteria.{field_name}")
    with a2:
        n1, n2 = st.columns(2)
        numeric_paths = [
            ("acceptance_criteria.max_fuel_salt_temperature_c", "Max fuel salt temperature [degC]"),
            ("acceptance_criteria.max_structure_temperature_c", "Max structure temperature [degC]"),
            ("acceptance_criteria.max_moderator_temperature_c", "Max moderator temperature [degC]"),
            ("acceptance_criteria.max_primary_pressure_bar", "Max primary pressure [bar]"),
            ("acceptance_criteria.min_shutdown_margin_pcm", "Min shutdown margin [pcm]"),
            ("acceptance_criteria.max_release_fraction", "Max release fraction [0-1]"),
            ("acceptance_criteria.max_tritium_release_rate", "Max tritium release rate [user units]"),
            ("acceptance_criteria.max_offsite_dose_msv", "Max offsite dose [mSv]"),
        ]
        for index, (path, label) in enumerate(numeric_paths):
            target_column = n1 if index % 2 == 0 else n2
            with target_column:
                render_optional_number(label, path)
        notes_key = "widget::acceptance_criteria.notes"
        sync_widget_state(notes_key, get_nested("acceptance_criteria.notes", ""))
        notes_value = st.text_area("Acceptance notes", key=notes_key, height=120)
        set_nested("acceptance_criteria.notes", notes_value)


def render_evidence_outputs_step() -> None:
    render_section_header(
        "Controls, Evidence Basis, and Outputs",
        "Specify control system representation, validation approach, uncertainty treatment, and output packaging requirements.",
    )

    render_help_box(
        "Evidence and Output Configuration",
        "Controls representation determines whether control logic is explicit, implicit, or parametric. Validation basis specifies what experimental data supports your model. Output package defines which artifacts are generated. Uncertainty mode affects statistical treatment of results.",
        "📋",
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        render_single_select("Controls representation", "controls_and_actions.controls_representation", CONTROLS_REPRESENTATION_OPTIONS)
        render_single_select(
            "Protection representation",
            "controls_and_actions.protection_representation",
            PROTECTION_REPRESENTATION_OPTIONS,
        )
    with c2:
        render_single_select("Operator actions", "controls_and_actions.operator_actions", OPERATOR_ACTION_OPTIONS)
        render_single_select(
            "Interlocks and bypasses",
            "controls_and_actions.interlocks_and_bypasses",
            INTERLOCK_OPTIONS,
        )
    with c3:
        render_single_select("Analysis basis", "evidence_basis.analysis_basis", ANALYSIS_BASES)
        render_single_select("Uncertainty mode", "evidence_basis.uncertainty_mode", UNCERTAINTY_MODES)

    c4, c5 = st.columns(2)
    with c4:
        render_single_select("Validation basis", "evidence_basis.validation_basis", VALIDATION_BASES)
        render_grouped_multiselects(
            "Validation data types",
            "evidence_basis.validation_data_types",
            VALIDATION_DATA_TYPES,
        )
        render_single_select(
            "Configuration-control state",
            "evidence_basis.configuration_control_state",
            CONFIGURATION_CONTROL_STATES,
        )
    with c5:
        render_single_select("Output package", "outputs_and_governance.output_package", OUTPUT_PACKAGES)
        render_single_select("Output detail", "outputs_and_governance.output_detail", OUTPUT_DETAILS)
        render_toggle("Save assumptions", "outputs_and_governance.save_assumptions")
        render_toggle("Save model version", "outputs_and_governance.save_model_version")
        render_toggle("Save database versions", "outputs_and_governance.save_database_versions")
        render_toggle("Save event library version", "outputs_and_governance.save_event_library_version")
        render_toggle(
            "Save acceptance profile version",
            "outputs_and_governance.save_acceptance_profile_version",
        )


def render_review_step(scope: ScopeV1 | None, findings: dict[str, list[Any]] | None, errors: list[dict[str, Any]]) -> None:
    st.subheader("Review, findings, and export")

    if errors:
        st.error("Schema validation failed. Fix the issues below before exporting a validated scope.")
        st.json(errors)
        return

    if findings is not None:
        if findings["error"]:
            st.error("Business-rule validation failed. Fix the errors below before treating this scope as complete.")
        elif findings["warning"]:
            st.warning("Schema validation passed, but there are warnings to review.")
        else:
            st.success("Scope is valid and ready to seed downstream model assembly.")

        for severity in ("error", "warning", "info"):
            items = findings[severity]
            if items:
                with st.expander(f"{severity.title()}s ({len(items)})", expanded=(severity == "error")):
                    for item in items:
                        st.markdown(f"**{item.code}** — `{item.path}`")
                        st.write(item.message)
                        if item.suggestion:
                            st.caption(item.suggestion)

    if scope is None:
        return

    # Scope Contract Submission Section
    st.markdown("---")
    st.markdown("### 📋 Scope Contract Submission")

    has_errors = findings is not None and findings["error"]
    can_submit = not has_errors

    if st.session_state.scope_submitted:
        st.success(f"✅ Scope contract submitted on {st.session_state.scope_submission_time}")
        st.info("This scope is now driving downstream model synthesis. You can refine specifications below if needed.")

        col1, col2 = st.columns([1, 3])
        with col1:
            if st.button("🔄 Refine Specifications", use_container_width=True, type="secondary"):
                st.session_state.scope_submitted = False
                st.session_state.scope_submission_time = None
                st.rerun()
        with col2:
            st.caption("Click to unlock and modify the scope contract. You'll need to re-submit after making changes.")
    else:
        if can_submit:
            st.info(
                "👉 Your scope is valid and ready to drive downstream model synthesis. Submit the contract to proceed to Step 2: Plant Designer."
            )

            col1, col2 = st.columns([1, 3])
            with col1:
                if st.button("✅ Submit Scope Contract", use_container_width=True, type="primary"):
                    st.session_state.scope_submitted = True
                    st.session_state.scope_submission_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    st.success("Scope contract submitted successfully!")
                    st.balloons()
                    st.rerun()
            with col2:
                st.caption("This will finalize your scope and enable autonomous plant design synthesis in Step 2.")
        else:
            st.warning("⚠️ Cannot submit scope contract: Please resolve all validation errors first.")

    st.markdown("---")

    data = scope.to_clean_dict()
    profile = build_variant_profile(scope)
    st.markdown("### Variant intelligence")
    st.write(profile.summary)
    render_card_grid(
        [
            {"title": "Active systems", "detail": ", ".join(profile.active_systems[:4])},
            {"title": "Emphasized metrics", "detail": ", ".join(profile.emphasized_metrics[:4])},
            {"title": "Operator focus", "detail": ", ".join(profile.operator_focus[:4])},
        ],
        columns_per_row=3,
    )
    st.dataframe(activation_matrix(scope), use_container_width=True, hide_index=True)
    summary_tab, payload_tab, schema_tab = st.tabs(["Summary", "Payload", "JSON schema"])
    with summary_tab:
        left, right = st.columns(2)
        with left:
            st.markdown("**Intent**")
            st.json(data["intent"])
            st.markdown("**Design variant**")
            st.json(data["design_variant"])
        with right:
            st.markdown("**Model boundary**")
            st.json(data["model_boundary"])
            st.markdown("**Safety basis**")
            st.json(data["safety_basis"])
    with payload_tab:
        export_format = st.radio("Export view", ["YAML", "JSON"], horizontal=True)
        if export_format == "YAML":
            yaml_text = dump_scope_yaml(scope)
            st.code(yaml_text, language="yaml")
            st.download_button("Download YAML", yaml_text, "msr_scope_v1.yaml", "text/yaml")
        else:
            json_text = dump_scope_json(scope)
            st.code(json_text, language="json")
            st.download_button("Download JSON", json_text, "msr_scope_v1.json", "application/json")
    with schema_tab:
        schema_text = json.dumps(ScopeV1.model_json_schema(), indent=2)
        st.code(schema_text, language="json")
        st.download_button("Download JSON schema", schema_text, "scope_v1_schema.json", "application/json")


# ---------------------------------------------------------------------------
# Main app
# ---------------------------------------------------------------------------
def main() -> None:
    init_state()
    scope, errors, findings = validate_scope_payload()
    render_header(scope, findings, errors)
    render_sidebar(scope, findings, errors)

    # Add contextual help for the scope builder
    render_contextual_help("scope_builder")

    step = st.session_state.step_index
    if step == 0:
        render_mission_step()
    elif step == 1:
        render_design_step()
    elif step == 2:
        render_model_boundary_step()
    elif step == 3:
        render_metrics_step()
    elif step == 4:
        render_safety_basis_step()
    elif step == 5:
        render_evidence_outputs_step()
    else:
        render_review_step(scope, findings, errors)

    st.session_state.resync_widgets = False


if __name__ == "__main__":
    main()
