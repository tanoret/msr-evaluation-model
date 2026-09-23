from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


RuntimeMode = Literal["exploratory", "engineering", "review", "custom"]
OpenMCEngine = Literal["surrogate", "openmc_if_available", "openmc_required"]
TallyResolution = Literal["low", "medium", "high"]
CheckpointPolicy = Literal["off", "optional", "on"]
PrecipitationModel = Literal["none", "solubility", "gibbs_pseudo_equilibrium"]
OffgasModel = Literal["disabled", "simple", "dynamic"]
TransientScenario = Literal[
    "startup_sequence",
    "shutdown_sequence",
    "planned_load_follow",
    "minor_reactivity_insertion",
    "single_pump_coastdown",
    "offgas_upset",
    "large_reactivity_insertion",
    "loss_of_forced_circulation",
    "loss_of_heat_sink",
    "heat_exchanger_tube_leak",
    "freeze_plug_drain_down",
    "line_plugging",
    "gas_injection",
    "air_or_moisture_ingress",
    "station_blackout",
    "seismic_loss_of_power",
]

RUNTIME_PRESETS: dict[str, dict[str, int | str]] = {
    "exploratory": {
        "particles_per_batch": 50_000,
        "inactive_batches": 20,
        "active_batches": 80,
        "checkpoint_resolve": "off",
    },
    "engineering": {
        "particles_per_batch": 250_000,
        "inactive_batches": 40,
        "active_batches": 150,
        "checkpoint_resolve": "optional",
    },
    "review": {
        "particles_per_batch": 1_000_000,
        "inactive_batches": 100,
        "active_batches": 300,
        "checkpoint_resolve": "on",
    },
}


class MonteCarloConfig(StrictBaseModel):
    engine: OpenMCEngine = "openmc_if_available"
    particles_per_batch: int = 250_000
    inactive_batches: int = 40
    active_batches: int = 150
    seed: int = 12345
    tally_resolution: TallyResolution = "medium"
    checkpoint_resolve: CheckpointPolicy = "optional"
    relative_error_target: float | None = None
    max_queued_jobs: int = 2

    @field_validator("particles_per_batch", "inactive_batches", "active_batches", "seed", "max_queued_jobs")
    @classmethod
    def _positive_int(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Value must be greater than zero.")
        return value

    @field_validator("relative_error_target")
    @classmethod
    def _valid_rel_err(cls, value: float | None) -> float | None:
        if value is None:
            return value
        if value <= 0.0 or value >= 1.0:
            raise ValueError("relative_error_target must be between 0 and 1.")
        return value


class DepletionConfig(StrictBaseModel):
    enabled: bool = True
    steps: int = 12
    step_days: float = 30.0
    power_fraction: float = 1.0
    include_online_processing: bool = True

    @field_validator("steps")
    @classmethod
    def _positive_steps(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("steps must be greater than zero.")
        return value

    @field_validator("step_days", "power_fraction")
    @classmethod
    def _positive_float(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError("Value must be greater than zero.")
        return value


class KineticsConfig(StrictBaseModel):
    delayed_groups: int = 6
    time_integrator: Literal["backward_euler", "bdf2"] = "bdf2"
    transport_cells_per_region: int = Field(default=2, ge=1, le=16)
    time_step_min_s: float = 0.01
    time_step_max_s: float = 1.0
    branch_refresh_threshold_pcm: float = 250.0

    @field_validator("delayed_groups")
    @classmethod
    def _valid_groups(cls, value: int) -> int:
        if value not in {1, 2, 3, 6}:
            raise ValueError("delayed_groups must be one of {1, 2, 3, 6}.")
        return value

    @field_validator("time_step_min_s", "time_step_max_s", "branch_refresh_threshold_pcm")
    @classmethod
    def _positive(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError("Value must be greater than zero.")
        return value

    @model_validator(mode="after")
    def _check_time_steps(self) -> KineticsConfig:
        if self.time_step_min_s > self.time_step_max_s:
            raise ValueError("time_step_min_s must be <= time_step_max_s.")
        return self


class ControlsConfig(StrictBaseModel):
    reactivity_control_mode: str = "rods_and_feedback"
    trip_logic_enabled: bool = True
    operator_actions_enabled: bool = True


class ChemistryConfig(StrictBaseModel):
    offgas_model: OffgasModel = "dynamic"
    precipitation_model: PrecipitationModel = "solubility"
    redox_basis: str = "configured"
    offgas_stripping_factor: float = 1.0
    holdup_volume_m3: float = 4.0
    cleanup_factor: float = 1.0
    enable_gibbs_backend: bool = False

    @field_validator("offgas_stripping_factor", "holdup_volume_m3", "cleanup_factor")
    @classmethod
    def _nonnegative(cls, value: float) -> float:
        if value < 0.0:
            raise ValueError("Value must be non-negative.")
        return value


class TransientConfig(StrictBaseModel):
    scenario: TransientScenario = "planned_load_follow"
    end_time_s: float = 2000.0
    event_time_s: float = 300.0
    minimum_output_dt_s: float = 1.0
    load_follow_target_frac: float = 0.8
    reactivity_step_pcm: float = 400.0
    operator_action_time_s: float = 900.0
    line_blockage_fraction: float = 0.4
    air_ingress_rate_frac_per_s: float = 0.001

    @field_validator("end_time_s", "event_time_s", "minimum_output_dt_s", "operator_action_time_s")
    @classmethod
    def _positive_time(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError("Time values must be greater than zero.")
        return value

    @field_validator("load_follow_target_frac")
    @classmethod
    def _valid_load_frac(cls, value: float) -> float:
        if value <= 0.0 or value > 1.25:
            raise ValueError("load_follow_target_frac must be in (0, 1.25].")
        return value

    @field_validator("line_blockage_fraction", "air_ingress_rate_frac_per_s")
    @classmethod
    def _nonnegative_frac(cls, value: float) -> float:
        if value < 0.0:
            raise ValueError("Value must be non-negative.")
        return value


class Step3Config(StrictBaseModel):
    mode: RuntimeMode = "engineering"
    monte_carlo: MonteCarloConfig = Field(default_factory=MonteCarloConfig)
    depletion: DepletionConfig = Field(default_factory=DepletionConfig)
    kinetics: KineticsConfig = Field(default_factory=KineticsConfig)
    controls: ControlsConfig = Field(default_factory=ControlsConfig)
    chemistry: ChemistryConfig = Field(default_factory=ChemistryConfig)
    transient: TransientConfig = Field(default_factory=TransientConfig)


class RegionSpec(StrictBaseModel):
    region_id: str
    parent_region_id: str | None = None
    label: str
    salt_volume_m3: float
    residence_time_s: float
    importance_weight: float
    offgas_takeoff: bool = False
    precipitation_sink: bool = False
    is_core: bool = False


class FeedbackCoefficients(StrictBaseModel):
    fuel_pcm_per_c: float
    moderator_pcm_per_c: float
    structure_pcm_per_c: float
    density_pcm_per_frac: float
    void_pcm_per_frac: float
    composition_pcm_per_frac: float


class KineticsBasis(StrictBaseModel):
    beta_groups: list[float]
    decay_constants_s: list[float]
    prompt_lifetime_s: float
    static_beta_eff: float
    flowing_beta_eff: float
    mean_generation_time_s: float
    #: How ``flowing_beta_eff`` was obtained. Required rather than optional because the circulating
    #: reduction used to be three bare literals (0.55 / 0.75 / 0.45) with no derivation, and a number
    #: that drives every reactivity trace in the platform has to be able to say where it came from.
    beta_eff_source: str = ""


class Step3DesignBasis(StrictBaseModel):
    schema_version: str = "step3_design_basis_v1"
    generated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    variant_id: str
    salt_name: str
    fuel_form: str
    salt_family: str
    neutron_spectrum: str
    moderator: str
    primary_configuration: str
    drain_enabled: bool
    online_processing: str
    nominal_power_mwth: float
    core_radius_m: float
    core_height_m: float
    density_kg_m3: float
    feedback: FeedbackCoefficients
    kinetics: KineticsBasis
    precursor_cells: list[RegionSpec] = Field(default_factory=list)
    regions: list[RegionSpec]
    notes: list[str] = Field(default_factory=list)


class StatePointSummary(StrictBaseModel):
    engine_used: str
    openmc_available: bool
    openmc_deck_prepared: bool
    #: Whether a transport calculation was actually executed. Every other field below that claims to
    #: be a transport result is conditioned on this being true, which is the point of having it: the
    #: platform prepares an OpenMC deck but does not run it, and the reported ``keff`` used to be
    #: ``1 / (1 - rho)`` with ``rho`` identically zero -- an algebraic identity dressed as a solution.
    transport_solved: bool = False
    #: ``None`` when :attr:`transport_solved` is false. Optional rather than defaulted to 1.0 so that
    #: a consumer has to handle the absent case instead of silently plotting a placeholder.
    keff: float | None = None
    #: ``None`` unless a Monte Carlo solve produced it. A standard deviation is a property of a
    #: sampling process; a deterministic table lookup does not have one, and quoting
    #: ``1.1e5 / sqrt(N)`` for one implied a convergence behaviour that nothing was converging.
    keff_sigma_pcm: float | None = None
    beta_eff: float
    prompt_lifetime_s: float
    shutdown_margin_pcm: float
    temperature_coefficient_pcm_per_c: float
    density_coefficient_pcm_per_frac: float
    control_worth_pcm: float
    mean_flux_n_cm2_s: float
    peak_flux_n_cm2_s: float
    mesh_shape: list[int]
    warnings: list[str] = Field(default_factory=list)


class TransientSummary(StrictBaseModel):
    scenario: str
    peak_power_frac: float
    peak_fuel_temp_c: float
    min_beta_eff: float
    min_shutdown_margin_pcm: float
    trip_latched: bool
    drain_opened: bool
    stable_end_state: bool
    total_offgas_removed_kg: float
    total_precipitated_kg: float
    peak_xenon_poison_frac: float
    notes: list[str] = Field(default_factory=list)


@dataclass(slots=True)
class Step3ExecutionBundle:
    basis: Step3DesignBasis
    config: Step3Config
    state_point: StatePointSummary
    branch_states: pd.DataFrame
    depletion_history: pd.DataFrame
    transient_history: pd.DataFrame
    precursor_history: pd.DataFrame
    chemistry_history: pd.DataFrame
    radial_flux_map: Any
    axial_flux_map: Any
    flux_snapshots: dict[str, Any]
    event_log: list[dict[str, Any]]
    openmc_script: str
    openmc_manifest: dict[str, Any]
    transient_summary: TransientSummary
    warnings: list[str] = field(default_factory=list)

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "basis": self.basis.model_dump(mode="json"),
            "config": self.config.model_dump(mode="json"),
            "state_point": self.state_point.model_dump(mode="json"),
            "transient_summary": self.transient_summary.model_dump(mode="json"),
            "warnings": list(self.warnings),
            "openmc_manifest": dict(self.openmc_manifest),
        }
