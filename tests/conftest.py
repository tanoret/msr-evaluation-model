"""Shared pytest fixtures.

Synthesis is deterministic and pure, so the default scope and its design package are
session-scoped: rebuilding them per test dominated the old unittest ``setUp`` runtime.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from msr_em import synthesize_design
from msr_em.models import PlantDesignPackage
from msr_scope_v1 import ScopeV1, build_default_scope


@pytest.fixture(scope="session")
def default_scope() -> ScopeV1:
    return ScopeV1.model_validate(build_default_scope())


@pytest.fixture(scope="session")
def default_package(default_scope: ScopeV1) -> PlantDesignPackage:
    return synthesize_design(default_scope)


@pytest.fixture
def scope_factory() -> Callable[..., ScopeV1]:
    """Build a ScopeV1 from the default payload with nested overrides applied.

    Overrides are given as dotted paths, e.g.
    ``scope_factory(**{"design_variant.fuel_form": "static_salt_fuel"})``.
    """

    def _build(**overrides: Any) -> ScopeV1:
        payload = build_default_scope()
        for dotted, value in overrides.items():
            node: Any = payload
            *parents, leaf = dotted.split(".")
            for key in parents:
                node = node[key]
            node[leaf] = value
        return ScopeV1.model_validate(payload)

    return _build


@pytest.fixture
def static_salt_scope(scope_factory: Callable[..., ScopeV1]) -> ScopeV1:
    """A non-circulating-fuel variant with no drain hardware."""
    payload = build_default_scope()
    phenomena = [
        item
        for item in payload["safety_basis"]["high_importance_phenomena"]
        if item not in {"precursor_transport", "freeze_plug_melting", "drain_down"}
    ]
    return scope_factory(
        **{
            "design_variant.fuel_form": "static_salt_fuel",
            "design_variant.drain_system": "none_applicable",
            "design_variant.online_processing": "none",
            "safety_basis.high_importance_phenomena": phenomena,
        }
    )
