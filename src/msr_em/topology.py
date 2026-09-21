"""Inspection and construction of the plant interface graph.

The module has two layers.

**Inspection** answers "is the component/interface graph in this ``PlantDesignPackage``
referentially sound, and is anything unreachable?". Those questions have to be answerable before
anything can be built on the graph. The helpers ``component_tags``, ``connected_tags``,
``dangling_endpoints``, ``orphan_component_tags`` and ``orphan_fraction`` are pure functions over a
package and never raise.

**Construction** is :class:`TopologyBuilder`, which turns a package into a validated
:class:`PlantTopology` wrapping a ``networkx`` graph. Nodes carry the :class:`ComponentSpec`, edges
carry the :class:`InterfaceSpec`. The traversal API is deliberately shaped for the consumers that
build on it: a later HAZOP phase needs "every component on the primary loop, in flow order"
(:meth:`PlantTopology.primary_loop_flow_order`) and "every interface that crosses a system
boundary" (:meth:`PlantTopology.system_boundary_interfaces`) as single calls.

Historical baseline, measured 2026-09 against the default scope *before* P6:

===============  ==========  ==========  ==========================
``detail_level`` components  interfaces  orphan components
===============  ==========  ==========  ==========================
minimal                  17          10  7 (41 %)
standard                 55          12  44 (80 %)
detailed                 92          17  76 (83 %)
comprehensive           249          22  227 (91 %)
===============  ==========  ==========  ==========================

Plus dangling endpoints: interfaces ``L-300`` and ``L-302`` named component tag ``OG-301``, which
``synthesis.py`` never generated. P6 fixed the generation (``synthesis.py``), added
referential-integrity validation to ``PlantDesignPackage`` so the dangling endpoint cannot be
constructed at all, and added the builder below.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

import networkx as nx

from .models import ComponentSpec, InterfaceSpec, PlantDesignPackage

__all__ = [
    "PRIMARY_LOOP_KINDS",
    "PRIMARY_LOOP_SYSTEMS",
    "DanglingEndpoint",
    "PlantTopology",
    "PrimaryLoopCycle",
    "SystemBoundaryCrossing",
    "TopologyBuilder",
    "TopologyValidationError",
    "component_tags",
    "connected_tags",
    "dangling_endpoints",
    "orphan_component_tags",
    "orphan_fraction",
]

Direction = Literal["in", "out", "both"]

#: Component kinds that can sit on the primary salt loop. Used to induce the sub-graph that
#: :meth:`PlantTopology.primary_loop_cycle` searches, so that instrument taps, shields and
#: structural members cannot be mistaken for flow path members.
PRIMARY_LOOP_KINDS: frozenset[str] = frozenset(
    {
        "reactor_vessel",
        "primary_pump",
        "pump",
        "primary_hx",
        "heat_exchanger",
        "piping",
        "pipe_segment",
        "expansion_tank",
        "isolation_valve",
        "control_valve",
        "check_valve",
    }
)

#: ``system_id`` values that belong to the primary salt circuit. Combined with
#: :data:`PRIMARY_LOOP_KINDS` this keeps the intermediate and secondary heat exchangers, which
#: share the ``heat_exchanger`` kind, out of the primary loop search.
PRIMARY_LOOP_SYSTEMS: frozenset[str] = frozenset(
    {
        "reactor",
        "reactor_core",
        "primary_heat_transport",
        "primary_circulation",
        "primary_heat_exchangers",
        "primary_piping_valves",
    }
)

_HEAT_EXCHANGER_KINDS: frozenset[str] = frozenset({"primary_hx", "heat_exchanger"})


class TopologyValidationError(ValueError):
    """Raised by :meth:`PlantTopology.require_valid` when the graph is not sound."""


@dataclass(frozen=True)
class DanglingEndpoint:
    """An interface endpoint that does not resolve to a component tag."""

    interface_tag: str
    missing_tag: str
    role: str  # "source" or "target"

    def __str__(self) -> str:
        return f"{self.interface_tag}.{self.role} -> {self.missing_tag} (no such component)"


@dataclass(frozen=True)
class PrimaryLoopCycle:
    """An ordered, closed traversal of the primary salt loop.

    ``tags`` is in flow order and does not repeat the entry node at the end; the closing edge runs
    from ``tags[-1]`` back to ``tags[0]``.
    """

    tags: tuple[str, ...]
    interface_tags: tuple[str, ...]

    def __len__(self) -> int:
        return len(self.tags)

    def __iter__(self) -> Iterator[str]:
        return iter(self.tags)

    def __str__(self) -> str:
        return " -> ".join([*self.tags, self.tags[0]])


@dataclass(frozen=True)
class SystemBoundaryCrossing:
    """An interface whose two endpoints live in different ``system_id`` values."""

    interface: InterfaceSpec
    source_system: str
    target_system: str

    def __str__(self) -> str:
        return f"{self.interface.tag}: {self.source_system} -> {self.target_system} ({self.interface.role})"


# --------------------------------------------------------------------------- #
# Inspection helpers (pure, never raise)
# --------------------------------------------------------------------------- #


def component_tags(package: PlantDesignPackage) -> set[str]:
    return {component.tag for component in package.components}


def connected_tags(package: PlantDesignPackage) -> set[str]:
    """Component tags named by at least one interface endpoint."""
    return {tag for interface in package.interfaces for tag in (interface.source_tag, interface.target_tag)}


def dangling_endpoints(package: PlantDesignPackage) -> list[DanglingEndpoint]:
    """Interface endpoints that reference a component tag that does not exist."""
    tags = component_tags(package)
    found: list[DanglingEndpoint] = []
    for interface in package.interfaces:
        for role, tag in (("source", interface.source_tag), ("target", interface.target_tag)):
            if tag not in tags:
                found.append(DanglingEndpoint(interface_tag=interface.tag, missing_tag=tag, role=role))
    return found


def orphan_component_tags(package: PlantDesignPackage) -> set[str]:
    """Component tags that no interface touches, so nothing downstream can reach them."""
    return component_tags(package) - connected_tags(package)


def orphan_fraction(package: PlantDesignPackage) -> float:
    """Orphan components as a fraction of all components. Zero when there are no components."""
    total = len(package.components)
    if total == 0:
        return 0.0
    return len(orphan_component_tags(package)) / total


# --------------------------------------------------------------------------- #
# Graph construction
# --------------------------------------------------------------------------- #


class PlantTopology:
    """A ``networkx`` view of a :class:`PlantDesignPackage`.

    The graph is a :class:`networkx.MultiDiGraph`. The two properties that drive the choice:

    * **Directed**, because an interface has a flow direction: ``source_tag -> target_tag`` is the
      hot leg and the reverse is the cold leg, and a HAZOP node ordering needs that direction.
    * **Multi**, because two components are routinely joined by more than one interface (cover-gas
      makeup *and* off-gas return between the gas system and the vessel; supply *and* return
      between a heat exchanger and a pump). Each interface is a separately tagged licensing object,
      so collapsing parallel edges into one would silently discard interface tags. Edge keys are
      the interface tags, which makes every edge addressable by tag.

    Node attributes: ``component`` (:class:`ComponentSpec`), ``kind``, ``system`` and ``zone``.
    Edge attributes: ``interface`` (:class:`InterfaceSpec`), ``medium``, ``role`` and
    ``radioactivity_class``.
    """

    def __init__(self, package: PlantDesignPackage, graph: nx.MultiDiGraph) -> None:
        self._package = package
        self._graph = graph
        self._components: dict[str, ComponentSpec] = {component.tag: component for component in package.components}
        self._interfaces: dict[str, InterfaceSpec] = {interface.tag: interface for interface in package.interfaces}
        self._primary_loop_reason: str = ""

    # -- basic accessors --------------------------------------------------- #

    @property
    def package(self) -> PlantDesignPackage:
        return self._package

    @property
    def graph(self) -> nx.MultiDiGraph:
        """The underlying directed multigraph. Treat it as read-only."""
        return self._graph

    def __len__(self) -> int:
        return len(self._components)

    def component(self, tag: str) -> ComponentSpec:
        """The :class:`ComponentSpec` for ``tag``. Raises :class:`KeyError` if unknown."""
        try:
            return self._components[tag]
        except KeyError:
            raise KeyError(f"no component with tag {tag!r}; known tags include {sorted(self._components)[:8]}") from None

    def interface(self, tag: str) -> InterfaceSpec:
        """The :class:`InterfaceSpec` for ``tag``. Raises :class:`KeyError` if unknown."""
        try:
            return self._interfaces[tag]
        except KeyError:
            raise KeyError(f"no interface with tag {tag!r}") from None

    def system_of(self, tag: str) -> str:
        return self.component(tag).system_id

    def components_of_kind(self, kind: str) -> list[ComponentSpec]:
        return [component for component in self._package.components if component.kind == kind]

    def components_of_system(self, system: str) -> list[ComponentSpec]:
        return [component for component in self._package.components if component.system_id == system]

    # -- traversal --------------------------------------------------------- #

    def interfaces_of(self, tag: str, direction: Direction = "both") -> list[InterfaceSpec]:
        """Every interface touching ``tag``, ordered by interface tag.

        ``direction="out"`` returns only interfaces whose ``source_tag`` is ``tag``, ``"in"`` only
        those whose ``target_tag`` is ``tag``.
        """
        self.component(tag)  # raise early on an unknown tag
        found: dict[str, InterfaceSpec] = {}
        if direction in ("out", "both"):
            for _, _, data in self._graph.out_edges(tag, data=True):
                interface: InterfaceSpec = data["interface"]
                found[interface.tag] = interface
        if direction in ("in", "both"):
            for _, _, data in self._graph.in_edges(tag, data=True):
                interface = data["interface"]
                found[interface.tag] = interface
        return [found[key] for key in sorted(found)]

    def neighbours(self, tag: str, direction: Direction = "both") -> list[str]:
        """Component tags directly joined to ``tag``, sorted, excluding ``tag`` itself."""
        self.component(tag)
        found: set[str] = set()
        if direction in ("out", "both"):
            found.update(self._graph.successors(tag))
        if direction in ("in", "both"):
            found.update(self._graph.predecessors(tag))
        found.discard(tag)
        return sorted(found)

    def subgraph_for_system(self, system: str) -> nx.MultiDiGraph:
        """The induced sub-graph of every component whose ``system_id`` is ``system``."""
        tags = [component.tag for component in self._package.components if component.system_id == system]
        return self._graph.subgraph(tags).copy()  # type: ignore[no-any-return]

    def system_boundary_interfaces(self) -> list[SystemBoundaryCrossing]:
        """Every interface whose endpoints sit in different systems, ordered by interface tag.

        This is the seed list for interface-focused HAZOP and for the functional-containment
        boundary argument, so it is a single call by design.
        """
        crossings: list[SystemBoundaryCrossing] = []
        for interface in sorted(self._package.interfaces, key=lambda item: item.tag):
            source = self._components.get(interface.source_tag)
            target = self._components.get(interface.target_tag)
            if source is None or target is None:
                continue
            if source.system_id != target.system_id:
                crossings.append(
                    SystemBoundaryCrossing(interface=interface, source_system=source.system_id, target_system=target.system_id)
                )
        return crossings

    # -- primary loop ------------------------------------------------------ #

    @property
    def primary_loop_reason(self) -> str:
        """Why :meth:`primary_loop_cycle` returned ``None``. Empty when a cycle was found.

        Populated as a side effect of calling :meth:`primary_loop_cycle`.
        """
        return self._primary_loop_reason

    def primary_loop_cycle(self) -> PrimaryLoopCycle | None:
        """The ordered cycle of the primary salt loop, or ``None`` with a reason.

        The search is deterministic: it induces the sub-graph of components whose ``kind`` is in
        :data:`PRIMARY_LOOP_KINDS` *and* whose ``system_id`` is in :data:`PRIMARY_LOOP_SYSTEMS`,
        then takes the shortest path from the reactor vessel to each candidate primary heat
        exchanger (lowest tag first) and the shortest path back. The first pair of paths that share
        no intermediate node forms the cycle, giving the canonical
        ``core -> hot leg -> HX -> cold leg -> pump -> core`` ordering.

        When no cycle exists the reason is available from :attr:`primary_loop_reason`.
        """
        self._primary_loop_reason = ""
        vessels = [component.tag for component in self._package.components if component.kind == "reactor_vessel"]
        if not vessels:
            self._primary_loop_reason = "no component of kind 'reactor_vessel' exists, so the primary loop has no entry point"
            return None
        entry = sorted(vessels)[0]

        eligible = [
            component.tag
            for component in self._package.components
            if component.kind in PRIMARY_LOOP_KINDS and component.system_id in PRIMARY_LOOP_SYSTEMS
        ]
        if entry not in eligible:
            eligible.append(entry)
        sub: nx.MultiDiGraph = self._graph.subgraph(eligible)

        exchangers = sorted(
            component.tag
            for component in self._package.components
            if component.kind in _HEAT_EXCHANGER_KINDS and component.system_id in PRIMARY_LOOP_SYSTEMS
        )
        if not exchangers:
            self._primary_loop_reason = (
                "no primary heat exchanger was found (kind in "
                f"{sorted(_HEAT_EXCHANGER_KINDS)} and system in {sorted(PRIMARY_LOOP_SYSTEMS)})"
            )
            return None

        failures: list[str] = []
        for exchanger in exchangers:
            try:
                forward: list[str] = nx.shortest_path(sub, entry, exchanger)  # type: ignore[assignment]
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                failures.append(f"no path {entry} -> {exchanger}")
                continue
            try:
                back: list[str] = nx.shortest_path(sub, exchanger, entry)  # type: ignore[assignment]
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                failures.append(f"no return path {exchanger} -> {entry}")
                continue
            if set(forward[1:-1]) & set(back[1:-1]):
                failures.append(f"paths through {exchanger} share an intermediate component, so they are not a simple cycle")
                continue
            ordered = tuple(forward + back[1:-1])
            return PrimaryLoopCycle(tags=ordered, interface_tags=self._edge_tags_along(ordered))

        self._primary_loop_reason = "the primary loop is not a closed cycle: " + "; ".join(failures)
        return None

    def primary_loop_flow_order(self) -> list[ComponentSpec]:
        """Every component on the primary loop, in flow order. Empty when there is no cycle."""
        cycle = self.primary_loop_cycle()
        if cycle is None:
            return []
        return [self.component(tag) for tag in cycle.tags]

    def _edge_tags_along(self, ordered: Sequence[str]) -> tuple[str, ...]:
        tags: list[str] = []
        for index, source in enumerate(ordered):
            target = ordered[(index + 1) % len(ordered)]
            candidates = sorted(
                data["interface"].tag for _, _, data in self._graph.out_edges(source, data=True) if data["interface"].target_tag == target
            )
            if candidates:
                tags.append(candidates[0])
        return tuple(tags)

    # -- integrity --------------------------------------------------------- #

    def orphans(self) -> set[str]:
        """Component tags with no interface at all."""
        return orphan_component_tags(self._package)

    def dangling(self) -> list[DanglingEndpoint]:
        """Interface endpoints that do not resolve to a component."""
        return dangling_endpoints(self._package)

    def connected_components(self) -> list[frozenset[str]]:
        """Weakly connected components, largest first then lexicographically by lowest tag."""
        islands = [frozenset(island) for island in nx.weakly_connected_components(self._graph)]
        return sorted(islands, key=lambda island: (-len(island), min(island)))

    def validate(self) -> list[str]:
        """Human-readable problems with this topology. An empty list means the graph is sound."""
        problems: list[str] = []

        component_list = [component.tag for component in self._package.components]
        duplicates = sorted({tag for tag in component_list if component_list.count(tag) > 1})
        if duplicates:
            problems.append(f"duplicate component tags: {duplicates}")

        interface_list = [interface.tag for interface in self._package.interfaces]
        duplicate_interfaces = sorted({tag for tag in interface_list if interface_list.count(tag) > 1})
        if duplicate_interfaces:
            problems.append(f"duplicate interface tags: {duplicate_interfaces}")

        for endpoint in self.dangling():
            problems.append(f"dangling interface endpoint: {endpoint}")

        orphans = sorted(self.orphans())
        if orphans:
            problems.append(f"{len(orphans)} component(s) have no interface and are unreachable: {orphans}")

        if self._package.components:
            islands = self.connected_components()
            if len(islands) > 1:
                summary = ", ".join(f"{len(island)} node(s) starting at {min(island)}" for island in islands[1:6])
                problems.append(f"the graph splits into {len(islands)} disconnected islands: {summary}")

        if self.primary_loop_cycle() is None:
            problems.append(self._primary_loop_reason)

        return problems

    def require_valid(self) -> None:
        """Raise :class:`TopologyValidationError` if :meth:`validate` reports anything."""
        problems = self.validate()
        if problems:
            joined = "\n  - ".join(problems)
            raise TopologyValidationError(f"plant topology for variant {self._package.variant_id!r} is not sound:\n  - {joined}")


@dataclass(frozen=True)
class TopologyBuilder:
    """Builds a :class:`PlantTopology` from a :class:`PlantDesignPackage`.

    Construction is tolerant: a package with a dangling endpoint still builds, and the problem is
    reported by :meth:`PlantTopology.validate`. That keeps the builder usable as a diagnostic on a
    broken package. Use :meth:`PlantTopology.require_valid` when soundness must be enforced.
    """

    package: PlantDesignPackage

    def build(self) -> PlantTopology:
        graph: nx.MultiDiGraph = nx.MultiDiGraph()
        for component in self.package.components:
            graph.add_node(
                component.tag,
                component=component,
                kind=component.kind,
                system=component.system_id,
                zone=component.zone,
            )
        known = {component.tag for component in self.package.components}
        for interface in self.package.interfaces:
            if interface.source_tag not in known or interface.target_tag not in known:
                # Dangling endpoints are reported by validate(); adding a phantom node here would
                # hide the problem behind a plausible-looking graph.
                continue
            graph.add_edge(
                interface.source_tag,
                interface.target_tag,
                key=interface.tag,
                interface=interface,
                medium=interface.medium,
                role=interface.role,
                radioactivity_class=interface.radioactivity_class,
            )
        return PlantTopology(self.package, graph)
