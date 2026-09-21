"""The study engine: enumerate applicable deviations and populate them from rule tables.

**What the rule tables are.** Engineering judgement. Every cause, consequence and safeguard string
below was written for this repository by reasoning about a molten-salt loop; none of it was
transcribed from a published HAZOP report, a vendor FMEA, or a licensing submittal. Each
:class:`Deviation` therefore carries a ``basis`` naming which internal table produced it, in exactly
the way ``properties/data/salts.yaml`` marks a number ``source: legacy_reduced_order``. The point of
both mechanisms is the same: "this came from us, not from a source you can check" has to be a
*representable and visible* state, because the alternative — attaching a standard or a report to
content that was not taken from it — is the failure mode this repository exists to prevent.

IEC 61882 is cited as the source of the **method** only: the guideword set, their meanings, and the
guideword-times-parameter procedure (see :mod:`msr_em.hazop.guidewords`). It is not cited on any cause
or consequence, and :data:`BASES` contains no external citation key at all.

**What is deliberately absent.** :attr:`Deviation.computed_consequence` is ``None`` on every deviation
this module produces, and its type says so. Coupling a deviation to a simulation — running
``loss_of_forced_circulation`` in ``step4_engine`` and reporting the peak fuel temperature next to the
``NO FLOW`` row — is a later phase. Until it exists, a consequence here is a *qualitative statement of
what would happen*, never a number. A row reading "fuel temperature rises" is honest; the same row
reading "fuel temperature reaches 812 degC" would be a claim nothing in this module can support.
:attr:`Deviation.severity` is ``None`` for the same reason, and for the same reason
:attr:`~msr_em.scenarios.ScenarioSpec.frequency_per_year` is ``None`` on every registered scenario: a
severity ranking with no consequence calculation behind it is a guess that reads like a result.

**Scenario linkage and the scope gate.** Where a deviation corresponds to a scenario in
:data:`~msr_em.scenarios.REGISTRY`, the rule table names it, so the HAZOP and the simulation library
share one vocabulary. The link is then gated on the declared scope: if the scenario's NEI 18-04 event
class or family is not selected in ``scope.safety_basis``, the link is *withheld and the reason is
recorded* rather than quietly asserted. Under the default scope that suppresses the
``air_or_moisture_ingress`` link, because that scenario is a BDBE and the default scope declares only
``normal_operation``, ``aoo`` and ``dbe``. The deviation still appears — the hazard does not go away
because a checkbox is clear — it simply carries a note saying the plant's own scope does not admit the
matching event class.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from msr_em.hazop.guidewords import (
    METHOD_CITATION_KEY,
    Guideword,
    Parameter,
    applies,
    deviation_phrase,
    guidewords_for,
)
from msr_em.hazop.nodes import HazopNode, MediumClass, NodeOrigin, ParameterBasis, build_hazop_nodes, uncovered_component_tags
from msr_em.models import PlantDesignPackage
from msr_em.scenarios import REGISTRY
from msr_em.topology import TopologyBuilder
from msr_scope_v1 import ScopeV1

__all__ = [
    "BASES",
    "BASIS_GENERIC_TABLE",
    "BASIS_SUBJECT_TABLE",
    "GENERIC_RULES",
    "SEVERITY_VOCABULARY",
    "SUBJECT_RULES",
    "Deviation",
    "DeviationRule",
    "HazopCoverage",
    "HazopStudy",
    "Subject",
    "build_study",
    "deviations_for_node",
    "rule_for",
    "run_hazop",
    "subject_for_node",
]

#: Provenance string for a deviation populated from the subject-specific rule table. The ``:``-prefixed
#: shape mirrors ``citations.py`` keys of ``kind="internal"``: it is a locator into this repository, not
#: a reference to a document.
BASIS_SUBJECT_TABLE = "engineering_judgement:hazop_subject_rule_table_v1"

#: Provenance string for a deviation populated from the parameter/guideword fallback table.
BASIS_GENERIC_TABLE = "engineering_judgement:hazop_generic_rule_table_v1"

#: ``basis -> what that basis actually means``. No entry here names an external standard or report,
#: which is the property :func:`tests.test_hazop` asserts.
BASES: Mapping[str, str] = {
    BASIS_SUBJECT_TABLE: (
        "Cause/consequence/safeguard text written for this repository for a specific equipment subject, "
        "parameter and guideword. Engineering judgement, not transcribed from any external source. "
        "Locator: SUBJECT_RULES in msr_em/hazop/engine.py."
    ),
    BASIS_GENERIC_TABLE: (
        "Cause/consequence/safeguard text written for this repository for a parameter and guideword with "
        "no subject-specific entry, so it is stated at the level of 'any salt-wetted node'. Engineering "
        "judgement. Locator: GENERIC_RULES in msr_em/hazop/engine.py."
    ),
}

#: The only severity words a deviation may carry. Nothing in this module assigns one — see the module
#: docstring — but a later pass that computes a consequence needs a fixed vocabulary to assign from,
#: and defining it here stops that pass inventing one per caller.
SEVERITY_VOCABULARY: frozenset[str] = frozenset({"negligible", "marginal", "serious", "severe"})


class Subject(StrEnum):
    """The equipment archetype a node is treated as for rule lookup.

    Rule tables keyed on ``ComponentSpec.kind`` directly would need an entry per synthesiser kind
    string and would go stale the moment a kind is renamed. Collapsing kinds onto a small archetype set
    keeps the tables reviewable: there are five interesting things that can be said about *a pump*, and
    saying them once is better than saying them three times for ``primary_pump``, ``secondary_pump`` and
    ``pump``.
    """

    VESSEL = "vessel"
    PUMP = "pump"
    HEAT_EXCHANGER = "heat_exchanger"
    PIPING = "piping"
    VALVE = "valve"
    TANK = "tank"
    FREEZE_PLUG = "freeze_plug"
    GAS_SYSTEM = "gas_system"
    GENERIC = "generic"


_KIND_SUBJECT: Mapping[str, Subject] = {
    "reactor_vessel": Subject.VESSEL,
    "primary_pump": Subject.PUMP,
    "secondary_pump": Subject.PUMP,
    "pump": Subject.PUMP,
    "primary_hx": Subject.HEAT_EXCHANGER,
    "heat_exchanger": Subject.HEAT_EXCHANGER,
    "piping": Subject.PIPING,
    "pipe_segment": Subject.PIPING,
    "isolation_valve": Subject.VALVE,
    "control_valve": Subject.VALVE,
    "check_valve": Subject.VALVE,
    "expansion_tank": Subject.TANK,
    "drain_tank": Subject.TANK,
    "freeze_plug": Subject.FREEZE_PLUG,
    "cover_gas_vessel": Subject.GAS_SYSTEM,
    "offgas_holdup": Subject.GAS_SYSTEM,
}

_MEDIUM_SUBJECT: Mapping[MediumClass, Subject] = {
    MediumClass.FUEL_OR_COOLANT_SALT: Subject.PIPING,
    MediumClass.HEAT_OR_SERVICE: Subject.PIPING,
    MediumClass.COVER_OR_OFFGAS: Subject.GAS_SYSTEM,
}


@dataclass(frozen=True, slots=True)
class DeviationRule:
    """The engineering-judgement content for one deviation.

    ``safeguards`` may legitimately be empty. A deviation with a credible cause, a real consequence and
    nothing protecting against it is the most valuable single row a HAZOP produces, so the empty tuple
    has to be representable; :attr:`HazopCoverage.deviations_without_safeguards` counts them.
    """

    causes: tuple[str, ...]
    consequences: tuple[str, ...]
    safeguards: tuple[str, ...] = ()
    scenario_id: str | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.causes:
            raise ValueError("a DeviationRule must state at least one cause; a deviation with no credible cause should not be tabulated")
        if not self.consequences:
            raise ValueError("a DeviationRule must state at least one consequence")


@dataclass(frozen=True, slots=True)
class Deviation:
    """One worksheet row: a node, a parameter, a guideword, and what the team concluded.

    ``computed_consequence`` is typed ``None``, not ``float | None``. That is not an oversight and it is
    not a placeholder waiting for a default — the annotation is the interface contract saying *this
    module cannot produce a number here*. Simulation coupling (running the linked
    :class:`~msr_em.scenarios.ScenarioSpec` and reporting a peak temperature, a dose, or a margin) is a
    later phase. Widening the annotation is the change that phase will make, and until it does, a
    reader of a rendered matrix can see that every computed-consequence cell is empty for a structural
    reason rather than because nobody filled it in.

    ``severity`` is ``None`` for every deviation this module produces. If a later pass sets it, it must
    come from :data:`SEVERITY_VOCABULARY` *and* carry a note saying what computation supports it; both
    are enforced in :meth:`__post_init__`.
    """

    node_id: str
    node_label: str
    parameter: Parameter
    guideword: Guideword
    statement: str
    causes: tuple[str, ...]
    consequences: tuple[str, ...]
    safeguards: tuple[str, ...]
    basis: str
    subject: Subject
    scenario_id: str | None = None
    severity: str | None = None
    computed_consequence: None = None
    notes: str = ""

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not applies(self.parameter, self.guideword):
            problems.append(
                f"guideword {self.guideword.value!r} does not apply to parameter {self.parameter.value!r}; "
                "see APPLICABILITY in msr_em.hazop.guidewords"
            )
        if not self.statement:
            problems.append("statement must not be empty")
        if not self.basis:
            problems.append("basis must not be empty: a deviation whose provenance is unrecorded is not reviewable")
        if self.basis not in BASES:
            problems.append(f"basis {self.basis!r} is not registered in BASES; known: {sorted(BASES)}")
        if not self.causes:
            problems.append("causes must not be empty")
        if not self.consequences:
            problems.append("consequences must not be empty")
        if self.scenario_id is not None and self.scenario_id not in REGISTRY:
            problems.append(f"scenario_id {self.scenario_id!r} is not in the scenario registry")
        if self.severity is not None:
            if self.severity not in SEVERITY_VOCABULARY:
                problems.append(f"severity {self.severity!r} is not one of {sorted(SEVERITY_VOCABULARY)}")
            if not self.notes:
                problems.append(
                    "severity requires a non-empty notes field naming what supports it: an unexplained severity "
                    "ranking is a guess that reads like a result"
                )
        if problems:
            raise ValueError(
                f"Deviation {self.node_id!r}/{self.parameter.value}/{self.guideword.value} is not well formed: {'; '.join(problems)}"
            )

    @property
    def deviation_id(self) -> str:
        """Stable identifier, unique within a study because a node examines each pair at most once."""
        return f"{self.node_id}:{self.parameter.value}:{self.guideword.value}"

    @property
    def has_safeguard(self) -> bool:
        """False when nothing was identified as protecting against this deviation."""
        return bool(self.safeguards)


def _rule(
    causes: Sequence[str],
    consequences: Sequence[str],
    safeguards: Sequence[str] = (),
    scenario_id: str | None = None,
    notes: str = "",
) -> DeviationRule:
    return DeviationRule(
        causes=tuple(causes),
        consequences=tuple(consequences),
        safeguards=tuple(safeguards),
        scenario_id=scenario_id,
        notes=notes,
    )


_P = Parameter
_G = Guideword

#: The fallback rule table: one entry for every applicable ``(parameter, guideword)`` pair.
#:
#: Stated at the level of "any salt-wetted node in this plant", which is why the text talks about the
#: liquidus, the cover gas and delayed-neutron precursors and not about a specific tag. Completeness is
#: enforced at import by :func:`_check_rule_tables`, so no applicable pair can produce an empty row —
#: a blank cause cell in a HAZOP worksheet reads as "examined, nothing found", and that is precisely the
#: misreading this table exists to prevent.
GENERIC_RULES: Mapping[tuple[Parameter, Guideword], DeviationRule] = {
    # -- FLOW ----------------------------------------------------------------------------------- #
    (_P.FLOW, _G.NO): _rule(
        [
            "loss of motive power to the circulating pump",
            "complete blockage of the flow path by solidified salt",
            "valve closed in error or an actuator failing to the closed position",
            "pump mechanical failure, or loss of suction through gas binding",
        ],
        [
            "convective heat removal from the fissioning inventory stops while decay heat continues",
            "delayed-neutron precursors stop being swept out of the core, returning positive reactivity",
            "stagnant salt in the coldest part of the circuit cools toward the liquidus and can plug the path",
        ],
        [
            "low-flow trip on the primary flow instrumentation",
            "natural-circulation path sized to carry decay heat",
            "passive drain to a subcritical, coolable tank",
            "trace heating on lines that can stagnate",
        ],
        "loss_of_forced_circulation",
    ),
    (_P.FLOW, _G.MORE): _rule(
        [
            "pump overspeed or a speed-control fault",
            "flow-control element failing open",
            "a parallel path isolated, diverting its share into this one",
        ],
        [
            "flow-accelerated corrosion and erosion of salt-wetted surfaces raise the long-term leak probability",
            "colder core outlet inserts positive reactivity through the negative temperature coefficient",
            "higher pressure drop and mechanical load on the circuit",
        ],
        ["pump speed limit in the drive", "flow instrumentation and high-flow alarm", "fixed hydraulic trim in the circuit"],
    ),
    (_P.FLOW, _G.LESS): _rule(
        [
            "pump degradation, coastdown, or reduced drive frequency",
            "partial flow-area loss from local solidification or deposited corrosion product",
            "gas entrainment reducing developed head",
        ],
        [
            "core outlet temperature rises and margin to the high-temperature trip is eaten up",
            "heat-exchanger duty falls, so the whole circuit drifts up in temperature",
            "reduced sweep of precursors returns some positive reactivity",
        ],
        ["low-flow alarm ahead of the trip", "pump differential-pressure monitoring", "high-temperature trip as a backstop"],
        "primary_pump_coastdown",
    ),
    (_P.FLOW, _G.AS_WELL_AS): _rule(
        [
            "cover gas drawn into the stream through a low level or a vortex at a free surface",
            "gas generated or released from solution at a low-pressure point",
            "leakage from a higher-pressure gas boundary into the salt",
        ],
        [
            "voidage in a fuel-bearing stream perturbs reactivity directly",
            "pump head collapses and flow becomes unstable",
            "heat-transfer surfaces are locally blanketed, raising metal temperature",
        ],
        ["free-surface level control", "gas separation upstream of the pump suction", "off-gas system capacity for the released volume"],
        "gas_injection",
    ),
    (_P.FLOW, _G.REVERSE): _rule(
        [
            "loss of pump head with an elevation or density difference driving back-flow",
            "a parallel circuit developing higher head",
            "non-return device failing to seat",
        ],
        [
            "hot salt is driven into equipment designed for the cold leg, producing thermal shock",
            "fuel-bearing inventory is relocated into a geometry outside the analysed set",
            "instrumentation that assumes a flow direction reads meaninglessly during the event",
        ],
        ["non-return device in the affected leg", "circuit layout that makes reverse flow hydraulically unfavourable"],
        "loss_of_forced_circulation",
    ),
    (_P.FLOW, _G.OTHER_THAN): _rule(
        [
            "incorrect valve lineup routing the stream through a cross-connect",
            "transfer initiated to the wrong receiving tank",
            "a boundary failure opening a path that was not part of the design intent",
        ],
        [
            "fuel-bearing salt enters a system classified clean, defeating the functional-containment argument",
            "inventory accumulates in a geometry whose criticality was never analysed",
            "the intended destination is starved while the fault is undetected",
        ],
        [
            "double isolation on cross-connects",
            "independent lineup verification before a transfer",
            "activity monitoring on clean-side systems",
        ],
    ),
    (_P.FLOW, _G.EARLY): _rule(
        [
            "an automatic start permissive satisfied earlier than the sequence intended",
            "operator action ahead of the procedure step",
        ],
        [
            "salt is admitted to a line that has not reached temperature and freezes in it",
            "the receiving equipment is thermally shocked",
        ],
        ["line-temperature permissive on admitting flow", "sequenced interlocks between heat-up and fill"],
    ),
    (_P.FLOW, _G.LATE): _rule(
        [
            "delayed pump start after a demand",
            "slow onset of natural circulation after forced flow is lost",
        ],
        [
            "a local temperature peak develops before circulation redistributes the heat",
            "decay-heat removal is delayed, raising the peak inventory temperature",
        ],
        ["sequence timers with alarms on non-completion", "high-temperature trip independent of the flow sequence"],
    ),
    (_P.FLOW, _G.BEFORE): _rule(
        [
            "flow established before the preceding step (heat-up, cover-gas establishment, or instrument alignment) completed",
        ],
        [
            "solidification in a line that was not yet warm, blocking the path",
            "gas ingress or inventory displacement because the receiving space was not conditioned",
        ],
        ["hard permissives ordering heat-up before fill", "procedure step confirmation before the next step is enabled"],
    ),
    (_P.FLOW, _G.AFTER): _rule(
        [
            "flow established only after a later step that depended on it had already started",
        ],
        [
            "the dependent step runs without its heat sink or its inventory, so its own limits are challenged",
            "thermal cycling of components that were held at an intermediate condition",
        ],
        ["step-completion interlocks", "alarm on a step running without its precondition"],
    ),
    # -- TEMPERATURE ---------------------------------------------------------------------------- #
    (_P.TEMPERATURE, _G.MORE): _rule(
        [
            "heat rejection degraded at the ultimate sink",
            "reduced circulation with power unchanged",
            "power above the value the heat-removal path was aligned for",
            "fouled or partially bypassed heat-transfer surface",
        ],
        [
            "structural alloy creep and corrosion rates rise, consuming design life rather than failing visibly",
            "volatile fission-product release from the salt increases, loading the off-gas system",
            "margin to the salt boiling point and to the high-temperature trip is reduced",
        ],
        ["high-temperature trip", "diverse decay-heat removal path", "drain to a passively cooled tank"],
        "loss_of_heat_sink",
    ),
    (_P.TEMPERATURE, _G.LESS): _rule(
        [
            "excess heat removal, for example an over-cooled secondary or a radiator damper failing open",
            "loss of trace heating on a line with low flow",
            "ambient heat loss from a stagnant or drained section",
        ],
        [
            "salt approaches its liquidus and begins to solidify, reducing or blocking flow area",
            "the negative temperature coefficient inserts positive reactivity as the inventory cools",
            "differential contraction loads the structure at the cold spot",
        ],
        [
            "low-temperature alarm referenced to the liquidus, not to a round number",
            "redundant trace heating",
            "minimum secondary-temperature control",
        ],
        "line_plugging",
    ),
    (_P.TEMPERATURE, _G.EARLY): _rule(
        [
            "heat-up or trace heating energised ahead of the scheduled step",
        ],
        [
            "unnecessary thermal cycling of the boundary, which is a fatigue contributor rather than an immediate hazard",
            "components held hot without flow for longer than analysed",
        ],
        ["schedule interlocks on heater energisation", "metal-temperature monitoring during heat-up"],
    ),
    (_P.TEMPERATURE, _G.LATE): _rule(
        [
            "heat-up started late, or the ramp is slower than the procedure assumed",
        ],
        [
            "a subsequent fill or transfer occurs into metal that is still below the liquidus and the salt freezes",
            "the plant is held in a partially conditioned state where trace heating is the only protection",
        ],
        ["temperature permissive on the next sequence step", "alarm when a heat-up ramp falls behind schedule"],
    ),
    # -- PRESSURE ------------------------------------------------------------------------------- #
    (_P.PRESSURE, _G.NO): _rule(
        [
            "loss of the cover-gas supply",
            "a breach of the gas boundary to the cell atmosphere",
            "isolation of the pressure-control path",
        ],
        [
            "the inert blanket is lost, so air and moisture can reach the salt and shift its redox state",
            "the basis for level and inventory indication is lost",
            "pump suction conditions degrade toward cavitation",
        ],
        [
            "cover-gas pressure control with low-pressure alarm",
            "non-return protection on the supply",
            "moisture and oxygen monitoring in the cell",
        ],
    ),
    (_P.PRESSURE, _G.MORE): _rule(
        [
            "gas addition with the relief path isolated",
            "thermal expansion into a closed volume",
            "blockage in the off-gas path downstream",
        ],
        [
            "a low-pressure functional-containment boundary is overstressed, which is a release path rather than a rupture",
            "relief devices lift and discharge activity to a monitored or unmonitored space",
            "salt is forced along a path it was not intended to take",
        ],
        [
            "relief device sized for the credible addition rate",
            "pressure control with high-pressure alarm",
            "off-gas differential-pressure monitoring",
        ],
    ),
    (_P.PRESSURE, _G.LESS): _rule(
        [
            "partial loss of gas supply",
            "a small leak in the gas boundary",
            "contraction on cooldown without makeup",
        ],
        [
            "margin against air and moisture ingress is reduced",
            "pump suction margin is reduced",
            "pressure-referenced level indication reads in error",
        ],
        ["pressure control with low-pressure alarm", "makeup capacity for the credible leak rate"],
    ),
    (_P.PRESSURE, _G.REVERSE): _rule(
        [
            "the differential across a two-fluid boundary inverts because one side depressurises or the other is over-pressurised",
        ],
        [
            "a leak that the design assumed would flow from clean to active flows the other way, carrying activity into a clean system",
            "leak detection arranged for one direction does not see the event",
        ],
        [
            "designed pressure hierarchy keeping the active side lower",
            "differential-pressure monitoring across the boundary",
            "activity monitoring on the clean side",
        ],
    ),
    # -- LEVEL ---------------------------------------------------------------------------------- #
    (_P.LEVEL, _G.NO): _rule(
        [
            "inventory lost through an inadvertently opened drain path",
            "a breach of the salt boundary",
            "transfer out without makeup",
        ],
        [
            "the fissioning or heat-transferring inventory is no longer where the heat-removal geometry assumes it is",
            "gas enters the circulation path and flow is lost",
            "salt relocates to a space whose criticality and cooling were not analysed",
        ],
        ["independent level instrumentation", "drain-path isolation with position indication", "inventory accounting across transfers"],
    ),
    (_P.LEVEL, _G.MORE): _rule(
        [
            "over-addition during makeup or batch transfer",
            "thermal expansion of the inventory",
            "gas displaced into the liquid space",
        ],
        [
            "salt is carried into the cover-gas or off-gas path and solidifies there as it cools",
            "the free surface needed for gas separation is lost",
            "inventory increase changes reactivity in a fuel-bearing vessel",
        ],
        ["level control with high-level alarm", "overflow to a receiving tank", "batch-size limits on makeup"],
    ),
    (_P.LEVEL, _G.LESS): _rule(
        [
            "leakage",
            "contraction on cooldown",
            "transfer out of the node",
        ],
        [
            "thermal inertia and heat-removal margin are reduced",
            "gas entrainment becomes likely at the outlet",
            "reactivity changes with the reduced fuel-bearing inventory",
        ],
        ["level instrumentation with low-level alarm", "makeup capability", "leak detection in the cell"],
    ),
    # -- COMPOSITION ---------------------------------------------------------------------------- #
    (_P.COMPOSITION, _G.MORE): _rule(
        [
            "over-addition of a redox agent or of fissile material during makeup",
            "accumulation of corrosion product without removal",
        ],
        [
            "redox potential moves away from its control band and corrosion or plating behaviour changes",
            "reactivity increases if the over-added species is fissile",
            "solubility limits are approached and precipitation becomes possible",
        ],
        [
            "sampling with analysis before and after an addition",
            "batch accounting on every addition",
            "administrative limits on addition size",
        ],
    ),
    (_P.COMPOSITION, _G.LESS): _rule(
        [
            "depletion of the redox buffer by ingress or by burnup",
            "loss of a constituent to plating or deposition",
        ],
        [
            "the salt becomes more oxidising and attacks the structural alloy, which is invisible until it is a leak",
            "reactivity falls and control margin is consumed compensating for it",
        ],
        ["periodic sampling", "redox control additions from the chemistry skid", "corrosion coupon surveillance"],
    ),
    (_P.COMPOSITION, _G.AS_WELL_AS): _rule(
        [
            "air or moisture ingress through a degraded gas boundary or during maintenance",
            "in-leakage of a second process fluid through a failed two-fluid boundary",
        ],
        [
            "oxide and hydrofluoric species form and attack the structural alloy",
            "fuel-bearing species precipitate, relocating fissile material out of the analysed distribution",
            "off-gas loading rises and the release path is challenged",
        ],
        ["cover-gas integrity and pressure hierarchy", "moisture and oxygen monitoring", "isolation of the affected boundary"],
        "air_or_moisture_ingress",
    ),
    (_P.COMPOSITION, _G.PART_OF): _rule(
        [
            "precipitation or phase separation of one constituent",
            "incomplete off-gas stripping leaving noble gases in the salt",
            "local composition gradients where mixing is poor",
        ],
        [
            "local fissile concentration moves outside the analysed range",
            "deposits restrict flow area and degrade heat transfer",
            "the retained source term differs from the one the release analysis assumed",
        ],
        ["temperature held above the liquidus everywhere", "off-gas performance monitoring", "sampling at more than one location"],
        "offgas_upset",
    ),
    (_P.COMPOSITION, _G.OTHER_THAN): _rule(
        [
            "the wrong salt batch or the wrong service fluid admitted to the node",
            "a substitution error during makeup or maintenance",
        ],
        [
            "liquidus, heat capacity and viscosity all move outside the design basis simultaneously, so every other analysis is invalidated",
            "chemical incompatibility with the structural alloy or with the resident salt",
        ],
        [
            "receipt inspection and batch certification",
            "distinct connections for incompatible services",
            "analysis before admitting a batch",
        ],
    ),
    # -- REACTIVITY ----------------------------------------------------------------------------- #
    (_P.REACTIVITY, _G.NO): _rule(
        [
            "a control element fails to move on demand",
            "the drive loses power or its linkage fails",
        ],
        [
            "the demanded reactivity change does not occur, so a shutdown or manoeuvre demand is unmet",
            "reliance falls entirely on the diverse shutdown means",
        ],
        ["diverse shutdown by inventory drain", "element position indication with demand comparison", "periodic drop testing"],
    ),
    (_P.REACTIVITY, _G.MORE): _rule(
        [
            "arrival of a cold slug at the core after a flow or temperature disturbance",
            "return of delayed-neutron precursors as flow is re-established or lost",
            "control element withdrawal in error, or void collapse",
        ],
        [
            "power rises faster than the heat-removal path can follow",
            "fuel temperature rises and the negative temperature coefficient is the first thing resisting the excursion",
            "protection system actuation is demanded, and the margin to its setpoint decides the peak",
        ],
        [
            "high-power and high-temperature trips",
            "rate limits on control element withdrawal",
            "negative temperature coefficient as an inherent response",
        ],
        "reactivity_insertion",
    ),
    (_P.REACTIVITY, _G.LESS): _rule(
        [
            "inventory heating up through the negative temperature coefficient",
            "voidage in the fuel-bearing region",
            "loss of moderator geometry or fissile depletion",
        ],
        [
            "power falls below demand and an unplanned shutdown may follow",
            "thermal cycling of the boundary as the plant is recovered",
        ],
        ["automatic reactivity control within its authority", "power instrumentation with deviation alarm"],
    ),
    (_P.REACTIVITY, _G.EARLY): _rule(
        [
            "approach to criticality begun ahead of the scheduled point in the startup sequence",
        ],
        [
            "criticality is reached before the flow and heat-removal path are fully established",
            "source-range instrumentation may not yet be in its valid range, so the approach is less observable",
        ],
        [
            "criticality permissives on flow and temperature",
            "source-range count-rate permissive",
            "prescribed withdrawal increments with hold periods",
        ],
        "minor_reactivity_insertion",
    ),
    (_P.REACTIVITY, _G.LATE): _rule(
        [
            "insertion on a shutdown demand delayed by drive, logic, or latching behaviour",
        ],
        [
            "the overpower or overtemperature condition persists longer, raising the peak",
            "the acceptance criterion may be exceeded even though the action eventually succeeds",
        ],
        ["response-time surveillance on the protection channel", "drain path as a time-independent backstop"],
    ),
    (_P.REACTIVITY, _G.BEFORE): _rule(
        [
            "criticality achieved before forced circulation or heat rejection is aligned",
        ],
        [
            "there is no heat-removal path at power, so temperature rises until an inherent feedback or a trip stops it",
        ],
        ["permissive interlocks ordering circulation before reactivity addition", "independent verification of plant alignment"],
    ),
    (_P.REACTIVITY, _G.AFTER): _rule(
        [
            "the reactivity action occurs after a limit has already been reached rather than before",
        ],
        [
            "an acceptance criterion is exceeded before the protective action takes effect",
        ],
        ["setpoint margin chosen for the actuation delay", "diverse and faster-acting protective means"],
    ),
    # -- POWER ---------------------------------------------------------------------------------- #
    (_P.POWER, _G.NO): _rule(
        [
            "loss of offsite power",
            "breaker trip, cable fault, or switchgear failure",
            "loss of the backing supply during maintenance",
        ],
        [
            "circulating pumps stop, so forced heat removal is lost",
            "trace heating stops and freeze-sensitive lines begin cooling toward the liquidus",
            "actively cooled features fail in whichever direction they were designed to fail, and instrumentation is lost unless it is UPS-backed",
        ],
        ["UPS-backed instrumentation and protection", "diverse or backup supply", "fail-safe passive drain and natural circulation"],
        "station_blackout",
    ),
    (_P.POWER, _G.MORE): _rule(
        [
            "over-voltage or a supply transient",
            "regulator or tap-changer fault",
        ],
        [
            "drives and motors are damaged, so the function they served is lost rather than degraded",
            "trace heaters overheat locally",
        ],
        ["protective relaying and surge protection", "heater over-temperature cutout"],
    ),
    (_P.POWER, _G.LESS): _rule(
        [
            "under-voltage or a brown-out on the supplying bus",
            "excessive load on a shared supply",
        ],
        [
            "pump speed and therefore flow fall without a clean trip signal, which is harder to detect than a full loss",
            "trace-heating output falls and freeze margin is quietly eroded",
        ],
        [
            "under-voltage relaying that produces a definite trip",
            "load shedding",
            "flow and temperature instrumentation independent of the supply",
        ],
    ),
    (_P.POWER, _G.OTHER_THAN): _rule(
        [
            "incorrect phase rotation or frequency after a supply change or a maintenance error",
            "connection to the wrong supply source",
        ],
        [
            "a motor runs in the wrong direction, producing reverse or zero net flow while appearing energised",
            "drives trip on supply quality, giving an unexpected loss of function",
        ],
        [
            "phase-rotation checks after any supply work",
            "drive supply-quality monitoring",
            "flow indication that is independent of motor status",
        ],
    ),
    # -- PHASE ---------------------------------------------------------------------------------- #
    (_P.PHASE, _G.AS_WELL_AS): _rule(
        [
            "a local cold spot at an uninsulated support, penetration, or instrument tap",
            "solid forming at a wall while the bulk remains molten",
        ],
        [
            "flow area is reduced where the solid forms and the local heat-transfer behaviour changes",
            "the frozen region grows if the cause persists, ending in a full blockage",
            "instrument lines block and the affected measurement silently stops being valid",
        ],
        [
            "trace heating with redundancy at cold spots",
            "surface-temperature mapping during commissioning",
            "insulation and support design that avoids thermal short circuits",
        ],
        "line_plugging",
    ),
    (_P.PHASE, _G.PART_OF): _rule(
        [
            "partial solidification across a section following a temperature excursion",
            "a partial drain leaving a void above a retained heel",
        ],
        [
            "flow is restricted rather than stopped, so the deviation is harder to detect than a full plug",
            "thermal stress concentrates at the solid-liquid front",
            "retained inventory sits in a geometry outside the one analysed",
        ],
        ["low-temperature alarms referenced to the liquidus", "trace heating along the whole freeze-sensitive length"],
        "line_plugging",
    ),
    (_P.PHASE, _G.OTHER_THAN): _rule(
        [
            "a complete solid plug where liquid was intended",
            "gas displacing the liquid inventory in the node",
        ],
        [
            "the flow path is lost and pressure is no longer transmitted as the design assumed",
            "salt trapped between two plugs over-pressurises the section as it is reheated",
            "heat removal from whatever the node was cooling stops",
        ],
        [
            "redundant trace heating with independent power",
            "relief protection for sections that can be isolated by plugs",
            "layout that minimises freeze-susceptible dead legs",
        ],
        "line_plugging",
    ),
    (_P.PHASE, _G.EARLY): _rule(
        [
            "a freeze plug or cooled section warms and melts before any demand, through a heat-load increase or loss of its cooling",
        ],
        [
            "inventory relocates when there was no demand for it to, terminating operation and putting salt in the drain geometry",
            "the plant is left in a state whose recovery requires re-melting and refilling",
        ],
        [
            "cooling-supply monitoring on the plug with alarm",
            "drain-tank readiness at all times",
            "plug design margin against the credible heat load",
        ],
        "freeze_plug_drain_down",
    ),
    (_P.PHASE, _G.LATE): _rule(
        [
            "a freeze plug or thermal actuator melts later than the protective function assumed",
        ],
        [
            "the protective relocation is delayed while temperature continues to rise",
            "the acceptance criterion the drain was credited with meeting may be exceeded",
        ],
        [
            "diverse and actively actuated drain path",
            "plug melt-time qualification testing",
            "high-temperature trip independent of the drain",
        ],
    ),
    (_P.PHASE, _G.BEFORE): _rule(
        [
            "solidification occurs before a transfer or drain has completed",
            "fill begins before the section reached its minimum temperature",
        ],
        [
            "the transfer path blocks with inventory partway along it, stranding salt outside any analysed geometry",
            "recovery requires re-melting a line that may no longer have a working heater",
        ],
        [
            "trace heating on drain and transfer lines held on during the operation",
            "minimum-temperature permissive before a transfer starts",
        ],
    ),
    (_P.PHASE, _G.AFTER): _rule(
        [
            "thawing completes only after the step that needed flow had begun",
        ],
        [
            "the dependent operation runs without its flow path, so its own limits are challenged",
            "repeated heat-up and cooldown cycles accumulate fatigue in the boundary",
        ],
        ["temperature permissive on the dependent step", "alarm when a thaw does not complete within its expected time"],
    ),
}

#: Subject-specific overrides, consulted before :data:`GENERIC_RULES`.
#:
#: Deliberately sparse. An override earns its place only when the equipment archetype changes the
#: *answer*, not merely the wording — a tube breach in a heat exchanger has a named scenario and a
#: named detection method that "ingress at any node" does not, and a freeze plug melting early is the
#: designed protective action rather than a fault. Everywhere else the generic text is what a team would
#: actually say, and duplicating it per subject would create two places to update and one to forget.
SUBJECT_RULES: Mapping[tuple[Subject, Parameter, Guideword], DeviationRule] = {
    (Subject.PUMP, _P.FLOW, _G.NO): _rule(
        [
            "loss of electrical supply to the pump drive",
            "shaft, bearing, or impeller failure",
            "gas binding of the impeller after a low-level event",
            "suction isolation closed or blocked by solidified salt",
        ],
        [
            "forced circulation through the primary circuit stops immediately, leaving natural circulation to carry decay heat",
            "delayed-neutron precursors redistribute toward the core, adding positive reactivity as flow decays",
            "the cold leg downstream of the pump stagnates and cools toward the liquidus",
        ],
        [
            "low-flow and pump-status trips",
            "natural-circulation path sized for decay heat",
            "passive drain actuated by loss of the freeze-plug cooling supply",
        ],
        "loss_of_forced_circulation",
    ),
    (Subject.PUMP, _P.FLOW, _G.LESS): _rule(
        [
            "drive frequency reduced, or coastdown following a partial supply loss",
            "impeller wear or deposition on the hydraulic passages",
            "entrained gas reducing developed head",
        ],
        [
            "circuit temperature rise increases while the flow indication may still read within its normal band",
            "margin to the high-temperature trip is consumed without a flow trip being reached",
        ],
        ["pump differential-pressure and speed monitoring", "low-flow alarm set above the trip", "high-temperature trip as a backstop"],
        "primary_pump_coastdown",
    ),
    (Subject.PUMP, _P.POWER, _G.NO): _rule(
        [
            "loss of the supplying bus, breaker trip, or drive failure",
        ],
        [
            "the pump coasts down and forced circulation is lost over the coastdown time, not instantly, which is what decides the peak temperature",
            "any function bundled onto the same supply (trace heating, plug cooling) is lost at the same moment, so the failures are not independent",
        ],
        [
            "supply separation between the pump and the protective loads",
            "diverse supply or UPS for protection",
            "fail-safe drain on loss of power",
        ],
        "loss_of_forced_circulation",
    ),
    (Subject.HEAT_EXCHANGER, _P.COMPOSITION, _G.AS_WELL_AS): _rule(
        [
            "a tube or tubesheet breach admitting the secondary fluid into the primary stream, or the reverse",
            "a weld or joint failure at the two-fluid boundary",
        ],
        [
            "two salts designed never to meet mix, so both liquidus temperatures and both property sets change at once",
            "fuel-bearing activity crosses into a system classified clean, which is a functional-containment failure rather than a thermal one",
            "heat-transfer capacity through the affected bundle is lost, so the thermal consequence follows the chemical one",
        ],
        [
            "activity monitoring on the secondary side",
            "pressure hierarchy that biases any leak away from the clean system",
            "secondary-side isolation with the primary boundary intact",
        ],
        "heat_exchanger_tube_leak",
    ),
    (Subject.HEAT_EXCHANGER, _P.PRESSURE, _G.REVERSE): _rule(
        [
            "the primary-to-secondary differential inverts after a secondary depressurisation or a primary over-pressurisation",
        ],
        [
            "an existing or subsequent tube leak carries fuel-bearing salt into the secondary circuit instead of the other way round",
            "the detection scheme, arranged for leakage in the designed direction, may not respond",
        ],
        ["differential-pressure monitoring across the bundle", "designed pressure hierarchy", "activity monitoring on the secondary side"],
        "heat_exchanger_tube_leak",
    ),
    (Subject.HEAT_EXCHANGER, _P.TEMPERATURE, _G.LESS): _rule(
        [
            "secondary inlet temperature below its minimum, for example an over-cooled intermediate loop or a radiator damper failing open",
        ],
        [
            "the primary-side tube wall falls below the primary liquidus and salt freezes on the tube surface",
            "flow area and heat-transfer area are lost together, so the deviation is self-aggravating",
        ],
        [
            "minimum secondary-temperature control",
            "tube-wall or outlet low-temperature alarm",
            "secondary flow reduction on low temperature",
        ],
        "line_plugging",
    ),
    (Subject.VESSEL, _P.TEMPERATURE, _G.MORE): _rule(
        [
            "heat removal through the primary heat exchanger degraded or lost",
            "power above the aligned heat-removal capability",
            "circulation reduced with power unchanged",
        ],
        [
            "vessel metal enters the temperature range where creep governs, consuming qualified life",
            "fission-product volatility and off-gas loading rise together",
            "the protective drain becomes the credited response rather than a contingency",
        ],
        ["high-temperature trip", "diverse decay-heat removal", "drain to a passively cooled subcritical tank"],
        "loss_of_heat_sink",
    ),
    (Subject.VESSEL, _P.LEVEL, _G.NO): _rule(
        [
            "inadvertent opening of the drain path",
            "a breach of the vessel boundary",
        ],
        [
            "the fuel-bearing inventory leaves the analysed core geometry, so both the reactivity state and the heat-removal geometry change at once",
            "gas enters the circulation path and forced flow is lost",
        ],
        [
            "independent level instrumentation",
            "drain-path isolation with position indication",
            "subcriticality by design in the receiving tank",
        ],
    ),
    (Subject.VESSEL, _P.REACTIVITY, _G.MORE): _rule(
        [
            "control element withdrawal beyond the intended position",
            "arrival of a cold slug or a returning precursor population at the core",
            "collapse of voidage in the fuel-bearing region",
        ],
        [
            "a power excursion challenges the shutdown and protective-action margins directly at the source",
            "fuel temperature rises until the negative temperature coefficient and the protection system between them arrest it",
        ],
        [
            "high-power and high-temperature trips",
            "withdrawal rate limits",
            "negative temperature coefficient",
            "drain as a diverse shutdown",
        ],
        "large_reactivity_insertion",
    ),
    (Subject.FREEZE_PLUG, _P.PHASE, _G.EARLY): _rule(
        [
            "loss or degradation of the plug cooling supply",
            "a heat-load increase at the plug from a flow or temperature change upstream",
        ],
        [
            "the drain occurs with no protective demand, which is a spurious actuation rather than a safety failure",
            "the operating inventory relocates and the plant must be re-melted and refilled to recover",
        ],
        [
            "plug cooling-supply monitoring with alarm",
            "plug sized with margin against the credible heat load",
            "drain tank maintained ready",
        ],
        "freeze_plug_drain_down",
    ),
    (Subject.FREEZE_PLUG, _P.POWER, _G.NO): _rule(
        [
            "loss of supply to the plug cooling system",
        ],
        [
            "the plug melts and the inventory drains, which is the intended fail-safe response and therefore not itself a hazard",
            "the hazard is the coincidence: the same supply loss also stopped the pumps and the trace heating, so the drain happens into a circuit that is cooling",
        ],
        [
            "deliberate fail-safe design of the plug cooling supply",
            "drain-line trace heating on a separate supply",
            "drain tank passive cooling",
        ],
        "freeze_plug_drain_down",
    ),
    (Subject.GAS_SYSTEM, _P.FLOW, _G.NO): _rule(
        [
            "off-gas train isolation, filter or adsorber blockage, or blower failure",
            "cover-gas supply lost",
        ],
        [
            "fission gases are retained in the salt and in the headspace instead of being swept to holdup",
            "headspace pressure rises toward the relief setting",
            "the reactivity contribution of retained noble gases differs from the analysed case",
        ],
        [
            "off-gas differential-pressure monitoring",
            "redundant blower or bypass path",
            "headspace pressure relief with monitored discharge",
        ],
        "offgas_failure",
    ),
    (Subject.GAS_SYSTEM, _P.COMPOSITION, _G.PART_OF): _rule(
        [
            "degraded adsorber or cold-trap performance",
            "channelling or partial bypass in the holdup path",
        ],
        [
            "the holdup time actually achieved is shorter than the release analysis assumed, so the released activity is higher for the same flow",
            "retained noble-gas inventory in the salt changes the reactivity and source-term basis",
        ],
        [
            "monitored release point with activity measurement",
            "differential-pressure and temperature surveillance on the train",
            "periodic media replacement",
        ],
        "offgas_upset",
    ),
    (Subject.GAS_SYSTEM, _P.PRESSURE, _G.MORE): _rule(
        [
            "downstream blockage in the off-gas train",
            "gas addition with the relief path isolated",
        ],
        [
            "the low-pressure functional-containment boundary is challenged, and a boundary that leaks is a release path",
            "salt can be displaced out of the headspace along an unintended route",
        ],
        ["relief protection with monitored discharge", "off-gas differential-pressure alarm", "cover-gas pressure control"],
        "offgas_failure",
    ),
    (Subject.TANK, _P.LEVEL, _G.MORE): _rule(
        [
            "transfer into the tank beyond its analysed capacity",
            "an unexpected second inventory arriving from another path",
        ],
        [
            "the subcritical geometry the tank was credited with may no longer hold at the higher fill",
            "the passive cooling path has a larger heat load than it was sized for",
        ],
        [
            "tank capacity fixed by geometry rather than by control",
            "level instrumentation with alarm",
            "criticality analysis covering the full-tank case",
        ],
    ),
}


#: Subjects that :data:`SUBJECT_RULES` has at least one rule for. Derived, not written down, so it
#: cannot fall behind the table. Used by :attr:`HazopCoverage.subject_rules_unreached` to report rules
#: that a given study never had the chance to apply.
_SUBJECTS_WITH_RULES: frozenset[Subject] = frozenset(subject for subject, _, _ in SUBJECT_RULES)


def _check_rule_tables() -> None:
    """Fail at import if the rule tables are incomplete or inconsistent.

    The load-bearing check is the first one: :data:`GENERIC_RULES` must cover every applicable
    ``(parameter, guideword)`` pair. Without it, adding a guideword to :data:`APPLICABILITY` would
    silently produce deviations with no content — or, worse, a study that quietly skipped them.
    """
    problems: list[str] = []

    for parameter in Parameter:
        for guideword in guidewords_for(parameter):
            if (parameter, guideword) not in GENERIC_RULES:
                problems.append(f"GENERIC_RULES has no entry for the applicable pair ({parameter.value}, {guideword.value})")

    for parameter, guideword in GENERIC_RULES:
        if not applies(parameter, guideword):
            problems.append(f"GENERIC_RULES has an entry for the inapplicable pair ({parameter.value}, {guideword.value})")

    for subject, parameter, guideword in SUBJECT_RULES:
        if not applies(parameter, guideword):
            problems.append(f"SUBJECT_RULES[{subject.value}] has an entry for the inapplicable pair ({parameter.value}, {guideword.value})")

    for table_name, rules in (("GENERIC_RULES", GENERIC_RULES.values()), ("SUBJECT_RULES", SUBJECT_RULES.values())):
        for rule in rules:
            if rule.scenario_id is not None and rule.scenario_id not in REGISTRY:
                problems.append(f"{table_name} names scenario {rule.scenario_id!r}, which is not in the scenario registry")

    if problems:
        raise ValueError("msr_em.hazop.engine rule tables are inconsistent: " + "; ".join(problems))


_check_rule_tables()


def subject_for_node(node: HazopNode) -> Subject:
    """The rule-lookup archetype for ``node``.

    An interface node is treated as *piping* when it carries salt or a service fluid and as a *gas
    system* when it carries cover or off-gas, because that is what the questions at a boundary line
    actually are. An unrecognised kind or medium falls to :attr:`Subject.GENERIC`, which resolves every
    deviation through :data:`GENERIC_RULES` and is recorded on the deviation's basis.
    """
    if node.origin is NodeOrigin.SYSTEM_BOUNDARY_INTERFACE:
        if node.medium_class is None:
            return Subject.GENERIC
        return _MEDIUM_SUBJECT.get(node.medium_class, Subject.GENERIC)
    if node.component_kind is None:
        return Subject.GENERIC
    return _KIND_SUBJECT.get(node.component_kind, Subject.GENERIC)


def rule_for(subject: Subject, parameter: Parameter, guideword: Guideword) -> tuple[DeviationRule, str]:
    """The rule for a triple, and the basis string recording which table it came from.

    Raises :class:`KeyError` for an inapplicable pair, via the generic table being complete over exactly
    the applicable set.
    """
    specific = SUBJECT_RULES.get((subject, parameter, guideword))
    if specific is not None:
        return specific, BASIS_SUBJECT_TABLE
    return GENERIC_RULES[parameter, guideword], BASIS_GENERIC_TABLE


def _resolve_scenario(scenario_id: str | None, scope: ScopeV1) -> tuple[str | None, str]:
    """Gate a rule table's scenario link on the declared scope.

    Returns ``(scenario_id, note)``. When the scope does not select the scenario's event class or
    family the id is dropped and the note says why — the hazard is still tabulated, but the study does
    not claim a link to an analysis the scope has excluded.
    """
    if scenario_id is None:
        return None, ""
    spec = REGISTRY.get(scenario_id)
    if spec.is_applicable(scope.safety_basis.event_categories, scope.safety_basis.scenario_families):
        return scenario_id, ""
    return None, (
        f"the rule table matches registry scenario {scenario_id!r} (event class {spec.category!r}, "
        f"families {list(spec.families)}), but the declared scope selects event classes "
        f"{scope.safety_basis.event_categories} and families {scope.safety_basis.scenario_families}, "
        "so the link is withheld rather than asserted. The deviation itself still stands."
    )


def deviations_for_node(node: HazopNode, scope: ScopeV1) -> list[Deviation]:
    """Every applicable deviation at ``node``, in canonical parameter then guideword order.

    A node with no parameters yields nothing. That is a real outcome, not an error, and
    :class:`HazopCoverage` names such nodes.
    """
    subject = subject_for_node(node)
    found: list[Deviation] = []
    for parameter in node.parameters:
        for guideword in guidewords_for(parameter):
            rule, basis = rule_for(subject, parameter, guideword)
            scenario_id, gate_note = _resolve_scenario(rule.scenario_id, scope)
            notes = "; ".join(part for part in (rule.notes, node.notes, gate_note) if part)
            found.append(
                Deviation(
                    node_id=node.node_id,
                    node_label=node.label,
                    parameter=parameter,
                    guideword=guideword,
                    statement=f"{deviation_phrase(parameter, guideword)} at {node.label}",
                    causes=rule.causes,
                    consequences=rule.consequences,
                    safeguards=rule.safeguards,
                    basis=basis,
                    subject=subject,
                    scenario_id=scenario_id,
                    severity=None,
                    computed_consequence=None,
                    notes=notes,
                )
            )
    return found


@dataclass(frozen=True, slots=True)
class HazopCoverage:
    """What the study examined, and — more usefully — what it did not.

    Every field here answers a question that "the study produced 447 deviations" does not.
    ``question_count`` is the denominator: the number of ``(parameter, guideword)`` pairs the nodes
    admit. ``nodes_without_deviations`` names nodes that were derived but had nothing asked of them.
    ``uncovered_component_tags`` names plant that has no node at all. ``deviations_without_safeguards``
    counts the rows a reviewer should read first. ``deviations_with_computed_consequence`` is zero by
    construction and is reported anyway, because a zero that is stated is a gap and a zero that is
    omitted is a silence.

    ``subject_rules_unreached`` is the subtlest of these and the reason it exists is worth stating. A
    populated rule table is not evidence that anything was studied. :data:`SUBJECT_RULES` contains
    freeze-plug and tank rules, and under the default scope no node resolves to either subject, so
    those rules never fire — the table reads as coverage while contributing nothing. Counting the
    subjects that *were* reached and naming the ones that were not is the difference between "we have
    rules for the freeze plug" and "we asked about the freeze plug".
    """

    node_count: int
    deviation_count: int
    question_count: int
    deviations_per_node: Mapping[str, int]
    nodes_without_deviations: tuple[str, ...]
    nodes_on_fallback_parameters: tuple[str, ...]
    parameters_examined: tuple[Parameter, ...]
    guidewords_examined: tuple[Guideword, ...]
    guidewords_unused: tuple[Guideword, ...]
    subjects_examined: tuple[Subject, ...]
    subject_rules_unreached: tuple[Subject, ...]
    scenario_ids_linked: tuple[str, ...]
    deviations_without_scenario: int
    deviations_without_safeguards: int
    deviations_with_computed_consequence: int
    uncovered_component_tags: tuple[str, ...]
    primary_loop_reason: str = ""

    @property
    def question_coverage(self) -> float:
        """Deviations produced divided by questions the nodes admit. ``1.0`` when nothing was skipped."""
        if self.question_count == 0:
            return 0.0
        return self.deviation_count / self.question_count

    @property
    def guidewords_complete(self) -> bool:
        """True when every IEC 61882 guideword was exercised somewhere in the study."""
        return not self.guidewords_unused


@dataclass(frozen=True, slots=True)
class HazopStudy:
    """A completed guideword study: the nodes, the deviations, and an honest coverage statement.

    The study records the scope selections it was run against, because the same package studied under a
    scope that admits BDBEs produces different scenario linkage, and a matrix that does not say which
    scope produced it cannot be compared with another one.
    """

    variant_id: str
    nodes: tuple[HazopNode, ...]
    deviations: tuple[Deviation, ...]
    scope_event_categories: tuple[str, ...]
    scope_scenario_families: tuple[str, ...]
    uncovered_component_tags: tuple[str, ...] = ()
    primary_loop_reason: str = ""
    method_citation_key: str = METHOD_CITATION_KEY
    generated_at_utc: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def __len__(self) -> int:
        return len(self.deviations)

    def node(self, node_id: str) -> HazopNode:
        for node in self.nodes:
            if node.node_id == node_id:
                return node
        raise KeyError(f"no HAZOP node with id {node_id!r}; known ids include {[item.node_id for item in self.nodes][:8]}")

    def for_node(self, node_id: str) -> tuple[Deviation, ...]:
        return tuple(deviation for deviation in self.deviations if deviation.node_id == node_id)

    def by_parameter(self, parameter: Parameter) -> tuple[Deviation, ...]:
        return tuple(deviation for deviation in self.deviations if deviation.parameter is parameter)

    def by_guideword(self, guideword: Guideword) -> tuple[Deviation, ...]:
        return tuple(deviation for deviation in self.deviations if deviation.guideword is guideword)

    def linked_scenario_ids(self) -> tuple[str, ...]:
        """Registry scenario ids this study links to, sorted and de-duplicated."""
        return tuple(sorted({deviation.scenario_id for deviation in self.deviations if deviation.scenario_id is not None}))

    def unsafeguarded(self) -> tuple[Deviation, ...]:
        """Deviations for which no safeguard was identified. Read these first."""
        return tuple(deviation for deviation in self.deviations if not deviation.has_safeguard)

    def coverage(self) -> HazopCoverage:
        per_node = Counter(deviation.node_id for deviation in self.deviations)
        examined_parameters = {deviation.parameter for deviation in self.deviations}
        examined_guidewords = {deviation.guideword for deviation in self.deviations}
        # Taken from the nodes rather than the deviations: a node resolves to exactly one subject, and a
        # subject whose rules all lost to GENERIC_RULES was still reached. The question here is which
        # rule tables the study could have used, not which ones happened to win a lookup.
        examined_subjects = {subject_for_node(node) for node in self.nodes}
        return HazopCoverage(
            node_count=len(self.nodes),
            deviation_count=len(self.deviations),
            question_count=sum(node.question_count() for node in self.nodes),
            deviations_per_node={node.node_id: per_node.get(node.node_id, 0) for node in self.nodes},
            nodes_without_deviations=tuple(node.node_id for node in self.nodes if per_node.get(node.node_id, 0) == 0),
            nodes_on_fallback_parameters=tuple(node.node_id for node in self.nodes if node.parameter_basis is ParameterBasis.FALLBACK),
            parameters_examined=tuple(parameter for parameter in Parameter if parameter in examined_parameters),
            guidewords_examined=tuple(guideword for guideword in Guideword if guideword in examined_guidewords),
            guidewords_unused=tuple(guideword for guideword in Guideword if guideword not in examined_guidewords),
            subjects_examined=tuple(subject for subject in Subject if subject in examined_subjects),
            subject_rules_unreached=tuple(
                subject for subject in Subject if subject in _SUBJECTS_WITH_RULES and subject not in examined_subjects
            ),
            scenario_ids_linked=self.linked_scenario_ids(),
            deviations_without_scenario=sum(1 for deviation in self.deviations if deviation.scenario_id is None),
            deviations_without_safeguards=len(self.unsafeguarded()),
            deviations_with_computed_consequence=sum(1 for deviation in self.deviations if deviation.computed_consequence is not None),
            uncovered_component_tags=self.uncovered_component_tags,
            primary_loop_reason=self.primary_loop_reason,
        )


def build_study(
    nodes: Sequence[HazopNode],
    scope: ScopeV1,
    *,
    variant_id: str,
    uncovered_tags: Sequence[str] = (),
    primary_loop_reason: str = "",
) -> HazopStudy:
    """Assemble a study from an explicit node list.

    Separated from :func:`run_hazop` so that the study machinery can be exercised on nodes that a real
    package does not currently produce — a node with no parameters, a node on an unrecognised kind —
    without inventing a fake package to get one.
    """
    deviations: list[Deviation] = []
    for node in nodes:
        deviations.extend(deviations_for_node(node, scope))
    return HazopStudy(
        variant_id=variant_id,
        nodes=tuple(nodes),
        deviations=tuple(deviations),
        scope_event_categories=tuple(scope.safety_basis.event_categories),
        scope_scenario_families=tuple(scope.safety_basis.scenario_families),
        uncovered_component_tags=tuple(uncovered_tags),
        primary_loop_reason=primary_loop_reason,
    )


def run_hazop(package: PlantDesignPackage, scope: ScopeV1) -> HazopStudy:
    """Derive nodes from ``package`` and examine each against every applicable guideword.

    Deterministic and pure: the same package and scope give byte-identical deviations, so a rendered
    matrix diffs cleanly between runs. The only non-deterministic field is
    :attr:`HazopStudy.generated_at_utc`.
    """
    topology = TopologyBuilder(package=package).build()
    nodes = build_hazop_nodes(package, topology=topology)
    # Populated as a side effect of the flow-order query inside build_hazop_nodes; carried into the
    # study so a run with no component nodes says why rather than just looking short.
    reason = topology.primary_loop_reason
    return build_study(
        nodes,
        scope,
        variant_id=package.variant_id,
        uncovered_tags=uncovered_component_tags(package, nodes),
        primary_loop_reason=reason,
    )
