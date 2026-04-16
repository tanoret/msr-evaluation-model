from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


BasisStatus = Literal[
    "source_based",
    "generated_estimate",
    "placeholder",
    "to_be_validated",
]


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BasisRecord(StrictBaseModel):
    status: BasisStatus
    source_refs: list[str] = Field(default_factory=list)
    notes: str = ""


class SystemSpec(StrictBaseModel):
    system_id: str
    name: str
    category: str
    description: str
    required: bool = True
    basis: BasisRecord


class ComponentSpec(StrictBaseModel):
    tag: str
    system_id: str
    kind: str
    name: str
    description: str
    zone: str
    fluid: str | None = None
    material: str | None = None
    design_temperature_c: float | None = None
    design_pressure_bar_g: float | None = None
    nominal_flow_kg_s: float | None = None
    fail_safe_position: str | None = None
    basis: BasisRecord


class InterfaceSpec(StrictBaseModel):
    tag: str
    source_tag: str
    target_tag: str
    medium: str
    role: str
    nominal_temperature_c: float | None = None
    nominal_pressure_bar_g: float | None = None
    nominal_flow_kg_s: float | None = None
    radioactivity_class: str = "clean"
    basis: BasisRecord


class InstrumentSpec(StrictBaseModel):
    tag: str
    measured_variable: str
    service: str
    location_tag: str
    measurement_range: str
    uncertainty: str
    safety_significant: bool = False
    basis: BasisRecord


class SetpointSpec(StrictBaseModel):
    name: str
    value: float | None = None
    unit: str | None = None
    status: BasisStatus = "generated_estimate"
    note: str = ""


class ControlLoopSpec(StrictBaseModel):
    tag: str
    name: str
    objective: str
    measured_variable: str
    manipulated_variable: str
    actuator_tag: str | None = None
    mode: str = "automatic"
    control_strategy: str = "PID"
    fail_safe_position: str | None = None
    setpoints: list[SetpointSpec] = Field(default_factory=list)
    basis: BasisRecord


class ActuationSpec(StrictBaseModel):
    sequence: int
    action: str
    target: str
    delay_s: float = 0.0


class TripSpec(StrictBaseModel):
    tag: str
    name: str
    cause_logic: str
    monitored_signals: list[str] = Field(default_factory=list)
    setpoints: list[SetpointSpec] = Field(default_factory=list)
    actuations: list[ActuationSpec] = Field(default_factory=list)
    basis: BasisRecord


class ModeSpec(StrictBaseModel):
    name: str
    objective: str
    active_systems: list[str] = Field(default_factory=list)
    entry_conditions: list[str] = Field(default_factory=list)
    exit_conditions: list[str] = Field(default_factory=list)


class SequenceStep(StrictBaseModel):
    step: int
    action: str
    expected_confirmation: str


class SimulationDefaults(StrictBaseModel):
    nominal_power_mwth: float
    nominal_fuel_temp_c: float
    nominal_secondary_temp_c: float
    minimum_salt_temp_c: float
    trip_high_temp_c: float
    trip_low_primary_flow_frac: float
    trip_high_power_frac: float
    nominal_primary_flow_kg_s: float
    nominal_secondary_flow_kg_s: float
    negative_temp_feedback_pcm_per_c: float
    rod_authority_pcm: float
    fuel_thermal_capacity_mj_per_c: float
    secondary_thermal_capacity_mj_per_c: float
    primary_heat_transfer_mw_per_c: float
    sink_heat_transfer_mw_per_c: float
    sink_reference_temp_c: float
    drain_time_constant_s: float
    passive_trip_delay_s: float
    ambient_temp_c: float


class PlantDesignPackage(StrictBaseModel):
    schema_version: str = "plant_design_v1"
    generated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    variant_id: str
    architecture_summary: str
    scope_summary: dict[str, str]
    systems: list[SystemSpec] = Field(default_factory=list)
    components: list[ComponentSpec] = Field(default_factory=list)
    interfaces: list[InterfaceSpec] = Field(default_factory=list)
    instruments: list[InstrumentSpec] = Field(default_factory=list)
    control_loops: list[ControlLoopSpec] = Field(default_factory=list)
    trips: list[TripSpec] = Field(default_factory=list)
    modes: list[ModeSpec] = Field(default_factory=list)
    startup_sequence: list[SequenceStep] = Field(default_factory=list)
    shutdown_sequence: list[SequenceStep] = Field(default_factory=list)
    design_assumptions: list[str] = Field(default_factory=list)
    control_narrative: str
    pfd_svg: str
    pid_svg: str
    simulation_defaults: SimulationDefaults


class SimulationCaseConfig(StrictBaseModel):
    scenario: Literal[
        "load_follow_step",
        "primary_pump_coastdown",
        "loss_of_heat_sink",
        "reactivity_insertion",
        "manual_trip",
        "drain_down_demo",
        "offgas_failure",
    ] = "load_follow_step"
    duration_s: int = 3600
    dt_s: float = 2.0
    demand_final_frac: float = 0.8
    reactivity_step_pcm: float = 600.0
    manual_trip_time_s: float = 300.0
    event_time_s: float = 300.0


class SimulationSummary(StrictBaseModel):
    scenario: str
    trip_latched: bool
    drain_opened: bool
    max_fuel_temp_c: float
    max_secondary_temp_c: float
    max_power_frac: float
    min_primary_flow_frac: float
    final_mode: str
    notes: list[str] = Field(default_factory=list)
