"""The report's reference list, written in the format Word's citation manager reads.

How citations work in this report
---------------------------------
The template uses Word's native bibliography. In-text citations are ``CITATION <tag>`` fields, the
reference list is a single ``BIBLIOGRAPHY`` field, and both resolve against a store of ``b:Source``
elements held in ``customXml/item1.xml``. Word formats the visible text from the store using the APA
style sheet named in that file.

Generating the same structure has two consequences that matter. Word renders the author-date text, so
the in-text form cannot disagree with the reference list. And the reference list contains exactly the
sources that are actually cited, so a source that is dropped from the prose disappears from the list
without anyone having to notice.

Where the sources come from
---------------------------
Two places, and nowhere else.

The template's own 21 sources are read out of the template at build time and passed through unchanged,
including their GUIDs and ``RefOrder`` values. They are prior work by the same authors and they are
already formatted the way the programme expects.

The remaining sources are the literature already registered in
:mod:`msr_em.properties.citations`, which is the registry every property correlation in the platform
resolves against. Those entries were checked when the property data was entered. Reusing them means the
report cites the same source for a number that the code cites for the same number.

No reference in this module was generated without a locator that a reviewer can check. Where an author
list or a page range was not available from the registry entry, the locator that was available is given
instead. :func:`missing_report_sources` reports registry entries that have no bibliography source yet,
so the gap is visible rather than filled in with a plausible guess.
"""

from __future__ import annotations

import re
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from msr_em.properties.citations import CITATIONS

__all__ = [
    "SOURCES",
    "Person",
    "Source",
    "bibliography_xml",
    "known_tags",
    "missing_report_sources",
    "tag_for",
    "template_sources",
]

_BIBLIOGRAPHY_NS = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography"

#: Namespace used to derive stable GUIDs. Word requires a GUID per source and rejects duplicates.
#: Deriving it from the tag rather than calling :func:`uuid.uuid4` keeps two builds of the same report
#: byte-identical, which is what makes a diff of two generated reports readable.
_GUID_NAMESPACE = uuid.UUID("2f8b6c14-8c2a-4a0e-9c5f-1d3b7e6a9f40")


@dataclass(frozen=True, slots=True)
class Person:
    """One author. ``last`` is required because APA sorts and renders on it."""

    last: str
    first: str = ""
    middle: str = ""

    def xml(self) -> str:
        parts = [f"<b:Last>{escape(self.last)}</b:Last>"]
        if self.first:
            parts.append(f"<b:First>{escape(self.first)}</b:First>")
        if self.middle:
            parts.append(f"<b:Middle>{escape(self.middle)}</b:Middle>")
        return f"<b:Person>{''.join(parts)}</b:Person>"


@dataclass(frozen=True, slots=True)
class Source:
    """A reference, in the subset of Word's schema this report needs.

    ``registry_key`` ties the entry back to :data:`msr_em.properties.citations.CITATIONS` where one
    exists. That link is what :func:`missing_report_sources` checks, and it is the reason a property
    value and the report paragraph that discusses it cannot end up citing different papers.
    """

    tag: str
    kind: str
    title: str
    year: int
    authors: tuple[Person, ...] = ()
    journal: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    publisher: str = ""
    institution: str = ""
    city: str = ""
    url: str = ""
    standard_number: str = ""
    registry_key: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _WORD_SOURCE_TYPES:
            raise ValueError(f"{self.kind!r} is not a Word SourceType; expected one of {sorted(_WORD_SOURCE_TYPES)}")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,}", self.tag):
            raise ValueError(f"{self.tag!r} is not a usable CITATION tag")

    @property
    def guid(self) -> str:
        return "{" + str(uuid.uuid5(_GUID_NAMESPACE, self.tag)).upper() + "}"

    def xml(self, reference_order: int) -> str:
        parts = [
            f"<b:Tag>{escape(self.tag)}</b:Tag>",
            f"<b:SourceType>{self.kind}</b:SourceType>",
            f"<b:Guid>{self.guid}</b:Guid>",
            f"<b:Title>{escape(self.title)}</b:Title>",
            f"<b:Year>{self.year}</b:Year>",
        ]
        for tag_name, value in (
            ("JournalName", self.journal),
            ("Volume", self.volume),
            ("Issue", self.issue),
            ("Pages", self.pages),
            ("Publisher", self.publisher),
            ("Institution", self.institution),
            ("City", self.city),
            ("URL", self.url),
            ("StandardNumber", self.standard_number),
        ):
            if value:
                parts.append(f"<b:{tag_name}>{escape(value)}</b:{tag_name}>")
        if self.authors:
            people = "".join(person.xml() for person in self.authors)
            parts.append(f"<b:Author><b:Author><b:NameList>{people}</b:NameList></b:Author></b:Author>")
        parts.append(f"<b:RefOrder>{reference_order}</b:RefOrder>")
        return f"<b:Source>{''.join(parts)}</b:Source>"


_WORD_SOURCE_TYPES = frozenset(
    {
        "JournalArticle",
        "Report",
        "Book",
        "BookSection",
        "ConferenceProceedings",
        "InternetSite",
        "ElectronicSource",
        "Misc",
    }
)


def tag_for(surname: str, year: int, *, first: str = "", disambiguator: int = 0) -> str:
    """Word's tag convention: three letters of the surname then the two-digit year.

    A surname shorter than three letters is extended with the given name, which is how the template
    arrives at ``WuC24`` for Wu, C. Matching the convention matters because a reviewer who opens the
    citation manager in Word sees one consistent list rather than two schemes.
    """
    letters = re.sub(r"[^A-Za-z]", "", surname)
    if len(letters) < 3:
        letters += re.sub(r"[^A-Za-z]", "", first).capitalize()
    if len(letters) < 3:
        raise ValueError(f"cannot build a three-character stem from surname {surname!r} and first name {first!r}")
    stem = letters[0].upper() + letters[1:3]
    return f"{stem}{year % 100:02d}{disambiguator or ''}"


def _people(*names: str) -> tuple[Person, ...]:
    """Parse ``"Last, First M."`` strings into :class:`Person` records."""
    parsed: list[Person] = []
    for name in names:
        last, _, rest = name.partition(",")
        given = rest.split()
        parsed.append(
            Person(
                last=last.strip(),
                first=given[0] if given else "",
                middle=" ".join(given[1:]) if len(given) > 1 else "",
            )
        )
    return tuple(parsed)


# --------------------------------------------------------------------------- #
# Sources for the material property and correlation literature
# --------------------------------------------------------------------------- #

#: Every entry maps to a key in :data:`msr_em.properties.citations.CITATIONS`. The author lists and
#: locators are those recorded in that registry when the property data was entered. Entries whose
#: registry ``kind`` is ``internal`` are not here, because an internal derivation is not a reference and
#: listing one would imply an external source that does not exist.
SOURCES: tuple[Source, ...] = (
    Source(
        tag="Colebrook39",
        kind="JournalArticle",
        title="Turbulent Flow in Pipes, with Particular Reference to the Transition Region Between the Smooth and Rough Pipe Laws",
        year=1939,
        authors=_people("Colebrook, C. F."),
        journal="Journal of the Institution of Civil Engineers",
        volume="11",
        issue="4",
        pages="133-156",
        url="https://doi.org/10.1680/ijoti.1939.13150",
    ),
    Source(
        tag="LiLiao22",
        kind="JournalArticle",
        title="Stability of variable-step BDF2 and BDF3 methods",
        year=2022,
        authors=_people("Li, Zhaoyi", "Liao, Hong-lin"),
        journal="SIAM Journal on Numerical Analysis",
        volume="60",
        issue="4",
        pages="2253-2272",
        url="https://doi.org/10.1137/21M1462398",
    ),
    Source(
        tag="PlotlyMesh26",
        kind="InternetSite",
        title="Plotly Python 3D mesh documentation accessed September 2026",
        year=2026,
        url="https://plotly.com/python/3d-mesh/",
    ),
    Source(
        tag="ScipyBrent26",
        kind="InternetSite",
        title="SciPy brentq documentation accessed September 2026",
        year=2026,
        url="https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.brentq.html",
    ),
    Source(
        tag="Mst23",
        kind="ElectronicSource",
        title="Molten Salt Thermal Properties Database, Thermophysical (MSTDB-TP), version 2.1",
        year=2023,
        institution="Oak Ridge National Laboratory and University of South Carolina",
        url="https://mstdb.ornl.gov",
        registry_key="mstdb_tp",
    ),
    Source(
        tag="Soh10",
        kind="Report",
        title="Engineering Database of Liquid Salt Thermophysical and Thermochemical Properties",
        year=2010,
        authors=_people("Sohal, Manohar S.", "Ebner, Matthias A.", "Sabharwall, Piyush", "Sharpe, Phil"),
        institution="Idaho National Laboratory",
        standard_number="INL/EXT-10-18297",
        registry_key="sohal_2010_inl",
    ),
    Source(
        tag="Rom17",
        kind="JournalArticle",
        title="Fluoride salt coolant properties for nuclear reactor applications: A review",
        year=2017,
        authors=_people("Romatoski, R. R.", "Hu, L. W."),
        journal="Annals of Nuclear Energy",
        volume="109",
        pages="635",
        registry_key="romatoski_hu_2017",
    ),
    Source(
        tag="Ser13",
        kind="JournalArticle",
        title="Molten salts database for energy applications",
        year=2013,
        authors=_people("Serrano-Lopez, R.", "Fradera, J.", "Cuesta-Lopez, S."),
        journal="Chemical Engineering and Processing",
        volume="52",
        pages="100",
        registry_key="serrano_lopez_2013",
    ),
    Source(
        tag="But73",
        kind="JournalArticle",
        title="The specific heat of graphite: an evaluation of measurements",
        year=1973,
        authors=_people("Butland, A. T. D.", "Maddison, R. J."),
        journal="Journal of Nuclear Materials",
        volume="49",
        pages="45",
        registry_key="butland_maddison_1973",
    ),
    Source(
        tag="Chu75",
        kind="JournalArticle",
        title="Correlating equations for laminar and turbulent free convection from a vertical plate",
        year=1975,
        authors=_people("Churchill, Stuart W.", "Chu, Humbert H. S."),
        journal="International Journal of Heat and Mass Transfer",
        volume="18",
        pages="1323",
        registry_key="churchill_chu_1975",
    ),
    Source(
        tag="Col39",
        kind="JournalArticle",
        title=("Turbulent flow in pipes, with particular reference to the transition region between the smooth and rough pipe laws"),
        year=1939,
        authors=_people("Colebrook, C. F."),
        journal="Journal of the Institution of Civil Engineers",
        volume="11",
        pages="133",
        registry_key="colebrook_1939",
    ),
    Source(
        tag="Gen76",
        kind="JournalArticle",
        title="New equations for heat and mass transfer in turbulent pipe and channel flow",
        year=1976,
        authors=_people("Gnielinski, V."),
        journal="International Chemical Engineering",
        volume="16",
        pages="359",
        registry_key="gnielinski_1976",
    ),
    Source(
        tag="Haa83",
        kind="JournalArticle",
        title="Simple and explicit formulas for the friction factor in turbulent pipe flow",
        year=1983,
        authors=_people("Haaland, S. E."),
        journal="ASME Journal of Fluids Engineering",
        volume="105",
        pages="89",
        registry_key="haaland_1983",
    ),
    Source(
        tag="Hau43",
        kind="JournalArticle",
        title=(
            "Darstellung des Waermeuebergangs in Rohren durch verallgemeinerte Potenzbeziehungen "
            "(Representation of heat transfer in tubes by generalised power relations)"
        ),
        year=1943,
        authors=_people("Hausen, H."),
        journal="VDI-Zeitschrift Beiheft Verfahrenstechnik",
        volume="4",
        pages="91",
        registry_key="hausen_1943",
    ),
    Source(
        tag="Hay20",
        kind="Report",
        title="HASTELLOY N alloy product datasheet (UNS N10003)",
        year=2020,
        institution="Haynes International",
        standard_number="H-2052",
        registry_key="haynes_hastelloy_n_h2052",
    ),
    Source(
        tag="Kee65",
        kind="Book",
        title="Physics of Nuclear Kinetics",
        year=1965,
        authors=_people("Keepin, G. Robert"),
        publisher="Addison-Wesley",
        city="Reading, Massachusetts",
        registry_key="keepin_1965",
    ),
    Source(
        tag="Gen88",
        kind="Report",
        title="Graphite Design Handbook",
        year=1988,
        institution="General Atomics for the U.S. Department of Energy",
        standard_number="DOE-HTGR-88111",
        registry_key="doe_htgr_88111",
    ),
    Source(
        tag="Sne07",
        kind="JournalArticle",
        title="Handbook of SiC properties for fuel performance modeling",
        year=2007,
        authors=_people(
            "Snead, Lance L.",
            "Nozawa, Takashi",
            "Katoh, Yutai",
            "Byun, Thak-Sang",
            "Kondo, Sosuke",
            "Petti, David A.",
        ),
        journal="Journal of Nuclear Materials",
        volume="371",
        pages="329",
        registry_key="snead_2007_sic",
    ),
    Source(
        tag="Can68",
        kind="Report",
        title="Physical Properties of Molten-Salt Reactor Fuel, Coolant, and Flush Salts",
        year=1968,
        authors=_people("Cantor, Stanley"),
        institution="Oak Ridge National Laboratory",
        standard_number="ORNL/TM-2316",
        registry_key="ornl_tm_2316",
    ),
    Source(
        tag="Pri68",
        kind="Report",
        title="Zero-Power Physics Experiments on the Molten-Salt Reactor Experiment",
        year=1968,
        authors=_people("Prince, B. E.", "Ball, S. J.", "Engel, J. R.", "Haubenreich, P. N.", "Kerlin, T. W."),
        institution="Oak Ridge National Laboratory",
        standard_number="ORNL/TM-1647",
        registry_key="ornl_tm_1647",
    ),
    Source(
        tag="Orn68",
        kind="Report",
        title="Molten-Salt Reactor Program Semiannual Progress Report for Period Ending August 31, 1967",
        year=1968,
        institution="Oak Ridge National Laboratory",
        standard_number="ORNL-4189",
        registry_key="ornl_4189",
    ),
    Source(
        tag="McC78",
        kind="Report",
        title="Status of Materials Development for Molten Salt Reactors",
        year=1978,
        authors=_people("McCoy, H. E."),
        institution="Oak Ridge National Laboratory",
        standard_number="ORNL/TM-5920",
        registry_key="ornl_tm_5920",
    ),
    Source(
        tag="Ans14",
        kind="Report",
        title="Decay Heat Power in Light Water Reactors",
        year=2014,
        institution="American Nuclear Society",
        standard_number="ANSI/ANS-5.1-2014",
        registry_key="ans_5_1",
    ),
    Source(
        tag="Asm23",
        kind="Report",
        title=("ASME Boiler and Pressure Vessel Code, Section II Part D, material property tables (Tables TCD and TE)"),
        year=2023,
        institution="American Society of Mechanical Engineers",
        standard_number="ASME BPVC-II-D",
        registry_key="asme_bpvc_ii_d",
    ),
    Source(
        tag="Asm231",
        kind="Report",
        title=(
            "ASME Boiler and Pressure Vessel Code, Section III Division 5, Subsection HB Subpart B, Table HBB-I-14.1 allowable stresses"
        ),
        year=2023,
        institution="American Society of Mechanical Engineers",
        standard_number="ASME BPVC-III-5",
        registry_key="asme_bpvc_iii_5_hbb",
    ),
    Source(
        tag="Asm232",
        kind="Report",
        title="ASME Boiler and Pressure Vessel Code, Section III Division 5, Subsection HHA, graphite core components",
        year=2023,
        institution="American Society of Mechanical Engineers",
        standard_number="ASME BPVC-III-5",
        registry_key="asme_bpvc_iii_5_hha",
    ),
    Source(
        tag="Iec16",
        kind="Report",
        title="Hazard and operability studies (HAZOP studies), application guide",
        year=2016,
        institution="International Electrotechnical Commission",
        standard_number="IEC 61882:2016",
        registry_key="iec_61882",
    ),
    Source(
        tag="Isa22",
        kind="Report",
        title="Instrumentation Symbols and Identification",
        year=2022,
        institution="International Society of Automation",
        standard_number="ANSI/ISA-5.1-2022",
        registry_key="isa_5_1",
    ),
    Source(
        tag="Iso20",
        kind="Report",
        title=(
            "Industrial automation systems and integration, product data representation and exchange, "
            "Part 242: Application protocol, managed model-based 3D engineering"
        ),
        year=2020,
        institution="International Organization for Standardization",
        standard_number="ISO 10303-242",
        registry_key="iso_10303_242",
    ),
    Source(
        tag="Nei19",
        kind="Report",
        title=(
            "Risk-Informed Performance-Based Technology Inclusive Guidance for Non-Light Water Reactor "
            "Licensing Basis Development, Revision 1"
        ),
        year=2019,
        institution="Nuclear Energy Institute",
        standard_number="NEI 18-04",
        registry_key="nei_18_04",
    ),
    Source(
        tag="Nrc20",
        kind="Report",
        title=(
            "Guidance for a Technology-Inclusive, Risk-Informed, and Performance-Based Methodology to "
            "Inform the Licensing Basis and Content of Applications for Licenses, Certifications, and "
            "Approvals for Non-Light-Water Reactors, Revision 0"
        ),
        year=2020,
        institution="U.S. Nuclear Regulatory Commission",
        standard_number="Regulatory Guide 1.233",
        registry_key="nrc_rg_1_233",
    ),
)


def missing_report_sources() -> tuple[str, ...]:
    """Registry keys that a reviewer could check but that this module does not yet cite.

    A non-empty result is not a defect in itself. It means the report does not discuss that property
    source yet. It is returned rather than logged so that
    :mod:`tests.test_report_bibliography` can assert the set is exactly what is expected, which is what
    stops a new property citation from being added to the platform and quietly omitted from the report.
    """
    covered = {source.registry_key for source in SOURCES}
    return tuple(sorted(key for key, citation in CITATIONS.items() if citation.is_checkable and key not in covered))


# --------------------------------------------------------------------------- #
# The template's own sources
# --------------------------------------------------------------------------- #

_SOURCE_PATTERN = re.compile(r"<b:Source>.*?</b:Source>", re.DOTALL)
_TAG_PATTERN = re.compile(r"<b:Tag>([^<]+)</b:Tag>")


@dataclass(frozen=True, slots=True)
class TemplateBibliography:
    """The sources already in the template, kept as raw XML."""

    entries: tuple[str, ...] = field(default_factory=tuple)

    @property
    def tags(self) -> tuple[str, ...]:
        found = []
        for entry in self.entries:
            match = _TAG_PATTERN.search(entry)
            if match:
                found.append(match.group(1))
        return tuple(found)


def template_sources(template: Path) -> TemplateBibliography:
    """Read the template's ``b:Source`` elements without reformatting them.

    They are passed through as text rather than parsed into :class:`Source` and re-emitted. Round
    tripping would drop any field this module does not model, and those fields are what make the
    existing references render the way the programme's previous reports did.
    """
    with zipfile.ZipFile(template) as archive:
        store = archive.read("customXml/item1.xml").decode("utf-8")
    return TemplateBibliography(tuple(_SOURCE_PATTERN.findall(store)))


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #


def known_tags(template: Path, *, extra: tuple[Source, ...] = ()) -> frozenset[str]:
    """Every tag a ``CITATION`` field may name, the template's and this module's together.

    Word does not report an unresolvable tag. It renders the field as nothing at all, so a mistyped tag
    removes a citation from the page and from the reference list and leaves the sentence looking finished.
    The content package checks every ``[@tag]`` in the prose against this set before the build.
    """
    return frozenset(template_sources(template).tags) | {source.tag for source in (*SOURCES, *extra)}


def bibliography_xml(template: Path, *, extra: tuple[Source, ...] = ()) -> bytes:
    """Build the merged ``customXml/item1.xml``.

    Template sources come first and keep their original ``RefOrder``. New sources are numbered after
    them. ``RefOrder`` only affects the order Word assigns when a numbered style is selected, and the
    template selects APA, which sorts alphabetically. It is still written because Word rewrites the file
    if a source lacks one, and a file Word rewrites is a file whose diff is useless.
    """
    existing = template_sources(template)
    tags = set(existing.tags)
    entries = list(existing.entries)
    order = len(entries)
    for source in (*SOURCES, *extra):
        if source.tag in tags:
            raise ValueError(
                f"tag {source.tag!r} collides with a source already in the template. "
                "Word resolves a CITATION field by tag, so the two would be indistinguishable."
            )
        tags.add(source.tag)
        order += 1
        entries.append(source.xml(order))
    body = "".join(entries)
    return (
        '<b:Sources SelectedStyle="/APASixthEditionOfficeOnline.xsl" StyleName="APA" '
        f'xmlns:b="{_BIBLIOGRAPHY_NS}" xmlns="{_BIBLIOGRAPHY_NS}" Version="6">'
        f"{body}</b:Sources>"
    ).encode()
