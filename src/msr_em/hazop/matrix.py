"""Render a :class:`~msr_em.hazop.engine.HazopStudy` as rows, as CSV, or as markdown.

Generated, never hand-maintained, for the same reason ``msr_em.vv.matrix`` is: a worksheet edited by
hand stops matching the design it describes and nothing detects it.

Two rendering rules carried over from the V&V matrix and one that is specific to this module.

*Gaps are rendered, not omitted.* An empty computed-consequence column and an unclassified LBE column
appear on every row rather than being dropped because they are always empty. A missing column reads as
"not relevant"; an empty column that is present and labelled reads as "not done", which is the truth.

*The provenance of every row is on the row.* The ``basis`` column names the internal rule table the
cause and consequence text came from. A reader should never have to look outside the matrix to find out
whether a consequence is sourced, and in this study none of them are.

*Safeguard gaps are surfaced first.* :func:`render_matrix` leads the findings section with deviations
that have no identified safeguard, because in a real HAZOP those are the only rows anyone acts on
immediately.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

from msr_em.hazop.engine import BASES, Deviation, HazopStudy
from msr_em.hazop.guidewords import GUIDEWORDS, PARAMETERS, method_citation
from msr_em.hazop.lbe import NO_FREQUENCY_REASON, classify_deviation, summarise_study
from msr_em.hazop.nodes import HazopNode

__all__ = [
    "COLUMNS",
    "node_rows",
    "render_matrix",
    "study_rows",
    "write_csv",
    "write_matrix",
]

#: Column order for :func:`study_rows`, :func:`write_csv` and the markdown table. Fixed so that a CSV
#: consumed by something outside this repository does not reorder between releases.
COLUMNS: tuple[str, ...] = (
    "deviation_id",
    "node_id",
    "node_label",
    "origin",
    "system_id",
    "tags",
    "subject",
    "parameter",
    "guideword",
    "deviation",
    "causes",
    "consequences",
    "safeguards",
    "scenario_id",
    "lbe_class",
    "lbe_reason",
    "severity",
    "computed_consequence",
    "basis",
    "notes",
)

_JOIN = "; "
_EMPTY = "—"


def _joined(items: Sequence[str]) -> str:
    return _JOIN.join(items) if items else ""


def _row(study: HazopStudy, deviation: Deviation) -> dict[str, str | None]:
    node = study.node(deviation.node_id)
    classification = classify_deviation(deviation)
    return {
        "deviation_id": deviation.deviation_id,
        "node_id": deviation.node_id,
        "node_label": deviation.node_label,
        "origin": node.origin.value,
        "system_id": node.system_id,
        "tags": node.tag_summary,
        "subject": deviation.subject.value,
        "parameter": PARAMETERS[deviation.parameter].label,
        "guideword": GUIDEWORDS[deviation.guideword].phrase,
        "deviation": deviation.statement,
        "causes": _joined(deviation.causes),
        "consequences": _joined(deviation.consequences),
        "safeguards": _joined(deviation.safeguards),
        "scenario_id": deviation.scenario_id,
        "lbe_class": None if classification.lbe_class is None else classification.lbe_class.value,
        "lbe_reason": classification.reason,
        "severity": deviation.severity,
        # Always None. The column exists so its emptiness is visible; see Deviation.computed_consequence.
        "computed_consequence": None,
        "basis": deviation.basis,
        "notes": deviation.notes,
    }


def study_rows(study: HazopStudy) -> list[dict[str, str | None]]:
    """The study as a list of dicts, one per deviation, suitable for ``pandas.DataFrame`` or CSV.

    Every value is a string or ``None``; nothing here is a float, because nothing here is computed.
    ``None`` rather than ``""`` for an absent value so that a DataFrame column reads as null rather than
    as an empty string that sorts and groups like data.
    """
    return [_row(study, deviation) for deviation in study.deviations]


def node_rows(nodes: Sequence[HazopNode]) -> list[dict[str, str | None]]:
    """The node register as a list of dicts. The node list is evidence in its own right.

    A reviewer's first question about a HAZOP is "what did you study", and the answer has to be
    inspectable separately from the deviations, including each node's design intent and how its
    parameter set was chosen.
    """
    return [
        {
            "node_id": node.node_id,
            "label": node.label,
            "origin": node.origin.value,
            "system_id": node.system_id,
            "tags": node.tag_summary,
            "flow_position": None if node.flow_position is None else str(node.flow_position),
            "component_kind": node.component_kind,
            "medium": node.medium,
            "radioactivity_class": node.radioactivity_class,
            "carries_fissile_inventory": "yes" if node.carries_fissile_inventory else "no",
            "parameters": ", ".join(PARAMETERS[parameter].label for parameter in node.parameters),
            "parameter_basis": node.parameter_basis.value,
            "questions": str(node.question_count()),
            "design_intent": node.design_intent,
            "notes": node.notes,
        }
        for node in nodes
    ]


def write_csv(path: Path, study: HazopStudy) -> Path:
    """Write the deviation worksheet to ``path`` as CSV and return it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS))
        writer.writeheader()
        for row in study_rows(study):
            writer.writerow({column: "" if row.get(column) is None else row[column] for column in COLUMNS})
    return path


def _cell(value: str | None) -> str:
    if value is None or value == "":
        return _EMPTY
    return value.replace("|", "\\|").replace("\n", " ")


def _node_register(study: HazopStudy) -> list[str]:
    if not study.nodes:
        return ["_No study nodes were derived from this package._", ""]
    lines = [
        "| Node | Origin | Tags | System | Parameters | Basis | Questions |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in node_rows(study.nodes):
        lines.append(
            f"| `{_cell(row['node_id'])}` | {_cell(row['origin'])} | {_cell(row['tags'])} | {_cell(row['system_id'])} | "
            f"{_cell(row['parameters'])} | {_cell(row['parameter_basis'])} | {_cell(row['questions'])} |"
        )
    lines.append("")
    return lines


def _worksheet(study: HazopStudy) -> list[str]:
    if not study.deviations:
        return ["_No deviations were generated._", ""]
    lines = [
        "| Node | Deviation | Causes | Consequences | Safeguards | Scenario | LBE | Computed | Basis |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row in study_rows(study):
        lines.append(
            f"| `{_cell(row['node_id'])}` | **{_cell(row['guideword'])} {_cell(row['parameter'])}** | "
            f"{_cell(row['causes'])} | {_cell(row['consequences'])} | {_cell(row['safeguards'])} | "
            f"{_cell(row['scenario_id'])} | {_cell(row['lbe_class'])} | {_cell(row['computed_consequence'])} | "
            f"`{_cell(row['basis'])}` |"
        )
    lines.append("")
    return lines


def render_matrix(study: HazopStudy) -> str:
    """Return the whole study as markdown: method, nodes, coverage, worksheet, and the gaps.

    Ordered so that a reader who stops after the first screen has read the caveats rather than the
    conclusions. The method and provenance statement comes first, then what was studied, then what was
    *not*, and only then the worksheet.
    """
    coverage = study.coverage()
    lbe = summarise_study(study)
    method = method_citation()

    lines = [
        f"# HAZOP — {study.variant_id}",
        "",
        "<!-- GENERATED by msr_em.hazop.matrix.render_matrix. Do not edit by hand. -->",
        "",
        "## Method and provenance",
        "",
        f"Guidewords, their definitions, and the guideword-times-parameter procedure follow {method}.",
        "That citation covers the **method only**. Every cause, consequence and safeguard below is",
        "engineering judgement written for this repository, and each row's `basis` column names which",
        "internal rule table produced it:",
        "",
        *[f"- `{name}` — {description}" for name, description in sorted(BASES.items())],
        "",
        "The **Computed** column is empty on every row. Coupling a deviation to a simulated consequence",
        "is a later phase, so a consequence here is a qualitative statement and never a number.",
        f"The **LBE** column is empty on every row for a different reason: {NO_FREQUENCY_REASON}.",
        "",
        f"Scope studied: event classes {list(study.scope_event_categories)}, families {list(study.scope_scenario_families)}.",
        "",
        "## Study nodes",
        "",
        "Nodes are derived from the plant topology on every run — the primary loop in flow order, plus",
        "every interface that crosses a system boundary — so they cannot drift away from the design.",
        "",
        *_node_register(study),
        "## Coverage",
        "",
        f"- Nodes: {coverage.node_count}",
        f"- Deviations: {coverage.deviation_count} of {coverage.question_count} applicable "
        f"(parameter, guideword) questions ({coverage.question_coverage * 100:.1f} %)",
        f"- Guidewords exercised: {len(coverage.guidewords_examined)} of {len(coverage.guidewords_examined) + len(coverage.guidewords_unused)}"
        + ("" if coverage.guidewords_complete else f"; unused: {[word.value for word in coverage.guidewords_unused]}"),
        f"- Rule subjects reached: {[subject.value for subject in coverage.subjects_examined]}",
        f"- Deviations with no identified safeguard: {coverage.deviations_without_safeguards}",
        f"- Deviations with a computed consequence: {coverage.deviations_with_computed_consequence} "
        "(zero by construction — simulation coupling is a later phase)",
        f"- Deviations with no linked registry scenario: {coverage.deviations_without_scenario}",
        f"- Registry scenarios linked: {list(coverage.scenario_ids_linked)}",
        "",
    ]

    if coverage.nodes_without_deviations:
        lines += [
            f"- Nodes derived but not examined (no applicable guideword): {list(coverage.nodes_without_deviations)}",
            "",
        ]
    if coverage.nodes_on_fallback_parameters:
        lines += [
            "- Nodes whose parameter set came from the fallback rather than a kind or medium table, meaning "
            f"nobody has decided what to ask about them specifically: {list(coverage.nodes_on_fallback_parameters)}",
            "",
        ]
    if coverage.subject_rules_unreached:
        lines += [
            "- Rule tables that exist but were never reached, because no node resolved to these subjects: "
            f"{[subject.value for subject in coverage.subject_rules_unreached]}. "
            "These rules contributed nothing to this study; a populated table is not evidence of coverage.",
            "",
        ]
    if coverage.primary_loop_reason:
        lines += [
            f"- **No primary-loop component nodes were derived.** {coverage.primary_loop_reason}",
            "",
        ]

    lines += [
        "### Plant not covered by any node",
        "",
        (
            f"{len(coverage.uncovered_component_tags)} of the package's components have no study node, because node "
            "derivation covers the primary loop and the system boundaries and nothing else. This is a scoping "
            "decision with a known gap, not full coverage."
        ),
        "",
        (f"`{'`, `'.join(coverage.uncovered_component_tags)}`" if coverage.uncovered_component_tags else "_None._"),
        "",
        "## Licensing basis events (NEI 18-04)",
        "",
        lbe.data_gap,
        "",
        f"- Declared event classes of the linked scenarios: {dict(lbe.by_declared_class)}",
        f"- Computed LBE classes: {dict(lbe.by_class)}",
        "",
        "The declared classes come from the scenario registry, where they were chosen when each scenario",
        "was written. They are **not** a frequency-consequence classification and must not be presented as",
        "one. The computed column is empty because no registered scenario carries a cited frequency.",
        "",
        "## Worksheet",
        "",
        *_worksheet(study),
    ]

    unsafeguarded = study.unsafeguarded()
    if unsafeguarded:
        lines += [
            "## Deviations with no identified safeguard",
            "",
            "Read these first. A credible cause and a real consequence with nothing protecting against them is",
            "the most actionable output of a HAZOP.",
            "",
            *[f"- `{deviation.deviation_id}` — {deviation.statement}" for deviation in unsafeguarded],
            "",
        ]

    return "\n".join(lines) + "\n"


def write_matrix(path: Path, study: HazopStudy) -> Path:
    """Write the rendered markdown matrix to ``path`` and return it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_matrix(study), encoding="utf-8")
    return path
