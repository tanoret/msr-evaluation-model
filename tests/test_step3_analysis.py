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
    Step3Config,
    build_step3_default_config,
    build_step3_export_bundle,
    run_step3_analysis,
    synthesize_design,
)


class Step3AnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = ScopeV1.model_validate(build_default_scope())
        self.package = synthesize_design(self.scope)

    def test_default_planned_load_follow_runs(self) -> None:
        config = build_step3_default_config(self.scope)
        self.assertEqual(config.transient.scenario, "planned_load_follow")
        bundle = run_step3_analysis(self.scope, self.package, config)
        self.assertGreater(bundle.state_point.keff, 0.95)
        self.assertGreater(bundle.state_point.beta_eff, 0.0)
        self.assertFalse(bundle.transient_summary.trip_latched)
        self.assertIn("precursor_core", bundle.precursor_history.columns)
        compile(bundle.openmc_script, "<openmc_script>", "exec")

    def test_station_blackout_trips_and_exports(self) -> None:
        config = build_step3_default_config(self.scope)
        config = Step3Config.model_validate(
            {
                **config.model_dump(mode="json"),
                "transient": {
                    **config.transient.model_dump(mode="json"),
                    "scenario": "station_blackout",
                    "end_time_s": 1200.0,
                    "event_time_s": 100.0,
                },
            }
        )
        bundle = run_step3_analysis(self.scope, self.package, config)
        self.assertTrue(bundle.transient_summary.trip_latched)
        self.assertTrue(bundle.transient_summary.drain_opened)
        export_bytes = build_step3_export_bundle(self.scope, self.package, bundle)
        self.assertGreater(len(export_bytes), 5000)
        with ZipFile(io.BytesIO(export_bytes), "r") as zf:
            names = set(zf.namelist())
        expected = {
            "step3/metadata.json",
            "step3/openmc_model.py",
            "step3/openmc_manifest.json",
            "tables/transient_history.csv",
            "tables/chemistry_history.csv",
            "arrays/radial_flux_map.npy",
        }
        self.assertTrue(expected.issubset(names))

    def test_static_salt_configuration_runs_without_flowing_fuel_requirement(self) -> None:
        payload = build_default_scope()
        payload["design_variant"]["fuel_form"] = "static_salt_fuel"
        payload["design_variant"]["drain_system"] = "none_applicable"
        payload["design_variant"]["online_processing"] = "none"
        phenomena = payload["safety_basis"]["high_importance_phenomena"]
        payload["safety_basis"]["high_importance_phenomena"] = [item for item in phenomena if item != "precursor_transport"]
        scope = ScopeV1.model_validate(payload)
        package = synthesize_design(scope)
        config = build_step3_default_config(scope)
        bundle = run_step3_analysis(scope, package, config)
        self.assertEqual(bundle.basis.fuel_form, "static_salt_fuel")
        self.assertGreater(bundle.state_point.beta_eff, 0.0)
        region_ids = {region.region_id for region in bundle.basis.regions}
        self.assertNotIn("drain_tank", region_ids)


if __name__ == "__main__":
    unittest.main()
