"""Tests for :mod:`msr_em.hazop`.

The assertions here fall into three groups, and the third is the one that matters most.

*The method is applied correctly.* Guidewords come from IEC 61882 and the applicability map is not a
cartesian product, so ``REVERSE TEMPERATURE`` must be unconstructible rather than merely unused.

*The study is derived, not written.* Nodes must come from :mod:`msr_em.topology` on every run. The
test for this changes the package and asserts the node list changes with it, because a test that only
checks the node list against a hard-coded expectation would pass just as happily against a
hand-maintained one.

*The gaps stay gaps.* Several tests here assert that something is **absent** —
``computed_consequence`` is ``None`` on every row, the LBE classifier classifies nothing, no band has
a dose target. These are the tests most likely to be "fixed" by someone who mistakes the absence for
an oversight, so each one says in its docstring what would have to arrive before the assertion is
allowed to change. If a future change makes one of them fail legitimately, the fix is to add cited
data and update the test deliberately, never to relax the assertion.
"""

from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise
from pathlib import Path

import pytest

from msr_em import synthesize_design
from msr_em.hazop import (
    APPLICABILITY,
    BASES,
    COLUMNS,
    FREQUENCY_BANDS,
    GENERIC_RULES,
    GUIDEWORDS,
    NO_FREQUENCY_REASON,
    PARAMETERS,
    SUBJECT_RULES,
    Deviation,
    FCPoint,
    Guideword,
    HazopNode,
    LbeClass,
    MediumClass,
    NodeOrigin,
    Parameter,
    ParameterBasis,
    Subject,
    applicable_pairs,
    applies,
    band_citations,
    build_hazop_nodes,
    build_study,
    classify,
    classify_deviation,
    classify_medium,
    classify_scenario,
    declared_class,
    deviation_phrase,
    evaluate,
    method_citation,
    node_rows,
    render_matrix,
    run_hazop,
    study_rows,
    subject_for_node,
    summarise_study,
    uncovered_component_tags,
    write_csv,
    write_matrix,
)
from msr_em.hazop.engine import HazopStudy
from msr_em.hazop.guidewords import guidewords_for, parameters_for_guideword
from msr_em.models import PlantDesignPackage
from msr_em.properties.citations import EXTERNAL_KINDS
from msr_em.scenarios import REGISTRY
from msr_em.topology import TopologyBuilder
from msr_scope_v1 import ScopeV1


@pytest.fixture(scope="module")
def study(default_package: PlantDesignPackage, default_scope: ScopeV1) -> HazopStudy:
    """The default-scope study, built once. ``run_hazop`` is pure, so sharing it is safe."""
    return run_hazop(default_package, default_scope)


# --------------------------------------------------------------------------------------------------
# Guidewords and the applicability map
# --------------------------------------------------------------------------------------------------


def test_reverse_does_not_apply_to_temperature() -> None:
    """The headline reason this is a HAZOP and not a cartesian product.

    "Reverse temperature" has no physical referent — temperature is a scalar state with no direction to
    invert — so the pair must be rejected at every level: absent from the map, false from
    :func:`applies`, and a :class:`ValueError` from :func:`deviation_phrase`. The last one is what stops
    a padded worksheet row from being constructible at all.
    """
    assert Guideword.REVERSE not in APPLICABILITY[Parameter.TEMPERATURE]
    assert not applies(Parameter.TEMPERATURE, Guideword.REVERSE)
    assert (Parameter.TEMPERATURE, Guideword.REVERSE) not in set(applicable_pairs())

    with pytest.raises(ValueError, match="no referent"):
        deviation_phrase(Parameter.TEMPERATURE, Guideword.REVERSE)


def test_reverse_applies_only_to_flow_and_pressure() -> None:
    """REVERSE needs a direction, and only two parameters here have one.

    Pressure is included because reverse differential pressure across a two-fluid boundary decides
    which way a tube leak flows, which is a different accident from the forward case.
    """
    assert set(parameters_for_guideword(Guideword.REVERSE)) == {Parameter.FLOW, Parameter.PRESSURE}


def test_applicability_map_is_smaller_than_the_cartesian_product() -> None:
    """If the map ever grows to the full product it has stopped encoding judgement."""
    product = len(Parameter) * len(Guideword)
    assert len(applicable_pairs()) < product
    assert len(applicable_pairs()) == sum(len(words) for words in APPLICABILITY.values())


def test_every_guideword_and_parameter_is_specified_and_reachable() -> None:
    """Guideword coverage is complete: every enum member has a spec and is used by some parameter.

    A guideword present in the enum but absent from the map would be a guideword this study silently
    never asks, which is exactly the failure the applicability table is supposed to make visible.
    """
    assert set(GUIDEWORDS) == set(Guideword)
    assert set(PARAMETERS) == set(Parameter)
    assert set(APPLICABILITY) == set(Parameter)

    for guideword in Guideword:
        assert parameters_for_guideword(guideword), f"{guideword.value} is never applied to any parameter"
    for parameter in Parameter:
        assert guidewords_for(parameter), f"{parameter.value} is never examined by any guideword"


def test_guideword_definitions_cite_iec_61882_as_the_method_source() -> None:
    """The standard is the source of the method, and every guideword definition points at it."""
    citation = method_citation()
    assert citation.kind in EXTERNAL_KINDS
    assert "61882" in citation.identifier

    for spec in GUIDEWORDS.values():
        assert spec.definition.strip()
        assert spec.source is citation


# --------------------------------------------------------------------------------------------------
# Nodes are derived from the topology
# --------------------------------------------------------------------------------------------------


def test_nodes_are_derived_from_the_topology_not_hand_written(default_package: PlantDesignPackage) -> None:
    """Every node must trace to a topology query, and every topology result must produce a node.

    Asserted in both directions on purpose. Checking only that each node has a topology origin would
    pass for a node list that omitted half the loop; checking only the counts would pass for a list
    that invented nodes.
    """
    topology = TopologyBuilder(package=default_package).build()
    flow_order = topology.primary_loop_flow_order()
    crossings = topology.system_boundary_interfaces()
    nodes = build_hazop_nodes(default_package, topology=topology)

    component_nodes = [node for node in nodes if node.origin is NodeOrigin.PRIMARY_LOOP_COMPONENT]
    interface_nodes = [node for node in nodes if node.origin is NodeOrigin.SYSTEM_BOUNDARY_INTERFACE]

    assert [node.node_id for node in component_nodes] == [f"HN-C-{component.tag}" for component in flow_order]
    assert {node.interface_tag for node in interface_nodes} == {crossing.interface.tag for crossing in crossings}
    assert len(nodes) == len(flow_order) + len(crossings)


def test_component_nodes_preserve_primary_loop_flow_order(default_package: PlantDesignPackage) -> None:
    """``flow_position`` must be a 1..n walk, so a reviewer can check the loop was traversed once."""
    nodes = build_hazop_nodes(default_package)
    positions = [node.flow_position for node in nodes if node.origin is NodeOrigin.PRIMARY_LOOP_COMPONENT]
    assert positions == list(range(1, len(positions) + 1))
    assert all(node.flow_position is None for node in nodes if node.origin is NodeOrigin.SYSTEM_BOUNDARY_INTERFACE)


def test_node_list_follows_the_package_rather_than_a_fixed_expectation(
    default_scope: ScopeV1,
    default_package: PlantDesignPackage,
) -> None:
    """Change the plant, and the node list must change with it.

    This is the test that a hand-maintained node list cannot pass. A richer ``detail_level`` synthesises
    many more components and interfaces from the *same* scope, so it must yield strictly more nodes. A
    node list written against the minimal package would return the same 15 nodes here and pass every
    other test in this file.
    """
    detailed_package = synthesize_design(default_scope, detail_level="detailed")

    default_nodes = build_hazop_nodes(default_package)
    detailed_nodes = build_hazop_nodes(detailed_package)

    assert len(detailed_package.components) > len(default_package.components)
    assert len(detailed_nodes) > len(default_nodes)


def test_reactivity_is_asked_only_where_fissile_inventory_goes(
    default_package: PlantDesignPackage,
    static_salt_scope: ScopeV1,
) -> None:
    """REACTIVITY is a question about the fuel, so a static-fuel variant must not be asked it at a pump.

    In a circulating-fuel loop the delayed-neutron precursors travel with the salt, which is what makes
    a flow deviation at the pump a reactivity deviation at the core. Take the circulating fuel away and
    the question becomes noise. Asserting it on both variants is the point: the same code must produce
    different questions.
    """
    circulating_nodes = build_hazop_nodes(default_package)
    assert any(Parameter.REACTIVITY in node.parameters for node in circulating_nodes)
    for node in circulating_nodes:
        assert (Parameter.REACTIVITY in node.parameters) is node.carries_fissile_inventory

    static_nodes = build_hazop_nodes(synthesize_design(static_salt_scope))
    assert static_nodes, "the static-salt variant still has a plant to study"
    assert not any(node.carries_fissile_inventory for node in static_nodes)
    assert not any(Parameter.REACTIVITY in node.parameters for node in static_nodes)


def test_node_rejects_a_missing_design_intent() -> None:
    """Guidewords are applied *to* an intent. Without one there is nothing to deviate from."""
    with pytest.raises(ValueError, match="design_intent"):
        HazopNode(
            node_id="HN-C-X-1",
            label="X-1",
            origin=NodeOrigin.PRIMARY_LOOP_COMPONENT,
            system_id="reactor",
            design_intent="",
            parameters=(Parameter.FLOW,),
            parameter_basis=ParameterBasis.FALLBACK,
            component_tags=("X-1",),
        )


@pytest.mark.parametrize(
    ("medium", "expected"),
    [
        ("flibe", MediumClass.FUEL_OR_COOLANT_SALT),
        ("clean fluoride secondary salt", MediumClass.FUEL_OR_COOLANT_SALT),
        ("cover gas / off-gas", MediumClass.COVER_OR_OFFGAS),
        ("rejected heat", MediumClass.HEAT_OR_SERVICE),
        ("unobtainium slurry", MediumClass.UNKNOWN),
    ],
)
def test_classify_medium_reads_synthesiser_prose(medium: str, expected: MediumClass) -> None:
    """The medium drives the parameter table, and the synthesiser writes it as prose.

    ``"clean fluoride secondary salt"`` is the case that matters: it must classify as salt so the line
    is asked about freezing, even though nothing in the string is the word ``flibe``.
    """
    assert classify_medium(medium) is expected


def test_uncovered_components_are_counted_not_hidden(default_package: PlantDesignPackage) -> None:
    """Node derivation covers the primary loop and the boundaries, so some plant has no node.

    The assertion is that the gap is *reported*, and that the report is exact: every tag it names has no
    node, and every tag it omits has one. A coverage statement that is merely approximately right is
    worse than none, because it gets quoted.
    """
    nodes = build_hazop_nodes(default_package)
    uncovered = uncovered_component_tags(default_package, nodes)
    covered = {tag for node in nodes for tag in node.component_tags}
    all_tags = {component.tag for component in default_package.components}

    assert uncovered, "the default scope really does leave plant unexamined; see nodes.py"
    assert set(uncovered) == all_tags - covered
    assert list(uncovered) == sorted(uncovered)


# --------------------------------------------------------------------------------------------------
# The engine, and the provenance of every row
# --------------------------------------------------------------------------------------------------


def test_every_deviation_carries_a_non_empty_internal_basis(study: HazopStudy) -> None:
    """The provenance rule for this package: every row says which internal table wrote it.

    And the stronger half of the assertion — the basis must be one of the declared internal keys, never
    an external citation key. Attributing a consequence to IEC 61882 would be claiming the standard
    supports an engineering judgement it has never seen.
    """
    assert study.deviations, "the default scope must produce a study"
    for deviation in study.deviations:
        assert deviation.basis, f"{deviation.deviation_id} has no basis"
        assert deviation.basis in BASES
        assert deviation.basis.startswith("engineering_judgement:")
        assert "61882" not in deviation.basis


def test_every_deviation_has_causes_and_consequences_and_a_valid_pair(study: HazopStudy) -> None:
    """A row with no cause or no consequence is padding, and the applicability map must have been used."""
    for deviation in study.deviations:
        assert applies(deviation.parameter, deviation.guideword)
        assert deviation.causes
        assert deviation.consequences
        # The statement is the canonical phrase plus the node it was asked at, so a worksheet row is
        # self-describing when quoted out of the table.
        assert deviation.statement.startswith(deviation_phrase(deviation.parameter, deviation.guideword))
        assert deviation.node_label in deviation.statement


def test_deviation_ids_are_unique_and_address_a_real_node(study: HazopStudy) -> None:
    """The id is a matrix row's primary key, so a duplicate would make the worksheet unciteable."""
    ids = [deviation.deviation_id for deviation in study.deviations]
    assert len(ids) == len(set(ids))
    for deviation in study.deviations:
        assert study.node(deviation.node_id).node_id == deviation.node_id


def test_deviation_rejects_an_inapplicable_guideword_parameter_pair(study: HazopStudy) -> None:
    """The map is enforced at construction, not just at enumeration.

    Without this, a caller assembling deviations by hand could produce the ``REVERSE TEMPERATURE`` row
    that :func:`deviation_phrase` refuses to name.
    """
    node = study.nodes[0]
    with pytest.raises(ValueError):
        Deviation(
            node_id=node.node_id,
            node_label=node.label,
            parameter=Parameter.TEMPERATURE,
            guideword=Guideword.REVERSE,
            statement="reverse temperature",
            causes=("none",),
            consequences=("none",),
            safeguards=(),
            basis=next(iter(BASES)),
            subject=Subject.GENERIC,
        )


def test_severity_is_never_set_because_nothing_computes_one(study: HazopStudy) -> None:
    """A severity ranking with no consequence calculation behind it is a guess that reads like a result.

    This assertion may change only when a deviation is coupled to a consequence calculation *and* the
    ranking is derived from its output. Setting severities from the rule tables would not count.
    """
    assert all(deviation.severity is None for deviation in study.deviations)


def test_computed_consequence_is_absent_on_every_deviation(study: HazopStudy) -> None:
    """Nothing in this package runs a simulation, and the empty column says so.

    ``Deviation.computed_consequence`` is annotated ``None``, not ``float | None``, so this is a type
    error to populate rather than merely an unset field. It may become a real value only when
    ``hazop`` actually calls ``step3_engine`` or ``step4_engine`` and carries that engine's own
    validity caveats with the number.
    """
    assert all(deviation.computed_consequence is None for deviation in study.deviations)
    assert study.coverage().deviations_with_computed_consequence == 0


def test_rule_tables_only_name_registered_scenarios() -> None:
    """A scenario link that does not resolve is a dead cross-reference in a safety document."""
    for rules in (GENERIC_RULES.values(), SUBJECT_RULES.values()):
        for rule in rules:
            if rule.scenario_id is not None:
                assert rule.scenario_id in REGISTRY


def test_generic_rules_cover_every_applicable_pair_exactly() -> None:
    """The generic table is the fallback that guarantees no applicable question goes unanswered."""
    assert set(GENERIC_RULES) == set(applicable_pairs())


def test_subject_rules_override_the_generic_table_where_they_exist(study: HazopStudy) -> None:
    """A subject-specific rule must actually win the lookup, or the specific table is decoration."""
    subject_keys = {(subject, parameter, guideword) for subject, parameter, guideword in SUBJECT_RULES}
    overridden = [
        deviation for deviation in study.deviations if (deviation.subject, deviation.parameter, deviation.guideword) in subject_keys
    ]
    assert overridden, "the default scope must reach at least one subject-specific rule"
    for deviation in overridden:
        rule = SUBJECT_RULES[deviation.subject, deviation.parameter, deviation.guideword]
        assert deviation.causes == rule.causes
        assert deviation.consequences == rule.consequences


def test_scope_gating_withholds_out_of_scope_scenario_links(
    default_package: PlantDesignPackage,
    default_scope: ScopeV1,
    scope_factory: Callable[..., ScopeV1],
) -> None:
    """A scenario the declared scope excludes must not be linked, and the row must say why.

    The default scope selects no ``bdbe`` category, so ``air_or_moisture_ingress`` is out of scope. It
    must be absent from the linked ids, and the deviation that would have linked it must carry a note
    explaining the withholding rather than silently losing the reference.
    """
    narrow_study = run_hazop(default_package, default_scope)
    assert "air_or_moisture_ingress" not in narrow_study.linked_scenario_ids()

    withheld = [
        deviation for deviation in narrow_study.deviations if deviation.scenario_id is None and "air_or_moisture_ingress" in deviation.notes
    ]
    assert withheld, "the withheld link must leave a trace on the row"

    wide_scope = scope_factory(
        **{
            "safety_basis.event_categories": ["normal_operation", "aoo", "dbe", "bdbe"],
            "safety_basis.scenario_families": [
                "reactivity_events",
                "thermal_hydraulic_events",
                "salt_specific_events",
                "chemical_interaction_events",
            ],
        }
    )
    wide_study = run_hazop(synthesize_design(wide_scope), wide_scope)
    assert "air_or_moisture_ingress" in wide_study.linked_scenario_ids()


def test_coverage_reports_the_honest_denominator(study: HazopStudy) -> None:
    """Coverage is deviations over questions the nodes admit, and the nodes agree on the count."""
    coverage = study.coverage()
    assert coverage.question_count == sum(node.question_count() for node in study.nodes)
    assert coverage.deviation_count == len(study.deviations) == len(study)
    assert 0.0 < coverage.question_coverage <= 1.0
    assert coverage.guidewords_complete
    assert not coverage.guidewords_unused
    assert sum(coverage.deviations_per_node.values()) == coverage.deviation_count


def test_coverage_names_rule_tables_that_were_never_reached(study: HazopStudy) -> None:
    """A populated rule table is not evidence that anything was studied.

    Under the default scope no node resolves to the freeze-plug or tank subjects, so those rules never
    fire. The freeze plug is the one that stings: it is the active component in the shutdown path, and
    the drain line is examined as piping. This must be reported, not inferred from its absence.
    """
    coverage = study.coverage()
    assert Subject.FREEZE_PLUG in coverage.subject_rules_unreached
    assert coverage.subjects_examined
    for subject in coverage.subject_rules_unreached:
        assert subject not in coverage.subjects_examined
        assert subject not in {subject_for_node(node) for node in study.nodes}


def test_build_study_handles_a_node_nothing_can_be_asked_about(default_scope: ScopeV1) -> None:
    """A node with no parameters must be reported, not dropped.

    Exercised through :func:`build_study` because no real package currently produces such a node —
    which is precisely why the path needs a test before one does.
    """
    barren = HazopNode(
        node_id="HN-C-EMPTY",
        label="EMPTY — nothing to ask",
        origin=NodeOrigin.PRIMARY_LOOP_COMPONENT,
        system_id="reactor",
        design_intent="A component with no examinable parameters.",
        parameters=(),
        parameter_basis=ParameterBasis.FALLBACK,
        component_tags=("EMPTY",),
    )
    result = build_study([barren], default_scope, variant_id="synthetic")
    coverage = result.coverage()
    assert coverage.node_count == 1
    assert coverage.deviation_count == 0
    assert coverage.question_count == 0
    assert coverage.question_coverage == 0.0
    assert coverage.nodes_without_deviations == ("HN-C-EMPTY",)
    assert coverage.nodes_on_fallback_parameters == ("HN-C-EMPTY",)


# --------------------------------------------------------------------------------------------------
# LBE classification — the part that honestly classifies nothing
# --------------------------------------------------------------------------------------------------


def test_classify_is_unclassified_when_the_frequency_is_none() -> None:
    """The central honesty assertion of :mod:`msr_em.hazop.lbe`.

    NEI 18-04 assigns the LBE class *from* the event-sequence frequency. With no frequency there is no
    band, so the only correct answer is no class plus a reason that names what is missing and how to
    supply it. Returning AOO as a "conservative default" would be inventing a licensing conclusion.
    """
    point = FCPoint(label="unknown-frequency-event")
    result = classify(point)

    assert result.lbe_class is None
    assert not result.is_classified
    assert result.band is None
    assert NO_FREQUENCY_REASON in result.reason
    assert "frequency_per_year" in result.reason
    assert point.missing_axes == ("frequency_per_year", "dose_msv")
    assert not point.is_complete


def test_classify_does_return_a_class_when_a_sourced_frequency_exists() -> None:
    """The classifier is built correctly; it is the data that is absent.

    Worth asserting so that "it classifies nothing" is understood as a data gap and not as an
    unimplemented function. A sourced frequency in each band must land in that band.
    """
    expectations = {
        1e-1: LbeClass.AOO,
        1e-3: LbeClass.DBE,
        1e-5: LbeClass.BDBE,
        1e-9: LbeClass.BPE,
    }
    for frequency, expected in expectations.items():
        point = FCPoint(
            label=f"synthetic-{frequency:g}",
            frequency_per_year=frequency,
            frequency_source="synthetic value invented by this test; not a cited frequency",
        )
        result = classify(point)
        assert result.lbe_class is expected
        assert result.band is not None
        assert result.reason


def test_fcpoint_refuses_a_frequency_with_no_source() -> None:
    """An untraceable number must not be constructible, mirroring ``ScenarioSpec.frequency_per_year``.

    This is the guard that keeps the previous test's synthetic frequencies from leaking into real use
    without an explicit, visible source string.
    """
    with pytest.raises(ValueError, match="frequency_source"):
        FCPoint(label="ungrounded", frequency_per_year=1e-3)


def test_no_registry_scenario_can_be_classified() -> None:
    """Every scenario in the registry has ``frequency_per_year=None``, so nothing classifies.

    Asserted across the whole registry rather than a sample, because the claim in the package docstring
    is about all of them. When a cited frequency is eventually added for one scenario, this test should
    be narrowed deliberately to the ones that still lack data.
    """
    for scenario_id in REGISTRY.ids():
        result = classify_scenario(scenario_id)
        assert result.lbe_class is None, f"{scenario_id} unexpectedly classified"
        assert NO_FREQUENCY_REASON in result.reason
        assert result.scenario_id == scenario_id


def test_declared_class_is_kept_separate_from_a_computed_class() -> None:
    """The registry's category is a declaration made when the scenario was written, not a result.

    The two must be reported side by side and never merged: a declaration with no frequency behind it
    cannot be presented as an F-C classification. ``normal_operation`` must map to ``None`` rather than
    being quietly promoted to AOO.
    """
    result = classify_scenario("loss_of_forced_circulation")
    assert result.declared_class is LbeClass.DBE
    assert result.lbe_class is None
    assert result.agrees_with_declaration is None, "nothing to agree with while the computed side is empty"

    for scenario_id in REGISTRY.ids():
        spec = REGISTRY.get(scenario_id)
        declared = declared_class(spec)
        if spec.category == "normal_operation":
            assert declared is None
        else:
            assert declared is not None and declared.value == spec.category


def test_classify_deviation_distinguishes_no_link_from_no_frequency(study: HazopStudy) -> None:
    """Two different gaps must not read as the same gap.

    A deviation with no scenario is a hole in the rule tables or a scope exclusion; a deviation whose
    scenario has no frequency is a hole in the cited data. Both yield no class, and the reasons differ.
    """
    linked = next(deviation for deviation in study.deviations if deviation.scenario_id is not None)
    unlinked = next(deviation for deviation in study.deviations if deviation.scenario_id is None)

    linked_result = classify_deviation(linked)
    unlinked_result = classify_deviation(unlinked)

    assert linked_result.lbe_class is None
    assert unlinked_result.lbe_class is None
    assert linked_result.reason != unlinked_result.reason
    assert "not linked to a registry scenario" in unlinked_result.reason
    assert linked_result.declared_class is not None
    assert unlinked_result.declared_class is None


def test_no_frequency_band_carries_a_dose_target_so_evaluate_never_passes_anything() -> None:
    """No F-C curve anchor has been transcribed here, so there is nothing to compare a dose against.

    :func:`evaluate` must therefore return ``None`` — not ``True``. Returning ``True`` would turn "not
    evaluated" into "acceptable", which is the single most dangerous thing this module could do. This
    assertion may change only when NEI 18-04's published anchor points are transcribed with a citation.
    """
    assert all(band.dose_target_msv is None for band in FREQUENCY_BANDS)

    point = FCPoint(
        label="complete-but-unevaluable",
        frequency_per_year=1e-3,
        frequency_source="synthetic value invented by this test",
        dose_msv=1.0,
        dose_source="synthetic value invented by this test",
    )
    assert point.is_complete
    verdict, reason = evaluate(point)
    assert verdict is None
    assert "dose_target_msv" in reason


def test_frequency_bands_are_contiguous_and_cited() -> None:
    """The bands must tile the positive axis without a gap, and name their source.

    A gap between bands would make some frequencies unclassifiable for a structural reason rather than a
    data reason, which would be indistinguishable in the output from the honest gap this module reports.
    """
    for band in FREQUENCY_BANDS:
        assert band.citation_keys
        assert band.description.strip()

    assert FREQUENCY_BANDS[0].upper_per_year is None, "the top band must be open above"
    assert FREQUENCY_BANDS[-1].lower_per_year is None, "the bottom band must be open below"
    for upper, lower in pairwise(FREQUENCY_BANDS):
        assert upper.lower_per_year == lower.upper_per_year, f"gap between {upper.lbe_class} and {lower.lbe_class}"

    citations = band_citations()
    assert citations
    assert all(citation.kind in EXTERNAL_KINDS for citation in citations)


def test_summary_reports_the_data_gap_rather_than_a_classified_fraction(study: HazopStudy) -> None:
    """The summary's headline must be the gap, because the gap is the whole result."""
    summary = summarise_study(study)
    assert summary.total == len(study.deviations)
    assert summary.classified == 0
    assert summary.unclassified == summary.total
    assert summary.classified_fraction == 0.0
    assert not summary.by_class, "no computed classes exist"
    assert summary.by_declared_class, "declared classes do exist and must be shown as declarations"
    assert summary.data_gap


# --------------------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------------------


def test_study_rows_expose_every_column_with_nulls_not_blanks(study: HazopStudy) -> None:
    """Rows are DataFrame-ready, and an absent value is ``None`` so it groups as null, not as data."""
    rows = study_rows(study)
    assert len(rows) == len(study.deviations)
    for row in rows:
        assert set(row) == set(COLUMNS)
        assert row["computed_consequence"] is None
        assert row["severity"] is None
        assert row["lbe_class"] is None
        assert row["basis"]
        assert row["lbe_reason"]


def test_node_rows_are_inspectable_evidence_on_their_own(study: HazopStudy) -> None:
    """ "What did you study" must be answerable without reading the deviations."""
    rows = node_rows(study.nodes)
    assert len(rows) == len(study.nodes)
    for row in rows:
        assert row["node_id"]
        assert row["design_intent"]
        assert row["parameter_basis"]


def test_matrix_renders_with_the_caveats_before_the_conclusions(study: HazopStudy) -> None:
    """The markdown must render, and must lead with provenance and gaps rather than the worksheet.

    Asserting the *order* matters: a reader who stops after the first screen should have read the
    caveats. A matrix that renders the worksheet first would be technically complete and practically
    misleading.
    """
    text = render_matrix(study)

    assert text.startswith(f"# HAZOP — {study.variant_id}")
    assert "GENERATED" in text
    for heading in ("## Method and provenance", "## Study nodes", "## Coverage", "## Worksheet"):
        assert heading in text
    assert text.index("## Method and provenance") < text.index("## Coverage") < text.index("## Worksheet")

    assert NO_FREQUENCY_REASON in text
    assert "method only" in text
    assert "not full coverage" in text
    for basis in BASES:
        assert basis in text

    first_node = study.nodes[0]
    assert first_node.node_id in text
    assert text.endswith("\n")


def test_matrix_renders_the_empty_columns_instead_of_dropping_them(study: HazopStudy) -> None:
    """An omitted column reads as "not relevant"; an empty labelled column reads as "not done".

    The second is the truth, so the Computed and LBE columns must be present and visibly empty.
    """
    text = render_matrix(study)
    assert "| Computed |" in text
    assert "| LBE |" in text
    assert "The **Computed** column is empty on every row" in text


def test_write_csv_and_write_matrix_round_trip_to_disk(study: HazopStudy, tmp_path: Path) -> None:
    """Both writers must create parents and return the path they wrote."""
    csv_path = write_csv(tmp_path / "nested" / "hazop.csv", study)
    md_path = write_matrix(tmp_path / "nested" / "hazop.md", study)

    assert csv_path.is_file()
    assert md_path.is_file()

    header, *body = csv_path.read_text(encoding="utf-8").splitlines()
    assert header.split(",")[:3] == list(COLUMNS[:3])
    assert len(body) >= len(study.deviations)
    assert md_path.read_text(encoding="utf-8") == render_matrix(study)


def test_run_hazop_is_deterministic_apart_from_its_timestamp(
    default_package: PlantDesignPackage,
    default_scope: ScopeV1,
) -> None:
    """Two runs of the same package must diff cleanly, or the matrix is useless under review."""
    first = run_hazop(default_package, default_scope)
    second = run_hazop(default_package, default_scope)

    assert first.deviations == second.deviations
    assert [node.node_id for node in first.nodes] == [node.node_id for node in second.nodes]
    assert study_rows(first) == study_rows(second)


def test_backbone_interfaces_do_not_inherit_a_process_fluid_across_a_system_boundary(
    default_package: PlantDesignPackage,
) -> None:
    """No generated cross-system link may claim to carry salt to a system that does not handle salt.

    This began life as a tripwire asserting the opposite. ``synthesis._connect`` took the medium from
    ``target if target.fluid else source``, so the plant-backbone pass -- which joins R-100 to the entry
    point of every system the component generators left disconnected -- handed EL-901 (electrical
    distribution) ``medium="flibe"``. The fallback now only applies within a single system, where a tap
    really does see the spine's inventory.

    The assertion is over every backbone interface rather than L-9007 alone, because the tag numbering
    depends on how many interfaces the generators happened to emit first.
    """
    by_tag = {component.tag: component for component in default_package.components}
    backbone = [
        interface for interface in default_package.interfaces if interface.tag.startswith("L-90") and "plant backbone" in interface.role
    ]
    assert backbone, "the default package still emits backbone interfaces"

    for interface in backbone:
        target = by_tag[interface.target_tag]
        if classify_medium(interface.medium) is not MediumClass.FUEL_OR_COOLANT_SALT:
            continue
        assert target.fluid, (
            f"{interface.tag} carries {interface.medium!r} to {target.tag} ({target.system_id}), which declares no fluid of its own"
        )

    electrical = next((interface for interface in backbone if by_tag[interface.target_tag].kind == "electrical_distribution"), None)
    assert electrical is not None, "the default plant still routes a backbone link to electrical distribution"
    assert classify_medium(electrical.medium) is not MediumClass.FUEL_OR_COOLANT_SALT
    node = next(node for node in build_hazop_nodes(default_package) if node.interface_tag == electrical.tag)
    assert Parameter.PHASE not in node.parameters, "freeze questions must not reach an electrical interface"
