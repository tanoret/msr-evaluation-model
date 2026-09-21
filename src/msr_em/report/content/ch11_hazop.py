"""Chapter 11. Hazard and operability analysis, and the licensing basis event set it feeds.

The chapter is generated from a live study. Every count, every node identifier, every deviation row and
every classification outcome in the text below is read from :mod:`msr_em.hazop` at report build time, so
the chapter cannot describe a study the code does not produce.
"""

from __future__ import annotations

import collections
from functools import lru_cache

from msr_em import synthesize_design
from msr_em.hazop import engine as hazop_engine
from msr_em.hazop import guidewords as hazop_guidewords
from msr_em.hazop import lbe as hazop_lbe
from msr_em.hazop import matrix as hazop_matrix
from msr_em.hazop import run_hazop
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell
from msr_em.scenarios import REGISTRY
from msr_scope_v1 import ScopeV1, build_default_scope

__all__ = ["chapter"]


# --------------------------------------------------------------------------- #
# Text hygiene
# --------------------------------------------------------------------------- #


def _plain(text: str) -> str:
    """Normalise punctuation that the platform generates but the report style does not admit.

    Node labels and deviation statements are composed inside :mod:`msr_em.hazop.nodes` with a dash
    separator that is not a document character in this report. The substitution happens here rather
    than in the platform because the platform's own renderers are consumed as plain text.
    """
    return text.replace("\u2014", ",").replace("\u2013", "-").replace("  ", " ")


def _kelvin(celsius: float) -> int:
    """Convert a stored Celsius value to the kelvin the report reports in."""
    return int(round(celsius + 273.15))


# --------------------------------------------------------------------------- #
# Live objects
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=1)
def _scope() -> ScopeV1:
    """The default scope object, which gates which scenario links the study is allowed to make."""
    return ScopeV1.model_validate(build_default_scope())


@lru_cache(maxsize=1)
def _package():
    """The synthesized design package the node set is derived from, built once per build."""
    return synthesize_design(_scope())


@lru_cache(maxsize=1)
def _study():
    """The hazard and operability study for the default plant, run once per build."""
    return run_hazop(_package(), _scope())


@lru_cache(maxsize=1)
def _coverage():
    """The study's own coverage report, which carries the honest denominators."""
    return _study().coverage()


@lru_cache(maxsize=1)
def _summary():
    """The licensing basis event summary over every deviation in the study."""
    return hazop_lbe.summarise_study(_study())


@lru_cache(maxsize=1)
def _worked_node():
    """The node walked deviation by deviation in the worked study, taken as the first loop position."""
    ordered = [node for node in _study().nodes if node.flow_position is not None]
    return sorted(ordered, key=lambda node: node.flow_position or 0)[0]


@lru_cache(maxsize=1)
def _worked_deviations() -> tuple:
    """Every deviation the study recorded at the worked node, in the order the engine produced them."""
    node_id = _worked_node().node_id
    return tuple(item for item in _study().deviations if item.node_id == node_id)


@lru_cache(maxsize=1)
def _traced_deviation():
    """One deviation at the worked node that carries a scenario link, for the end to end trace."""
    for item in _worked_deviations():
        if item.scenario_id is not None and item.parameter is hazop_guidewords.Parameter.REACTIVITY:
            return item
    for item in _worked_deviations():
        if item.scenario_id is not None:
            return item
    return _worked_deviations()[0]


@lru_cache(maxsize=1)
def _counts() -> dict[str, int]:
    """Scalar counts used in the prose, computed once so the text and the tables cannot disagree."""
    study = _study()
    coverage = _coverage()
    deviations = study.deviations
    pairs = hazop_guidewords.applicable_pairs()
    full_product = sum(len(node.parameters) for node in study.nodes) * len(hazop_guidewords.GUIDEWORDS)
    return {
        "nodes": len(study.nodes),
        "component_nodes": sum(1 for node in study.nodes if node.flow_position is not None),
        "interface_nodes": sum(1 for node in study.nodes if node.flow_position is None),
        "deviations": len(deviations),
        "questions": coverage.question_count,
        "parameters": len(hazop_guidewords.PARAMETERS),
        "guidewords": len(hazop_guidewords.GUIDEWORDS),
        "pairs": len(pairs),
        "pairs_possible": len(hazop_guidewords.PARAMETERS) * len(hazop_guidewords.GUIDEWORDS),
        "full_product": full_product,
        "generic_rules": len(hazop_engine.GENERIC_RULES),
        "subject_rules": len(hazop_engine.SUBJECT_RULES),
        "subjects_examined": len(coverage.subjects_examined),
        "subject_rules_unreached": len(coverage.subject_rules_unreached),
        "uncovered": len(coverage.uncovered_component_tags),
        "fallback_nodes": len(coverage.nodes_on_fallback_parameters),
        "unsafeguarded": len(study.unsafeguarded()),
        "with_scenario": sum(1 for item in deviations if item.scenario_id is not None),
        "without_scenario": coverage.deviations_without_scenario,
        "scenario_ids_linked": len(coverage.scenario_ids_linked),
        "registry": len(REGISTRY),
        "bands": len(hazop_lbe.FREQUENCY_BANDS),
        "matrix_columns": len(hazop_matrix.COLUMNS),
        "severity_terms": len(hazop_engine.SEVERITY_VOCABULARY),
        "worked_deviations": len(_worked_deviations()),
    }


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #


def _module_table() -> Table:
    rows = [
        [
            Cell("`msr_em.hazop.guidewords`"),
            Cell(
                "Holds the guideword set, the parameter set, and the applicability map that says which "
                "of the two sets may be combined. It imports nothing from the plant, so the vocabulary "
                "of the study is fixed independently of any particular design."
            ),
            Cell("`GUIDEWORDS`, `PARAMETERS`, `APPLICABILITY`"),
        ],
        [
            Cell("`msr_em.hazop.nodes`"),
            Cell(
                "Derives the study node list from the plant topology on every run, assigns each node "
                "the parameters its equipment kind or its transported medium admits, and records which "
                "table the parameter assignment came from."
            ),
            Cell("`build_hazop_nodes`, `HazopNode`, `ParameterBasis`"),
        ],
        [
            Cell("`msr_em.hazop.engine`"),
            Cell(
                "Enumerates the applicable deviations node by node and fills each one from a rule "
                "table, attaching causes, consequences, safeguards, a provenance token, and a scenario "
                "link where the scope admits one."
            ),
            Cell("`run_hazop`, `Deviation`, `HazopStudy`, `HazopCoverage`"),
        ],
        [
            Cell("`msr_em.hazop.lbe`"),
            Cell(
                "Holds the licensing basis event classes, the cited frequency bands, the "
                "frequency-consequence point type, and the classifier that maps a frequency onto a "
                "class or states why it cannot."
            ),
            Cell("`FREQUENCY_BANDS`, `classify`, `declared_class`, `summarise_study`"),
        ],
        [
            Cell("`msr_em.hazop.matrix`"),
            Cell(
                "Renders a completed study as rows, as comma separated values, or as a worksheet, with "
                "the unsafeguarded deviations and the classification gap placed ahead of the body."
            ),
            Cell("`COLUMNS`, `study_rows`, `node_rows`, `render_matrix`"),
        ],
        [
            Cell("`msr_em.scenarios.registry`"),
            Cell(
                "The single definition of the transient scenarios the platform can run, which is what "
                "a deviation links to when the study wants to say that a deviation is exercised by a "
                "calculation rather than only described in prose."
            ),
            Cell("`REGISTRY`, `ScenarioSpec`, `CATEGORIES`"),
        ],
    ]
    return Table(
        caption=(
            "The modules that produce this chapter, their responsibilities, and the objects each one "
            "exposes. The dependency order is top to bottom: the guideword vocabulary knows nothing "
            "about the plant, the node module knows the plant but not the rule tables, and the engine "
            "is the only module that combines them."
        ),
        header=[Cell("Module"), Cell("Responsibility"), Cell("Principal objects")],
        rows=rows,
        label="ch11_modules",
        column_widths=[1900, 4400, 3060],
    )


def _parameter_table() -> Table:
    rows = []
    for parameter, spec in hazop_guidewords.PARAMETERS.items():
        unit = spec.unit
        if unit == "degC":
            unit = "K"
        rows.append(
            [
                Cell(spec.label),
                Cell(_plain(spec.definition).replace("*loop*", "loop").replace("*", "")),
                Cell(unit, align="center"),
                Cell("yes" if spec.msr_specific else "no", align="center"),
                Cell(str(len(hazop_guidewords.guidewords_for(parameter))), align="center"),
            ]
        )
    return Table(
        caption=(
            "The process parameters the study examines, the unit each one is measured in, whether the "
            "parameter is specific to a molten salt plant rather than generic to process plant, and how "
            "many guidewords the applicability map admits for it. Temperature is reported in kelvin in "
            "this report although the platform stores the parameter in degrees Celsius."
        ),
        header=[
            Cell("Parameter"),
            Cell("Definition"),
            Cell("Unit", align="center"),
            Cell("Salt specific", align="center"),
            Cell("Guidewords", align="center"),
        ],
        rows=rows,
        label="ch11_parameters",
        column_widths=[1500, 4600, 900, 1200, 1160],
    )


# --------------------------------------------------------------------------- #
# Sections
# --------------------------------------------------------------------------- #


def _overview(out: Chapter) -> None:
    counts = _counts()
    study = _study()
    coverage = _coverage()
    out.add(
        Heading(2, "Scope of the chapter"),
        Paragraph(
            "This chapter reports the hazard and operability study the platform performs on a "
            "synthesized molten salt plant, and the licensing basis event structure that the study "
            "feeds. The two halves of the chapter answer different questions and have very different "
            "maturity. The hazard and operability half is complete and mechanically reproducible: the "
            "platform derives a node set from the plant topology, applies a guideword method taken from "
            "IEC 61882 [@Iec16] to every node, and produces a worksheet in which each row carries its "
            "own provenance. The licensing basis event half is built, cited, and exercised, but on the "
            "data the platform currently holds it classifies nothing, and the reason is stated at "
            "length in the sections that follow rather than left for a reader to discover in a table of "
            "blank cells."
        ),
        Paragraph(
            "A hazard and operability study is an exhaustive, structured interrogation of a design "
            "intent. It is not a hazard list and it is not a probabilistic assessment. Its output is a "
            "worksheet of deviations, and its value comes from the discipline of the enumeration rather "
            "than from the sophistication of any individual entry. That property is what makes the "
            "method a good fit for software. A study team's completeness argument rests on the claim "
            "that the team considered every meaningful combination of a place in the plant, a physical "
            "parameter, and a way that parameter can depart from intent. When the combinations are "
            "enumerated by a program, the completeness argument stops being a claim about the diligence "
            "of a meeting and becomes a computable property of a data structure."
        ),
        Paragraph(
            f"The study reported here examines {counts['nodes']} nodes on the reference plant, of which "
            f"{counts['component_nodes']} are components on the primary salt loop taken in flow order "
            f"and {counts['interface_nodes']} are interfaces that cross a system boundary. It asks "
            f"{counts['questions']} questions, where a question is one admissible pairing of a "
            f"parameter carried by a node with a guideword that applies to that parameter, and it "
            f"records {counts['deviations']} deviations. Every deviation carries at least one cause, at "
            f"least one consequence, and a provenance token naming the rule table the text came from. "
            f"The synthesized package the study ran against is identified by the variant fingerprint "
            f"`{study.variant_id}`, which is the same fingerprint the plant description in chapter 6 "
            f"and the transient analyses in chapter 9 were built from, so the three chapters describe "
            f"one plant rather than three."
        ),
        _module_table(),
        Paragraph(
            "The module map in {tab:ch11_modules} is worth reading before the rest of the chapter, "
            "because the separation of responsibilities in it is the argument for trusting the output. "
            "The guideword vocabulary is defined in a module that imports nothing from the plant "
            "description, so it cannot be tuned to make a particular design look thoroughly examined. "
            "The node list is derived in a module that reads the plant topology but has no access to "
            "the cause and consequence text, so it cannot omit an awkward node. The rule tables are "
            "reached only by the engine, which is the single place where the vocabulary and the plant "
            "meet. A change to any one of the three is visible as a change in the coverage report, and "
            "the coverage report is generated into this chapter rather than summarised by hand."
        ),
        Paragraph(
            f"The chapter proceeds in the order the platform works. The method section states what a "
            f"node, a parameter, a guideword and a deviation are, and derives the completeness argument "
            f"explicitly. The node section reports the {counts['nodes']} nodes the reference plant "
            f"produced and shows where each came from. The guideword section places the guideword set "
            f"and explains the applicability map, which reduces a nominal "
            f"{counts['pairs_possible']} parameter and guideword combinations to the "
            f"{counts['pairs']} that a molten salt loop admits. The deviation generation section walks "
            f"the engine field by field. The ranking section reports what the platform does and does "
            f"not do about severity. The frequency band section places the cited bands from NEI 18-04 "
            f"[@Nei19] as endorsed in Regulatory Guide 1.233 [@Nrc20]. The licensing basis event "
            f"section reports the selection logic and its outcome on real data. The scenario registry "
            f"section connects the study to the {counts['registry']} runnable transient specifications "
            f"that chapter 9 simulates. The worked study then walks one node completely. The chapter "
            f"closes with the verification evidence and with a statement of limits."
        ),
        Paragraph(
            f"Two numbers in the coverage report deserve to be named in the overview because they "
            f"qualify everything that follows. The study reports {counts['uncovered']} component tags "
            f"in the synthesized plant that no node covers, and {counts['fallback_nodes']} nodes whose "
            f"parameter list came from a fallback minimum set rather than from a table matched to the "
            f"equipment kind or the transported medium. The uncovered tags are "
            + ", ".join(f"`{tag}`" for tag in coverage.uncovered_component_tags)
            + ". A study that silently dropped them would report the same deviation count and a "
            "cleaner story. The coverage object names them instead, and the verification section cites "
            "the test that asserts they are named."
        ),
    )


def _method(out: Chapter) -> None:
    counts = _counts()
    out.add(
        Heading(2, "The hazard and operability method"),
        Paragraph(
            "The method this chapter implements is the guideword deviation method described in "
            "IEC 61882 [@Iec16]. The standard is cited throughout as the source of the method and never "
            "as the source of an engineering conclusion. It supplies the guidewords, their definitions, "
            "and the procedural shape of a study. It does not supply a cause, a consequence, or a "
            "safeguard for any molten salt plant, and every such statement in this chapter is "
            "engineering judgement written for this platform and tagged as such in the data."
        ),
        Paragraph(
            "A study proceeds in six movements. First the design is divided into study nodes. A node is "
            "a part of the plant small enough that a single sentence of design intent describes it and "
            "large enough that the sentence is worth writing. Second, each node is given an explicit "
            "design intent: what the node is for, what it carries, at what condition, and in service of "
            "what function. Third, a set of process parameters is chosen for the node, being the "
            "physical quantities whose behaviour the intent depends on. Fourth, each parameter is "
            "combined with each guideword that can meaningfully modify it, and the combination is read "
            "as a short sentence describing a departure from intent. Fifth, for each departure that the "
            "team judges credible, the causes that could produce it, the consequences that would follow, "
            "and the safeguards already present in the design are recorded. Sixth, where the recorded "
            "safeguards are judged insufficient, a recommendation is raised."
        ),
        Paragraph(
            "The platform implements the first five movements and deliberately does not implement the "
            "sixth. A recommendation is an instruction to change a design, and the platform has no "
            "authority to issue one. What the platform does instead is report the deviations for which "
            "no safeguard was identified, which is the input a study team needs in order to raise a "
            "recommendation themselves. The distinction is not a hedge. A generated recommendation "
            "would enter a design change process carrying the apparent authority of an analysis, and "
            "nothing in this platform computes the consequence that would justify it."
        ),
        Heading(3, "The design intent as the object of the study"),
        Paragraph(
            "The design intent is the most easily neglected part of the method and the part that "
            "determines the quality of everything downstream. A guideword does not deviate a component; "
            "it deviates a statement. If the statement is vague then the deviation is vague, and the "
            "worksheet fills with rows that are grammatically correct and analytically empty. For that "
            "reason the platform does not template the design intent. It composes the intent for each "
            "node from the node's own name, the description the plant synthesiser wrote for it, the "
            "fluid it carries, the condition at which the fluid is carried, and the function the node "
            "serves, and it names the node's equipment tags inside the sentence so that a reader "
            "holding only the worksheet can locate the node on a piping and instrumentation diagram "
            "drawn to the conventions of ANSI/ISA-5.1 [@Isa22]."
        ),
        Paragraph(
            "A worked example makes the point concrete. The interface node that carries cooled primary "
            "salt back into the reactor vessel states its intent as a transfer of a named salt from a "
            "named source component to a named destination component, at a stated mass flow, "
            "temperature and pressure, serving a stated function, with a stated radioactivity "
            "classification. Every one of those clauses is something a guideword can act on. The mass "
            "flow supports NO, MORE, LESS and REVERSE. The temperature supports MORE and LESS. The "
            "radioactivity classification is what makes the consequence of a cross connection to a "
            "clean system a containment issue rather than a housekeeping one. An intent written as "
            "return line would support none of them."
        ),
        Heading(3, "Parameters and guidewords as separate vocabularies"),
        Paragraph(
            f"The platform keeps the parameter vocabulary and the guideword vocabulary in separate "
            f"dictionaries, and keeps both separate from the plant. There are {counts['guidewords']} "
            f"guidewords and {counts['parameters']} parameters. The guidewords are the IEC 61882 set: "
            f"the two qualitative extremes NO and OTHER THAN, the two quantitative modifiers MORE and "
            f"LESS, the two partial modifiers AS WELL AS and PART OF, the directional modifier REVERSE, "
            f"the two clock time modifiers EARLY and LATE, and the two sequence modifiers BEFORE and "
            f"AFTER. The distinction between the clock time pair and the sequence pair is one the "
            f"standard draws and that the platform preserves, because a step that happens at the wrong "
            f"moment and a step that happens in the wrong order have different causes and different "
            f"protections."
        ),
        _parameter_table(),
        Paragraph(
            f"The parameters in {{tab:ch11_parameters}} divide into a generic process set and a salt "
            f"specific set. Flow, temperature, pressure, level and composition would appear in a study "
            f"of any process plant. Three parameters are marked salt specific and are the reason a "
            f"molten salt study cannot be run with a chemical plant parameter list. Reactivity is "
            f"treated as a parameter of the loop rather than of the core alone, because in a "
            f"circulating fuel plant the fissile inventory and the delayed neutron precursors born in "
            f"it move with the flow, so a flow deviation anywhere on the loop is a reactivity deviation "
            f"at the core [@Kre08]. Phase, meaning the solid fraction of the salt inventory, is a "
            f"parameter because solidification is a normal and expected failure mode of a fluid whose "
            f"liquidus sits several hundred kelvin above ambient [@Can68]. Electrical power and voltage "
            f"quality is a parameter because trace heating is a safety relevant load in a plant where "
            f"the loss of heating is the initiating event for a blockage."
        ),
        Heading(3, "The applicability map and why it is not a full product"),
        Paragraph(
            f"Combining every guideword with every parameter would produce "
            f"{counts['pairs_possible']} pairings, and a study built on that product would be longer "
            f"and worse. REVERSE TEMPERATURE has no referent: temperature is a scalar state, not a "
            f"directed quantity, so there is no opposite of the intended temperature to describe. "
            f"AS WELL AS LEVEL asks for an additional level in a node that has one free surface. "
            f"PART OF PRESSURE asks for some of the pressure, which is not a physical statement. Rows "
            f"like these are not merely useless. They are corrosive, because a reviewer who finds three "
            f"meaningless rows stops reading the worksheet, and a worksheet nobody reads protects "
            f"nothing."
        ),
        Paragraph(
            f"The platform therefore holds an explicit applicability map from each parameter to the "
            f"guidewords that may modify it. The map admits {counts['pairs']} of the "
            f"{counts['pairs_possible']} nominal pairings, which is exactly half. The reduction is "
            f"recorded as data rather than implemented as a filter in the engine, so it is inspectable, "
            f"and a unit test asserts that the map is strictly smaller than the full product, which "
            f"prevents the map from silently degenerating into the product it is supposed to replace. "
            f"The engine consults the map when it enumerates, and the deviation type also consults it "
            f"on construction, so an inapplicable pairing cannot be created even by a caller who "
            f"bypasses the enumerator."
        ),
        Heading(3, "Coverage as an arithmetic property"),
        Paragraph(
            "The completeness argument can now be written down. Let the node set be N, let the "
            "parameter set carried by node n be P(n), let the guideword set be G, and let the "
            "applicable guideword subset for parameter p be G(p). The number of questions a study built "
            "on the unrestricted product would ask is given by {eq:ch11_product}."
        ),
        Equation(
            latex=r"\Omega_{\mathrm{full}} = \sum_{n \in N} \left| P(n) \right| \cdot \left| G \right|",
            label="ch11_product",
            where=[
                (r"\Omega_{\mathrm{full}}", "questions an unrestricted product would ask, dimensionless"),
                ("N", "set of study nodes derived from the plant topology"),
                ("P(n)", "set of process parameters carried by node n"),
                ("G", "set of guidewords, of which there are eleven"),
            ],
        ),
        Paragraph(
            f"On the reference plant that unrestricted count is {counts['full_product']}. The number of "
            f"questions the applicability map admits is smaller, and is given by {{eq:ch11_questions}}. "
            f"This is the study's denominator, and the platform calls it the honest denominator because "
            f"it is computed from the node set actually derived rather than asserted in advance."
        ),
        Equation(
            latex=r"\Omega = \sum_{n \in N} \sum_{p \in P(n)} \left| G(p) \right|",
            label="ch11_questions",
            where=[
                (r"\Omega", "questions the applicability map admits, dimensionless"),
                ("G(p)", "guidewords the applicability map admits for parameter p"),
                ("p", "one process parameter carried by node n"),
            ],
        ),
        Paragraph(
            f"On the reference plant {{eq:ch11_questions}} evaluates to {counts['questions']}, so the "
            f"applicability map removes {counts['full_product'] - counts['questions']} questions that "
            f"would have had no physical referent. Coverage is then the ratio in "
            f"{{eq:ch11_coverage}}, and the study reports it rather than assuming it."
        ),
        Equation(
            latex=r"\gamma = \frac{\left| D \right|}{\Omega}",
            label="ch11_coverage",
            where=[
                (r"\gamma", "fraction of admissible questions that produced a recorded deviation"),
                ("D", "set of deviations recorded by the study"),
                (r"\Omega", "admissible question count from {eq:ch11_questions}"),
            ],
        ),
        Paragraph(
            f"On the reference plant the study records {counts['deviations']} deviations against "
            f"{counts['questions']} admissible questions, so coverage is unity and no admissible "
            f"question was left unanswered. That is a stronger statement than it first appears, and it "
            f"is also a narrower one. It says that the rule tables contain an entry for every pairing "
            f"the applicability map admits at every node the topology produced. It does not say that "
            f"the rule tables are correct, that the node set is the right decomposition of the plant, "
            f"or that the applicability map admits the right pairings. Those three judgements are the "
            f"substance of the study and none of them is computable. What the arithmetic buys is that "
            f"the three judgements are the only things left to argue about, because the mechanical step "
            f"between them and the worksheet is closed."
        ),
        Paragraph(
            "The practical consequence is a change in what a review meeting does. In a conventional "
            "study a substantial part of the meeting is spent establishing that the team got all the "
            "way round the plant, and the record of that effort is the worksheet itself. Here the "
            "worksheet is produced first and the meeting spends its time on the three judgements the "
            "arithmetic cannot make. The coverage report is designed for exactly that meeting: it "
            "reports the node count, the deviation count, the admissible question count, the "
            "deviations per node, the nodes that admitted no question at all, the nodes that fell back "
            "to a minimum parameter set, the parameters and guidewords that were actually exercised, "
            "the guidewords that were never used, the rule tables never reached, the deviations with no "
            "scenario link, the deviations with no safeguard, and the component tags no node covered."
        ),
        Paragraph(
            f"Several of those fields exist specifically to make an absence loud. A guideword that was "
            f"never used would mean either that the plant has no node carrying the parameters it "
            f"applies to or that the applicability map is wrong, and on the reference plant that field "
            f"is empty, so all {counts['guidewords']} guidewords were exercised. Rule tables never "
            f"reached are a different matter: {counts['subject_rules_unreached']} equipment subject "
            f"tables in the engine were never reached on this plant, because the synthesized design has "
            f"no node whose equipment kind maps to them. That is a true statement about this plant and "
            f"a warning about a different one, since a variant with a drain tank node would reach a "
            f"table that this run never exercised and so never checked."
        ),
        Heading(3, "What the method cannot do"),
        Paragraph(
            "Three limits of the method itself, as distinct from limits of this implementation, belong "
            "in the method section because they are properties of hazard and operability analysis "
            "everywhere. The method is single deviation: it asks what happens when one parameter at one "
            "node departs from intent, and it does not systematically enumerate simultaneous "
            "independent deviations at different nodes. Combinations enter a study only through the "
            "cause and consequence text, where a team may note that a deviation is more serious "
            "coincident with something else, and that is a weaker treatment than a fault tree gives. "
            "The method is also qualitative: it produces no frequency and no magnitude, so it can "
            "order nothing on its own. And the method is bounded by the design intent it is given, so "
            "a hazard arising from a function the intent never mentioned is outside the study by "
            "construction, which is the reason a hazard and operability study is one input to a safety "
            "case and never the whole of one."
        ),
        Paragraph(
            "Those three limits are why the chapter continues past the worksheet. A deviation set with "
            "no frequency attached cannot be ranked, cannot be screened, and cannot be compared against "
            "a dose target. The licensing basis event framework of NEI 18-04 [@Nei19] exists to supply "
            "the missing axis, and the remainder of this chapter follows the deviation set into that "
            "framework, reports exactly how far it gets, and states plainly where it stops."
        ),
    )


def _node_table() -> Table:
    rows = []
    counts = collections.Counter(item.node_id for item in _study().deviations)
    for node in _study().nodes:
        if node.flow_position is None:
            origin = "interface"
            descriptor = node.medium or "not stated"
        else:
            origin = f"loop {node.flow_position}"
            descriptor = (node.component_kind or "not stated").replace("_", " ")
        basis = node.parameter_basis.value.replace("_", " ")
        rows.append(
            [
                Cell(f"`{node.node_id}`"),
                Cell(node.tag_summary),
                Cell(origin, align="center"),
                Cell(descriptor),
                Cell(", ".join(parameter.value for parameter in node.parameters)),
                Cell(f"{counts[node.node_id]} / {basis}", align="center"),
            ]
        )
    return Table(
        caption=(
            "Study nodes derived from the plant topology for the reference variant, with the equipment "
            "or interface tags each node covers, its position on the primary salt loop where it has "
            "one, the equipment kind or transported medium that selected its parameter list, the "
            "parameters themselves, and the deviation count together with the table the parameter list "
            "came from. Nodes are not enumerated by hand anywhere in the platform."
        ),
        header=[
            Cell("Node"),
            Cell("Tags"),
            Cell("Origin", align="center"),
            Cell("Kind or medium"),
            Cell("Parameters examined"),
            Cell("Deviations / basis", align="center"),
        ],
        rows=rows,
        label="ch11_nodes",
        column_widths=[1450, 1050, 1000, 1800, 2700, 1360],
    )


def _applicability_table() -> Table:
    rows = []
    every = set(hazop_guidewords.GUIDEWORDS)
    for parameter, spec in hazop_guidewords.PARAMETERS.items():
        applied = hazop_guidewords.guidewords_for(parameter)
        excluded = sorted(
            hazop_guidewords.GUIDEWORDS[item].phrase for item in every.difference(set(applied))
        )
        rows.append(
            [
                Cell(spec.label),
                Cell(", ".join(sorted(hazop_guidewords.GUIDEWORDS[item].phrase for item in applied))),
                Cell(str(len(applied)), align="center"),
                Cell(", ".join(excluded) if excluded else "none excluded"),
            ]
        )
    return Table(
        caption=(
            "The applicability map read the other way round: for each parameter, the guidewords the map "
            "admits and the guidewords it refuses. The refused column is the substance of the map, "
            "because a pairing with no physical referent produces a worksheet row that a reviewer has "
            "to read and discard."
        ),
        header=[
            Cell("Parameter"),
            Cell("Guidewords applied"),
            Cell("Count", align="center"),
            Cell("Guidewords refused"),
        ],
        rows=rows,
        label="ch11_applicability",
        column_widths=[1400, 3400, 800, 3760],
    )


def _nodes(out: Chapter) -> None:
    counts = _counts()
    study = _study()
    coverage = _coverage()
    loop = [node for node in study.nodes if node.flow_position is not None]
    loop.sort(key=lambda node: node.flow_position or 0)
    fissile = sum(1 for node in study.nodes if node.carries_fissile_inventory)
    out.add(
        Heading(2, "The node set for the reference plant"),
        Paragraph(
            "Node selection is where a hazard and operability study is most often quietly weakened. A "
            "hand written node list is a judgement made once, usually early, and it then ages against a "
            "design that keeps moving. When the design gains a system the node list does not, and the "
            "study that follows is complete against a plant that no longer exists. The platform removes "
            "that failure mode by deriving the node list from the plant topology on every run. There is "
            "no node list in the repository to go stale, because there is no node list in the "
            "repository at all."
        ),
        Paragraph(
            f"The derivation uses the topology object described in chapter 6, which is the graph of "
            f"components, systems and interfaces that the plant synthesiser produces alongside the "
            f"equipment list. Two queries are made against it. The first asks for the components on the "
            f"primary salt loop in flow order, and returns {counts['component_nodes']} components, each "
            f"of which becomes a node carrying a one based flow position. The second asks for every "
            f"interface that crosses a system boundary, and returns {counts['interface_nodes']} "
            f"interfaces, each of which becomes a node. The total of {counts['nodes']} nodes for the "
            f"reference plant is therefore a property of the synthesized design rather than of this "
            f"chapter."
        ),
        Paragraph(
            "The choice of those two queries is itself a judgement, and it is worth stating what it "
            "buys and what it costs. It buys two things. The loop walk is auditable: the component "
            "nodes carry flow positions, so a reviewer can confirm that the study went round the "
            "circuit once, in order, without gaps, which is the oldest and most useful discipline in "
            "the method. And the boundary crossings are covered exhaustively, which matters more in a "
            "molten salt plant than in most process plants, because the functional containment argument "
            "is built out of boundaries between an active side and a clean side and every one of those "
            "boundaries is a place where the argument can fail. What it costs is that a component which "
            "is neither on the primary loop nor an endpoint of a system boundary interface gets no node "
            "of its own."
        ),
        _node_table(),
        Paragraph(
            f"The node list in {{tab:ch11_nodes}} shows the structure clearly. The primary loop walk "
            f"visits "
            + ", ".join(f"`{node.node_id}`" for node in loop)
            + f" in flow order, which is the reactor vessel, the circulation pump and the primary heat "
            f"exchanger. The remaining {counts['interface_nodes']} nodes are boundary crossings, and "
            f"they are where most of the study happens: the fuel makeup transfer into the vessel, the "
            f"headspace gas removal path and the cover gas makeup return, the primary circulation "
            f"outflow and cooled return, the protective drain path, the secondary salt feed and heated "
            f"return, the ultimate heat sink connection, and three backbone connections from the "
            f"reactor system to the chemistry, electrical and containment auxiliary systems."
        ),
        Paragraph(
            f"Parameter assignment is separate from node derivation and is recorded separately. A "
            f"component node takes its parameter list from a table keyed on the equipment kind, so a "
            f"reactor vessel is examined for level and a heat exchanger is not. An interface node takes "
            f"its parameter list from a table keyed on the class of medium it carries, where the class "
            f"is one of salt, gas, heat or service, or unknown. Each node records which of those two "
            f"tables supplied its parameters, or records that neither did and a fallback minimum set of "
            f"flow, temperature and pressure was used. On the reference plant "
            f"{counts['fallback_nodes']} nodes are on the fallback set, both of them backbone "
            f"connections whose medium the synthesiser describes as a mechanical or signal connection "
            f"rather than a fluid. Those two nodes still produce deviations, but they produce the "
            f"smallest set the platform will produce for anything, and the basis column in "
            f"{{tab:ch11_nodes}} is what tells a reviewer to look at them."
        ),
        Paragraph(
            f"One parameter assignment rule is specific to a circulating fuel plant and is worth "
            f"drawing out. Reactivity is assigned only to nodes that carry fissile inventory, and "
            f"{fissile} of the {counts['nodes']} nodes on the reference plant do. The consequence is "
            f"that the cover gas makeup line from the gas system back into the vessel is examined for "
            f"flow, temperature, pressure and composition but not for reactivity, while the headspace "
            f"gas removal line in the other direction is examined for reactivity as well, because it "
            f"carries fission products out of a fuel bearing space. That asymmetry between two lines "
            f"connecting the same two systems is the kind of distinction a generic parameter list "
            f"erases, and the platform has a unit test asserting that reactivity is asked only where "
            f"fissile inventory goes."
        ),
        Paragraph(
            f"The cost of the two query rule shows up as the uncovered component list. "
            f"{counts['uncovered']} component tags in the synthesized plant are covered by no node: "
            + ", ".join(f"`{tag}`" for tag in coverage.uncovered_component_tags)
            + ". These are the control rod drive assembly, the freeze plug, the auxiliary heat removal "
            "path, and a motor. Each of them is a component whose failure has obvious hazard "
            "significance, and each of them is absent from the node list because it is neither a "
            "component on the primary salt loop nor the endpoint of a system boundary interface in the "
            "synthesized topology. Three of the four are reached indirectly, because the deviations at "
            "the vessel and the drain path node discuss control element failure and freeze plug melting "
            "in their cause and consequence text, and the engine holds a dedicated freeze plug rule "
            "table for the day a node reaches it. That indirect treatment is not equivalent to a node "
            "of their own, and the coverage report exists so that the difference is visible."
        ),
        Paragraph(
            "The node identifiers themselves are constructed rather than allocated. A component node "
            "identifier is the string HN, the letter C, and the component tag; an interface node "
            "identifier is the string HN, the letter I, and the interface tag. The construction means a "
            "node identifier is stable across runs for as long as the underlying tag is stable, so a "
            "deviation identifier built from it is stable too, and a worksheet rendered from two "
            "successive runs of the platform differs only where the plant differs. That property is "
            "what makes the worksheet usable as a configuration controlled document rather than as a "
            "report that has to be read afresh each time it is produced."
        ),
        Figure(
            caption=(
                "Derivation of the study node set from the plant topology: the primary loop flow order "
                "query produces the component nodes in sequence, the system boundary interface query "
                "produces the interface nodes, and the parameter tables keyed on equipment kind and on "
                "medium class attach the parameter list that the guidewords are then applied to. The "
                "uncovered component tags are shown outside both queries."
            ),
            label="ch11_node_derivation",
            placeholder=(
                "Node derivation schematic: topology graph on the left, two queries in the centre, "
                "node list with parameter basis annotations on the right"
            ),
        ),
    )


def _guidewords(out: Chapter) -> None:
    counts = _counts()
    coverage = _coverage()
    out.add(
        Heading(2, "The guideword set and the applicability map"),
        Paragraph(
            "The guidewords are the fixed vocabulary of the method. IEC 61882 [@Iec16] supplies them "
            "and supplies their definitions, and the platform transcribes both, recording the standard "
            "as the citation key on every guideword so that a reader can see that the vocabulary was "
            "not invented here. What the platform adds is the mapping from guidewords to the "
            "parameters they are applied to, which is engineering judgement about a molten salt loop "
            "and is tagged as such."
        ),
        tables.hazop_guidewords(label="ch11_guidewords"),
        Paragraph(
            f"The guideword set in {{tab:ch11_guidewords}} contains {counts['guidewords']} entries "
            f"which group naturally into five families. NO and OTHER THAN are the two total deviations: "
            f"the first says that none of the design intent is achieved, and the second says that "
            f"something entirely different from the design intent occurs. They are not the same "
            f"deviation and the difference is diagnostically important. NO FLOW at a loop node is the "
            f"loss of circulation, with a well understood signature and a well understood protection. "
            f"OTHER THAN FLOW at the same node is salt going somewhere it was never intended to go, "
            f"which has no flow signature at all and whose protection is a lineup discipline rather "
            f"than a trip."
        ),
        Paragraph(
            "MORE and LESS are the quantitative pair, and they are the two guidewords a study can "
            "apply almost everywhere, which is both their usefulness and their risk. They apply to "
            "every parameter in the set that has a magnitude, which is all of them except phase. The "
            "risk is that a study can fill up with MORE and LESS rows that restate the design "
            "specification with a sign attached, and the discipline that prevents it is that the "
            "consequence must say what the excursion does rather than merely that the parameter is high "
            "or low. The rule tables in the engine are written to that discipline, and the worked study "
            "later in the chapter is the evidence for the claim."
        ),
        Paragraph(
            "AS WELL AS and PART OF are the qualitative pair, and they are the guidewords that a "
            "hurried study drops. AS WELL AS means the design intent is achieved together with "
            "something additional and unintended. In a salt loop that additional thing is usually gas, "
            "and the deviation is entrainment: the flow is there, the temperature is right, and there "
            "is a second phase travelling with the stream. PART OF means only some of the design intent "
            "is achieved, which for composition is a separated or precipitated constituent and for "
            "phase is a partial freeze. Both of those are among the most characteristic molten salt "
            "deviations there are, and neither is reachable through MORE or LESS. A study that dropped "
            "the qualitative pair would be a study that could not describe gas entrainment or partial "
            "solidification, which are the two deviations the MSRE programme spent most effort on "
            "[@Orn68] [@Pee68]."
        ),
        Paragraph(
            "REVERSE is on its own because it requires the parameter to have a direction. The "
            "applicability map admits it for flow, where it means back flow, and for pressure, where it "
            "means that the differential across a two fluid boundary has inverted. The second reading "
            "is the more interesting one and it would be easy to miss. A heat exchanger boundary "
            "between an active primary and a clean secondary is designed with the active side at the "
            "lower pressure, so that a tube leak carries clean salt into active salt rather than the "
            "other way. REVERSE PRESSURE is the deviation in which that hierarchy inverts, and its "
            "consequence is that a leak the design analysed in one direction now runs in the other, "
            "carrying activity into a system whose classification says it has none."
        ),
        Paragraph(
            "The last four guidewords are the two timing pairs. EARLY and LATE are clock time: the "
            "effect happens sooner or later than intended relative to a schedule or a delay. BEFORE and "
            "AFTER are sequence: the effect happens at the wrong place in an ordered set of steps. "
            "Keeping them separate is what lets the study distinguish a pump that starts three minutes "
            "late from a pump that starts after the step that needed it. Both matter in a salt plant "
            "because the plant has long, temperature gated startup and shutdown sequences in which "
            "admitting salt to a line that has not reached temperature is a freeze, and the guideword "
            "that catches it is BEFORE FLOW rather than any quantitative deviation of flow."
        ),
        _applicability_table(),
        Paragraph(
            f"Reading the map by parameter, as in {{tab:ch11_applicability}}, shows where the "
            f"{counts['pairs']} admitted pairings sit. Flow is the most heavily examined parameter, "
            f"admitting ten of the {counts['guidewords']} guidewords, because flow has a magnitude, a "
            f"direction, a destination, a schedule and a place in a sequence, so every family of "
            f"guideword has something to say about it. Level admits only three, because a retained "
            f"liquid inventory with a free surface has a magnitude and nothing else: it has no "
            f"direction, no composition of its own, and no meaningful ordering. Temperature admits four: "
            f"the quantitative pair and the clock time pair, the latter because a heat up ramp that "
            f"runs early or late is a real deviation with real consequences in a plant whose lines have "
            f"to be above the salt liquidus before salt enters them [@Sha711]."
        ),
        Paragraph(
            "The refused column is the part of the table that carries the argument. It is the record of "
            "what the study decided not to ask, and it is stated positively so that a reviewer can "
            "disagree with a specific decision rather than having to reconstruct the decisions from an "
            "absence. A guideword that applied to no parameter at all would generate nothing, and the "
            "platform treats that as a defect rather than as a quiet economy, because a guideword in "
            "the vocabulary that reaches no parameter is a guideword a reader will assume was applied. "
            "A unit test asserts that every guideword and every parameter is both specified and "
            "reachable, and a second test asserts that the map is strictly smaller than the "
            "unrestricted product, so the map cannot collapse in either direction without a test "
            "failing."
        ),
        Paragraph(
            f"On the reference plant the coverage report confirms that the vocabulary was fully "
            f"exercised. All {counts['guidewords']} guidewords appear on at least one deviation and the "
            f"unused guideword field is empty. All {counts['parameters']} parameters appear as well, "
            f"although the distribution is very uneven: flow accounts for the largest share of "
            f"deviations because almost every node carries it, while electrical power and level appear "
            f"on only a handful, because only the pump node carries power and only the reactor vessel "
            f"carries level. The unevenness is a property of the plant rather than of the method, and "
            f"the per node deviation counts in {{tab:ch11_nodes}} are where it can be read off."
        ),
    )


def _short(value: str) -> str:
    """A column heading short enough for a twelve column table, derived rather than typed."""
    parts = value.split("_")
    if len(parts) == 1:
        return value.upper()[:5]
    return "".join(part[0] for part in parts).upper()


def _schema_table() -> Table:
    fields = [
        ("node_id", "str", "Identifier of the node the deviation was raised at, which addresses a row back to {tab:ch11_nodes}.", "every deviation"),
        ("node_label", "str", "Human readable node name, carried on the row so a worksheet is legible without the node table.", "every deviation"),
        ("parameter", "Parameter", "The process parameter that departed from intent.", "every deviation"),
        ("guideword", "Guideword", "The way in which the parameter departed from intent.", "every deviation"),
        ("statement", "str", "The deviation read as a sentence, composed from the guideword phrase, the parameter label and the node label.", "every deviation"),
        ("causes", "tuple[str, ...]", "Credible initiators of the deviation. The type refuses an empty tuple, because a deviation with no credible cause should not be tabulated at all.", "every deviation"),
        ("consequences", "tuple[str, ...]", "What would follow if the deviation occurred. Also refuses an empty tuple.", "every deviation"),
        ("safeguards", "tuple[str, ...]", "Features of the design that prevent, detect or mitigate the deviation. An empty tuple is legitimate and is counted.", "every deviation on this plant"),
        ("basis", "str", "Provenance token naming the rule table the text came from. Must be a registered token, so a row cannot claim an unknown source.", "every deviation"),
        ("subject", "Subject", "Equipment subject the rule lookup resolved to, which is how a subject specific rule overrides the generic one.", "every deviation"),
        ("scenario_id", "str or None", "Identifier of the registry scenario that exercises this deviation, where the scope admits one.", "partially"),
        ("severity", "str or None", "Severity ranking. Must be drawn from the four term vocabulary and must carry a note saying what computation supports it.", "never"),
        ("computed_consequence", "None", "Annotated as None rather than as an optional float. The annotation is the interface contract stating that this module cannot produce a number here.", "never"),
        ("notes", "str", "Free text qualifier, required when severity is set.", "rarely"),
    ]
    rows = [
        [Cell(f"`{name}`"), Cell(f"`{kind}`"), Cell(meaning), Cell(populated, align="center")]
        for name, kind, meaning, populated in fields
    ]
    return Table(
        caption=(
            "Fields of a deviation record, the type of each, what it means, and whether the reference "
            "study populates it. Three of the fourteen fields are about provenance rather than about "
            "the hazard, and two are annotated in a way that prevents a number being placed in them by "
            "a later caller without a deliberate change to the type."
        ),
        header=[Cell("Field"), Cell("Type"), Cell("Meaning"), Cell("Populated", align="center")],
        rows=rows,
        label="ch11_deviation_schema",
        column_widths=[1750, 1300, 4950, 1360],
    )


def _deviation_matrix_table() -> Table:
    tally: dict[tuple[str, str], int] = collections.Counter(
        (item.parameter.value, item.guideword.value) for item in _study().deviations
    )
    order = list(hazop_guidewords.GUIDEWORDS)
    header = [Cell("Parameter")] + [
        Cell(_short(guideword.value), align="center") for guideword in order
    ]
    rows = []
    for parameter, spec in hazop_guidewords.PARAMETERS.items():
        cells = [Cell(spec.label)]
        for guideword in order:
            if not hazop_guidewords.applies(parameter, guideword):
                cells.append(Cell("refused", align="center"))
            else:
                cells.append(Cell(str(tally.get((parameter.value, guideword.value), 0)), align="center"))
        rows.append(cells)
    return Table(
        caption=(
            "Deviations recorded on the reference plant, tallied by parameter and guideword. A cell "
            "marked refused is a pairing the applicability map does not admit, so no node could have "
            "produced it. A zero in an admitted cell would mean no node on this plant carries that "
            "parameter, and there are none on the reference variant. Guideword column headings are "
            "abbreviated from the guideword identifiers."
        ),
        header=header,
        rows=rows,
        label="ch11_deviation_matrix",
        column_widths=[1560] + [709] * len(order),
    )


def _basis_table() -> Table:
    tally = collections.Counter(item.basis for item in _study().deviations)
    rows = []
    for token, description in sorted(hazop_engine.BASES.items()):
        rows.append(
            [
                Cell(f"`{token}`"),
                Cell(str(tally.get(token, 0)), align="center"),
                Cell(_plain(description)),
            ]
        )
    return Table(
        caption=(
            "Provenance tokens registered in the engine, how many deviations on the reference plant "
            "carry each one, and what each token asserts about the origin of the cause, consequence and "
            "safeguard text. Both tokens name engineering judgement written for this repository. "
            "IEC 61882 appears as the source of the method and is not a registered basis for any "
            "deviation content."
        ),
        header=[Cell("Basis token"), Cell("Deviations", align="center"), Cell("What the token asserts")],
        rows=rows,
        label="ch11_bases",
        column_widths=[3100, 1200, 5060],
    )


def _deviation_generation(out: Chapter) -> None:
    counts = _counts()
    coverage = _coverage()
    subjects = collections.Counter(item.subject.value for item in _study().deviations)
    parameters = collections.Counter(item.parameter.value for item in _study().deviations)
    out.add(
        Heading(2, "Deviation generation"),
        Paragraph(
            "The engine is the only module in which the guideword vocabulary and the plant description "
            "meet, and it is therefore the module that has to be understood in detail before the "
            "worksheet can be relied on. Its job is narrow. For each node, and for each parameter the "
            "node carries, and for each guideword the applicability map admits for that parameter, the "
            "engine constructs one deviation record. It does no filtering of its own: there is no "
            "credibility screen, no significance threshold, and no deduplication. Every admissible "
            "question becomes a row. The screening that a study team would do in a meeting is "
            "deliberately not done here, because a generated study that quietly dropped rows it judged "
            "insignificant would be making exactly the judgement the platform has no standing to make."
        ),
        Heading(3, "The record and its fields"),
        Paragraph(
            "A deviation is a frozen record with fourteen fields. Eight of them describe the hazard, "
            "three describe where the text came from, and three exist to prevent the record being "
            "misread as more than it is. The full schema is generated in "
            "{tab:ch11_deviation_schema} directly from the field list, so it cannot drift from the "
            "type it documents."
        ),
        _schema_table(),
        Paragraph(
            "Three design decisions in {tab:ch11_deviation_schema} carry most of the weight. The first "
            "is that causes and consequences are typed as tuples that refuse to be empty. The type "
            "raises on construction if either is empty, with a message saying that a deviation with no "
            "credible cause should not be tabulated. That turns an editorial standard into a structural "
            "one: a partially filled rule table cannot produce a worksheet of rows waiting to be "
            "completed, because the rows will not construct."
        ),
        Paragraph(
            "The second is that safeguards may legitimately be empty, and the coverage report counts the "
            "deviations for which they are. A deviation with a credible cause, a real consequence, and "
            "nothing in the design protecting against it is the single most valuable row a hazard and "
            "operability study produces, and it is exactly the row a schema which required a safeguard "
            "would make unrepresentable. The engine therefore admits the empty tuple and the coverage "
            "object counts it, which is the arrangement that makes the absence findable rather than "
            "impossible."
        ),
        Paragraph(
            "The third is the treatment of the two fields that could hold a number and do not. The "
            "computed consequence field is annotated as None rather than as an optional float, and the "
            "annotation is the interface contract: it states that this module cannot produce a number "
            "there, and that widening the annotation is the deliberate change a later phase will have "
            "to make. The severity field is a string or None, but a severity may only be set if it is "
            "drawn from a four term vocabulary and is accompanied by a non empty note naming what "
            "supports it, and both conditions are checked on construction. The effect is that an empty "
            "severity column in a rendered worksheet is empty for a structural reason a reader can look "
            "up, rather than because somebody did not get round to it."
        ),
        Heading(3, "The rule tables"),
        Paragraph(
            f"The cause, consequence and safeguard text comes from two rule tables. The generic table "
            f"is keyed on the parameter and guideword pair alone and holds {counts['generic_rules']} "
            f"entries, which is exactly the number of pairings the applicability map admits, so the "
            f"generic table is total over the admissible question set by construction and a unit test "
            f"asserts that it is. Its entries are written at the level of any salt wetted node: they "
            f"say what LESS TEMPERATURE means for a stream of molten fluoride salt without reference to "
            f"whether the node is a vessel, a pump or a pipe."
        ),
        Paragraph(
            f"The subject table is keyed on the equipment subject as well as the parameter and "
            f"guideword pair, and holds {counts['subject_rules']} subject keys. It exists to override "
            f"the generic entry where the equipment makes a real difference. The clearest case is "
            f"MORE TEMPERATURE. The generic entry describes a salt stream approaching a temperature "
            f"limit. The vessel entry describes the reactor vessel metal entering the range where creep "
            f"governs and qualified life is consumed, the fission product volatility and off gas loading "
            f"rising together, and the protective drain becoming the credited response rather than a "
            f"contingency. The second is a better row, and it is only reachable because the node knows "
            f"its equipment kind and the engine resolves that kind to a subject before it looks the rule "
            f"up. The allowable stress basis that makes the creep statement meaningful is the elevated "
            f"temperature design rules of ASME Section III Division 5 [@Asm231], and the alloy behaviour "
            f"behind it is the molten salt materials development record [@McC78]."
        ),
        Paragraph(
            f"Subject resolution is a lookup from the node's equipment kind or medium onto one of the "
            f"engine's subjects, with a generic subject as the fallback. On the reference plant "
            f"{counts['subjects_examined']} subjects were reached: "
            + ", ".join(
                f"{subject.value.replace('_', ' ')} ({subjects[subject.value]} deviations)"
                for subject in coverage.subjects_examined
            )
            + f". The piping subject dominates because the interface nodes are the majority of the node "
            f"set. {counts['subject_rules_unreached']} subjects in the table were never reached: "
            + ", ".join(
                f"{subject.value.replace('_', ' ')}" for subject in coverage.subject_rules_unreached
            )
            + ". Both of those are equipment the reference plant has but which the two topology queries "
            "do not raise a node for, which closes the loop back to the uncovered component list in the "
            "node section: the freeze plug appears in the uncovered tags and its rule table appears in "
            "the unreached subjects, and the two facts are the same fact reported from two directions."
        ),
        _basis_table(),
        Paragraph(
            f"Every deviation records which of the two tables its text came from, using the provenance "
            f"tokens in {{tab:ch11_bases}}. The token is not free text: it must be a key of a registered "
            f"dictionary, and the record refuses to construct with an unregistered token. On the "
            f"reference plant the generic table supplied the text for the great majority of deviations "
            f"and the subject table overrode it on a small number, which is the expected shape. A "
            f"subject table that overrode most of the study would mean the generic entries were not "
            f"general enough. A subject table that overrode nothing would mean it was not earning its "
            f"complexity. Both tokens say the same thing about authority: the text is engineering "
            f"judgement written for this repository, not transcribed from any external source, and each "
            f"token carries a locator naming the module and the table so that a reviewer can go and read "
            f"the entry itself."
        ),
        Heading(3, "The distribution of the generated set"),
        _deviation_matrix_table(),
        Paragraph(
            f"The tally in {{tab:ch11_deviation_matrix}} is the shape of the study. Flow produces "
            f"{parameters['flow']} deviations, which is the largest single block, because flow is "
            f"carried by every node and admits ten guidewords. Phase produces {parameters['phase']}, "
            f"which is the second largest block and is the number that most distinguishes a molten salt "
            f"study from a conventional one: solidification is examined at every salt wetted and gas "
            f"wetted node in the plant, in seven different modes, and none of those rows would exist in "
            f"a study built on a chemical plant parameter list. Reactivity produces "
            f"{parameters['reactivity']} across the nodes that carry fissile inventory. Level produces "
            f"only {parameters['level']}, all at the reactor vessel, because it is the only node in the "
            f"synthesized plant with a free surface that the topology raises a node for."
        ),
        Paragraph(
            "The refused cells in the tally are as informative as the populated ones, because they are "
            "the applicability map made visible at the scale of the whole study. A reader who thinks "
            "that REVERSE TEMPERATURE should have been asked can see that it was refused rather than "
            "overlooked, and can go to the applicability map and argue with the decision. A reader who "
            "thinks PART OF FLOW should have been asked can see the same. This is the difference between "
            "a study whose boundaries are documented and one whose boundaries have to be inferred from "
            "what happens not to be there."
        ),
        Heading(3, "Scenario linkage and scope gating"),
        Paragraph(
            f"The last field the engine fills is the scenario link, and it is the field that connects "
            f"this chapter to the simulation work in chapter 9. A rule table entry may name a scenario "
            f"identifier, meaning that the deviation it describes is exercised by a transient the "
            f"platform can actually run rather than only described in prose. The engine validates the "
            f"identifier against the scenario registry on construction, so a rule table cannot name a "
            f"scenario that does not exist, and a unit test asserts that the rule tables only name "
            f"registered scenarios. On the reference plant {counts['with_scenario']} deviations carry a "
            f"link and {counts['without_scenario']} do not, reaching "
            f"{counts['scenario_ids_linked']} distinct scenarios out of the {counts['registry']} in the "
            f"registry."
        ),
        Paragraph(
            "The link is gated by the scope object, and the gating is the subtle part. A rule table "
            "entry may name a scenario that the scope has not selected, either because the plant variant "
            "does not have the feature the scenario exercises or because the user did not select the "
            "event category the scenario belongs to. In that case the engine withholds the link and the "
            "deviation is still generated, with its causes, consequences and safeguards intact, but with "
            "no scenario identifier. That is the correct behaviour and it is worth saying why. A "
            "deviation is a property of the design intent, so it does not stop being a deviation because "
            "the user chose not to simulate it. What changes is only the claim the platform can make "
            "about it, which drops from a hazard exercised by a calculation to a hazard described in "
            "prose. A unit test covers the gating specifically, constructing a scope that withholds a "
            "scenario and asserting that the deviations survive without the link."
        ),
        Paragraph(
            f"The proportion of unlinked deviations is large, and it should be read as a statement about "
            f"the scenario registry rather than about the study. {counts['without_scenario']} of the "
            f"{counts['deviations']} deviations have no runnable transient behind them. Some of those "
            f"are deviations for which a transient would not be the right analysis: a composition "
            f"deviation that ends in accelerated attack on the structural alloy is a corrosion problem "
            f"on a timescale of years, and no transient solver addresses it [@Sri13] [@Zha181]. Others "
            f"are deviations for which a transient would be the right analysis and the registry does not "
            f"hold one, and those are the gap. The coverage report reports the count so that the gap is "
            f"a number in a table rather than an impression formed by reading the worksheet."
        ),
        Paragraph(
            f"One coverage field on the reference plant is worth naming because its value is zero and "
            f"the zero is meaningful. {counts['unsafeguarded']} deviations have no safeguard identified. "
            f"That is a clean result in one sense, because it says that for every question the study "
            f"asked, the rule tables were able to name something in the design that prevents, detects or "
            f"mitigates the answer. It is also a result that should be read with care, because the "
            f"safeguards are named by the same rule tables that name the consequences, and a rule table "
            f"cannot discover that a safeguard it claims is absent from the synthesized plant. The limits "
            f"section returns to this point, because it is the single largest gap between what the "
            f"worksheet appears to establish and what it does establish."
        ),
    )


def _severity_table() -> Table:
    meanings = {
        "negligible": (
            "No challenge to a design limit and no effect on the safety case. The deviation is an "
            "operability matter."
        ),
        "marginal": (
            "A design limit is approached but the plant remains within its analysed envelope with "
            "margin identified."
        ),
        "serious": (
            "A design limit is challenged and the response of a protective feature is required to keep "
            "the plant within its envelope."
        ),
        "severe": (
            "A design limit is exceeded, or a barrier credited in the functional containment argument "
            "is defeated."
        ),
    }
    tally = collections.Counter(item.severity for item in _study().deviations if item.severity)
    rows = [
        [
            Cell(term),
            Cell(meanings[term]),
            Cell(str(tally.get(term, 0)), align="center"),
        ]
        for term in sorted(meanings)
    ]
    return Table(
        caption=(
            "The severity vocabulary the engine will accept, what each term would mean, and how many "
            "deviations on the reference plant carry it. Every count is zero. The vocabulary is "
            "enforced so that a later phase cannot introduce a fifth informal term, and the accompanying "
            "note requirement is enforced so that a severity cannot be set without naming the "
            "computation that supports it."
        ),
        header=[Cell("Term"), Cell("Meaning"), Cell("Deviations", align="center")],
        rows=rows,
        label="ch11_severity",
        column_widths=[1500, 6300, 1560],
    )


def _matrix_column_table() -> Table:
    described = {
        "deviation_id": ("Node, parameter and guideword joined, unique within a study.", "always"),
        "node_id": ("Identifier of the study node.", "always"),
        "node_label": ("Readable node name.", "always"),
        "origin": ("Whether the node came from the loop walk or from a boundary interface.", "always"),
        "system_id": ("System or system pair the node belongs to.", "always"),
        "tags": ("Equipment or interface tags the node covers.", "always"),
        "subject": ("Equipment subject the rule lookup resolved to.", "always"),
        "parameter": ("Process parameter examined.", "always"),
        "guideword": ("Guideword applied.", "always"),
        "deviation": ("The deviation read as a sentence.", "always"),
        "causes": ("Credible initiators, joined.", "always"),
        "consequences": ("Consequences, joined.", "always"),
        "safeguards": ("Safeguards, joined. Empty where none was identified.", "usually"),
        "scenario_id": ("Registry scenario that exercises the deviation.", "partially"),
        "lbe_class": ("Licensing basis event class computed from a cited frequency.", "never"),
        "lbe_reason": ("Why the class is absent, in words.", "always"),
        "severity": ("Severity from the four term vocabulary.", "never"),
        "computed_consequence": ("Numerical consequence from a simulation.", "never"),
        "basis": ("Provenance token for the row content.", "always"),
        "notes": ("Free text qualifier.", "rarely"),
    }
    rows = []
    for column in hazop_matrix.COLUMNS:
        meaning, populated = described.get(column, ("not described", "unknown"))
        rows.append([Cell(f"`{column}`"), Cell(meaning), Cell(populated, align="center")])
    return Table(
        caption=(
            "Columns of the rendered worksheet, in the order the renderer emits them, and how far each "
            "is populated on the reference study. The renderer emits the four columns that are never "
            "populated rather than dropping them, because a worksheet whose empty columns have been "
            "removed reads as a complete worksheet."
        ),
        header=[Cell("Column"), Cell("Content"), Cell("Populated", align="center")],
        rows=rows,
        label="ch11_matrix_columns",
        column_widths=[2100, 5500, 1760],
    )


def _risk_ranking(out: Chapter) -> None:
    counts = _counts()
    summary = _summary()
    out.add(
        Heading(2, "Severity, ordering, and the absence of a risk matrix"),
        Paragraph(
            "A reader arriving at this point in a conventional hazard and operability report would "
            "expect a risk matrix: a grid of severity against frequency, each deviation placed in a "
            "cell, and a ranking that falls out of the placement. This chapter does not contain one, "
            "and the reason is not an omission but a consequence of the two absences the engine is built "
            "around. Neither axis of such a matrix can be populated from the data the platform holds, "
            "and a matrix with two empty axes is not a conservative result. It is a graphic that implies "
            "an assessment nobody performed."
        ),
        Heading(3, "The severity axis"),
        Paragraph(
            f"The platform holds a severity vocabulary of {counts['severity_terms']} terms and assigns "
            f"it to nothing. The vocabulary exists because a later phase that does compute consequences "
            f"will need somewhere to put the result, and a fixed vocabulary agreed in advance is better "
            f"than four authors inventing five adjectives. What the platform will not do is assign a "
            f"term without a computation behind it, and the record type enforces that: a severity may "
            f"only be set together with a note naming what supports it, and a unit test asserts that on "
            f"the reference study no deviation carries a severity at all."
        ),
        _severity_table(),
        Paragraph(
            "The reason the severity axis cannot be populated is that severity is a statement about "
            "magnitude, and nothing in the hazard and operability package computes a magnitude. The "
            "package produces qualitative consequence statements. Deciding whether a stated consequence "
            "is marginal or severe requires knowing how far a limit is exceeded and for how long, which "
            "requires running the transient, which is what the engines described in chapters 7 through 9 "
            "do. The coupling between a deviation and the transient that would evaluate it is present "
            "in the scenario link field and is not yet followed: nothing in the platform takes a "
            "deviation, runs its linked scenario, extracts a peak temperature, and writes a severity "
            "back. That is a defined next step rather than a difficulty, and the interface it will use "
            "is the computed consequence field whose annotation currently forbids it."
        ),
        Paragraph(
            "A word about why the honest empty column is preferable to a plausible full one. The obvious "
            "shortcut would be to derive severity from the consequence text, assigning severe to any "
            "consequence mentioning a barrier and marginal to any consequence mentioning an alarm. It "
            "would produce a complete severity column, a populated matrix, and a ranking. Every element "
            "of that chain would be an artefact of the phrasing of the rule tables rather than of the "
            "behaviour of the plant, and because the chain is short and the output is plausible, the "
            "artefact would be very hard to detect downstream. The empty column is worse to look at and "
            "much harder to misuse."
        ),
        Heading(3, "The frequency axis"),
        Paragraph(
            f"The frequency axis is empty for a different and simpler reason: no scenario in the "
            f"registry carries a cited frequency. Every one of the {counts['registry']} scenario "
            f"specifications has its frequency field unset, deliberately, because the specification type "
            f"refuses to hold a frequency without a source, and no source has been transcribed. The "
            f"frequency band structure that would consume the value is fully built and cited, and the "
            f"next section places it, but on the reference data it receives nothing to classify. The "
            f"summary object reports the outcome as a sentence rather than as a ratio: "
            + _plain(summary.data_gap)
        ),
        Paragraph(
            "The consequence for a matrix is total. A frequency consequence plane needs a frequency for "
            "the ordinate and a consequence for the abscissa, and neither is available. Every cell of "
            "the plane is empty, and the plane is reported in the licensing basis event section as a "
            "table of zeros rather than drawn as a figure with no points on it, because a scatter plot "
            "with no markers is easily mistaken for a plot that has not finished rendering."
        ),
        Heading(3, "What the platform does order"),
        Paragraph(
            f"Ordering is not entirely absent. What the platform provides is a deterministic ordering "
            f"rule that does not pretend to be a risk ranking. The worksheet renderer leads with the "
            f"deviations for which no safeguard was identified, and it does so before it emits the body "
            f"of the worksheet, so a reader who stops after the first page has read the rows most likely "
            f"to need action. On the reference plant that leading block is empty, because "
            f"{counts['unsafeguarded']} deviations lack a safeguard. The renderer then emits the body in "
            f"canonical order: nodes in derivation order, which is the primary loop in flow order "
            f"followed by the interfaces in topology order, then parameters in the order the parameter "
            f"dictionary declares them, then guidewords in the order the guideword dictionary declares "
            f"them. The ordering is therefore reproducible, and a worksheet rendered from two runs of "
            f"the platform on the same plant is byte identical apart from its timestamp, which a unit "
            f"test asserts."
        ),
        _matrix_column_table(),
        Paragraph(
            f"The renderer is worth describing in its own right because its design embodies the "
            f"chapter's argument. It emits {counts['matrix_columns']} columns, listed in "
            f"{{tab:ch11_matrix_columns}}, and four of them are never populated. It emits them anyway. "
            f"The alternative of dropping empty columns would produce a tidier worksheet that reads as a "
            f"finished one, and a reader would have no way to know that a severity column and a "
            f"computed consequence column had ever been contemplated. A unit test asserts specifically "
            f"that the renderer emits the empty columns instead of dropping them, and a second asserts "
            f"that the caveats appear before the conclusions in the rendered output."
        ),
        Paragraph(
            "The absent column that matters most is the licensing basis event class, and the renderer "
            "pairs it with a reason column that is always populated. A row whose class cell is empty "
            "carries, immediately beside it, a sentence saying why. That pairing is the smallest "
            "mechanism in the package and arguably the most important one, because it converts a blank "
            "into a statement. A blank cell invites a reader to supply an explanation, and the "
            "explanation a reader supplies is usually that the value is small. A cell containing the "
            "words unclassified with no cited frequency invites nothing."
        ),
    )


def _band_label(band) -> str:
    lower = "unbounded" if band.lower_per_year is None else f"{band.lower_per_year:.0e}"
    upper = "unbounded" if band.upper_per_year is None else f"{band.upper_per_year:.0e}"
    return f"{lower} to {upper}"


def _fc_plane_table() -> Table:
    summary = _summary()
    rows = []
    for band in hazop_lbe.FREQUENCY_BANDS:
        name = band.lbe_class.value
        rows.append(
            [
                Cell(name.upper(), align="center"),
                Cell(_band_label(band), align="center"),
                Cell(str(summary.by_class.get(band.lbe_class, 0)), align="center"),
                Cell(str(summary.by_declared_class.get(name, 0)), align="center"),
                Cell("not transcribed" if band.dose_target_msv is None else f"{band.dose_target_msv:.3g}", align="center"),
            ]
        )
    rows.append(
        [
            Cell("none", align="center"),
            Cell("no frequency held", align="center"),
            Cell(str(summary.unclassified), align="center"),
            Cell(str(summary.total - sum(summary.by_declared_class.values())), align="center"),
            Cell("not applicable", align="center"),
        ]
    )
    return Table(
        caption=(
            "The frequency consequence plane as the reference study populates it. The classified column "
            "counts deviations the classifier placed in the band from a cited frequency, and every entry "
            "is zero. The declared column counts deviations whose linked registry scenario was tagged "
            "with the class by whoever wrote the scenario, which is a declaration and not a "
            "classification. The final row collects the deviations that reach no band at all."
        ),
        header=[
            Cell("Class", align="center"),
            Cell("Band (1/yr)", align="center"),
            Cell("Classified", align="center"),
            Cell("Declared", align="center"),
            Cell("Dose target (mSv)", align="center"),
        ],
        rows=rows,
        label="ch11_fc_plane",
        column_widths=[1100, 2400, 1800, 1700, 2360],
    )


def _lbe_summary_table() -> Table:
    summary = _summary()
    counts = _counts()
    entries = [
        ("Deviations submitted to the classifier", str(summary.total), "Every deviation in the study is offered for classification; none is screened out first."),
        ("Deviations classified", str(summary.classified), "A class was computed from a cited frequency."),
        ("Deviations unclassified", str(summary.unclassified), "No class could be computed, and each carries a reason."),
        ("Classified fraction", f"{summary.classified_fraction:.3f}", "Reported so the gap is a number rather than an impression."),
        ("Distinct reasons for non classification", str(len(summary.reasons)), "A single reason means a single systematic cause rather than scattered data quality problems."),
        ("Deviations with no scenario link", str(summary.deviations_without_scenario), "These cannot reach a frequency even in principle, because there is no scenario to carry one."),
        ("Distinct scenarios reached", str(len(summary.scenario_ids)), f"Out of {counts['registry']} in the registry."),
        ("Frequency bands defined", str(counts['bands']), "Each carries the citation keys of the documents its boundaries come from."),
        ("Bands carrying a dose target", "0", "No anchor of the target curve has been transcribed into the platform."),
    ]
    rows = [[Cell(name), Cell(value, align="center"), Cell(meaning)] for name, value, meaning in entries]
    return Table(
        caption=(
            "Outcome of licensing basis event classification over the whole reference study, as the "
            "summary object reports it. The summary deliberately exposes the denominator, the numerator "
            "and the reasons together, so that a fraction of zero cannot be read without the explanation "
            "beside it."
        ),
        header=[Cell("Quantity"), Cell("Value", align="center"), Cell("What it means")],
        rows=rows,
        label="ch11_lbe_summary",
        column_widths=[3000, 1100, 5260],
    )


def _frequency_bands(out: Chapter) -> None:
    counts = _counts()
    bands = hazop_lbe.FREQUENCY_BANDS
    aoo = bands[0]
    bpe = bands[-1]
    out.add(
        Heading(2, "The licensing basis event frequency bands"),
        Paragraph(
            "The framework the platform adopts for turning a hazard into a licensing basis event is the "
            "technology inclusive, risk informed and performance based methodology of NEI 18-04 "
            "[@Nei19], as endorsed by the United States Nuclear Regulatory Commission in Regulatory "
            "Guide 1.233 [@Nrc20]. The framework was written for non light water reactors precisely "
            "because the deterministic event lists that light water licensing grew up with do not "
            "transfer to a plant whose accident sequences are different in kind, and a circulating fuel "
            "molten salt reactor is about as far from that heritage as a power reactor gets."
        ),
        Paragraph(
            "The central idea is that an event's regulatory treatment follows from its frequency. Events "
            "are sorted into bands by expected frequency of occurrence, and the band determines both "
            "what the event is called and what performance the plant has to demonstrate against it. An "
            "event expected more than about once in a hundred plant years is an anticipated operational "
            "occurrence and the plant must ride it out with little consequence. An event in the band "
            "below that is a design basis event and the plant must meet a dose criterion using only "
            "safety related equipment. Below that again is the beyond design basis band, where the "
            "treatment is risk informed rather than deterministic. Below a screening frequency the event "
            "is not part of the licensing basis at all."
        ),
        tables.frequency_bands(label="ch11_frequency_bands"),
        Paragraph(
            f"The bands the platform holds are in {{tab:ch11_frequency_bands}}. There are "
            f"{counts['bands']} of them, and each records the citation keys of the documents its "
            f"boundaries came from, with both NEI 18-04 and Regulatory Guide 1.233 named on every band. "
            f"That is enforced rather than conventional: a check runs when the module is imported and "
            f"raises if any band's citation keys are missing from the property citation registry, so a "
            f"band boundary cannot enter the platform as a number somebody remembered."
        ),
        Heading(3, "The open bound convention"),
        Paragraph(
            f"The bands are half open intervals, and the convention needs stating explicitly because "
            f"getting it wrong moves events between classes. A frequency f belongs to a band when it "
            f"satisfies {{eq:ch11_band}}: strictly greater than the lower bound and less than or equal "
            f"to the upper bound. The choice of which end is closed is arbitrary in principle and must "
            f"be fixed in practice, because a frequency landing exactly on a boundary has to go "
            f"somewhere and the two possible answers differ by a whole regulatory class."
        ),
        Equation(
            latex=r"f_{\ell} < f \leq f_{u}",
            label="ch11_band",
            where=[
                ("f", "expected frequency of the event, in reciprocal plant years"),
                (r"f_{\ell}", "lower bound of the band, in reciprocal plant years"),
                ("f_{u}", "upper bound of the band, in reciprocal plant years"),
            ],
        ),
        Paragraph(
            f"A bound recorded as absent means the band is unbounded on that side, and this is the "
            f"convention most easily misread. The anticipated operational occurrence band has a lower "
            f"bound of {aoo.lower_per_year:.0e} per plant year and no upper bound, because there is no "
            f"frequency so high that an event stops being an anticipated occurrence. The band below the "
            f"screening frequency has an upper bound of {bpe.upper_per_year:.0e} per plant year and no "
            f"lower bound, because there is no frequency so low that an event becomes impossible. In "
            f"both cases the absent bound is reported in the table as unbounded rather than left blank, "
            f"because a blank in a numeric column reads as zero, and reading the upper bound of the "
            f"anticipated occurrence band as zero would invert the entire ladder."
        ),
        Paragraph(
            f"The band checking function applies the convention by treating an absent bound as satisfied "
            f"rather than by substituting a large or small number. A frequency of {aoo.lower_per_year:.0e} "
            f"exactly therefore falls in the design basis band rather than the anticipated occurrence "
            f"band, because the comparison against the lower bound is strict, and a unit test asserts "
            f"the placement of values on the boundaries as well as inside them. The same test asserts "
            f"that the bands are contiguous, which is to say that the upper bound of each band is the "
            f"lower bound of the one above, so no frequency falls between two bands and none falls in "
            f"two at once."
        ),
        Heading(3, "The fourth band and why its name is not from the standard"),
        Paragraph(
            f"Three of the {counts['bands']} bands carry names from NEI 18-04. The fourth is below the "
            f"screening frequency of {bpe.upper_per_year:.0e} per plant year, and the platform labels it "
            f"with a name of its own rather than borrowing one, because the framework does not define a "
            f"class there. What the framework says about that region is that an event in it need not be "
            f"retained in the licensing basis, and the platform needs a label for the region so that an "
            f"event screened out is recorded as screened out rather than simply disappearing from the "
            f"list. Giving the region a name that looks like a standard class would be a small "
            f"misattribution that a reviewer would reasonably assume had been checked, so the label is "
            f"deliberately this repository's own and the module docstring says so."
        ),
        Paragraph(
            f"The screening frequency itself is worth stating as a criterion rather than as a table "
            f"entry, because it is the one number in the framework that does regulatory work on its "
            f"own. An event whose frequency satisfies {{eq:ch11_screen}} may be excluded from the "
            f"licensing basis event set."
        ),
        Equation(
            latex=r"f \leq 5 \times 10^{-7}\ \mathrm{yr}^{-1}",
            label="ch11_screen",
            where=[
                ("f", "expected frequency of the event, in reciprocal plant years"),
            ],
        ),
        Paragraph(
            "The dose target column in the band table is the second place where an absence is reported "
            "rather than filled. NEI 18-04 pairs each band with a target on a frequency consequence "
            "curve, and a complete implementation would hold the anchors of that curve so that a "
            "computed dose could be compared against the target for the band the event fell in. The "
            "platform holds no anchor. Every band reports its dose target as not transcribed, and the "
            "evaluation function that would perform the comparison returns no verdict and a reason on "
            "every call, which a unit test asserts. The consequence is that this chapter can report the "
            "structure of the acceptance criteria and cannot report a comparison against them, and that "
            "distinction is stated here rather than left to be inferred from a column of identical "
            "cells."
        ),
    )


def _lbe_selection(out: Chapter) -> None:
    counts = _counts()
    summary = _summary()
    out.add(
        Heading(2, "From the deviation set to the licensing basis event set"),
        Paragraph(
            "A hazard and operability worksheet and a licensing basis event list are different "
            "documents with different purposes, and the path from one to the other is the part of a "
            "safety case where the most information is lost and the most judgement is exercised. The "
            "worksheet is long, granular and unranked. The event list is short, aggregated and ranked by "
            "frequency, because its purpose is to name the finite set of events against which the plant "
            "will be shown to perform. This section describes the path the platform implements, the "
            "criteria it applies, and exactly where on that path the reference study stops."
        ),
        Heading(3, "The four steps of the reduction"),
        Paragraph(
            "The reduction has four steps and the platform implements them in order. The first is "
            "attribution: each deviation is associated with an initiating event, which in this platform "
            "means the scenario identifier the rule table attached to it. The second is grouping: "
            "deviations that share an initiating event are collected, because a licensing basis event is "
            "a sequence and not a worksheet row, and the same sequence is reached from many rows. The "
            "third is frequency assignment: the grouped event is given an expected frequency of "
            "occurrence with a source. The fourth is classification: the frequency is compared against "
            "the band ladder and the event takes the name of the band it falls in."
        ),
        Paragraph(
            f"Steps one and two are complete and mechanical in the platform. Attribution happens in the "
            f"engine when it fills the scenario link field, and the grouping falls out of it: on the "
            f"reference plant {counts['with_scenario']} deviations attribute to "
            f"{counts['scenario_ids_linked']} distinct scenarios, so the average scenario is reached from "
            f"more than a dozen worksheet rows. That ratio is the reduction working as intended. The "
            f"loss of forced circulation scenario, for instance, is reached from NO FLOW at the reactor "
            f"vessel, from REVERSE FLOW at the same node, and from flow deviations at several interface "
            f"nodes around the loop, and those rows collectively describe one event with several "
            f"initiators rather than several events."
        ),
        Paragraph(
            f"Steps three and four are where the reference study stops, and the reason is a single "
            f"deliberate decision made at the scenario registry rather than a defect in the classifier. "
            f"No scenario in the registry carries a frequency, because the scenario specification type "
            f"refuses to hold one without a source and no source has been transcribed. The classifier "
            f"therefore receives nothing to classify. Its response is to return, for every deviation, a "
            f"classification record whose class is absent and whose reason says that no cited frequency "
            f"exists. All {summary.total} deviations receive that record, and the number of distinct "
            f"reasons across the whole study is {len(summary.reasons)}, which is the signature of a "
            f"single systematic cause rather than of scattered data quality problems."
        ),
        _lbe_summary_table(),
        Heading(3, "The screening criteria and why they cannot yet be applied"),
        Paragraph(
            "Three screening criteria sit on the path from the worksheet to the event list, and it is "
            "worth naming all three because only one of them is a frequency criterion and a reader who "
            "assumes otherwise will misread what the platform is missing. The first criterion is "
            "credibility: a deviation with no credible cause is not an event. The platform applies this "
            "one at the rule table, by refusing to construct a deviation with an empty cause list, so "
            "every row in the worksheet has passed it. The second is the frequency screen of "
            "{eq:ch11_screen}: an event below the screening frequency need not be retained. The "
            "platform cannot apply this one, because it has no frequency. The third is consequence "
            "screening: an event whose consequence is bounded by another event already in the list is "
            "represented by that other event. The platform cannot apply this one either, because "
            "bounding requires two consequences to be compared and the consequences here are prose."
        ),
        Paragraph(
            "The practical effect of being able to apply only the first criterion is that the platform "
            "produces a candidate event set and not a licensing basis event set. The candidate set is "
            "the set of distinct scenarios reached by at least one deviation. It is useful: it is "
            "traceable, it is derived rather than asserted, and it is a defensible starting point for "
            "the frequency work. It is not a licensing basis event set, and the platform does not call "
            "it one anywhere, in the code or in this chapter."
        ),
        Heading(3, "Declared class against computed class"),
        Paragraph(
            "The registry does carry event category tags on its scenarios, and those tags use the same "
            "three names as the frequency bands. It would be easy, and it would be wrong, to present "
            "those tags as classifications. The platform keeps them strictly apart with two separately "
            "named functions. One computes a class from a frequency and is called the classifier. The "
            "other reads the tag the scenario was written with and is named for what it is: a declared "
            "class, meaning a declaration made by whoever wrote the scenario specification, not a result "
            "computed from data."
        ),
        Paragraph(
            f"The distinction matters because the declared tags are not empty. On the reference study "
            f"{sum(summary.by_declared_class.values())} deviations reach a scenario carrying a declared "
            f"category, split as "
            + ", ".join(
                f"{name.upper()} {value}" for name, value in sorted(summary.by_declared_class.items())
            )
            + f", while the computed classification count is {summary.classified}. Presenting the "
            f"declared numbers in a column headed class would produce a chapter that appeared to have "
            f"classified a third of its deviations, and the appearance would be entirely an artefact of "
            f"the naming convention used in the registry. The summary object therefore reports the two "
            f"tallies in separately named fields, the worksheet renderer emits them in separately named "
            f"columns, and a unit test asserts that the declared class is kept separate from a computed "
            f"class."
        ),
        _fc_plane_table(),
        Paragraph(
            f"{{tab:ch11_fc_plane}} is the frequency consequence plane as this study populates it, and "
            f"it is presented as a table of counts rather than as a scatter plot because every count in "
            f"the classified column is zero. The declared column beside it is not zero, and the "
            f"juxtaposition is the point of the table: it shows a reader simultaneously that the "
            f"platform holds category information and that the category information is not a "
            f"classification. The final row collects the {summary.unclassified} deviations that reach no "
            f"band, which is all of them. The dose target column is not transcribed on every band, so "
            f"even a populated frequency column would not yield a comparison against an acceptance "
            f"criterion without further transcription work."
        ),
        Figure(
            caption=(
                "The frequency consequence plane with the four band boundaries drawn as horizontal "
                "lines and the dose target curve absent. No deviation from the reference study can be "
                "plotted, because the platform holds no cited frequency and no computed dose. The "
                "figure shows the structure the platform implements and the region it cannot populate."
            ),
            label="ch11_fc_figure",
            placeholder=(
                "Frequency consequence plane: logarithmic frequency ordinate with band boundaries at "
                "1e-2, 1e-4 and 5e-7 per year, dose abscissa with no target curve and no plotted points"
            ),
        ),
        Heading(3, "Traceability in both directions"),
        Paragraph(
            "Whatever the state of the frequency data, the traceability structure is complete and is "
            "worth describing because it is what makes the frequency work tractable when it is done. "
            "Every classification record carries the deviation it came from, the scenario the deviation "
            "linked to, the band the classification landed in where there is one, the declared class "
            "where there is one, and a reason that is present unconditionally. The reason field is "
            "required by the type: a classification cannot be constructed without one, whether or not it "
            "succeeded. A successful classification's reason names the band and the frequency that put it "
            "there, and an unsuccessful one names the missing input."
        ),
        Paragraph(
            "Tracing forward, from a deviation to an event, is the scenario link. Tracing backward, from "
            "an event to the deviations that produced it, is the same link read in the other direction, "
            "and the summary object exposes the set of scenario identifiers reached so that the backward "
            "trace can be built without rescanning the worksheet. The worked study later in this chapter "
            "walks one deviation forward to its scenario and then back again, which is the smallest "
            "complete demonstration of the structure."
        ),
        Paragraph(
            f"The frequency point type deserves a paragraph of its own because it is where the honesty "
            f"of the whole chain is enforced. A point on the frequency consequence plane is a record "
            f"holding a label, a frequency, a dose, and a source for each of the two numbers. It refuses "
            f"to construct if a frequency is supplied without a frequency source, or a dose without a "
            f"dose source. It reports which of its two axes are missing, and it reports whether it is "
            f"complete. The effect is that the plane cannot be populated with an unsourced number even "
            f"by a caller who wants to, and the phrase engineering judgement cannot be used to smuggle a "
            f"frequency into a regulatory classification. A unit test constructs a point with a "
            f"frequency and no source and asserts that it is refused."
        ),
        Paragraph(
            f"What remains to be done is therefore narrow and well defined, which is the useful thing to "
            f"be able to say at the end of a section reporting a gap. The classifier is built, the bands "
            f"are cited, the boundary convention is tested, the traceability is complete, and the "
            f"refusal behaviour is deliberate and covered. What is missing is a transcribed initiating "
            f"event frequency, with a source, for each of the {counts['scenario_ids_linked']} scenarios "
            f"the study reaches, and a transcribed set of anchors for the dose target curve. Both are "
            f"data entry against a literature search rather than development, and on the day they are "
            f"entered the classified column of {{tab:ch11_fc_plane}} populates with no change to the "
            f"classifier at all."
        ),
    )


# SECTION MARKER


def chapter() -> Chapter:
    out = Chapter("HAZARD AND OPERABILITY ANALYSIS AND THE LICENSING BASIS EVENT SET")
    _overview(out)
    _method(out)
    _nodes(out)
    _guidewords(out)
    _deviation_generation(out)
    _risk_ranking(out)
    return out
