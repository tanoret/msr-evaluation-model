from __future__ import annotations

from collections.abc import Callable

from msr_scope_v1 import ScopeV1, evaluate_scope_rules


def test_default_scope_validates(default_scope: ScopeV1) -> None:
    findings = evaluate_scope_rules(default_scope)
    assert [item for item in findings if item.severity == "error"] == []


def test_fluoride_requires_lithium_basis(scope_factory: Callable[..., ScopeV1]) -> None:
    scope = scope_factory(**{"design_variant.isotopic_basis.lithium_basis": "not_applicable"})
    codes = {item.code for item in evaluate_scope_rules(scope) if item.severity == "error"}
    assert "fluoride-lithium-basis" in codes


def test_load_follow_requires_controls(scope_factory: Callable[..., ScopeV1]) -> None:
    scope = scope_factory(
        **{
            "operating_basis.load_follow_mode": "full",
            "controls_and_actions.controls_representation": "none",
        }
    )
    codes = {item.code for item in evaluate_scope_rules(scope) if item.severity == "error"}
    assert "load-follow-controls-required" in codes


def test_licensing_requires_stronger_evidence(scope_factory: Callable[..., ScopeV1]) -> None:
    scope = scope_factory(
        **{
            "intent.decision_context": "licensing_basis",
            "acceptance_criteria.profile": "screening",
            "evidence_basis.validation_basis": "assumed",
            "evidence_basis.configuration_control_state": "draft",
        }
    )
    codes = {item.code for item in evaluate_scope_rules(scope) if item.severity == "error"}
    assert {
        "licensing-acceptance-profile",
        "licensing-validation-basis",
        "licensing-config-control",
    }.issubset(codes)
