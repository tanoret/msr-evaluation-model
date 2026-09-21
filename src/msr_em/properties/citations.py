"""Citation registry for every number in :mod:`msr_em.properties`.

Each YAML ``source`` key must resolve here (``tests/test_property_consistency.py`` enforces that).
``identifier`` is a locator a reviewer can actually check: a DOI, an ORNL/INL report number, an ASME
code paragraph, a vendor datasheet number, or a database release. **No DOI is invented.** Where the
DOI is not known with certainty the journal volume/page locator is given instead and ``kind`` records
what sort of document it is.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

CitationKind = Literal["journal", "report", "standard", "datasheet", "database", "internal"]

#: Kinds a reviewer can independently check. ``internal`` deliberately is not one of them.
EXTERNAL_KINDS: frozenset[str] = frozenset({"journal", "report", "standard", "datasheet", "database"})


@dataclass(frozen=True, slots=True)
class Citation:
    """A single literature reference, or an explicit admission that there is not one.

    ``kind="internal"`` marks a value that came from this repository's own reduced-order code and is
    **not** traceable to a measurement. Such an entry exists so that "we do not know where this number
    came from" is a *representable and visible* state. The alternative — attaching a real paper to a
    number that was not taken from it — is the failure mode this whole package exists to prevent, and
    is worse than admitting the gap. :meth:`is_checkable` is what tests and the property loader use to
    tell the two apart.
    """

    key: str
    title: str
    identifier: str
    kind: CitationKind
    year: int

    @property
    def is_checkable(self) -> bool:
        """True when a reviewer can look this up in a document outside this repository."""
        return self.kind in EXTERNAL_KINDS

    def __str__(self) -> str:
        return f"{self.title} [{self.identifier}, {self.year}]"


class CitationRegistry(Mapping[str, Citation]):
    """Immutable ``key -> Citation`` mapping with a helpful error for unknown keys."""

    def __init__(self, citations: tuple[Citation, ...]) -> None:
        seen: dict[str, Citation] = {}
        for item in citations:
            if item.key in seen:
                raise ValueError(f"Duplicate citation key {item.key!r}.")
            seen[item.key] = item
        self._items: dict[str, Citation] = seen

    def __getitem__(self, key: str) -> Citation:
        try:
            return self._items[key]
        except KeyError:
            raise KeyError(f"Unknown citation key {key!r}. Known keys: {', '.join(sorted(self._items))}") from None

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def keys_tuple(self) -> tuple[str, ...]:
        """Sorted tuple of registered citation keys."""
        return tuple(sorted(self._items))


CITATIONS = CitationRegistry(
    (
        Citation(
            key="mstdb_tp",
            title="Molten Salt Thermal Properties Database - Thermophysical (MSTDB-TP)",
            identifier="MSTDB-TP v2.1, Oak Ridge National Laboratory / University of South Carolina, mstdb.ornl.gov",
            kind="database",
            year=2023,
        ),
        Citation(
            key="sohal_2010_inl",
            title="Engineering Database of Liquid Salt Thermophysical and Thermochemical Properties",
            identifier="INL/EXT-10-18297 (Sohal, Ebner, Sabharwall, Sharpe), Idaho National Laboratory",
            kind="report",
            year=2010,
        ),
        Citation(
            key="romatoski_hu_2017",
            title="Fluoride salt coolant properties for nuclear reactor applications: A review",
            identifier="Romatoski and Hu, Annals of Nuclear Energy 109 (2017) 635",
            kind="journal",
            year=2017,
        ),
        Citation(
            key="serrano_lopez_2013",
            title="Molten salts database for energy applications",
            identifier="Serrano-Lopez, Fradera, Cuesta-Lopez, Chemical Engineering and Processing 52 (2013) 100",
            kind="journal",
            year=2013,
        ),
        Citation(
            key="butland_maddison_1973",
            title="The specific heat of graphite: an evaluation of measurements",
            identifier="Butland and Maddison, Journal of Nuclear Materials 49 (1973) 45",
            kind="journal",
            year=1973,
        ),
        Citation(
            key="doe_htgr_88111",
            title="Graphite Design Handbook",
            identifier="DOE-HTGR-88111, General Atomics for the US Department of Energy (H-451 grade property data)",
            kind="report",
            year=1988,
        ),
        Citation(
            key="haynes_hastelloy_n_h2052",
            title="HASTELLOY N alloy product datasheet",
            identifier="Haynes International publication H-2052 (UNS N10003)",
            kind="datasheet",
            year=2020,
        ),
        Citation(
            key="ornl_tm_5920",
            title="Status of Materials Development for Molten Salt Reactors",
            identifier="ORNL/TM-5920 (H. E. McCoy), Oak Ridge National Laboratory",
            kind="report",
            year=1978,
        ),
        Citation(
            key="ornl_4189",
            title="Molten-Salt Reactor Program Semiannual Progress Report (Hastelloy-N mechanical property data)",
            identifier="ORNL-4189, Oak Ridge National Laboratory",
            kind="report",
            year=1968,
        ),
        Citation(
            key="asme_bpvc_iii_5_hbb",
            title="ASME Boiler and Pressure Vessel Code, Section III Division 5, Subsection HB Subpart B (HBB), Class A elevated-temperature allowable stress",
            identifier="ASME BPVC-III-5, Table HBB-I-14.1",
            kind="standard",
            year=2023,
        ),
        Citation(
            key="asme_bpvc_iii_5_hha",
            title="ASME Boiler and Pressure Vessel Code, Section III Division 5, Subsection HH Subpart A, graphite core components",
            identifier="ASME BPVC-III-5, Subsection HHA",
            kind="standard",
            year=2023,
        ),
        Citation(
            key="asme_bpvc_ii_d",
            title="ASME Boiler and Pressure Vessel Code, Section II Part D, material physical property tables",
            identifier="ASME BPVC-II-D, Tables TCD and TE (thermal conductivity, elastic modulus)",
            kind="standard",
            year=2023,
        ),
        Citation(
            key="snead_2007_sic",
            title="Handbook of SiC properties for fuel performance modeling",
            identifier="Snead, Nozawa, Katoh, Byun, Kondo, Petti, Journal of Nuclear Materials 371 (2007) 329",
            kind="journal",
            year=2007,
        ),
        Citation(
            key="ans_5_1",
            title="Decay Heat Power in Light Water Reactors",
            identifier="ANSI/ANS-5.1, American Nuclear Society",
            kind="standard",
            year=2014,
        ),
        Citation(
            key="ornl_tm_2316",
            title="Physical Properties of Molten-Salt Reactor Fuel, Coolant, and Flush Salts",
            identifier="ORNL/TM-2316 (S. Cantor), Oak Ridge National Laboratory",
            kind="report",
            year=1968,
        ),
        Citation(
            key="ornl_tm_1647",
            title="Zero-Power Physics Experiments on the Molten-Salt Reactor Experiment",
            identifier="ORNL/TM-1647 (B. E. Prince et al.), Oak Ridge National Laboratory",
            kind="report",
            year=1968,
        ),
        # -- heat-transfer and friction correlations ---------------------------------------- #
        Citation(
            key="gnielinski_1976",
            title="New equations for heat and mass transfer in turbulent pipe and channel flow",
            identifier="Gnielinski, International Chemical Engineering 16 (1976) 359",
            kind="journal",
            year=1976,
        ),
        Citation(
            key="churchill_chu_1975",
            title="Correlating equations for laminar and turbulent free convection from a vertical plate",
            identifier="Churchill and Chu, International Journal of Heat and Mass Transfer 18 (1975) 1323",
            kind="journal",
            year=1975,
        ),
        Citation(
            key="haaland_1983",
            title="Simple and explicit formulas for the friction factor in turbulent pipe flow",
            identifier="Haaland, ASME Journal of Fluids Engineering 105 (1983) 89",
            kind="journal",
            year=1983,
        ),
        Citation(
            key="colebrook_1939",
            title="Turbulent flow in pipes, with particular reference to the transition between the smooth and rough pipe laws",
            identifier="Colebrook, Journal of the Institution of Civil Engineers 11 (1939) 133",
            kind="journal",
            year=1939,
        ),
        Citation(
            key="hausen_1943",
            title="Darstellung des Waermeuebergangs in Rohren durch verallgemeinerte Potenzbeziehungen",
            identifier="Hausen, VDI-Zeitschrift Beiheft Verfahrenstechnik 4 (1943) 91",
            kind="journal",
            year=1943,
        ),
        # -- reactor kinetics ---------------------------------------------------------------- #
        Citation(
            key="keepin_1965",
            title="Physics of Nuclear Kinetics (six-group delayed-neutron yields and decay constants)",
            identifier="G. R. Keepin, Addison-Wesley, Reading MA, Chapter 4, Tables 4-7 and 4-8",
            kind="report",
            year=1965,
        ),
        # -- hazard analysis and licensing framework ----------------------------------------- #
        Citation(
            key="iec_61882",
            title="Hazard and operability studies (HAZOP studies) - Application guide",
            identifier="IEC 61882:2016, International Electrotechnical Commission, Clause 5 and Annex B guideword tables",
            kind="standard",
            year=2016,
        ),
        Citation(
            key="nei_18_04",
            title=("Risk-Informed Performance-Based Technology Inclusive Guidance for Non-Light Water Reactor Licensing Basis Development"),
            identifier="NEI 18-04 Revision 1, Nuclear Energy Institute (endorsed by NRC RG 1.233)",
            kind="report",
            year=2019,
        ),
        Citation(
            key="nrc_rg_1_233",
            title="Guidance for a Technology-Inclusive, Risk-Informed, and Performance-Based Methodology "
            "to Inform the Licensing Basis and Content of Applications for Licenses, Certifications, "
            "and Approvals for Non-Light-Water Reactors",
            identifier="US NRC Regulatory Guide 1.233 Revision 0",
            kind="standard",
            year=2020,
        ),
        # -- geometry and diagram standards --------------------------------------------------- #
        Citation(
            key="iso_10303_242",
            title="Industrial automation systems and integration - Product data representation and exchange - "
            "Part 242: Managed model-based 3D engineering",
            identifier="ISO 10303-242 (STEP AP242)",
            kind="standard",
            year=2020,
        ),
        Citation(
            key="isa_5_1",
            title="Instrumentation Symbols and Identification",
            identifier="ANSI/ISA-5.1-2022, International Society of Automation",
            kind="standard",
            year=2022,
        ),
        # -- provenance gaps, stated as such ------------------------------------------------ #
        Citation(
            key="legacy_reduced_order",
            title="Reduced-order value inherited from this repository's pre-P1 engine code, with no traceable measurement",
            identifier=(
                "msr_em/step4_engine.py:146-170 (_salt_properties) and :264-320 (_structure_specs) "
                "as of commit dfe83e0. The originating source, if there was one, was not recorded."
            ),
            kind="internal",
            year=2026,
        ),
        Citation(
            key="derived_from_density_correlation",
            title="Volumetric thermal expansion derived analytically from the density correlation of the same salt",
            identifier=(
                "beta(T) = -(1/rho) drho/dT evaluated from the rho(T) fit cited for that salt, so that "
                "beta and rho cannot disagree. Not an independent measurement."
            ),
            kind="internal",
            year=2026,
        ),
    )
)


def citation(key: str) -> Citation:
    """Resolve a citation key, raising ``KeyError`` with the list of valid keys when unknown."""
    return CITATIONS[key]


def citation_keys() -> tuple[str, ...]:
    """Sorted tuple of every registered citation key."""
    return CITATIONS.keys_tuple()


def describe(key: str) -> str:
    """Human-readable one-line rendering of a citation, suitable for a ``source`` string."""
    return str(CITATIONS[key])
