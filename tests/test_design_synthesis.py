from __future__ import annotations

from collections.abc import Callable

from msr_em import synthesize_design
from msr_em.models import PlantDesignPackage
from msr_scope_v1 import ScopeV1


def test_default_scope_generates_expected_msrr_like_baseline(default_package: PlantDesignPackage) -> None:
    component_kinds = {component.kind for component in default_package.components}
    system_ids = {system.system_id for system in default_package.systems}

    assert "reactor" in system_ids
    assert "instrumentation_controls" in system_ids
    assert "shutdown_drain" in system_ids
    assert "drain_tank" in component_kinds
    assert "freeze_plug" in component_kinds
    assert len(default_package.trips) >= 4
    assert "Thermal-spectrum fluoride MSR" in default_package.architecture_summary


def test_static_salt_design_omits_drain_hardware(scope_factory: Callable[..., ScopeV1]) -> None:
    scope = scope_factory(
        **{
            "design_variant.fuel_form": "static_salt_fuel",
            "design_variant.drain_system": "none_applicable",
            "design_variant.online_processing": "none",
        }
    )
    package = synthesize_design(scope)

    component_kinds = {component.kind for component in package.components}
    system_ids = {system.system_id for system in package.systems}

    assert "shutdown_drain" not in system_ids
    assert "drain_tank" not in component_kinds
    assert "freeze_plug" not in component_kinds
    assert "fuel_assembly" in component_kinds
    assert any("No liquid-fuel drain hardware" in note for note in package.design_assumptions)
