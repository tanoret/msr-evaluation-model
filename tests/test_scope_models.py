from __future__ import annotations

import unittest
from copy import deepcopy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_scope_v1 import ScopeV1, build_default_scope, evaluate_scope_rules  # noqa: E402


class ScopeModelTests(unittest.TestCase):
    def test_default_scope_validates(self) -> None:
        scope = ScopeV1.model_validate(build_default_scope())
        findings = evaluate_scope_rules(scope)
        errors = [item for item in findings if item.severity == "error"]
        self.assertEqual(errors, [])

    def test_fluoride_requires_lithium_basis(self) -> None:
        data = build_default_scope()
        data["design_variant"]["isotopic_basis"]["lithium_basis"] = "not_applicable"
        scope = ScopeV1.model_validate(data)
        findings = evaluate_scope_rules(scope)
        error_codes = {item.code for item in findings if item.severity == "error"}
        self.assertIn("fluoride-lithium-basis", error_codes)

    def test_load_follow_requires_controls(self) -> None:
        data = build_default_scope()
        data["operating_basis"]["load_follow_mode"] = "full"
        data["controls_and_actions"]["controls_representation"] = "none"
        scope = ScopeV1.model_validate(data)
        findings = evaluate_scope_rules(scope)
        error_codes = {item.code for item in findings if item.severity == "error"}
        self.assertIn("load-follow-controls-required", error_codes)

    def test_licensing_requires_stronger_evidence(self) -> None:
        data = build_default_scope()
        data["intent"]["decision_context"] = "licensing_basis"
        data["acceptance_criteria"]["profile"] = "screening"
        data["evidence_basis"]["validation_basis"] = "assumed"
        data["evidence_basis"]["configuration_control_state"] = "draft"
        scope = ScopeV1.model_validate(data)
        findings = evaluate_scope_rules(scope)
        error_codes = {item.code for item in findings if item.severity == "error"}
        self.assertTrue({
            "licensing-acceptance-profile",
            "licensing-validation-basis",
            "licensing-config-control",
        }.issubset(error_codes))


if __name__ == "__main__":
    unittest.main()
