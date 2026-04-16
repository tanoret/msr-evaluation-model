from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_scope_v1 import ScopeV1, build_default_scope  # noqa: E402
from msr_em import SimulationCaseConfig, build_export_bundle, simulate_case, synthesize_design  # noqa: E402


class SimulationAndExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = ScopeV1.model_validate(build_default_scope())
        self.package = synthesize_design(self.scope)

    def test_load_follow_case_runs_without_trip(self) -> None:
        frame, summary, events = simulate_case(
            self.package,
            SimulationCaseConfig(scenario="load_follow_step", duration_s=1200, dt_s=2.0, demand_final_frac=0.75),
        )
        self.assertFalse(summary.trip_latched)
        self.assertFalse(summary.drain_opened)
        self.assertGreater(len(frame), 100)
        self.assertGreaterEqual(len(events), 1)

    def test_manual_trip_opens_drain_for_default_scope(self) -> None:
        _, summary, events = simulate_case(
            self.package,
            SimulationCaseConfig(scenario="manual_trip", duration_s=1200, dt_s=2.0, manual_trip_time_s=100.0),
        )
        self.assertTrue(summary.trip_latched)
        self.assertTrue(summary.drain_opened)
        self.assertTrue(any(event["event"] == "Protective drain path opened" for event in events))

    def test_export_bundle_contains_expected_artifacts(self) -> None:
        bundle = build_export_bundle(self.scope, self.package)
        self.assertGreater(len(bundle), 1000)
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
        self.assertTrue(expected.issubset(names))


if __name__ == "__main__":
    unittest.main()
