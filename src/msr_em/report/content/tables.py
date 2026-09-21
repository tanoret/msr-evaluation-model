"""Tables generated from the platform rather than typed into the report.

Why
---
Most of what a design report has to state is a number the code already holds. A salt density at the core
outlet temperature, the delayed neutron group constants, the frequency band boundaries used to classify a
licensing basis event, the list of scenarios the transient engine can run. Typed into prose, each of
those becomes a second copy that starts drifting from the first as soon as either changes, and no test
and no reviewer will notice. Generated from the objects, the number in the report is the number the
platform computed, and changing the code changes the report on the next build.

The cost of this is that a table can only report what the code exposes. Where a table would be more
readable with a value the code does not hold, the value is not invented. It is left out and the omission
is stated in the surrounding prose.

Uncertainty and provenance
--------------------------
Property values carry a standard deviation, a source, and a temperature range of validity. All three are
reported, because a density with no range is not a usable engineering number and a density with no source
is not an auditable one.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

from msr_em import hazop, properties
from msr_em.properties import UncertainValue
from msr_em.report.document import Table
from msr_em.report.ooxml import Cell
from msr_em.scenarios import REGISTRY

__all__ = [
    "cad_primitives",
    "delayed_neutron_groups",
    "frequency_bands",
    "hazop_guidewords",
    "primary_loop_membership",
    "salt_properties",
    "salt_uncertainty_bands",
    "scenario_catalogue",
    "sizing_assumptions",
    "solid_properties",
    "tabulation_temperatures",
    "tessellation_scaling",
    "topology_graph_attributes",
    "topology_scale",
    "uncertain_parameter_set",
    "validity_range",
]


def _significant(value: float, digits: int = 4) -> str:
    """Format a number for a report table.

    Engineering notation is used outside the range where a decimal reads naturally, because a table of
    kinematic viscosities written as decimals is a column of leading zeros.
    """
    if value == 0:
        return "0"
    magnitude = abs(value)
    if 1e-3 <= magnitude < 1e5:
        return f"{value:.{digits}g}"
    return f"{value:.{digits - 1}e}".replace("e-0", "e-").replace("e+0", "e+")


def _with_sigma(quantity: UncertainValue) -> str:
    """``value ± sigma`` where a standard deviation is known, and the value alone where it is not."""
    if quantity.sigma is None:
        return _significant(quantity.value)
    return f"{_significant(quantity.value)} ± {_significant(quantity.sigma, 2)}"


def _range_of(quantity: UncertainValue) -> str:
    bounds = getattr(quantity, "T_range_k", None)
    if not bounds:
        return "not stated"
    low, high = bounds
    return f"{low:.0f} to {high:.0f}"


def _shorten(source: str, limit: int = 58) -> str:
    """Trim a source string to a table column width, cutting at a word boundary."""
    if len(source) <= limit:
        return source
    return source[: source.rfind(" ", 0, limit)] + "..."


# --------------------------------------------------------------------------- #
# Thermophysical properties
# --------------------------------------------------------------------------- #

#: The property attributes reported for a salt, with the symbol used for each in the prose.
_SALT_PROPERTIES: tuple[tuple[str, str], ...] = (
    ("density", "Density"),
    ("cp", "Specific heat capacity"),
    ("thermal_conductivity", "Thermal conductivity"),
    ("viscosity", "Dynamic viscosity"),
    ("kinematic_viscosity", "Kinematic viscosity"),
    ("thermal_expansion", "Volumetric thermal expansion"),
    ("prandtl", "Prandtl number"),
)


def validity_range(name: str, *, solid: bool = False) -> tuple[float, float]:
    """The temperature window inside which every reported correlation for a material is stated to apply.

    The intersection is taken, not the union. A table is only free of extrapolation at a temperature that
    is inside every correlation it evaluates, and the correlations for one salt do not share a range. The
    FLiNaK set is stated from 940 K to 1170 K while the FLiBe set starts at 773 K, so a single temperature
    cannot serve both without extrapolating one of them.
    """
    probe = 950.0
    state = properties.solid(name, probe) if solid else properties.salt(name, probe)
    attributes = _SOLID_PROPERTIES if solid else _SALT_PROPERTIES
    lows: list[float] = []
    highs: list[float] = []
    for attribute, _ in attributes:
        quantity = getattr(state, attribute, None)
        bounds = getattr(quantity, "T_range_k", None) if quantity is not None else None
        if bounds:
            lows.append(bounds[0])
            highs.append(bounds[1])
    if not lows:
        raise ValueError(f"no correlation for {name!r} states a temperature range")
    return max(lows), min(highs)


def tabulation_temperatures(name: str, *, solid: bool = False, count: int = 3) -> tuple[float, ...]:
    """Evenly spaced temperatures inside a material's own validity range, rounded to 10 K.

    Derived from the range rather than fixed, so that no table in the report extrapolates a correlation.
    Extrapolation is not forbidden by the property library, which warns and returns a value, but a table
    of extrapolated numbers presented without comment is the kind of thing a reader takes at face value.
    """
    low, high = validity_range(name, solid=solid)
    # Round the endpoints inward, not to nearest. Rounding 773 K to the nearest 10 gives 770 K, which is
    # outside the range, and the whole point of deriving the temperatures is to stay inside it.
    first = math.ceil(low / 10) * 10
    last = math.floor(high / 10) * 10
    if count == 1 or first >= last:
        return (round((first + last) / 20) * 10,)
    step = (last - first) / (count - 1)
    return tuple(first + round(step * index / 10) * 10 for index in range(count - 1)) + (last,)


def salt_properties(name: str, temperature_k: float, *, label: str | None = None) -> Table:
    """Every property of one salt at one temperature, with uncertainty, range, and source.

    The temperature is stated in the caption rather than left implicit, because every value in the table
    is a correlation evaluated at that point and none of them is a constant.
    """
    state = properties.salt(name, temperature_k)
    rows: list[list[Cell]] = []
    for attribute, description in _SALT_PROPERTIES:
        quantity: UncertainValue = getattr(state, attribute)
        rows.append(
            [
                Cell(description),
                Cell(_with_sigma(quantity), align="center"),
                Cell(quantity.unit, align="center"),
                Cell(_range_of(quantity), align="center"),
                Cell(_shorten(quantity.source)),
            ]
        )
    rows.append(
        [
            Cell("Melting point"),
            Cell(_significant(state.melting_point_k), align="center"),
            Cell("K", align="center"),
            Cell("n/a", align="center"),
            Cell("phase boundary from the same source as the density"),
        ]
    )
    rows.append(
        [
            Cell("Boiling point"),
            Cell(_significant(state.boiling_point_k), align="center"),
            Cell("K", align="center"),
            Cell("n/a", align="center"),
            Cell("phase boundary from the same source as the density"),
        ]
    )
    return Table(
        caption=(
            f"Thermophysical properties of {state.label} at {temperature_k:.0f} K, with one standard "
            f"deviation, the temperature range over which the correlation is stated to apply, and the "
            f"source of each value."
        ),
        header=[
            Cell("Property"),
            Cell("Value", align="center"),
            Cell("Unit", align="center"),
            Cell("Valid range (K)", align="center"),
            Cell("Source"),
        ],
        rows=rows,
        label=label or f"salt_{name}",
        column_widths=[2200, 1900, 1100, 1500, 2660],
    )


#: Solid property attributes, which differ from the salt set because a solid has no viscosity.
_SOLID_PROPERTIES: tuple[tuple[str, str], ...] = (
    ("density", "Density"),
    ("cp", "Specific heat capacity"),
    ("thermal_conductivity", "Thermal conductivity"),
    ("thermal_expansion", "Linear thermal expansion"),
    ("youngs_modulus", "Young's modulus"),
    ("allowable_stress", "Allowable stress"),
)


def solid_properties(name: str, temperature_k: float, *, label: str | None = None) -> Table:
    """The properties of one structural material at one temperature.

    Attributes the material does not define are omitted rather than reported as zero. Graphite has no
    ASME allowable stress in the platform's registry, and reporting one would be an invention.
    """
    state = properties.solid(name, temperature_k)
    rows: list[list[Cell]] = []
    for attribute, description in _SOLID_PROPERTIES:
        quantity = getattr(state, attribute, None)
        if quantity is None:
            continue
        rows.append(
            [
                Cell(description),
                Cell(_with_sigma(quantity), align="center"),
                Cell(quantity.unit, align="center"),
                Cell(_range_of(quantity), align="center"),
                Cell(_shorten(quantity.source)),
            ]
        )
    return Table(
        caption=(
            f"Properties of {state.label} at {temperature_k:.0f} K. Attributes the registry does not "
            f"define for this material are omitted rather than defaulted."
        ),
        header=[
            Cell("Property"),
            Cell("Value", align="center"),
            Cell("Unit", align="center"),
            Cell("Valid range (K)", align="center"),
            Cell("Source"),
        ],
        rows=rows,
        label=label or f"solid_{name}",
        column_widths=[2200, 1900, 1100, 1500, 2660],
    )


def salt_uncertainty_bands(*, names: Iterable[str] | None = None, label: str = "salt_uncertainty") -> Table:
    """The fractional one-sigma band on every salt property, side by side across the salts.

    The per-salt property tables report an absolute sigma next to a value, which is the right form for
    reading one number. It is the wrong form for judging the uncertainty input to a propagation, because
    a band of 0.10 W/(m K) means nothing until it is divided by the conductivity. This table reports the
    fractional band instead, so that the four salts can be compared in one column of figures and so that
    the salts whose bands are wide enough to cover an unsourced legacy value are visible as such.

    Each salt is evaluated at the midpoint of its own validity window rather than at a shared
    temperature, because the windows do not overlap enough for one temperature to serve all four without
    extrapolating. The bands on the primitive properties are constants in the registry and do not depend
    on the temperature; the bands on the derived properties do, because they are assembled from the
    primitive bands at the evaluation point.
    """
    wanted = tuple(names) if names is not None else tuple(properties.salt_names())
    temperatures = {name: tabulation_temperatures(name)[1] for name in wanted}
    states = {name: properties.salt(name, temperatures[name]) for name in wanted}

    rows: list[list[Cell]] = []
    for attribute, description in _SALT_PROPERTIES:
        cells = [Cell(description)]
        for name in wanted:
            quantity: UncertainValue = getattr(states[name], attribute)
            relative = quantity.relative_sigma
            cells.append(Cell("not established" if relative is None else f"{relative * 100:.1f} %", align="center"))
        rows.append(cells)
    rows.append(
        [Cell("Confidence class recorded for the salt")]
        + [Cell(states[name].confidence.replace("_", " "), align="center") for name in wanted]
    )
    # The recorded method is an identifier with underscores and no spaces, and `_shorten` cuts at a word
    # boundary, so the underscores are turned into spaces before the column is trimmed to its width.
    rows.append(
        [Cell("Method recorded for the density band")]
        + [Cell(_shorten((states[name].density.method or "not stated").replace("_", " "), 30)) for name in wanted]
    )

    where = ", ".join(f"{states[name].label.split(' (')[0]} at {temperatures[name]:.0f} K" for name in wanted)
    span = 9360 - 2560
    width = span // len(wanted)
    return Table(
        caption=(
            "Fractional one-standard-deviation band on each salt property, expressed as a percentage of "
            "the value. Each salt is evaluated inside its own validity window, at the temperature given "
            f"here: {where}. The bands on density, specific heat, dynamic viscosity, and thermal "
            "conductivity are constants held in the registry. The bands on kinematic viscosity, "
            "volumetric thermal expansion, and the Prandtl number are derived from those, so they are not "
            "independent of them."
        ),
        header=[Cell("Property")] + [Cell(states[name].label.split(" (")[0], align="center") for name in wanted],
        rows=rows,
        label=label,
        column_widths=[2560 + span - width * len(wanted)] + [width] * len(wanted),
    )


# --------------------------------------------------------------------------- #
# Sensitivity inputs
# --------------------------------------------------------------------------- #

#: The sensitivity drivers in :mod:`msr_em.sensitivity`, mapped to the phrase used for each in a caption.
_SENSITIVITY_DRIVERS: dict[str, str] = {
    "simulation": "the Simulation Lab supervisory-control model, driven by `run_simulation_sensitivity`",
    "step3": "the Step 3 neutronics and kinetics transient, driven by `run_step3_sensitivity`",
    "step4": "the Step 4 thermal-hydraulics network, driven by `run_step4_sensitivity`",
}


def uncertain_parameter_set(driver: str, *, label: str | None = None) -> Table:
    """The parameters one sensitivity driver can perturb, read from the driver's own definition.

    The input set of a sensitivity study is the study's most important assumption, and it is the one a
    reader is least able to reconstruct from a plot. Each of the three drivers in
    :mod:`msr_em.sensitivity` defines its own set in code, as a list of ``UncertainParam``, and this
    table is that list. A parameter the driver cannot reach therefore cannot appear here, and a
    parameter it can reach cannot be left out.

    The ``lower`` and ``upper`` columns report the fields under those names rather than a sorted
    interval. The endpoints are formed by multiplying the nominal value by two factors, so for a
    parameter whose nominal value is negative the field called ``lower`` holds the algebraically greater
    endpoint. Sorting the columns silently would hide that.
    """
    if driver not in _SENSITIVITY_DRIVERS:
        raise ValueError(f"unknown sensitivity driver {driver!r}; known drivers are {sorted(_SENSITIVITY_DRIVERS)}")
    params = _uncertain_params(driver)
    rows = [
        [
            Cell(f"`{item.name}`"),
            Cell(_significant(item.nominal, 4), align="center"),
            Cell(_significant(item.lower, 4), align="center"),
            Cell(_significant(item.upper, 4), align="center"),
            Cell(item.units or "none", align="center"),
            Cell(item.description),
        ]
        for item in params
    ]
    return Table(
        caption=(
            f"Parameters that can be perturbed in a sensitivity sweep of {_SENSITIVITY_DRIVERS[driver]}, "
            "with the nominal value taken from the default design and the two endpoints of the sampling "
            "interval. The endpoints are named as the code names them. Where the nominal value is "
            "negative, the field called `lower` holds the algebraically greater endpoint, which is a "
            "naming defect in `msr_em.sensitivity` rather than an inverted sampling range."
        ),
        header=[
            Cell("Field"),
            Cell("Nominal", align="center"),
            Cell("`lower`", align="center"),
            Cell("`upper`", align="center"),
            Cell("Unit", align="center"),
            Cell("Stated basis for the range"),
        ],
        rows=rows,
        label=label or f"uncertain_{driver}",
        column_widths=[2300, 1000, 1000, 1000, 1000, 3060],
    )


def _uncertain_params(driver: str) -> list[Any]:
    """The ``UncertainParam`` list for one driver, built from the default scope.

    Imported inside the function on purpose. :mod:`msr_em.sensitivity` imports Plotly at module scope,
    and Plotly is an optional dependency of this package. Importing it at the top of this module would
    make the whole report unbuildable from a core install.

    The two engine drivers read only ``bundle.config``, so a namespace carrying the default
    configuration is passed rather than a complete analysis bundle. Producing a bundle would mean
    running a full Step 3 and Step 4 analysis to read a set of configuration defaults.
    """
    from types import SimpleNamespace

    from msr_em import build_step3_default_config, build_step4_default_config, sensitivity, synthesize_design
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    if driver == "simulation":
        return list(sensitivity.simulation_uncertain_params(synthesize_design(scope)))
    if driver == "step3":
        return list(sensitivity.step3_uncertain_params(SimpleNamespace(config=build_step3_default_config(scope))))
    return list(sensitivity.step4_uncertain_params(SimpleNamespace(config=build_step4_default_config(scope))))


def delayed_neutron_groups(groups: Sequence[tuple[float, float]], *, label: str = "dnp_groups") -> Table:
    """The six-group delayed neutron data, given as fractions and decay constants.

    The half-life column is computed from the decay constant rather than tabulated separately, so the two
    cannot disagree.
    """
    total = sum(fraction for fraction, _ in groups)
    rows: list[list[Cell]] = []
    for index, (fraction, decay_constant) in enumerate(groups, start=1):
        half_life = 0.6931471805599453 / decay_constant
        rows.append(
            [
                Cell(str(index), align="center"),
                Cell(_significant(fraction), align="center"),
                Cell(_significant(fraction / total), align="center"),
                Cell(_significant(decay_constant), align="center"),
                Cell(_significant(half_life), align="center"),
            ]
        )
    rows.append(
        [
            Cell("Total", bold=True),
            Cell(_significant(total), align="center", bold=True),
            Cell("1.000", align="center", bold=True),
            Cell("", align="center"),
            Cell("", align="center"),
        ]
    )
    return Table(
        caption=(
            "Six-group delayed neutron data used by the point kinetics model. The half-life is computed "
            "from the decay constant, so the two columns cannot disagree."
        ),
        header=[
            Cell("Group", align="center"),
            Cell("Absolute fraction", align="center"),
            Cell("Relative fraction", align="center"),
            Cell("Decay constant (1/s)", align="center"),
            Cell("Half-life (s)", align="center"),
        ],
        rows=rows,
        label=label,
    )


# --------------------------------------------------------------------------- #
# Scenarios, guidewords, and frequency bands
# --------------------------------------------------------------------------- #


def scenario_catalogue(*, categories: Iterable[str] | None = None, label: str = "scenarios") -> Table:
    """The transient scenarios the platform can run, read from the registry.

    The registry is the single definition of what the application offers, so this table cannot list a
    scenario the engine does not implement or omit one it does.
    """
    wanted = set(categories) if categories is not None else None
    rows: list[list[Cell]] = []
    for spec in sorted(REGISTRY, key=lambda item: (item.category, item.scenario_id)):
        if wanted is not None and spec.category not in wanted:
            continue
        frequency = "not assigned" if spec.frequency_per_year is None else _significant(spec.frequency_per_year, 2)
        rows.append(
            [
                Cell(f"`{spec.scenario_id}`"),
                Cell(spec.label),
                Cell(spec.category.upper().replace("_", " "), align="center"),
                Cell(", ".join(sorted(spec.engines)), align="center"),
                Cell(frequency, align="center"),
            ]
        )
    return Table(
        caption=(
            "Transient scenarios defined in the scenario registry, with the analysis engine each one "
            "drives and the initiating event frequency where one has been assigned. A frequency reported "
            "as not assigned means no cited value has been entered, not that the frequency is zero."
        ),
        header=[
            Cell("Identifier"),
            Cell("Name"),
            Cell("Category", align="center"),
            Cell("Engine", align="center"),
            Cell("Frequency (1/yr)", align="center"),
        ],
        rows=rows,
        label=label,
        column_widths=[2100, 2900, 1200, 1900, 1260],
    )


def hazop_guidewords(*, label: str = "guidewords") -> Table:
    """The guideword set and the parameters each one applies to.

    The pairing is the definition of the study's scope. A guideword that applies to no parameter would
    generate no deviations, so the table is also a check that the rule set is populated.
    """
    rows: list[list[Cell]] = []
    for guideword, spec in hazop.GUIDEWORDS.items():
        parameters = hazop.parameters_for_guideword(guideword)
        rows.append(
            [
                Cell(spec.phrase),
                Cell(spec.definition),
                Cell(", ".join(sorted(parameter.value.replace("_", " ") for parameter in parameters))),
            ]
        )
    return Table(
        caption=(
            "Guidewords applied in the hazard and operability study, their definitions, and the process "
            "parameters each one is applied to. The guidewords and their definitions follow the guideword "
            "deviation method of IEC 61882 [@Iec16]. The pairing with parameters is the definition of the "
            "study's scope, because a guideword paired with no parameter generates no deviation."
        ),
        header=[
            Cell("Guideword"),
            Cell("Definition"),
            Cell("Applied to parameters"),
        ],
        rows=rows,
        label=label,
        column_widths=[1400, 4500, 3460],
    )


def frequency_bands(*, label: str = "frequency_bands") -> Table:
    """The licensing basis event frequency bands, with the source of each boundary.

    The dose target column reports what the platform holds. Where no anchor of the target curve has been
    transcribed, the cell states that, because an empty cell reads as a target of zero.
    """
    rows: list[list[Cell]] = []
    for band in hazop.FREQUENCY_BANDS:
        # A bound of None means the band is open on that side, which is not the same as a bound of zero.
        lower = "unbounded below" if band.lower_per_year is None else _significant(band.lower_per_year, 2)
        upper = "unbounded above" if band.upper_per_year is None else _significant(band.upper_per_year, 2)
        target = "not transcribed" if band.dose_target_msv is None else _significant(band.dose_target_msv, 3)
        rows.append(
            [
                Cell(band.lbe_class.value.upper(), align="center"),
                Cell(lower, align="center"),
                Cell(upper, align="center"),
                Cell(target, align="center"),
                Cell(band.description),
            ]
        )
    # Every band cites the same two documents, so the sources belong in the caption and not in a column
    # that repeats itself four times.
    sources = sorted({key for band in hazop.FREQUENCY_BANDS for key in band.citation_keys})
    identifiers = "; ".join(properties.citation(key).identifier for key in sources)
    return Table(
        caption=(
            "Frequency bands used to classify a licensing basis event, following the technology-inclusive "
            "risk-informed guidance of NEI 18-04 [@Nei19] as endorsed in Regulatory Guide 1.233 [@Nrc20]. "
            "A dose target reported as not transcribed means the anchor has not been entered into the "
            f"platform, so no comparison against the target is made. Sources: {identifiers}."
        ),
        header=[
            Cell("Class", align="center"),
            Cell("Lower bound (1/yr)", align="center"),
            Cell("Upper bound (1/yr)", align="center"),
            Cell("Dose target (mSv)", align="center"),
            Cell("Definition"),
        ],
        rows=rows,
        label=label,
        column_widths=[1000, 1600, 1600, 1600, 3560],
    )


# --------------------------------------------------------------------------- #
# Plant topology graph
# --------------------------------------------------------------------------- #

#: Node attribute keys, with the meaning each one carries, paired with the ``ComponentSpec`` field the
#: builder copies into it. The keys are checked against a live graph rather than trusted, so a rename in
#: ``topology.TopologyBuilder.build`` fails the table instead of silently producing a stale row.
_NODE_ATTRIBUTES: tuple[tuple[str, str, str], ...] = (
    ("component", "the whole `ComponentSpec`, so a traversal never has to look anything up", "(the object itself)"),
    ("kind", "equipment class, which is what the primary loop search filters on", "`kind`"),
    ("system", "owning system, which is what a system boundary crossing is defined against", "`system_id`"),
    ("zone", "physical zone, carried for layout and for shielding arguments", "`zone`"),
)

#: Edge attribute keys, same contract as :data:`_NODE_ATTRIBUTES`.
_EDGE_ATTRIBUTES: tuple[tuple[str, str, str], ...] = (
    ("interface", "the whole `InterfaceSpec`", "(the object itself)"),
    ("medium", "what flows along the edge", "`medium`"),
    ("role", "the function the connection performs", "`role`"),
    ("radioactivity_class", "contamination class, used by the functional containment argument", "`radioactivity_class`"),
)


def _default_topology() -> Any:
    """A built topology for the default scope at the default detail level.

    Imported inside the function because ``msr_em.topology`` pulls in ``networkx`` and ``msr_em.cad``
    pulls in ``scipy``; a report module that only wants a salt density should not pay for either.
    """
    from msr_em import synthesize_design
    from msr_em.topology import TopologyBuilder
    from msr_scope_v1 import ScopeV1, build_default_scope

    package = synthesize_design(ScopeV1.model_validate(build_default_scope()))
    return TopologyBuilder(package).build()


def topology_graph_attributes(*, label: str = "topology_graph_attributes") -> Table:
    """Node and edge attributes of the plant graph, verified against a live graph.

    The attribute names are not transcribed from the source file. Each one is looked up on a real node
    and a real edge of a built topology, and a name that is not present raises. That makes the table a
    check on the graph schema as well as a description of it.
    """
    topology = _default_topology()
    graph = topology.graph
    node_tag = next(iter(graph.nodes))
    node_data = dict(graph.nodes[node_tag])
    edge_data: dict[str, Any] = {}
    for _, _, data in graph.edges(data=True):
        edge_data = dict(data)
        break

    rows: list[list[Cell]] = []
    for key, meaning, origin in _NODE_ATTRIBUTES:
        if key not in node_data:
            raise KeyError(f"node attribute {key!r} is no longer written by TopologyBuilder.build")
        rows.append([Cell("Node", align="center"), Cell(f"`{key}`"), Cell(origin), Cell(meaning)])
    for key, meaning, origin in _EDGE_ATTRIBUTES:
        if key not in edge_data:
            raise KeyError(f"edge attribute {key!r} is no longer written by TopologyBuilder.build")
        rows.append([Cell("Edge", align="center"), Cell(f"`{key}`"), Cell(origin), Cell(meaning)])
    return Table(
        caption=(
            "Attributes carried by every node and every edge of the plant topology graph. The node key is "
            "the component tag and the edge key is the interface tag, so both are addressable by the tag a "
            "drawing would carry. Each attribute name in this table was read off a live graph built from "
            "the default scope, not transcribed from the source."
        ),
        header=[
            Cell("Element", align="center"),
            Cell("Attribute"),
            Cell("Taken from"),
            Cell("Meaning"),
        ],
        rows=rows,
        label=label,
        column_widths=[1000, 1900, 1700, 4760],
    )


def primary_loop_membership(*, label: str = "primary_loop_membership") -> Table:
    """The two frozensets that define primary loop membership, read from the live module.

    Written as two columns of one table rather than two tables because the filter is a conjunction: a
    component is eligible only if its ``kind`` is in one set *and* its ``system_id`` is in the other.
    Splitting them would invite the reader to treat either as sufficient.
    """
    from msr_em.topology import PRIMARY_LOOP_KINDS, PRIMARY_LOOP_SYSTEMS

    kinds = sorted(PRIMARY_LOOP_KINDS)
    systems = sorted(PRIMARY_LOOP_SYSTEMS)
    rows: list[list[Cell]] = []
    for index in range(max(len(kinds), len(systems))):
        kind = f"`{kinds[index]}`" if index < len(kinds) else ""
        system = f"`{systems[index]}`" if index < len(systems) else ""
        rows.append([Cell(kind), Cell(system)])
    return Table(
        caption=(
            f"The {len(kinds)} component kinds and {len(systems)} system identifiers that define primary "
            "loop membership. A component enters the induced subgraph that the loop search runs on only if "
            "its kind appears in the left column and its system identifier appears in the right column. "
            "The conjunction is what keeps an intermediate heat exchanger, which shares the "
            "`heat_exchanger` kind, out of the primary loop."
        ),
        header=[Cell("`PRIMARY_LOOP_KINDS`"), Cell("`PRIMARY_LOOP_SYSTEMS`")],
        rows=rows,
        label=label,
        column_widths=[4680, 4680],
    )


def topology_scale(*, label: str = "topology_scale") -> Table:
    """Graph size and integrity measures at each component detail level, computed on the spot.

    The four detail levels are the axis along which the synthesiser's output grows, so the table exists
    to show that the integrity properties hold at every one of them and not only at the smallest. The
    numbers are computed when the report is built; nothing here is a recorded historical value.
    """
    from msr_em import synthesize_design
    from msr_em.topology import TopologyBuilder, orphan_fraction
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    rows: list[list[Cell]] = []
    for detail in ("minimal", "standard", "detailed", "comprehensive"):
        package = synthesize_design(scope, detail)
        topology = TopologyBuilder(package).build()
        cycle = topology.primary_loop_cycle()
        rows.append(
            [
                Cell(detail),
                Cell(str(len(package.systems)), align="center"),
                Cell(str(len(package.components)), align="center"),
                Cell(str(len(package.interfaces)), align="center"),
                Cell(f"{orphan_fraction(package) * 100:.0f}", align="center"),
                Cell(str(len(topology.connected_components())), align="center"),
                Cell(str(len(cycle.tags)) if cycle is not None else "none", align="center"),
                Cell(str(len(topology.system_boundary_interfaces())), align="center"),
            ]
        )
    return Table(
        caption=(
            "Plant graph size and integrity measures for the default scope at each component detail level, "
            "computed at report build time. An orphan is a component no interface touches. An island is a "
            "weakly connected component of the graph, so a value of one means the plant is a single "
            "reachable whole. The loop column is the number of components on the recovered primary salt "
            "loop cycle."
        ),
        header=[
            Cell("Detail level"),
            Cell("Systems", align="center"),
            Cell("Components", align="center"),
            Cell("Interfaces", align="center"),
            Cell("Orphans (%)", align="center"),
            Cell("Islands", align="center"),
            Cell("Loop nodes", align="center"),
            Cell("Boundary crossings", align="center"),
        ],
        rows=rows,
        label=label,
        column_widths=[1560, 900, 1200, 1100, 1100, 800, 1000, 1700],
    )


# --------------------------------------------------------------------------- #
# Solid geometry
# --------------------------------------------------------------------------- #


def cad_primitives(*, segments: int = 32, label: str = "cad_primitives") -> Table:
    """Every solid generator, with its measured volume, face count, and Euler characteristic.

    The volumes are measured by the divergence theorem on the generated mesh, not quoted from the
    closed form, so the tessellation deficit in the table is the real deficit. The Euler characteristic
    is reported because it is the property that separates a closed shell from a torn one, and a table of
    volumes alone would not distinguish them.
    """
    from msr_em.cad import annular_cylinder, box, cone, cylinder, elliptical_head, frustum, sphere, torus

    cases: tuple[tuple[str, str, Any, float], ...] = (
        ("`cylinder`", "r = 1 m, h = 2 m", cylinder(radius=1.0, height=2.0, segments=segments), math.pi * 2.0),
        (
            "`annular_cylinder`",
            "r = 0.8 to 1 m, h = 2 m",
            annular_cylinder(r_inner=0.8, r_outer=1.0, height=2.0, segments=segments),
            math.pi * (1.0 - 0.64) * 2.0,
        ),
        ("`box`", "2 m by 1 m by 0.5 m", box(length=2.0, width=1.0, height=0.5), 1.0),
        ("`sphere`", "r = 1 m", sphere(radius=1.0, segments=segments), 4.0 / 3.0 * math.pi),
        (
            "`frustum`",
            "r = 1 to 0.5 m, h = 2 m",
            frustum(r_bottom=1.0, r_top=0.5, height=2.0, segments=segments),
            math.pi * 2.0 / 3.0 * (1.0 + 0.5 + 0.25),
        ),
        ("`cone`", "r = 1 m, h = 2 m", cone(radius=1.0, height=2.0, segments=segments), math.pi * 2.0 / 3.0),
        (
            "`torus`",
            "R = 2 m, r = 0.3 m",
            torus(major_radius=2.0, minor_radius=0.3, segments_major=segments, segments_minor=segments),
            2.0 * math.pi**2 * 2.0 * 0.09,
        ),
        (
            "`elliptical_head`",
            "r = 1 m, h = 0.5 m",
            elliptical_head(radius=1.0, height=0.5, segments=segments),
            2.0 / 3.0 * math.pi * 0.5,
        ),
    )
    rows: list[list[Cell]] = []
    for name, dimensions, mesh, analytic in cases:
        measured = float(mesh.volume())
        deficit = (analytic - measured) / analytic * 100.0
        rows.append(
            [
                Cell(name),
                Cell(dimensions),
                Cell(str(int(mesh.face_count)), align="center"),
                Cell(_significant(analytic, 5), align="center"),
                Cell(_significant(measured, 5), align="center"),
                Cell(f"{deficit:.3f}", align="center"),
                Cell(str(int(mesh.euler_characteristic)), align="center"),
            ]
        )
    return Table(
        caption=(
            f"Solid primitives available to the geometry builders, tessellated at {segments} segments per "
            "revolution. Volume is measured on the generated triangle mesh by the divergence theorem, so "
            "the deficit column is the tessellation error actually incurred and not an estimate of it. A "
            "box is exactly representable by triangles and shows no deficit. An Euler characteristic of 2 "
            "is one closed shell of genus zero; 0 is genus one, which is correct for an annulus and a "
            "torus."
        ),
        header=[
            Cell("Generator"),
            Cell("Dimensions"),
            Cell("Triangles", align="center"),
            Cell("Analytic (m3)", align="center"),
            Cell("Mesh (m3)", align="center"),
            Cell("Deficit (%)", align="center"),
            Cell("Euler", align="center"),
        ],
        rows=rows,
        label=label,
        column_widths=[1700, 1900, 1050, 1250, 1250, 1450, 760],
    )


#: Sizing assumptions grouped for the report, with the unit each one carries. The field names are
#: checked against the live dataclass so a rename fails the table rather than producing an empty row.
_SIZING_GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "Flow to area",
        (
            ("salt_velocity_m_s", "m/s"),
            ("gas_velocity_m_s", "m/s"),
            ("fallback_density_kg_m3", "kg/m3"),
            ("fallback_temperature_c", "C"),
        ),
    ),
    (
        "Volume and proportion",
        (
            ("vessel_residence_time_s", "s"),
            ("exchanger_residence_time_s", "s"),
            ("vessel_aspect_ratio", "-"),
            ("head_depth_ratio", "-"),
            ("bundle_diameter_fraction", "-"),
        ),
    ),
    (
        "Wall thickness",
        (
            ("allowable_stress_mpa", "MPa"),
            ("joint_efficiency", "-"),
            ("corrosion_allowance_m", "m"),
            ("minimum_wall_thickness_m", "m"),
        ),
    ),
    (
        "Fallback envelopes",
        (
            ("skid_height_m", "m"),
            ("drain_tank_volume_m3", "m3"),
            ("gas_vessel_volume_m3", "m3"),
            ("pipe_run_length_m", "m"),
        ),
    ),
    (
        "Pump proportions",
        (
            ("pump_volute_diameter_ratio", "-"),
            ("pump_volute_height_ratio", "-"),
            ("pump_motor_diameter_ratio", "-"),
            ("pump_motor_height_ratio", "-"),
        ),
    ),
)


def sizing_assumptions(*, label: str = "sizing_assumptions") -> Table:
    """Default values of every geometric sizing assumption, read off the live dataclass.

    These are the numbers that are not derived from a component attribute. They are collected in one
    object in the code so that they can be counted and overridden, and they are tabulated here for the
    same reason. The values are read from a default instance, so the table cannot disagree with the code.
    """
    from msr_em.cad import SizingAssumptions

    defaults = SizingAssumptions()
    rows: list[list[Cell]] = []
    for group, fields in _SIZING_GROUPS:
        for index, (field_name, unit) in enumerate(fields):
            if not hasattr(defaults, field_name):
                raise AttributeError(f"SizingAssumptions no longer has a field named {field_name!r}")
            value = getattr(defaults, field_name)
            rows.append(
                [
                    Cell(group if index == 0 else ""),
                    Cell(f"`{field_name}`"),
                    Cell(_significant(float(value), 4), align="center"),
                    Cell(unit, align="center"),
                ]
            )
    return Table(
        caption=(
            "Default sizing assumptions used by the component geometry builder. Every value here is an "
            "assumption rather than a derivation, which is why they are collected into one overridable "
            "object; the values are read from a default instance of that object at report build time. The "
            "allowable stress in particular has not been transcribed from a code table and must not be "
            "used for a design calculation."
        ),
        header=[
            Cell("Group"),
            Cell("Field"),
            Cell("Default", align="center"),
            Cell("Unit", align="center"),
        ],
        rows=rows,
        label=label,
        column_widths=[2100, 4100, 1600, 1560],
    )


def tessellation_scaling(*, label: str = "tessellation_scaling") -> Table:
    """How the whole-plant model grows with the tessellation parameter, measured.

    Built by assembling the default plant at four values of ``segments`` and serialising each one. The
    point of the table is the cost, which is the argument for treating tessellation as a knob rather than
    a constant: the exchange file grows roughly linearly in triangle count and the triangle count grows
    linearly in ``segments``.
    """
    from msr_em import synthesize_design
    from msr_em.cad import PlantAssembly, assembly_step_text, binary_stl_bytes
    from msr_scope_v1 import ScopeV1, build_default_scope

    package = synthesize_design(ScopeV1.model_validate(build_default_scope()))
    rows: list[list[Cell]] = []
    for segments in (8, 16, 32, 64):
        assembly = PlantAssembly.from_package(package, segments=segments)
        mesh = assembly.total_mesh()
        text, entity_count, _ = assembly_step_text(assembly)
        payload, _ = binary_stl_bytes(mesh)
        rows.append(
            [
                Cell(str(segments), align="center"),
                Cell(f"{int(mesh.vertex_count):,}", align="center"),
                Cell(f"{int(mesh.face_count):,}", align="center"),
                Cell(f"{entity_count:,}", align="center"),
                Cell(f"{len(text.encode('utf-8')) / 1.0e6:.1f}", align="center"),
                Cell(f"{len(payload) / 1.0e6:.1f}", align="center"),
            ]
        )
    return Table(
        caption=(
            f"Measured cost of the tessellation parameter for the default plant of "
            f"{len(package.components)} components and {len(package.interfaces)} interfaces. Vertices and "
            "triangles are counted on the fused plant mesh. The STEP column counts exchange-file entities, "
            "which include one Cartesian point per welded vertex and four entities per facet. The STL "
            "column is the binary encoding, which writes vertices per triangle and therefore does not "
            "benefit from welding."
        ),
        header=[
            Cell("Segments", align="center"),
            Cell("Vertices", align="center"),
            Cell("Triangles", align="center"),
            Cell("STEP entities", align="center"),
            Cell("STEP size (MB)", align="center"),
            Cell("STL size (MB)", align="center"),
        ],
        rows=rows,
        label=label,
        column_widths=[1200, 1500, 1500, 1800, 1700, 1660],
    )
