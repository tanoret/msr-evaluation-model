"""The appendices.

Each appendix occupies its own Word section with its own footer carrying its letter, so the letters are
declared here and the footers are generated from them by :mod:`msr_em.report.package`.

The appendices hold the material that a reader consults rather than reads. Nomenclature, the full
property tables at several temperatures, the scenario catalogue, the generated hazard and operability
matrix, the verification test inventory, the claim surface, the default scope with the design package
synthesized from it, and the numerical method parameters. All of it is generated from the platform, so an
appendix cannot fall behind the code.
"""

from __future__ import annotations

import inspect
import pathlib
from collections.abc import Callable
from functools import lru_cache

from msr_scope_v1.defaults import build_default_scope
from msr_scope_v1.models import ScopeV1

from msr_em import properties, status
from msr_em.models import PlantDesignPackage
from msr_em.numerics import solve_lumped_thermal, solve_point_kinetics
from msr_em.report.content import tables
from msr_em.report.document import Appendix, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell
from msr_em.synthesis import synthesize_design

__all__ = ["BUILDERS"]


#: Number of temperatures tabulated per material. The temperatures themselves are derived from each
#: material's own correlation validity range, so no table in the appendix extrapolates.
_POINTS_PER_MATERIAL = 3

#: The legend symbols used in ``STATUS.md`` mapped to the words the report prints. The report prints
#: words because a symbol in a Word table carries no meaning for a reader working from a printed copy.
_SYMBOL_WORDS = {
    "\u2705": "verified",
    "\U0001f7e1": "partial",
    "\u26aa": "unvalidated",
    "\u274c": "absent",
}


@lru_cache(maxsize=1)
def _repository_root() -> pathlib.Path:
    """The checkout root, found by walking up until ``STATUS.md`` is next to ``src``."""
    for candidate in pathlib.Path(__file__).resolve().parents:
        if (candidate / "STATUS.md").is_file() and (candidate / "src").is_dir():
            return candidate
    raise FileNotFoundError("STATUS.md not found above the report content package")


@lru_cache(maxsize=1)
def _status_rows() -> tuple[status.StatusRow, ...]:
    """Every row of the claim surface, parsed from the file the continuous integration job checks."""
    return tuple(status.parse_status_file(_repository_root() / "STATUS.md"))


@lru_cache(maxsize=1)
def _default_scope() -> ScopeV1:
    """The validated default scope that appendix G tabulates."""
    return ScopeV1.model_validate(build_default_scope())


@lru_cache(maxsize=1)
def _design_package() -> PlantDesignPackage:
    """The design package synthesized from the default scope, built once per report build."""
    return synthesize_design(_default_scope())


def nomenclature() -> Appendix:
    out = Appendix("A", "Nomenclature")
    out.add(
        Paragraph(
            "Symbols are listed by the chapter that introduces them. A symbol that carries a different "
            "meaning in two chapters is listed twice, because renaming one of them to remove the clash "
            "would depart from the convention of the literature the chapter reviews."
        ),
        Heading(2, "Roman symbols"),
        _symbol_table(
            "roman",
            [
                ("A", "flow area", "m2"),
                ("c_p", "specific heat capacity at constant pressure", "J/(kg K)"),
                ("C_i", "concentration of delayed neutron precursor group i", "1/m3"),
                ("D_h", "hydraulic diameter", "m"),
                ("f", "Darcy friction factor", "dimensionless"),
                ("g", "acceleration of gravity", "m/s2"),
                ("h", "specific enthalpy", "J/kg"),
                ("k", "thermal conductivity", "W/(m K)"),
                ("k_{\\mathrm{eff}}", "effective multiplication factor", "dimensionless"),
                ("L", "length", "m"),
                ("\\dot m", "mass flow rate", "kg/s"),
                ("Nu", "Nusselt number", "dimensionless"),
                ("P", "reactor power", "W"),
                ("Pr", "Prandtl number", "dimensionless"),
                ("Re", "Reynolds number", "dimensionless"),
                ("t", "time", "s"),
                ("T", "temperature", "K"),
                ("U", "overall heat transfer coefficient", "W/(m2 K)"),
                ("v", "velocity", "m/s"),
                ("V", "volume", "m3"),
            ],
        ),
        Heading(2, "Greek symbols"),
        _symbol_table(
            "greek",
            [
                ("\\alpha", "reactivity coefficient", "1/K"),
                ("\\beta", "delayed neutron fraction", "dimensionless"),
                ("\\beta_{\\mathrm{eff}}", "effective delayed neutron fraction", "dimensionless"),
                ("\\Lambda", "prompt neutron generation time", "s"),
                ("\\lambda_i", "decay constant of precursor group i", "1/s"),
                ("\\mu", "dynamic viscosity", "Pa s"),
                ("\\nu", "kinematic viscosity", "m2/s"),
                ("\\rho", "reactivity", "dk/k"),
                ("\\rho_m", "mass density", "kg/m3"),
                ("\\tau_c", "core transit time", "s"),
                ("\\tau_l", "external loop transit time", "s"),
            ],
        ),
        Heading(2, "Subscripts"),
        _symbol_table(
            "subscripts",
            [
                ("c", "core", ""),
                ("eff", "effective", ""),
                ("f", "fuel salt", ""),
                ("i", "delayed neutron precursor group index", ""),
                ("in", "inlet", ""),
                ("l", "external loop", ""),
                ("out", "outlet", ""),
                ("s", "secondary or coolant salt", ""),
                ("w", "wall", ""),
            ],
        ),
    )
    return out


def _symbol_table(label: str, entries: list[tuple[str, str, str]]) -> Table:
    return Table(
        caption=f"Nomenclature, {label} symbols.",
        header=[Cell("Symbol", align="center"), Cell("Meaning"), Cell("Unit", align="center")],
        rows=[
            [Cell(f"${symbol}$", align="center"), Cell(meaning), Cell(unit or "n/a", align="center")]
            for symbol, meaning, unit in entries
        ],
        label=f"nomenclature_{label}",
        column_widths=[1600, 5760, 2000],
    )


def property_tables() -> Appendix:
    out = Appendix("B", "Thermophysical Property Tables")
    out.add(
        Paragraph(
            "Every value in this appendix is produced by evaluating the platform's property registry, so "
            "the tables cannot disagree with the numbers the models use. Each entry carries one standard "
            "deviation, the temperature range over which its correlation is stated to apply, and its "
            "source."
        ),
        Paragraph(
            "The temperatures are not the same for every material. Each material is tabulated at three "
            "points inside the intersection of the validity ranges of its own correlations, so that no "
            "table in this appendix reports an extrapolated value. The ranges differ substantially. The "
            "FLiBe correlation set is stated from 773 K, while the FLiNaK set used here is stated only "
            "from 940 K, so a single common temperature would extrapolate one of them. The range used for "
            "each material is stated in the prose that introduces it."
        ),
    )
    for name in properties.salt_names():
        state = properties.salt(name, sum(tables.validity_range(name)) / 2)
        low, high = tables.validity_range(name)
        out.add(
            Heading(2, state.label),
            Paragraph(
                f"Every correlation reported for {state.label} is stated to apply between {low:.0f} K and "
                f"{high:.0f} K, and the three tables below evaluate it inside that window. The salt melts "
                f"at {state.melting_point_k:.0f} K and boils at {state.boiling_point_k:.0f} K."
            ),
        )
        for temperature in tables.tabulation_temperatures(name, count=_POINTS_PER_MATERIAL):
            out.add(tables.salt_properties(name, temperature, label=f"app_salt_{name}_{int(temperature)}"))
    for name in properties.solid_names():
        low, high = tables.validity_range(name, solid=True)
        state = properties.solid(name, (low + high) / 2)
        out.add(
            Heading(2, state.label),
            Paragraph(
                f"The correlations reported for {state.label} are stated to apply between {low:.0f} K and "
                f"{high:.0f} K. Properties the registry does not define for this material are omitted from "
                f"the tables rather than reported as zero."
            ),
        )
        for temperature in tables.tabulation_temperatures(name, solid=True, count=_POINTS_PER_MATERIAL):
            out.add(tables.solid_properties(name, temperature, label=f"app_solid_{name}_{int(temperature)}"))
    return out


def scenario_catalogue() -> Appendix:
    out = Appendix("C", "Scenario Catalogue")
    out.add(
        Paragraph(
            "The transient scenarios the platform can run, read from the scenario registry. The registry "
            "is the single definition of what the application offers, so this appendix cannot list a "
            "scenario the engine does not implement or omit one it does."
        ),
        Paragraph(
            "A frequency reported as not assigned means that no cited initiating event frequency has been "
            "entered for that scenario. It does not mean the frequency is negligible. A scenario without a "
            "frequency cannot be classified into a licensing basis event band, and Chapter 11 states which "
            "scenarios that affects."
        ),
        tables.scenario_catalogue(label="app_scenarios"),
    )
    return out


def hazop_matrix() -> Appendix:
    out = Appendix("D", "Hazard and Operability Matrix")
    out.add(
        Paragraph(
            "The guideword and parameter pairing that defines the scope of the study, and the frequency "
            "bands used to classify each deviation. The full deviation matrix is exported as a separate "
            "comma-separated file rather than reproduced here, because it runs to several hundred rows and "
            "is intended to be read in a spreadsheet. Section 11.6 describes the export."
        ),
        tables.hazop_guidewords(label="app_guidewords"),
        tables.frequency_bands(label="app_frequency_bands"),
    )
    return out


def verification_inventory() -> Appendix:
    """Appendix E. Every pytest node identifier the claim surface cites, grouped by test module."""
    out = Appendix("E", "Verification Test Inventory")
    rows = _status_rows()
    cited: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        for node_id in row.node_ids:
            module = node_id.split("::", 1)[0]
            test_name = node_id.split("::", 1)[1] if "::" in node_id else node_id
            cited.setdefault(module, []).append((test_name, row.capability))
    total_nodes = sum(len(items) for items in cited.values())
    out.add(
        Paragraph(
            f"The claim surface cites {total_nodes} pytest node identifiers across {len(cited)} test "
            "modules. This appendix lists every one of them with the capability it demonstrates. The list "
            "is generated by parsing the same file the continuous integration job parses, so a test that "
            "is renamed appears here under its new name on the next report build and a test that is "
            "deleted disappears from both the report and the claim surface at once."
        ),
        Paragraph(
            "The job that enforces this is described in section 4.9. It collects the node identifiers "
            "below, runs them, and fails if any is missing, skipped, or failing. The consequence is that "
            "the word verified in this report is not an editorial judgement. It is the state of a process "
            "that ran."
        ),
    )
    for module in sorted(cited):
        items = sorted(set(cited[module]))
        out.add(
            Heading(2, module),
            Paragraph(
                f"{len(items)} cited tests in `{module}`."
                if len(items) != 1
                else f"One cited test in `{module}`."
            ),
            Table(
                caption=f"Cited tests in {module}.",
                header=[Cell("Test", bold=True), Cell("Capability demonstrated", bold=True)],
                rows=[[Cell(name), Cell(capability)] for name, capability in items],
                label=f"appE_{module.replace('/', '_').replace('.', '_')}",
                column_widths=[3900, 5460],
            ),
        )
    return out


def claim_surface() -> Appendix:
    """Appendix F. The full claim surface, reproduced by section with its verification levels."""
    out = Appendix("F", "Claim Surface")
    rows = _status_rows()
    counts: dict[str, int] = {}
    for row in rows:
        counts[_SYMBOL_WORDS.get(row.symbol, "unclassified")] = (
            counts.get(_SYMBOL_WORDS.get(row.symbol, "unclassified"), 0) + 1
        )
    sections: dict[str, list[status.StatusRow]] = {}
    for row in rows:
        sections.setdefault(row.section, []).append(row)
    out.add(
        Paragraph(
            f"The claim surface holds {len(rows)} capability rows in {len(sections)} sections. Of those, "
            f"{counts.get('verified', 0)} are verified by a passing test, {counts.get('partial', 0)} are "
            f"partial, {counts.get('unvalidated', 0)} are implemented but unvalidated, and "
            f"{counts.get('absent', 0)} are absent. An absent row is a capability the platform does not "
            "have and does not claim; it is listed so that the reader does not have to infer its absence "
            "from silence."
        ),
        Paragraph(
            "The file is the single place a claim about this platform may be made. Chapter 12 generates "
            "its verification matrix from these rows rather than maintaining a second copy, and the "
            "sections below reproduce them in full so that the report is self-contained for a reader "
            "without the repository."
        ),
        _legend_table(),
    )
    for section in sections:
        members = sections[section]
        verified = sum(1 for row in members if _SYMBOL_WORDS.get(row.symbol) == "verified")
        out.add(
            Heading(2, _plain(section)),
            Paragraph(
                f"{verified} of {len(members)} rows in this section are verified by a passing test."
            ),
            Table(
                caption=f"Claim surface, {_plain(section)}.",
                header=[
                    Cell("Capability", bold=True),
                    Cell("Level", bold=True, align="center"),
                    Cell("Evidence", bold=True),
                ],
                rows=[
                    [
                        Cell(row.capability),
                        Cell(_level_text(row), align="center"),
                        Cell(_plain(row.evidence) or "none"),
                    ]
                    for row in members
                ],
                label=f"appF_{_slug(section)}",
                column_widths=[3500, 1360, 4500],
            ),
        )
    return out


def _legend_table() -> Table:
    return Table(
        caption="Verification levels used in the claim surface.",
        header=[Cell("Level", bold=True), Cell("Meaning", bold=True)],
        rows=[
            [
                Cell("verified, unit"),
                Cell("A unit test exercises the quantity directly and is cited by node identifier."),
            ],
            [
                Cell("verified, integration"),
                Cell("An integration test exercises the quantity through the assembled workflow."),
            ],
            [
                Cell("verified, benchmark"),
                Cell("The quantity reproduces a published result within a stated tolerance."),
            ],
            [
                Cell("partial"),
                Cell("Part of the capability is verified and the remainder is not. The row says which."),
            ],
            [
                Cell("unvalidated"),
                Cell("The capability is implemented and exercised, but no test checks its value."),
            ],
            [
                Cell("absent"),
                Cell("The capability is not implemented. It is listed so the gap is explicit."),
            ],
        ],
        label="appF_legend",
        column_widths=[2700, 6660],
    )


def _level_text(row: status.StatusRow) -> str:
    """The verification level as words, with the qualifier the status text carries."""
    word = _SYMBOL_WORDS.get(row.symbol, "unclassified")
    qualifier = _plain(row.status_text)
    for symbol in _SYMBOL_WORDS:
        qualifier = qualifier.replace(symbol, "")
    qualifier = qualifier.strip()
    if qualifier and qualifier != word:
        return f"{word}, {qualifier}"
    return word


def _plain(text: str) -> str:
    """Markdown backticks removed. The report styles code with its own run properties."""
    return text.replace("`", "").strip()


def _slug(text: str) -> str:
    return "".join(char if char.isalnum() else "_" for char in _plain(text)).strip("_").lower()[:40]


def default_package() -> Appendix:
    """Appendix G. The default scope field by field, and the design package synthesized from it."""
    out = Appendix("G", "Default Scope and Synthesized Design Package")
    scope = _default_scope()
    package = _design_package()
    out.add(
        Paragraph(
            "This appendix records the input and the output of one synthesis run in full, so that every "
            "worked example in the report can be reproduced from a single starting point. The input is the "
            "default scope returned by `msr_scope_v1.defaults.build_default_scope`, validated against "
            "`ScopeV1`. The output is the `PlantDesignPackage` that `msr_em.synthesis.synthesize_design` "
            "returns when given that scope."
        ),
        Paragraph(
            f"The package holds {len(package.systems)} systems, {len(package.components)} tagged "
            f"components, {len(package.interfaces)} interfaces between them, {len(package.instruments)} "
            f"instruments, {len(package.control_loops)} control loops, {len(package.trips)} protective "
            f"trips, and {len(package.modes)} operating modes. Each element carries a basis record naming "
            "the source that fixed it, and the basis records are what make the design auditable rather "
            "than merely plausible."
        ),
        Heading(2, "Scope fields"),
        Paragraph(
            "Every field of the validated scope, with the value the default carries. A field whose value "
            "is not set is reported as not specified rather than as a zero or an empty string, because "
            "the two mean different things to the synthesis engine."
        ),
        _scope_field_table(scope),
        Heading(2, "Systems"),
        Paragraph(
            f"The {len(package.systems)} systems the synthesis engine declares for this scope. A system "
            "marked as required cannot be removed without invalidating the architecture."
        ),
        _system_table(package),
        Heading(2, "Components"),
        Paragraph(
            "Each tagged component with the system it belongs to, its material, and its design "
            "conditions. Design temperatures are reported in kelvin, converted from the Celsius values "
            "the engine stores."
        ),
        _component_table(package),
        Heading(2, "Protective trips"),
        Paragraph(
            f"The {len(package.trips)} trips the synthesis engine assigns to this architecture. Chapter 9 "
            "drives these in transient simulations and chapter 11 credits them as safeguards in the "
            "hazard analysis."
        ),
        _trip_table(package),
        Heading(2, "Design assumptions"),
        Paragraph(
            f"The {len(package.design_assumptions)} assumptions the engine recorded while sizing this "
            "design. They are carried in the package rather than in a separate document so that an "
            "assumption cannot be lost between the sizing calculation and the review of it."
        ),
        _assumption_table(package),
    )
    return out


def _scope_field_table(scope: ScopeV1) -> Table:
    rows = []
    for name in type(scope).model_fields:
        value = getattr(scope, name)
        if value is None or value == "" or value == [] or value == {}:
            shown = "not specified"
        elif isinstance(value, (list, tuple)):
            shown = ", ".join(str(item) for item in value) if value else "not specified"
        elif isinstance(value, dict):
            shown = ", ".join(f"{key}: {item}" for key, item in value.items())
        else:
            shown = str(value)
        rows.append([Cell(name), Cell(shown[:300])])
    return Table(
        caption="Default scope, every field and its value.",
        header=[Cell("Field", bold=True), Cell("Value", bold=True)],
        rows=rows,
        label="appG_scope_fields",
        column_widths=[3200, 6160],
    )


def _system_table(package: PlantDesignPackage) -> Table:
    return Table(
        caption="Systems declared for the default scope.",
        header=[
            Cell("Identifier", bold=True),
            Cell("Name", bold=True),
            Cell("Category", bold=True),
            Cell("Required", bold=True, align="center"),
        ],
        rows=[
            [
                Cell(system.system_id),
                Cell(system.name),
                Cell(system.category),
                Cell("yes" if system.required else "no", align="center"),
            ]
            for system in package.systems
        ],
        label="appG_systems",
        column_widths=[2100, 2900, 2900, 1460],
    )


def _component_table(package: PlantDesignPackage) -> Table:
    rows = []
    for component in package.components:
        temperature = (
            f"{component.design_temperature_c + 273.15:.0f}"
            if component.design_temperature_c is not None
            else "n/a"
        )
        pressure = (
            f"{component.design_pressure_bar_g:.1f}"
            if component.design_pressure_bar_g is not None
            else "n/a"
        )
        rows.append(
            [
                Cell(component.tag),
                Cell(component.name),
                Cell(component.material or "not assigned"),
                Cell(temperature, align="center"),
                Cell(pressure, align="center"),
            ]
        )
    return Table(
        caption="Tagged components, with design temperature in kelvin and design pressure in bar gauge.",
        header=[
            Cell("Tag", bold=True),
            Cell("Name", bold=True),
            Cell("Material", bold=True),
            Cell("T, K", bold=True, align="center"),
            Cell("p, bar g", bold=True, align="center"),
        ],
        rows=rows,
        label="appG_components",
        column_widths=[1100, 2700, 2700, 1400, 1460],
    )


def _trip_table(package: PlantDesignPackage) -> Table:
    fields = type(package.trips[0]).model_fields
    name_field = "name" if "name" in fields else next(iter(fields))
    rows = []
    for trip in package.trips:
        label = str(getattr(trip, name_field, ""))
        detail = " ".join(
            str(getattr(trip, key))
            for key in ("setpoint", "signal", "description", "action")
            if key in fields and getattr(trip, key) is not None
        )
        rows.append([Cell(label), Cell(detail[:320] or "no detail recorded")])
    return Table(
        caption="Protective trips assigned to the default architecture.",
        header=[Cell("Trip", bold=True), Cell("Basis recorded by the engine", bold=True)],
        rows=rows,
        label="appG_trips",
        column_widths=[3000, 6360],
    )


def _assumption_table(package: PlantDesignPackage) -> Table:
    rows = []
    for index, assumption in enumerate(package.design_assumptions, start=1):
        text = assumption if isinstance(assumption, str) else str(assumption)
        rows.append([Cell(str(index), align="center"), Cell(text[:400])])
    return Table(
        caption="Design assumptions recorded during synthesis.",
        header=[Cell("Number", bold=True, align="center"), Cell("Assumption", bold=True)],
        rows=rows,
        label="appG_assumptions",
        column_widths=[1200, 8160],
    )


def numerical_parameters() -> Appendix:
    """Appendix H. The solver settings the platform runs with, read from the function signatures."""
    out = Appendix("H", "Numerical Method Parameters")
    out.add(
        Paragraph(
            "The tolerances and output settings below are the defaults of the integrator entry points in "
            "`msr_em.numerics`. They are read from the function signatures at report build time rather "
            "than transcribed, so a change to a default changes this appendix on the next build. A caller "
            "that overrides a default does so explicitly, and chapter 9 states where the transient driver "
            "does that."
        ),
        Paragraph(
            "Both entry points wrap an adaptive Runge-Kutta integrator from SciPy. The relative and "
            "absolute tolerances control the local error the step controller accepts. The point kinetics "
            "solver runs at a tighter tolerance than the thermal solver because the prompt neutron "
            "generation time is several orders of magnitude shorter than the shortest thermal time "
            "constant in the loop, and a loose tolerance there shows up as spurious drift in the "
            "asymptotic period. Section 4.8 gives the convergence study behind the choice."
        ),
        Heading(2, "Point kinetics integrator"),
        Paragraph(
            "Defaults of `msr_em.numerics.solve_point_kinetics`. The precursor state is carried at the "
            "same tolerance as the power, so a group with a long decay constant does not accumulate "
            "integration error over a long run."
        ),
        _signature_table(solve_point_kinetics, "appH_point_kinetics", "solve_point_kinetics"),
        Heading(2, "Lumped thermal integrator"),
        Paragraph(
            "Defaults of `msr_em.numerics.solve_lumped_thermal`. Capacities are given in megajoules per "
            "degree and conductances in megawatts per degree, so the state vector is in temperature units "
            "and the absolute tolerance is a temperature."
        ),
        _signature_table(solve_lumped_thermal, "appH_thermal", "solve_lumped_thermal"),
        Heading(2, "Inhour solution"),
        Paragraph(
            "The inhour equation is solved by bracketing and bisection rather than by Newton iteration, "
            "because the function has a pole at each negative decay constant and a Newton step can cross "
            "one. The bracket is chosen inside the interval between adjacent poles, which makes the root "
            "unique on the bracket and the bisection unconditionally convergent. The round trip from "
            "reactivity to asymptotic period and back is held by "
            "`tests/test_numerics.py::test_inhour_round_trip`."
        ),
    )
    return out


def _signature_table(function: Callable[..., object], label: str, name: str) -> Table:
    """Keyword parameters of an integrator entry point, with their defaults and their meaning."""
    meanings = {
        "rtol": "relative local error tolerance passed to the step controller",
        "atol": "absolute local error tolerance passed to the step controller",
        "n_output": "number of points in the returned solution, uniformly spaced in time",
        "max_step_s": "largest step the controller may take, in seconds",
        "t_start_s": "start of the integration interval, in seconds",
        "initial_power_frac": "initial power as a fraction of the steady value",
        "initial_precursors": "initial precursor concentrations, equilibrium values when not given",
    }
    rows = []
    for parameter in inspect.signature(function).parameters.values():
        if parameter.default is inspect.Parameter.empty:
            continue
        default = parameter.default
        shown = "equilibrium" if default is None and parameter.name == "initial_precursors" else str(default)
        if default is None and parameter.name != "initial_precursors":
            shown = "unbounded"
        rows.append(
            [
                Cell(parameter.name),
                Cell(shown, align="center"),
                Cell(meanings.get(parameter.name, "see the function docstring")),
            ]
        )
    return Table(
        caption=f"Default numerical parameters of {name}.",
        header=[
            Cell("Parameter", bold=True),
            Cell("Default", bold=True, align="center"),
            Cell("Meaning", bold=True),
        ],
        rows=rows,
        label=label,
        column_widths=[2400, 1700, 5260],
    )


#: The appendices in order. The letters come from the :class:`Appendix` objects these return.
BUILDERS: list[Callable[[], Appendix]] = [
    nomenclature,
    property_tables,
    scenario_catalogue,
    hazop_matrix,
    verification_inventory,
    claim_surface,
    default_package,
    numerical_parameters,
]
