"""HAZOP study nodes, derived from the plant topology rather than written by hand.

A hand-written node list is the first place a HAZOP goes wrong. It is written once against one
variant, the synthesiser then emits a different component set for a different scope, and the node
list silently stops describing the plant — while continuing to look like a completed study. So the
nodes here are *derived*, every time, from two calls that :mod:`msr_em.topology` was built to provide:

:meth:`~msr_em.topology.PlantTopology.primary_loop_flow_order`
    Every component on the primary salt circuit, in flow order. These are the nodes where a deviation
    has nowhere to go but into the core. Flow order matters for more than presentation: it is what
    lets a reviewer check that the walk-through went round the loop once and did not skip the pump.

:meth:`~msr_em.topology.PlantTopology.system_boundary_interfaces`
    Every interface whose endpoints sit in different systems. Interface-focused HAZOP exists because
    the boundary between two systems is where the design intent is stated twice, by two designers, and
    the two statements are where they disagree. It is also, for a molten-salt plant, the functional
    containment boundary, so these nodes are the ones a licensing argument has to be able to point at.

**What this does not cover, stated plainly.** A component that is neither on the primary loop nor an
endpoint of a system-boundary interface gets no node. For the default scope that is 4 of 17
components, and the list is worth reading rather than summarising, because two of the four matter:

``M-101`` (graphite moderator)
    No node. Moderator geometry change is a reactivity mechanism this study never asks about.
``CR-101`` (reactivity control elements)
    No node. The control system is examined only indirectly, through ``MORE REACTIVITY`` at the
    vessel, never as equipment with its own failure modes.
``FP-501`` (freeze plug actuator)
    No node, because the freeze plug is not on the primary salt circuit. This is the most misleading
    gap in the package: :data:`COMPONENT_KIND_PARAMETERS` has a ``freeze_plug`` entry and
    :data:`~msr_em.hazop.engine.SUBJECT_RULES` has freeze-plug rules, so the tables *look* like the
    freeze plug is studied, and under the default scope **neither is ever reached**. The ``L-501``
    drain line does get an interface node, but an interface node is classified by its medium, so it
    resolves to piping rules and asks piping questions. The one active component in the shutdown path
    is examined only as a line that carries salt.
``AHR-801`` (auxiliary / decay heat removal train)
    No node. Decay heat removal is a safety function examined here only as the *absence* of a
    safeguard, never as equipment.

That is a *scoping decision with a known gap*, not full coverage, and
:class:`~msr_em.hazop.engine.HazopCoverage` reports the uncovered component tags so the gap is visible
in the rendered matrix rather than implied by its absence. Extending to intra-system interfaces is a
later phase.

**A node is only as good as the interface it was derived from.** Deriving nodes from the topology means
inheriting the topology's defects, which is the honest trade for not hand-maintaining a node list. This
module found one on its first run: the synthesiser emitted all three "plant backbone connection"
interfaces with ``medium="flibe"``, including the one from the reactor to the *electrical power* system,
because ``synthesis._connect`` fell back to the source component's fluid whenever the target declared
none. Salt does not flow to a switchgear room. :func:`classify_medium` read what it was given, correctly
called that medium salt, and the study then asked freeze and composition questions about an electrical
feed -- rows that were right about the method and wrong about the plant. The fix belonged in the
synthesiser, where the fallback is now restricted to connections within one system, and
``test_backbone_interfaces_do_not_inherit_a_process_fluid_across_a_system_boundary`` holds the boundary.
The general point stands: a bad interface becomes a plausible-looking HAZOP row, which is why the
coverage report exists.

**Parameter inference and its provenance.** Which parameters are worth examining at a node is a
judgement, so every node records :attr:`HazopNode.parameter_basis` saying how its parameter set was
arrived at: from the component-kind table, from the interface-medium table, or from the fallback used
when neither recognises the node. A node on the fallback is a node nobody has thought about
specifically, and saying so is more useful than a parameter set that looks deliberate.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from msr_em.hazop.guidewords import Parameter, guidewords_for
from msr_em.models import ComponentSpec, InterfaceSpec, PlantDesignPackage
from msr_em.topology import PlantTopology, SystemBoundaryCrossing, TopologyBuilder

__all__ = [
    "COMPONENT_KIND_PARAMETERS",
    "FALLBACK_PARAMETERS",
    "MEDIUM_PARAMETERS",
    "HazopNode",
    "MediumClass",
    "NodeOrigin",
    "ParameterBasis",
    "build_hazop_nodes",
    "classify_medium",
    "uncovered_component_tags",
]


class NodeOrigin(StrEnum):
    """Which topology query produced a node.

    Recorded on the node because the two origins answer different questions and a reviewer reading a
    row needs to know which one they are looking at: a component node asks "what if this equipment
    misbehaves", an interface node asks "what if the handshake between these two systems is wrong".
    """

    PRIMARY_LOOP_COMPONENT = "primary_loop_component"
    SYSTEM_BOUNDARY_INTERFACE = "system_boundary_interface"


class ParameterBasis(StrEnum):
    """How a node's parameter set was chosen. ``FALLBACK`` is an admission, not a default."""

    COMPONENT_KIND_TABLE = "component_kind_table"
    INTERFACE_MEDIUM_TABLE = "interface_medium_table"
    FALLBACK = "fallback_minimum_set"


class MediumClass(StrEnum):
    """Coarse classification of an interface medium string.

    The synthesiser writes ``medium`` as free prose (``"flibe"``, ``"cover gas / off-gas"``,
    ``"rejected heat"``), so it has to be classified before it can drive a table. ``UNKNOWN`` exists
    so that an unrecognised medium is visible rather than quietly treated as salt.
    """

    FUEL_OR_COOLANT_SALT = "salt"
    COVER_OR_OFFGAS = "gas"
    HEAT_OR_SERVICE = "heat_or_service"
    UNKNOWN = "unknown"


_P = Parameter

#: Parameters worth examining at a component, keyed on ``ComponentSpec.kind``.
#:
#: The reasoning behind the non-obvious entries. A **pump** carries POWER because forced circulation
#: is electrically driven and loss of supply is an initiating event, not a consequence. A **heat
#: exchanger** carries COMPOSITION because a tube breach mixes two streams that were designed never to
#: meet, which is a composition deviation before it is a thermal one. A **freeze plug** carries PHASE
#: and POWER and not much else: its design intent *is* a phase state held by an active cooling supply.
#: Every salt-wetted entry carries PHASE, because in this plant solidification is a failure mode of
#: every line rather than a property of one.
COMPONENT_KIND_PARAMETERS: Mapping[str, tuple[Parameter, ...]] = {
    "reactor_vessel": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.LEVEL, _P.COMPOSITION, _P.PHASE),
    "primary_pump": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.POWER, _P.PHASE),
    "secondary_pump": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.POWER, _P.PHASE),
    "pump": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.POWER, _P.PHASE),
    "primary_hx": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.COMPOSITION, _P.PHASE),
    "heat_exchanger": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.COMPOSITION, _P.PHASE),
    "piping": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.PHASE),
    "pipe_segment": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.PHASE),
    "expansion_tank": (_P.TEMPERATURE, _P.PRESSURE, _P.LEVEL, _P.COMPOSITION, _P.PHASE),
    "drain_tank": (_P.FLOW, _P.TEMPERATURE, _P.LEVEL, _P.COMPOSITION, _P.PHASE),
    "freeze_plug": (_P.FLOW, _P.TEMPERATURE, _P.POWER, _P.PHASE),
    "isolation_valve": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.PHASE),
    "control_valve": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.PHASE),
    "check_valve": (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.PHASE),
}

#: Parameters worth examining at an interface, keyed on :class:`MediumClass`.
#:
#: A gas line has no PHASE entry — cover gas does not freeze at loop temperature — and a heat-rejection
#: or service interface has no COMPOSITION entry, because its content is not a chemistry the primary
#: boundary cares about. Those two omissions are the whole reason the medium is classified at all.
MEDIUM_PARAMETERS: Mapping[MediumClass, tuple[Parameter, ...]] = {
    MediumClass.FUEL_OR_COOLANT_SALT: (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.COMPOSITION, _P.PHASE),
    MediumClass.COVER_OR_OFFGAS: (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE, _P.COMPOSITION),
    MediumClass.HEAT_OR_SERVICE: (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE),
}

#: The minimum set applied when neither table recognises the node. Any node that conducts a fluid has
#: a throughput, a temperature and a pressure, so these three are safe; anything more would be a guess
#: dressed as a decision. A node on this set is flagged :attr:`ParameterBasis.FALLBACK`.
FALLBACK_PARAMETERS: tuple[Parameter, ...] = (_P.FLOW, _P.TEMPERATURE, _P.PRESSURE)

_SALT_TOKENS = ("salt", "flibe", "fluoride", "chloride", "nafk", "lif")
_GAS_TOKENS = ("gas", "helium", "argon", "off-gas", "offgas")
_HEAT_TOKENS = ("heat", "air", "water", "steam", "service", "working fluid", "sink")

#: ``fuel_form`` values in which the fissile inventory moves with the primary flow. Read from
#: ``PlantDesignPackage.scope_summary``, which is the only place a node builder can see the scope
#: without taking a dependency on :mod:`msr_scope_v1`.
CIRCULATING_FUEL_FORMS: frozenset[str] = frozenset({"circulating_liquid_fuel"})


def classify_medium(medium: str) -> MediumClass:
    """Classify an interface ``medium`` string.

    Salt is tested for first: ``"clean fluoride secondary salt"`` contains no gas token, but
    ``"cover gas / off-gas"`` would match ``"gas"`` and a hypothetical ``"salt vapour / gas"`` should
    still be handled as salt, since freezing is the deviation that matters.
    """
    text = medium.lower()
    if any(token in text for token in _SALT_TOKENS):
        return MediumClass.FUEL_OR_COOLANT_SALT
    if any(token in text for token in _GAS_TOKENS):
        return MediumClass.COVER_OR_OFFGAS
    if any(token in text for token in _HEAT_TOKENS):
        return MediumClass.HEAT_OR_SERVICE
    return MediumClass.UNKNOWN


@dataclass(frozen=True, slots=True)
class HazopNode:
    """One study node: a place in the plant, its design intent, and what to examine there.

    ``design_intent`` is the sentence the guidewords are applied *to*. A HAZOP with a vague design
    intent produces vague deviations, so the intent is composed from the component or interface's own
    ``name``, ``description`` and fluid rather than from a template, and it names the node's tags so a
    reader of the matrix alone can locate it on the P&ID.

    ``flow_position`` is the 1-based index of a component node in the primary loop flow order, and
    ``None`` for an interface node. It is what makes the component node list auditable as a loop walk.
    """

    node_id: str
    label: str
    origin: NodeOrigin
    system_id: str
    design_intent: str
    parameters: tuple[Parameter, ...]
    parameter_basis: ParameterBasis
    component_tags: tuple[str, ...] = ()
    interface_tag: str | None = None
    component_kind: str | None = None
    medium: str | None = None
    medium_class: MediumClass | None = None
    radioactivity_class: str | None = None
    flow_position: int | None = None
    carries_fissile_inventory: bool = False
    notes: str = ""

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not self.node_id:
            problems.append("node_id must not be empty: every node has to be addressable from a matrix row")
        if not self.design_intent:
            problems.append("design_intent must not be empty: guidewords are applied to an intent, and there is nothing to deviate from")
        if not self.component_tags and self.interface_tag is None:
            problems.append("a node must cover at least one component tag or one interface tag")
        if len(set(self.parameters)) != len(self.parameters):
            problems.append(f"parameters {[p.value for p in self.parameters]} repeats an entry")
        if problems:
            raise ValueError(f"HazopNode {self.node_id!r} is not well formed: {'; '.join(problems)}")

    @property
    def tag_summary(self) -> str:
        """The tags this node covers, as a single string for a matrix cell."""
        if self.interface_tag is not None:
            return self.interface_tag
        return ", ".join(self.component_tags)

    def question_count(self) -> int:
        """How many ``(parameter, guideword)`` questions this node admits.

        The honest denominator for this node's coverage. Zero means the node was derived but there is
        nothing to ask about it, which :class:`~msr_em.hazop.engine.HazopCoverage` reports rather than
        hides.
        """
        return sum(len(guidewords_for(parameter)) for parameter in self.parameters)


def _component_parameters(component: ComponentSpec) -> tuple[tuple[Parameter, ...], ParameterBasis]:
    table = COMPONENT_KIND_PARAMETERS.get(component.kind)
    if table is None:
        return FALLBACK_PARAMETERS, ParameterBasis.FALLBACK
    return table, ParameterBasis.COMPONENT_KIND_TABLE


def _interface_parameters(medium_class: MediumClass) -> tuple[tuple[Parameter, ...], ParameterBasis]:
    table = MEDIUM_PARAMETERS.get(medium_class)
    if table is None:
        return FALLBACK_PARAMETERS, ParameterBasis.FALLBACK
    return table, ParameterBasis.INTERFACE_MEDIUM_TABLE


def _with_reactivity(parameters: tuple[Parameter, ...], *, carries_fissile: bool) -> tuple[Parameter, ...]:
    """Add REACTIVITY to a node that carries fissile inventory, keeping canonical parameter order.

    This is the one place the circulating-fuel character of the plant changes the *questions asked*
    rather than the answers. In a circulating-fuel loop, delayed-neutron precursors are advected with
    the salt, so a flow deviation at the pump or a drain-line transfer is a reactivity deviation at the
    core; in a static-salt variant it is not, and asking ``MORE REACTIVITY`` at a coolant pump would be
    noise. The distinction is taken from ``scope_summary["fuel_form"]``.
    """
    if not carries_fissile or Parameter.REACTIVITY in parameters:
        return parameters
    merged = {*parameters, Parameter.REACTIVITY}
    return tuple(parameter for parameter in Parameter if parameter in merged)


def _component_design_intent(component: ComponentSpec, position: int, total: int) -> str:
    fluid = f" carrying {component.fluid}" if component.fluid else ""
    return (
        f"{component.name} ({component.tag}), position {position} of {total} on the primary salt loop, "
        f"in {component.system_id}{fluid}: {component.description.rstrip('.')}."
    )


def _interface_design_intent(crossing: SystemBoundaryCrossing) -> str:
    interface = crossing.interface
    conditions: list[str] = []
    if interface.nominal_flow_kg_s is not None:
        conditions.append(f"{interface.nominal_flow_kg_s:.3g} kg/s")
    if interface.nominal_temperature_c is not None:
        conditions.append(f"{interface.nominal_temperature_c:.3g} degC")
    if interface.nominal_pressure_bar_g is not None:
        conditions.append(f"{interface.nominal_pressure_bar_g:.3g} bar(g)")
    at_conditions = f" at {', '.join(conditions)}" if conditions else " (no nominal conditions stated on the interface)"
    return (
        f"Transfer {interface.medium} from {interface.source_tag} in {crossing.source_system} to "
        f"{interface.target_tag} in {crossing.target_system}{at_conditions}, serving the "
        f"{interface.role} function, radioactivity class {interface.radioactivity_class}."
    )


def _carries_fissile_component(component: ComponentSpec, salt_system: str, *, circulating: bool) -> bool:
    if not circulating:
        return False
    fluid = (component.fluid or "").lower()
    if salt_system and salt_system.lower() in fluid:
        return True
    return any(token in fluid for token in _SALT_TOKENS) and component.kind == "reactor_vessel"


def _carries_fissile_interface(interface: InterfaceSpec, *, circulating: bool) -> bool:
    """A non-``clean`` interface carries activity, and in a circulating-fuel plant that means fuel.

    Using ``radioactivity_class`` rather than pattern-matching the medium string is deliberate: the
    class is a field the synthesiser sets on purpose and a reviewer can check, whereas the medium is
    prose.
    """
    return circulating and interface.radioactivity_class.strip().lower() != "clean"


def build_hazop_nodes(package: PlantDesignPackage, *, topology: PlantTopology | None = None) -> list[HazopNode]:
    """Derive the study node list for ``package``.

    Component nodes come first, in primary-loop flow order, then interface nodes ordered by interface
    tag. That ordering is the study's reading order and is stable across runs, so two matrices
    generated from the same package diff cleanly.

    ``topology`` may be supplied to avoid rebuilding the graph when the caller already has one. The
    topology is *not* validated here: a package with a broken graph should still produce whatever nodes
    it can, so the HAZOP can be used as a diagnostic on a design that does not yet close. When the
    primary loop is not a closed cycle ``primary_loop_flow_order`` returns nothing, no component nodes
    are produced, and the reason is attached to the interface nodes' study via
    :class:`~msr_em.hazop.engine.HazopCoverage`.
    """
    graph = TopologyBuilder(package=package).build() if topology is None else topology

    fuel_form = package.scope_summary.get("fuel_form", "")
    salt_system = package.scope_summary.get("salt_system", "")
    circulating = fuel_form in CIRCULATING_FUEL_FORMS

    nodes: list[HazopNode] = []

    flow_order = graph.primary_loop_flow_order()
    total = len(flow_order)
    for index, component in enumerate(flow_order, start=1):
        base, basis = _component_parameters(component)
        carries = _carries_fissile_component(component, salt_system, circulating=circulating)
        nodes.append(
            HazopNode(
                node_id=f"HN-C-{component.tag}",
                label=f"{component.tag} — {component.name}",
                origin=NodeOrigin.PRIMARY_LOOP_COMPONENT,
                system_id=component.system_id,
                design_intent=_component_design_intent(component, index, total),
                parameters=_with_reactivity(base, carries_fissile=carries),
                parameter_basis=basis,
                component_tags=(component.tag,),
                component_kind=component.kind,
                flow_position=index,
                carries_fissile_inventory=carries,
                notes=(
                    ""
                    if basis is not ParameterBasis.FALLBACK
                    else f"component kind {component.kind!r} is not in COMPONENT_KIND_PARAMETERS; the minimum parameter set was used"
                ),
            )
        )

    for crossing in graph.system_boundary_interfaces():
        interface = crossing.interface
        medium_class = classify_medium(interface.medium)
        base, basis = _interface_parameters(medium_class)
        carries = _carries_fissile_interface(interface, circulating=circulating)
        nodes.append(
            HazopNode(
                node_id=f"HN-I-{interface.tag}",
                label=f"{interface.tag} — {crossing.source_system} to {crossing.target_system}",
                origin=NodeOrigin.SYSTEM_BOUNDARY_INTERFACE,
                system_id=f"{crossing.source_system}/{crossing.target_system}",
                design_intent=_interface_design_intent(crossing),
                parameters=_with_reactivity(base, carries_fissile=carries),
                parameter_basis=basis,
                component_tags=(interface.source_tag, interface.target_tag),
                interface_tag=interface.tag,
                medium=interface.medium,
                medium_class=medium_class,
                radioactivity_class=interface.radioactivity_class,
                carries_fissile_inventory=carries,
                notes=(
                    ""
                    if medium_class is not MediumClass.UNKNOWN
                    else f"medium {interface.medium!r} was not recognised by classify_medium; the minimum parameter set was used"
                ),
            )
        )

    return nodes


def uncovered_component_tags(package: PlantDesignPackage, nodes: Sequence[HazopNode]) -> tuple[str, ...]:
    """Component tags in ``package`` that no node in ``nodes`` touches, sorted.

    This is the scoping gap made countable. For the default scope it is most of the plant, because
    node derivation covers the primary loop and the system boundaries and nothing else. Reporting it is
    the difference between a study that has been scoped and a study that claims to be complete.
    """
    covered: set[str] = set()
    for node in nodes:
        covered.update(node.component_tags)
    return tuple(sorted(component.tag for component in package.components if component.tag not in covered))
