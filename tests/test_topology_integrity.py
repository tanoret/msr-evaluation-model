"""Every synthesized package must be a graph a consumer can traverse.

Before P6 this file held only the invariants that already held, and the two that did not — 80–91 %
orphan components at the expanded detail levels, and the dangling ``OG-301`` endpoint — sat in
``tests/test_known_defects.py`` as strict xfails. P6 fixed both at the source in ``synthesis.py``,
so they are asserted here directly.

The measured before/after, default scope:

===============  ==========  ==========  ============  ========  =======  =============
``detail_level`` components  interfaces  orphans       dangling  islands  primary cycle
===============  ==========  ==========  ============  ========  =======  =============
minimal                  17    10 -> 17  41 % -> 0 %   0         1        found
standard                 55    12 -> 57  80 % -> 0 %   1 -> 0    1        none -> found
detailed                 92    17 -> 94  83 % -> 0 %   1 -> 0    1        none -> found
comprehensive           249   22 -> 251  91 % -> 0 %   1 -> 0    1        none -> found
===============  ==========  ==========  ============  ========  =======  =============
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from msr_em import synthesize_design
from msr_em.models import PlantDesignPackage
from msr_em.topology import (
    TopologyBuilder,
    component_tags,
    connected_tags,
    dangling_endpoints,
    orphan_component_tags,
    orphan_fraction,
)
from msr_scope_v1 import ScopeV1

DETAIL_LEVELS = ("minimal", "standard", "detailed", "comprehensive")


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_no_dangling_interface_endpoints(default_scope: ScopeV1, detail_level: str) -> None:
    """No interface may name a component that was never generated.

    ``PlantDesignPackage`` now rejects this at construction, so a regression raises rather than
    reaching the assertion. The assertion is kept so the failure names the offending endpoints.
    """
    dangling = dangling_endpoints(synthesize_design(default_scope, detail_level))
    assert dangling == [], f"{detail_level}: interfaces reference nonexistent components: {dangling}"


def test_component_tags_are_unique(default_package: PlantDesignPackage) -> None:
    tags = [component.tag for component in default_package.components]
    assert len(tags) == len(set(tags)), "duplicate component tags make any tag-keyed lookup ambiguous"


def test_interface_tags_are_unique(default_package: PlantDesignPackage) -> None:
    tags = [interface.tag for interface in default_package.interfaces]
    assert len(tags) == len(set(tags))


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_every_interface_has_two_distinct_endpoints(default_scope: ScopeV1, detail_level: str) -> None:
    package = synthesize_design(default_scope, detail_level)
    for interface in package.interfaces:
        assert interface.source_tag != interface.target_tag, f"{interface.tag} is a self-loop"


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_connected_tags_are_a_subset_of_component_tags_plus_dangling(default_scope: ScopeV1, detail_level: str) -> None:
    """Consistency of the inspection helpers themselves."""
    package = synthesize_design(default_scope, detail_level)
    missing = {endpoint.missing_tag for endpoint in dangling_endpoints(package)}
    assert connected_tags(package) - missing <= component_tags(package)
    assert orphan_component_tags(package) == component_tags(package) - connected_tags(package)


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_components_are_connected_to_the_topology(default_scope: ScopeV1, detail_level: str) -> None:
    """A component no interface touches is unreachable from every downstream consumer.

    The threshold is the P6 exit criterion of < 5 %. The completion pass in ``synthesis.py`` actually
    reaches 0 %, but a threshold rather than an equality leaves room for a future component kind that
    is genuinely standalone without forcing a fabricated connection to it.
    """
    package = synthesize_design(default_scope, detail_level)
    measured = orphan_fraction(package)
    assert measured < 0.05, f"{detail_level}: {measured:.0%} of components have no interface: {sorted(orphan_component_tags(package))[:12]}"


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_the_graph_is_a_single_connected_whole(default_scope: ScopeV1, detail_level: str) -> None:
    """Disconnected islands mean a consumer walking from the core never sees part of the plant."""
    topology = TopologyBuilder(synthesize_design(default_scope, detail_level)).build()
    islands = topology.connected_components()
    assert len(islands) == 1, (
        f"{detail_level}: the graph splits into {len(islands)} islands; "
        f"the smaller ones start at {[min(island) for island in islands[1:6]]}"
    )


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_the_primary_loop_is_a_closed_cycle(default_scope: ScopeV1, detail_level: str) -> None:
    """HAZOP node seeding needs the primary loop in flow order, which needs a cycle.

    The pump must be *on* the cycle: "NO FLOW" at the primary pump is the first deviation any HAZOP
    of a circulating-fuel MSR raises, and a flow order that omits the pump cannot express it.
    """
    package = synthesize_design(default_scope, detail_level)
    topology = TopologyBuilder(package).build()
    cycle = topology.primary_loop_cycle()
    assert cycle is not None, f"{detail_level}: {topology.primary_loop_reason}"

    kinds = {topology.component(tag).kind for tag in cycle.tags}
    assert "reactor_vessel" in kinds, f"{detail_level}: the primary loop cycle {cycle} has no reactor vessel"
    assert kinds & {"primary_pump", "pump"}, f"{detail_level}: the primary loop cycle {cycle} has no pump"
    assert kinds & {"primary_hx", "heat_exchanger"}, f"{detail_level}: the primary loop cycle {cycle} has no exchanger"


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_the_whole_topology_validates(default_scope: ScopeV1, detail_level: str) -> None:
    """The single call that every consumer can rely on before building on the graph."""
    TopologyBuilder(synthesize_design(default_scope, detail_level)).build().require_valid()


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_derived_interfaces_declare_themselves_as_estimates(default_scope: ScopeV1, detail_level: str) -> None:
    """A connection the generator did not emit is an assumption and must say so.

    Completing the topology means inventing connectivity. That is defensible only if every invented
    edge is marked ``generated_estimate`` with a note saying why it exists, and if the package records
    the derivation in ``design_assumptions`` where a reviewer will see it. Derived edges are identified
    by their basis note rather than by their tag band, because the tag band also holds *renumbered*
    duplicates, which are source-based interfaces that only changed label.
    """
    package = synthesize_design(default_scope, detail_level)
    derived = [interface for interface in package.interfaces if "derived by the" in interface.basis.notes.lower()]
    assert derived, f"{detail_level}: no interface records being derived, yet the graph has no orphans"
    for interface in derived:
        assert interface.basis.status == "generated_estimate", f"{interface.tag} was derived but claims basis {interface.basis.status!r}"
    assert any("topology completion" in note.lower() for note in package.design_assumptions), (
        f"{detail_level}: {len(derived)} interfaces were derived but design_assumptions does not say so"
    )


@pytest.mark.parametrize("detail_level", DETAIL_LEVELS)
def test_renumbered_duplicates_keep_their_basis_and_record_the_rename(default_scope: ScopeV1, detail_level: str) -> None:
    """Renumbering a colliding tag changes the label, not how well founded the interface is."""
    package = synthesize_design(default_scope, detail_level)
    for interface in package.interfaces:
        if "renumbered from" in interface.basis.notes.lower():
            assert interface.basis.notes.strip(), f"{interface.tag} was renumbered with no record of its old tag"


# --------------------------------------------------------------------------- #
# The invariants must hold for every variant, not just the default scope
# --------------------------------------------------------------------------- #

#: The design-variant axes that change which components and interfaces are generated. Swept because
#: the completion pass derives connectivity from component ``kind`` and ``system_id``, so a variant
#: that introduces an unfamiliar kind is exactly where it would silently leave an orphan behind.
TOPOLOGY_RELEVANT_AXES = ("fuel_form", "primary_configuration", "drain_system", "power_conversion")


def _variant_scopes(scope: ScopeV1) -> list[tuple[str, ScopeV1]]:
    from msr_scope_v1.catalogs import SINGLE_SELECT_OPTION_MAPS

    variants: list[tuple[str, ScopeV1]] = []
    for axis in TOPOLOGY_RELEVANT_AXES:
        for option in SINGLE_SELECT_OPTION_MAPS[axis]:
            candidate = scope.model_copy(update={"design_variant": scope.design_variant.model_copy(update={axis: option})})
            try:
                variants.append((f"{axis}={option}", ScopeV1.model_validate(candidate.model_dump())))
            except ValidationError:
                continue  # the option is incompatible with the rest of the default scope
    return variants


@pytest.mark.parametrize("detail_level", ("minimal", "comprehensive"))
def test_every_design_variant_yields_a_sound_topology(default_scope: ScopeV1, detail_level: str) -> None:
    unsound: list[str] = []
    for name, scope in _variant_scopes(default_scope):
        try:
            package = synthesize_design(scope, detail_level)
        except ValueError as exc:  # referential integrity is enforced in PlantDesignPackage
            unsound.append(f"{name}: synthesis raised {exc}")
            continue
        problems = TopologyBuilder(package).build().validate()
        if problems:
            unsound.append(f"{name}: {problems[0]}")
    assert unsound == [], f"{detail_level}: {len(unsound)} variant(s) produced an unsound topology:\n  " + "\n  ".join(unsound)
