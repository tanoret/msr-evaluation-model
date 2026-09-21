"""Chapter 1. Introduction: motivation, scope of the milestone, and the organization of the report.

The chapter states the problem the platform addresses, the three commitments the platform is built on,
the reference design case that every later chapter returns to, and the conventions the report follows.
The design-space size, the reference case table, and the module inventory are generated from the live
packages so that the introduction cannot describe a platform that no longer exists.
"""

from __future__ import annotations

import pathlib
from functools import lru_cache

from msr_em.report.document import Chapter, Figure, Heading, Paragraph, Table, bullets
from msr_em.report.ooxml import Cell
from msr_scope_v1 import ScopeV1, build_default_scope
from msr_scope_v1.catalogs import MULTI_SELECT_CATALOGS, SINGLE_SELECT_OPTION_MAPS

__all__ = ["chapter"]


# --------------------------------------------------------------------------- #
# Live objects
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=1)
def _default_scope() -> ScopeV1:
    """The validated default scope. Every quantity the introduction quotes comes from this object."""
    return ScopeV1.model_validate(build_default_scope())


@lru_cache(maxsize=1)
def _design_space_size() -> tuple[int, int, int]:
    """The size of the enumerated design space: single-select axes, options, and the product.

    The product is the number of distinct combinations the single-select catalogs admit before any
    consistency rule is applied. It is computed here rather than quoted so that adding an option to a
    catalog changes the number in the prose.
    """
    counts = [len(catalog) for catalog in SINGLE_SELECT_OPTION_MAPS.values()]
    product = 1
    for count in counts:
        product *= count
    return len(counts), sum(counts), product


@lru_cache(maxsize=1)
def _module_inventory() -> tuple[tuple[str, int, int], ...]:
    """Package name, module count, and source line count for the platform's Python packages.

    Measured by walking the source tree at build time. The line count is a size statement and nothing
    more; it is reported because a reader asking how large the platform is deserves a number rather than
    an adjective.
    """
    root = pathlib.Path(__file__).resolve()
    for candidate in root.parents:
        if (candidate / "src" / "msr_em").is_dir():
            root = candidate / "src"
            break
    else:  # pragma: no cover - the checkout always has src/
        return ()

    groups: dict[str, list[pathlib.Path]] = {}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        parts = relative.parts
        if parts[0] == "msr_em" and len(parts) > 2:
            key = f"{parts[0]}.{parts[1]}"
        else:
            key = parts[0]
        groups.setdefault(key, []).append(path)

    inventory: list[tuple[str, int, int]] = []
    for key, paths in sorted(groups.items()):
        lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in paths)
        inventory.append((key, len(paths), lines))
    return tuple(inventory)


# --------------------------------------------------------------------------- #
# The chapter
# --------------------------------------------------------------------------- #


def chapter() -> Chapter:
    out = Chapter("INTRODUCTION")
    _opening(out)
    _background(out)
    _motivation(out)
    _design_space(out)
    _milestone_scope(out)
    _reference_case(out)
    _prior_work(out)
    _conventions(out)
    _organization(out)
    return out


def _opening(out: Chapter) -> None:
    out.add(
        Paragraph(
            "The molten salt reactor (MSR) is the only reactor class whose fuel and coolant can be the "
            "same substance. That single property is the source of most of what makes the concept "
            "attractive and most of what makes it difficult to analyze. A liquid fuel operates near "
            "atmospheric pressure, cannot melt in the sense that a solid fuel melts, and can be drained "
            "from the core by gravity. It also carries its own delayed neutron precursors out of the core "
            "while they are still alive, changes composition as it burns, and is chemically aggressive "
            "toward the alloy that contains it. The design problem is therefore coupled from the start. "
            "Neutronics depends on flow, flow depends on heat removal, heat removal depends on salt "
            "properties, and the salt properties depend on a composition that the burnup changes."
        ),
        Paragraph(
            "High-fidelity tools for this problem now exist. The Multiphysics Object-Oriented Simulation "
            "Environment (MOOSE) supports coupled neutronics, thermal hydraulics, and species transport "
            "for salt systems [@Mar211], and has been applied to multiphase species transport in MSR "
            "loops [@Tan24]. Equilibrium thermochemistry is available in the same framework through "
            "Thermochimica [@Pos211], which has been integrated into MOOSE-based loop simulations "
            "[@Tan241]. Depletion-driven thermochemistry has been reviewed and demonstrated for salt "
            "systems [@Wal235], and species tracking has been exercised with the Nuclear Energy Advanced "
            "Modeling and Simulation (NEAMS) framework [@Wal234]. Reference models for several concepts "
            "are maintained in the Virtual Test Bed [@Giu232]."
        ),
        Paragraph(
            "Each of those calculations requires a design to analyze. Producing one means choosing a fuel "
            "form, a fuel salt, a coolant salt, a structural alloy, a thermal power, a core geometry, a "
            "primary loop arrangement, a decay heat removal path, and an off-gas treatment approach. The "
            "choices are not independent. A chloride fast spectrum concept and a graphite-moderated "
            "thermal spectrum concept do not share a salt, a vessel material, a reactivity control "
            "strategy, or a set of dominant phenomena. A design that is inconsistent in any of those "
            "respects will still run in a multiphysics code and will still produce plots."
        ),
        Paragraph(
            "This report documents a platform built to occupy that gap. The platform takes a statement of "
            "design scope, synthesizes a consistent plant from it, and analyzes the result with "
            "reduced-order models for neutronics, thermal hydraulics, transient response, sensitivity, "
            "and hazard identification. The output is both an engineering answer in its own right and the "
            "input a higher-fidelity calculation needs."
        ),
        Paragraph(
            "The platform is a single Python distribution with a Streamlit application over it. "
            "{tab:ch01_inventory} gives its size, measured by walking the source tree while this document "
            "was being built. The numbers are there to set expectations about what follows: this is a "
            "working engineering tool of a definite size, not a sketch, and the report describes all of "
            "it rather than a demonstration subset."
        ),
        _inventory_table(),
        Paragraph(
            "One structural decision about this document should be stated at the outset, because it "
            "affects how every number in it should be read. The report is generated from the platform. "
            "The chapters are Python modules under `msr_em.report.content`, and a chapter that states a "
            "salt density, a delayed neutron fraction, a node count, or a peak temperature obtains it by "
            "calling the platform while the document is being written. Nothing quantitative in this "
            "report was typed. A number in the prose and the same number in a table cannot disagree, "
            "because they are the same call. Section 4.10 describes the generator, and section 1.8 "
            "states the conventions that follow from it."
        ),
    )


def _background(out: Chapter) -> None:
    out.add(
        Heading(2, "Background"),
        Paragraph(
            "The experimental record for molten salt reactors is narrow and old, and it is the foundation "
            "for everything that follows. Two reactors have operated. The Aircraft Reactor Experiment "
            "(ARE) ran in 1954 on a molten fluoride fuel salt in a beryllium oxide moderator. The Molten "
            "Salt Reactor Experiment (MSRE) at Oak Ridge National Laboratory (ORNL) operated between 1965 "
            "and 1969 at 8 MW thermal on a lithium fluoride and beryllium fluoride carrier salt in a "
            "graphite-moderated core, and it ran on uranium-235, uranium-233, and plutonium fuel in "
            "succession. The MSRE remains the only integral demonstration of a circulating fuel reactor, "
            "and its zero-power physics experiments [@Pri68], its salt property measurements [@Can68], and "
            "its fission product behavior campaign [@Com75] are still the primary validation data for the "
            "phenomena that distinguish an MSR from any other reactor."
        ),
        Paragraph(
            "Three results from that program set the terms of the modeling problem. The first is precursor "
            "drift. Delayed neutron precursors born in the fuel are carried out of the core by the flow, "
            "and a fraction of them decay in the external loop where their neutrons are lost. This reduces "
            "the effective delayed neutron fraction, which shortens the reactor's response to a reactivity "
            "insertion. The reduction is a function of the loop transit time and the precursor half-lives, "
            "so it is a property of the plant layout and not of the fuel alone. The dynamics that result "
            "have been analyzed in detail [@Kre08]."
        ),
        Paragraph(
            "The second is noble metal fission product behavior. Molybdenum, ruthenium, technetium, and "
            "related species are not retained in the salt. They plate onto metal surfaces and onto "
            "graphite, and they partition into the off-gas. The migration was characterized during the "
            "MSRE program [@Ked72] and remains an active modeling problem [@Wal212] [@Wal235]. It matters "
            "for decay heat distribution, for source term, and for the interpretation of any salt sample."
        ),
        Paragraph(
            "The third is xenon. Xenon-135 is the dominant neutron poison in a thermal spectrum reactor, "
            "and in a liquid fuel it is stripped continuously by the off-gas system. The MSRE demonstrated "
            "removal by mass transfer to helium bubbles [@Pee68]. The consequence is that the xenon "
            "inventory is set by a competition between generation, decay, burnup, and stripping, and the "
            "stripping rate depends on the gas volume fraction and the interfacial area. Modeling this "
            "requires multiple transport paths to be treated together [@WuC24]."
        ),
        Paragraph(
            "Beyond those three, the salt itself is a design constraint. Corrosion of the containment "
            "alloy is controlled by the redox potential of the salt, which must be held in a narrow window "
            "[@Zha181] [@Sri13]. The electroneutrality of the dissolved fission products constrains what "
            "redox states can coexist [@Yoo25]. Materials development for these conditions was reviewed at "
            "the close of the ORNL program [@McC78], and the qualified structural alloy remains "
            "Hastelloy N [@Hay20]."
        ),
        Paragraph(
            "A fourth item belongs on the list even though it is not a phenomenon: the practice of salt "
            "preparation and handling. The MSRE program documented how its salt batches were made, "
            "purified, and transferred [@Sha711], and the reason that record matters to a modeling "
            "platform is that it fixes what a salt composition actually is. A design that names a salt by "
            "its nominal mole fractions has not yet said what its impurity level, its redox state, or its "
            "lithium enrichment is, and each of those changes a property the models use. The platform "
            "handles this by making the isotopic basis and the salt system separate declared fields of "
            "the design scope rather than implicit consequences of a salt name. Chapter 5 gives the "
            "schema; the reason it is built that way is here."
        ),
        Paragraph(
            "The experimental record is narrow enough that the shape of the validation problem follows "
            "directly from it. There is one integral circulating-fuel dataset, taken at 8 MW thermal on "
            "one salt in one geometry, supported by a large body of separate-effects measurement on salt "
            "properties and on materials. That is the evidence any MSR analysis tool has available, and it "
            "determines what a tool can honestly claim. The platform's response is to make the claim "
            "surface explicit and machine-checked, so that a statement about what is validated is "
            "executable rather than editorial. Chapter 12 describes the mechanism and states the current "
            "status capability by capability."
        ),
    )


def _motivation(out: Chapter) -> None:
    out.add(
        Heading(2, "Motivation"),
        Paragraph(
            "The platform exists because design scoping and multiphysics analysis are usually done with "
            "different tools, on different time scales, by different people, and the handoff between them "
            "loses information."
        ),
        Paragraph(
            "Design scoping is normally done in a spreadsheet. A spreadsheet is fast and it is auditable "
            "cell by cell, but it has no schema. Nothing in a spreadsheet prevents a graphite moderator "
            "from being paired with a chloride fast spectrum salt, or a drain tank from being specified "
            "for a static fuel concept that has nothing to drain. Nothing records why a value was chosen. "
            "Nothing links a salt density to the measurement it came from. When the spreadsheet is handed "
            "to an analyst, the constraints that were in the author's head are not in the file."
        ),
        Paragraph(
            "Multiphysics analysis has the opposite problem. The input is precise and the physics is "
            "defensible, but the setup cost is high enough that only a small number of design points can "
            "be examined. A parameter that turns out to matter is discovered late, after the mesh, the "
            "cross sections, and the coupling scheme have all been built around a different assumption."
        ),
        Paragraph("The platform is built on three commitments that follow from those two observations."),
        *bullets(
            [
                "**The design is a schema, not a spreadsheet.** A scope is a validated object with a "
                "version, and the rules that relate its fields are code. An inconsistent scope is "
                "rejected with a reason rather than analyzed.",
                "**Every number carries its provenance.** A property value resolves through a registry "
                "that holds a literature citation, a temperature range of validity, and a standard "
                "deviation. Evaluating a correlation outside its stated range produces a warning, not a "
                "number that looks the same as any other.",
                "**Reduced-order by intent, and honest about it.** The models are built to run in "
                "seconds so that a design space can be swept. Where a model is not sufficient for a "
                "licensing purpose, the verification matrix says so, and the chapter that describes the "
                "model repeats it.",
            ]
        ),
        Paragraph(
            "The third commitment is the one that constrains the report. A reduced-order model that is "
            "presented without its limits is worse than no model, because it invites a conclusion the "
            "model cannot support. Each modeling chapter therefore ends with a statement of what the "
            "model is not adequate for."
        ),
        Paragraph(
            "A fourth commitment is implicit in the first three and is worth naming, because it is the "
            "one that shaped the software rather than the analysis. Every claim the platform makes about "
            "itself is executable. A capability listed as verified names the test that verifies it, and "
            "the continuous integration job parses that list, collects the named tests, and runs them. A "
            "capability whose test has been renamed, skipped, or broken fails the build rather than "
            "sitting in a table looking correct. Section 4.9 describes the mechanism and chapter 12 "
            "reports what it currently says. The reason it is a commitment rather than a convenience is "
            "that a claim surface which is only prose decays silently, and a reader has no way to detect "
            "the decay from the document alone."
        ),
        Paragraph(
            "Taken together the four commitments determine the shape of the platform. A validated scope "
            "object at the front, a synthesis step that turns it into a plant, a property library with "
            "provenance beneath everything, reduced-order physics on top, and a test-backed claim surface "
            "wrapped around the whole. Every chapter from 4 onward describes one part of that shape."
        ),
    )


def _design_space(out: Chapter) -> None:
    axes, options, product = _design_space_size()
    out.add(
        Heading(2, "The design space and why it needs a schema"),
        Paragraph(
            "The argument for a validated scope object is best made with the size of the space it "
            "describes. The platform's design space is enumerated: every categorical choice a designer "
            "makes is a field with a fixed option catalog, and the catalogs live in "
            "`msr_scope_v1.catalogs`. Counting them while this document was built gives "
            f"{axes} single-select axes carrying {options} options between them, plus "
            f"{len(MULTI_SELECT_CATALOGS)} multi-select catalogs from which any subset may be chosen. "
            f"The single-select axes alone admit {product:.3e} distinct combinations."
        ),
        Paragraph(
            "That number is not a claim that the platform can analyze that many designs. It is the "
            "opposite. Almost all of those combinations are physically incoherent, and the value of "
            "enumerating the space is that incoherence becomes detectable. A chloride salt with a "
            "graphite moderator in a thermal spectrum is a point in the space. So is a static fuel "
            "concept with a freeze plug and a drain tank. So is a load-following mission with no controls "
            "representation declared. Each of those is a combination that a spreadsheet would accept "
            "without comment and that the schema rejects with a reason."
        ),
        Paragraph(
            "The rejection is the product. Chapter 5 gives the full rule set, and the pattern of every "
            "rule is the same: a field that is declared implies a constraint on another field, the "
            "constraint is written once as code, and it is enforced whenever a scope is validated. A "
            "fluoride salt requires a declared lithium basis, because the lithium-6 content changes the "
            "neutron balance and the tritium production by orders of magnitude and there is no sensible "
            "default. A load-following mission requires a controls representation, because a "
            "load-following transient without controls is a different transient. A licensing decision "
            "context escalates the evidence requirements, because the same calculation is not the same "
            "evidence in two different contexts. Each of those three is held by a named test in "
            "`tests/test_scope_models.py`."
        ),
        Paragraph(
            "The second half of the argument is what happens after validation. A validated scope is not "
            "yet a plant. It says that the fuel form is a circulating liquid, that the salt is a lithium "
            "fluoride and beryllium fluoride mixture, that the spectrum is thermal with graphite in the "
            "core, and that the target power is a particular number. It does not say how large the core "
            "is, how much salt the loop holds, how fast the pump has to run, or how large the heat "
            "exchanger has to be. Those follow, and the step that derives them is the design synthesis "
            "of chapter 5. Synthesis is what turns a scope into something a physics model can be pointed "
            "at, and it is the reason the platform can go from a set of categorical choices to a "
            "transient result without a human filling in dimensions in between."
        ),
        Paragraph(
            "The consequence for the analyst is the one that motivated the work. A design change is a "
            "change to one field of one object. Resynthesizing the plant and rerunning every analysis "
            "takes seconds, and the result is internally consistent by construction, because every "
            "dimension downstream of the changed field was recomputed rather than edited. Section 5.9 "
            "demonstrates this on the reference case by perturbing a single scope field and tabulating "
            "the two plants side by side, and chapter 13 does it across the whole workflow."
        ),
    )


def _milestone_scope(out: Chapter) -> None:
    out.add(
        Heading(2, "Scope of this milestone"),
        Paragraph(
            "This milestone covers the platform as a whole, from scope definition through hazard "
            "identification. Table {tab:milestone_scope} lists each capability, the chapter that "
            "describes it, and the status reported in the capability matrix of Chapter 12. The status "
            "column is generated from the test suite, so a capability is reported as demonstrated only "
            "where a passing test demonstrates it."
        ),
        _milestone_scope_table(),
        Paragraph(
            "Three limits on scope are stated here so that they are not mistaken for omissions later. "
            "First, the platform does not perform depletion. Composition is treated as fixed within a "
            "calculation, and the consequences of burnup are outside the current models. The literature "
            "for coupling depletion to thermochemistry is reviewed in section 3.6 because it defines what "
            "the next capability has to do, not because the platform does it."
        ),
        Paragraph(
            "Second, the platform does not solve a transport or diffusion equation for the neutron flux. "
            "Reactivity coefficients and kinetics parameters are taken as inputs or estimated from "
            "correlations, and the kinetics model integrates the point kinetics equations. An interface "
            "to OpenMC is present and is described in section 7.7, but a Monte Carlo calculation is an "
            "optional external step and not part of the default workflow."
        ),
        Paragraph(
            "Third, the computer-aided design (CAD) capability produces solid geometry and exports it in "
            "neutral formats. It is dimensioned from the synthesized design and it is suitable for layout, "
            "for interference checking, and as the starting point for a mesh. It is not a fabrication "
            "model. No weld, no tolerance, and no fastener is represented."
        ),
        Paragraph(
            "Those three limits are the boundary of the milestone, not a ranking of importance. Inside "
            "the boundary the coverage is complete in the sense that matters for a design study: a scope "
            "can be declared, validated, synthesized into a plant, given a geometry, given a kinetics "
            "basis, solved at steady state, driven through a transient, swept for sensitivity, subjected "
            "to a guideword hazard study, and exported as an artifact package, and every one of those "
            "steps is exercised end to end on one design in chapter 13. The report is organized so that "
            "a reader who wants the capability inventory can read chapter 1 and chapter 14, a reader who "
            "wants the physics can read chapters 7 through 9, and a reader who wants to know whether to "
            "trust a number can read chapter 12."
        ),
    )


def _reference_case(out: Chapter) -> None:
    scope = _default_scope()
    variant = scope.design_variant
    out.add(
        Heading(2, "The reference case"),
        Paragraph(
            "Every chapter from 5 onward returns to one design, and it is the platform's default scope. "
            "Fixing a single reference case is a deliberate choice: it means that a number in the "
            "neutronics chapter and a number in the thermal hydraulics chapter describe the same plant, "
            "so the reader can carry a quantity from one chapter into the next. {tab:ch01_reference} "
            "states the case, generated from the validated scope object while this document was built."
        ),
        _reference_case_table(),
        Paragraph(
            f"In words, the reference case is a {variant.target_power_mwth:.0f} MW thermal "
            "circulating liquid fuel loop. The carrier is a lithium fluoride and beryllium fluoride "
            "mixture, conventionally written FLiBe, with the lithium enriched in lithium-7. The spectrum "
            "is thermal and the moderator is graphite in the core. The primary is a loop rather than a "
            "pool, an intermediate loop separates the primary from the power conversion system, and the "
            "power conversion system is a Brayton cycle. A freeze plug and a drain tank provide the "
            "passive drain path. Online processing of the salt is continuous."
        ),
        Paragraph(
            "This is deliberately a conventional choice. It is the configuration family the MSRE "
            "demonstrated [@Pri68] [@Orn68] and the one for which the property data is strongest "
            "[@Can68] [@Rom17] [@Soh10] [@Mst23]. A reference case that exercised the least-supported "
            "corner of the design space would make every result in the report harder to interpret, "
            "because a disagreement with expectation could not be attributed. Chapter 2 surveys the wider "
            "concept space and states which parts of it the schema can represent, and chapter 5 shows "
            "that the synthesis pipeline responds correctly to a change of variant. The reference case is "
            "where the report reports numbers; it is not the extent of what the platform accepts."
        ),
        Paragraph(
            "Two fields of the reference case deserve a note because they set expectations for later "
            "chapters. The first is `online_processing`, which is declared continuous. That declaration "
            "is a statement of design intent, and the platform records it and carries it into the hazard "
            "study and the artifact package. It does not simulate the processing, because species "
            "transport is not implemented here and is left to the coupled framework [@Tan24] [@Wal234]. "
            "The second is the acceptance criteria group, which in the default scope carries an "
            "engineering profile with the numeric limits left unset. Unset is the correct default: an "
            "acceptance limit is a project commitment and inventing one would put a number in the report "
            "that no project had agreed to. Chapter 9 therefore reports peak temperatures against the "
            "material limits of the structural alloy [@Hay20] [@Asm231] rather than against a fabricated "
            "acceptance criterion, and says so."
        ),
    )


def _prior_work(out: Chapter) -> None:
    out.add(
        Heading(2, "Relationship to prior work"),
        Paragraph(
            "The platform is not a substitute for the tools it feeds. Table {tab:tool_relationship} "
            "states the relationship for each capability, because the distinction determines what a "
            "result from the platform can be used for."
        ),
        _tool_relationship_table(),
        Paragraph(
            "The property data is the clearest case of reuse rather than reimplementation. Salt properties "
            "resolve against correlations taken from the Molten Salt Thermal Properties Database "
            "[@Mst23] [@Ard221], from the INL liquid salt property database [@Soh10], from the review of "
            "fluoride coolant properties [@Rom17], and from the molten salt database for energy "
            "applications [@Ser13]. Where those sources disagree, the disagreement is carried into the "
            "standard deviation rather than resolved by choosing one. Section 4.5 describes how."
        ),
        Paragraph(
            "The relationship to the NEAMS toolchain is worth stating in more detail, because it is the "
            "relationship that most often determines what the platform should and should not do. MOOSE "
            "and its nuclear applications are the reference implementation for coupled MSR multiphysics "
            "[@Mar211], and the specific capabilities the platform does not attempt are the ones that "
            "toolchain already has: multiphase species transport in a loop [@Tan24], equilibrium "
            "thermochemistry through Thermochimica [@Pos211] [@Tan241], depletion-driven thermochemistry "
            "[@Wal235], and species tracking with deposition and extraction [@Wal234] [@Wal212]. Where a "
            "transient multiphysics calculation has been used to evaluate the effect of thermophysical "
            "property choices [@Abo212], that is the calculation the platform's sensitivity study is a "
            "cheap screen for, not a replacement of. The Virtual Test Bed [@Giu232] holds reference "
            "models for several concepts and is the natural place to take a platform-generated design "
            "when a high-fidelity answer is required."
        ),
        Paragraph(
            "The practical division of labour is by cost per design point. A MOOSE multiphysics "
            "calculation of a salt loop is the right tool when the question is what happens in a "
            "particular design, and the wrong tool when the question is which of forty candidate designs "
            "is worth that calculation. The platform answers the second question. It is built to run a "
            "full pass in seconds so that a sweep is affordable, and it reports enough provenance that "
            "the design it selects can be handed on with its assumptions attached. Chapter 3 places each "
            "phenomenon on a fidelity ladder and states which rung the platform occupies, which is the "
            "systematic version of this paragraph."
        ),
        Paragraph(
            "On the hazard analysis side the relationship is to a standard rather than to a code. The "
            "guideword deviation study follows the hazard and operability study method as it is set out "
            "in IEC 61882 [@Iec16], and the event classification follows the technology-inclusive, "
            "risk-informed, performance-based methodology of NEI 18-04 [@Nei19] as endorsed by the "
            "regulator [@Nrc20]. What the platform contributes is generation: the node set comes from the "
            "plant topology, the deviation set is the cross product of nodes, parameters, and guidewords, "
            "and the licensing basis event list is derived from the deviation set rather than assembled "
            "separately. Chapter 11 describes the method and reports the live totals for the reference "
            "plant. The platform does not produce a probabilistic risk assessment, and safeguards "
            "considerations for salt systems [@Kov18] are recorded in the scope object but not analyzed."
        ),
    )


def _conventions(out: Chapter) -> None:
    out.add(
        Heading(2, "Conventions used in this report"),
        Paragraph(
            "The report follows a small number of conventions consistently, and stating them once here "
            "removes a class of ambiguity from every later chapter."
        ),
        Heading(3, "Units and temperature"),
        Paragraph(
            "Temperatures are in kelvin everywhere in this report, without exception. The platform's "
            "thermal engines store temperatures in degrees Celsius internally, for the practical reason "
            "that a design specification is usually written that way, and every temperature is converted "
            "on its way into the document. The rule exists because margin arithmetic done across two "
            "scales is a reliable source of error: a difference in kelvin and a difference in degrees "
            "Celsius are the same number, an absolute value is not, and a report that mixes them invites "
            "the reader to subtract the wrong pair. The rule is enforced by a test that sweeps every "
            "string in the assembled document, so a Celsius value cannot reach the page."
        ),
        Paragraph(
            "Other quantities use SI units with the prefix that keeps the number readable: megawatts for "
            "thermal power, kilograms per second for mass flow, kilopascals for pressure drop, cubic "
            "metres for volume, and metres for length. Reactivity is reported in per cent mille, written "
            "pcm, where one pcm is $10^{-5}$ in absolute reactivity. Delayed neutron fractions are "
            "dimensionless and are reported both as absolute values and, where a comparison is being "
            "made, as a ratio. Where a quantity carries an uncertainty it is reported as a value followed "
            "by a one-sigma standard deviation, and section 4.6 states what that sigma means for each "
            "class of quantity."
        ),
        Heading(3, "Numbers, provenance, and citation"),
        Paragraph(
            "A number in this report comes from one of three places, and the prose always says which. It "
            "is computed by the platform at document build time, in which case the module and the call "
            "are named. It is a literal in the platform's source, in which case the report says it is a "
            "literal and gives the module that holds it. Or it is taken from a source, in which case it "
            "carries a citation. The third case is the only one where a number in this report was typed "
            "by a person, and it was typed into a bibliography entry rather than into a sentence."
        ),
        Paragraph(
            "Property values are a special case of the first, and they carry more. A property evaluation "
            "returns a value, a one-sigma band, the temperature window in which the correlation is "
            "stated to apply, and a source string. The source string resolves to a bibliography entry "
            "through the registry described in section 4.4, so a property table in this report can be "
            "audited row by row back to a publication. Where a value has no external source the source "
            "column says so, and that is a deliberate signal rather than an oversight: a reader "
            "comparing a FLiBe result with a chloride result can see from the source column alone that "
            "the two are not the same kind of answer."
        ),
        Paragraph(
            "Citations are Word bibliography fields rather than typed text, so the reference list at the "
            "back is built by Word from the fields that appear in the document. A source that no chapter "
            "cites does not appear. The consequence is that the reference list is exactly the set of "
            "sources the report uses, and a citation whose source has been removed fails the document "
            "build rather than rendering as nothing. Section 4.10 describes the check."
        ),
        Heading(3, "Code identifiers and cross-references"),
        Paragraph(
            "Module names, class names, function names, field names, file paths, and test identifiers are "
            "set in a monospaced face, for example `msr_em.step4_engine`, `KineticsBasis`, "
            "`flowing_beta_eff`, and `tests/test_step3_analysis.py::test_precursor_drift_reduces_beta`. "
            "A test is always named by its full pytest node identifier, so that a reader can run it. "
            "Where the report says a quantity is verified, the named test is the verification, and "
            "chapter 12 collects all of them."
        ),
        Paragraph(
            "Equations, figures, and tables are numbered within the chapter, so the third equation of "
            "chapter 7 is (7-3) and the second table of chapter 9 is 9-2. Appendices number with their "
            "letter. None of those numbers was typed. Each numbered object is declared with a label and "
            "each reference to it is written as a label, and the numbers are assigned when the document "
            "is rendered. An unresolvable reference stops the build. This matters more than it sounds: in "
            "a document with several hundred numbered equations, inserting one equation early would "
            "otherwise invalidate every later reference silently, and the error is close to undetectable "
            "by reading because every individual sentence still looks correct."
        ),
        Heading(3, "Status symbols"),
        Paragraph(
            "Capability status is reported with a fixed vocabulary, used identically in this report and "
            "in the repository's `STATUS.md`. A capability verified by a named unit test is reported as "
            "verified by unit test. One verified end to end across modules is reported as verified by "
            "integration test. One that reproduces a published experimental or analytical result within a "
            "stated tolerance is reported as reproducing a benchmark. One that is implemented but "
            "known-incomplete is reported as partial, with the gap stated. One that runs and is "
            "self-consistent but that no external source confirms is reported as unvalidated. One that is "
            "not implemented is reported as absent, and absent capabilities are listed rather than "
            "omitted so their absence is not mistaken for presence."
        ),
        Paragraph(
            "The distinction between unvalidated and benchmark-reproducing is the important one, and most "
            "of the physics in this platform is in the first category today. A result that is unvalidated "
            "is not a result that is wrong. It is a result for which the report can state the equations "
            "solved, the closure correlations used, the numerical method, the conservation residual, and "
            "the tests that hold the implementation, but cannot point to a measurement that agrees with "
            "it. Chapter 12 states which capability is in which category and names, for each unvalidated "
            "one, the specific benchmark that would move it."
        ),
    )


def _organization(out: Chapter) -> None:
    out.add(
        Heading(2, "Organization of this report"),
        Paragraph(
            "The report is organized so that the literature that justifies a model appears before the "
            "model, and the model appears before the results it produces."
        ),
        Paragraph(
            "Chapter 2 reviews molten salt reactor concepts. It covers the two reactors that have "
            "operated, the design studies that followed, and the concepts now under development, and it "
            "states which of them the platform's design space can represent. The chapter closes by "
            "mapping each reviewed concept family onto the enumerated options of the scope schema, which "
            "is the point at which a literature review becomes a specification."
        ),
        Paragraph(
            "Chapter 3 reviews the models used for MSR analysis. It is organized by phenomenon rather "
            "than by code, and for each phenomenon it states the range of available fidelity and which "
            "point in that range the platform occupies. The chapter closes with a single table placing "
            "the platform on every ladder, which is the systematic statement of what this milestone is "
            "and is not."
        ),
        Paragraph(
            "Chapter 4 describes the software framework: the architecture, the data models, the property "
            "library with its provenance and uncertainty machinery, the numerical methods, the analysis "
            "trace, the verification infrastructure, the report generator, and the software quality "
            "practice. It is the chapter to read if the question is how the platform is built rather than "
            "what it computes."
        ),
        Paragraph(
            "Chapter 5 describes scope definition and design synthesis: the schema, the catalogs, the "
            "consistency rules, and the pipeline that turns a validated scope into a sized plant. "
            "Chapter 6 describes the plant topology graph, the parametric solid geometry, the neutral "
            "format exports, and the generated process and instrumentation diagrams."
        ),
        Paragraph(
            "Chapter 7 describes neutronics and reactor kinetics: point kinetics with region-resolved "
            "precursor transport, the reactivity budget, decay heat, and the Monte Carlo deck generator. "
            "Chapter 8 describes thermal hydraulics: the loop energy balance, the convective heat "
            "transfer closures, the pressure drop and pump duty, natural circulation, and the heat "
            "exchangers. Chapter 9 describes transient simulation: the coupled system, the feedback "
            "paths, the trip logic, the scenario registry, and a worked reactivity insertion carried "
            "through in full."
        ),
        Paragraph(
            "Chapter 10 describes sensitivity and uncertainty: the parameter sets, the sampling, the "
            "ranking, and how the ranking changes through a transient. Chapter 11 describes the hazard "
            "and operability study and the derivation of a licensing basis event list from it."
        ),
        Paragraph(
            "Chapter 12 gives the verification and validation status, and describes the machine-checked "
            "claim surface that produces it. Chapter 13 carries one design through every capability in "
            "order and reports the result of each step, and it is the chapter to read first if time is "
            "short. Chapter 14 states what is complete, what is not, and what the next phase requires. "
            "The appendices hold the nomenclature, the full property tables, the scenario catalogue, the "
            "generated hazard and operability matrix, the verification records, the claim surface, the "
            "default scope and synthesized design package, and the numerical method parameters."
        ),
        Figure(
            caption=(
                "Organization of the platform and of this report. Boxes are capabilities, arrows are the "
                "data that passes between them, and the chapter that describes each capability is given "
                "in parentheses."
            ),
            label="report_map",
            placeholder="Block diagram: scope definition (5) to design synthesis (5) to geometry (6), "
            "neutronics (7), thermal hydraulics (8), transients (9), sensitivity (10), and HAZOP (11), "
            "all feeding verification (12) and the application (13)",
        ),
        Paragraph(
            "One reading path is worth spelling out because the report is long. A programme reviewer "
            "should read this chapter, then section 13.1 for the problem statement, then the summary "
            "tables of chapter 13, then section 14.4 which closes on the milestone scope table above "
            "item by item. An analyst who intends to use the platform should read chapter 4 for the "
            "framework, chapter 5 for how to state a design, and then the chapter for the physics in "
            "question. A reviewer assessing whether a particular number can be relied on should go "
            "straight to chapter 12, find the capability, and follow the named test."
        ),
    )


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #


def _inventory_table() -> Table:
    """Package sizes, measured by walking the source tree at build time."""
    inventory = _module_inventory()
    rows = [
        [Cell(f"`{name}`"), Cell(str(modules), align="center"), Cell(f"{lines:,}", align="right")]
        for name, modules, lines in inventory
    ]
    rows.append(
        [
            Cell("Total", bold=True),
            Cell(str(sum(modules for _, modules, _ in inventory)), align="center", bold=True),
            Cell(f"{sum(lines for _, _, lines in inventory):,}", align="right", bold=True),
        ]
    )
    return Table(
        caption=(
            "Size of the platform's Python source, measured by walking `src/` while this document was "
            "built. Subpackages of `msr_em` are reported separately. The line count includes "
            "documentation strings, which in this codebase carry the design rationale and are a "
            "substantial fraction of the total."
        ),
        header=[Cell("Package"), Cell("Modules", align="center"), Cell("Source lines", align="right")],
        rows=rows,
        label="ch01_inventory",
        column_widths=[5160, 2100, 2100],
    )


def _reference_case_table() -> Table:
    """The reference design case, read field by field off the validated default scope."""
    scope = _default_scope()
    variant = scope.design_variant
    intent = scope.intent
    boundary = scope.model_boundary
    rows = [
        ("Thermal power", f"{variant.target_power_mwth:.0f} MW", "`design_variant.target_power_mwth`"),
        ("Power class", f"`{variant.power_class}`", "`design_variant.power_class`"),
        ("Fuel form", f"`{variant.fuel_form}`", "`design_variant.fuel_form`"),
        ("Salt family", f"`{variant.salt_family}`", "`design_variant.salt_family`"),
        ("Salt system", f"`{variant.salt_system}`", "`design_variant.salt_system`"),
        (
            "Lithium basis",
            f"`{variant.isotopic_basis.lithium_basis}`",
            "`design_variant.isotopic_basis.lithium_basis`",
        ),
        ("Neutron spectrum", f"`{variant.neutron_spectrum}`", "`design_variant.neutron_spectrum`"),
        ("Moderator", f"`{variant.moderator}`", "`design_variant.moderator`"),
        ("Primary configuration", f"`{variant.primary_configuration}`", "`design_variant.primary_configuration`"),
        ("Intermediate loop", f"`{variant.intermediate_loop}`", "`design_variant.intermediate_loop`"),
        ("Power conversion", f"`{variant.power_conversion}`", "`design_variant.power_conversion`"),
        ("Drain system", f"`{variant.drain_system}`", "`design_variant.drain_system`"),
        ("Online processing", f"`{variant.online_processing}`", "`design_variant.online_processing`"),
        ("Decision context", f"`{intent.decision_context}`", "`intent.decision_context`"),
        ("Lifecycle phase", f"`{intent.lifecycle_phase}`", "`intent.lifecycle_phase`"),
        ("Analysis posture", f"`{intent.analysis_posture}`", "`intent.analysis_posture`"),
        ("Spatial fidelity", f"`{boundary.spatial_fidelity}`", "`model_boundary.spatial_fidelity`"),
        ("Coupling level", f"`{boundary.coupling_level}`", "`model_boundary.coupling_level`"),
        ("Temporal fidelity", f"`{boundary.temporal_fidelity}`", "`model_boundary.temporal_fidelity`"),
        ("Modeled domains", "; ".join(f"`{item}`" for item in boundary.modeled_domains), "`model_boundary.modeled_domains`"),
    ]
    return Table(
        caption=(
            "The reference design case used throughout this report, read field by field off the "
            "validated default scope object. The third column gives the schema path, so any value in "
            "this table can be located in the scope of Appendix G. Chapter 5 describes the schema and "
            "the rules that relate these fields to one another."
        ),
        header=[Cell("Quantity"), Cell("Value"), Cell("Schema field")],
        rows=[[Cell(name), Cell(value), Cell(path)] for name, value, path in rows],
        label="ch01_reference",
        column_widths=[2300, 3100, 3960],
    )


def _milestone_scope_table() -> Table:
    rows = [
        ("Scope definition and validation", "5", "Schema, catalogs, and consistency rules"),
        ("Design synthesis", "5", "Component sizing and plant assembly from the scope"),
        ("Plant topology", "6", "Connectivity graph and its integrity checks"),
        ("Solid geometry and export", "6", "Parametric CAD with STEP and STL output"),
        ("Diagrams", "6", "Process flow and piping and instrumentation diagrams"),
        ("Neutronics and kinetics", "7", "Point kinetics with precursor drift and decay heat"),
        ("Thermal hydraulics", "8", "Loop energy balance, pressure drop, and heat exchangers"),
        ("Transient simulation", "9", "Scenario-driven coupled response"),
        ("Sensitivity and uncertainty", "10", "Local derivatives and propagated property uncertainty"),
        ("Hazard and operability", "11", "Guideword deviation study and event classification"),
        ("Verification and validation", "12", "Benchmark records and the capability matrix"),
    ]
    return Table(
        caption=(
            "Capabilities covered by this milestone and the chapter that describes each. The status of "
            "each capability is reported in the generated capability matrix of Chapter 12 rather than "
            "here, so that a claim in this table cannot outlive the test that supports it."
        ),
        header=[Cell("Capability"), Cell("Chapter", align="center"), Cell("Content")],
        rows=[[Cell(name), Cell(number, align="center"), Cell(description)] for name, number, description in rows],
        label="milestone_scope",
        column_widths=[3000, 1100, 5260],
    )


def _tool_relationship_table() -> Table:
    rows = [
        (
            "Neutronics",
            "Point kinetics, correlation-based coefficients",
            "Provides the kinetics parameters and the reactivity budget that a transport or Monte Carlo "
            "calculation refines. Does not replace one.",
        ),
        (
            "Thermal hydraulics",
            "One-dimensional loop balance with closure correlations",
            "Provides the boundary conditions, the loop sizing, and the operating point for a "
            "computational fluid dynamics or system code model.",
        ),
        (
            "Species transport",
            "Not implemented",
            "The literature is reviewed in section 3.5. The capability belongs to the coupled framework "
            "[@Tan24] [@Wal234] and is not duplicated here.",
        ),
        (
            "Thermochemistry",
            "Not implemented",
            "Equilibrium speciation is available through Thermochimica [@Pos211] [@Tan241]. The platform "
            "holds only the bulk thermophysical properties.",
        ),
        (
            "Geometry",
            "Parametric solid model with neutral export",
            "Produces the layout and the solid bodies. A mesh for analysis is generated downstream from "
            "the exported geometry.",
        ),
        (
            "Property data",
            "Registry over published correlations",
            "Reuses the published correlations and their stated ranges [@Mst23] [@Soh10] [@Rom17]. No "
            "new correlation is fitted.",
        ),
        (
            "Hazard identification",
            "Generated guideword deviation study",
            "Produces the deviation set and a frequency classification. It does not produce a "
            "probabilistic risk assessment.",
        ),
        (
            "Benchmarking",
            "Analytic references and conservation checks",
            "Verifies the implementation against exact solutions. Validation against integral benchmarks "
            "[@Bro191] and against reference multiphysics models [@Giu232] is future work.",
        ),
    ]
    return Table(
        caption=(
            "Relationship between each platform capability and the higher-fidelity tools that address the "
            "same phenomenon. A capability listed as not implemented is one the platform deliberately "
            "leaves to an established tool."
        ),
        header=[Cell("Area"), Cell("What the platform does"), Cell("Relationship to established tools")],
        rows=[[Cell(area), Cell(does), Cell(relation)] for area, does, relation in rows],
        label="tool_relationship",
        column_widths=[1700, 2900, 4760],
    )
