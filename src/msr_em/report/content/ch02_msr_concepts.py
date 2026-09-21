"""Chapter 2. Molten Salt Reactor Concepts.

Literature review of MSR concepts and the experimental record, closing with a mapping from the reviewed
concept families onto the enumerated options of the ``msr_scope_v1`` design space.

The closing section's tables are generated from ``msr_scope_v1.catalogs`` and from the property registry
rather than typed, so a renamed catalog key or a retired salt breaks the report build instead of leaving
a table that quietly describes a design space that no longer exists.
"""

from __future__ import annotations

from msr_em import properties
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell
from msr_scope_v1.catalogs import SINGLE_SELECT_OPTION_MAPS
from msr_scope_v1.models import DesignVariantConfig, IsotopicBasisConfig

__all__ = ["chapter"]


# --------------------------------------------------------------------------- #
# Live-code table generators
# --------------------------------------------------------------------------- #


def _variant_axes() -> list[str]:
    """The scope fields that define a design variant, in the order the model declares them.

    Read from ``DesignVariantConfig.model_fields`` rather than listed, so an axis added to the schema
    appears in the report without an edit here. ``isotopic_basis`` is a nested model and is expanded
    into its own two fields. Fields with no enumerated catalog, i.e. ``target_power_mwth``, are skipped
    because this table is about what the design space enumerates.
    """
    axes: list[str] = []
    for name in DesignVariantConfig.model_fields:
        if name == "isotopic_basis":
            axes.extend(field for field in IsotopicBasisConfig.model_fields if field in SINGLE_SELECT_OPTION_MAPS)
        elif name in SINGLE_SELECT_OPTION_MAPS:
            axes.append(name)
    return axes


def _option_label(field: str, key: str) -> str:
    """The catalog label for one option, raising if the key does not exist.

    The raise is the point. Every option key quoted in this chapter passes through here, so renaming a
    key in ``msr_scope_v1.catalogs`` fails the report build rather than leaving a table that names an
    option the schema would reject.
    """
    try:
        catalog = SINGLE_SELECT_OPTION_MAPS[field]
    except KeyError:
        raise ValueError(f"{field!r} is not a single-select scope field; the catalogs define {sorted(SINGLE_SELECT_OPTION_MAPS)}") from None
    try:
        return catalog[key].label
    except KeyError:
        raise ValueError(f"{key!r} is not an option of scope field {field!r}; the catalog defines {sorted(catalog)}") from None


def _scope_axis_table() -> Table:
    """Every enumerated option of every design-variant axis, generated from the catalogs."""
    rows: list[list[Cell]] = []
    for field in _variant_axes():
        catalog = SINGLE_SELECT_OPTION_MAPS[field]
        options = "; ".join(f"`{key}`" for key in catalog)
        rows.append([Cell(f"`{field}`"), Cell(str(len(catalog)), align="center"), Cell(options)])
    return Table(
        caption=(
            "Enumerated options of each design-variant axis of the `scope_v1` schema, generated from "
            "`msr_scope_v1.catalogs`. The axes and their order are read from "
            "`DesignVariantConfig.model_fields`, and the nested `isotopic_basis` model is expanded into "
            "its two fields. `target_power_mwth` is a free float and has no catalog, so it does not "
            "appear. A concept that needs an option not in this table cannot be entered as a valid scope."
        ),
        header=[Cell("Scope field"), Cell("Options", align="center"), Cell("Enumerated option keys")],
        rows=rows,
        label="ch02_scope_axes",
        column_widths=[2100, 900, 6360],
    )


#: Concept family, the discriminating scope selections that express it, and how close the mapping is.
#:
#: The selections are (field, option key) pairs that are checked against the live catalogs by
#: :func:`_option_label`. Plant-level fields that do not discriminate between concept families, i.e.
#: ``intermediate_loop``, ``power_conversion``, and ``power_class``, are omitted from the rows and are
#: discussed in the prose instead.
_CONCEPT_MAP: tuple[tuple[str, tuple[tuple[str, str], ...], str], ...] = (
    (
        "Aircraft Reactor Experiment, circulating fluoride fuel in a solid non-graphite moderator",
        (
            ("fuel_form", "circulating_liquid_fuel"),
            ("salt_family", "fluoride"),
            ("salt_system", "custom"),
            ("lithium_basis", "not_applicable"),
            ("neutron_spectrum", "thermal"),
            ("moderator", "other"),
            ("primary_configuration", "loop"),
            ("drain_system", "active_drain"),
            ("online_processing", "none"),
        ),
        "Weak. The moderator is recorded as `other` and the fuel salt as `custom`, and neither selection "
        "changes any downstream model. The salt carried no lithium, so `not_applicable` is correct, but "
        "the rule set reports it as an error for a fluoride system.",
    ),
    (
        "MSRE-class graphite-moderated thermal fluoride test reactor",
        (
            ("fuel_form", "circulating_liquid_fuel"),
            ("salt_family", "fluoride"),
            ("salt_system", "flibe"),
            ("lithium_basis", "li7_enriched"),
            ("neutron_spectrum", "thermal"),
            ("moderator", "graphite_in_core"),
            ("primary_configuration", "loop"),
            ("drain_system", "freeze_plug_and_drain_tank"),
            ("online_processing", "none"),
        ),
        "Close. `flibe` is the carrier salt and not the four-component fuel salt, and the platform holds "
        "no property set for the fuel salt itself.",
    ),
    (
        "MSBR, single-fluid graphite-moderated thermal thorium breeder",
        (
            ("fuel_form", "circulating_liquid_fuel"),
            ("salt_family", "fluoride"),
            ("salt_system", "custom"),
            ("lithium_basis", "li7_enriched"),
            ("neutron_spectrum", "thermal"),
            ("moderator", "graphite_in_core"),
            ("primary_configuration", "loop"),
            ("drain_system", "freeze_plug_and_drain_tank"),
            ("online_processing", "continuous"),
        ),
        "Partial. The architecture maps cleanly. The thorium-bearing fuel salt has no catalog entry and "
        "no property set, and the breeding ratio cannot be computed.",
    ),
    (
        "Denatured molten salt reactor, converter with no fuel salt processing",
        (
            ("fuel_form", "circulating_liquid_fuel"),
            ("salt_family", "fluoride"),
            ("salt_system", "custom"),
            ("lithium_basis", "li7_enriched"),
            ("neutron_spectrum", "thermal"),
            ("moderator", "graphite_in_core"),
            ("primary_configuration", "loop"),
            ("drain_system", "freeze_plug_and_drain_tank"),
            ("online_processing", "none"),
        ),
        "Partial, on the same terms as the MSBR row. The distinguishing feature of the concept is its "
        "fuel cycle, and the fuel cycle is the part the platform does not model.",
    ),
    (
        "MSFR, fluoride fast-spectrum thorium concept",
        (
            ("fuel_form", "circulating_liquid_fuel"),
            ("salt_family", "fluoride"),
            ("salt_system", "custom"),
            ("lithium_basis", "li7_enriched"),
            ("neutron_spectrum", "fast"),
            ("moderator", "none"),
            ("primary_configuration", "loop"),
            ("drain_system", "passive_gravity_drain"),
            ("online_processing", "continuous"),
        ),
        "Partial. The spectrum, moderator, and drain selections are exact. The salt is `custom`, and the "
        "sixteen parallel external circuits of the reference layout have no representation.",
    ),
    (
        "Chloride fast-spectrum burner on a NaCl-based actinide salt",
        (
            ("fuel_form", "circulating_liquid_fuel"),
            ("salt_family", "chloride"),
            ("salt_system", "custom"),
            ("chlorine_basis", "cl37_enriched"),
            ("neutron_spectrum", "fast"),
            ("moderator", "none"),
            ("primary_configuration", "pool_integral"),
            ("drain_system", "passive_gravity_drain"),
            ("online_processing", "batch"),
        ),
        "Partial. Every architectural selection exists. `custom` resolves to the chloride family "
        "representative, whose property correlations carry an internal source and a wide band.",
    ),
    (
        "Fluoride-salt-cooled high-temperature reactor with solid coated-particle fuel",
        (
            ("fuel_form", "static_salt_fuel"),
            ("salt_family", "fluoride"),
            ("salt_system", "flibe"),
            ("lithium_basis", "li7_enriched"),
            ("neutron_spectrum", "thermal"),
            ("moderator", "graphite_in_core"),
            ("primary_configuration", "pool_integral"),
            ("drain_system", "none_applicable"),
            ("online_processing", "none"),
        ),
        "By analogy only. `static_salt_fuel` means a salt fuel that does not circulate, not a solid fuel "
        "in a salt coolant. The coolant properties and the graphite are right and the fuel is absent.",
    ),
)


def _concept_map_table() -> Table:
    """The reviewed concept families mapped onto scope selections, validated against the catalogs."""
    rows: list[list[Cell]] = []
    for concept, selections, fidelity in _CONCEPT_MAP:
        for field, key in selections:
            _option_label(field, key)
        text = "; ".join(f"`{field}` = `{key}`" for field, key in selections)
        rows.append([Cell(concept), Cell(text), Cell(fidelity)])
    return Table(
        caption=(
            "Concept families reviewed in this chapter and the `scope_v1` design-variant selections that "
            "express each one. Every option key in the second column is checked against "
            "`msr_scope_v1.catalogs` when this table is generated, so a key that the schema would reject "
            "fails the report build. The plant-level fields `intermediate_loop`, `power_conversion`, and "
            "`power_class` do not discriminate between these families and are omitted."
        ),
        header=[Cell("Concept family"), Cell("Design-variant selections"), Cell("Fidelity of the mapping")],
        rows=rows,
        label="ch02_concept_map",
        column_widths=[2300, 4000, 3060],
    )


def _salt_registry_table() -> Table:
    """The salts the platform holds, with the phase bounds and the provenance grade of each.

    Density is evaluated at the middle of each salt's own validity window, taken from
    ``tables.tabulation_temperatures``, so no cell in this table extrapolates a correlation. The
    evaluation temperature differs between rows for that reason and is reported in its own column.
    """
    rows: list[list[Cell]] = []
    for name in properties.salt_names():
        temperatures = tables.tabulation_temperatures(name)
        temperature = temperatures[len(temperatures) // 2]
        state = properties.salt(name, temperature)
        rows.append(
            [
                Cell(f"`{name}`"),
                Cell(state.label),
                Cell(f"{state.melting_point_k:.0f}", align="center"),
                Cell(f"{state.boiling_point_k:.0f}", align="center"),
                Cell(f"{temperature:.0f}", align="center"),
                Cell(f"{state.density.value:.0f}", align="center"),
                Cell(state.confidence.replace("_", " "), align="center"),
            ]
        )
    return Table(
        caption=(
            "Salts the platform's property registry holds, generated from `msr_em.properties`. The "
            "melting and boiling points bound the margin checks. Density is evaluated at the middle of "
            "each salt's own stated validity window, so no value here is extrapolated, and the "
            "evaluation temperature therefore differs between rows. A confidence reported as legacy "
            "unverified means the correlation was inherited from the repository's own earlier engine "
            "code and is not traceable to a measurement."
        ),
        header=[
            Cell("Catalog key"),
            Cell("Registry label"),
            Cell("Melt (K)", align="center"),
            Cell("Boil (K)", align="center"),
            Cell("Eval. T (K)", align="center"),
            Cell("Density (kg/m3)", align="center"),
            Cell("Provenance", align="center"),
        ],
        rows=rows,
        label="ch02_salt_registry",
        column_widths=[1250, 2300, 900, 900, 1000, 1350, 1660],
    )


def _materials_table() -> Table:
    """The two solids the registry holds, with the strength basis each allowable stress actually has.

    The allowable stress is the field most likely to be misread, so the ``method`` string is reported
    verbatim next to the value. Neither number is an ASME Section III Division 5 design allowable, and
    the only defensible way to say so in a report is to print what the registry says about itself.
    """
    rows: list[list[Cell]] = []
    for name in properties.solid_names():
        temperatures = tables.tabulation_temperatures(name, solid=True)
        temperature = temperatures[len(temperatures) // 2]
        state = properties.solid(name, temperature)
        allowable = state.allowable_stress
        low, high = allowable.T_range_k or (float("nan"), float("nan"))
        rows.append(
            [
                Cell(f"`{name}`"),
                Cell(state.label),
                Cell(f"{temperature:.0f}", align="center"),
                Cell(f"{allowable.value / 1.0e6:.0f}", align="center"),
                Cell(f"{low:.0f} to {high:.0f}", align="center"),
                Cell(allowable.method.replace("_", " ")),
            ]
        )
    return Table(
        caption=(
            "Structural and moderator solids in the property registry, with the stated basis of the "
            "allowable stress each one carries, generated from `msr_em.properties`. Neither value is an "
            "ASME Section III Division 5 design allowable [@Asm231] [@Asm232]. The basis column is the "
            "registry's own `method` field, reproduced without editing, because a scoping strength "
            "presented as a code allowable is the specific error this registry exists to prevent."
        ),
        header=[
            Cell("Catalog key"),
            Cell("Registry label"),
            Cell("Eval. T (K)", align="center"),
            Cell("Allowable (MPa)", align="center"),
            Cell("Valid range (K)", align="center"),
            Cell("Stated basis of the value"),
        ],
        rows=rows,
        label="ch02_materials",
        column_widths=[1250, 2100, 950, 1250, 1250, 2560],
    )


def _axis_table() -> Table:
    """The classification axes of the MSR concept space. Authored, not generated: this is literature."""
    rows = [
        (
            "Fuel form",
            "Fuel dissolved in the salt, so the salt circulates as fuel and coolant",
            "Precursors leave the core. Composition evolves in the loop. Fission products enter the "
            "coolant, the cover gas, and the piping. Draining the core is a shutdown mechanism.",
        ),
        (
            "Fuel form",
            "Solid fuel, salt as coolant only",
            "Precursors stay in the fuel. The coolant composition is fixed. Fuel handling is a "
            "mechanical operation. The core cannot be drained to shut down.",
        ),
        (
            "Neutron spectrum",
            "Thermal, with a solid moderator in the core",
            "A moderator lifetime and a moderator temperature feedback appear. Xenon is a strong "
            "poison. Fissile inventory is small. Salt volume fraction in the core is set by the "
            "moderator lattice.",
        ),
        (
            "Neutron spectrum",
            "Fast, with no moderator",
            "No moderator lifetime. Xenon worth is small. Fissile inventory is large. Feedback comes "
            "mainly from salt density and from expansion out of the core.",
        ),
        (
            "Salt chemistry",
            "Fluoride",
            "Lithium-7 enrichment is needed to control tritium and absorption. Beryllium brings a "
            "toxicity control problem. Actinide trifluoride solubility is limited. Property data is "
            "the best of any salt family.",
        ),
        (
            "Salt chemistry",
            "Chloride",
            "Chlorine-37 enrichment is needed for neutron economy and to suppress activation. Actinide "
            "chloride solubility is high. The spectrum is harder. Property data is sparse.",
        ),
        (
            "Online processing",
            "None, batch, or continuous",
            "Sets whether the fuel salt composition is a boundary condition or a state variable, and "
            "whether a separations plant is inside the reactor's licensing boundary.",
        ),
        (
            "Primary configuration",
            "Loop, pool or integral, or hybrid",
            "Sets the out-of-core salt volume, and therefore the loop transit time, the precursor loss, "
            "and the total fissile inventory outside the core.",
        ),
    ]
    return Table(
        caption=(
            "Classification axes of the molten salt reactor concept space, the options on each axis, and "
            "what each option fixes for the rest of the design. The axes are not independent. A choice "
            "on one narrows the defensible choices on the others, which is the reason the design space "
            "of section 2.8 is validated by rules rather than by free selection."
        ),
        header=[Cell("Axis"), Cell("Option"), Cell("What the option constrains")],
        rows=[[Cell(axis), Cell(option), Cell(implication)] for axis, option, implication in rows],
        label="ch02_axes",
        column_widths=[1500, 2700, 5160],
    )


def _msre_table() -> Table:
    """What the MSRE demonstrated and what it left untested. Authored from the cited reports."""
    rows = [
        (
            "Criticality and control of a circulating fuel",
            "Demonstrated",
            "Zero-power physics experiments measured control element worth, the uranium concentration "
            "coefficient, and the temperature coefficient of reactivity [@Pri68].",
        ),
        (
            "Loss of delayed neutrons to circulation",
            "Demonstrated",
            "Measured directly by starting and stopping the fuel pump at low power [@Pri68]. This "
            "remains the only integral measurement of the effect.",
        ),
        (
            "Fuel salt property basis",
            "Demonstrated",
            "Density, heat capacity, viscosity, and thermal conductivity were measured for the fuel, "
            "coolant, and flush salts [@Can68].",
        ),
        (
            "Fuel salt preparation and purification at scale",
            "Demonstrated",
            "Hydrogen and hydrogen fluoride sparging removed oxide and moisture, and the handling route "
            "was established for a hygroscopic multi-component fluoride [@Sha711].",
        ),
        (
            "Fission product partitioning between salt, gas, graphite, and metal",
            "Demonstrated",
            "Measured across the operating campaign and after shutdown [@Com75]. The noble metals were "
            "characterized separately [@Ked72].",
        ),
        (
            "Continuous xenon removal from a liquid fuel",
            "Demonstrated",
            "Stripping by mass transfer to circulating helium was measured, and the observed poisoning "
            "was below the prediction for a salt with no gas phase [@Pee68].",
        ),
        (
            "Operation on uranium-233",
            "Demonstrated",
            "The reactor was refuelled with uranium-233 in its final campaign, the only reactor to have "
            "operated on that fissile material [@Orn68].",
        ),
        (
            "Drain and refill of the primary circuit",
            "Demonstrated",
            "Performed repeatedly through the operating life without loss of the circuit [@Orn68].",
        ),
        (
            "Containment alloy compatibility over a plant lifetime",
            "Not demonstrated",
            "Surveillance specimens showed intergranular cracking attributed to tellurium, and "
            "irradiation embrittlement was identified. Modified alloys were proposed and not "
            "qualified [@McC78].",
        ),
        (
            "Graphite lifetime under a power reactor fluence",
            "Not demonstrated",
            "The power density and the operating life gave a fast fluence far below the level at which "
            "dimensional change limits graphite life [@Gen88].",
        ),
        (
            "Breeding, and the thorium cycle",
            "Not demonstrated",
            "No thorium was carried in the fuel salt. The concept was a test reactor, not a breeder.",
        ),
        (
            "Online chemical processing of the fuel salt",
            "Not demonstrated",
            "Off-gas removal ran continuously. Fluorination and rare earth removal were not coupled to "
            "the operating reactor.",
        ),
        (
            "Power conversion",
            "Not demonstrated",
            "Heat was rejected from the secondary salt to the atmosphere through an air-cooled "
            "radiator. No turbine cycle was coupled to the plant.",
        ),
        (
            "Tritium management",
            "Not demonstrated",
            "Tritium was produced and detected, but a plant-scale confinement and recovery strategy was "
            "not part of the experiment.",
        ),
    ]
    return Table(
        caption=(
            "What the Molten Salt Reactor Experiment demonstrated and what it left untested. The "
            "distinction matters because the same set of measurements is cited as validation for models "
            "whose intended application lies well outside the conditions the reactor covered."
        ),
        header=[Cell("Capability or phenomenon"), Cell("Status", align="center"), Cell("Evidence")],
        rows=[[Cell(item), Cell(status, align="center"), Cell(evidence)] for item, status, evidence in rows],
        label="ch02_msre_evidence",
        column_widths=[2500, 1400, 5460],
    )


def _gap_table() -> Table:
    """Concepts and features the design space cannot express, with the reason in each case."""
    rows = [
        (
            "Two-fluid core with separate fuel and blanket salts",
            "`DesignVariantConfig` holds one `salt_family` and one `salt_system`. There is no field for "
            "a second salt, and no field for a blanket region.",
            "A two-fluid MSBR can only be entered as two unrelated scopes, and nothing links them or "
            "checks that they are consistent.",
        ),
        (
            "Solid fuel cooled by a flowing salt",
            "`FUEL_FORMS` enumerates `circulating_liquid_fuel` and `static_salt_fuel`. Neither states "
            "that the fuel is solid and the salt is a coolant.",
            "An FHR is entered as `static_salt_fuel`, which `rules.py` treats as a salt fuel that does "
            "not circulate. The coolant and the graphite are modelled. The fuel is not.",
        ),
        (
            "Actinide-bearing or thorium-bearing fuel salt",
            "`SALT_SYSTEMS` enumerates carrier salts only. There is no lithium fluoride and thorium "
            "fluoride entry, and no sodium chloride and actinide chloride entry.",
            "Such a salt is entered as `custom`, which `properties.salt_for_family` resolves to `flibe` "
            "for the fluoride family and to `nacl_mgcl2` for the chloride family.",
        ),
        (
            "Pebble-bed or prismatic solid fuel handling",
            "`ONLINE_OPERATIONS` has `online_refueling`, which records the intent. No geometry field and "
            "no physics module describes a pebble bed or a fuel block.",
            "The selection is stored in the scope and no downstream model reads it.",
        ),
        (
            "A moderator that is not graphite",
            "`MODERATORS` has `other`, so the choice can be recorded. The property registry holds "
            "`graphite` and `hastelloy_n` and nothing else.",
            "The Aircraft Reactor Experiment's beryllium oxide moderator has no property set. The "
            "in-core structure node is built from graphite properties regardless.",
        ),
        (
            "A structural alloy other than Hastelloy N",
            "The schema has no structural material field at all. `PlantBasisConfig.materials_basis_status` "
            "records how mature the materials basis is, not which alloy it names.",
            "`step4_engine` resolves the vessel, the heat exchanger metal, and the drain tank shell to "
            "`hastelloy_n`. A chloride concept that would use a different alloy cannot say so.",
        ),
        (
            "Breeding performance and composition evolution",
            "`PHYSICS_MODULES` has `depletion_composition` and `METRIC_CATALOG` has `conversion_ratio` "
            "and `burnup`. No engine in the platform implements any of the three.",
            "A breeder can be scoped. Its breeding ratio cannot be computed. Chapter 12 records the "
            "capability as absent rather than as unverified.",
        ),
        (
            "A test reactor with no power conversion",
            "`POWER_CONVERSION_OPTIONS` offers `rankine`, `brayton`, `process_heat`, `hybrid`, and "
            "`not_yet_defined`. Heat rejection to the atmosphere is not an option.",
            "The MSRE arrangement is entered as `not_yet_defined`, which understates what is known about "
            "the plant rather than describing it.",
        ),
        (
            "An epithermal concept",
            "`NEUTRON_SPECTRA` includes `epithermal`, but `rules.py` branches on `thermal` and on "
            "`fast`, and `variant_profile.py` branches on `thermal` against everything else.",
            "Selecting `epithermal` passes the rule set without comment and is then treated as fast "
            "downstream, which disables moderator feedback tracking in the activation matrix.",
        ),
        (
            "Subcritical, accelerator-driven, and fusion blanket salt systems",
            "The schema assumes a critical fission reactor with a thermal power level and a reactivity "
            "balance. There is no external source term.",
            "Out of scope. No field records an external neutron source, and the kinetics model of "
            "chapter 7 has no source term.",
        ),
    ]
    return Table(
        caption=(
            "Concepts and design features the `scope_v1` design space cannot express, the schema reason "
            "in each case, and the consequence for a user who tries. The list is stated here rather than "
            "left implicit because a schema that accepts a selection is normally read as a schema that "
            "models it."
        ),
        header=[Cell("Concept or feature"), Cell("Why the schema cannot express it"), Cell("Consequence")],
        rows=[[Cell(item), Cell(reason), Cell(effect)] for item, reason, effect in rows],
        label="ch02_gaps",
        column_widths=[2100, 3700, 3560],
    )


def chapter() -> Chapter:
    out = Chapter("MOLTEN SALT REACTOR CONCEPTS")
    _overview(out)
    _classification(out)
    _experimental_record(out)
    _design_studies(out)
    _fast_spectrum(out)
    _salt_cooled(out)
    _materials_and_chemistry(out)
    _safeguards_and_licensing(out)
    _design_space(out)
    return out


# --------------------------------------------------------------------------- #
# Prose sections
# --------------------------------------------------------------------------- #


def _overview(out: Chapter) -> None:
    out.add(
        Paragraph(
            "The term molten salt reactor (MSR) covers a family of concepts that share a working fluid "
            "and very little else. A graphite-moderated thermal reactor whose fuel is dissolved in a "
            "lithium and beryllium fluoride carrier and a chloride fast reactor whose salt carries "
            "plutonium trichloride are both MSRs. They do not share a neutron spectrum, a reactivity "
            "control strategy, a structural alloy, a fuel cycle, a set of dominant accident phenomena, "
            "or a set of open research questions. A reactor that uses a fluoride salt only as a coolant, "
            "with solid coated-particle fuel, is usually counted in the same family and shares almost "
            "none of the physics that makes a liquid fuel difficult."
        ),
        Paragraph(
            "This chapter reviews that concept space and the experimental record it rests on. It is a "
            "literature review and it describes the platform only in its closing section. Section 2.1 "
            "sets out the classification axes and what each choice on each axis fixes for the rest of "
            "the design. Section 2.2 covers the two reactors that have operated. Section 2.3 covers the "
            "design studies that followed the experimental program, and section 2.4 the fast spectrum "
            "concepts that followed those. Section 2.5 covers the salt-cooled solid fuel variant. "
            "Sections 2.6 and 2.7 cover the materials, chemistry, safeguards, and licensing constraints "
            "that apply to every concept in the family. Section 2.8 states which of the reviewed "
            "concepts the platform's design space can express and which it cannot."
        ),
        Paragraph(
            "One point governs the whole review. The experimental basis for a circulating fuel reactor "
            "is two reactors, both built in the 1950s and 1960s, neither of which produced electricity, "
            "and only one of which operated long enough to produce a body of measurements. Every model "
            "of a phenomenon that distinguishes an MSR from a solid fuel reactor is validated, if it is "
            "validated at all, against that one body of data. The design studies and the modern concepts "
            "reviewed here are extrapolations from it. Stating the size of the extrapolation is part of "
            "stating the concept."
        ),
    )


def _classification(out: Chapter) -> None:
    out.add(
        Heading(2, "Classification of molten salt reactor concepts"),
        Paragraph(
            "Three choices separate the concepts in this family from one another. The first is the fuel "
            "form: whether the fuel is dissolved in the salt or held in a solid form that the salt "
            "cools. The second is the neutron spectrum, which in practice is the choice of whether to "
            "put a moderator in the core. The third is the salt chemistry, which in practice is the "
            "choice between a fluoride and a chloride. Table {tab:ch02_axes} lists these axes with two "
            "secondary ones and states what each option fixes."
        ),
        _axis_table(),
        Paragraph(
            "The three primary axes are not independent, and they do not partition the space evenly. A "
            "solid fuel form is compatible with a thermal spectrum and a fluoride coolant and with very "
            "little else that has been seriously studied. A chloride salt is chosen almost exclusively "
            "for fast spectrum concepts, because its advantage is actinide solubility and its "
            "disadvantage is neutron economy in a thermal spectrum. Figure {fig:ch02_taxonomy} shows the "
            "branches that have attracted design work and the concepts that sit at each leaf."
        ),
        Figure(
            caption=(
                "The molten salt reactor concept space as a tree. The first split is fuel form, the "
                "second is neutron spectrum, the third is salt chemistry. Branches with no named concept "
                "at the leaf are combinations that have not attracted sustained design work."
            ),
            label="ch02_taxonomy",
            placeholder="Tree diagram: root 'salt-bearing reactor' splits into 'fuel dissolved in salt' "
            "and 'solid fuel, salt coolant'. The dissolved branch splits into thermal with graphite "
            "(ARE, MSRE, MSBR, DMSR) and fast with no moderator, which splits into fluoride (MSFR) and "
            "chloride (MCFR-class burners). The solid fuel branch leads to the FHR, which splits into "
            "pebble bed and prismatic block variants",
        ),
    )

    out.add(
        Heading(3, "Fuel form"),
        Paragraph(
            "Dissolving the fuel in the salt is the choice that generates every phenomenon peculiar to "
            "the concept. Four consequences follow immediately and none of them can be designed away."
        ),
        Paragraph(
            "Delayed neutron precursors are born in a moving medium. A precursor created in the core is "
            "carried out of it by the flow, and if it decays in the piping or in the heat exchanger its "
            "neutron is born where it has little or no importance. The effective delayed neutron "
            "fraction is therefore smaller than the static value, and the reduction depends on the loop "
            "transit time and on the precursor half-lives rather than on the fuel alone. Two plants with "
            "the same fuel salt and different loop volumes have different kinetics. The dynamic "
            "consequences were worked out in detail for the concept as a whole [@Kre08], and chapter 7 "
            "returns to the model the platform uses."
        ),
        Paragraph(
            "The fuel composition evolves in a volume that includes the piping, the pump bowl, and the "
            "heat exchanger. Fissile material can be added and fission products can be removed while the "
            "reactor operates. This is the source of the concept's fuel cycle flexibility and of its "
            "safeguards difficulty. It also means that the salt's thermophysical properties are "
            "functions of a composition that the burnup changes, so the property correlation that the "
            "thermal hydraulic model uses is only valid for a composition that the depletion calculation "
            "has to supply. Coupling the two is an active research problem [@Wal235] [@Wal234]."
        ),
        Paragraph(
            "Fission products are released into the coolant at the instant they are created. There is no "
            "cladding and no fuel matrix to retain them. The noble gases leave the salt into the cover "
            "gas. The noble and semi-noble metals leave the salt onto metal and graphite surfaces and "
            "into the gas phase. The salt-seeking species, which include the rare earths, stay dissolved. "
            "The consequence is that the primary circuit, the off-gas system, and the drain tanks all "
            "hold part of the radionuclide inventory during normal operation, and the boundary that "
            "retains the source term is not a single physical surface."
        ),
        Paragraph(
            "Finally, the core can be emptied. Draining the fuel salt into a tank whose geometry is "
            "subcritical is a shutdown mechanism that does not depend on a control element, and it is "
            "the reason the concept is described as having a passive shutdown path. The drain tank then "
            "has to remove decay heat from the full fissile inventory in a geometry that was not "
            "designed for power operation, which converts a reactivity problem into a heat removal "
            "problem. Every option in the platform's `drain_system` catalog exists because of this."
        ),
        Paragraph(
            "The alternative fuel form is solid fuel cooled by a salt. None of the four consequences "
            "above applies. The precursors stay where they are born, the coolant composition is fixed, "
            "the fission products stay in the fuel particle unless it fails, and there is no inventory "
            "to drain. Section 2.5 treats this variant on its own, because its modeling problem is "
            "different enough that treating it as a special case of a liquid fuel concept is misleading."
        ),
    )

    out.add(
        Heading(3, "Neutron spectrum and the moderator"),
        Paragraph(
            "A fuel salt is a poor moderator. The carrier anion and the alkali cations scatter neutrons, "
            "but the moderating ratio of a fluoride carrier is far below that of water or graphite, and a "
            "chloride carrier is worse. A thermal spectrum therefore requires a solid moderator in the "
            "core. In every concept that has been built or studied in depth, that moderator is graphite, "
            "with the single exception of the Aircraft Reactor Experiment, which used beryllium oxide."
        ),
        Paragraph(
            "Putting graphite in the core buys a small fissile inventory and a large negative temperature "
            "coefficient contribution from the salt. It costs a component with a finite life. Graphite "
            "under fast neutron irradiation first densifies and then swells, and the turnaround leads to "
            "dimensional change and eventually to cracking. The design consequence is a replacement "
            "interval, which means a core that can be disassembled, a waste stream of irradiated "
            "graphite, and an outage schedule. The irradiation behavior and the design methodology are "
            "documented in the graphite design handbook produced for the gas reactor program [@Gen88]."
        ),
        Paragraph(
            "Graphite in the core also adds a second thermal mass with its own time constant. The salt "
            "responds to a power change in seconds. The graphite responds in tens of seconds to minutes, "
            "because its heat capacity per unit volume is large and its coupling to the salt is through a "
            "finite surface area. A thermal spectrum MSR therefore has two temperature feedbacks acting "
            "on different time scales, one prompt and one delayed, and the sign and size of the graphite "
            "contribution depends on the lattice. The specific heat of graphite is strongly temperature "
            "dependent, and the evaluation of the measurement set used for it here is that of Butland and "
            "Maddison [@But73]."
        ),
        Paragraph(
            "Removing the moderator gives a fast spectrum. The fissile inventory rises by roughly an "
            "order of magnitude, because a fast fission cross section is small. Xenon-135 stops being a "
            "significant poison, which removes one reason for an off-gas system and leaves the others. "
            "The temperature coefficient comes almost entirely from the salt: from Doppler broadening in "
            "the actinides, from the density decrease with temperature, and from the expansion of salt "
            "out of the core into an expansion volume. There is no component with an irradiation "
            "lifetime inside the core, which is the fast concept's principal argument. The reflector and "
            "the vessel wall still take the fluence."
        ),
        Paragraph(
            "The platform's `neutron_spectrum` catalog also offers an epithermal option. No concept "
            "reviewed in this chapter is designed as epithermal, and section 2.8 records that the "
            "downstream code treats an epithermal selection as fast."
        ),
    )

    out.add(
        Heading(3, "Salt chemistry"),
        Paragraph(
            "The choice between a fluoride and a chloride carrier follows from the spectrum, and it "
            "propagates into almost everything else. Fluorides have the better property database, the "
            "better corrosion record, and the longer operating history. The MSRE fuel salt, the MSRE "
            "coolant salt, the MSBR fuel salt, the MSFR fuel salt, and every FHR coolant proposal are "
            "fluorides."
        ),
        Paragraph(
            "A fluoride carrier brings two specific constraints. The first is lithium. Lithium fluoride "
            "is the usual major component, and natural lithium contains about 7.5 % lithium-6, which has "
            "a large thermal absorption cross section and which produces tritium on absorbing a neutron. "
            "A thermal spectrum fluoride concept therefore requires lithium enriched in lithium-7, "
            "typically to better than 99.99 %, both for neutron economy and to hold the tritium source "
            "term down. The enrichment is an industrial supply problem and a cost driver, and the "
            "platform records the choice in the `lithium_basis` field. The second constraint is the "
            "limited solubility of trivalent actinide fluorides, which caps how much plutonium or "
            "trivalent minor actinide a fluoride salt can carry."
        ),
        Paragraph(
            "A chloride carrier reverses both. Actinide chlorides are far more soluble, which is why "
            "chlorides are the choice for concepts whose mission is to burn plutonium and minor "
            "actinides. Chlorine is heavier than fluorine and a weaker moderator, so the spectrum is "
            "harder for the same geometry. The costs are activation, which section 2.4 treats with the "
            "reactions involved, and a much thinner property and corrosion database. The platform holds "
            "two chloride salts, `kcl_zrcl4` and `nacl_mgcl2`, and section 2.6 states plainly what their "
            "correlations are and are not based on."
        ),
        Paragraph(
            "The platform's `salt_family` catalog has a third option, `custom`, which exists because the "
            "enumerated `salt_system` list holds carrier salts rather than fuel salts. No entry in it "
            "carries an actinide or thorium. That limitation is carried forward into section 2.8."
        ),
    )

    out.add(
        Heading(3, "Secondary axes"),
        Paragraph(
            "Two further choices change the analysis rather than the physics. The degree of online "
            "processing, which the platform enumerates as `none`, `batch`, and `continuous`, sets whether "
            "composition is a drifting boundary condition or a controlled state variable, and whether a "
            "separations plant sits inside the reactor's licensing boundary. The primary circuit "
            "configuration sets the out-of-core salt volume, so for a circulating fuel it is a kinetics "
            "choice and not only a layout choice. That is why it sits in the design variant part of the "
            "platform's schema rather than in the plant basis."
        ),
    )


def _experimental_record(out: Chapter) -> None:
    out.add(
        Heading(2, "The experimental record"),
        Paragraph(
            "Two reactors with a circulating molten salt fuel have operated. Both were built at Oak Ridge "
            "National Laboratory (ORNL). Neither generated electricity. Together they are the entire "
            "integral experimental basis for the concept, and the measurements made on the second of them "
            "are the validation data for essentially every model of a liquid fuel phenomenon in use today."
        ),
    )

    out.add(
        Heading(3, "The Aircraft Reactor Experiment"),
        Paragraph(
            "The Aircraft Reactor Experiment (ARE) operated in 1954. It was built for the aircraft nuclear "
            "propulsion program, which wanted a high outlet temperature and a low mass, and the molten "
            "salt fuel was chosen because it met both without requiring a pressure vessel. The fuel salt "
            "was a sodium fluoride, zirconium fluoride, and uranium fluoride mixture. The moderator was "
            "beryllium oxide, not graphite. The circuit was built from Inconel. The reactor reached a "
            "power of about 2.5 MW thermal and operated for a matter of days, not months."
        ),
        Paragraph(
            "Two results from the ARE matter for what came later. The first is simply that a circulating "
            "molten fluoride fuel could be made critical, controlled, and held at a high outlet "
            "temperature in a metallic circuit. The second is that the reactor's negative temperature "
            "coefficient was large enough for it to follow a change in heat removal without control "
            "element motion. Raising the heat extraction lowered the salt temperature, which raised "
            "reactivity, which raised power until the temperature recovered. This self-regulating "
            "behavior is still quoted as a defining characteristic of the concept, and it was first "
            "observed here."
        ),
        Paragraph(
            "The ARE produced no significant body of chemistry or materials data. It was too short, and "
            "the Inconel circuit was not intended to last. Its value is as an existence proof."
        ),
    )

    out.add(
        Heading(3, "The Molten Salt Reactor Experiment"),
        Paragraph(
            "The Molten Salt Reactor Experiment (MSRE) operated from 1965 to 1969 at a design power of "
            "8 MW thermal. The fuel salt was a four-component fluoride mixture of lithium fluoride, "
            "beryllium fluoride, zirconium fluoride, and uranium tetrafluoride, nominally about 65 mol% "
            "lithium fluoride, 29 mol% beryllium fluoride, 5 mol% zirconium fluoride, and 1 mol% uranium "
            "tetrafluoride, with the lithium enriched in lithium-7 [@Can68] [@Sha711]. The zirconium "
            "fluoride was present to keep any oxide that entered the salt precipitating as zirconium "
            "oxide rather than as uranium oxide. The moderator was a lattice of unclad graphite bars in "
            "the core. The vessel, the piping, the pump, and the heat exchanger were built from "
            "Hastelloy N, then designated INOR-8, a nickel alloy developed for this service [@Hay20]."
        ),
        Paragraph(
            "The plant had a secondary salt circuit. Heat from the fuel salt passed through a primary heat "
            "exchanger into a lithium fluoride and beryllium fluoride coolant salt, which rejected it to "
            "the atmosphere through an air-cooled radiator. There was no turbine and no power conversion "
            "system. A separate flush salt, also lithium fluoride and beryllium fluoride, was used to "
            "wash the circuit before and after fuel salt operations. The properties of all three salts "
            "were measured and reported together [@Can68]. Figure {fig:ch02_msre_flowsheet} shows the "
            "arrangement."
        ),
        Figure(
            caption=(
                "Arrangement of the Molten Salt Reactor Experiment. The fuel salt circuit, the coolant "
                "salt circuit, the air-cooled radiator that served as the heat sink, the off-gas system, "
                "the freeze valve, and the fuel and flush salt drain tanks. There is no power conversion "
                "system in the plant."
            ),
            label="ch02_msre_flowsheet",
            placeholder="Flowsheet: reactor vessel with graphite core, fuel pump with pump bowl and gas "
            "space, primary heat exchanger, freeze valve to fuel drain tanks, off-gas line from the pump "
            "bowl through charcoal beds to the stack, coolant salt loop with its own pump to an "
            "air-cooled radiator, and the flush salt tank",
        ),
        Paragraph(
            "The salt operated between roughly 900 K and 930 K, with a small core temperature rise "
            "because the circulation rate was high relative to the power. The system ran near "
            "atmospheric pressure. A cover gas of helium held the salt free surfaces in the pump bowl "
            "and in the drain tanks. A frozen plug of salt in a cooled section of pipe, the freeze valve, "
            "separated the circuit from the drain tanks, and melting it drained the core by gravity."
        ),
        Paragraph(
            "The reactor was fuelled three ways in succession. It started on uranium-235. Plutonium "
            "trifluoride was added as makeup during that campaign, which demonstrated that plutonium can "
            "be fed to a fluoride fuel salt. In its final campaign the uranium was stripped from the salt "
            "by fluorination and replaced with uranium-233, making the MSRE the only reactor to have "
            "operated on that fissile material [@Orn68]. The fuel cycle flexibility that the concept is "
            "argued for was therefore demonstrated in the one plant that existed."
        ),
    )

    out.add(
        Heading(3, "What the MSRE measured"),
        Paragraph(
            "The measurements fall into five groups, and each group is still the primary data for the "
            "phenomenon it covers."
        ),
        Paragraph(
            "The first is the zero-power physics program [@Pri68]. Before power operation the reactor was "
            "characterized at essentially zero power: control element worth, the reactivity worth of "
            "uranium concentration, the isothermal temperature coefficient, and the reactivity effect of "
            "starting and stopping the fuel pump. That last measurement is the important one. Starting "
            "the pump moves the salt, which carries precursors out of the core, which reduces the "
            "effective delayed neutron fraction, which appears as a loss of reactivity that the operator "
            "must compensate. Measuring it by pump start and stop separates the circulation effect from "
            "everything else. It is the only direct integral measurement of precursor loss in existence, "
            "and it is the benchmark every flowing-fuel kinetics model is checked against."
        ),
        Paragraph(
            "The second is the salt property program [@Can68]. Density, heat capacity, viscosity, and "
            "thermal conductivity were measured for the fuel, coolant, and flush salts. The density and "
            "viscosity data are good. The heat capacity and the thermal conductivity are much weaker, and "
            "the thermal conductivity of a molten fluoride remains the property with the largest relative "
            "uncertainty in any MSR thermal hydraulic calculation. Section 2.6 returns to this, and the "
            "platform's treatment of the scatter is described in chapter 4."
        ),
        Paragraph(
            "The third is the fission product behavior campaign [@Com75]. Fission products were tracked "
            "into four destinations: dissolved in the salt, in the cover gas and off-gas, deposited on "
            "graphite, and deposited on metal surfaces. The salt-seeking species, the rare earths and the "
            "alkalis and zirconium, stayed dissolved and are predictable from thermodynamics. The noble "
            "gases left the salt as expected. The species that did not behave as expected were the noble "
            "and semi-noble metals."
        ),
        Paragraph(
            "The fourth is the noble metal migration study [@Ked72]. Molybdenum, ruthenium, technetium, "
            "niobium, and tellurium are not stable as dissolved fluorides in a salt held at the redox "
            "potential the MSRE used. They plate onto metal surfaces, they deposit on graphite, and they "
            "partition into the gas phase, and the split between those three depends on the surface areas "
            "and the gas flow rather than on a single equilibrium constant. Three consequences follow. "
            "Decay heat is deposited on surfaces rather than in the salt. The source term available for "
            "release is not the salt inventory. A salt sample does not report the inventory of these "
            "species. The modeling problem this creates is still open [@Wal212] [@Wal235]."
        ),
        Paragraph(
            "The fifth is xenon stripping [@Pee68]. Xenon-135 is the dominant poison in a thermal "
            "spectrum, and in a liquid fuel it can be removed continuously by mass transfer into a "
            "sparged gas. The MSRE sparged helium into the pump bowl and measured the result. The "
            "observed xenon poisoning was below what a calculation for a single-phase salt predicted. Two "
            "mechanisms were identified: transfer into circulating helium bubbles entrained by the pump, "
            "and absorption of xenon into the pores of the unclad graphite. The practical consequence is "
            "that the xenon inventory in a liquid fuel is set by a competition between generation, decay, "
            "neutron capture, stripping into the gas, and diffusion into the moderator, and that the "
            "stripping term depends on quantities a designer controls only indirectly. Treating these "
            "paths together is still the subject of active work [@WuC24]."
        ),
    )

    out.add(
        Heading(3, "Salt preparation, handling, and chemistry control"),
        Paragraph(
            "The MSRE also established that the salt is a manufactured product with a specification, not "
            "a commodity. The preparation and handling route is documented in its own report [@Sha711]. "
            "The component fluorides are hygroscopic. Water and oxide entering the salt attack the "
            "containment alloy and can precipitate uranium oxide. The purification route was sparging "
            "with hydrogen fluoride to convert oxide to fluoride and with hydrogen to reduce the "
            "resulting corrosion products, followed by filtration and transfer under an inert cover gas "
            "into a heated and sealed system."
        ),
        Paragraph(
            "Nothing about that route is optional, and none of it is cheap. It sets requirements on every "
            "part of the plant that the salt touches: heated and traced piping, leak-tight transfer under "
            "cover gas, a sampling system that does not admit air, and a means of adding a reducing agent "
            "to hold the redox potential. The chemistry control problem that section 2.6 describes begins "
            "here, with the preparation, and not at the reactor."
        ),
    )

    out.add(
        Heading(3, "What the MSRE did not demonstrate"),
        Paragraph(
            "The MSRE is cited so often as the validation basis for MSR modeling that it is worth being "
            "explicit about the boundary of what it covered. Table {tab:ch02_msre_evidence} separates the "
            "demonstrated capabilities from the untested ones."
        ),
        _msre_table(),
        Paragraph(
            "Four of the untested items are the ones that later design studies had to confront. The "
            "reactor carried no thorium, so it demonstrated nothing about breeding. It had no online "
            "chemical processing coupled to operation, so the separations flowsheets that the breeder "
            "concepts depend on are unproven at the reactor. Its power density and its four-year life "
            "gave a graphite fluence far below the level at which irradiation-driven dimensional change "
            "limits component life, so the graphite replacement problem was never exercised [@Gen88]. And "
            "it produced no electricity, so the coupling between a salt loop and a power cycle, with its "
            "associated salt and water interaction hazard, was not demonstrated."
        ),
        Paragraph(
            "The materials result is the one that closed the program's optimism. Surveillance specimens "
            "removed from the core showed shallow intergranular cracking on the salt-facing surfaces, "
            "attributed to tellurium, a fission product. Separately, irradiation was found to embrittle "
            "the alloy through helium generated from its boron content. Modified compositions with small "
            "niobium or titanium additions were developed to resist both, and the state of that "
            "development when the program closed is set out in the materials status report [@McC78]. It "
            "was not finished. Section 2.6 states where the qualification stands now."
        ),
    )


def _design_studies(out: Chapter) -> None:
    out.add(
        Heading(2, "Design studies that followed"),
        Paragraph(
            "The MSRE was never intended as a product. It was a step toward a thermal breeder on the "
            "thorium cycle, and the design work for that breeder ran in parallel with the experiment "
            "throughout the 1960s. The semiannual progress reports of the molten salt reactor program "
            "carry both [@Orn68]. When the program was cancelled the design work stopped, and the "
            "concepts reviewed in this section are therefore paper designs of a maturity that varies from "
            "a detailed reference plant to a fuel cycle study."
        ),
    )

    out.add(
        Heading(3, "The Molten Salt Breeder Reactor"),
        Paragraph(
            "The Molten Salt Breeder Reactor (MSBR) was a 1000 MW electric, roughly 2250 MW thermal, "
            "single-fluid graphite-moderated thermal breeder on the thorium cycle [@Orn68]. Its fuel salt "
            "carried thorium fluoride and uranium fluoride in a lithium fluoride and beryllium fluoride "
            "carrier, with lithium enriched in lithium-7. The core was a graphite lattice whose channel "
            "geometry varied radially, so that the salt volume fraction produced an undermoderated "
            "condition in the outer core and a well-moderated one in the inner core. The secondary "
            "coolant was a sodium fluoroborate salt, and the power cycle was supercritical steam."
        ),
        Paragraph(
            "Single-fluid means that the fertile thorium and the fissile uranium were dissolved in the "
            "same salt. The earlier two-fluid concept kept them in separate salts, with the fuel salt in "
            "graphite tubes surrounded by a thorium-bearing blanket salt. Two-fluid gives a better "
            "breeding ratio because the blanket captures neutrons that would otherwise be lost, and it "
            "makes the chemical processing simpler because uranium and thorium never have to be separated "
            "from each other. It was abandoned because the graphite tubes that separate the two salts have "
            "to remain leak-tight over an irradiation life, and no one could show that they would."
        ),
        Paragraph(
            "The breeding chain the concept exploits is the thorium chain, in which the fertile nuclide "
            "captures a neutron and decays twice to the fissile nuclide,"
        ),
        Equation(
            r"{}^{232}\mathrm{Th}(n,\gamma){}^{233}\mathrm{Th} \rightarrow "
            r"{}^{233}\mathrm{Pa} \rightarrow {}^{233}\mathrm{U}",
            label="ch02_thorium_chain",
            where=[
                (r"{}^{232}\mathrm{Th}", "the fertile nuclide, effectively all of natural thorium"),
                (r"{}^{233}\mathrm{Th}", "thorium-233, which beta decays with a half-life of about 22 minutes"),
                (r"{}^{233}\mathrm{Pa}", "protactinium-233, which beta decays with a half-life of about 27 days"),
                (r"{}^{233}\mathrm{U}", "the fissile nuclide produced"),
            ],
        ),
        Paragraph(
            "The intermediate step is the reason online processing is not optional for a thorium thermal "
            "breeder. Protactinium-233 sits in the chain for weeks, and while it sits there it is exposed "
            "to the flux. A neutron captured by protactinium is a neutron lost from the breeding chain and "
            "a uranium-233 atom that is never produced. The MSBR flowsheet therefore removed protactinium "
            "from the fuel salt and held it outside the core until it had decayed, then returned the "
            "uranium. The reference design cycled the entire fuel salt inventory through the processing "
            "plant on a ten-day period, using fluorination to strip uranium and vacuum distillation to "
            "separate the carrier salt from the rare earths."
        ),
        Paragraph(
            "With that flowsheet the reference design reported a breeding ratio slightly above unity, near "
            "1.06. That number is the concept's entire justification and it is also its weakest point: it "
            "is a small margin over break-even, it depends on the separations plant performing as "
            "specified, and it depends on the graphite lattice geometry being maintained. The graphite was "
            "to be replaced on an interval of about four years, set by irradiation-driven dimensional "
            "change, which means the plant's availability and waste stream both depend on a component "
            "replacement operation that has never been performed on a salt-wetted core."
        ),
    )

    out.add(
        Heading(3, "Denatured variants"),
        Paragraph(
            "The denatured molten salt reactor (DMSR) concepts were developed at the end of the program in "
            "response to a different question. A thorium breeder produces uranium-233, which is a "
            "weapons-usable material with a low critical mass, and it produces it in a salt that an "
            "online processing plant is already separating uranium from. The proliferation objection to "
            "the MSBR is not a detail; it is structural. Denaturing is the response. Uranium-238 is added "
            "to the fuel salt so that the uranium-233 is diluted below the fissile fraction at which the "
            "uranium is directly usable, and the dilution is maintained by the makeup stream."
        ),
        Paragraph(
            "Denaturing costs breeding. The uranium-238 captures neutrons, the conversion ratio falls "
            "below unity, and the reactor becomes a converter that needs a continuing supply of "
            "low-enriched uranium. In exchange it can be operated without a fuel salt separations plant "
            "at all. The studied variants ran once through for a plant lifetime with no processing of the "
            "fuel salt beyond off-gas removal, accepting the fission product buildup and compensating for "
            "it with fissile makeup. The result is a concept whose fuel cycle is far easier to license and "
            "safeguard and whose resource utilization is much closer to that of a light water reactor "
            "than to that of a breeder."
        ),
        Paragraph(
            "The denatured variants are worth attention here for a structural reason rather than a "
            "technical one. They are the same reactor as the MSBR in every respect the platform's design "
            "variant schema records. The fuel form, the salt family, the spectrum, the moderator, the "
            "primary configuration, and the drain system are identical. What differs is the fuel cycle "
            "and the processing flowsheet, and those are exactly the parts of a concept that the platform "
            "does not model. Section 2.8 records this as a limitation rather than as a coincidence."
        ),
    )

    out.add(
        Heading(3, "What the design studies left open"),
        Paragraph(
            "Four problems were identified by the design studies, were not solved, and are still the four "
            "problems a modern thermal spectrum concept has to answer."
        ),
        Paragraph(
            "Chemistry control is the first. The fuel salt has to be held in a narrow redox window. Too "
            "oxidizing and the salt attacks the containment alloy by dissolving chromium. Too reducing and "
            "uranium and structural elements begin to plate out. The window has to be held while fission "
            "is continuously changing the composition, because each fission consumes fluorine-bearing "
            "actinide and produces fission products with different valences. The control action is the "
            "addition of a reducing agent, historically beryllium metal, and the measurement is difficult "
            "because there is no reliable in-line redox sensor for a fluoride salt at temperature. "
            "Section 2.6 covers the state of the art."
        ),
        Paragraph(
            "Tritium is the second. A lithium and beryllium fluoride salt produces tritium from residual "
            "lithium-6 and from reactions on beryllium and on fluorine. Tritium in a hot metallic system "
            "is mobile: it permeates through the heat exchanger tubes, and in a plant whose secondary "
            "loop feeds a steam cycle it has a short path to the environment. The MSBR studies "
            "identified this and did not close it. The mitigations proposed since are a permeation "
            "barrier on the heat exchanger, a getter in the secondary salt, an intermediate loop that "
            "adds a barrier, and control of the salt's redox state so that the tritium is held as "
            "tritium fluoride rather than as the much more permeable elemental form. All of them remain "
            "at the demonstration stage."
        ),
        Paragraph(
            "Graphite lifetime is the third. It follows from the fluence, and it is a problem specific to "
            "a thermal spectrum, high power density concept. The design response is either a replacement "
            "interval, which the MSBR took, or a lower power density, which lengthens the interval at the "
            "cost of a larger core. Neither is free and the trade-off has no obvious optimum."
        ),
        Paragraph(
            "Online processing is the fourth. The MSBR flowsheet is a chemical plant handling a hot, "
            "highly radioactive salt stream on a ten-day cycle, with fluorine handling, vacuum "
            "distillation of a fluoride salt, and reductive extraction into liquid bismuth. Individual "
            "steps have been demonstrated at bench scale. The integrated flowsheet has not. Its "
            "throughput, its availability, and its material accountancy are all assumptions in the "
            "breeding ratio."
        ),
    )


def _fast_spectrum(out: Chapter) -> None:
    out.add(
        Heading(2, "Fast spectrum concepts"),
        Paragraph(
            "A fast spectrum removes the moderator, and with it the graphite lifetime problem and the "
            "xenon poisoning problem. It replaces them with a large fissile inventory and a reactivity "
            "feedback that depends almost entirely on the salt. The modern fast concepts divide by salt "
            "chemistry: a fluoride line aimed at thorium breeding and a chloride line aimed at burning "
            "transuranics."
        ),
    )

    out.add(
        Heading(3, "The Molten Salt Fast Reactor"),
        Paragraph(
            "The Molten Salt Fast Reactor (MSFR) is the reference fast fluoride concept developed under "
            "the European EVOL and MARS projects and adopted as a Generation IV reference. It is a "
            "3000 MW thermal design with a fuel salt of lithium fluoride carrying thorium fluoride and "
            "uranium fluoride, nominally 77.5 mol% lithium fluoride and 22.5 mol% heavy nuclides. The "
            "core is a single open cavity with no internal structure at all, surrounded by a fertile "
            "blanket and a reflector, and the salt is circulated through external heat exchangers by "
            "sixteen parallel circuits. The total salt inventory of the reference configuration is about "
            "18 cubic metres, roughly half of it in the core, and the design operating range is "
            "approximately 923 K to 1123 K [@Bro191]."
        ),
        Paragraph(
            "The empty core is the design's central idea. With no solid structure in the fissile region "
            "there is nothing in the core with an irradiation lifetime, nothing to replace, and no "
            "geometry that irradiation can change. The feedback is dominated by salt density: heating the "
            "salt expands it, the expansion pushes salt out of the core into the upper plenum, and the "
            "density decrease in the core reduces reactivity. Both the Doppler and the density components "
            "are negative and both are prompt, because the fuel and the coolant are the same material. "
            "The cost is the fissile inventory, which is an order of magnitude above a thermal concept of "
            "the same power, and the consequent decay heat load in the drain tanks."
        ),
        Paragraph(
            "The neutronics benchmark published for the concept is the important artifact for a modeling "
            "platform [@Bro191]. It specifies a fixed core geometry, a salt composition, and a set of "
            "cases, so that independent codes can be compared on the same problem. It covers a critical "
            "configuration, the reactivity coefficients, the delayed neutron behavior, and a depletion "
            "case. What it cannot provide is validation. No MSFR exists, so the benchmark establishes "
            "agreement between codes and not agreement with a measurement. That distinction is the "
            "subject of chapter 12, and it is the reason the platform's `validation_basis` catalog "
            "separates `benchmarked` from `experimentally_supported`. A published reference model in a "
            "shared repository serves the same function for other advanced concepts [@Giu232]."
        ),
    )

    out.add(
        Heading(3, "Chloride fast concepts"),
        Paragraph(
            "The chloride line exists because of solubility. A fast burner has to dissolve a large "
            "quantity of plutonium and minor actinides, and trivalent actinide chlorides are far more "
            "soluble in a chloride carrier than the corresponding fluorides are in a fluoride carrier. A "
            "sodium chloride carrier with uranium trichloride and plutonium trichloride can reach heavy "
            "metal fractions that no fluoride salt can approach. Chlorine is also heavier than fluorine "
            "and scatters less effectively, so the spectrum is harder for the same geometry, which raises "
            "the fission-to-capture ratio in the minor actinides and therefore the burning rate."
        ),
        Paragraph(
            "The cost is chlorine. Natural chlorine is about 76 % chlorine-35 and 24 % chlorine-37, and "
            "chlorine-35 has two neutron reactions that matter,"
        ),
        Equation(
            r"{}^{35}\mathrm{Cl} + n \rightarrow {}^{36}\mathrm{Cl} + \gamma, \qquad "
            r"{}^{35}\mathrm{Cl} + n \rightarrow {}^{35}\mathrm{S} + p",
            label="ch02_chlorine_activation",
            where=[
                ("{}^{36}\\mathrm{Cl}", "a long-lived, mobile activation product with a half-life of about 3 x 10^5 years"),
                ("{}^{35}\\mathrm{S}", "a beta-emitting sulfur isotope with a half-life of about 87 days"),
            ],
        ),
        Paragraph(
            "Both products are problems and they are different problems. Chlorine-36 has a half-life of "
            "hundreds of thousands of years and is mobile in the environment, so it converts the carrier "
            "salt itself into a long-lived waste form and becomes a disposal argument rather than an "
            "operating one. Sulfur-35 is short-lived, but sulfur in a nickel alloy at temperature is "
            "aggressive, so the capture-to-proton channel converts a neutron reaction into a corrosion "
            "problem. Chlorine-35 also has a substantially larger absorption cross section than "
            "chlorine-37, so leaving the chlorine at natural composition costs neutron economy as well."
        ),
        Paragraph(
            "Enriching the chlorine in chlorine-37 addresses all three at once. Chlorine-37 absorbs less, "
            "and its capture product, chlorine-38, has a half-life of well under an hour and decays away "
            "rather than accumulating. The penalty is that chlorine isotope separation at the tonne scale "
            "is not an industry that exists, and the enrichment requirement is high. The platform records "
            "the choice explicitly in the `chlorine_basis` field, whose options are `natural_cl`, "
            "`cl37_enriched`, and `not_applicable`, and the rule set requires a selection whenever the "
            "salt family is chloride. Recording it is not the same as modeling it: no engine in the "
            "platform computes an activation inventory."
        ),
        Paragraph(
            "The two chloride salts the platform holds are `kcl_zrcl4`, a potassium chloride and "
            "zirconium tetrachloride blend, and `nacl_mgcl2`, a sodium chloride and magnesium chloride "
            "blend. Both are carrier and coolant salts rather than fuel salts. They belong to the two "
            "chloride families that have received most attention: the zirconium-bearing blends, which "
            "reach low melting points but whose zirconium tetrachloride component is volatile enough to "
            "be a containment concern, and the alkali and alkaline earth blends, which are less volatile "
            "and better characterized and which are the usual choice for a chloride coolant. Neither is "
            "an actinide-bearing fuel salt, and section 2.6 states what their correlations rest on."
        ),
        Paragraph(
            "Chlorides also corrode more aggressively than fluorides under otherwise similar conditions, "
            "and the corrosion literature for them is thinner. Redox control is correspondingly more "
            "important and less well instrumented. The combination of a sparse property database, a "
            "sparse corrosion database, an activation problem, and an isotope separation requirement is "
            "the reason the chloride line is less mature than the fluoride line despite its "
            "attractiveness for actinide burning."
        ),
    )


def _salt_cooled(out: Chapter) -> None:
    out.add(
        Heading(2, "Salt-cooled solid fuel concepts"),
        Paragraph(
            "The fluoride-salt-cooled high-temperature reactor (FHR) uses a molten fluoride salt as a "
            "coolant and keeps the fuel solid. It is included in the molten salt reactor family by "
            "convention and by shared materials problems, and it is a different reactor. Understanding "
            "why is useful precisely because the differences identify which of the concept family's "
            "problems come from the salt and which come from dissolving the fuel in it."
        ),
        Paragraph(
            "The fuel form is taken from the high-temperature gas-cooled reactor (HTGR). Fissile material "
            "is held in tristructural isotropic (TRISO) particles, each a kernel surrounded by a porous "
            "carbon buffer, an inner pyrolytic carbon layer, a silicon carbide layer, and an outer "
            "pyrolytic carbon layer. The silicon carbide layer is the pressure boundary and the fission "
            "product barrier, and the particle retains its inventory to temperatures well above the "
            "operating range. The particles are held in a graphite matrix, either as spherical pebbles "
            "that circulate through the core or as compacts in prismatic graphite blocks. Both variants "
            "have been proposed for salt cooling."
        ),
        Paragraph(
            "Replacing helium with a fluoride salt changes the thermal hydraulics entirely. A liquid "
            "coolant has a volumetric heat capacity three orders of magnitude above a gas at gas reactor "
            "pressure, so the coolant flow rate and the pumping power for the same power drop sharply, the "
            "core power density can be higher, and there is no depressurization accident because the "
            "system runs near atmospheric pressure. A salt that is liquid to above 1300 K also raises the "
            "practical outlet temperature, which improves cycle efficiency and opens process heat "
            "applications. The corresponding penalty is a coolant that freezes at around 730 K, which "
            "means every part of the circuit has to be trace heated and no part of it may be allowed to "
            "cool below the liquidus, in normal operation or in an accident."
        ),
        Paragraph(
            "The modeling problem is different from a liquid fuel concept in four specific ways, and it is "
            "easier in all four. There is no precursor drift, because the fuel does not move, so the "
            "kinetics are the conventional point or spatial kinetics of a solid fuel reactor and the "
            "effective delayed neutron fraction is the static one. There is no composition evolution in "
            "the coolant, so a single salt property correlation is valid for the plant life and the "
            "thermal hydraulic and depletion calculations do not have to be coupled through the coolant. "
            "There is no distributed fission product source in the primary circuit during normal "
            "operation, so the radionuclide inventory is in the fuel and the source term analysis follows "
            "the gas reactor pattern. And there is no fuel inventory to drain, so the drain system that "
            "every liquid fuel concept needs is absent and the shutdown path is conventional."
        ),
        Paragraph(
            "Two problems do not go away, and they are the two that come from the salt rather than from "
            "the fuel. The first is corrosion. A fluoride salt in contact with a nickel or iron based "
            "alloy dissolves chromium, and the rate depends on the salt's redox potential, on impurities, "
            "and on the presence of a second metal that can act as a galvanic couple. The presence of "
            "graphite in the core adds a carbon activity gradient that can carburize or decarburize the "
            "alloy. None of this is affected by whether the fuel is dissolved. The second is tritium. A "
            "lithium and beryllium fluoride coolant produces tritium from residual lithium-6 and from "
            "reactions on beryllium whether or not the fuel is in it, and a coolant at 950 K in a "
            "metallic circuit leaks tritium by permeation. An FHR therefore has the same tritium "
            "confinement problem as a liquid fuel fluoride reactor, and for the same reason."
        ),
        Paragraph(
            "Silicon carbide appears twice in this concept: as the TRISO particle's fission product "
            "barrier and as a candidate for in-core structure, where its resistance to salt and its "
            "retention of strength to high temperature are attractive [@Sne07]. Section 2.6 treats it as "
            "a structural option."
        ),
        Paragraph(
            "For the purposes of this report the FHR is the concept the platform's design space handles "
            "worst, for a reason that is entirely structural: the schema's fuel form axis distinguishes a "
            "circulating salt fuel from a static salt fuel, and an FHR is neither. Section 2.8 records "
            "the consequence."
        ),
    )


def _materials_and_chemistry(out: Chapter) -> None:
    out.add(
        Heading(2, "Materials and chemistry constraints common to all concepts"),
        Paragraph(
            "Four constraints apply to every concept reviewed above, whether the fuel is dissolved or "
            "solid, thermal or fast, fluoride or chloride. A structural alloy has to survive the salt, a "
            "moderator has to survive the flux if there is one, the salt's redox state has to be held in "
            "a window, and the properties of the salt have to be known well enough for the calculations "
            "that justify the design. None of the four is closed."
        ),
    )

    out.add(
        Heading(3, "Hastelloy N and its qualification status"),
        Paragraph(
            "Hastelloy N, also called Alloy N and originally INOR-8, is a nickel base alloy with "
            "molybdenum and chromium that was developed at ORNL specifically for molten fluoride service "
            "[@Hay20]. Its chromium content is low, which is the point: chromium is the element a "
            "fluoride salt preferentially dissolves, so reducing it reduces the corrosion driving force, "
            "at the cost of oxidation resistance on the air side. The alloy was used throughout the MSRE "
            "and performed acceptably in general corrosion terms over the experiment's life."
        ),
        Paragraph(
            "Two irradiation and chemistry effects were found that general corrosion testing had not "
            "predicted [@McC78]. Tellurium, a fission product, produced shallow intergranular cracking on "
            "salt-facing surfaces, which is a crack initiation problem rather than a wall thinning "
            "problem and therefore is not bounded by a corrosion allowance. Separately, neutron "
            "irradiation embrittled the alloy through helium generated by transmutation of its boron "
            "content, reducing ductility at temperature. Modified compositions with small additions of "
            "niobium or titanium were developed against both effects, and they were not brought to "
            "qualification before the program closed."
        ),
        Paragraph(
            "The status today is the same in the one respect that matters for licensing. Hastelloy N has "
            "no allowable stress in Section III Division 5 of the American Society of Mechanical "
            "Engineers (ASME) Boiler and Pressure Vessel Code for Class A elevated-temperature nuclear "
            "service [@Asm231]. It is not code-qualified for that service. Establishing an allowable "
            "requires a body of creep, creep-fatigue, and long-term thermal aging data in the "
            "environment, generated to the code's rules, and that program is an open activity for every "
            "fluoride salt reactor project. The consequence for any analysis is that a margin statement "
            "against a Hastelloy N stress limit is a scoping statement, not a code compliance statement, "
            "no matter how the number is presented."
        ),
        Paragraph(
            "Table {tab:ch02_materials} states what the platform's own registry holds for the alloy and "
            "for graphite, with the stated basis of each allowable stress reproduced from the registry "
            "rather than paraphrased."
        ),
        _materials_table(),
        Paragraph(
            "The graphite row deserves the same reading. Section III Division 5 treats graphite under a "
            "separate subsection whose design stress is derived from a statistical treatment of the "
            "grade's strength distribution at a specified failure probability and stress state "
            "[@Asm232]. That evaluation is grade-specific and has not been performed for the value in the "
            "registry, which is a handbook strength scaled by a blanket factor. It is adequate for "
            "screening whether a thermal transient is anywhere near a structural concern. It is not a "
            "design allowable and the registry does not claim it is."
        ),
    )

    out.add(
        Heading(3, "Graphite as a moderator"),
        Paragraph(
            "Graphite is the moderator for every thermal spectrum concept in this family and the matrix "
            "material for the FHR's fuel. Its behavior under irradiation governs the life of the "
            "component. Fast neutron damage displaces carbon atoms, the crystallites change dimension "
            "anisotropically, and the bulk response is first a densification and contraction and then, "
            "past a turnaround fluence, an expansion that continues until the material cracks. The "
            "turnaround fluence falls as temperature rises, so the hottest graphite in the core sets the "
            "replacement interval. The design methodology and the property basis developed for the gas "
            "reactor program are the reference for all of this [@Gen88]."
        ),
        Paragraph(
            "Two properties matter for the transient calculations this platform performs and they behave "
            "very differently. Specific heat rises steeply with temperature, by more than a factor of two "
            "between room temperature and operating temperature, so a single constant value taken near "
            "room temperature understates the thermal inertia of the moderator by a large factor. The "
            "evaluation of the measurement set used here is Butland and Maddison's [@But73]. Thermal "
            "conductivity falls with temperature in unirradiated graphite and is degraded further by "
            "irradiation, by an amount that depends on fluence and temperature. The platform's "
            "correlation is an unirradiated fit and does not include the irradiation degradation, which "
            "is recorded as a gap rather than hidden."
        ),
        Paragraph(
            "For a liquid fuel concept there is a third graphite property with no analogue in a gas "
            "reactor: permeability to salt and to gas. Unclad graphite in contact with fuel salt must not "
            "admit the salt into its pores, because salt in the pores is fuel outside the coolable "
            "channel. The MSRE used a grade with a pore structure fine enough to exclude the salt and this "
            "worked. The same porosity admitted xenon, which is one of the two mechanisms that made the "
            "measured xenon poisoning lower than predicted [@Pee68]. A property that helps one calculation "
            "and hurts another is a recurring pattern in this concept family."
        ),
    )

    out.add(
        Heading(3, "Redox control and corrosion"),
        Paragraph(
            "Corrosion in a molten halide is not an oxide scale problem. There is no protective oxide. It "
            "is a thermodynamic dissolution problem: whether a structural element dissolves into the salt "
            "depends on the salt's oxidizing potential relative to the stability of that element's "
            "halide. The controlling variable for a fluoride fuel salt is conventionally expressed as the "
            "ratio of uranium in its trivalent and tetravalent states, and holding that ratio in a "
            "specified window is the primary corrosion control action [@Zha181]."
        ),
        Paragraph(
            "The window is narrow at both ends. Too oxidizing and chromium leaves the alloy and enters "
            "the salt, which thins the wall and which also seeds the salt with a species that can plate "
            "out on a cold surface elsewhere in the circuit. Too reducing and uranium metal and "
            "structural elements begin to deposit, which fouls surfaces and removes fissile material from "
            "solution. Fission continuously changes the salt's oxidizing potential because it consumes "
            "actinide cations and produces fission products with different valences, so the control action "
            "is continuous over the plant life rather than a one-time adjustment [@Sri13]."
        ),
        Paragraph(
            "Two practical difficulties follow. The first is measurement. There is no established, "
            "durable, in-line electrochemical sensor for the redox potential of a fluoride or chloride "
            "salt at operating temperature that has been qualified for a reactor environment. The state "
            "of the art is sampling, which is intermittent, invasive, and slow. The second is "
            "prediction. The oxidation state of a fission product in the salt is not a free choice. The "
            "salt has to remain electrically neutral overall, so the sum of the charges on the cations is "
            "fixed by the anion inventory, and the speciation of the fission products has to be solved "
            "subject to that constraint rather than element by element. Solving the speciation with the "
            "electroneutrality condition imposed is the correct formulation and it is recent work "
            "[@Yoo25]. It is also the link between the chemistry and the source term: which species a "
            "fission product forms decides whether it stays in the salt, deposits on a surface, or leaves "
            "into the gas."
        ),
        Paragraph(
            "Corrosion behavior also depends on things that are not properties of the salt at all. "
            "Impurity content, particularly moisture and oxide, dominates the early corrosion rate. A "
            "temperature gradient in a loop drives mass transfer from hot to cold sections even when the "
            "salt is in equilibrium at every point. Contact between dissimilar metals, or between an "
            "alloy and graphite, sets up a galvanic or a carbon activity driving force. These are loop "
            "design and operating discipline problems rather than material selection problems, and they "
            "are the reason corrosion data from a static capsule test does not transfer to a plant."
        ),
    )

    out.add(
        Heading(3, "Silicon carbide as an alternative"),
        Paragraph(
            "Silicon carbide and silicon carbide fiber composites are the principal alternative to a "
            "nickel alloy for salt-wetted structure. The attractions are direct. The material is "
            "chemically compatible with fluoride salts over a wide redox range, it retains strength to "
            "temperatures far above the limit of any nickel alloy, it does not embrittle through helium "
            "generation the way a boron-bearing alloy does, and its neutron absorption is low. It is "
            "already qualified in one form for reactor service, as the TRISO particle's barrier layer, "
            "and the irradiation behavior of the monolithic and composite forms has been characterized "
            "for fusion and fission applications [@Sne07]."
        ),
        Paragraph(
            "The obstacles are also direct. The material is brittle, so a design cannot rely on plastic "
            "redistribution of stress and the design methodology has to be statistical. Joining silicon "
            "carbide to itself and to metal with a joint that is leak-tight, strong, and stable under "
            "irradiation is unsolved at component scale. Composites can be permeable to gas. And there is "
            "no code case for a silicon carbide pressure boundary in nuclear service. The practical "
            "position is that silicon carbide is a credible in-core structural material for components "
            "that are not the pressure boundary, and a research material for the pressure boundary "
            "itself."
        ),
    )

    out.add(
        Heading(3, "Salt property data"),
        Paragraph(
            "Every thermal hydraulic and neutronic result for these concepts rests on a set of salt "
            "properties, and the quality of that set varies by orders of magnitude between properties and "
            "between salts. Density is well measured for the salts that matter and is close to linear in "
            "temperature. Viscosity is reasonably well measured and follows an Arrhenius form. Heat "
            "capacity is measured with moderate scatter. Thermal conductivity is the problem: the "
            "measurement is difficult in a hot, corrosive, transparent liquid, and the published values "
            "for a single salt can disagree by a factor approaching two."
        ),
        Paragraph(
            "Several compilations exist and they serve different purposes. The Molten Salt Thermal "
            "Properties Database [@Mst23] is the current community reference for thermophysical data, "
            "with an associated thermochemical component, and it is the correct starting point for a new "
            "calculation. The earlier engineering database produced at Idaho National Laboratory [@Soh10] "
            "collects recommended correlations for the salts of interest in a form intended for direct "
            "use in engineering calculations. Romatoski and Hu reviewed the fluoride salt data "
            "specifically and quantified the disagreement between sources rather than selecting a single "
            "value [@Rom17], which is the more useful treatment when the disagreement is the dominant "
            "uncertainty. Serrano-Lopez and co-workers reviewed the properties of molten salts for "
            "nuclear applications across families [@Ser13]. Recent work has extended the coverage and the "
            "assessment of chloride systems [@Ard221]."
        ),
        Paragraph(
            "Table {tab:ch02_salt_registry} shows what the platform holds and, more importantly, what "
            "each entry rests on."
        ),
        _salt_registry_table(),
        Paragraph(
            "The two fluoride entries carry correlations transcribed from a published compilation "
            "[@Soh10] and a confidence the registry reports as high. The two chloride entries do not. "
            "Their correlations were inherited from this repository's own earlier engine code, the "
            "originating source was not recorded, and the two chloride salts currently share the same "
            "coefficients despite being chemically different salts with materially different densities "
            "and volatilities. The registry labels them as legacy and unverified, assigns them "
            "deliberately wide uncertainty bands, and carries the transcription of measured data from the "
            "properties database as an open task. Reporting that plainly here is the only defensible "
            "option, because a chloride result computed from these correlations has an uncertainty that "
            "is dominated by the provenance of the inputs rather than by the model."
        ),
        Paragraph(
            "The melting and boiling points in the table are not decoration. For a salt the freezing "
            "point is an operational limit with the same standing as a temperature limit on a fuel pin: "
            "salt that freezes in a heat exchanger or a drain line disables the component. The boiling "
            "point bounds the accident temperature excursion, and because it is high for these salts the "
            "margin is large, which is one of the concept family's genuine safety arguments. Both bounds "
            "feed the margin checks described in chapter 8."
        ),
    )


def _safeguards_and_licensing(out: Chapter) -> None:
    out.add(
        Heading(2, "Safeguards and licensing context"),
        Paragraph(
            "Two institutional constraints shape what an MSR design has to be able to demonstrate, and "
            "both differ from the solid fuel case in ways that follow directly from the fuel being a "
            "liquid. They are reviewed here because they generate analysis requirements, and an analysis "
            "requirement is a modeling requirement."
        ),
    )

    out.add(
        Heading(3, "Safeguards for a liquid fuel"),
        Paragraph(
            "Material accountancy for a solid fuel reactor rests on items. A fuel assembly is "
            "manufactured with a known content, it is counted, it is identified, it is sealed, and its "
            "continued presence can be verified by containment and surveillance. Nothing about that "
            "approach survives a liquid fuel. The nuclear material is a bulk flowing inventory in a hot, "
            "radioactive, opaque, chemically aggressive fluid distributed through a core, a pump bowl, "
            "piping, a heat exchanger, an off-gas system, and a set of drain tanks. There are no items to "
            "count [@Kov18]."
        ),
        Paragraph(
            "Accountancy therefore has to be based on bulk measurement: the volume or mass of salt in "
            "each vessel, and the concentration of each accountable nuclide in it. Both measurements are "
            "difficult. Level and density measurement in a hot salt with a cover gas has its own "
            "instrumentation problem. Concentration requires either a sample, with all the containment "
            "difficulty that implies, or an in-line assay technique that does not exist in qualified "
            "form. The uncertainty in each measurement propagates into the material balance, and because "
            "the balance is a difference between large numbers, a small relative measurement uncertainty "
            "on a large inventory can exceed a quantity of safeguards significance."
        ),
        Paragraph(
            "Three features make it harder still. The inventory changes during operation, because fissile "
            "material is added and fission products are removed, so the balance has to be struck over an "
            "interval during which the quantity being measured is deliberately being changed. Material is "
            "held up in places that cannot be drained or sampled: plated on surfaces, held in the "
            "off-gas system and its charcoal beds, and retained in graphite pores. And a concept with "
            "online processing has a separations plant in the material balance area, which is the "
            "configuration safeguards approaches find most demanding. The practical response is near "
            "real-time accountancy combined with process monitoring and containment and surveillance on "
            "the boundary, which is a different design activity from item counting and which imposes "
            "instrumentation requirements on the plant from the beginning [@Kov18]."
        ),
        Paragraph(
            "The design consequence is that safeguards is not something applied to a finished MSR. The "
            "measurement points, the tank geometries that make a volume measurement possible, the "
            "sampling stations, and the process monitoring instrumentation are plant design features. A "
            "platform that synthesizes a plant configuration from a scope has to be able to represent "
            "them, and chapter 6 records how far the current instrumentation synthesis goes."
        ),
    )

    out.add(
        Heading(3, "The technology-inclusive licensing framework"),
        Paragraph(
            "The licensing framework that advanced non-light-water reactors in the United States are "
            "being developed against is the technology-inclusive, risk-informed, performance-based "
            "approach set out in NEI 18-04 [@Nei19] and endorsed by the Nuclear Regulatory Commission in "
            "Regulatory Guide 1.233 [@Nrc20]. It is technology-inclusive by construction: rather than "
            "prescribing design features, it prescribes a process for identifying the events a design "
            "must withstand and the safety functions that withstand them."
        ),
        Paragraph(
            "Three elements of the framework generate analysis requirements. The first is the "
            "categorization of licensing basis events by frequency. Events are sorted into anticipated "
            "operational occurrences (AOOs), design basis events (DBEs), and beyond design basis events "
            "(BDBEs), and each category is evaluated against a dose target whose stringency scales with "
            "the frequency. The platform's `event_categories` catalog carries exactly this taxonomy, plus "
            "normal operation, and chapter 11 describes how the scenario library is organized around it. "
            "The second is that the event identification is systematic and probabilistic rather than "
            "prescribed, which means a hazard analysis and a probabilistic risk assessment are inputs to "
            "the design rather than confirmations of it. The third is the classification of safety "
            "functions and of the structures, systems, and components that perform them, by their "
            "contribution to risk."
        ),
        Paragraph(
            "A liquid fuel changes what the framework has to be applied to, in four ways. There is no "
            "fuel cladding, so the classical barrier sequence of cladding, vessel, and containment does "
            "not exist and the framework's functional containment concept is not a convenience but the "
            "only available formulation: retention is attributed to whatever combination of chemical "
            "form, salt solubility, vessel, cover gas system, and building actually retains a given "
            "radionuclide, and it differs between radionuclides. Second, the radionuclide inventory is "
            "distributed around the primary circuit and the off-gas system during normal operation "
            "rather than being concentrated in the fuel, so normal operation itself is a release pathway "
            "to be analyzed rather than a state with no source term outside the fuel."
        ),
        Paragraph(
            "Third, the initiating event set is different. Loss of fuel salt inventory from the circuit "
            "is an initiator with no solid fuel analogue, and so is inadvertent or partial drain, "
            "blockage of a drain line, freezing of the salt in a component, and an off-gas system fault "
            "that either releases activity or removes the sink for it. Reactivity insertion mechanisms "
            "include changes in salt composition and in the fissile concentration, which are not "
            "mechanisms available to a solid fuel core. Fourth, the passive shutdown path is a drain, so "
            "the analysis has to demonstrate subcriticality in the drained configuration and long-term "
            "coolability of the drain tanks, rather than control element insertion and in-vessel "
            "coolability. The platform's acceptance criteria model carries both of those as explicit "
            "flags for that reason."
        ),
        Paragraph(
            "The consequence for a modeling platform is that the analysis has to be traceable in a "
            "specific way. A risk-informed framework asks not only what a calculation predicted but what "
            "the calculation's inputs, assumptions, and validation basis were, and whether the "
            "configuration analyzed is the configuration being licensed. That requirement is the origin "
            "of the evidence basis and governance parts of the platform's scope schema, and chapter 4 "
            "describes how they are structured."
        ),
    )


def _design_space(out: Chapter) -> None:
    out.add(
        Heading(2, "Concepts the platform's design space can represent"),
        Paragraph(
            "The preceding sections reviewed a concept space. This section states which parts of it the "
            "platform can express and which it cannot. The statement is made against the actual "
            "enumerated options of the `msr_scope_v1` schema, and the tables in this section are "
            "generated from those catalogs when the report is built rather than typed from a reading of "
            "them. A renamed option therefore breaks the build instead of leaving a description of a "
            "design space that no longer exists."
        ),
        Paragraph(
            "A design variant in the schema is a fixed set of single-select axes, listed with their "
            "options in table {tab:ch02_scope_axes}. Every axis is an enumeration validated by a Pydantic "
            "field validator, so a selection outside the enumeration is rejected rather than accepted and "
            "ignored. There is one free numeric field, `target_power_mwth`, which has no catalog and so "
            "does not appear in the table."
        ),
        _scope_axis_table(),
        Paragraph(
            "Two observations about that table matter more than the option lists themselves. The first is "
            "that there is no structural material axis. The schema records how mature the materials basis "
            "is, in `PlantBasisConfig.materials_basis_status`, and never records which material it is. "
            "The thermal hydraulic engine resolves the vessel, the heat exchanger metal, and the drain "
            "tank shell to `hastelloy_n` unconditionally. For a fluoride concept that is the right answer "
            "and it happens to be right for the wrong reason, because nothing was selected. For a "
            "chloride concept, where the corrosion behavior and the alloy choice differ, it is simply "
            "wrong and the schema gives the user no way to say so."
        ),
        Paragraph(
            "The second is that `salt_system` enumerates carrier and coolant salts. There is no entry that "
            "carries thorium, uranium, or plutonium. An actinide-bearing fuel salt has to be entered as "
            "`custom`, and `properties.salt_for_family` then resolves `custom` to the family "
            "representative, which is `flibe` for the fluoride family and `nacl_mgcl2` for the chloride "
            "family. The resulting calculation uses carrier salt properties for a fuel salt. That is a "
            "defensible scoping approximation for density and viscosity and it is a poor one for heat "
            "capacity, and the substitution is visible in the provenance rather than silent."
        ),
        Paragraph(
            "Table {tab:ch02_concept_map} maps the concept families reviewed in sections 2.2 to 2.5 onto "
            "the selections that express them. The fidelity column is the part worth reading."
        ),
        _concept_map_table(),
        Paragraph(
            "The MSRE row is the closest fit, which is unsurprising: the schema was built around the "
            "circulating fluoride thermal concept and the MSRE is that concept. Every architectural "
            "feature of the plant has an option that names it. The fuel salt does not, and neither does "
            "the plant's heat sink, which was an air-cooled radiator and which has to be entered as "
            "`not_yet_defined` because heat rejection to atmosphere is not among the power conversion "
            "options."
        ),
        Paragraph(
            "The MSBR and denatured rows show the schema's real limitation for the thermal breeder line. "
            "Both concepts map onto the same architecture, and they differ almost entirely in their fuel "
            "cycle. The schema distinguishes them only through `online_processing`, and no engine in the "
            "platform computes a conversion ratio, a fissile inventory evolution, or a processing "
            "throughput. A user can scope an MSBR study and cannot obtain the one number that decides "
            "whether the concept works."
        ),
        Paragraph(
            "The MSFR row maps better than expected. `neutron_spectrum` set to `fast` with `moderator` "
            "set to `none` is exactly the concept, and the rule set enforces the pairing rather than "
            "merely permitting it. The unmoderated case has a specific artifact worth naming: the "
            "structural node builder still creates an in-core structure node and still populates it from "
            "graphite properties, at a reduced mass and a reduced conductivity, labelling it a reflector "
            "structure rather than a moderator. The thermal inertia of a fast core's in-core structure is "
            "therefore represented by graphite, which is a placeholder and not a model of a reflector."
        ),
        Paragraph(
            "The chloride row maps architecturally and fails on data. Every selection exists, the "
            "`chlorine_basis` field records the isotopic choice that section 2.4 showed to be central, "
            "and the rule set requires it. Behind the selection, the chloride property correlations are "
            "the legacy entries described in section 2.6, and no engine computes an activation inventory, "
            "so the chlorine-36 and sulfur-35 problems that motivate the enrichment choice are recorded "
            "in the scope and absent from the results."
        ),
        Paragraph(
            "The FHR row is the weakest mapping in the table and the reason is structural. The `FUEL_FORMS` "
            "catalog has two options, and both of them describe a salt that is the fuel. An FHR has a "
            "solid fuel and a salt coolant, which is neither. Entering it as `static_salt_fuel` gives a "
            "model with the right coolant, the right graphite, the right primary configuration, and no "
            "fuel at all: nothing represents a coated particle, a pebble, a fuel block, or the "
            "temperature of the fuel as distinct from the temperature of the coolant. The scope validates "
            "and the result does not describe the reactor. This is the single largest structural gap in "
            "the design space and it would require a third fuel form option plus a fuel thermal model to "
            "close."
        ),
        Paragraph(
            "Table {tab:ch02_gaps} lists the concepts and features the design space cannot express, with "
            "the schema reason in each case. It is stated as a table rather than left to be inferred "
            "because a schema that accepts a selection is normally read as a schema that models it, and "
            "several entries here are selections the schema accepts and models nothing from."
        ),
        _gap_table(),
        Paragraph(
            "Three entries in that table are defects rather than scope decisions and are recorded as such "
            "in the platform's known defect register. The epithermal spectrum option is accepted by the "
            "validator, passes the rule set without comment, and is then treated as a fast spectrum by "
            "both the variant profile builder and the module activation matrix, so a user who selects it "
            "silently loses moderator feedback tracking. The `online_refueling` operating selection is "
            "stored and read by nothing. And the `moderator` option `other` is accepted with no property "
            "set behind it, so the Aircraft Reactor Experiment's beryllium oxide moderator is modelled as "
            "graphite. None of the three raises a warning today."
        ),
        Paragraph(
            "Figure {fig:ch02_scope_coverage} summarizes the coverage as a matrix, with the concept "
            "families of table {tab:ch02_concept_map} against the parts of an analysis that a user of the "
            "platform would want, so that the pattern of what is covered and what is not is visible at a "
            "glance rather than assembled from the tables."
        ),
        Figure(
            caption=(
                "Coverage of the reviewed concept families by the platform's capabilities. Rows are the "
                "concept families of table {tab:ch02_concept_map}. Columns are the parts of an analysis a "
                "user would want: scope expression, plant configuration synthesis, salt properties, "
                "flowing-fuel kinetics, loop thermal response, drain transient, fuel cycle and breeding, "
                "and source term. Each cell is marked as represented, approximated, or absent."
            ),
            label="ch02_scope_coverage",
            placeholder="Matrix with seven concept family rows and eight capability columns, each cell "
            "shaded for represented, approximated, or absent. The fuel cycle and breeding column is "
            "absent for every row. The salt properties column is approximated for every row whose salt "
            "is entered as custom. The flowing-fuel kinetics column is absent for the FHR row",
        ),
        Paragraph(
            "The summary position is that the design space expresses the circulating fluoride thermal "
            "concept well, expresses the circulating fast concepts of either salt chemistry adequately at "
            "the architectural level while lacking the data and the depletion capability those concepts "
            "need, and expresses the salt-cooled solid fuel concept only by analogy. A two-fluid core "
            "cannot be expressed at all. Chapters 5 and 12 carry these limitations forward, the first "
            "into the description of how a scope drives synthesis and the second into the record of what "
            "the platform has and has not verified."
        ),
    )
