"""Guideword-driven hazard and operability study, and the licensing-basis-event structure around it.

Four modules, in dependency order:

:mod:`msr_em.hazop.guidewords`
    The IEC 61882 guideword set, the parameters a molten-salt loop is examined against, and the
    applicability map that says which pairs of the two are meaningful. The map is what makes this a
    HAZOP rather than an 88-cell cartesian product per node.

:mod:`msr_em.hazop.nodes`
    Study nodes derived from :mod:`msr_em.topology` on every run — the primary loop in flow order, and
    every interface that crosses a system boundary — so the node list cannot drift away from the
    synthesised design the way a hand-written one does.

:mod:`msr_em.hazop.engine`
    Enumerates the applicable deviations and fills them from rule tables. Those tables are engineering
    judgement written for this repository, and every deviation carries a ``basis`` saying so. IEC 61882
    is cited as the source of the *method* and never as the source of a consequence.

:mod:`msr_em.hazop.lbe`
    NEI 18-04 LBE classification and the frequency-consequence structure.

:mod:`msr_em.hazop.matrix`
    Renders a study as rows, CSV, or markdown.

**Two absences are load-bearing and should be read before this package is used to support anything.**

``Deviation.computed_consequence`` is ``None`` on every deviation, and its annotation is ``None``, not
``float | None``. Nothing here runs a simulation. A consequence in this package is a qualitative
statement of what would happen; coupling a deviation to ``step3_engine`` or ``step4_engine`` and
reporting a peak temperature next to it is a later phase. ``Deviation.severity`` is ``None`` for the
same reason: a severity ranking with no consequence calculation behind it is a guess that reads like a
result.

``lbe.classify`` classifies nothing. Every scenario in :data:`msr_em.scenarios.REGISTRY` has
``frequency_per_year=None``, deliberately, because an uncited frequency is not evidence — and NEI 18-04
assigns the LBE class *from the frequency*. The classifier is built correctly, the bands are cited to
NEI 18-04 and NRC RG 1.233, and it reports :data:`msr_em.hazop.lbe.NO_FREQUENCY_REASON` for everything.
The registry's ``aoo``/``dbe``/``bdbe`` tags are available through
:func:`msr_em.hazop.lbe.declared_class`, which is named for what it is: a declaration made when the
scenario was written, not a classification computed from data.
"""

from __future__ import annotations

from msr_em.hazop.engine import (
    BASES,
    BASIS_GENERIC_TABLE,
    BASIS_SUBJECT_TABLE,
    GENERIC_RULES,
    SUBJECT_RULES,
    Deviation,
    DeviationRule,
    HazopCoverage,
    HazopStudy,
    Subject,
    build_study,
    deviations_for_node,
    rule_for,
    run_hazop,
    subject_for_node,
)
from msr_em.hazop.guidewords import (
    APPLICABILITY,
    GUIDEWORDS,
    METHOD_CITATION_KEY,
    PARAMETERS,
    Guideword,
    GuidewordSpec,
    Parameter,
    ParameterSpec,
    applicable_pairs,
    applies,
    deviation_phrase,
    guidewords_for,
    method_citation,
    parameters_for_guideword,
)
from msr_em.hazop.lbe import (
    FREQUENCY_BANDS,
    NO_FREQUENCY_REASON,
    FCPoint,
    FrequencyBand,
    LbeClass,
    LbeClassification,
    LbeSummary,
    band_citations,
    classify,
    classify_deviation,
    classify_scenario,
    declared_class,
    evaluate,
    summarise_study,
)
from msr_em.hazop.matrix import COLUMNS, node_rows, render_matrix, study_rows, write_csv, write_matrix
from msr_em.hazop.nodes import (
    COMPONENT_KIND_PARAMETERS,
    MEDIUM_PARAMETERS,
    HazopNode,
    MediumClass,
    NodeOrigin,
    ParameterBasis,
    build_hazop_nodes,
    classify_medium,
    uncovered_component_tags,
)

__all__ = [
    "APPLICABILITY",
    "BASES",
    "BASIS_GENERIC_TABLE",
    "BASIS_SUBJECT_TABLE",
    "COLUMNS",
    "COMPONENT_KIND_PARAMETERS",
    "FREQUENCY_BANDS",
    "GENERIC_RULES",
    "GUIDEWORDS",
    "MEDIUM_PARAMETERS",
    "METHOD_CITATION_KEY",
    "NO_FREQUENCY_REASON",
    "PARAMETERS",
    "SUBJECT_RULES",
    "Deviation",
    "DeviationRule",
    "FCPoint",
    "FrequencyBand",
    "Guideword",
    "GuidewordSpec",
    "HazopCoverage",
    "HazopNode",
    "HazopStudy",
    "LbeClass",
    "LbeClassification",
    "LbeSummary",
    "MediumClass",
    "NodeOrigin",
    "Parameter",
    "ParameterBasis",
    "ParameterSpec",
    "Subject",
    "applicable_pairs",
    "applies",
    "band_citations",
    "build_hazop_nodes",
    "build_study",
    "classify",
    "classify_deviation",
    "classify_medium",
    "classify_scenario",
    "declared_class",
    "deviation_phrase",
    "deviations_for_node",
    "evaluate",
    "guidewords_for",
    "method_citation",
    "node_rows",
    "parameters_for_guideword",
    "render_matrix",
    "rule_for",
    "run_hazop",
    "study_rows",
    "subject_for_node",
    "summarise_study",
    "uncovered_component_tags",
    "write_csv",
    "write_matrix",
]
