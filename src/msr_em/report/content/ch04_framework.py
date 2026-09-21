"""Chapter 4. The software framework: package architecture, the property library, provenance, the
numerical methods, the analysis trace, the verification infrastructure, and the report generator.

Written as one public ``chapter()`` assembled from private per-section builders. The sections are long
enough that keeping them in one function would make a diff of a single paragraph unreadable, and the
tables are generated from the live platform objects for the reason given in
:mod:`msr_em.report.content.tables`.
"""

from __future__ import annotations

from msr_em import properties
from msr_em.properties.citations import CITATIONS, EXTERNAL_KINDS
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, bullets
from msr_em.report.ooxml import Cell

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter("SOFTWARE FRAMEWORK AND NUMERICAL METHODS")
    _opening(out)
    _architecture(out)
    _data_models(out)
    _property_library(out)
    _provenance(out)
    _uncertainty(out)
    _numerical_methods(out)
    _analysis_trace(out)
    _verification_infrastructure(out)
    _report_generation(out)
    _software_quality(out)
    return out


def _opening(out: Chapter) -> None:
    out.add(
        Paragraph(
            "Chapters 2 and 3 described the reactor concepts the platform is meant to represent and the "
            "models available for analyzing them. This chapter describes the software that implements "
            "those models. It is deliberately separate from the chapters that follow, because the "
            "questions it answers are different in kind. Chapter 7 asks whether point kinetics is the "
            "right description of a circulating fuel core. This chapter asks how the point kinetics "
            "equations are integrated, where the delayed neutron data came from, how a salt density is "
            "looked up, what happens when it is asked for outside the range of the fit it came from, and "
            "how a number that appears in a plot can be traced back to the inputs that produced it."
        ),
        Paragraph(
            "Those questions are not secondary. A reduced-order platform earns its results by being "
            "auditable, because it cannot earn them by resolution. A coupled multiphysics calculation on "
            "a refined mesh carries part of its own argument for credibility in the discretization. A "
            "zero-dimensional energy balance does not, and the only thing that makes its output an "
            "engineering number rather than an arithmetic exercise is a complete account of where every "
            "input came from, what band it carries, over what range it is valid, and which solver turned "
            "it into an answer. The framework described here exists to produce that account as a "
            "property of the code rather than as a documentation exercise performed afterwards."
        ),
        Paragraph(
            "Three rules recur through the sections that follow, and they are worth stating before the "
            "detail. First, a number without provenance is not representable: the property layer refuses "
            "at load time to accept a correlation whose source is not a registered citation, and refuses "
            "at construction time to accept an uncertainty without a source. Second, an admission of "
            "ignorance must be expressible, so that the absence of a source is a visible state rather "
            "than a gap somebody later fills with something plausible. Third, a claim about the software "
            "must name a test, and the continuous integration (CI) configuration enforces that "
            "mechanically. Much of this chapter is an account of the machinery those three rules require."
        ),
    )


def _architecture(out: Chapter) -> None:
    out.add(
        Heading(2, "Architecture and package layout"),
        Paragraph(
            "The platform is two installable Python distributions built from a single source tree. "
            "`msr_scope_v1` holds the design scope schema, the catalogs of admissible choices, the "
            "defaults, the consistency rules, and the serialization format. `msr_em` holds everything "
            "else: the property library, the numerical methods, the synthesis pipeline, the analysis "
            "engines, the hazard analysis, the verification records, the report generator, and the "
            "command-line interface (CLI). Both live under `src/`, declared by the `package-dir` setting "
            "in `pyproject.toml`, so that a test run imports the installed package rather than the "
            "working directory and an import that only works from the repository root cannot pass "
            "unnoticed. The declared Python floor is 3.11, and the CI matrix runs 3.11 and 3.12."
        ),
        Paragraph(
            "The runtime dependency set is six packages: NumPy, SciPy, pandas, pydantic, PyYAML, and "
            "NetworkX. Everything needed to compute a result is in that list. The user interface is an "
            "optional extra named `app`, which adds Streamlit, Plotly, and Matplotlib; solid geometry is "
            "an optional extra named `cad`, which adds build123d; and the development toolchain is an "
            "extra named `dev`, which adds pytest, pytest-cov, ruff, mypy, pre-commit, and the type stub "
            "packages for PyYAML and pandas. The split is not cosmetic. It is what allows the analysis "
            "layer to be imported, tested, and called from a batch script on a machine with no graphical "
            "stack at all, and it is what makes the claim in the next paragraph checkable rather than "
            "aspirational."
        ),
        Paragraph(
            "The rule the layout enforces is that the Streamlit pages hold no physics. The seven page "
            "modules under `pages/` and the entry point `app.py` import the analysis facade re-exported "
            "from `msr_em/__init__.py`, the scope schema from `msr_scope_v1`, the presentation helpers "
            "`msr_em.ui_theme`, `msr_em.page_helpers`, `msr_em.help_system`, and `msr_em.plot_config`, "
            "the figure builders `msr_em.step3_plotly` and `msr_em.step4_plotly`, the export helpers in "
            "`msr_em.exports`, and the provenance recorder `msr_em.analysis_trace`. No page imports "
            "`msr_em.properties` or `msr_em.numerics` directly, and no page reaches into `step3_engine` "
            "or `step4_engine` other than through the facade. The reason is narrow and practical. A "
            "calculation performed inside a Streamlit callback cannot be called from a test, cannot be "
            "called from the report generator, and cannot be called from a sensitivity sweep. A number "
            "computed there exists only while the browser tab is open, and a number that exists only "
            "while a browser tab is open is not an engineering result."
        ),
        Paragraph(
            "Dependency direction runs one way through the layers shown in {fig:ch04_architecture}. "
            "`msr_scope_v1` depends on nothing in `msr_em`. `msr_em.properties` depends on PyYAML and the "
            "standard library and on nothing else in the platform, which is what allows it to be the "
            "single source of truth for material data without creating an import cycle through the "
            "engines that consume it. `msr_em.numerics` depends on NumPy and SciPy alone. "
            "`msr_em.scenarios` depends on the scope catalogs so that the event categories and scenario "
            "families in the registry cannot drift from the ones the scope offers. The engines depend on "
            "the layers below them, the synthesis pipeline depends on the models, and the presentation "
            "layer depends on all of it. {tab:ch04_packages} lists the packages and what each is "
            "responsible for, in dependency order."
        ),
        _packages_table(),
        Figure(
            caption=(
                "Package dependency layering. Arrows point from a package to the packages it imports. "
                "The dashed boundary encloses the layers that carry no presentation dependency and are "
                "therefore callable from a test, from the report generator, and from a batch script."
            ),
            label="ch04_architecture",
            placeholder="Layered block diagram, five tiers bottom to top. Tier 1, third-party runtime "
            "dependencies: numpy, scipy, pandas, pydantic, PyYAML, networkx. Tier 2, foundation: "
            "msr_scope_v1, msr_em.properties, msr_em.numerics, msr_em.scenarios, msr_em.vv, "
            "msr_em.status. Tier 3, models: msr_em.models, msr_em.topology, msr_em.synthesis. Tier 4, "
            "engines: step3_engine, step4_engine, simulation, sensitivity, hazop, cad, report. Tier 5, "
            "presentation: app.py and pages/. A dashed horizontal line separates tier 4 from tier 5 and "
            "is labelled 'headless boundary'. A dotted arrow from msr_em.numerics up to tier 4, "
            "annotated 'not yet wired', records that the verified integrators are presently exercised "
            "only by the test suite.",
        ),
        Paragraph(
            "One feature of that diagram must be stated plainly, because it is the most important "
            "structural limitation of the current build. `msr_em.numerics` is imported by "
            "`tests/test_numerics.py` and by nothing else. The implicit integrators described in section "
            "4.7 exist, are tested, and are verified against an analytic reference, but the transient "
            "paths in `step3_engine` and `step4_engine` still use their own local implicit steps rather "
            "than calling them. Those local implementations are described alongside the general ones "
            "below. The framework therefore currently contains two implementations of implicit time "
            "integration, and the one that is verified against the inhour equation is not the one that "
            "produces the transient results reported in Chapter 9."
        ),
        Paragraph(
            "What this architecture is not adequate for. There is no persistence layer, no job queue, "
            "and no multi-user model. The only store of state in an interactive session is the Streamlit "
            "session state, which is per-session and is lost when the process restarts, so a long study "
            "has to be reconstructed from its exported artefacts rather than resumed. There is no "
            "provision for distributing a calculation across processes, which is acceptable only because "
            "every engine in the platform is a reduced-order model that completes in seconds; it would "
            "not survive the substitution of a transport solve for the correlation-based neutronics. The "
            "strict typing configuration in `pyproject.toml` names three modules that do not exist in "
            "the checkout, `msr_em.conservation`, `msr_em.backends`, and `msr_em.store`, which records "
            "an intended direction rather than a present capability. The layering itself is enforced by "
            "convention and by review rather than by an import-graph test, so nothing mechanically "
            "prevents a future page from importing a solver directly."
        ),
    )


def _packages_table() -> Table:
    rows = [
        (
            "`msr_scope_v1`",
            "pydantic",
            "Design scope schema, catalogs of admissible choices, defaults, consistency rules, "
            "serialization. Independent of `msr_em`.",
        ),
        (
            "`msr_em.properties`",
            "PyYAML",
            "Material correlations, the citation registry, and the uncertainty-bearing value type. "
            "Imports nothing else in the platform.",
        ),
        (
            "`msr_em.numerics`",
            "numpy, scipy",
            "Implicit integrators for point kinetics and lumped thermal networks, and the inhour "
            "equation used as their analytic reference.",
        ),
        (
            "`msr_em.scenarios`",
            "`msr_scope_v1.catalogs`",
            "The single canonical scenario registry, shared by the supervisory, neutronics, and "
            "thermal-hydraulics engines.",
        ),
        (
            "`msr_em.models`",
            "pydantic, `msr_em.scenarios`",
            "Typed schema for the synthesized plant and for a simulation case, with referential "
            "integrity validated at construction.",
        ),
        (
            "`msr_em.topology`",
            "networkx",
            "Connectivity graph of the synthesized plant and the integrity checks over it.",
        ),
        (
            "`msr_em.synthesis`",
            "`msr_em.models`, `msr_scope_v1`",
            "Turns a validated scope into a plant design package: systems, components, interfaces, "
            "instruments, trips, and operating modes.",
        ),
        (
            "`msr_em.step3_engine`, `msr_em.step4_engine`",
            "`msr_em.properties`, `msr_em.models`",
            "Reduced-order neutronics and thermal hydraulics. Carry their own local implicit time steps.",
        ),
        (
            "`msr_em.simulation`, `msr_em.sensitivity`",
            "`msr_em.models`, `msr_em.scenarios`",
            "Supervisory control simulation and local sensitivity sweeps over the engines.",
        ),
        (
            "`msr_em.hazop`",
            "`msr_em.models`, `msr_em.properties`",
            "Guideword deviation study and event classification against the licensing framework "
            "[@Iec16] [@Nei19].",
        ),
        (
            "`msr_em.cad`",
            "build123d (optional)",
            "Parametric solid geometry and exchange-format export [@Iso20]. Reports itself unavailable "
            "rather than failing to import when the extra is absent.",
        ),
        (
            "`msr_em.vv`, `msr_em.status`, `msr_em.cli`",
            "pydantic, standard library",
            "Benchmark evidence records, the generated verification matrix, the machine-checked claim "
            "surface, and the command-line entry points.",
        ),
        (
            "`msr_em.report`",
            "`msr_em.properties`, `msr_em.scenarios`, `msr_em.hazop`",
            "This document. Compiles chapters to Office Open XML with native equations and generated "
            "tables.",
        ),
        (
            "`app.py`, `pages/`",
            "streamlit, plotly, matplotlib",
            "Presentation only. Holds no physics and no property data.",
        ),
    ]
    return Table(
        caption=(
            "Packages of the platform, the dependencies each introduces, and what each is responsible "
            "for. The ordering is the dependency order: no package in this table imports a package "
            "listed above it."
        ),
        header=[Cell("Package"), Cell("Introduces"), Cell("Responsibility")],
        rows=[[Cell(name), Cell(dependency), Cell(role)] for name, dependency, role in rows],
        label="ch04_packages",
        column_widths=[2500, 2000, 4860],
    )


def _data_models(out: Chapter) -> None:
    registry_count = len(list(properties.CITATIONS))
    out.add(
        Heading(2, "Typed data models and registries"),
        Paragraph(
            "Every object that crosses a layer boundary in the platform is a declared type rather than a "
            "dictionary. The scope is a pydantic model tree in `msr_scope_v1.models`, described in "
            "Chapter 5. The synthesized plant is a pydantic model tree in `msr_em.models`: "
            "`PlantDesignPackage` holds the systems, components, interfaces, instruments, trip logic, "
            "operating modes, and the thermal and neutronic parameter blocks, and `SimulationConfig` "
            "holds a single transient case. The material states returned by the property library are "
            "frozen slotted dataclasses rather than pydantic models, because they are constructed "
            "thousands of times inside a transient loop and validation there would be paid for on every "
            "call without buying anything that the load-time checks have not already established."
        ),
        Paragraph(
            "The reason for insisting on declared types is not tidiness. It is that a typed model can "
            "carry referential integrity, and a dictionary cannot. `SimulationConfig` validates that the "
            "scenario it names exists in the canonical registry and reports the available keys in the "
            "error when it does not, so a misspelled scenario fails at construction rather than "
            "producing a transient in which no event ever occurs. `PlantDesignPackage` validates that "
            "every interface endpoint names a component that exists, that every trip references an "
            "instrument that exists, and that component identifiers are unique, so a plant that is "
            "internally inconsistent cannot be handed to an engine. Those checks are cheap and they are "
            "performed once. The alternative is a run that completes and produces a plot of something "
            "other than what the analyst asked for, which is the specific failure mode the platform is "
            "organized to prevent."
        ),
        Paragraph(
            "Three registries follow the same pattern: a single immutable module-level collection, keyed "
            "lookup with an error that lists the valid keys, and a test that asserts the registry is the "
            "only definition of its subject. The citation registry `msr_em.properties.CITATIONS` holds "
            f"{registry_count} entries and is described in section 4.5. The scenario registry "
            "`msr_em.scenarios.REGISTRY` holds the canonical transient scenarios, each with an "
            "identifier, a display label, a category drawn from the scope catalogs, the engines that "
            "support it, and the applicable reactor families, and it exists because the same scenario "
            "was previously defined separately in the supervisory simulation, the neutronics engine, and "
            "the thermal-hydraulics engine, where the three definitions disagreed. The verification "
            "record store in `msr_em.vv` is the third and is described in section 4.9."
        ),
        Paragraph(
            "The registries are queried rather than duplicated. `msr_em.scenarios` exposes filtered "
            "views by engine, by category, and by reactor family, so a page that offers the analyst a "
            "scenario list is asking the registry which scenarios its engine supports rather than "
            "carrying a list of its own. This is the mechanism by which a scenario added in one place "
            "becomes available everywhere and cannot become available in one engine and not another."
        ),
        Paragraph(
            "What the data model layer is not adequate for. Validation establishes internal consistency, "
            "not physical reasonableness: a plant whose interfaces all resolve and whose components all "
            "exist can still describe a core that cannot be cooled, and nothing in the schema will say "
            "so. The bounds on individual fields are engineering plausibility limits rather than "
            "correlations, so a combination of individually admissible values can be jointly absurd. "
            "There is no versioning of the synthesized plant schema, so a design package serialized by "
            "one release is not guaranteed to load under the next; only the scope schema carries a "
            "version in its name. Finally, the models validate structure and not units. Field names "
            "carry the unit as a suffix by convention, which is a discipline rather than a check, and "
            "the platform has already been bitten once by the Celsius and kelvin ambiguity that "
            "convention failed to catch."
        ),
    )


def _property_library(out: Chapter) -> None:
    salt_count = len(properties.salt_names())
    solid_count = len(properties.solid_names())
    out.add(
        Heading(2, "The property library"),
        Paragraph(
            "The property library is the centrepiece of the framework, and the reason is visible in the "
            "history it was built to close. Before it existed, each engine carried its own inline "
            "material constants. The same salt specific heat appeared as 1.9, 1.8, and 1.65 kJ/(kg K) in "
            "three different modules, and nuclear graphite was modelled at approximately its "
            "room-temperature specific heat of 710 J/(kg K) while operating near 950 K, where the "
            "evaluated value is closer to 1730 J/(kg K). A factor of 2.4 on graphite specific heat is a "
            "factor of 2.4 on graphite thermal inertia, which goes directly into every decay heat "
            "ride-through result the platform produces. None of those numbers was wrong through "
            "carelessness. They were wrong because there was no single place for them to be right."
        ),
        Paragraph(
            f"`msr_em.properties` is now that place. It holds {salt_count} salts and {solid_count} "
            "structural solids, each defined in a YAML Ain't Markup Language (YAML) data file under "
            "`properties/data/`, and exposes two entry points: `salt(name, temperature_k)` and "
            "`solid(name, temperature_k)`. Both take kelvin. The legacy engines work in Celsius, and "
            "`celsius(temperature_c)` performs the conversion so that the ambiguity lives in exactly one "
            "function rather than in a scattered constant. Both return a frozen dataclass in which every "
            "field is an `UncertainValue`, so a caller who wants a bare floating-point number has to "
            "reach through `.value` and thereby make the discarding of provenance a visible act rather "
            "than the default one."
        ),
        Paragraph(
            "The data files describe each property as a named functional form plus coefficients, not as "
            "a Python expression. Three consequences follow, and all three were the reason for the "
            "choice. A YAML change is reviewable as a diff, and a reviewer can check a coefficient "
            "against the cited table without reading any Python. A form name is checkable, so a "
            "misspelled form is a load-time error rather than a wrong number. And the coefficients sit "
            "immediately beside the `source`, `sigma`, `T_range_k`, and `method` fields that qualify "
            "them, which is what prevents a number being added without the qualifications that make it "
            "usable."
        ),
    )
    _correlation_forms(out)
    _uncertain_values(out)
    _validity_ranges(out)
    _worked_property_example_section(out)
    out.add(
        Paragraph(
            "What the property library is not adequate for. It holds bulk thermophysical properties of "
            "clean salts and unirradiated solids at a single temperature, and it holds nothing else. "
            "There is no composition dependence: a salt is identified by name, not by a mole-fraction "
            "vector, so the change in properties as fuel burns and fission products accumulate is not "
            "represented. There is no redox or corrosion chemistry, no activity coefficient, and no "
            "speciation; those belong to an equilibrium thermochemistry code and are not duplicated "
            "here. Irradiation effects are absent, and the graphite thermal conductivity entry says so "
            "explicitly in its `method` field, which names the neglect of irradiation degradation as "
            "part of the record. Two-phase behaviour is absent, so the boiling points are carried only "
            "so that a margin check has a finite bound. Above all, the library is a lookup of "
            "correlations and not a predictive model: it can tell a caller what four published fits say "
            "about FLiBe, and it cannot tell the caller what a salt it has no entry for will do."
        ),
    )


def _correlation_forms(out: Chapter) -> None:
    out.add(
        Heading(3, "Correlation forms"),
        Paragraph(
            "Three functional forms cover every correlation shipped in the data files, and "
            "`parse_correlation` in `properties/correlations.py` rejects any other form name at load "
            "time. The first and most general is `power_series`, a scaled sum of arbitrary powers of "
            "absolute temperature, given as {eq:ch04_power_series}."
        ),
        Equation(
            latex=r"y(T) = s \sum_i c_i T^{p_i}",
            label="ch04_power_series",
            where=[
                (r"y(T)", "property value at temperature T, in the unit declared by the data file entry"),
                (r"s", "the `scale` multiplier, applied after summation, default 1"),
                (r"c_i", "coefficient of term i, the first element of each `terms` pair"),
                (r"p_i", "exponent of term i, the second element of each `terms` pair, which may be negative or non-integer"),
                (r"T", "absolute temperature in K"),
            ],
        ),
        Paragraph(
            "The `scale` factor exists so that a source's own fit can be transcribed verbatim and the "
            "unit conversion applied separately, where a reviewer can see it. The Butland and Maddison "
            "evaluation of graphite specific heat [@But73] is published in cal/(g K) and needs exponents "
            "from plus one down to minus four; in the data file it appears with its six published "
            "coefficients unchanged and `scale: 4184.0`, so the coefficients can be checked against the "
            "paper without any unit arithmetic. That single entry is why the `power_series` form supports "
            "negative exponents at all."
        ),
        Paragraph(
            "The second form is `arrhenius`, the standard description of molten salt dynamic viscosity, "
            "given as {eq:ch04_arrhenius}."
        ),
        Equation(
            latex=r"\mu(T) = s A \exp\left(\frac{T_a}{T}\right)",
            label="ch04_arrhenius",
            where=[
                (r"\mu(T)", "dynamic viscosity at temperature T, in Pa s"),
                (r"A", "the `prefactor` field of the data file entry"),
                (r"T_a", "the `activation_k` field, an activation temperature in K"),
                (r"s", "the `scale` multiplier, default 1"),
            ],
        ),
        Paragraph(
            "The third form is `exponential`, given as {eq:ch04_exponential}. It is not a physically "
            "motivated description of viscosity, and the library contains it for exactly one reason, "
            "which the module documents. The inherited chloride viscosity fit had this shape. "
            "Transcribing it exactly is strictly better than refitting it onto an Arrhenius form: a "
            "refit was attempted and introduced 55 percent error at the low end of the validity window, "
            "which would have added a conversion artefact indistinguishable, to a later reader, from a "
            "genuine disagreement about the salt. An exact transcription of a poorly founded number "
            "keeps the poor foundation visible and adds no new error of its own."
        ),
        Equation(
            latex=r"\mu(T) = s A \exp\left(b T\right)",
            label="ch04_exponential",
            where=[
                (r"\mu(T)", "dynamic viscosity at temperature T, in Pa s"),
                (r"A", "the `prefactor` field of the data file entry"),
                (r"b", "the `rate_per_k` field, an exponential rate in 1/K, negative for a viscosity that falls with temperature"),
                (r"s", "the `scale` multiplier, default 1"),
            ],
        ),
        Paragraph(
            "Each form also implements an analytic derivative, `Correlation.derivative`, in the same unit "
            "per kelvin. It has exactly one consumer, and that consumer is the reason it is analytic "
            "rather than a finite difference. Volumetric thermal expansion of a salt is not tabulated "
            "independently; it is computed from the same density coefficients that produce the density, "
            "as {eq:ch04_expansion}. Deriving it that way makes it impossible for the expansion "
            "coefficient and the density to disagree, which is a real failure mode when both are "
            "tabulated. A finite difference would work numerically but would introduce a step size that "
            "a reviewer would then have to audit, for no benefit on a fit whose derivative is known in "
            "closed form."
        ),
        Equation(
            latex=r"\beta(T) = -\frac{1}{\rho(T)} \frac{d\rho}{dT} = -\frac{s}{\rho(T)} \sum_i c_i p_i T^{p_i - 1}",
            label="ch04_expansion",
            where=[
                (r"\beta(T)", "volumetric thermal expansion coefficient at temperature T, in 1/K"),
                (r"\rho(T)", "density from the cited density correlation of the same salt, in kg/m3"),
                (r"c_i, p_i, s", "the coefficients, exponents, and scale of that density correlation"),
            ],
        ),
        Paragraph(
            "The Prandtl number is the second derived quantity, formed as {eq:ch04_prandtl} from the "
            "three cited correlations for the same salt. It is derived rather than tabulated for the same "
            "reason, and it is where the property uncertainties actually bite. The FLiNaK thermal "
            "conductivity literature disagrees by roughly a factor of two, so a FLiNaK Prandtl number "
            "quoted without a band is not a usable number at all. Kinematic viscosity is formed the same "
            "way from viscosity and density."
        ),
        Equation(
            latex=r"\mathrm{Pr} = \frac{c_p \mu}{k}",
            label="ch04_prandtl",
            where=[
                (r"\mathrm{Pr}", "Prandtl number, dimensionless"),
                (r"c_p", "specific heat capacity from the cited correlation, in J/(kg K)"),
                (r"\mu", "dynamic viscosity from the cited correlation, in Pa s"),
                (r"k", "thermal conductivity from the cited correlation, in W/(m K)"),
            ],
        ),
        Paragraph(
            "Both derived quantities are marked with internal citations so that they cannot be mistaken "
            "for measurements. The expansion coefficient carries the source key "
            "`derived_from_density_correlation` and the method string "
            "`analytic_derivative_of_the_cited_density_correlation`; the Prandtl number records that it "
            "is a product of cited correlations with the relative bands combined in quadrature. Section "
            "4.5 explains why that distinction is enforced in the type system rather than left to a "
            "comment."
        ),
        Paragraph(
            "What the correlation layer is not adequate for. Three forms are enough for the data "
            "currently shipped and are not enough in general: a tabulated property with no closed-form "
            "fit cannot be expressed, and neither can a piecewise correlation or one that depends on a "
            "second variable such as pressure or shear rate. The evaluator is scalar, so a vectorized "
            "call over an array of temperatures is a Python loop. There is no check that a correlation is "
            "physically monotonic or positive where it should be, so a badly transcribed coefficient set "
            "will be caught only by the non-finite guard or by a test."
        ),
    )


def _uncertain_values(out: Chapter) -> None:
    out.add(
        Heading(3, "The uncertain value type and its six fields"),
        Paragraph(
            "Every number that leaves the property library is an `UncertainValue`, a frozen dataclass of "
            "six fields defined in `properties/uncertainty.py`. The fields are not decoration. Each one "
            "exists to make a specific failure mode unrepresentable."
        ),
        *bullets(
            [
                "`value`, the evaluated magnitude in `unit`. This is the only field a careless caller "
                "wants, and it is deliberately not the object itself.",
                "`unit`, the unit string, in SI, for example `kg/m3` or `W/(m K)`. Carried on the value "
                "rather than documented in a docstring so that a mismatch is inspectable at runtime.",
                "`sigma`, the one-standard-deviation absolute uncertainty in the same unit, or nothing "
                "at all when no uncertainty has been established. The absence of a band is a distinct "
                "state from a band of zero, and the type keeps them distinct.",
                "`source`, either a key in the citation registry or a human-readable provenance string "
                "that names the document the number came from. Supplying `sigma` obliges the caller to "
                "supply `source`.",
                "`T_range_k`, the low and high bounds in kelvin over which the correlation that produced "
                "the value is valid, validated at construction to be increasing.",
                "`method`, a short machine-readable string recording how the number was obtained, for "
                "example `recommended_correlation`, `linear_fit_to_datasheet_table`, or "
                "`legacy_value_pending_mstdb_transcription`. This is the field that keeps a weakly "
                "founded value self-declaring.",
            ]
        ),
        Paragraph(
            "The constructor enforces one rule that deserves its own sentence: a non-empty `sigma` "
            "requires a non-empty `source`, and the error message says that an uncertainty without "
            "provenance is a fabricated error bar. The rule exists because the platform contained exactly "
            "that pattern. A Monte Carlo statistical estimator of the form one over the square root of "
            "the particle count was being reported as the uncertainty on a quantity that was in fact "
            "produced by deterministic interpolation in a branch table, where no such statistical error "
            "exists. The number looked like an uncertainty, was formatted like an uncertainty, and meant "
            "nothing. The validator rejects the construction rather than the presentation."
        ),
        Paragraph(
            "The type exposes `relative_sigma`, the quotient of `sigma` and the absolute value of "
            "`value`, returning nothing when either the band is absent or the value is zero. This is the "
            "quantity the data files actually declare, and the conversion between the two directions is "
            "the subject of the next paragraphs."
        ),
        Heading(3, "Fractional bands and their conversion to absolute bands"),
        Paragraph(
            "A data file entry declares either an absolute `sigma` or a fractional `relative_sigma`, and "
            "`Correlation.__post_init__` raises a load-time error if both are given, because a value "
            "carrying two different definitions of its own band is not a value. Almost every entry in "
            "the shipped data declares the fractional form, because that is how the sources quote their "
            "own confidence: a recommended correlation is said to be good to a few percent, a scattered "
            "measurement set to fifteen percent, an inherited unsourced number to thirty. The evaluator "
            "converts the fraction to an absolute band at each evaluation temperature by "
            "{eq:ch04_absolute_sigma}."
        ),
        Equation(
            latex=r"\sigma(T) = \sigma_{\mathrm{rel}} \left| y(T) \right|",
            label="ch04_absolute_sigma",
            where=[
                (r"\sigma(T)", "absolute one-standard-deviation band at temperature T, in the same unit as the property"),
                (r"\sigma_{\mathrm{rel}}", "the dimensionless `relative_sigma` field of the data file entry"),
                (r"y(T)", "the magnitude returned by the correlation at temperature T"),
            ],
        ),
        Paragraph(
            "The conversion has to happen at every evaluation rather than once at load time, and the "
            "reason is stated in a comment at the top of the salt data file: a percentage band on a "
            "temperature-dependent quantity is not a constant absolute band. The point is easiest to see "
            "on FLiBe density, whose recommended correlation [@Soh10] is linear in temperature with a "
            "declared fractional band of two percent. At 780 K the density is 2032 kg/m3 and two percent "
            "of it is 41 kg/m3. At 1000 K the density has fallen to 1925 kg/m3 and the same two percent "
            "is 38.5 kg/m3. The absolute band has changed by six percent across the window. For a "
            "property that varies more strongly the effect is larger: graphite specific heat rises from "
            "about 713 J/(kg K) at 300 K to about 1730 J/(kg K) at 950 K, so the three percent band "
            "attached to the Butland and Maddison evaluation [@But73] is 21 J/(kg K) at the bottom of the "
            "range and 52 J/(kg K) near the operating temperature."
        ),
        Paragraph(
            "Freezing the absolute band at one temperature would therefore overstate the confidence at "
            "one end of the window and understate it at the other, and would do so silently. Storing the "
            "fraction and converting on demand keeps the band consistent with the value it qualifies at "
            "every temperature, which is the only arrangement under which a downstream propagation is "
            "meaningful. {fig:ch04_uncertainty_band} shows the effect for one salt."
        ),
        Figure(
            caption=(
                "Fractional and absolute uncertainty bands on FLiBe density over the validity window of "
                "the cited correlation. The fractional band is constant by construction; the absolute "
                "band that it implies is not, which is why the conversion is performed at each "
                "evaluation temperature rather than once at load time."
            ),
            label="ch04_uncertainty_band",
            placeholder="Two-panel plot sharing a temperature axis from 773 K to 1000 K. Upper panel: "
            "FLiBe density from the cited linear correlation as a solid line, with a shaded plus or "
            "minus one sigma envelope, annotated with the absolute band in kg per cubic metre at each "
            "end of the window. Lower panel: the same band expressed as a fraction of the value, a "
            "horizontal line at 0.02, annotated 'declared relative_sigma, constant by declaration'. A "
            "caption note gives the two absolute values 41 and 38.5 kg per cubic metre.",
        ),
        Paragraph(
            "What the uncertain value type is not adequate for. It carries a single symmetric "
            "one-standard-deviation band and therefore cannot express an asymmetric band, a bound, a "
            "distribution shape, or a correlation with any other value. Nothing in the type records "
            "whether the band is an estimate of measurement scatter, of fit residual, of disagreement "
            "between sources, or of a reviewer's judgement, and those are not the same quantity even "
            "though they are stored in the same field. The band is attached to the property and not to "
            "the correlation coefficients, so the systematic effect of a fit being the wrong shape is "
            "outside what the type can represent. And the type enforces that a band has a source; it "
            "cannot enforce that the band is the right size."
        ),
    )


def _validity_ranges(out: Chapter) -> None:
    out.add(
        Heading(3, "Validity ranges and the range warning"),
        Paragraph(
            "Every correlation in the data files declares the temperature window over which its source "
            "fitted it, as the `T_range_k` pair, and that window travels with the value. The condition "
            "for a result to be an interpolation rather than an extrapolation is {eq:ch04_validity}, and "
            "the library checks it on every evaluation."
        ),
        Equation(
            latex=r"T_{\mathrm{low}} \leq T \leq T_{\mathrm{high}}",
            label="ch04_validity",
            where=[
                (r"T", "requested evaluation temperature in K"),
                (r"T_{\mathrm{low}}, T_{\mathrm{high}}", "the two elements of the `T_range_k` field of the data file entry, in K"),
            ],
        ),
        Paragraph(
            "When the condition fails, `UncertainValue.check_range` emits a `PropertyRangeWarning` whose "
            "text names the requested temperature, both bounds, and the source, and states that the value "
            "is an extrapolation. The value is still returned. That choice is deliberate and is "
            "documented: refusing to return a number would force every caller into exception handling "
            "more intrusive than the warning it is meant to prompt, and would convert a modelling "
            "judgement into a crash. The check runs after the value is constructed, so that the warning "
            "can name the source the number came from rather than just the material and property."
        ),
        Paragraph(
            "A warning that nobody reads is not a control, so `pyproject.toml` promotes "
            "`PropertyRangeWarning` to an error under pytest through the `filterwarnings` setting. The "
            "consequence is that no test in the suite can silently extrapolate a correlation. A test that "
            "means to extrapolate, to demonstrate the behaviour, wraps the call in an explicit assertion "
            "that the warning is raised. Engine code that legitimately operates outside a window passes "
            "`clamp_to_range=True`, and that is the third element of the design."
        ),
        Paragraph(
            "Clamping holds each correlation at the nearer edge of its window instead of evaluating "
            "outside it, and records the substitution in the returned `method` string with the requested "
            "temperature, the temperature actually used, and the reason. The case it exists for is a "
            "drain-down transient, which passes through temperatures far below any liquid salt fit; "
            "evaluating a linear density fit at 400 K would return a nonsensical and possibly negative "
            "density, and a negative density propagated into a mass flow calculation produces an answer "
            "that is wrong without looking wrong. Holding the value at the window edge is a defensible "
            "modelling choice, but only if it is stated, and the `method` field is where it is stated. "
            "Steady-state callers leave clamping off, so that an out-of-range request raises the warning "
            "and gets noticed."
        ),
        Paragraph(
            "{tab:ch04_validity} is generated from the live correlation objects. The window shown for "
            "each material is the intersection of the windows of all its properties, which is the range "
            "over which a complete state can be assembled without any extrapolation at all. It is "
            "narrower than any individual property window, sometimes considerably: FLiBe carries a "
            "density fit valid from 732 K, a viscosity fit from 750 K, and a conductivity fit from 773 K, "
            "so a complete FLiBe state is unqualified below 773 K even though its density is fine to the "
            "liquidus. The tabulation temperatures in the last column are the values the report uses "
            "whenever it needs to tabulate that material, chosen so that every generated property table "
            "in this document lies inside every window it draws on."
        ),
        _validity_table(),
        Paragraph(
            "The table also records the confidence flag each material carries in its data file. Two of "
            "the four salts are flagged `legacy_unverified`, and the reason is the subject of the next "
            "section. It is worth noting here that the flag is attached to the material rather than "
            "inferred from the sources of its individual properties, so it is a summary judgement and not "
            "a computed one."
        ),
        Paragraph(
            "What the validity range machinery is not adequate for. A declared window is a statement "
            "about where a source fitted its data, not a statement that the fit is accurate everywhere "
            "inside it, and the library treats the inside of a window as uniformly acceptable. "
            "Extrapolation is detected and reported but not quantified: the band on an extrapolated value "
            "is the same fractional band as an interpolated one, which is certainly optimistic and the "
            "library has no basis for saying by how much. Clamping preserves the ability to complete a "
            "run and does not preserve physical realism, since a drain-down that is clamped is being "
            "modelled with salt properties from a temperature the salt is not at. The intersection window "
            "in the table is computed by probing the correlations at a single interior temperature, so a "
            "material with a property that fails to evaluate there would be misreported."
        ),
    )


def _validity_table() -> Table:
    """Validity windows and tabulation temperatures read from the live correlation objects.

    Generated rather than transcribed because the windows are the intersection of the per-property
    windows declared in the YAML files, and a transcribed intersection would silently go stale the
    moment a coefficient set or a range was revised.
    """
    rows: list[list[Cell]] = []
    for name in properties.salt_names():
        low, high = tables.validity_range(name)
        temps = tables.tabulation_temperatures(name)
        state = properties.salt(name, float(temps[len(temps) // 2]))
        rows.append(
            [
                Cell(state.label),
                Cell("salt"),
                Cell(f"{low:.0f} to {high:.0f}", align="center"),
                Cell(", ".join(f"{value:.0f}" for value in temps), align="center"),
                Cell(state.confidence.replace("_", " ")),
            ]
        )
    for name in properties.solid_names():
        low, high = tables.validity_range(name, solid=True)
        temps = tables.tabulation_temperatures(name, solid=True)
        solid_state = properties.solid(name, float(temps[len(temps) // 2]))
        rows.append(
            [
                Cell(solid_state.label),
                Cell("solid"),
                Cell(f"{low:.0f} to {high:.0f}", align="center"),
                Cell(", ".join(f"{value:.0f}" for value in temps), align="center"),
                Cell(solid_state.confidence.replace("_", " ")),
            ]
        )
    return Table(
        caption=(
            "Temperature windows over which a complete material state can be assembled without "
            "extrapolating any of its correlations, with the tabulation temperatures this report uses "
            "for each material. Generated from the live correlation objects, so the window is the "
            "intersection of the windows declared by the individual properties rather than a "
            "transcription."
        ),
        header=[
            Cell("Material"),
            Cell("Class", align="center"),
            Cell("Window, K", align="center"),
            Cell("Tabulated at, K", align="center"),
            Cell("Confidence flag"),
        ],
        rows=rows,
        label="ch04_validity",
        column_widths=[2900, 800, 1400, 1800, 2460],
    )


def _worked_property_example() -> tuple[float, Table]:
    """FLiBe state at the middle tabulation temperature, generated from the live registry.

    The temperature is taken from ``tables.tabulation_temperatures`` rather than chosen by hand so
    that the evaluation is guaranteed to lie inside every FLiBe validity window and the build cannot
    emit a ``PropertyRangeWarning``.
    """
    temps = tables.tabulation_temperatures("flibe")
    temperature = float(temps[len(temps) // 2])
    return temperature, tables.salt_properties("flibe", temperature, label="ch04_flibe_state")


def _worked_property_example_section(out: Chapter) -> None:
    temperature, table = _worked_property_example()
    state = properties.salt("flibe", temperature)
    out.add(
        Heading(3, "A worked evaluation"),
        Paragraph(
            f"{{tab:ch04_flibe_state}} is the complete FLiBe state at {temperature:.0f} K, generated by "
            "calling the live library while this document was built. Nothing in it is transcribed. The "
            "temperature is not chosen by hand either: it is taken from the tabulation temperatures of "
            "{tab:ch04_validity}, so the evaluation is guaranteed to lie inside every FLiBe validity "
            "window and the build cannot emit a range warning."
        ),
        table,
        Paragraph(
            "Reading the table row by row shows what the library is for. Density and specific heat come "
            "from recommended correlations with narrow bands, two and three percent respectively "
            "[@Soh10] [@Rom17]. Viscosity carries twenty percent, which is the honest state of molten "
            "fluoride viscosity measurement. Thermal conductivity carries fifteen percent, and the data "
            f"file states that this is the scatter between measurements rather than a fit residual. The "
            f"Prandtl number at this temperature is {state.prandtl.value:.1f} with a band of "
            f"{state.prandtl.sigma:.1f}, which is {100.0 * (state.prandtl.relative_sigma or 0.0):.0f} "
            "percent: the specific heat, viscosity, and conductivity bands have combined in quadrature, "
            "and the result is dominated by the two wide ones. That number is the practical argument for "
            "the whole library. A heat transfer coefficient computed from a turbulent pipe correlation "
            "[@Gen76] scales roughly as the Prandtl number to the power two fifths, so a quarter-scale "
            "uncertainty on the Prandtl number is a ten percent uncertainty on the heat transfer "
            "coefficient before any geometric or flow uncertainty is considered."
        ),
        Paragraph(
            "The same call on the chloride salts returns a state whose every row cites an internal "
            "source. That is not a deficiency of the call; it is the library reporting the state of the "
            "data. A user who looks at a chloride result and a FLiBe result side by side can see from the "
            "source column alone that the two are not the same kind of answer, which is the whole purpose "
            "of carrying the source column at all."
        ),
    )
