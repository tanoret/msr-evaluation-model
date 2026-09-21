from __future__ import annotations

import io
from zipfile import ZipFile

from msr_em import SimulationCaseConfig, build_export_bundle, simulate_case
from msr_em.models import PlantDesignPackage
from msr_scope_v1 import ScopeV1


def test_load_follow_case_runs_without_trip(default_package: PlantDesignPackage) -> None:
    frame, summary, events = simulate_case(
        default_package,
        SimulationCaseConfig(scenario="load_follow_step", duration_s=1200, dt_s=2.0, demand_final_frac=0.75),
    )
    assert not summary.trip_latched
    assert not summary.drain_opened
    assert len(frame) > 100
    assert len(events) >= 1


def test_manual_trip_opens_drain_for_default_scope(default_package: PlantDesignPackage) -> None:
    _, summary, events = simulate_case(
        default_package,
        SimulationCaseConfig(scenario="manual_trip", duration_s=1200, dt_s=2.0, manual_trip_time_s=100.0),
    )
    assert summary.trip_latched
    assert summary.drain_opened
    assert any(event["event"] == "Protective drain path opened" for event in events)


def test_export_bundle_contains_expected_artifacts(default_scope: ScopeV1, default_package: PlantDesignPackage) -> None:
    bundle = build_export_bundle(default_scope, default_package)
    assert len(bundle) > 1000
    with ZipFile(io.BytesIO(bundle), "r") as zf:
        names = set(zf.namelist())
    expected = {
        "scope/msr_scope_v1.json",
        "scope/msr_scope_v1.yaml",
        "design/plant_design.json",
        "design/plant_design.yaml",
        "design/plant_design.md",
        "design/pfd.svg",
        "design/pid.svg",
        "tables/components.csv",
        "tables/control_loops.csv",
        "tables/trips.csv",
    }
    assert expected.issubset(names)
