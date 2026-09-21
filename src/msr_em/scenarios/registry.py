"""The single canonical scenario library.

Before this module there were three hardcoded scenario libraries that had to be kept in step by
hand: ``simulation.SCENARIO_DESCRIPTIONS`` (7 ids), ``step3_engine.SCENARIO_LIBRARY`` (16) and
``step4_engine.SCENARIO_LIBRARY`` (12). They had already drifted:

* ``planned_load_follow`` was ``family="reactivity_events"`` in step 3 and
  ``family="thermal_hydraulic_events"`` in step 4;
* ``heat_exchanger_tube_leak`` was ``chemical_interaction_events`` in step 3 and
  ``thermal_hydraulic_events`` in step 4;
* ``station_blackout`` was ``category="bdbe"`` in step 3 and ``category="external"`` in step 4.

Those disagreements are not cosmetic. Both engines pick the scenarios they offer by matching
``category`` against :attr:`~msr_scope_v1.models.SafetyBasis.event_categories` and ``family``
against ``scenario_families``, so a scenario was offered or withheld depending on which engine
asked. :class:`ScenarioSpec` resolves each conflict by making ``families`` a *set* — a load-follow
really is both a reactivity and a thermal-hydraulic event — which is a superset of what either
engine accepted, so no scenario that used to be offered stops being offered.

Two further deliberate corrections:

``category`` is restricted to the four NEI 18-04 event classes
    The engines used a fifth value, ``"external"``, as a sentinel meaning "offer this regardless of
    which event classes the user selected". That conflated *how a scenario is initiated* with *how
    likely it is*, and put a value in ``category`` that
    :data:`msr_scope_v1.catalogs.EVENT_CATEGORIES` does not define. The sentinel is now the separate
    :attr:`ScenarioSpec.externally_initiated` flag, and the affected scenarios carry a real event
    class (station blackout and seismic loss of power are both BDBEs).

no scenario asserts a frequency
    :attr:`ScenarioSpec.frequency_per_year` exists because licensing-basis-event work needs it, and
    every spec currently leaves it ``None``. A frequency with a ``sigma`` but no ``source`` is a
    :class:`ValueError`, so the ``1.1e5/sqrt(N)`` pattern this codebase used elsewhere cannot be
    reproduced here. Populating these values is a cited-data task, not a synthesis task.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from msr_scope_v1.catalogs import EVENT_CATEGORIES, SCENARIO_FAMILIES

__all__ = [
    "CATEGORIES",
    "ENGINES",
    "FAMILIES",
    "REGISTRY",
    "Engine",
    "ScenarioRegistry",
    "ScenarioSpec",
    "UnknownScenarioError",
]

#: The four NEI 18-04 event classes, taken from the Step 1 catalog so the two cannot drift.
CATEGORIES: frozenset[str] = frozenset(EVENT_CATEGORIES)

#: The seven scenario families, taken from the Step 1 catalog for the same reason.
FAMILIES: frozenset[str] = frozenset(SCENARIO_FAMILIES)

Engine = str

#: Engines that consume scenarios. ``supervisory`` is the reduced-order plant simulator in
#: ``simulation.py``; ``neutronics`` is step 3; ``thermal_hydraulics`` is step 4.
ENGINES: frozenset[Engine] = frozenset({"supervisory", "neutronics", "thermal_hydraulics"})


class UnknownScenarioError(KeyError):
    """Raised by :meth:`ScenarioRegistry.get` for an id that is not registered."""


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    """One scenario, described once for every engine that can run it.

    ``parameters`` maps the name of a knob the scenario responds to onto a one-line description of
    what it does *in this scenario*. It is documentation with a machine-readable shape rather than a
    validation schema: the same field on ``SimulationCaseConfig`` means different things in different
    scenarios (``event_time_s`` is a pump-trip time in one and a heat-sink-loss time in another), and
    recording that is the point. A HAZOP binding uses it to know which knobs are worth varying.

    ``families`` is an ordered tuple rather than a set because the order carries information: the
    first entry is the family the scenario is *primarily* an instance of, which is what the
    single-valued legacy ``meta["family"]`` contract reports. Membership tests use the whole tuple.
    """

    scenario_id: str
    label: str
    description: str
    category: str
    families: tuple[str, ...]
    engines: frozenset[Engine]
    parameters: Mapping[str, str] = field(default_factory=dict)
    externally_initiated: bool = False
    frequency_per_year: float | None = None
    frequency_sigma: float | None = None
    frequency_source: str = ""

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not self.scenario_id or self.scenario_id != self.scenario_id.strip().lower().replace(" ", "_"):
            problems.append(f"scenario_id {self.scenario_id!r} must be lower snake_case")
        if self.category not in CATEGORIES:
            problems.append(f"category {self.category!r} is not one of {sorted(CATEGORIES)}")
        if not self.families:
            problems.append("families must name at least one scenario family")
        if len(set(self.families)) != len(self.families):
            problems.append(f"families {list(self.families)} repeats an entry")
        unknown_families = sorted(set(self.families) - FAMILIES)
        if unknown_families:
            problems.append(f"unknown scenario families {unknown_families}; known: {sorted(FAMILIES)}")
        if not self.engines:
            problems.append("engines must name at least one engine")
        unknown_engines = sorted(self.engines - ENGINES)
        if unknown_engines:
            problems.append(f"unknown engines {unknown_engines}; known: {sorted(ENGINES)}")
        if not self.label:
            problems.append("label must not be empty")
        if not self.description:
            problems.append("description must not be empty")
        if self.frequency_sigma is not None and self.frequency_per_year is None:
            problems.append("frequency_sigma without frequency_per_year is meaningless")
        if self.frequency_per_year is not None and not self.frequency_source:
            problems.append("frequency_per_year requires a non-empty frequency_source: an event frequency nobody can trace is not evidence")
        if self.frequency_per_year is not None and self.frequency_per_year <= 0.0:
            problems.append("frequency_per_year must be positive")
        if problems:
            joined = "; ".join(problems)
            raise ValueError(f"ScenarioSpec {self.scenario_id!r} is not well formed: {joined}")

    @property
    def family(self) -> str:
        """The primary family, for the legacy single-valued ``meta['family']`` contract."""
        return self.families[0]

    @property
    def legacy_category(self) -> str:
        """``"external"`` for an externally initiated scenario, else :attr:`category`.

        Reproduces the sentinel the engines used before this module existed, so the compatibility
        dictionaries they still expose behave exactly as they did.
        """
        return "external" if self.externally_initiated else self.category

    def applies_to(self, engine: Engine) -> bool:
        return engine in self.engines

    def is_applicable(self, categories: Iterable[str], families: Iterable[str]) -> bool:
        """Whether a scope that selected ``categories`` and ``families`` should be offered this.

        An externally initiated scenario is always applicable: the plant does not get to opt out of
        a seismic event by leaving a checkbox clear.
        """
        if self.externally_initiated:
            return True
        return self.category in set(categories) and bool(set(self.families) & set(families))


def _spec(
    scenario_id: str,
    label: str,
    description: str,
    category: str,
    families: Sequence[str],
    engines: Sequence[Engine],
    parameters: Mapping[str, str] | None = None,
    *,
    externally_initiated: bool = False,
) -> ScenarioSpec:
    return ScenarioSpec(
        scenario_id=scenario_id,
        label=label,
        description=description,
        category=category,
        families=tuple(families),
        engines=frozenset(engines),
        parameters=dict(parameters or {}),
        externally_initiated=externally_initiated,
    )


_REACTIVITY = "reactivity_events"
_THERMAL = "thermal_hydraulic_events"
_SALT = "salt_specific_events"
_CHEMICAL = "chemical_interaction_events"
_OFFGAS = "offgas_radiological_events"
_CONTROLS = "controls_failures"
_EXTERNAL = "external_hazards"

_SUPERVISORY = "supervisory"
_NEUTRONICS = "neutronics"
_THERMAL_HYDRAULICS = "thermal_hydraulics"

_DEMAND = {"demand_final_frac": "Final demanded power fraction the supervisory controller drives toward."}
_EVENT_TIME = {"event_time_s": "Time at which the initiating event is applied."}
_RHO_STEP = {"reactivity_step_pcm": "Magnitude of the inserted reactivity step."}

_SPECS: tuple[ScenarioSpec, ...] = (
    # -- normal operation ---------------------------------------------------- #
    _spec(
        "steady_state",
        "Steady-state hold",
        "Holds the plant near its nominal thermal-hydraulic condition to inspect loop balances and margins.",
        "normal_operation",
        [_THERMAL],
        [_THERMAL_HYDRAULICS],
    ),
    _spec(
        "startup_sequence",
        "Startup sequence",
        "Approach-to-criticality sequence with rod withdrawal, pump ramp-up, and source-range to power-range transition.",
        "normal_operation",
        [_REACTIVITY],
        [_NEUTRONICS],
    ),
    _spec(
        "startup_heatup",
        "Startup heatup",
        "Uses auxiliary heating and gradual flow establishment to warm salts, structures, and freeze-sensitive locations.",
        "normal_operation",
        [_THERMAL, _SALT],
        [_THERMAL_HYDRAULICS],
    ),
    _spec(
        "shutdown_sequence",
        "Shutdown sequence",
        "Controlled shutdown with rod insertion, decay-power follow-on, and optional drain transition.",
        "normal_operation",
        [_REACTIVITY],
        [_NEUTRONICS],
    ),
    _spec(
        "planned_load_follow",
        "Planned load follow",
        "Demanded power is ramped while automatic reactivity control and the coordinated pump and "
        "heat-rejection systems follow the maneuver.",
        "normal_operation",
        [_REACTIVITY, _THERMAL],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _DEMAND,
    ),
    _spec(
        "load_follow_step",
        "Load-follow step",
        "Step change in demanded plant power with automatic control response.",
        "normal_operation",
        [_REACTIVITY, _THERMAL],
        [_SUPERVISORY],
        _DEMAND,
    ),
    _spec(
        "manual_trip",
        "Manual trip",
        "Operator-initiated trip demonstrating safe-state alignment and drain logic where applicable.",
        "normal_operation",
        [_REACTIVITY, _CONTROLS],
        [_SUPERVISORY],
        {"manual_trip_time_s": "Time at which the operator initiates the trip."},
    ),
    _spec(
        "drain_down_demo",
        "Drain-down demonstration",
        "Forced shutdown with protective drain-path opening and drained-state cooling behavior.",
        "normal_operation",
        [_SALT],
        [_SUPERVISORY],
        _EVENT_TIME,
    ),
    _spec(
        "restart_after_freeze",
        "Restart after freeze",
        "Restart heaters and thermal-management paths reopen a partially frozen line so circulation can be restored.",
        "normal_operation",
        [_SALT, _THERMAL],
        [_THERMAL_HYDRAULICS],
    ),
    # -- anticipated operational occurrences --------------------------------- #
    _spec(
        "minor_reactivity_insertion",
        "Minor reactivity insertion",
        "Small positive insertion that should remain within AOO margins.",
        "aoo",
        [_REACTIVITY],
        [_NEUTRONICS],
        _RHO_STEP | _EVENT_TIME,
    ),
    _spec(
        "single_pump_coastdown",
        "Single pump coastdown",
        "One circulating path coasts down, changing precursor residence times and loop flow split while "
        "the plant stays inside an operational-occurrence envelope.",
        "aoo",
        [_THERMAL],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
    ),
    _spec(
        "primary_pump_coastdown",
        "Primary pump coastdown",
        "Primary circulation degrades after the event time and the protection logic must respond.",
        "aoo",
        [_THERMAL],
        [_SUPERVISORY],
        _EVENT_TIME,
    ),
    _spec(
        "offgas_upset",
        "Off-gas upset",
        "Degraded noble-gas stripping and holdup performance with reactivity and source-term impact.",
        "aoo",
        [_SALT, _OFFGAS],
        [_NEUTRONICS],
        _EVENT_TIME,
    ),
    _spec(
        "offgas_failure",
        "Off-gas train failure",
        "Off-gas train fault causes isolation / shutdown behavior while thermal systems continue to respond.",
        "aoo",
        [_SALT, _OFFGAS],
        [_SUPERVISORY],
        _EVENT_TIME,
    ),
    # -- design-basis events ------------------------------------------------- #
    _spec(
        "large_reactivity_insertion",
        "Large reactivity insertion",
        "A DBE-scale insertion challenging shutdown and protective action margins.",
        "dbe",
        [_REACTIVITY],
        [_NEUTRONICS],
        _RHO_STEP | _EVENT_TIME,
    ),
    _spec(
        "reactivity_insertion",
        "Reactivity insertion",
        "A positive reactivity insertion challenges the supervisory and protective control layers.",
        "dbe",
        [_REACTIVITY],
        [_SUPERVISORY],
        _RHO_STEP | _EVENT_TIME,
    ),
    _spec(
        "loss_of_forced_circulation",
        "Loss of forced circulation",
        "All forced primary circulation is lost; power feedback, precursor redistribution and trip "
        "behaviour decide whether natural circulation can carry decay heat.",
        "dbe",
        [_THERMAL],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
    ),
    _spec(
        "loss_of_heat_sink",
        "Loss of heat sink",
        "Ultimate heat rejection degrades, the primary, intermediate and balance-of-plant thermal "
        "inventories heat up together, and protective actions are evaluated.",
        "dbe",
        [_THERMAL],
        [_SUPERVISORY, _NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
    ),
    _spec(
        "heat_exchanger_tube_leak",
        "Heat exchanger tube leak",
        "A heat-exchanger breach admits an ingress and composition disturbance through the tube bundle, "
        "isolating heat-rejection capacity and penalising hydraulic performance.",
        "dbe",
        [_CHEMICAL, _THERMAL],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
    ),
    _spec(
        "freeze_plug_drain_down",
        "Freeze-plug drain-down",
        "The freeze plug warms and the active inventory drains to a passive tank, relocating precursors "
        "to a shutdown geometry where cooldown and re-solidification are tracked.",
        "dbe",
        [_SALT],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
    ),
    _spec(
        "line_plugging",
        "Line plugging / solidification",
        "A cold-leg or transfer-line solidification event reduces flow area, disturbing the flow path and "
        "potentially forcing protective action.",
        "dbe",
        [_SALT],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
    ),
    _spec(
        "gas_injection",
        "Gas injection / bubble transient",
        "Gas-fraction / void disturbance with feedback on reactivity and off-gas behavior.",
        "dbe",
        [_SALT],
        [_NEUTRONICS],
        _EVENT_TIME,
    ),
    # -- beyond design basis -------------------------------------------------- #
    _spec(
        "air_or_moisture_ingress",
        "Air or moisture ingress",
        "Chemically driven upset with oxidation, precipitation, and source-term coupling.",
        "bdbe",
        [_CHEMICAL],
        [_NEUTRONICS],
        _EVENT_TIME,
    ),
    _spec(
        "station_blackout",
        "Station blackout",
        "Loss of offsite power removes pumps and degrades sink performance, challenging natural circulation and passive drain features.",
        "bdbe",
        [_EXTERNAL, _THERMAL],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
        externally_initiated=True,
    ),
    _spec(
        "seismic_loss_of_power",
        "Seismic loss of power",
        "A harsher loss-of-power case with stronger structural transients and degraded hydraulic margins.",
        "bdbe",
        [_EXTERNAL],
        [_NEUTRONICS, _THERMAL_HYDRAULICS],
        _EVENT_TIME,
        externally_initiated=True,
    ),
)


class ScenarioRegistry:
    """An ordered, immutable collection of :class:`ScenarioSpec`.

    Iteration and :meth:`ids` preserve registration order, which is grouped by event class, so a
    generated list of scenarios reads from normal operation through to beyond-design-basis without
    the caller having to sort.
    """

    def __init__(self, specs: Iterable[ScenarioSpec]) -> None:
        self._specs: tuple[ScenarioSpec, ...] = tuple(specs)
        by_id: dict[str, ScenarioSpec] = {}
        for spec in self._specs:
            if spec.scenario_id in by_id:
                raise ValueError(f"duplicate scenario id {spec.scenario_id!r}: ids must be unique to be addressable")
            by_id[spec.scenario_id] = spec
        self._by_id = by_id

    def __len__(self) -> int:
        return len(self._specs)

    def __iter__(self) -> Iterator[ScenarioSpec]:
        return iter(self._specs)

    def __contains__(self, scenario_id: object) -> bool:
        return scenario_id in self._by_id

    def ids(self) -> tuple[str, ...]:
        return tuple(spec.scenario_id for spec in self._specs)

    def get(self, scenario_id: str) -> ScenarioSpec:
        try:
            return self._by_id[scenario_id]
        except KeyError:
            near = [candidate for candidate in self.ids() if candidate.startswith(scenario_id[:4])]
            raise UnknownScenarioError(
                f"unknown scenario id {scenario_id!r}; did you mean one of {near or list(self.ids()[:8])}?"
            ) from None

    def label(self, scenario_id: str) -> str:
        spec = self._by_id.get(scenario_id)
        return spec.label if spec else scenario_id.replace("_", " ").title()

    def description(self, scenario_id: str) -> str:
        spec = self._by_id.get(scenario_id)
        return spec.description if spec else ""

    def for_engine(self, engine: Engine) -> tuple[ScenarioSpec, ...]:
        if engine not in ENGINES:
            raise ValueError(f"unknown engine {engine!r}; known: {sorted(ENGINES)}")
        return tuple(spec for spec in self._specs if spec.applies_to(engine))

    def ids_for_engine(self, engine: Engine) -> list[str]:
        return [spec.scenario_id for spec in self.for_engine(engine)]

    def applicable(
        self,
        engine: Engine,
        categories: Iterable[str],
        families: Iterable[str],
    ) -> list[str]:
        """Scenario ids this engine can run that the given scope selections admit."""
        selected_categories = set(categories)
        selected_families = set(families)
        return [spec.scenario_id for spec in self.for_engine(engine) if spec.is_applicable(selected_categories, selected_families)]

    def by_category(self, category: str) -> tuple[ScenarioSpec, ...]:
        return tuple(spec for spec in self._specs if spec.category == category)

    def by_family(self, family: str) -> tuple[ScenarioSpec, ...]:
        return tuple(spec for spec in self._specs if family in spec.families)

    def legacy_library(self, engine: Engine) -> dict[str, dict[str, str]]:
        """The ``{id: {"category", "family", "label"}}`` shape the engines exposed before P6."""
        return {
            spec.scenario_id: {
                "category": spec.legacy_category,
                "family": spec.family,
                "label": spec.label,
            }
            for spec in self.for_engine(engine)
        }

    def legacy_descriptions(self, engine: Engine) -> dict[str, str]:
        return {spec.scenario_id: spec.description for spec in self.for_engine(engine)}


#: The canonical registry. Import this, never rebuild it.
REGISTRY = ScenarioRegistry(_SPECS)
