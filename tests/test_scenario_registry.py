"""One scenario library, and it must not be able to drift again.

Before P6 there were three: ``simulation.SCENARIO_DESCRIPTIONS`` (7 ids),
``step3_engine.SCENARIO_LIBRARY`` (16) and ``step4_engine.SCENARIO_LIBRARY`` (12). They disagreed on
the family of ``planned_load_follow`` and ``heat_exchanger_tube_leak`` and on the category of
``station_blackout``, which changed *which scenarios an engine offered* depending on which engine
asked. These tests pin that the engines now read one source and that the source cannot express the
kinds of claim the rest of this repo was making.
"""

from __future__ import annotations

import pytest

from msr_em import simulation, step3_engine, step4_engine
from msr_em.models import SimulationCaseConfig
from msr_em.scenarios import CATEGORIES, ENGINES, FAMILIES, REGISTRY, ScenarioRegistry, ScenarioSpec
from msr_em.scenarios.registry import UnknownScenarioError
from msr_scope_v1 import ScopeV1


def _spec(**overrides: object) -> ScenarioSpec:
    payload: dict[str, object] = {
        "scenario_id": "example_case",
        "label": "Example case",
        "description": "A scenario used only to exercise the validation rules.",
        "category": "aoo",
        "families": ("thermal_hydraulic_events",),
        "engines": frozenset({"thermal_hydraulics"}),
    }
    payload.update(overrides)
    return ScenarioSpec(**payload)  # type: ignore[arg-type]


class TestVocabulary:
    """The registry's vocabulary is the Step 1 catalog's, not a parallel copy of it."""

    def test_categories_are_exactly_the_scope_event_categories(self) -> None:
        from msr_scope_v1.catalogs import EVENT_CATEGORIES

        assert frozenset(EVENT_CATEGORIES) == CATEGORIES

    def test_families_are_exactly_the_scope_scenario_families(self) -> None:
        from msr_scope_v1.catalogs import SCENARIO_FAMILIES

        assert frozenset(SCENARIO_FAMILIES) == FAMILIES

    def test_every_spec_uses_only_catalog_values(self) -> None:
        for spec in REGISTRY:
            assert spec.category in CATEGORIES
            assert set(spec.families) <= FAMILIES
            assert spec.engines <= ENGINES

    def test_external_is_not_a_category(self) -> None:
        """``"external"`` was a sentinel in ``category``; it is now a separate flag."""
        assert "external" not in CATEGORIES
        assert [spec.scenario_id for spec in REGISTRY if spec.externally_initiated] == [
            "station_blackout",
            "seismic_loss_of_power",
        ]


class TestSpecValidation:
    def test_an_unknown_family_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown scenario families"):
            _spec(families=("not_a_family",))

    def test_an_unknown_category_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="category"):
            _spec(category="external")

    def test_an_unknown_engine_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown engines"):
            _spec(engines=frozenset({"openmc"}))

    def test_a_non_snake_case_id_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="snake_case"):
            _spec(scenario_id="Example Case")

    def test_at_least_one_family_is_required(self) -> None:
        with pytest.raises(ValueError, match="at least one scenario family"):
            _spec(families=())

    def test_a_repeated_family_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="repeats"):
            _spec(families=("thermal_hydraulic_events", "thermal_hydraulic_events"))

    def test_a_frequency_without_a_source_is_rejected(self) -> None:
        """The ``1.1e5/sqrt(N)`` pattern cannot be reproduced for event frequencies."""
        with pytest.raises(ValueError, match="frequency_source"):
            _spec(frequency_per_year=1.0e-4)

    def test_a_frequency_with_a_source_is_accepted(self) -> None:
        spec = _spec(frequency_per_year=1.0e-4, frequency_sigma=3.0e-5, frequency_source="Example PRA, table 4")
        assert spec.frequency_per_year == pytest.approx(1.0e-4)

    def test_no_shipped_spec_asserts_a_frequency(self) -> None:
        """Populating these is a cited-data task. An uncited frequency is worse than none."""
        assert [spec.scenario_id for spec in REGISTRY if spec.frequency_per_year is not None] == []

    def test_specs_are_frozen(self) -> None:
        with pytest.raises((AttributeError, TypeError)):
            _spec().category = "dbe"  # type: ignore[misc]


class TestRegistry:
    def test_ids_are_unique(self) -> None:
        ids = REGISTRY.ids()
        assert len(ids) == len(set(ids)) == len(REGISTRY)

    def test_duplicate_ids_are_rejected_at_construction(self) -> None:
        with pytest.raises(ValueError, match="duplicate scenario id"):
            ScenarioRegistry([_spec(), _spec()])

    def test_an_unknown_id_suggests_near_matches(self) -> None:
        with pytest.raises(UnknownScenarioError, match="loss_of_heat_sink"):
            REGISTRY.get("loss_of_heat")

    def test_lookup_helpers_agree_with_get(self) -> None:
        spec = REGISTRY.get("station_blackout")
        assert REGISTRY.label("station_blackout") == spec.label
        assert REGISTRY.description("station_blackout") == spec.description

    def test_ids_are_ordered_by_event_class(self) -> None:
        """Registration order is meaningful, so a generated list needs no sorting."""
        order = ["normal_operation", "aoo", "dbe", "bdbe"]
        ranks = [order.index(spec.category) for spec in REGISTRY]
        assert ranks == sorted(ranks)

    def test_an_unknown_engine_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown engine"):
            REGISTRY.for_engine("openmc")

    def test_every_scenario_is_reachable_from_some_engine(self) -> None:
        reachable = {spec.scenario_id for engine in sorted(ENGINES) for spec in REGISTRY.for_engine(engine)}
        assert reachable == set(REGISTRY.ids())

    def test_externally_initiated_scenarios_ignore_scope_selections(self) -> None:
        spec = REGISTRY.get("seismic_loss_of_power")
        assert spec.is_applicable(categories=[], families=[])

    def test_a_normal_scenario_needs_both_a_category_and_a_family_match(self) -> None:
        spec = REGISTRY.get("large_reactivity_insertion")
        assert spec.is_applicable(["dbe"], ["reactivity_events"])
        assert not spec.is_applicable(["aoo"], ["reactivity_events"])
        assert not spec.is_applicable(["dbe"], ["salt_specific_events"])


class TestEnginesReadTheRegistry:
    """The three literals are gone; what the engines expose is a projection of the registry."""

    def test_engine_libraries_are_registry_projections(self) -> None:
        assert REGISTRY.legacy_library("neutronics") == step3_engine.SCENARIO_LIBRARY
        assert REGISTRY.legacy_library("thermal_hydraulics") == step4_engine.SCENARIO_LIBRARY
        assert REGISTRY.legacy_descriptions("thermal_hydraulics") == step4_engine.SCENARIO_DESCRIPTIONS
        assert REGISTRY.legacy_descriptions("supervisory") == simulation.SCENARIO_DESCRIPTIONS

    def test_the_engine_scenario_counts_are_unchanged(self) -> None:
        """P6 unified the libraries without dropping or inventing a scenario."""
        assert len(REGISTRY.ids_for_engine("supervisory")) == 7
        assert len(REGISTRY.ids_for_engine("neutronics")) == 16
        assert len(REGISTRY.ids_for_engine("thermal_hydraulics")) == 12

    @pytest.mark.parametrize(
        "scenario_id",
        [
            "load_follow_step",
            "primary_pump_coastdown",
            "loss_of_heat_sink",
            "reactivity_insertion",
            "manual_trip",
            "drain_down_demo",
            "offgas_failure",
        ],
    )
    def test_every_scenario_the_simulation_literal_accepted_is_still_accepted(self, scenario_id: str) -> None:
        """``SimulationCaseConfig.scenario`` was a ``Literal`` of exactly these seven."""
        assert SimulationCaseConfig(scenario=scenario_id).scenario == scenario_id

    def test_an_unregistered_scenario_is_rejected_with_a_suggestion(self) -> None:
        with pytest.raises(ValueError, match="unknown scenario id"):
            SimulationCaseConfig(scenario="load_follow_ramp")

    def test_every_engine_scenario_has_a_non_empty_description(self) -> None:
        for engine, describe in (
            ("neutronics", step3_engine.scenario_description),
            ("thermal_hydraulics", step4_engine.scenario_description),
            ("supervisory", simulation.scenario_description),
        ):
            for scenario_id in REGISTRY.ids_for_engine(engine):
                assert describe(scenario_id), f"{engine}/{scenario_id} has no description"

    def test_applicable_scenarios_are_a_subset_of_the_engine_list(self, default_scope: ScopeV1) -> None:
        assert set(step3_engine.applicable_scenarios(default_scope)) <= set(REGISTRY.ids_for_engine("neutronics"))
        assert set(step4_engine.applicable_step4_scenarios(default_scope)) <= set(REGISTRY.ids_for_engine("thermal_hydraulics"))

    def test_drain_down_is_withdrawn_when_there_is_nothing_to_drain(self, default_scope: ScopeV1) -> None:
        static = default_scope.model_copy(
            update={"design_variant": default_scope.design_variant.model_copy(update={"drain_system": "none_applicable"})}
        )
        assert "freeze_plug_drain_down" not in step4_engine.applicable_step4_scenarios(static)
