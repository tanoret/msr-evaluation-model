from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_scope_v1 import ScopeV1, build_default_scope  # noqa: E402
from msr_em import synthesize_design  # noqa: E402


class DesignSynthesisTests(unittest.TestCase):
    def test_default_scope_generates_expected_msrr_like_baseline(self) -> None:
        scope = ScopeV1.model_validate(build_default_scope())
        package = synthesize_design(scope)

        component_kinds = {component.kind for component in package.components}
        system_ids = {system.system_id for system in package.systems}

        self.assertIn("reactor", system_ids)
        self.assertIn("instrumentation_controls", system_ids)
        self.assertIn("shutdown_drain", system_ids)
        self.assertIn("drain_tank", component_kinds)
        self.assertIn("freeze_plug", component_kinds)
        self.assertGreaterEqual(len(package.trips), 4)
        self.assertIn("Thermal-spectrum fluoride MSR", package.architecture_summary)

    def test_static_salt_design_omits_drain_hardware(self) -> None:
        payload = build_default_scope()
        payload["design_variant"]["fuel_form"] = "static_salt_fuel"
        payload["design_variant"]["drain_system"] = "none_applicable"
        payload["design_variant"]["online_processing"] = "none"
        scope = ScopeV1.model_validate(payload)
        package = synthesize_design(scope)

        component_kinds = {component.kind for component in package.components}
        system_ids = {system.system_id for system in package.systems}

        self.assertNotIn("shutdown_drain", system_ids)
        self.assertNotIn("drain_tank", component_kinds)
        self.assertNotIn("freeze_plug", component_kinds)
        self.assertIn("fuel_assembly", component_kinds)
        self.assertTrue(any("No liquid-fuel drain hardware" in note for note in package.design_assumptions))


if __name__ == "__main__":
    unittest.main()
