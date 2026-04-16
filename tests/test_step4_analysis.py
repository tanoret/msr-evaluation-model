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
from msr_em import (  # noqa: E402
    Step4Config,
    build_step4_default_config,
    build_step4_export_bundle,
    run_step4_analysis,
    synthesize_design,
)


class Step4AnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = ScopeV1.model_validate(build_default_scope())
        self.package = synthesize_design(self.scope)

    def test_default_step4_runs(self) -> None:
        cfg = build_step4_default_config(self.scope)
        bundle = run_step4_analysis(self.scope, self.package, cfg)
        self.assertGreater(bundle.summary.peak_core_temp_c, 0.0)
        self.assertGreater(len(bundle.thermal_history), 10)
        self.assertIn("primary_flow_kg_s", bundle.thermal_history.columns)
        self.assertIn("primary_re", bundle.regime_history.columns)
        self.assertIn("vessel_stress_mpa", bundle.mechanics_history.columns)
        self.assertIn("q_core_gen_mw", bundle.energy_history.columns)

    def test_loss_of_forced_circulation_trips_and_establishes_natural_circulation(self) -> None:
        cfg = build_step4_default_config(self.scope)
        cfg = Step4Config.model_validate(
            {
                **cfg.model_dump(mode="json"),
                "thermal": {
                    **cfg.thermal.model_dump(mode="json"),
                    "scenario": "loss_of_forced_circulation",
                    "end_time_s": 1800.0,
                    "event_time_s": 100.0,
                },
            }
        )
        bundle = run_step4_analysis(self.scope, self.package, cfg)
        self.assertTrue(bundle.summary.natural_circulation_established or bundle.summary.drain_initiated)
        self.assertLess(bundle.summary.min_primary_flow_kg_s, self.package.simulation_defaults.nominal_primary_flow_kg_s)
        export_bytes = build_step4_export_bundle(self.scope, self.package, bundle)
        with ZipFile(io.BytesIO(export_bytes), "r") as zf:
            names = set(zf.namelist())
        expected = {
            "step4/metadata.json",
            "tables/thermal_history.csv",
            "tables/regime_history.csv",
            "tables/mechanics_history.csv",
            "tables/energy_history.csv",
        }
        self.assertTrue(expected.issubset(names))

    def test_freeze_plug_drain_down_opens_drain_for_circulating_fuel(self) -> None:
        cfg = build_step4_default_config(self.scope)
        cfg = Step4Config.model_validate(
            {
                **cfg.model_dump(mode="json"),
                "thermal": {
                    **cfg.thermal.model_dump(mode="json"),
                    "scenario": "freeze_plug_drain_down",
                    "end_time_s": 3200.0,
                    "event_time_s": 50.0,
                },
            }
        )
        bundle = run_step4_analysis(self.scope, self.package, cfg)
        self.assertTrue(bundle.summary.drain_initiated)
        self.assertIsNotNone(bundle.summary.freeze_plug_melt_time_s)

    def test_static_salt_configuration_runs_without_drain_logic(self) -> None:
        payload = build_default_scope()
        payload["design_variant"]["fuel_form"] = "static_salt_fuel"
        payload["design_variant"]["drain_system"] = "none_applicable"
        payload["design_variant"]["online_processing"] = "none"
        payload["design_variant"]["primary_configuration"] = "pool_integral"
        payload["safety_basis"]["high_importance_phenomena"] = [
            item for item in payload["safety_basis"]["high_importance_phenomena"] if item not in {"freeze_plug_melting", "drain_down"}
        ]
        scope = ScopeV1.model_validate(payload)
        package = synthesize_design(scope)
        cfg = build_step4_default_config(scope)
        bundle = run_step4_analysis(scope, package, cfg)
        self.assertFalse(bundle.basis.drain_enabled)
        self.assertFalse(bundle.summary.drain_initiated)
        self.assertGreater(bundle.summary.peak_core_temp_c, 0.0)


if __name__ == "__main__":
    unittest.main()
