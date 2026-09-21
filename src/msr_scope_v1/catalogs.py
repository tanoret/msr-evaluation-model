from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    key: str
    label: str
    description: str = ""
    group: str = ""


# ---------------------------------------------------------------------------
# Single-select option catalogs
# ---------------------------------------------------------------------------
DECISION_CONTEXTS = [
    Option("concept_screening", "Concept screening", "Early-stage concept filtering."),
    Option("design_trade_study", "Design trade study", "Compare design branches and trade spaces."),
    Option("operational_decision_support", "Operational decision support", "Support operating choices and transient planning."),
    Option("licensing_basis", "Licensing basis", "Develop or support licensing-basis cases."),
    Option("confirmatory_analysis", "Confirmatory analysis", "Independent or confirmatory evaluation."),
    Option("r_and_d_prioritization", "R&D prioritization", "Identify experiments, data gaps, and model needs."),
]

LIFECYCLE_PHASES = [
    Option("conceptual", "Conceptual"),
    Option("preliminary_design", "Preliminary design"),
    Option("detailed_design", "Detailed design"),
    Option("pre_licensing", "Pre-licensing"),
    Option("licensing_support", "Licensing support"),
    Option("operations_support", "Operations support"),
]

ANALYSIS_POSTURES = [
    Option("screening", "Screening / low fidelity"),
    Option("engineering_best_estimate", "Engineering best-estimate"),
    Option("conservative_safety", "Conservative safety analysis"),
    Option("licensing_grade", "Licensing-grade / traceable"),
]

COMPARISON_MODES = [
    Option("single_design", "Single design"),
    Option("multi_design", "Multi-design comparison"),
    Option("scenario_comparison", "Scenario comparison on one design"),
]

TIME_HORIZONS = [
    Option("steady_state", "Steady-state"),
    Option("short_transient", "Short transient"),
    Option("startup_shutdown", "Startup / shutdown sequence"),
    Option("campaign_depletion", "Campaign / depletion interval"),
    Option("lifetime_comparison", "Lifetime / fleet comparison"),
]

FUEL_FORMS = [
    Option("circulating_liquid_fuel", "Circulating liquid-fueled MSR"),
    Option("static_salt_fuel", "Static salt fuel design"),
]

SALT_FAMILIES = [
    Option("fluoride", "Fluoride"),
    Option("chloride", "Chloride"),
    Option("custom", "Custom / other"),
]

SALT_SYSTEMS = [
    Option("flibe", "FLiBe"),
    Option("flinak", "FLiNaK"),
    Option("lif_naf_kf", "LiF-NaF-KF / related fluoride blend"),
    Option("nacl_mgcl2", "NaCl-MgCl2"),
    Option("kcl_zrcl4", "KCl-ZrCl4 / related chloride blend"),
    Option("custom", "Custom / other"),
]

LITHIUM_BASES = [
    Option("not_applicable", "Not applicable"),
    Option("natural_li", "Natural lithium"),
    Option("li7_enriched", "Li-7 enriched"),
]

CHLORINE_BASES = [
    Option("not_applicable", "Not applicable"),
    Option("natural_cl", "Natural chlorine"),
    Option("cl37_enriched", "Cl-37 enriched"),
]

NEUTRON_SPECTRA = [
    Option("thermal", "Thermal"),
    Option("epithermal", "Epithermal"),
    Option("fast", "Fast"),
]

MODERATORS = [
    Option("graphite_in_core", "Graphite in-core"),
    Option("graphite_reflector_or_external", "Graphite reflector / external moderator"),
    Option("none", "None"),
    Option("other", "Other"),
]

PRIMARY_CONFIGURATIONS = [
    Option("loop", "Loop"),
    Option("pool_integral", "Pool / integral"),
    Option("hybrid", "Hybrid"),
]

DRAIN_SYSTEMS = [
    Option("freeze_plug_and_drain_tank", "Freeze plug + drain tank"),
    Option("passive_gravity_drain", "Passive gravity drain"),
    Option("active_drain", "Active drain system"),
    Option("none_applicable", "No drain system applicable"),
]

ONLINE_PROCESSING_MODES = [
    Option("none", "None"),
    Option("batch", "Batch"),
    Option("continuous", "Continuous online removal / addition"),
]

INTERMEDIATE_LOOP_OPTIONS = [
    Option("none", "None"),
    Option("present", "Present"),
]

POWER_CONVERSION_OPTIONS = [
    Option("rankine", "Rankine"),
    Option("brayton", "Brayton"),
    Option("process_heat", "Process heat"),
    Option("hybrid", "Hybrid"),
    Option("not_yet_defined", "Not yet defined"),
]

POWER_CLASSES = [
    Option("test_or_micro", "Test / micro reactor"),
    Option("demonstration", "Demonstration"),
    Option("commercial", "Commercial"),
    Option("custom", "Custom"),
]

CONFIGURATION_BASES = [
    Option("generic_reference", "Generic reference concept"),
    Option("vendor_specific", "Vendor-specific concept"),
    Option("custom_user_defined", "Custom user-defined plant"),
]

CONFIGURATION_MATURITY_OPTIONS = [
    Option("conceptual", "Conceptual"),
    Option("preliminary", "Preliminary"),
    Option("detailed", "Detailed"),
    Option("frozen_baseline", "Frozen baseline"),
]

AVAILABILITY_STATUSES = [
    Option("unavailable", "Unavailable"),
    Option("partial", "Partial"),
    Option("available", "Available"),
]

BASIS_STATUSES = [
    Option("screening", "Screening"),
    Option("preliminary", "Preliminary"),
    Option("defined", "Defined"),
]

SPATIAL_FIDELITY_OPTIONS = [
    Option("lumped", "Lumped parameter"),
    Option("one_dimensional_network", "1D network"),
    Option("reduced_order_multi_region", "Reduced-order multi-region"),
    Option("hybrid_multiscale", "Hybrid reduced-order + localized high-fidelity"),
    Option("high_fidelity_localized", "High-fidelity localized"),
]

COUPLING_LEVEL_OPTIONS = [
    Option("uncoupled", "Uncoupled"),
    Option("one_way", "One-way coupled"),
    Option("loose_iterative", "Loose iterative coupling"),
    Option("tightly_coupled", "Tightly coupled multiphysics"),
]

TEMPORAL_FIDELITY_OPTIONS = [
    Option("steady_only", "Steady-state only"),
    Option("quasi_static", "Quasi-static"),
    Option("transient", "Transient"),
    Option("multi_timescale", "Multi-timescale"),
]

POWER_RANGE_MODES = [
    Option("nominal_only", "Nominal only"),
    Option("min_max_defined", "Min / max defined"),
]

LOAD_FOLLOW_MODES = [
    Option("none", "None"),
    Option("limited", "Limited"),
    Option("full", "Full"),
]

HEAT_SINK_BASES = [
    Option("nominal", "Nominal heat sink"),
    Option("degraded", "Degraded heat sink"),
    Option("loss_of_sink_in_scope", "Loss of heat sink in scope"),
]

NATURAL_CIRCULATION_CREDIT_OPTIONS = [
    Option("not_credited", "Not credited"),
    Option("credited", "Credited in transient response"),
    Option("primary_safety_function", "Primary safety function"),
]

PIRT_PROFILES = [
    Option("generic_msr", "Generic MSR PIRT profile"),
    Option("design_specific", "Design-specific PIRT profile"),
]

ACCEPTANCE_PROFILES = [
    Option("screening", "Screening"),
    Option("engineering", "Engineering"),
    Option("licensing", "Licensing"),
    Option("custom_user_defined", "Custom user-defined"),
]

CONTROLS_REPRESENTATION_OPTIONS = [
    Option("none", "None"),
    Option("simplified", "Simplified logic"),
    Option("detailed", "Detailed logic"),
]

PROTECTION_REPRESENTATION_OPTIONS = [
    Option("none", "None"),
    Option("simplified", "Simplified trip logic"),
    Option("detailed", "Detailed protection system"),
]

OPERATOR_ACTION_OPTIONS = [
    Option("not_credited", "Operator actions not credited"),
    Option("credited_with_time_window", "Credited with time window"),
]

INTERLOCK_OPTIONS = [
    Option("excluded", "Excluded"),
    Option("included", "Included where relevant"),
]

ANALYSIS_BASES = [
    Option("deterministic_nominal", "Deterministic nominal"),
    Option("sensitivity_study", "Sensitivity study"),
    Option("uncertainty_propagation", "Uncertainty propagation"),
    Option("risk_informed", "Risk-informed evaluation"),
]

UNCERTAINTY_MODES = [
    Option("none", "None"),
    Option("parametric", "Parametric"),
    Option("scenario", "Scenario"),
    Option("combined", "Combined"),
]

VALIDATION_BASES = [
    Option("assumed", "Assumed"),
    Option("literature_based", "Literature-based"),
    Option("benchmarked", "Benchmarked"),
    Option("experimentally_supported", "Experimentally supported"),
]

CONFIGURATION_CONTROL_STATES = [
    Option("draft", "Draft"),
    Option("working_baseline", "Working baseline"),
    Option("reviewed", "Reviewed"),
    Option("approved", "Approved"),
]

OUTPUT_PACKAGES = [
    Option("dashboard", "Interactive dashboard"),
    Option("trade_study_report", "Engineering trade-study report"),
    Option("licensing_summary", "Licensing-style summary"),
    Option("scenario_report", "Scenario report"),
    Option("traceability_matrix", "Traceability matrix"),
]

OUTPUT_DETAILS = [
    Option("fom_only", "FoMs only"),
    Option("time_histories", "FoMs + time histories"),
    Option("inventories_and_source_term", "FoMs + inventories + source-term ledgers"),
    Option("full_audit_trail", "Full audit trail"),
]

METRIC_ROLES = [
    Option("constraint", "Constraint"),
    Option("optimization_target", "Optimization target"),
    Option("report_only", "Report only"),
]

METRIC_PRIORITIES = [
    Option("high", "High"),
    Option("medium", "Medium"),
    Option("low", "Low"),
]

ACCEPTANCE_TYPES = [
    Option("regulatory_limit", "Regulatory limit"),
    Option("design_limit", "Design limit"),
    Option("internal_target", "Internal target"),
    Option("informational", "Informational"),
]

# ---------------------------------------------------------------------------
# Multi-select catalogs
# ---------------------------------------------------------------------------
PRIMARY_OBJECTIVES = {
    "safety_margin": Option("safety_margin", "Safety margin", group="Mission"),
    "thermal_performance": Option("thermal_performance", "Thermal performance", group="Mission"),
    "fuel_cycle_performance": Option("fuel_cycle_performance", "Fuel cycle performance", group="Mission"),
    "source_term": Option("source_term", "Source term / radionuclide behavior", group="Mission"),
    "tritium_management": Option("tritium_management", "Tritium management", group="Mission"),
    "operability_load_following": Option("operability_load_following", "Operability / load following", group="Mission"),
    "economics": Option("economics", "Economics", group="Mission"),
    "waste_and_proliferation": Option("waste_and_proliferation", "Waste / proliferation", group="Mission"),
}

MODELED_DOMAINS = {
    "core": Option("core", "Core", group="Modeled domains"),
    "vessel": Option("vessel", "Vessel", group="Modeled domains"),
    "primary_loop": Option("primary_loop", "Primary loop", group="Modeled domains"),
    "intermediate_loop": Option("intermediate_loop", "Intermediate loop", group="Modeled domains"),
    "secondary_system": Option("secondary_system", "Secondary / power conversion system", group="Modeled domains"),
    "drain_tanks": Option("drain_tanks", "Drain tanks", group="Modeled domains"),
    "off_gas": Option("off_gas", "Off-gas system", group="Modeled domains"),
    "containment": Option("containment", "Containment / functional containment", group="Modeled domains"),
}

PHYSICS_MODULES = {
    "neutronics_kinetics": Option("neutronics_kinetics", "Neutronics / kinetics", group="Physics"),
    "thermal_hydraulics": Option("thermal_hydraulics", "Thermal-hydraulics", group="Physics"),
    "conjugate_heat_transfer": Option("conjugate_heat_transfer", "Conjugate heat transfer", group="Physics"),
    "depletion_composition": Option("depletion_composition", "Depletion / composition evolution", group="Physics"),
    "salt_thermochemistry": Option("salt_thermochemistry", "Salt thermochemistry", group="Physics"),
    "corrosion_mass_transfer": Option("corrosion_mass_transfer", "Corrosion / mass transfer", group="Physics"),
    "fission_product_transport": Option("fission_product_transport", "Fission-product transport", group="Physics"),
    "tritium_transport": Option("tritium_transport", "Tritium transport", group="Physics"),
    "controls_protection": Option("controls_protection", "Controls / protection", group="Physics"),
    "economics": Option("economics", "Economics / cost proxies", group="Physics"),
}

OPERATING_STATES = {
    "startup": Option("startup", "Startup", group="Operating states"),
    "hot_standby": Option("hot_standby", "Hot standby", group="Operating states"),
    "full_power": Option("full_power", "Full power", group="Operating states"),
    "partial_power": Option("partial_power", "Partial power", group="Operating states"),
    "load_follow": Option("load_follow", "Load-follow", group="Operating states"),
    "shutdown": Option("shutdown", "Shutdown", group="Operating states"),
    "drained_state": Option("drained_state", "Drained configuration", group="Operating states"),
}

ONLINE_OPERATIONS = {
    "online_refueling": Option("online_refueling", "Online refueling", group="Online operations"),
    "salt_cleanup": Option("salt_cleanup", "Salt cleanup", group="Online operations"),
    "off_gas_removal": Option("off_gas_removal", "Off-gas removal", group="Online operations"),
    "chemistry_redox_control": Option("chemistry_redox_control", "Chemistry / redox control", group="Online operations"),
}

METRIC_CATALOG = {
    "peak_fuel_salt_temperature": Option("peak_fuel_salt_temperature", "Peak fuel salt temperature", group="Safety / thermal"),
    "peak_structure_temperature": Option("peak_structure_temperature", "Peak structural temperature", group="Safety / thermal"),
    "peak_moderator_temperature": Option("peak_moderator_temperature", "Peak moderator / graphite temperature", group="Safety / thermal"),
    "primary_pressure": Option("primary_pressure", "Primary system pressure", group="Safety / thermal"),
    "margin_to_boiling": Option("margin_to_boiling", "Margin to boiling", group="Safety / thermal"),
    "margin_to_freezing": Option("margin_to_freezing", "Margin to freezing / plugging", group="Safety / thermal"),
    "passive_heat_removal_performance": Option(
        "passive_heat_removal_performance", "Passive heat removal performance", group="Safety / thermal"
    ),
    "drain_tank_coolability": Option("drain_tank_coolability", "Drain tank coolability", group="Safety / thermal"),
    "drain_tank_subcriticality": Option("drain_tank_subcriticality", "Drain tank subcriticality", group="Safety / thermal"),
    "temperature_feedback": Option("temperature_feedback", "Total temperature coefficient / feedback", group="Neutronic / kinetic"),
    "fuel_density_feedback": Option("fuel_density_feedback", "Fuel salt density feedback", group="Neutronic / kinetic"),
    "moderator_feedback": Option("moderator_feedback", "Moderator temperature feedback", group="Neutronic / kinetic"),
    "shutdown_margin": Option("shutdown_margin", "Shutdown margin", group="Neutronic / kinetic"),
    "control_worth": Option("control_worth", "Control element worth", group="Neutronic / kinetic"),
    "reactivity_insertion_tolerance": Option(
        "reactivity_insertion_tolerance", "Reactivity insertion tolerance", group="Neutronic / kinetic"
    ),
    "beta_eff_or_precursor_metric": Option(
        "beta_eff_or_precursor_metric", "Effective delayed neutron fraction / precursor metric", group="Neutronic / kinetic"
    ),
    "burnup": Option("burnup", "Burnup", group="Fuel cycle / composition"),
    "conversion_ratio": Option("conversion_ratio", "Conversion ratio", group="Fuel cycle / composition"),
    "actinide_destruction": Option("actinide_destruction", "Actinide destruction", group="Fuel cycle / composition"),
    "inventory_evolution": Option("inventory_evolution", "Inventory evolution by region", group="Fuel cycle / composition"),
    "online_feed_bleed_demand": Option("online_feed_bleed_demand", "Online feed / bleed demand", group="Fuel cycle / composition"),
    "offgas_holdup": Option("offgas_holdup", "Off-gas holdup time", group="Source term / radionuclides"),
    "source_term_release_fraction": Option(
        "source_term_release_fraction", "Source-term release fraction", group="Source term / radionuclides"
    ),
    "noble_gas_inventory": Option(
        "noble_gas_inventory", "Noble gas / volatile radionuclide inventories", group="Source term / radionuclides"
    ),
    "key_isotope_distribution": Option(
        "key_isotope_distribution", "Key isotope distribution by region", group="Source term / radionuclides"
    ),
    "tritium_generation": Option("tritium_generation", "Tritium production rate", group="Tritium"),
    "tritium_inventory": Option("tritium_inventory", "Tritium inventory by region", group="Tritium"),
    "permeation_flux": Option("permeation_flux", "Permeation flux", group="Tritium"),
    "thermal_efficiency": Option("thermal_efficiency", "Thermal efficiency", group="Performance / operability"),
    "outlet_temperature": Option("outlet_temperature", "Outlet temperature", group="Performance / operability"),
    "ramp_rate": Option("ramp_rate", "Ramp rate", group="Performance / operability"),
    "turndown_range": Option("turndown_range", "Turndown range", group="Performance / operability"),
    "transient_stability": Option("transient_stability", "Dynamic stability in load-follow mode", group="Performance / operability"),
    "capital_cost_proxy": Option("capital_cost_proxy", "Capital cost proxy", group="Economic / sustainability"),
    "fuel_cycle_cost_proxy": Option("fuel_cycle_cost_proxy", "Fuel cycle cost proxy", group="Economic / sustainability"),
    "waste_metric": Option("waste_metric", "Waste generated per energy output", group="Economic / sustainability"),
    "proliferation_proxy": Option("proliferation_proxy", "Proliferation resistance proxy", group="Economic / sustainability"),
}

PHENOMENON_CATALOG = {
    "fuel_feedback": Option("fuel_feedback", "Fuel salt neutronics and temperature feedback", group="Reactivity control"),
    "precursor_transport": Option("precursor_transport", "Delayed neutron precursor advection and decay", group="Reactivity control"),
    "low_prandtl_forced_convection": Option("low_prandtl_forced_convection", "Low-Prandtl forced convection", group="Heat removal"),
    "natural_circulation": Option("natural_circulation", "Transition to natural circulation", group="Heat removal"),
    "thermal_stratification": Option("thermal_stratification", "Thermal stratification", group="Heat removal"),
    "freeze_plug_melting": Option("freeze_plug_melting", "Freeze-plug melting dynamics", group="Salt-specific behavior"),
    "drain_down": Option("drain_down", "Drain-down transient behavior", group="Salt-specific behavior"),
    "salt_freezing_and_plugging": Option(
        "salt_freezing_and_plugging", "Salt freezing / plugging / restart", group="Salt-specific behavior"
    ),
    "salt_water_interaction": Option("salt_water_interaction", "Salt-water / steam interaction", group="Chemical interactions"),
    "air_moisture_ingress": Option("air_moisture_ingress", "Air / moisture ingress", group="Chemical interactions"),
    "fission_product_chemistry": Option(
        "fission_product_chemistry", "Fission-product chemistry / volatilization / plate-out", group="Radionuclides"
    ),
    "corrosion_and_redox": Option("corrosion_and_redox", "Corrosion, redox control, and mass transfer", group="Materials"),
    "spill_spread_solidification": Option(
        "spill_spread_solidification", "Salt spill / spread / solidification behavior", group="Containment"
    ),
    "functional_containment": Option("functional_containment", "Functional containment performance", group="Containment"),
    "long_term_drain_tank_cooling": Option("long_term_drain_tank_cooling", "Long-term cooling of drained salt", group="Containment"),
}

EVENT_CATEGORIES = {
    "normal_operation": Option("normal_operation", "Normal operation", group="Event classes"),
    "aoo": Option("aoo", "Anticipated operational occurrences (AOOs)", group="Event classes"),
    "dbe": Option("dbe", "Design-basis events (DBEs)", group="Event classes"),
    "bdbe": Option("bdbe", "Beyond-design-basis events (BDBEs / DECs)", group="Event classes"),
}

SCENARIO_FAMILIES = {
    "reactivity_events": Option("reactivity_events", "Reactivity events", group="Scenario families"),
    "thermal_hydraulic_events": Option("thermal_hydraulic_events", "Thermal-hydraulic events", group="Scenario families"),
    "salt_specific_events": Option("salt_specific_events", "Salt-specific events", group="Scenario families"),
    "chemical_interaction_events": Option("chemical_interaction_events", "Chemical interaction events", group="Scenario families"),
    "offgas_radiological_events": Option("offgas_radiological_events", "Off-gas / radionuclide events", group="Scenario families"),
    "controls_failures": Option("controls_failures", "Controls / protection failures", group="Scenario families"),
    "external_hazards": Option("external_hazards", "External hazards", group="Scenario families"),
}

VALIDATION_DATA_TYPES = {
    "historical_msr": Option("historical_msr", "Historical MSR data", group="Validation basis"),
    "separate_effects": Option("separate_effects", "Separate-effects tests", group="Validation basis"),
    "integral_loop": Option("integral_loop", "Integral loop / system tests", group="Validation basis"),
    "user_supplied": Option("user_supplied", "User-supplied validation basis", group="Validation basis"),
}

ACCEPTANCE_BOOLEAN_FIELDS = {
    "require_safe_stable_end_state": "Require safe, stable end state",
    "require_subcriticality_in_drained_state": "Require subcriticality in drained state",
    "require_long_term_coolability": "Require long-term coolability",
    "require_functional_containment": "Require functional containment / confinement",
}

NUMERIC_ACCEPTANCE_FIELDS = {
    "max_fuel_salt_temperature_c": "Max fuel salt temperature [degC]",
    "max_structure_temperature_c": "Max structure temperature [degC]",
    "max_moderator_temperature_c": "Max moderator / graphite temperature [degC]",
    "max_primary_pressure_bar": "Max primary pressure [bar]",
    "min_shutdown_margin_pcm": "Min shutdown margin [pcm]",
    "max_release_fraction": "Max release fraction [0-1]",
    "max_tritium_release_rate": "Max tritium release rate [user units]",
    "max_offsite_dose_msv": "Max offsite dose [mSv]",
}


def option_map(options: Iterable[Option]) -> dict[str, Option]:
    return {item.key: item for item in options}


def option_keys(options: Iterable[Option]) -> set[str]:
    return {item.key for item in options}


SINGLE_SELECT_OPTION_MAPS = {
    "decision_context": option_map(DECISION_CONTEXTS),
    "lifecycle_phase": option_map(LIFECYCLE_PHASES),
    "analysis_posture": option_map(ANALYSIS_POSTURES),
    "comparison_mode": option_map(COMPARISON_MODES),
    "time_horizon": option_map(TIME_HORIZONS),
    "fuel_form": option_map(FUEL_FORMS),
    "salt_family": option_map(SALT_FAMILIES),
    "salt_system": option_map(SALT_SYSTEMS),
    "lithium_basis": option_map(LITHIUM_BASES),
    "chlorine_basis": option_map(CHLORINE_BASES),
    "neutron_spectrum": option_map(NEUTRON_SPECTRA),
    "moderator": option_map(MODERATORS),
    "primary_configuration": option_map(PRIMARY_CONFIGURATIONS),
    "drain_system": option_map(DRAIN_SYSTEMS),
    "online_processing": option_map(ONLINE_PROCESSING_MODES),
    "intermediate_loop": option_map(INTERMEDIATE_LOOP_OPTIONS),
    "power_conversion": option_map(POWER_CONVERSION_OPTIONS),
    "power_class": option_map(POWER_CLASSES),
    "configuration_basis": option_map(CONFIGURATION_BASES),
    "configuration_maturity": option_map(CONFIGURATION_MATURITY_OPTIONS),
    "availability_status": option_map(AVAILABILITY_STATUSES),
    "basis_status": option_map(BASIS_STATUSES),
    "spatial_fidelity": option_map(SPATIAL_FIDELITY_OPTIONS),
    "coupling_level": option_map(COUPLING_LEVEL_OPTIONS),
    "temporal_fidelity": option_map(TEMPORAL_FIDELITY_OPTIONS),
    "power_range_mode": option_map(POWER_RANGE_MODES),
    "load_follow_mode": option_map(LOAD_FOLLOW_MODES),
    "heat_sink_basis": option_map(HEAT_SINK_BASES),
    "natural_circulation_credit": option_map(NATURAL_CIRCULATION_CREDIT_OPTIONS),
    "pirt_profile": option_map(PIRT_PROFILES),
    "acceptance_profile": option_map(ACCEPTANCE_PROFILES),
    "controls_representation": option_map(CONTROLS_REPRESENTATION_OPTIONS),
    "protection_representation": option_map(PROTECTION_REPRESENTATION_OPTIONS),
    "operator_actions": option_map(OPERATOR_ACTION_OPTIONS),
    "interlocks_and_bypasses": option_map(INTERLOCK_OPTIONS),
    "analysis_basis": option_map(ANALYSIS_BASES),
    "uncertainty_mode": option_map(UNCERTAINTY_MODES),
    "validation_basis": option_map(VALIDATION_BASES),
    "configuration_control_state": option_map(CONFIGURATION_CONTROL_STATES),
    "output_package": option_map(OUTPUT_PACKAGES),
    "output_detail": option_map(OUTPUT_DETAILS),
    "metric_role": option_map(METRIC_ROLES),
    "metric_priority": option_map(METRIC_PRIORITIES),
    "acceptance_type": option_map(ACCEPTANCE_TYPES),
}

MULTI_SELECT_CATALOGS = {
    "primary_objectives": PRIMARY_OBJECTIVES,
    "modeled_domains": MODELED_DOMAINS,
    "physics_modules": PHYSICS_MODULES,
    "operating_states": OPERATING_STATES,
    "online_operations": ONLINE_OPERATIONS,
    "selected_metrics": METRIC_CATALOG,
    "high_importance_phenomena": PHENOMENON_CATALOG,
    "event_categories": EVENT_CATEGORIES,
    "scenario_families": SCENARIO_FAMILIES,
    "validation_data_types": VALIDATION_DATA_TYPES,
}


def grouped_catalog(catalog: dict[str, Option]) -> dict[str, list[Option]]:
    grouped: dict[str, list[Option]] = {}
    for item in catalog.values():
        grouped.setdefault(item.group or "Other", []).append(item)
    return grouped
