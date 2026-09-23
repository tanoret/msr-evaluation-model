from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


RuntimeMode = Literal["exploratory", "engineering", "review", "custom"]
ThermalScenario = Literal[
    "steady_state",
    "startup_heatup",
    "planned_load_follow",
    "single_pump_coastdown",
    "loss_of_forced_circulation",
    "loss_of_heat_sink",
    "heat_exchanger_tube_leak",
    "freeze_plug_drain_down",
    "line_plugging",
    "restart_after_freeze",
    "station_blackout",
    "seismic_loss_of_power",
]
MechanicalMode = Literal["off", "screening", "detailed_screening"]
PhaseChangeMode = Literal["disabled", "enthalpy", "enthalpy_with_relocation"]


RUNTIME_PRESETS: dict[str, dict[str, float | str | bool]] = {
    "exploratory": {
        "dt_s": 3.0,
        "end_time_s": 2400.0,
        "output_stride": 1.0,
        "mechanical_mode": "screening",
        "enable_natural_circulation": True,
    },
    "engineering": {
        "dt_s": 1.0,
        "end_time_s": 3600.0,
        "output_stride": 1.0,
        "mechanical_mode": "detailed_screening",
        "enable_natural_circulation": True,
    },
    "review": {
        "dt_s": 0.5,
        "end_time_s": 4800.0,
        "output_stride": 1.0,
        "mechanical_mode": "detailed_screening",
        "enable_natural_circulation": True,
    },
}


class HydraulicConfig(StrictBaseModel):
    enable_natural_circulation: bool = True
    friction_multiplier: float = 1.0
    fouling_fraction: float = 0.05
    roughness_multiplier: float = 1.0
    pump_coastdown_time_s: float = 90.0
    pressure_loss_multiplier: float = 1.0

    @field_validator(
        "friction_multiplier",
        "roughness_multiplier",
        "pump_coastdown_time_s",
        "pressure_loss_multiplier",
    )
    @classmethod
    def _positive(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError("Value must be greater than zero.")
        return value

    @field_validator("fouling_fraction")
    @classmethod
    def _fouling_fraction(cls, value: float) -> float:
        if value < 0.0 or value >= 1.0:
            raise ValueError("fouling_fraction must be in [0, 1).")
        return value


class ThermalConfig(StrictBaseModel):
    scenario: ThermalScenario = "planned_load_follow"
    end_time_s: float = 3600.0
    dt_s: float = 1.0
    event_time_s: float = 300.0
    output_stride: int = 1
    load_follow_target_frac: float = 0.75
    ambient_temp_c: float = 35.0
    ultimate_sink_temp_c: float = 35.0
    startup_heater_power_mw: float = 0.08
    decay_heat_multiplier: float = 1.0
    tube_leak_severity: float = 0.35
    line_plug_severity: float = 0.55

    @field_validator(
        "end_time_s",
        "dt_s",
        "event_time_s",
        "ambient_temp_c",
        "ultimate_sink_temp_c",
        "startup_heater_power_mw",
        "decay_heat_multiplier",
    )
    @classmethod
    def _nonnegative_or_positive(cls, value: float, info) -> float:
        field_name = info.field_name or "value"
        if field_name in {"ambient_temp_c", "ultimate_sink_temp_c"}:
            return value
        if value <= 0.0:
            raise ValueError(f"{field_name} must be greater than zero.")
        return value

    @field_validator("output_stride")
    @classmethod
    def _valid_stride(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("output_stride must be greater than zero.")
        return value

    @field_validator("load_follow_target_frac")
    @classmethod
    def _target_frac(cls, value: float) -> float:
        if value <= 0.0 or value > 1.25:
            raise ValueError("load_follow_target_frac must be in (0, 1.25].")
        return value

    @field_validator("tube_leak_severity", "line_plug_severity")
    @classmethod
    def _fraction(cls, value: float) -> float:
        if value < 0.0 or value > 1.0:
            raise ValueError("Severity values must be in [0, 1].")
        return value

    @model_validator(mode="after")
    def _time_order(self) -> ThermalConfig:
        if self.event_time_s >= self.end_time_s:
            raise ValueError("event_time_s must be less than end_time_s.")
        return self


class MechanicsConfig(StrictBaseModel):
    mode: MechanicalMode = "detailed_screening"
    restraint_factor: float = 0.6
    creep_relaxation_factor: float = 0.35
    fatigue_damage_scale: float = 1.0

    @field_validator("restraint_factor", "creep_relaxation_factor", "fatigue_damage_scale")
    @classmethod
    def _fraction_or_positive(cls, value: float, info) -> float:
        if info.field_name in {"restraint_factor", "creep_relaxation_factor"}:
            if value < 0.0 or value > 1.0:
                raise ValueError(f"{info.field_name} must be in [0, 1].")
            return value
        if value <= 0.0:
            raise ValueError("fatigue_damage_scale must be greater than zero.")
        return value


class PhaseChangeConfig(StrictBaseModel):
    mode: PhaseChangeMode = "enthalpy_with_relocation"
    restart_heater_power_mw: float = 0.12
    line_plug_growth_factor: float = 1.0
    plug_cooling_available: bool = True
    allow_relocation_to_drain_tank: bool = True

    @field_validator("restart_heater_power_mw", "line_plug_growth_factor")
    @classmethod
    def _positive(cls, value: float) -> float:
        if value < 0.0:
            raise ValueError("Value must be non-negative.")
        return value


class ControlsConfig(StrictBaseModel):
    trip_logic_enabled: bool = True
    drain_logic_enabled: bool = True
    operator_actions_enabled: bool = True
    automatic_load_follow_enabled: bool = True


class Step4Config(StrictBaseModel):
    mode: RuntimeMode = "engineering"
    hydraulics: HydraulicConfig = Field(default_factory=HydraulicConfig)
    thermal: ThermalConfig = Field(default_factory=ThermalConfig)
    mechanics: MechanicsConfig = Field(default_factory=MechanicsConfig)
    phase_change: PhaseChangeConfig = Field(default_factory=PhaseChangeConfig)
    controls: ControlsConfig = Field(default_factory=ControlsConfig)


class SaltPropertyState(StrictBaseModel):
    reference_temp_c: float
    density_kg_m3: float
    cp_j_kg_k: float
    viscosity_pa_s: float
    conductivity_w_m_k: float
    prandtl: float
    thermal_expansion_1_k: float


class HydraulicLoopSpec(StrictBaseModel):
    loop_id: str
    label: str
    fluid: str
    length_m: float
    hydraulic_diameter_m: float
    flow_area_m2: float
    elevation_change_m: float
    roughness_mm: float
    nominal_flow_kg_s: float
    nominal_delta_t_c: float
    nominal_pressure_drop_bar: float
    local_loss_coefficient: float = Field(default=2.5, ge=0.0)
    active: bool = True
    has_pump: bool = True


class StructureNodeSpec(StrictBaseModel):
    node_id: str
    label: str
    material: str
    mass_kg: float
    heat_capacity_j_kg_k: float
    conductivity_w_m_k: float
    thickness_m: float
    exchange_area_m2: float
    thermal_expansion_1_k: float
    youngs_modulus_gpa: float
    poisson_ratio: float
    allowable_stress_mpa: float


class HeatTransferSurface(StrictBaseModel):
    """The physical surface a heat-transfer path acts across, and where its area came from.

    This type exists because ``UA`` was previously set to ``0.030 * P_MW``. ``UA`` has units of
    W/K and cannot be proportional to a power: the same reactor rated at twice the power would get
    twice the conductance through an unchanged heat exchanger. Forcing every path to name an area,
    a wall thickness and a wall conductivity means ``UA`` has to be assembled from a series
    resistance network instead of asserted.

    ``area_source`` is mandatory and free-text on purpose. An area taken from a component
    dimension and an area back-calculated from a required duty are both legitimate, but they are
    not the same claim, and a reader has to be able to tell which one they are looking at.
    """

    area_m2: float = Field(gt=0.0)
    area_source: str = Field(min_length=1)
    wall_thickness_m: float = Field(default=0.0, ge=0.0)
    wall_conductivity_w_m_k: float = Field(default=0.0, ge=0.0)
    hot_side_h_w_m2_k: float = Field(default=0.0, ge=0.0)
    cold_side_h_w_m2_k: float = Field(default=0.0, ge=0.0)
    correlation: str = ""

    @property
    def overall_u_w_m2_k(self) -> float:
        """Overall coefficient from the series resistance network, or 0.0 when undetermined."""
        resistance = 0.0
        if self.hot_side_h_w_m2_k > 0.0:
            resistance += 1.0 / self.hot_side_h_w_m2_k
        if self.wall_conductivity_w_m_k > 0.0 and self.wall_thickness_m > 0.0:
            resistance += self.wall_thickness_m / self.wall_conductivity_w_m_k
        if self.cold_side_h_w_m2_k > 0.0:
            resistance += 1.0 / self.cold_side_h_w_m2_k
        return 0.0 if resistance <= 0.0 else 1.0 / resistance


class HeatTransferPath(StrictBaseModel):
    path_id: str
    hot_side: str
    cold_side: str
    ua_mw_per_k: float
    note: str = ""
    surface: HeatTransferSurface | None = None


class Step4DesignBasis(StrictBaseModel):
    schema_version: str = "step4_design_basis_v1"
    generated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    variant_id: str
    salt_name: str
    salt_family: str
    fuel_form: str
    neutron_spectrum: str
    moderator: str
    primary_configuration: str
    power_conversion: str
    intermediate_loop_active: bool
    drain_enabled: bool
    nominal_power_mwth: float
    nominal_core_temp_c: float
    nominal_graphite_temp_c: float
    nominal_vessel_temp_c: float
    nominal_intermediate_temp_c: float
    nominal_bop_temp_c: float
    ultimate_sink_temp_c: float
    primary_inventory_kg: float
    core_heat_capacity_mj_per_c: float
    graphite_heat_capacity_mj_per_c: float
    vessel_heat_capacity_mj_per_c: float
    intermediate_heat_capacity_mj_per_c: float
    bop_heat_capacity_mj_per_c: float
    drain_heat_capacity_mj_per_c: float
    solidus_c: float
    liquidus_c: float
    freeze_plug_hold_temp_c: float
    primary_properties: SaltPropertyState
    secondary_properties: SaltPropertyState
    primary_loop: HydraulicLoopSpec
    intermediate_loop: HydraulicLoopSpec | None = None
    secondary_loop: HydraulicLoopSpec
    structures: list[StructureNodeSpec] = Field(default_factory=list)
    heat_paths: list[HeatTransferPath] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class Step4Summary(StrictBaseModel):
    scenario: str
    peak_core_temp_c: float
    peak_graphite_temp_c: float
    peak_vessel_temp_c: float
    peak_drain_tank_temp_c: float
    min_primary_flow_kg_s: float
    min_secondary_flow_kg_s: float
    max_primary_pressure_drop_bar: float
    max_vessel_stress_mpa: float
    max_hx_stress_mpa: float
    max_graphite_stress_mpa: float
    max_vessel_usage_ratio: float
    max_hx_usage_ratio: float
    max_graphite_usage_ratio: float
    freeze_plug_melt_time_s: float | None = None
    line_reopen_time_s: float | None = None
    drain_initiated: bool = False
    natural_circulation_established: bool = False
    stable_end_state: bool = True
    peak_energy_imbalance_mw: float = 0.0
    notes: list[str] = Field(default_factory=list)


@dataclass(slots=True)
class Step4ExecutionBundle:
    basis: Step4DesignBasis
    config: Step4Config
    thermal_history: pd.DataFrame
    regime_history: pd.DataFrame
    mechanics_history: pd.DataFrame
    energy_history: pd.DataFrame
    event_log: list[dict[str, Any]]
    summary: Step4Summary
    warnings: list[str] = field(default_factory=list)

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "basis": self.basis.model_dump(mode="json"),
            "config": self.config.model_dump(mode="json"),
            "summary": self.summary.model_dump(mode="json"),
            "warnings": list(self.warnings),
            "table_rows": {
                "thermal_history": len(self.thermal_history),
                "regime_history": len(self.regime_history),
                "mechanics_history": len(self.mechanics_history),
                "energy_history": len(self.energy_history),
                "event_log": len(self.event_log),
            },
        }
