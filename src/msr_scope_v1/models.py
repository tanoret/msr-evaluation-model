from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .catalogs import (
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
    FUEL_FORMS,
    HEAT_SINK_BASES,
    INTERLOCK_OPTIONS,
    INTERMEDIATE_LOOP_OPTIONS,
    LIFECYCLE_PHASES,
    LITHIUM_BASES,
    LOAD_FOLLOW_MODES,
    METRIC_PRIORITIES,
    METRIC_ROLES,
    MODERATORS,
    MULTI_SELECT_CATALOGS,
    NATURAL_CIRCULATION_CREDIT_OPTIONS,
    NEUTRON_SPECTRA,
    ONLINE_PROCESSING_MODES,
    OPERATOR_ACTION_OPTIONS,
    OUTPUT_DETAILS,
    OUTPUT_PACKAGES,
    POWER_CLASSES,
    POWER_CONVERSION_OPTIONS,
    POWER_RANGE_MODES,
    PRIMARY_CONFIGURATIONS,
    PROTECTION_REPRESENTATION_OPTIONS,
    PIRT_PROFILES,
    SALT_FAMILIES,
    SALT_SYSTEMS,
    SINGLE_SELECT_OPTION_MAPS,
    SPATIAL_FIDELITY_OPTIONS,
    TEMPORAL_FIDELITY_OPTIONS,
    TIME_HORIZONS,
    UNCERTAINTY_MODES,
    VALIDATION_BASES,
)


def _allowed_keys(options: list) -> set[str]:
    return {item.key for item in options}


def _validate_choice(value: str, allowed: set[str], field_name: str) -> str:
    if value not in allowed:
        raise ValueError(f"{field_name} must be one of: {sorted(allowed)}")
    return value


def _dedupe_ordered(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _validate_list(values: list[str], allowed: set[str], field_name: str) -> list[str]:
    deduped = _dedupe_ordered(values)
    unknown = [item for item in deduped if item not in allowed]
    if unknown:
        raise ValueError(f"{field_name} contains unsupported values: {unknown}")
    return deduped


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IntentConfig(StrictBaseModel):
    decision_context: str
    lifecycle_phase: str
    analysis_posture: str
    primary_objectives: list[str] = Field(default_factory=list)
    comparison_mode: str
    time_horizon: str

    @field_validator("decision_context")
    @classmethod
    def validate_decision_context(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(DECISION_CONTEXTS), "decision_context")

    @field_validator("lifecycle_phase")
    @classmethod
    def validate_lifecycle_phase(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(LIFECYCLE_PHASES), "lifecycle_phase")

    @field_validator("analysis_posture")
    @classmethod
    def validate_analysis_posture(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(ANALYSIS_POSTURES), "analysis_posture")

    @field_validator("comparison_mode")
    @classmethod
    def validate_comparison_mode(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(COMPARISON_MODES), "comparison_mode")

    @field_validator("time_horizon")
    @classmethod
    def validate_time_horizon(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(TIME_HORIZONS), "time_horizon")

    @field_validator("primary_objectives")
    @classmethod
    def validate_primary_objectives(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["primary_objectives"].keys()), "primary_objectives")


class IsotopicBasisConfig(StrictBaseModel):
    lithium_basis: str
    chlorine_basis: str

    @field_validator("lithium_basis")
    @classmethod
    def validate_lithium_basis(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(LITHIUM_BASES), "lithium_basis")

    @field_validator("chlorine_basis")
    @classmethod
    def validate_chlorine_basis(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(CHLORINE_BASES), "chlorine_basis")


class DesignVariantConfig(StrictBaseModel):
    fuel_form: str
    salt_family: str
    salt_system: str
    isotopic_basis: IsotopicBasisConfig
    neutron_spectrum: str
    moderator: str
    primary_configuration: str
    drain_system: str
    online_processing: str
    intermediate_loop: str
    power_conversion: str
    power_class: str
    target_power_mwth: float | None = None

    @field_validator("fuel_form")
    @classmethod
    def validate_fuel_form(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(FUEL_FORMS), "fuel_form")

    @field_validator("salt_family")
    @classmethod
    def validate_salt_family(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(SALT_FAMILIES), "salt_family")

    @field_validator("salt_system")
    @classmethod
    def validate_salt_system(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(SALT_SYSTEMS), "salt_system")

    @field_validator("neutron_spectrum")
    @classmethod
    def validate_neutron_spectrum(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(NEUTRON_SPECTRA), "neutron_spectrum")

    @field_validator("moderator")
    @classmethod
    def validate_moderator(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(MODERATORS), "moderator")

    @field_validator("primary_configuration")
    @classmethod
    def validate_primary_configuration(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(PRIMARY_CONFIGURATIONS), "primary_configuration")

    @field_validator("drain_system")
    @classmethod
    def validate_drain_system(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(DRAIN_SYSTEMS), "drain_system")

    @field_validator("online_processing")
    @classmethod
    def validate_online_processing(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(ONLINE_PROCESSING_MODES), "online_processing")

    @field_validator("intermediate_loop")
    @classmethod
    def validate_intermediate_loop(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(INTERMEDIATE_LOOP_OPTIONS), "intermediate_loop")

    @field_validator("power_conversion")
    @classmethod
    def validate_power_conversion(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(POWER_CONVERSION_OPTIONS), "power_conversion")

    @field_validator("power_class")
    @classmethod
    def validate_power_class(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(POWER_CLASSES), "power_class")

    @field_validator("target_power_mwth")
    @classmethod
    def validate_target_power(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("target_power_mwth must be greater than zero.")
        return value


class PlantBasisConfig(StrictBaseModel):
    configuration_basis: str
    configuration_maturity: str
    pid_status: str
    control_logic_status: str
    protection_logic_status: str
    setpoints_status: str
    materials_basis_status: str
    instrumentation_basis_status: str

    @field_validator("configuration_basis")
    @classmethod
    def validate_configuration_basis(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(CONFIGURATION_BASES), "configuration_basis")

    @field_validator("configuration_maturity")
    @classmethod
    def validate_configuration_maturity(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(CONFIGURATION_MATURITY_OPTIONS), "configuration_maturity")

    @field_validator("pid_status", "control_logic_status", "protection_logic_status", "setpoints_status")
    @classmethod
    def validate_availability_status(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(AVAILABILITY_STATUSES), "availability_status")

    @field_validator("materials_basis_status", "instrumentation_basis_status")
    @classmethod
    def validate_basis_status(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(BASIS_STATUSES), "basis_status")


class ModelBoundaryConfig(StrictBaseModel):
    modeled_domains: list[str] = Field(default_factory=list)
    physics_modules: list[str] = Field(default_factory=list)
    spatial_fidelity: str
    coupling_level: str
    temporal_fidelity: str

    @field_validator("modeled_domains")
    @classmethod
    def validate_modeled_domains(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["modeled_domains"].keys()), "modeled_domains")

    @field_validator("physics_modules")
    @classmethod
    def validate_physics_modules(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["physics_modules"].keys()), "physics_modules")

    @field_validator("spatial_fidelity")
    @classmethod
    def validate_spatial_fidelity(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(SPATIAL_FIDELITY_OPTIONS), "spatial_fidelity")

    @field_validator("coupling_level")
    @classmethod
    def validate_coupling_level(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(COUPLING_LEVEL_OPTIONS), "coupling_level")

    @field_validator("temporal_fidelity")
    @classmethod
    def validate_temporal_fidelity(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(TEMPORAL_FIDELITY_OPTIONS), "temporal_fidelity")


class OperatingBasisConfig(StrictBaseModel):
    operating_states: list[str] = Field(default_factory=list)
    power_range_mode: str
    load_follow_mode: str
    online_operations: list[str] = Field(default_factory=list)
    heat_sink_basis: str
    natural_circulation_credit: str

    @field_validator("operating_states")
    @classmethod
    def validate_operating_states(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["operating_states"].keys()), "operating_states")

    @field_validator("online_operations")
    @classmethod
    def validate_online_operations(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["online_operations"].keys()), "online_operations")

    @field_validator("power_range_mode")
    @classmethod
    def validate_power_range_mode(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(POWER_RANGE_MODES), "power_range_mode")

    @field_validator("load_follow_mode")
    @classmethod
    def validate_load_follow_mode(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(LOAD_FOLLOW_MODES), "load_follow_mode")

    @field_validator("heat_sink_basis")
    @classmethod
    def validate_heat_sink_basis(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(HEAT_SINK_BASES), "heat_sink_basis")

    @field_validator("natural_circulation_credit")
    @classmethod
    def validate_natural_circulation_credit(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(NATURAL_CIRCULATION_CREDIT_OPTIONS), "natural_circulation_credit")


class FiguresOfMeritConfig(StrictBaseModel):
    selected_metrics: list[str] = Field(default_factory=list)
    metric_role: dict[str, str] = Field(default_factory=dict)
    metric_priority: dict[str, str] = Field(default_factory=dict)
    acceptance_type: dict[str, str] = Field(default_factory=dict)

    @field_validator("selected_metrics")
    @classmethod
    def validate_selected_metrics(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["selected_metrics"].keys()), "selected_metrics")

    @field_validator("metric_role")
    @classmethod
    def validate_metric_role(cls, mapping: dict[str, str]) -> dict[str, str]:
        allowed_metric_keys = set(MULTI_SELECT_CATALOGS["selected_metrics"].keys())
        allowed_values = _allowed_keys(METRIC_ROLES)
        for metric_key, role in mapping.items():
            _validate_choice(metric_key, allowed_metric_keys, "metric_role.key")
            _validate_choice(role, allowed_values, "metric_role.value")
        return mapping

    @field_validator("metric_priority")
    @classmethod
    def validate_metric_priority(cls, mapping: dict[str, str]) -> dict[str, str]:
        allowed_metric_keys = set(MULTI_SELECT_CATALOGS["selected_metrics"].keys())
        allowed_values = _allowed_keys(METRIC_PRIORITIES)
        for metric_key, priority in mapping.items():
            _validate_choice(metric_key, allowed_metric_keys, "metric_priority.key")
            _validate_choice(priority, allowed_values, "metric_priority.value")
        return mapping

    @field_validator("acceptance_type")
    @classmethod
    def validate_acceptance_type(cls, mapping: dict[str, str]) -> dict[str, str]:
        allowed_metric_keys = set(MULTI_SELECT_CATALOGS["selected_metrics"].keys())
        allowed_values = _allowed_keys(ACCEPTANCE_TYPES)
        for metric_key, acceptance_type in mapping.items():
            _validate_choice(metric_key, allowed_metric_keys, "acceptance_type.key")
            _validate_choice(acceptance_type, allowed_values, "acceptance_type.value")
        return mapping

    @model_validator(mode="after")
    def fill_metric_defaults(self) -> "FiguresOfMeritConfig":
        selected = set(self.selected_metrics)
        self.metric_role = {key: value for key, value in self.metric_role.items() if key in selected}
        self.metric_priority = {key: value for key, value in self.metric_priority.items() if key in selected}
        self.acceptance_type = {key: value for key, value in self.acceptance_type.items() if key in selected}
        for metric in self.selected_metrics:
            self.metric_role.setdefault(metric, "report_only")
            self.metric_priority.setdefault(metric, "medium")
            self.acceptance_type.setdefault(metric, "informational")
        return self


class SafetyBasisConfig(StrictBaseModel):
    pirt_profile: str
    high_importance_phenomena: list[str] = Field(default_factory=list)
    event_categories: list[str] = Field(default_factory=list)
    scenario_families: list[str] = Field(default_factory=list)

    @field_validator("pirt_profile")
    @classmethod
    def validate_pirt_profile(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(PIRT_PROFILES), "pirt_profile")

    @field_validator("high_importance_phenomena")
    @classmethod
    def validate_phenomena(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["high_importance_phenomena"].keys()), "high_importance_phenomena")

    @field_validator("event_categories")
    @classmethod
    def validate_event_categories(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["event_categories"].keys()), "event_categories")

    @field_validator("scenario_families")
    @classmethod
    def validate_scenario_families(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["scenario_families"].keys()), "scenario_families")


class AcceptanceCriteriaConfig(StrictBaseModel):
    profile: str
    require_safe_stable_end_state: bool = True
    require_subcriticality_in_drained_state: bool = False
    require_long_term_coolability: bool = False
    require_functional_containment: bool = False
    max_fuel_salt_temperature_c: float | None = None
    max_structure_temperature_c: float | None = None
    max_moderator_temperature_c: float | None = None
    max_primary_pressure_bar: float | None = None
    min_shutdown_margin_pcm: float | None = None
    max_release_fraction: float | None = None
    max_tritium_release_rate: float | None = None
    max_offsite_dose_msv: float | None = None
    notes: str = ""

    @field_validator("profile")
    @classmethod
    def validate_profile(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(ACCEPTANCE_PROFILES), "profile")

    @field_validator(
        "max_fuel_salt_temperature_c",
        "max_structure_temperature_c",
        "max_moderator_temperature_c",
        "max_primary_pressure_bar",
        "min_shutdown_margin_pcm",
        "max_release_fraction",
        "max_tritium_release_rate",
        "max_offsite_dose_msv",
    )
    @classmethod
    def validate_non_negative_limits(cls, value: float | None, info: Any) -> float | None:
        if value is not None and value < 0:
            raise ValueError(f"{info.field_name} must be non-negative.")
        return value

    @field_validator("max_release_fraction")
    @classmethod
    def validate_release_fraction(cls, value: float | None) -> float | None:
        if value is not None and value > 1:
            raise ValueError("max_release_fraction must be between 0 and 1.")
        return value


class ControlsAndActionsConfig(StrictBaseModel):
    controls_representation: str
    protection_representation: str
    operator_actions: str
    interlocks_and_bypasses: str

    @field_validator("controls_representation")
    @classmethod
    def validate_controls_representation(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(CONTROLS_REPRESENTATION_OPTIONS), "controls_representation")

    @field_validator("protection_representation")
    @classmethod
    def validate_protection_representation(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(PROTECTION_REPRESENTATION_OPTIONS), "protection_representation")

    @field_validator("operator_actions")
    @classmethod
    def validate_operator_actions(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(OPERATOR_ACTION_OPTIONS), "operator_actions")

    @field_validator("interlocks_and_bypasses")
    @classmethod
    def validate_interlocks_and_bypasses(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(INTERLOCK_OPTIONS), "interlocks_and_bypasses")


class EvidenceBasisConfig(StrictBaseModel):
    analysis_basis: str
    uncertainty_mode: str
    validation_basis: str
    validation_data_types: list[str] = Field(default_factory=list)
    configuration_control_state: str

    @field_validator("analysis_basis")
    @classmethod
    def validate_analysis_basis(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(ANALYSIS_BASES), "analysis_basis")

    @field_validator("uncertainty_mode")
    @classmethod
    def validate_uncertainty_mode(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(UNCERTAINTY_MODES), "uncertainty_mode")

    @field_validator("validation_basis")
    @classmethod
    def validate_validation_basis(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(VALIDATION_BASES), "validation_basis")

    @field_validator("configuration_control_state")
    @classmethod
    def validate_configuration_control_state(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(CONFIGURATION_CONTROL_STATES), "configuration_control_state")

    @field_validator("validation_data_types")
    @classmethod
    def validate_validation_data_types(cls, values: list[str]) -> list[str]:
        return _validate_list(values, set(MULTI_SELECT_CATALOGS["validation_data_types"].keys()), "validation_data_types")


class OutputsGovernanceConfig(StrictBaseModel):
    output_package: str
    output_detail: str
    save_assumptions: bool = True
    save_model_version: bool = True
    save_database_versions: bool = True
    save_event_library_version: bool = True
    save_acceptance_profile_version: bool = True

    @field_validator("output_package")
    @classmethod
    def validate_output_package(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(OUTPUT_PACKAGES), "output_package")

    @field_validator("output_detail")
    @classmethod
    def validate_output_detail(cls, value: str) -> str:
        return _validate_choice(value, _allowed_keys(OUTPUT_DETAILS), "output_detail")


class ScopeV1(StrictBaseModel):
    schema_version: str = "scope_v1"
    intent: IntentConfig
    design_variant: DesignVariantConfig
    plant_basis: PlantBasisConfig
    model_boundary: ModelBoundaryConfig
    operating_basis: OperatingBasisConfig
    figures_of_merit: FiguresOfMeritConfig
    safety_basis: SafetyBasisConfig
    acceptance_criteria: AcceptanceCriteriaConfig
    controls_and_actions: ControlsAndActionsConfig
    evidence_basis: EvidenceBasisConfig
    outputs_and_governance: OutputsGovernanceConfig

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        if value != "scope_v1":
            raise ValueError("schema_version must be 'scope_v1'.")
        return value

    @model_validator(mode="after")
    def normalize_acceptance_flags(self) -> "ScopeV1":
        if self.design_variant.drain_system != "none_applicable":
            self.acceptance_criteria.require_subcriticality_in_drained_state = True
        if "bdbe" in self.safety_basis.event_categories:
            self.acceptance_criteria.require_long_term_coolability = True
        return self

    def active_metrics(self) -> list[str]:
        return self.figures_of_merit.selected_metrics

    def to_clean_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_none=True)


__all__ = [
    "ScopeV1",
    "IntentConfig",
    "DesignVariantConfig",
    "PlantBasisConfig",
    "ModelBoundaryConfig",
    "OperatingBasisConfig",
    "FiguresOfMeritConfig",
    "SafetyBasisConfig",
    "AcceptanceCriteriaConfig",
    "ControlsAndActionsConfig",
    "EvidenceBasisConfig",
    "OutputsGovernanceConfig",
]
