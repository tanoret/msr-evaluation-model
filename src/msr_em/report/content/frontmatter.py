"""Summary, acknowledgments, acronyms, and the references chapter.

The acronym list is generated from one table so that the expansion in the list and the expansion used at
first mention in the prose come from the same place. The list is alphabetised on build. The summary
quotes the size of the enumerated design space from the live catalogs in :mod:`msr_scope_v1.catalogs`,
so the figure in the front matter cannot drift from the schema the platform validates against.
"""

from __future__ import annotations

from functools import lru_cache

from msr_scope_v1.catalogs import MULTI_SELECT_CATALOGS, SINGLE_SELECT_OPTION_MAPS

from msr_em.report import ooxml
from msr_em.report.document import Block, Chapter, Paragraph, Raw, acronyms

__all__ = ["ACRONYMS", "blocks", "references_chapter"]


#: Every abbreviation the report uses, with the expansion given at first mention. Written in any order
#: and sorted below, so adding one is a one-line edit that cannot break the alphabetisation.
_ABBREVIATIONS: tuple[tuple[str, str], ...] = (
    ("AOO", "anticipated operational occurrence"),
    ("ARE", "Aircraft Reactor Experiment"),
    ("ART", "Advanced Reactor Technologies"),
    ("ASME", "American Society of Mechanical Engineers"),
    ("BDBE", "beyond design basis event"),
    ("BIM", "building information model"),
    ("BOP", "balance of plant"),
    ("CAD", "computer-aided design"),
    ("CFD", "computational fluid dynamics"),
    ("CI", "continuous integration"),
    ("CLI", "command-line interface"),
    ("CSG", "constructive solid geometry"),
    ("CSV", "comma-separated values"),
    ("DBE", "design basis event"),
    ("DNP", "delayed neutron precursor"),
    ("DOE", "U.S. Department of Energy"),
    ("DRACS", "direct reactor auxiliary cooling system"),
    ("EM", "engineering and modeling"),
    ("F-C", "frequency-consequence"),
    ("FHR", "fluoride-salt-cooled high-temperature reactor"),
    ("FLiBe", "lithium fluoride and beryllium fluoride eutectic salt"),
    ("FLiNaK", "lithium, sodium, and potassium fluoride eutectic salt"),
    ("GIF", "Generation IV International Forum"),
    ("HAZOP", "hazard and operability"),
    ("HTGR", "high-temperature gas-cooled reactor"),
    ("HX", "heat exchanger"),
    ("IAEA", "International Atomic Energy Agency"),
    ("IHX", "intermediate heat exchanger"),
    ("INL", "Idaho National Laboratory"),
    ("ISA", "International Society of Automation"),
    ("JSON", "JavaScript Object Notation"),
    ("LBE", "licensing basis event"),
    ("LMP", "Licensing Modernization Project"),
    ("LOCA", "loss-of-coolant accident"),
    ("LOFA", "loss-of-flow accident"),
    ("LOHS", "loss of heat sink"),
    ("LWR", "light water reactor"),
    ("MOOSE", "Multiphysics Object-Oriented Simulation Environment"),
    ("MSBR", "Molten Salt Breeder Reactor"),
    ("MSFR", "Molten Salt Fast Reactor"),
    ("MSR", "molten salt reactor"),
    ("MSRE", "Molten Salt Reactor Experiment"),
    ("MSRR", "Molten Salt Research Reactor"),
    ("MSTDB", "Molten Salt Thermal Properties Database"),
    ("NEAMS", "Nuclear Energy Advanced Modeling and Simulation"),
    ("NEI", "Nuclear Energy Institute"),
    ("NIST", "National Institute of Standards and Technology"),
    ("NRC", "U.S. Nuclear Regulatory Commission"),
    ("ODE", "ordinary differential equation"),
    ("OMML", "Office Math Markup Language"),
    ("OOXML", "Office Open Extensible Markup Language"),
    ("ORNL", "Oak Ridge National Laboratory"),
    ("P&ID", "piping and instrumentation diagram"),
    ("PFD", "process flow diagram"),
    ("PIRT", "phenomena identification and ranking table"),
    ("PRA", "probabilistic risk assessment"),
    ("QA", "quality assurance"),
    ("RCS", "reactivity control system"),
    ("SI", "International System of Units"),
    ("SSC", "structures, systems, and components"),
    ("STEP", "Standard for the Exchange of Product model data"),
    ("STL", "stereolithography"),
    ("SVG", "scalable vector graphics"),
    ("TH", "thermal hydraulics"),
    ("TRISO", "tristructural isotropic"),
    ("UQ", "uncertainty quantification"),
    ("V&V", "verification and validation"),
)

#: The alphabetised acronym list. Sorting here rather than by hand means the declaration order above
#: carries no meaning and cannot be wrong.
ACRONYMS: tuple[tuple[str, str], ...] = tuple(
    sorted(_ABBREVIATIONS, key=lambda entry: entry[0].lower())
)


@lru_cache(maxsize=1)
def _design_space() -> tuple[int, int, int, int]:
    """Single-select axes, single-select options, multi-select catalogs, and multi-select members."""
    axis_sizes = [len(catalog) for catalog in SINGLE_SELECT_OPTION_MAPS.values()]
    members = sum(len(catalog) for catalog in MULTI_SELECT_CATALOGS.values())
    return len(axis_sizes), sum(axis_sizes), len(MULTI_SELECT_CATALOGS), members


def _summary() -> tuple[str, ...]:
    """The executive summary. Design-space sizes are read from the live catalogs."""
    axes, options, catalogs, members = _design_space()
    return (
        "This report documents a software platform for the engineering and modeling of molten salt "
        "reactors (MSRs). The platform takes a statement of design scope, synthesizes a dimensionally "
        "consistent plant design from it, and analyzes that design with neutronics, thermal hydraulic, "
        "transient, sensitivity, and hazard models. It produces the artifacts an engineering team works "
        "from: a sized component list, a plant topology with a connected flow path, process flow and "
        "piping and instrumentation diagrams, solid geometry for export, steady-state and transient "
        "operating histories, sensitivity rankings, and a generated hazard and operability (HAZOP) "
        "matrix with derived licensing basis events. Every material property the models call carries a "
        "literature citation, a validity temperature window, and a one-sigma uncertainty band, so a "
        "number in a result table traces to the measurement that supports it.",
        "The platform closes a specific gap between concept selection and detailed multiphysics "
        "analysis. High-fidelity MSR simulation is established capability. The Multiphysics "
        "Object-Oriented Simulation Environment (MOOSE) supports coupled neutronics, thermal "
        "hydraulics, and species transport for salt systems [@Mar211] [@Tan24], and equilibrium "
        "thermochemistry is available in the same framework through Thermochimica [@Pos211] [@Tan241]. "
        "Such a calculation needs a design to analyze, and arriving at that design means choosing a "
        "fuel form, a salt, a structural alloy, a power level, a primary loop arrangement, a decay heat "
        "removal path, and a power conversion cycle, each of which constrains the others. The platform "
        "makes those choices explicit, enforces the constraints between them, and emits the geometry, "
        "the property set, and the parameter set that a higher-fidelity calculation takes as input.",
        "The design space is enumerated rather than described. The scope schema `msr_scope_v1` defines "
        f"{axes} single-select design axes carrying {options} catalogued options between them, plus "
        f"{catalogs} multi-select catalogs holding {members} further members for items such as "
        "instrumentation, off-gas treatment steps, and safety functions. Cross-field rules reject "
        "combinations that cannot be built, so a scope that validates is a scope that the synthesis "
        "engine can size. The reference case used throughout the report is a 400 MW thermal "
        "circulating-fuel design on a lithium-7 enriched fluoride salt with graphite moderation in "
        "core, a loop primary configuration, a freeze plug and drain tank, continuous online "
        "processing, an intermediate loop, and a Brayton power conversion cycle.",
        "Design synthesis converts that scope into a plant. It sizes the core, the primary loop, the "
        "pumps, the heat exchangers, and the drain tank; it assigns materials and computes salt "
        "inventories and residence times; and it builds a component graph whose connectivity is checked "
        "for a closed primary circuit before any analysis runs. The same graph drives the generated "
        "process flow diagram, the piping and instrumentation diagram drawn with International Society "
        "of Automation (ISA) symbols, the three-dimensional building information model, and the "
        "constructive solid geometry that exports to standard interchange formats. Geometry, diagrams, "
        "and analysis input therefore come from one description of the plant and cannot disagree.",
        "The neutronics capability solves point kinetics with the delayed neutron precursor drift that "
        "distinguishes a circulating-fuel reactor from a solid-fuel one. Precursors are advected around "
        "the loop, and the fraction that decays outside the core is computed rather than assumed, which "
        "recovers the effective delayed neutron fraction reduction measured at the Molten Salt Reactor "
        "Experiment (MSRE) [@Pri68] [@Hay20]. The inhour equation is solved for the reactivity "
        "corresponding to a given asymptotic period, and the round trip between reactivity and period "
        "is held by unit test. Decay heat follows a decay power correlation, and an interface to OpenMC "
        "generates a lattice model for cases where a transport solution is wanted.",
        "The thermal hydraulic capability solves a lumped-node loop energy and momentum balance with "
        "published closure correlations. Forced convection uses Dittus-Boelter [@Col39] and Gnielinski "
        "[@Gen76] according to the flow regime, laminar and transition friction follow Churchill "
        "[@Chu75], and natural circulation is closed on a buoyancy head balanced against the loop "
        "pressure drop. Heat exchanger duty is computed by effectiveness and by log-mean temperature "
        "difference, and the two agree to within the tolerance stated in chapter 8. Salt and structural "
        "properties resolve against the Molten Salt Thermal Properties Database (MSTDB) [@Mst23] "
        "[@Ard221] and the Oak Ridge National Laboratory (ORNL) measurement record [@Can68], and a "
        "correlation evaluated outside its stated window raises rather than extrapolating quietly.",
        "Transient simulation couples the kinetics and the loop model and adds a protection system. "
        "Reactivity insertions, pump trips, loss of heat sink, and loss of forced flow are driven "
        "through a scenario registry, trip logic acts on measured signals with setpoints and delays, "
        "and the freeze plug drain path is modeled as an actuated response. Sensitivity analysis "
        "samples the input space and ranks the parameters that move each figure of merit, which "
        "identifies where a measurement campaign buys the most reduction in output uncertainty. The "
        "HAZOP generator applies guidewords to each node of the plant graph, produces cause, "
        "consequence, and safeguard entries, and derives a licensing basis event list ordered by "
        "frequency and consequence in the manner of the Licensing Modernization Project [@Nei19] "
        "[@Nrc20].",
        "Claims about the platform are executable. A status file in the repository root is the single "
        "claim surface; each row names a capability, its verification level, and the pytest node "
        "identifier that demonstrates it. A continuous integration job parses that file, runs every "
        "cited test, and fails if a cited test is missing, renamed, skipped, or failing. A capability "
        "is therefore reported as verified only while a passing test verifies it, and the verification "
        "matrix in chapter 12 is generated from that same file rather than maintained beside it.",
        "This report is itself generated by the platform. Each chapter is a Python module that calls "
        "the live engines at build time, so the tables, the worked examples, and the numbers quoted in "
        "the prose are computed from the code the report describes rather than transcribed from an "
        "earlier run. A change to a correlation changes the report on the next build. The document is "
        "assembled against the Advanced Reactor Technologies (ART) template, equations are emitted as "
        "native Office Math Markup Language (OMML), and citations are emitted as live Word fields "
        "resolved against the template bibliography store.",
        "The report is organized in the order a user meets the platform. Chapter 2 reviews MSR concepts "
        "and the experimental record behind them. Chapter 3 reviews the models used for MSR analysis "
        "and states which the platform implements and at what fidelity. Chapter 4 describes the "
        "software framework, the property library, the numerics, and the verification infrastructure. "
        "Chapters 5 through 11 describe each analysis capability in turn, giving the governing "
        "equations, the discretization, the closure correlations with their sources and windows, the "
        "verification evidence, and a worked result on the reference case. Chapter 12 gives the "
        "verification and validation status. Chapter 13 carries the reference case end to end through "
        "every capability. Chapter 14 states what this milestone delivers and what the next one "
        "requires. Each chapter closes with a short section stating what its model does not do, so the "
        "boundary of every capability is recorded in one place rather than argued throughout.",
    )


ACKNOWLEDGMENTS = (
    "This work was supported by the U.S. Department of Energy (DOE) Office of Nuclear Energy under the "
    "Advanced Reactor Technologies (ART) program. The molten salt reactor modeling capability this "
    "platform builds on was developed by the MOOSE team and the ART Molten Salt Reactor campaign at Idaho "
    "National Laboratory (INL) and its partner laboratories.",
    "The property data the platform resolves against comes from the Molten Salt Thermal Properties "
    "Database (MSTDB) [@Mst23] [@Ard221] and from the Oak Ridge National Laboratory (ORNL) molten salt "
    "program reports that remain the primary record of MSR operation [@Can68] [@Pri68]. The MSRE design "
    "and operating reports [@Orn68] [@Sha711] in particular supply the measured quantities that several "
    "of the platform's models are checked against, and they remain the reason a circulating-fuel model "
    "can be validated at all.",
    "The closure correlations the thermal hydraulic models call are taken from the open heat transfer "
    "literature rather than rederived, and the report cites each at the point of use. The hazard "
    "analysis structure follows the guideword method as it is documented in the process safety "
    "standards [@Iec16] and the risk-informed event categorization published by the Nuclear Energy "
    "Institute (NEI) and endorsed by the U.S. Nuclear Regulatory Commission (NRC) [@Nei19] [@Nrc20].",
)


def blocks() -> list[Block]:
    """The front matter, in the order the template places it."""
    out: list[Block] = [Raw(ooxml.frontmatter_heading("SUMMARY"))]
    out.extend(Paragraph(text) for text in _summary())
    out.append(Raw(ooxml.frontmatter_heading("ACKNOWLEDGMENTS")))
    out.extend(Paragraph(text) for text in ACKNOWLEDGMENTS)
    out.append(Raw(ooxml.frontmatter_heading("CONTENTS")))
    out.append(Raw(ooxml.toc_field()))
    out.append(Raw(ooxml.frontmatter_heading("FIGURES")))
    out.append(Raw(ooxml.toc_field(figures=True)))
    out.append(Raw(ooxml.frontmatter_heading("ACRONYMS")))
    out.extend(acronyms(ACRONYMS))
    return out


def references_chapter() -> Chapter:
    """The reference list, rendered by Word from the citations the prose actually used.

    The chapter holds a single ``BIBLIOGRAPHY`` field and no prose. A source that is dropped from the
    text therefore disappears from the list without anyone having to remember to remove it.
    """
    chapter = Chapter("REFERENCES")
    chapter.add(Raw(ooxml.bibliography_field()))
    return chapter
