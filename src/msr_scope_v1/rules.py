from __future__ import annotations

from dataclasses import dataclass

from .models import ScopeV1


@dataclass(frozen=True)
class RuleFinding:
    severity: str
    code: str
    path: str
    message: str
    suggestion: str | None = None


def evaluate_scope_rules(scope: ScopeV1) -> list[RuleFinding]:
    findings: list[RuleFinding] = []

    dv = scope.design_variant
    mb = scope.model_boundary
    ob = scope.operating_basis
    fom = scope.figures_of_merit
    sb = scope.safety_basis
    ac = scope.acceptance_criteria
    ca = scope.controls_and_actions
    ev = scope.evidence_basis
    out = scope.outputs_and_governance
    intent = scope.intent

    def add(severity: str, code: str, path: str, message: str, suggestion: str | None = None) -> None:
        findings.append(RuleFinding(severity, code, path, message, suggestion))

    # ------------------------------------------------------------------
    # Core branching rules from the scope framework
    # ------------------------------------------------------------------
    if dv.fuel_form == "circulating_liquid_fuel":
        if "neutronics_kinetics" not in mb.physics_modules:
            add(
                "warning",
                "circulating-liquid-neutronics",
                "model_boundary.physics_modules",
                "Circulating liquid-fuel studies usually need neutronics / kinetics enabled.",
                "Add the neutronics_kinetics module if flowing-fuel kinetics will be analyzed.",
            )
        if "depletion_composition" not in mb.physics_modules:
            add(
                "warning",
                "circulating-liquid-composition",
                "model_boundary.physics_modules",
                "Circulating liquid-fuel studies often require depletion / composition evolution.",
                "Enable depletion_composition if online feed / bleed or campaign evolution is in scope.",
            )
        if dv.drain_system == "none_applicable":
            add(
                "error",
                "circulating-liquid-drain-system",
                "design_variant.drain_system",
                "Circulating liquid-fuel configurations should not use 'none_applicable' for the drain system in v1.",
                "Select freeze_plug_and_drain_tank, passive_gravity_drain, or active_drain.",
            )
        if "precursor_transport" not in sb.high_importance_phenomena:
            add(
                "warning",
                "circulating-liquid-precursors",
                "safety_basis.high_importance_phenomena",
                "Flowing-fuel designs commonly require delayed neutron precursor transport to be tracked as a high-importance phenomenon.",
                "Add precursor_transport to the high-importance phenomena list.",
            )

    if dv.fuel_form == "static_salt_fuel" and dv.drain_system != "none_applicable":
        add(
            "info",
            "static-salt-drain-info",
            "design_variant.drain_system",
            "Static salt fuel designs may not require an active fuel drain-system representation.",
            "Keep the selected drain-system option only if it applies to coolant salt or another specific subsystem.",
        )

    if dv.neutron_spectrum == "thermal" and dv.moderator == "none":
        add(
            "error",
            "thermal-moderator-required",
            "design_variant.moderator",
            "Thermal-spectrum configurations require a moderator choice other than 'none'.",
            "Select graphite_in_core, graphite_reflector_or_external, or other.",
        )

    if dv.neutron_spectrum == "fast" and dv.moderator != "none":
        add(
            "warning",
            "fast-spectrum-moderator",
            "design_variant.moderator",
            "Fast-spectrum configurations usually use no moderator in this framework.",
            "Change the moderator to 'none' unless you intentionally need a special case.",
        )

    if dv.salt_family == "fluoride" and dv.isotopic_basis.lithium_basis == "not_applicable":
        add(
            "error",
            "fluoride-lithium-basis",
            "design_variant.isotopic_basis.lithium_basis",
            "Fluoride systems require a lithium isotopic basis selection in v1.",
            "Choose natural_li or li7_enriched.",
        )

    if dv.salt_family == "chloride" and dv.isotopic_basis.chlorine_basis == "not_applicable":
        add(
            "error",
            "chloride-chlorine-basis",
            "design_variant.isotopic_basis.chlorine_basis",
            "Chloride systems require a chlorine isotopic basis selection in v1.",
            "Choose natural_cl or cl37_enriched.",
        )

    if dv.intermediate_loop == "none" and dv.power_conversion == "rankine":
        if "chemical_interaction_events" not in sb.scenario_families:
            add(
                "error",
                "rankine-no-intermediate-loop-chemical-events",
                "safety_basis.scenario_families",
                "A Rankine system without an intermediate loop should include chemical interaction events in the scenario library.",
                "Add chemical_interaction_events to the selected scenario families.",
            )
        if "salt_water_interaction" not in sb.high_importance_phenomena:
            add(
                "warning",
                "rankine-no-intermediate-loop-salt-water",
                "safety_basis.high_importance_phenomena",
                "Water / steam interaction is a likely high-importance phenomenon for this configuration.",
                "Add salt_water_interaction to the high-importance phenomena list.",
            )

    if ob.load_follow_mode != "none":
        if ca.controls_representation == "none":
            add(
                "error",
                "load-follow-controls-required",
                "controls_and_actions.controls_representation",
                "Load-following studies require a controls representation other than 'none'.",
                "Select simplified or detailed controls logic.",
            )
        for metric in ("ramp_rate", "turndown_range", "transient_stability"):
            if metric not in fom.selected_metrics:
                add(
                    "warning",
                    f"load-follow-metric-{metric}",
                    "figures_of_merit.selected_metrics",
                    f"{metric} is recommended when load-following is in scope.",
                    f"Add {metric} to the selected metrics.",
                )
        if "load_follow" not in ob.operating_states:
            add(
                "warning",
                "load-follow-state",
                "operating_basis.operating_states",
                "Load-follow mode is selected, but the load_follow operating state is not active.",
                "Add load_follow to the operating states list.",
            )

    if dv.drain_system != "none_applicable":
        if "drain_down" not in sb.high_importance_phenomena:
            add(
                "warning",
                "drain-down-phenomenon",
                "safety_basis.high_importance_phenomena",
                "Drain-capable designs should usually include drain_down as a high-importance phenomenon.",
                "Add drain_down to the high-importance phenomena list.",
            )
        if dv.drain_system == "freeze_plug_and_drain_tank" and "freeze_plug_melting" not in sb.high_importance_phenomena:
            add(
                "warning",
                "freeze-plug-phenomenon",
                "safety_basis.high_importance_phenomena",
                "Freeze-plug designs should usually include freeze_plug_melting as a high-importance phenomenon.",
                "Add freeze_plug_melting to the high-importance phenomena list.",
            )
        if "drained_state" not in ob.operating_states:
            add(
                "info",
                "drained-state-operating-basis",
                "operating_basis.operating_states",
                "A drain-capable design may benefit from including a drained-state operating condition.",
                "Add drained_state if safe shutdown in drain tanks is part of the evaluation scope.",
            )

    # ------------------------------------------------------------------
    # Mission-to-model consistency
    # ------------------------------------------------------------------
    objectives = set(intent.primary_objectives)

    if "source_term" in objectives and "fission_product_transport" not in mb.physics_modules:
        add(
            "warning",
            "source-term-module",
            "model_boundary.physics_modules",
            "Source-term objectives are selected, but fission-product transport is not enabled.",
            "Enable fission_product_transport.",
        )

    if "tritium_management" in objectives and "tritium_transport" not in mb.physics_modules:
        add(
            "warning",
            "tritium-module",
            "model_boundary.physics_modules",
            "Tritium management is selected, but tritium transport is not enabled.",
            "Enable tritium_transport.",
        )

    if "economics" in objectives and "economics" not in mb.physics_modules:
        add(
            "info",
            "economics-module",
            "model_boundary.physics_modules",
            "Economics is a primary objective, but the economics module is not active.",
            "Enable the economics module when cost proxies are needed in the scope.",
        )

    if "operability_load_following" in objectives and ob.load_follow_mode == "none":
        add(
            "warning",
            "operability-load-follow-mode",
            "operating_basis.load_follow_mode",
            "Operability / load following is a primary objective, but load-follow mode is disabled.",
            "Set load_follow_mode to limited or full.",
        )

    # ------------------------------------------------------------------
    # Event / acceptance / evidence basis rules
    # ------------------------------------------------------------------
    licensing_like = intent.decision_context in {"licensing_basis", "confirmatory_analysis"}
    if licensing_like:
        if ac.profile == "screening":
            add(
                "error",
                "licensing-acceptance-profile",
                "acceptance_criteria.profile",
                "Licensing-basis and confirmatory analyses should not use the screening acceptance profile.",
                "Choose engineering, licensing, or custom_user_defined.",
            )
        if ev.validation_basis == "assumed":
            add(
                "error",
                "licensing-validation-basis",
                "evidence_basis.validation_basis",
                "Licensing-basis and confirmatory analyses require more than an assumed validation basis.",
                "Choose literature_based, benchmarked, or experimentally_supported.",
            )
        if ev.configuration_control_state not in {"reviewed", "approved"}:
            add(
                "error",
                "licensing-config-control",
                "evidence_basis.configuration_control_state",
                "Licensing-basis and confirmatory analyses require a reviewed or approved configuration-control state.",
                "Set configuration_control_state to reviewed or approved.",
            )
        if out.output_package not in {"licensing_summary", "traceability_matrix", "scenario_report"}:
            add(
                "warning",
                "licensing-output-package",
                "outputs_and_governance.output_package",
                "A more formal output package is recommended for licensing-basis or confirmatory studies.",
                "Use licensing_summary, traceability_matrix, or scenario_report.",
            )

    if "bdbe" in sb.event_categories and "containment" not in mb.modeled_domains:
        add(
            "warning",
            "bdbe-containment-domain",
            "model_boundary.modeled_domains",
            "BDBE studies often benefit from including containment / functional containment in the modeled domains.",
            "Add containment to modeled_domains if severe-event consequences are being assessed.",
        )

    if sb.pirt_profile == "design_specific" and not sb.high_importance_phenomena:
        add(
            "error",
            "design-specific-pirt-empty",
            "safety_basis.high_importance_phenomena",
            "A design-specific PIRT profile requires at least one selected high-importance phenomenon.",
            "Select the governing phenomena for this design branch.",
        )

    if ev.analysis_basis in {"uncertainty_propagation", "risk_informed"} and ev.uncertainty_mode == "none":
        add(
            "error",
            "uq-basis-without-mode",
            "evidence_basis.uncertainty_mode",
            "Uncertainty propagation or risk-informed analysis requires an uncertainty mode other than 'none'.",
            "Choose parametric, scenario, or combined.",
        )

    if ev.validation_basis == "experimentally_supported" and not ev.validation_data_types:
        add(
            "warning",
            "experimental-validation-types",
            "evidence_basis.validation_data_types",
            "Experimental validation is selected, but no validation data types are specified.",
            "Select one or more validation data types.",
        )

    # ------------------------------------------------------------------
    # Basic completeness checks
    # ------------------------------------------------------------------
    if not fom.selected_metrics:
        add(
            "error",
            "no-metrics-selected",
            "figures_of_merit.selected_metrics",
            "At least one figure of merit must be selected.",
            "Select the FoMs that define success for this scope.",
        )

    if not sb.event_categories:
        add(
            "error",
            "no-event-categories",
            "safety_basis.event_categories",
            "At least one event category must be selected.",
            "Choose one or more of normal_operation, aoo, dbe, or bdbe.",
        )

    if not sb.scenario_families:
        add(
            "warning",
            "no-scenario-families",
            "safety_basis.scenario_families",
            "No scenario families are selected yet.",
            "Choose the scenario families the downstream model should generate.",
        )

    return findings


def findings_by_severity(findings: list[RuleFinding]) -> dict[str, list[RuleFinding]]:
    grouped: dict[str, list[RuleFinding]] = {"error": [], "warning": [], "info": []}
    for finding in findings:
        grouped.setdefault(finding.severity, []).append(finding)
    return grouped
