"""Summary, acknowledgments, acronyms, and the references chapter.

The acronym list is generated from one table so that the expansion in the list and the expansion used at
first mention in the prose come from the same place. The list is alphabetised on build. The summary
quotes the size of the enumerated design space from the live catalogs in :mod:design-choice catalogue,
so the figure in the front matter cannot drift from the schema the platform validates against.
"""

from __future__ import annotations

from functools import lru_cache

from msr_em.report import ooxml
from msr_em.report.document import Block, Chapter, Paragraph, Raw, acronyms
from msr_scope_v1.catalogs import MULTI_SELECT_CATALOGS, SINGLE_SELECT_OPTION_MAPS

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
ACRONYMS: tuple[tuple[str, str], ...] = tuple(sorted(_ABBREVIATIONS, key=lambda entry: entry[0].lower()))


@lru_cache(maxsize=1)
def _design_space() -> tuple[int, int, int, int]:
    """Single-select axes, single-select options, multi-select catalogs, and multi-select members."""
    axis_sizes = [len(catalog) for catalog in SINGLE_SELECT_OPTION_MAPS.values()]
    members = sum(len(catalog) for catalog in MULTI_SELECT_CATALOGS.values())
    return len(axis_sizes), sum(axis_sizes), len(MULTI_SELECT_CATALOGS), members


def _summary() -> tuple[str, ...]:
    """A concise technical summary built from the current reference package."""
    from msr_em.cad.assembly import PlantAssembly
    from msr_em.synthesis import synthesize_design
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    package = synthesize_design(scope)
    assembly = PlantAssembly.from_package(package)
    return (
        "This report documents a Python platform for molten salt reactor evaluation. A typed scope "
        "defines the plant concept and analysis task. Design synthesis creates a tagged plant package. "
        "That package supplies the geometry, diagrams, simulation inputs, and hazard study. The "
        "report records the methods and calculated results for one 400 MW thermal reference design.",
        f"The reference synthesis creates {len(package.systems)} systems, {len(package.components)} "
        f"components, and {len(package.interfaces)} interfaces. The CAD assembly places "
        f"{len(assembly.components)} components and routes {len(assembly.pipe_runs)} pipe runs. "
        "The figures and tables in chapters 5 and 6 are generated from these records. They show the "
        "same equipment tags and primary flow order as the analysis package.",
        "The neutronics model solves point kinetics with six delayed neutron groups. It transports "
        "precursors through loop regions and calculates the change in effective delayed fraction with "
        "flow. The thermal model solves lumped salt and structure energy balances. It evaluates "
        "temperature-dependent properties through a cited registry and records an energy ledger. "
        "Chapters 7 and 8 give the equations and the reference calculations.",
        "Transient runs use a common scenario registry. The worked reactivity insertion in chapter 13 "
        "reports the power and temperature histories, the protection event sequence, and the final "
        "operating mode. Sensitivity analysis samples declared input ranges. The hazard and "
        "operability analysis applies guidewords to nodes derived from the plant topology. Each "
        "result is accompanied by the configuration that produced it.",
        "Numerical verification compares the kinetics solution with the inhour relation, a matrix exponential, and stationary inventory balances. Thermal and hydraulic calculations are checked against analytical relaxation, pressure balance, and conservation identities. Geometric checks examine mesh refinement, closed surfaces, and connected flow ports. Chapter 12 presents the verification evidence. Appendices E and F give the case specifications and detailed numerical results.",
        "The refined kinetics method combines conservative precursor transport with implicit BDF2 integration and exact block elimination. The controlled temporal study shows second-order convergence. The hydraulic calculation solves implicit wall friction and buoyancy balance. Exact relaxation and incremental drain accounting recover analytical mass and energy totals in a manufactured case. Detailed derivations and verification specifications accompany these results.",
    )


ACKNOWLEDGMENTS = (
    "The report draws on published molten salt reactor measurements and modeling literature. "
    "The Molten Salt Reactor Experiment operating and physics record supplies historical context "
    "[@Pri68] [@Can68]. The property and numerical method sources are cited where their data and "
    "equations enter the platform.",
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
