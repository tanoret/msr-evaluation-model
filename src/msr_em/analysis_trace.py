from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

import pandas as pd


@dataclass
class AnalysisEntry:
    timestamp: str
    step: str
    scenario: str
    variant_id: str
    key_metrics: dict[str, Any]
    config_summary: dict[str, Any] = field(default_factory=dict)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AnalysisTrace:
    def __init__(self, entries: list[AnalysisEntry] | None = None) -> None:
        self.entries: list[AnalysisEntry] = list(entries or [])

    def append(self, entry: AnalysisEntry) -> None:
        self.entries.append(entry)

    def to_json(self) -> str:
        return json.dumps([e.to_dict() for e in self.entries], indent=2)

    @classmethod
    def from_json(cls, data: str) -> AnalysisTrace:
        raw = json.loads(data)
        entries = [AnalysisEntry(**item) for item in raw]
        return cls(entries=entries)

    @classmethod
    def from_dict_list(cls, entries: list[dict[str, Any]]) -> AnalysisTrace:
        return cls(entries=[AnalysisEntry(**e) for e in entries])

    def to_dataframe(self) -> pd.DataFrame:
        if not self.entries:
            return pd.DataFrame()
        rows: list[dict[str, Any]] = []
        for e in self.entries:
            row: dict[str, Any] = {
                "timestamp": e.timestamp,
                "step": e.step,
                "scenario": e.scenario,
                "variant_id": e.variant_id,
                "notes": e.notes,
            }
            row.update(e.key_metrics)
            rows.append(row)
        return pd.DataFrame(rows)

    def __len__(self) -> int:
        return len(self.entries)


def _now_utc() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def record_simulation_entry(
    variant_id: str,
    scenario: str,
    summary: Any,
    config: Any,
    notes: str = "",
) -> AnalysisEntry:
    return AnalysisEntry(
        timestamp=_now_utc(),
        step="simulation_lab",
        scenario=scenario,
        variant_id=variant_id,
        key_metrics={
            "trip_latched": bool(summary.trip_latched),
            "drain_opened": bool(summary.drain_opened),
            "max_fuel_temp_c": round(float(summary.max_fuel_temp_c), 1),
            "max_power_frac": round(float(summary.max_power_frac), 3),
            "min_primary_flow_frac": round(float(summary.min_primary_flow_frac), 3),
            "final_mode": str(summary.final_mode),
        },
        config_summary={
            "duration_s": config.duration_s,
            "dt_s": config.dt_s,
            "event_time_s": config.event_time_s,
        },
        notes=notes,
    )


def record_step3_entry(variant_id: str, bundle: Any) -> AnalysisEntry:
    sp = bundle.state_point
    ts = bundle.transient_summary
    return AnalysisEntry(
        timestamp=_now_utc(),
        step="neutronics_kinetics",
        scenario=ts.scenario,
        variant_id=variant_id,
        key_metrics={
            # None when no transport was solved. The trace is a provenance record, so an absent
            # result has to be recorded as absent rather than backfilled with 1.0.
            "keff": round(float(sp.keff), 5) if sp.keff is not None else None,
            "keff_sigma_pcm": round(float(sp.keff_sigma_pcm), 1) if sp.keff_sigma_pcm is not None else None,
            "transport_solved": bool(sp.transport_solved),
            "beta_eff": round(float(sp.beta_eff), 5),
            "shutdown_margin_pcm": round(float(sp.shutdown_margin_pcm), 1),
            "peak_power_frac": round(float(ts.peak_power_frac), 3),
            "peak_fuel_temp_c": round(float(ts.peak_fuel_temp_c), 1),
            "trip_latched": bool(ts.trip_latched),
        },
        config_summary={
            "mode": str(bundle.config.mode),
            "engine": str(bundle.config.monte_carlo.engine),
        },
    )


def record_step4_entry(variant_id: str, bundle: Any) -> AnalysisEntry:
    s = bundle.summary
    return AnalysisEntry(
        timestamp=_now_utc(),
        step="thermal_hydraulics",
        scenario=str(s.scenario),
        variant_id=variant_id,
        key_metrics={
            "peak_core_temp_c": round(float(s.peak_core_temp_c), 1),
            "min_primary_flow_kg_s": round(float(s.min_primary_flow_kg_s), 2),
            "max_vessel_stress_mpa": round(float(s.max_vessel_stress_mpa), 1),
            "max_vessel_usage_ratio": round(float(s.max_vessel_usage_ratio), 3),
            "drain_initiated": bool(s.drain_initiated),
        },
        config_summary={
            "mode": str(bundle.config.mode),
            "scenario": str(s.scenario),
        },
    )
