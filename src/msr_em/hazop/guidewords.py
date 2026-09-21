"""The IEC 61882 guideword set, the parameters it is applied to, and the applicability map.

Three things live here and nothing else: the guidewords, the process parameters, and which pairs of
the two are meaningful. Keeping them together is the point — the applicability map is only
defensible if it sits next to the definitions it was derived from.

**Why an applicability map at all.** Eleven guidewords times eight parameters is 88 combinations per
study node, and a study that enumerates all 88 is not a HAZOP, it is a cartesian product with a
worksheet wrapped round it. ``REVERSE TEMPERATURE`` has no referent: temperature is a scalar state
variable with no direction, so there is nothing for "the logical opposite of the design intent" to
mean. ``NO TEMPERATURE`` is the same problem. A team asked to fill those rows in either writes
nothing (and the blank row then reads as "examined, no hazard") or invents something. Both outcomes
are worse than declaring the pair inapplicable in code, where the declaration is reviewable.
:data:`APPLICABILITY` is that declaration, and :func:`deviation_phrase` *raises* on an inapplicable
pair so a caller cannot generate one by accident.

**What is cited and what is not.** IEC 61882 is the source of the *method*: the guideword list, the
meaning of each guideword, and the guideword-times-parameter procedure. It is not the source of any
cause, consequence or safeguard — those are engineering judgement and are marked as such in
:mod:`msr_em.hazop.engine`. The definitions below are paraphrases written for this codebase, not
transcriptions of the standard's wording; :func:`method_citation` gives the locator a reviewer needs
to check the guideword list itself.

**Where the parameter list came from.** FLOW, TEMPERATURE, PRESSURE, LEVEL and COMPOSITION are the
conventional process-industry set. REACTIVITY, POWER and PHASE are added because a molten-salt loop
has three failure mechanisms a chemical plant does not: the coolant is also the fuel, so a flow or
composition deviation is a reactivity deviation; the salt freezes at a temperature the plant operates
only a few hundred kelvin above, so solidification is a distinct deviation class rather than a
consequence of LESS TEMPERATURE; and forced circulation is electrically driven, so loss of supply is
an initiating event in its own right. This is a judgement about *which questions to ask*, not a
physical claim, so it carries no citation beyond the method.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from msr_em.properties.citations import CITATIONS, Citation, citation

__all__ = [
    "APPLICABILITY",
    "GUIDEWORDS",
    "METHOD_CITATION_KEY",
    "PARAMETERS",
    "Guideword",
    "GuidewordSpec",
    "Parameter",
    "ParameterSpec",
    "applicable_pairs",
    "applies",
    "deviation_phrase",
    "guideword_spec",
    "guidewords_for",
    "method_citation",
    "parameter_spec",
    "parameters_for_guideword",
]

#: The citation key for the HAZOP *method*. Never attach this to a cause or a consequence.
METHOD_CITATION_KEY = "iec_61882"


class Guideword(StrEnum):
    """The eleven IEC 61882 guidewords.

    Declaration order is the standard's own order — the seven deviation guidewords first, then the
    two time guidewords, then the two order guidewords — so ``list(Guideword)`` is a canonical
    ordering that reports and tests can rely on without sorting.
    """

    NO = "no"
    MORE = "more"
    LESS = "less"
    AS_WELL_AS = "as_well_as"
    PART_OF = "part_of"
    REVERSE = "reverse"
    OTHER_THAN = "other_than"
    EARLY = "early"
    LATE = "late"
    BEFORE = "before"
    AFTER = "after"


class Parameter(StrEnum):
    """The process parameters this package applies guidewords to.

    Order is "things that move" then "things that are", which is the order a node walk-through
    naturally follows.
    """

    FLOW = "flow"
    TEMPERATURE = "temperature"
    PRESSURE = "pressure"
    LEVEL = "level"
    COMPOSITION = "composition"
    REACTIVITY = "reactivity"
    POWER = "power"
    PHASE = "phase"


@dataclass(frozen=True, slots=True)
class GuidewordSpec:
    """One guideword: how it is written on a worksheet, and what it means.

    ``phrase`` is the worksheet spelling, which is not the enum value: the first guideword is
    conventionally written ``NO/NONE`` because "no flow" and "none of the intended flow" are the same
    deviation, and a reader of the rendered matrix should see the standard's spelling.
    """

    guideword: Guideword
    phrase: str
    definition: str
    citation_key: str = METHOD_CITATION_KEY

    @property
    def source(self) -> Citation:
        """The standard that defines this guideword. Resolves through the citation registry."""
        return CITATIONS[self.citation_key]


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    """One process parameter: what it measures and in what unit a deviation would be quantified.

    ``unit`` is recorded even though this package computes nothing, because the field is what a later
    simulation-coupled pass needs in order to say *how much* MORE. Until then it documents the
    intended dimension of a number nobody has produced.
    """

    parameter: Parameter
    label: str
    definition: str
    unit: str
    msr_specific: bool = False


_GUIDEWORD_SPECS: tuple[GuidewordSpec, ...] = (
    GuidewordSpec(
        guideword=Guideword.NO,
        phrase="NO/NONE",
        definition="None of the design intent is achieved: the intended effect is completely absent.",
    ),
    GuidewordSpec(
        guideword=Guideword.MORE,
        phrase="MORE",
        definition="A quantitative increase: the parameter exceeds its design-intent value.",
    ),
    GuidewordSpec(
        guideword=Guideword.LESS,
        phrase="LESS",
        definition="A quantitative decrease: the parameter falls below its design-intent value.",
    ),
    GuidewordSpec(
        guideword=Guideword.AS_WELL_AS,
        phrase="AS WELL AS",
        definition="A qualitative increase: the design intent is achieved together with an additional unintended effect.",
    ),
    GuidewordSpec(
        guideword=Guideword.PART_OF,
        phrase="PART OF",
        definition="A qualitative decrease: only some of the design intent is achieved.",
    ),
    GuidewordSpec(
        guideword=Guideword.REVERSE,
        phrase="REVERSE",
        definition="The logical opposite of the design intent occurs, which requires the parameter to have a direction.",
    ),
    GuidewordSpec(
        guideword=Guideword.OTHER_THAN,
        phrase="OTHER THAN",
        definition="A complete substitution: something entirely different from the design intent occurs.",
    ),
    GuidewordSpec(
        guideword=Guideword.EARLY,
        phrase="EARLY",
        definition="The effect occurs earlier in clock time than intended, relative to a schedule or a delay.",
    ),
    GuidewordSpec(
        guideword=Guideword.LATE,
        phrase="LATE",
        definition="The effect occurs later in clock time than intended, relative to a schedule or a delay.",
    ),
    GuidewordSpec(
        guideword=Guideword.BEFORE,
        phrase="BEFORE",
        definition="The effect occurs earlier in a sequence of steps than intended: an ordering deviation, not a timing one.",
    ),
    GuidewordSpec(
        guideword=Guideword.AFTER,
        phrase="AFTER",
        definition="The effect occurs later in a sequence of steps than intended: an ordering deviation, not a timing one.",
    ),
)


_PARAMETER_SPECS: tuple[ParameterSpec, ...] = (
    ParameterSpec(
        parameter=Parameter.FLOW,
        label="FLOW",
        definition="Mass or volumetric throughput of the node's process stream, and its direction.",
        unit="kg/s",
    ),
    ParameterSpec(
        parameter=Parameter.TEMPERATURE,
        label="TEMPERATURE",
        definition="Bulk fluid or metal temperature at the node.",
        unit="degC",
    ),
    ParameterSpec(
        parameter=Parameter.PRESSURE,
        label="PRESSURE",
        definition="Static pressure, or the differential pressure across the node when it is a boundary.",
        unit="bar(g)",
    ),
    ParameterSpec(
        parameter=Parameter.LEVEL,
        label="LEVEL",
        definition="Retained liquid inventory in a node that has a free surface: vessel, expansion tank, drain tank.",
        unit="m",
    ),
    ParameterSpec(
        parameter=Parameter.COMPOSITION,
        label="COMPOSITION",
        definition="Chemical make-up of the stream, including redox state, dissolved fission products and ingress species.",
        unit="mol fraction",
    ),
    ParameterSpec(
        parameter=Parameter.REACTIVITY,
        label="REACTIVITY",
        definition=(
            "Net reactivity of the fissioning system. A parameter of the *loop*, not only of the core, because in a "
            "circulating-fuel plant the fuel inventory and its delayed-neutron precursors move with the flow."
        ),
        unit="pcm",
        msr_specific=True,
    ),
    ParameterSpec(
        parameter=Parameter.POWER,
        label="POWER/VOLTAGE",
        definition="Electrical supply to the node's motive or trace-heating load, including voltage and frequency quality.",
        unit="kW",
        msr_specific=True,
    ),
    ParameterSpec(
        parameter=Parameter.PHASE,
        label="PHASE/FREEZE",
        definition=(
            "Physical state of the salt inventory at the node: fully molten as intended, partially or wholly solidified, "
            "or displaced by gas."
        ),
        unit="solid fraction",
        msr_specific=True,
    ),
)


#: ``Guideword -> GuidewordSpec``, in canonical guideword order.
GUIDEWORDS: Mapping[Guideword, GuidewordSpec] = {spec.guideword: spec for spec in _GUIDEWORD_SPECS}

#: ``Parameter -> ParameterSpec``, in canonical parameter order.
PARAMETERS: Mapping[Parameter, ParameterSpec] = {spec.parameter: spec for spec in _PARAMETER_SPECS}


_G = Guideword
_P = Parameter

#: Which guidewords are meaningful for which parameter. Read the exclusions, not the inclusions —
#: every omission below is a deliberate statement that the pair has no referent in a molten-salt loop.
#:
#: * **FLOW** takes everything. It is directed (so REVERSE), it can be contaminated by a second phase
#:   (so AS WELL AS), it can be misrouted (so OTHER THAN), and two of this plant's streams are
#:   sequenced batch operations — fuel makeup transfer and the protective drain — so the time and
#:   order guidewords have real referents. PART OF is excluded: a fraction of the intended flow is
#:   LESS FLOW, and PART OF is a stream-content guideword.
#: * **TEMPERATURE** takes MORE, LESS and the two *timing* guidewords, because trace heating and
#:   heat-up ramps are scheduled and can be applied early or late. It takes neither NO nor REVERSE —
#:   temperature is an unsigned state variable with no zero and no direction — nor the ordering
#:   guidewords, which are reserved below for parameters a procedure step commands directly.
#: * **PRESSURE** takes REVERSE, which is the one non-obvious entry: reverse differential pressure
#:   across a heat-exchanger tube wall or a cover-gas boundary decides *which way* a leak flows, and
#:   that is a distinct deviation from LESS PRESSURE with a distinct safeguard.
#: * **LEVEL** is a bounded inventory: NO, MORE, LESS and nothing else.
#: * **COMPOSITION** is where the qualitative guidewords belong. AS WELL AS is ingress, PART OF is
#:   depletion or separation, OTHER THAN is the wrong fluid entirely.
#: * **REACTIVITY** takes the ordering guidewords because rod motion, fill and drain are procedure
#:   steps whose order is safety-significant. It does not take AS WELL AS / PART OF / REVERSE:
#:   reactivity is already a signed scalar, so "negative reactivity" is LESS, not REVERSE.
#: * **POWER** takes NO (loss of supply), MORE and LESS (over- and under-voltage) and OTHER THAN
#:   (wrong phase rotation or frequency). Not REVERSE — that is OTHER THAN for an electrical supply.
#: * **PHASE** deliberately excludes NO, MORE and LESS. "More phase" is not a deviation; a partially
#:   frozen line is PART OF, a solid or gas plug where liquid was intended is OTHER THAN, solid
#:   forming alongside liquid is AS WELL AS, and a freeze plug melting early or a line thawing late
#:   are the timing and ordering cases.
APPLICABILITY: Mapping[Parameter, frozenset[Guideword]] = {
    _P.FLOW: frozenset({_G.NO, _G.MORE, _G.LESS, _G.AS_WELL_AS, _G.REVERSE, _G.OTHER_THAN, _G.EARLY, _G.LATE, _G.BEFORE, _G.AFTER}),
    _P.TEMPERATURE: frozenset({_G.MORE, _G.LESS, _G.EARLY, _G.LATE}),
    _P.PRESSURE: frozenset({_G.NO, _G.MORE, _G.LESS, _G.REVERSE}),
    _P.LEVEL: frozenset({_G.NO, _G.MORE, _G.LESS}),
    _P.COMPOSITION: frozenset({_G.MORE, _G.LESS, _G.AS_WELL_AS, _G.PART_OF, _G.OTHER_THAN}),
    _P.REACTIVITY: frozenset({_G.NO, _G.MORE, _G.LESS, _G.EARLY, _G.LATE, _G.BEFORE, _G.AFTER}),
    _P.POWER: frozenset({_G.NO, _G.MORE, _G.LESS, _G.OTHER_THAN}),
    _P.PHASE: frozenset({_G.AS_WELL_AS, _G.PART_OF, _G.OTHER_THAN, _G.EARLY, _G.LATE, _G.BEFORE, _G.AFTER}),
}


def _check_tables() -> None:
    """Fail at import if the tables above are internally inconsistent.

    Three invariants. Every parameter has an entry (a missing key would silently drop the parameter
    from every study). Every guideword is used by at least one parameter (an unused guideword means
    the method is not fully applied and nobody would notice). No entry names a guideword or parameter
    that does not exist, which ``frozenset`` of a typo would happily accept if the values were plain
    strings.
    """
    problems: list[str] = []

    missing_parameters = [parameter.value for parameter in Parameter if parameter not in APPLICABILITY]
    if missing_parameters:
        problems.append(f"parameters with no applicability entry: {missing_parameters}")

    extra_parameters = sorted(str(key) for key in APPLICABILITY if not isinstance(key, Parameter))
    if extra_parameters:
        problems.append(f"applicability keys that are not Parameter members: {extra_parameters}")

    used: set[Guideword] = set()
    for parameter, guidewords in APPLICABILITY.items():
        if not guidewords:
            problems.append(f"parameter {parameter.value!r} has an empty guideword set, so it can never be examined")
        for guideword in guidewords:
            if not isinstance(guideword, Guideword):
                problems.append(f"parameter {parameter.value!r} names a non-Guideword {guideword!r}")
            else:
                used.add(guideword)

    unused = [guideword.value for guideword in Guideword if guideword not in used]
    if unused:
        problems.append(f"guidewords no parameter uses, so the method is not fully applied: {unused}")

    missing_specs = [guideword.value for guideword in Guideword if guideword not in GUIDEWORDS]
    if missing_specs:
        problems.append(f"guidewords with no GuidewordSpec: {missing_specs}")
    missing_parameter_specs = [parameter.value for parameter in Parameter if parameter not in PARAMETERS]
    if missing_parameter_specs:
        problems.append(f"parameters with no ParameterSpec: {missing_parameter_specs}")

    if problems:
        raise ValueError("msr_em.hazop.guidewords tables are inconsistent: " + "; ".join(problems))


_check_tables()


def method_citation() -> Citation:
    """The standard this package takes its guideword set and study procedure from.

    Deliberately a function rather than a module constant holding a string: the only way to name the
    method is through the citation registry, so an unregistered key is an immediate ``KeyError``
    rather than a plausible-looking label.
    """
    return citation(METHOD_CITATION_KEY)


def guideword_spec(guideword: Guideword) -> GuidewordSpec:
    """The specification for ``guideword``."""
    return GUIDEWORDS[guideword]


def parameter_spec(parameter: Parameter) -> ParameterSpec:
    """The specification for ``parameter``."""
    return PARAMETERS[parameter]


def applies(parameter: Parameter, guideword: Guideword) -> bool:
    """Whether ``guideword`` has a referent for ``parameter``.

    ``applies(Parameter.TEMPERATURE, Guideword.REVERSE)`` is ``False``, which is the canonical
    example of why this function exists.
    """
    return guideword in APPLICABILITY[parameter]


def guidewords_for(parameter: Parameter) -> tuple[Guideword, ...]:
    """The applicable guidewords for ``parameter``, in canonical guideword order."""
    allowed = APPLICABILITY[parameter]
    return tuple(guideword for guideword in Guideword if guideword in allowed)


def parameters_for_guideword(guideword: Guideword) -> tuple[Parameter, ...]:
    """The parameters ``guideword`` applies to, in canonical parameter order."""
    return tuple(parameter for parameter in Parameter if guideword in APPLICABILITY[parameter])


def applicable_pairs() -> tuple[tuple[Parameter, Guideword], ...]:
    """Every meaningful ``(parameter, guideword)`` pair, in canonical order.

    This is the full question set of the method. Its length is the honest denominator for any
    coverage claim: a node examined against fewer pairs than its parameters admit has been
    partially studied, and :mod:`msr_em.hazop.engine` reports that rather than rounding it away.
    """
    return tuple((parameter, guideword) for parameter in Parameter for guideword in guidewords_for(parameter))


def deviation_phrase(parameter: Parameter, guideword: Guideword) -> str:
    """The worksheet phrase for a deviation, e.g. ``"NO/NONE FLOW"``.

    Raises :class:`ValueError` for an inapplicable pair. That is not defensive programming for its
    own sake: the failure mode this package guards against is a worksheet padded out with rows like
    "REVERSE TEMPERATURE — no credible cause identified", which looks like coverage and is not.
    Making the phrase unconstructible makes the row unconstructible.
    """
    if not applies(parameter, guideword):
        allowed = [word.value for word in guidewords_for(parameter)]
        raise ValueError(
            f"guideword {guideword.value!r} has no referent for parameter {parameter.value!r}; "
            f"applicable guidewords are {allowed}. See APPLICABILITY in msr_em.hazop.guidewords for why."
        )
    return f"{GUIDEWORDS[guideword].phrase} {PARAMETERS[parameter].label}"
