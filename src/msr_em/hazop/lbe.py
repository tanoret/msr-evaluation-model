"""NEI 18-04 licensing-basis-event classification, and the data gap that stops it working.

**Read this before using anything here.** The classifier is complete and correct, and it classifies
nothing. Every scenario in :data:`~msr_em.scenarios.REGISTRY` has ``frequency_per_year=None``, on
purpose: a frequency with no cited source is not evidence, and ``ScenarioSpec`` refuses to hold one.
NEI 18-04 selects and classifies LBEs *by frequency band*. With no frequencies there is nothing to
band, so :func:`classify` returns :data:`NO_FREQUENCY_REASON` for essentially every input this
repository can currently hand it.

That is the honest state and it is the reason the module exists in this shape. The alternative
implementations were both worse:

* Infer the class from :attr:`~msr_em.scenarios.ScenarioSpec.category`. The registry already carries
  ``aoo``/``dbe``/``bdbe`` tags, so this would "work" for every scenario and produce a tidy table. But
  those tags are a *declaration made when the scenario was written*, not a result computed from a
  frequency, and presenting them as an F-C classification would be exactly the claim NEI 18-04 exists
  to require evidence for. :func:`declared_class` therefore exists, is clearly named, and is kept
  separate from :func:`classify`.
* Populate plausible frequencies. That is fabricating the input to a licensing calculation.

So the machinery is built, the bands are cited, and the classifier reports the gap. When a PRA or a
cited frequency source arrives, populating ``ScenarioSpec.frequency_per_year`` is the only change
needed and every classification below starts returning a class.

**The dose axis is absent, not empty.** :attr:`FCPoint.dose_msv` exists because the F-C evaluation is
two-dimensional, but :attr:`FrequencyBand.dose_target_msv` is ``None`` on every band. The NEI 18-04
F-C target curve has published anchor points; none of them have been transcribed from the document by
anyone working in this repository, and a dose limit recalled from memory and then compared against is
worse than no comparison at all. :func:`evaluate` therefore reports ``None`` for acceptability with a
reason, rather than passing or failing a point against a number nobody checked.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from msr_em.hazop.engine import Deviation, HazopStudy
from msr_em.properties.citations import CITATIONS, Citation, citation
from msr_em.scenarios import REGISTRY, ScenarioSpec

__all__ = [
    "BAND_CITATION_KEYS",
    "FREQUENCY_BANDS",
    "NO_FREQUENCY_REASON",
    "FCPoint",
    "FrequencyBand",
    "LbeClass",
    "LbeClassification",
    "LbeSummary",
    "band_citations",
    "band_for",
    "classify",
    "classify_deviation",
    "classify_scenario",
    "declared_class",
    "evaluate",
    "summarise",
    "summarise_study",
]

#: Exactly the string a caller sees when no frequency is available, so that a report can be grepped
#: for it and a test can assert on it without duplicating prose.
NO_FREQUENCY_REASON = "unclassified — no cited frequency"

#: The documents the frequency bands come from. NEI 18-04 defines the bands; RG 1.233 is the NRC
#: guide that endorses the methodology, and is cited alongside because a reviewer will want both.
BAND_CITATION_KEYS: tuple[str, ...] = ("nei_18_04", "nrc_rg_1_233")


class LbeClass(StrEnum):
    """The licensing-basis-event classes this module can return.

    ``AOO``, ``DBE`` and ``BDBE`` are NEI 18-04's own classes and match the ``category`` values in
    :data:`~msr_em.scenarios.CATEGORIES`, so a classification can be compared directly against a
    scenario's declaration.

    ``BPE`` is **this repository's name** for the region below the BDBE screening frequency, where an
    event is not selected as a licensing basis event at all and falls into residual risk. NEI 18-04
    does not use the acronym. It is here because "below the screening threshold" is a distinct and
    meaningful outcome that ``None`` would conflate with "we do not know", and those two must not look
    the same. The name is flagged in this docstring rather than quietly adopted.
    """

    AOO = "aoo"
    DBE = "dbe"
    BDBE = "bdbe"
    BPE = "bpe"


@dataclass(frozen=True, slots=True)
class FrequencyBand:
    """One frequency band and the class it maps to.

    Bands are half-open, ``lower < f <= upper``, with ``None`` meaning unbounded. ``lower=None`` on the
    lowest band and ``upper=None`` on the highest make the set exhaustive over the positive reals, so
    :func:`classify` cannot fall through for a positive frequency.

    ``dose_target_msv`` is ``None`` on every band. See the module docstring: the F-C curve's dose
    anchors have not been transcribed from NEI 18-04 by anyone here, and the field is present so that a
    later cited-data task has somewhere to put them rather than so that this pass can pretend to have
    them.
    """

    lbe_class: LbeClass
    lower_per_year: float | None
    upper_per_year: float | None
    description: str
    citation_keys: tuple[str, ...] = BAND_CITATION_KEYS
    dose_target_msv: float | None = None

    def contains(self, frequency_per_year: float) -> bool:
        if self.lower_per_year is not None and frequency_per_year <= self.lower_per_year:
            return False
        return not (self.upper_per_year is not None and frequency_per_year > self.upper_per_year)

    def __str__(self) -> str:
        low = "0" if self.lower_per_year is None else f"{self.lower_per_year:.0e}"
        high = "inf" if self.upper_per_year is None else f"{self.upper_per_year:.0e}"
        return f"{self.lbe_class.value.upper()}: {low} < f <= {high} /plant-year"


#: The NEI 18-04 frequency bands, highest frequency first.
#:
#: The 5e-7 /plant-year lower bound on BDBE is the screening frequency below which an event sequence is
#: not carried as a licensing basis event. Both the band edges and that screening value are attributed
#: to :data:`BAND_CITATION_KEYS`; they are *not* derived here, and if a reviewer finds this table
#: disagrees with the document, the document wins and this table is the defect.
FREQUENCY_BANDS: tuple[FrequencyBand, ...] = (
    FrequencyBand(
        lbe_class=LbeClass.AOO,
        lower_per_year=1e-2,
        upper_per_year=None,
        description="Anticipated operational occurrence: expected to occur one or more times over the plant lifetime.",
    ),
    FrequencyBand(
        lbe_class=LbeClass.DBE,
        lower_per_year=1e-4,
        upper_per_year=1e-2,
        description="Design basis event: not expected in the plant lifetime but credible, and deterministically analysed.",
    ),
    FrequencyBand(
        lbe_class=LbeClass.BDBE,
        lower_per_year=5e-7,
        upper_per_year=1e-4,
        description="Beyond design basis event: retained as a licensing basis event down to the screening frequency.",
    ),
    FrequencyBand(
        lbe_class=LbeClass.BPE,
        lower_per_year=None,
        upper_per_year=5e-7,
        description=(
            "Below the NEI 18-04 screening frequency, so not selected as a licensing basis event and treated as "
            "residual risk. 'BPE' is this repository's label, not an acronym from the document."
        ),
    ),
)


def band_citations() -> tuple[Citation, ...]:
    """The citations backing :data:`FREQUENCY_BANDS`, resolved through the registry."""
    return tuple(CITATIONS[key] for key in BAND_CITATION_KEYS)


@dataclass(frozen=True, slots=True)
class FCPoint:
    """One point on the frequency-consequence plane, either axis of which may be unknown.

    Both axes default to ``None`` and both carry a source field, and a value without a source is a
    :class:`ValueError`. That is the same rule :class:`~msr_em.scenarios.ScenarioSpec` applies to
    ``frequency_per_year``, applied for the same reason: a frequency or a dose that nobody can trace
    cannot be used to argue anything, so it must not be constructible.
    """

    label: str = ""
    frequency_per_year: float | None = None
    dose_msv: float | None = None
    frequency_source: str = ""
    dose_source: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        problems: list[str] = []
        if self.frequency_per_year is not None:
            if self.frequency_per_year <= 0.0:
                problems.append("frequency_per_year must be positive")
            if not self.frequency_source:
                problems.append("frequency_per_year requires a non-empty frequency_source: an untraceable frequency is not evidence")
        if self.dose_msv is not None:
            if self.dose_msv < 0.0:
                problems.append("dose_msv must not be negative")
            if not self.dose_source:
                problems.append("dose_msv requires a non-empty dose_source")
        if problems:
            raise ValueError(f"FCPoint {self.label!r} is not well formed: {'; '.join(problems)}")

    @property
    def is_complete(self) -> bool:
        """True only when both axes are populated, which is what an F-C comparison needs."""
        return self.frequency_per_year is not None and self.dose_msv is not None

    @property
    def missing_axes(self) -> tuple[str, ...]:
        """Which axes are unknown, for a report that has to say what is missing."""
        missing: list[str] = []
        if self.frequency_per_year is None:
            missing.append("frequency_per_year")
        if self.dose_msv is None:
            missing.append("dose_msv")
        return tuple(missing)


@dataclass(frozen=True, slots=True)
class LbeClassification:
    """The result of a classification attempt: a class or ``None``, and always a reason.

    ``reason`` is populated whether or not the classification succeeded. A successful classification
    that cannot say which band it fell in, on whose authority, is not reviewable.
    """

    point: FCPoint
    lbe_class: LbeClass | None
    reason: str
    band: FrequencyBand | None = None
    declared_class: LbeClass | None = None
    scenario_id: str | None = None

    def __post_init__(self) -> None:
        if not self.reason:
            raise ValueError("an LbeClassification must carry a reason, including when it succeeded")

    @property
    def is_classified(self) -> bool:
        return self.lbe_class is not None

    @property
    def agrees_with_declaration(self) -> bool | None:
        """Whether the computed class matches the scenario's declared event class.

        ``None`` when either side is unknown — which, today, is always, because the computed side is
        always unknown. This property is the check that will matter first when frequencies arrive: a
        scenario declared a DBE whose cited frequency lands in the AOO band is a finding.
        """
        if self.lbe_class is None or self.declared_class is None:
            return None
        return self.lbe_class is self.declared_class

    def __str__(self) -> str:
        name = "unclassified" if self.lbe_class is None else self.lbe_class.value.upper()
        return f"{name}: {self.reason}"


def band_for(frequency_per_year: float) -> FrequencyBand | None:
    """The band containing ``frequency_per_year``, or ``None`` for a non-positive value."""
    if frequency_per_year <= 0.0:
        return None
    for band in FREQUENCY_BANDS:
        if band.contains(frequency_per_year):
            return band
    return None


def classify(
    point: FCPoint,
    *,
    declared: LbeClass | None = None,
    scenario_id: str | None = None,
) -> LbeClassification:
    """Classify ``point`` into an NEI 18-04 LBE class from its frequency.

    Returns a class when :attr:`FCPoint.frequency_per_year` is known. When it is not — which is the
    case for every scenario in this repository — returns ``lbe_class=None`` with
    :data:`NO_FREQUENCY_REASON` and names what is missing. The dose axis is not consulted: NEI 18-04
    *selects* LBE classes by frequency and then checks the consequence against the F-C target, and
    conflating the two steps would let a low dose promote an event out of a band it belongs in.
    """
    frequency = point.frequency_per_year
    if frequency is None:
        return LbeClassification(
            point=point,
            lbe_class=None,
            reason=(
                f"{NO_FREQUENCY_REASON}. Missing: {list(point.missing_axes)}. NEI 18-04 assigns the LBE class from "
                "the event-sequence frequency; with no cited frequency there is no band to place this in. Populate "
                "ScenarioSpec.frequency_per_year with a sourced value (a PRA result or a cited industry frequency) "
                "and this returns a class."
            ),
            band=None,
            declared_class=declared,
            scenario_id=scenario_id,
        )

    band = band_for(frequency)
    if band is None:
        return LbeClassification(
            point=point,
            lbe_class=None,
            reason=f"frequency {frequency!r} /plant-year is not a positive number, so no band applies",
            band=None,
            declared_class=declared,
            scenario_id=scenario_id,
        )
    return LbeClassification(
        point=point,
        lbe_class=band.lbe_class,
        reason=(
            f"frequency {frequency:.3g} /plant-year falls in band {band} per "
            f"{', '.join(BAND_CITATION_KEYS)}; frequency source: {point.frequency_source}"
        ),
        band=band,
        declared_class=declared,
        scenario_id=scenario_id,
    )


def declared_class(spec: ScenarioSpec) -> LbeClass | None:
    """The event class the scenario *declares*, which is not a classification.

    ``normal_operation`` returns ``None``: it is a scenario category, not a licensing basis event
    class, and mapping it onto AOO would silently reclassify planned operation as an off-normal event.

    Kept deliberately separate from :func:`classify`, and deliberately named for what it is. The
    registry's ``category`` was chosen by whoever wrote the scenario; it carries no frequency evidence
    and is not interchangeable with an F-C result.
    """
    try:
        return LbeClass(spec.category)
    except ValueError:
        return None


def classify_scenario(scenario_id: str) -> LbeClassification:
    """Attempt to classify a registered scenario from its own frequency data.

    Always returns ``lbe_class=None`` today, because no registered scenario has a frequency. The
    returned classification still carries :attr:`LbeClassification.declared_class`, so a caller can
    show the declaration and the absent classification side by side — which is the whole point.
    """
    spec = REGISTRY.get(scenario_id)
    point = FCPoint(
        label=scenario_id,
        frequency_per_year=spec.frequency_per_year,
        frequency_source=spec.frequency_source,
        notes=spec.description,
    )
    return classify(point, declared=declared_class(spec), scenario_id=scenario_id)


def classify_deviation(deviation: Deviation) -> LbeClassification:
    """Attempt to classify a HAZOP deviation through its linked scenario.

    A deviation with no linked scenario has no frequency route at all, and says so with a different
    reason from a deviation whose scenario simply has no frequency. The distinction matters: the first
    is a gap in the rule tables, the second is a gap in the cited data.
    """
    if deviation.scenario_id is None:
        point = FCPoint(label=deviation.deviation_id, notes=deviation.statement)
        return LbeClassification(
            point=point,
            lbe_class=None,
            reason=(
                f"{NO_FREQUENCY_REASON}. This deviation is not linked to a registry scenario, so there is no "
                "frequency route to it even in principle. Either the rule table has no scenario for this "
                "(parameter, guideword) pair, or the declared scope withheld the link — see the deviation's notes."
            ),
            declared_class=None,
            scenario_id=None,
        )
    return classify_scenario(deviation.scenario_id)


def evaluate(point: FCPoint, classification: LbeClassification | None = None) -> tuple[bool | None, str]:
    """Compare ``point`` against its band's F-C dose target.

    Always returns ``(None, reason)``. The frequency axis can in principle be banded; the dose axis has
    no target in this repository because no F-C curve anchor has been transcribed from NEI 18-04 by
    anyone here. Returning ``None`` with a reason is the only answer this module can give without
    inventing an acceptance criterion, and an invented acceptance criterion is worse than none: it
    turns "not evaluated" into "acceptable".
    """
    resolved = classify(point) if classification is None else classification
    if resolved.band is None:
        return None, f"no band assigned, so no F-C target applies: {resolved.reason}"
    if resolved.band.dose_target_msv is None:
        return None, (
            f"band {resolved.band.lbe_class.value.upper()} has no dose_target_msv in this repository. The NEI 18-04 "
            "F-C target curve has published anchor points, but none have been transcribed from the document here, so "
            "there is nothing to compare against. This is a cited-data task, not a calculation task."
        )
    if point.dose_msv is None:
        return None, f"dose_msv is unknown for {point.label!r}; consequence calculation is a later phase"
    return point.dose_msv <= resolved.band.dose_target_msv, (
        f"dose {point.dose_msv:.3g} mSv against band target {resolved.band.dose_target_msv:.3g} mSv"
    )


@dataclass(frozen=True, slots=True)
class LbeSummary:
    """How much of a study could be classified, and why the rest could not.

    ``classified`` is expected to be ``0`` and is reported as a number rather than omitted. A summary
    that showed only the class counts would render as an empty table and read as "no events", when the
    truth is "no frequencies".
    """

    total: int
    classified: int
    unclassified: int
    by_class: Mapping[str, int]
    by_declared_class: Mapping[str, int]
    reasons: Mapping[str, int]
    scenario_ids: tuple[str, ...]
    deviations_without_scenario: int

    @property
    def classified_fraction(self) -> float:
        if self.total == 0:
            return 0.0
        return self.classified / self.total

    @property
    def data_gap(self) -> str:
        """One line a report can print instead of an empty F-C table."""
        if self.total == 0:
            return "no deviations to classify"
        if self.classified == 0:
            return (
                f"0 of {self.total} deviations could be assigned an NEI 18-04 LBE class: no registry scenario carries "
                f"a cited frequency_per_year, and {self.deviations_without_scenario} deviations have no scenario link "
                "at all. The classifier is exercised and reports the gap; it is not disabled."
            )
        return f"{self.classified} of {self.total} deviations classified; {self.unclassified} have no cited frequency"


def summarise_study(study: HazopStudy) -> LbeSummary:
    """Classify every deviation in ``study`` and count the outcomes.

    The counts of ``by_class`` and ``by_declared_class`` are reported side by side on purpose: the
    first is empty and the second is not, and seeing them together is the clearest available statement
    of where the licensing-basis work actually stands.
    """
    return summarise(study.deviations)


def summarise(deviations: Sequence[Deviation] | Iterable[Deviation]) -> LbeSummary:
    """The :class:`LbeSummary` for an arbitrary deviation sequence."""
    items = list(deviations)
    by_class: dict[str, int] = {}
    by_declared: dict[str, int] = {}
    reasons: dict[str, int] = {}
    scenario_ids: set[str] = set()
    classified = 0
    without_scenario = 0

    for deviation in items:
        result = classify_deviation(deviation)
        if deviation.scenario_id is None:
            without_scenario += 1
        else:
            scenario_ids.add(deviation.scenario_id)
        if result.lbe_class is not None:
            classified += 1
            by_class[result.lbe_class.value] = by_class.get(result.lbe_class.value, 0) + 1
        if result.declared_class is not None:
            key = result.declared_class.value
            by_declared[key] = by_declared.get(key, 0) + 1
        # Reasons are counted by their leading sentence so the histogram stays readable.
        headline = result.reason.split(". ")[0]
        reasons[headline] = reasons.get(headline, 0) + 1

    return LbeSummary(
        total=len(items),
        classified=classified,
        unclassified=len(items) - classified,
        by_class=dict(sorted(by_class.items())),
        by_declared_class=dict(sorted(by_declared.items())),
        reasons=dict(sorted(reasons.items())),
        scenario_ids=tuple(sorted(scenario_ids)),
        deviations_without_scenario=without_scenario,
    )


def _check_band_citations() -> None:
    """Fail at import if a band cites a key the citation registry does not know."""
    unknown = [key for key in BAND_CITATION_KEYS if key not in CITATIONS]
    for band in FREQUENCY_BANDS:
        unknown.extend(key for key in band.citation_keys if key not in CITATIONS)
    if unknown:
        raise ValueError(f"msr_em.hazop.lbe cites unregistered citation keys {sorted(set(unknown))}")
    # Touch the resolver so an import-time failure names this module rather than a caller.
    citation(BAND_CITATION_KEYS[0])


_check_band_citations()
