"""Chapter 9. Transient simulation: the coupled system, the scenario registry, and the limits of a lumped model."""

from __future__ import annotations

from functools import lru_cache

from msr_em import SimulationCaseConfig, simulate_case, synthesize_design
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell
from msr_em.scenarios import REGISTRY
from msr_em.step3_engine import build_step3_default_config, synthesize_step3_basis
from msr_scope_v1 import ScopeV1, build_default_scope

__all__ = ["chapter"]


# --------------------------------------------------------------------------- #
# Live objects
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=1)
def _package():
    """The synthesized design package for the default scope, built once per build."""
    return synthesize_design(ScopeV1.model_validate(build_default_scope()))


@lru_cache(maxsize=1)
def _basis():
    """The step 3 design basis, which is where the kinetics parameters and feedback coefficients live."""
    scope = ScopeV1.model_validate(build_default_scope())
    config = build_step3_default_config(scope)
    return synthesize_step3_basis(scope, _package(), config)


@lru_cache(maxsize=1)
def _worked_run():
    """One reactivity-insertion transient, run at report build time so the numbers cannot be stale."""
    config = SimulationCaseConfig(
        scenario="reactivity_insertion",
        duration_s=1800,
        dt_s=2.0,
        event_time_s=300.0,
        reactivity_step_pcm=600.0,
    )
    frame, summary, events = simulate_case(_package(), config)
    return config, frame, summary, events


#: The additional supervisory cases tabulated side by side in section 9.9. Four cases span the three
#: event classes the supervisory engine can be given and cost about a tenth of a second in total, so
#: the whole chapter's simulation budget stays inside the report build.
_COMPARISON_CASES: tuple[tuple[str, dict[str, float]], ...] = (
    ("load_follow_step", {"demand_final_frac": 0.80}),
    ("primary_pump_coastdown", {}),
    ("loss_of_heat_sink", {}),
    ("drain_down_demo", {}),
)

#: The time steps swept in the convergence table of section 9.10, in seconds.
_TIMESTEPS: tuple[float, ...] = (8.0, 4.0, 2.0, 1.0, 0.5, 0.25)

#: The six trip reason strings ``_evaluate_protection`` can write, in the order it tests them. Matching
#: on the exact string rather than on a substring matters because several scenarios also log a command
#: event whose text contains the word trip, and that event is not the protective action.
_TRIP_REASONS: tuple[str, ...] = (
    "Manual or commanded trip",
    "High-high fuel salt temperature trip",
    "Low-low primary flow trip",
    "High power / flux trip",
    "Loss of heat sink / secondary flow trip",
    "High radiation / off-gas fault trip",
)


@lru_cache(maxsize=1)
def _scenario_runs():
    """The four comparison cases of {tab:ch09_scenario_peaks}, run once per report build."""
    runs = []
    for scenario, overrides in _COMPARISON_CASES:
        config = SimulationCaseConfig(
            scenario=scenario, duration_s=3600, dt_s=2.0, event_time_s=300.0, manual_trip_time_s=300.0, **overrides
        )
        frame, summary, events = simulate_case(_package(), config)
        runs.append((scenario, config, frame, summary, events))
    return tuple(runs)


@lru_cache(maxsize=1)
def _timestep_study():
    """The worked case repeated at six fixed steps, for the convergence table of section 9.10."""
    runs = []
    for step in _TIMESTEPS:
        config = SimulationCaseConfig(
            scenario="reactivity_insertion",
            duration_s=1800,
            dt_s=step,
            event_time_s=300.0,
            reactivity_step_pcm=600.0,
        )
        frame, summary, events = simulate_case(_package(), config)
        runs.append((step, frame, summary, events))
    return tuple(runs)


@lru_cache(maxsize=1)
def _energy_audit() -> dict[str, float]:
    """Reconstruct {eq:ch09_super_fuel} step by step over the worked run and close the balance.

    The audit is an independent reimplementation of the fuel node update, written from the equation
    rather than by calling the engine, and it is driven by the engine's own recorded power, flow, and
    secondary temperature. Agreeing with the recorded fuel temperature at every step therefore says
    that the trajectory in the frame is the trajectory the equation implies, and the cumulative sums
    say by how much the discrete energy balance closes.

    The trip flag is lagged by one step on purpose. ``_evaluate_protection`` runs after
    ``_update_thermal_state``, so the flag recorded in row n was not yet set when row n's thermal
    update was taken.
    """
    config, frame, _, _ = _worked_run()
    defaults = _package().simulation_defaults
    step = config.dt_s
    capacity = defaults.fuel_thermal_capacity_mj_per_c
    conductance = defaults.primary_heat_transfer_mw_per_c
    rated = defaults.nominal_power_mwth

    times = [float(value) for value in frame["time_s"]]
    fuel = [float(value) for value in frame["fuel_temp_c"]]
    secondary = [float(value) for value in frame["secondary_temp_c"]]
    power = [float(value) for value in frame["power_frac"]]
    flow = [float(value) for value in frame["primary_flow_frac"]]
    tripped = [bool(value) for value in frame["trip_latched"]]

    previous_fuel = defaults.nominal_fuel_temp_c
    previous_secondary = defaults.nominal_secondary_temp_c
    previous_trip = False
    generated = 0.0
    removed = 0.0
    stored = capacity * (fuel[-1] - defaults.nominal_fuel_temp_c)
    clamp_time = 0.0
    clamp_energy = 0.0
    worst = 0.0
    audited = 0
    clamped = False
    for index in range(len(fuel)):
        source = rated * power[index]
        transfer = conductance * max(previous_fuel - previous_secondary, 0.0) * max(flow[index], 0.10)
        passive = 0.08 * rated if previous_trip else 0.0
        predicted = previous_fuel + (source - transfer - passive) * step / capacity
        floor = defaults.minimum_salt_temp_c - (30.0 if previous_trip else 0.0)
        if predicted < floor:
            clamp_energy += (fuel[index] - predicted) * capacity
            if not clamped:
                clamped = True
                clamp_time = times[index]
                stored = capacity * (previous_fuel - defaults.nominal_fuel_temp_c)
        if not clamped:
            worst = max(worst, abs(fuel[index] - predicted))
            generated += source * step
            removed += (transfer + passive) * step
            audited += 1
        previous_fuel = fuel[index]
        previous_secondary = secondary[index]
        previous_trip = tripped[index]

    residual = generated - removed - stored
    return {
        "generated_mj": generated,
        "removed_mj": removed,
        "stored_mj": stored,
        "residual_mj": residual,
        "relative_residual": abs(residual) / generated,
        "audited_steps": float(audited),
        "clamp_time_s": clamp_time,
        "clamp_energy_mj": clamp_energy,
        "clamp_hours": clamp_energy / (rated * 3600.0),
        "worst_step_k": worst,
    }


def _trip_event(events) -> tuple[float, str] | None:
    """The first protective trip in an event log, as a time and reason pair, or None."""
    for event in events:
        text = str(event["event"])
        if text in _TRIP_REASONS:
            return float(event["time_s"]), text
    return None


def _kelvin(celsius: float) -> str:
    """Temperature in kelvin, formatted for prose. The engines store degrees Celsius."""
    return f"{celsius + 273.15:.0f}"


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #


def _engine_table() -> Table:
    """The three transient engines, what each integrates, and which one the Simulation Lab runs.

    Typed rather than generated because the distinction being reported is which module holds which
    model, and no object in the platform records that relationship.
    """
    rows = [
        (
            "supervisory transient model",
            "supervisory",
            "2 thermal nodes, first-order lags, quasi-static power",
            "Forward Euler, fixed step",
            "Control and protection response, drain sequencing",
        ),
        (
            "circulating-fuel transient model",
            "neutronics",
            "6-group point kinetics over configurable transport cells, 4 thermal nodes",
            "BDF2; backward Euler startup and restarts",
            "Reactivity balance, precursor drift, shutdown margin",
        ),
        (
            "six-node thermal-hydraulic model",
            "thermal_hydraulics",
            "6 thermal nodes, phase change, decay heat groups",
            "Backward Euler, fixed 1.0 s step",
            "Loop temperatures, freeze and drain behaviour",
        ),
        (
            "Independent reference",
            "none",
            "Point kinetics and an arbitrary lumped network, no plant model",
            "Radau, 5th order, adaptive step",
            "Reference solutions for verification",
        ),
    ]
    return Table(
        caption=(
            "The four transient solvers in the platform, the engine name each one registers under in the "
            "scenario registry, the system each integrates, the time discretization, and what the result "
            "is used for. numerics integrators registers no engine because it holds no plant model: it "
            "is the reference against which the other three are checked."
        ),
        header=[
            Cell("Formulation"),
            Cell("Discipline", align="center"),
            Cell("System integrated"),
            Cell("Discretization"),
            Cell("Purpose"),
        ],
        rows=[
            [Cell(module), Cell(engine, align="center"), Cell(system), Cell(scheme), Cell(use)]
            for module, engine, system, scheme, use in rows
        ],
        label="ch09_engines",
        column_widths=[1700, 1300, 2400, 1700, 2260],
    )


def _node_table() -> Table:
    """The thermal node inventory of the three engines, with the live capacities where the code holds them.

    The supervisory capacities and conductances come from ``package.simulation_defaults``. The step 3
    capacities are literal multiples of the rated power inside ``_update_thermal``, so they are reported
    as the multiple and the product rather than as a stored field the platform could be asked for.
    """
    defaults = _package().simulation_defaults
    rated = defaults.nominal_power_mwth
    rows = [
        (
            "supervisory",
            "fuel temp c",
            "Whole primary circuit salt inventory",
            f"{defaults.fuel_thermal_capacity_mj_per_c:.0f}",
            f"{defaults.fuel_thermal_capacity_mj_per_c / defaults.primary_heat_transfer_mw_per_c:.0f}",
        ),
        (
            "supervisory",
            "secondary temp c",
            "Whole secondary circuit inventory and the heat rejection path",
            f"{defaults.secondary_thermal_capacity_mj_per_c:.0f}",
            f"{defaults.secondary_thermal_capacity_mj_per_c / defaults.sink_heat_transfer_mw_per_c:.0f}",
        ),
        ("neutronics", "fuel temp c", "Core fuel salt", f"{12.0 * rated:.0f}", f"{12.0 * 70.0:.0f}"),
        ("neutronics", "moderator temp c", "Graphite moderator", f"{8.0 * rated:.0f}", "80"),
        ("neutronics", "structure temp c", "Vessel and internals", f"{10.0 * rated:.0f}", "125"),
        ("neutronics", "secondary temp c", "Secondary salt", f"{9.0 * rated:.0f}", f"{9.0 * (540.0 - 80.0):.0f}"),
        ("thermal_hydraulics", "core temp c", "Core salt", "from loop inventory", "not reported"),
        ("thermal_hydraulics", "graphite temp c", "Moderator", "from loop inventory", "not reported"),
        ("thermal_hydraulics", "vessel temp c", "Vessel wall", "from loop inventory", "not reported"),
        ("thermal_hydraulics", "intermediate temp c", "Intermediate loop salt", "from loop inventory", "not reported"),
        ("thermal_hydraulics", "bop temp c", "Balance of plant fluid", "from loop inventory", "not reported"),
        ("thermal_hydraulics", "drain tank temp c", "Drain tank inventory", "from loop inventory", "not reported"),
    ]
    return Table(
        caption=(
            "Thermal node inventory of the three transient engines. The capacity column is in MJ/K and the "
            "time constant column is the ratio of capacity to the dominant conductance, in seconds. The "
            "step 4 capacities are assembled from the synthesized loop inventories at run time and are not "
            "held as a single field, so they are reported as derived rather than quoted."
        ),
        header=[
            Cell("Discipline", align="center"),
            Cell("Node field"),
            Cell("What it represents"),
            Cell("Capacity (MJ/K)", align="center"),
            Cell("Time constant (s)", align="center"),
        ],
        rows=[
            [Cell(engine, align="center"), Cell(field), Cell(meaning), Cell(capacity, align="center"), Cell(tau, align="center")]
            for engine, field, meaning, capacity, tau in rows
        ],
        label="ch09_nodes",
        column_widths=[1700, 1900, 2700, 1500, 1560],
    )


def _feedback_table() -> Table:
    """The reactivity feedback coefficients of the step 3 design basis, read from the live object."""
    feedback = _basis().feedback
    rows = [
        ("fuel temperature coefficient (pcm/K)", f"{feedback.fuel_pcm_per_c:+.2f}", "pcm/K", "Fuel salt temperature", "negative"),
        ("moderator temperature coefficient (pcm/K)", f"{feedback.moderator_pcm_per_c:+.2f}", "pcm/K", "Moderator temperature", "negative"),
        ("structure temperature coefficient (pcm/K)", f"{feedback.structure_pcm_per_c:+.2f}", "pcm/K", "Structure temperature", "negative"),
        (
            "density coefficient (pcm per unit fraction)",
            f"{feedback.density_pcm_per_frac:+.0f}",
            "pcm per unit",
            "Salt density fraction",
            "negative",
        ),
        (
            "void coefficient (pcm per unit fraction)",
            f"{feedback.void_pcm_per_frac:+.0f}",
            "pcm per unit",
            "Entrained gas fraction",
            "negative",
        ),
        (
            "composition coefficient (pcm per unit fraction)",
            f"{feedback.composition_pcm_per_frac:+.0f}",
            "pcm per unit",
            "Poison and precipitate penalty",
            "negative",
        ),
    ]
    return Table(
        caption=(
            "Reactivity feedback coefficients held by feedback coefficients in the step 3 design basis for "
            "the default graphite-moderated fluoride variant. Every coefficient is negative, so every "
            "listed mechanism opposes a power increase. A coefficient in pcm per degree Celsius and one in "
            "pcm per kelvin are numerically identical because both are per unit temperature difference."
        ),
        header=[
            Cell("Field"),
            Cell("Value", align="center"),
            Cell("Unit", align="center"),
            Cell("Driving quantity"),
            Cell("Sign", align="center"),
        ],
        rows=[
            [Cell(field), Cell(value, align="center"), Cell(unit, align="center"), Cell(driver), Cell(sign, align="center")]
            for field, value, unit, driver, sign in rows
        ],
        label="ch09_feedback",
        column_widths=[2500, 1300, 1400, 2700, 1460],
    )


def _spec_field_table() -> Table:
    """The fields of ``ScenarioSpec``, typed from the dataclass definition in ``scenarios.registry``."""
    rows = [
        ("scenario id", "str", "Lower snake case identifier, unique, and the key every engine matches on."),
        ("label", "str", "Display name used by the Streamlit selectors and by the generated tables."),
        ("description", "str", "One sentence stating what the scenario asks of the plant."),
        ("category", "str", "One of the four NEI 18-04 event classes, validated against the step 1 catalog."),
        ("families", "tuple[str, ...]", "Ordered phenomenon families. The first entry is the primary family."),
        ("engines", "frozenset[str]", "Which of the three engines can run this scenario."),
        ("parameters", "Mapping[str, str]", "Configuration field to a description of what it means in this scenario."),
        ("externally initiated", "bool", "True for a hazard the plant cannot opt out of by scope selection."),
        ("frequency per year", "float or None", "Initiating event frequency. None means no cited value has been entered."),
        ("frequency sigma", "float or None", "Standard deviation of the frequency. Meaningless without a frequency."),
        ("frequency source", "str", "Traceable source for the frequency. Required whenever a frequency is set."),
    ]
    return Table(
        caption=(
            "Scenario descriptors and their physical meanings. The category and concept family determine applicability. Assigned annual frequencies require a positive value and a cited source."
        ),
        header=[Cell("Field"), Cell("Type", align="center"), Cell("Meaning")],
        rows=[[Cell(field), Cell(kind, align="center"), Cell(meaning)] for field, kind, meaning in rows],
        label="ch09_spec_fields",
        column_widths=[2200, 1900, 5260],
    )


def _perturbation_table() -> Table:
    """The actual perturbation each supervisory scenario applies, read from ``_apply_scenario_disturbances``."""
    rows = [
        (
            "reactivity insertion",
            "DBE",
            "External reactivity",
            "Step of reactivity step pcm at event time (s), held for the rest of the run. No ramp.",
        ),
        (
            "load follow step",
            "Normal",
            "Demanded power",
            "Step of demand to demand final frac, clamped to the interval 0.0 to 1.2. No ramp.",
        ),
        (
            "primary pump coastdown",
            "AOO",
            "Primary flow target",
            "Exponential decay with a 90 s time constant, floored at 0.20 of nominal.",
        ),
        (
            "loss of heat sink",
            "DBE",
            "Secondary flow and sink availability",
            "Secondary flow decays with a 120 s constant floored at 0.15; sink availability decays with a 180 s constant floored at 0.10.",
        ),
        (
            "offgas failure",
            "AOO",
            "Off-gas train health",
            "Linear ramp from 1.0 to 0.0 over 60 s, plus a 0.03 step on the radiation index at each step once health falls below 0.5.",
        ),
        (
            "manual trip",
            "Normal",
            "Trip command",
            "Commanded trip at manual trip time s. No physical perturbation precedes it.",
        ),
        (
            "drain down demo",
            "Normal",
            "Trip command and drain",
            "Commanded trip at manual trip time s, then a forced drain after the 45 s passive delay.",
        ),
    ]
    return Table(
        caption=(
            "Perturbation applied by each of the seven scenarios the supervisory engine accepts, as "
            "implemented in apply scenario disturbances. Every perturbation is a function of time alone "
            "and none of them is a function of the plant state, so a scenario cannot be made worse by the "
            "plant's own response to it."
        ),
        header=[
            Cell("Scenario"),
            Cell("Class", align="center"),
            Cell("Quantity perturbed"),
            Cell("Form of the perturbation"),
        ],
        rows=[[Cell(name), Cell(cls, align="center"), Cell(quantity), Cell(form)] for name, cls, quantity, form in rows],
        label="ch09_perturbations",
        column_widths=[2200, 900, 2000, 4260],
    )


def _trip_table() -> Table:
    """Generated trip setpoints against the thresholds the supervisory engine actually tests.

    The setpoint column is read from ``package.trips``. The implemented column is read from
    ``package.simulation_defaults`` where the engine uses a field and is stated as a literal where the
    engine hardcodes one. The comparison is the point of the table, so both halves are reported.
    """
    package = _package()
    defaults = package.simulation_defaults
    by_tag = {trip.tag: trip for trip in package.trips}

    def setpoint(tag: str) -> str:
        trip = by_tag.get(tag)
        if trip is None or not trip.setpoints:
            return "none defined"
        parts = []
        for point in trip.setpoints:
            if point.value is None:
                parts.append(f"{point.name}: placeholder")
            elif point.unit == "C":
                parts.append(f"{point.name}: {_kelvin(point.value)} K")
            else:
                parts.append(f"{point.name}: {point.value:g}")
        return "; ".join(parts)

    rows = [
        (
            "RPS-101",
            "High-high fuel salt temperature",
            setpoint("RPS-101"),
            f"fuel temp c at or above {_kelvin(defaults.trip_high_temp_c)} K",
            "agrees",
        ),
        (
            "RPS-102",
            "Low-low primary flow",
            setpoint("RPS-102"),
            f"primary flow frac at or below {defaults.trip_low_primary_flow_frac:g}",
            "agrees",
        ),
        (
            "RPS-103",
            "Loss of heat sink or secondary flow",
            setpoint("RPS-103"),
            f"secondary temp c at or above {_kelvin(defaults.nominal_secondary_temp_c + 50.0)} K, or secondary flow frac at or below 0.55",
            "differs",
        ),
        (
            "RPS-104",
            "Manual trip or loss of power",
            setpoint("RPS-104"),
            "Commanded by the scenario, no measured signal",
            "agrees",
        ),
        (
            "RPS-105",
            "High radiation or off-gas fault",
            setpoint("RPS-105"),
            "offgas health at or below 0.25, or radiation index at or above 0.75, and only in the off-gas scenario",
            "not comparable",
        ),
        (
            "none",
            "High power or flux",
            "no generated setpoint",
            f"power frac at or above {defaults.trip_high_power_frac:g}",
            "unmatched",
        ),
    ]
    return Table(
        caption=(
            "Generated reactor protection system setpoints against the thresholds the supervisory engine "
            "tests in evaluate protection. Three rows do not agree. The heat sink thresholds are "
            "hardcoded in the engine rather than read from the generated setpoints, the radiation setpoint "
            "is a documented placeholder with no value, and the overpower trip the engine applies has no "
            "corresponding entry in the generated setpoint list."
        ),
        header=[
            Cell("Tag", align="center"),
            Cell("Function"),
            Cell("Generated setpoint"),
            Cell("Threshold tested in the engine"),
            Cell("Status", align="center"),
        ],
        rows=[
            [Cell(tag, align="center"), Cell(function), Cell(point), Cell(tested), Cell(status, align="center")]
            for tag, function, point, tested, status in rows
        ],
        label="ch09_trips",
        column_widths=[900, 1900, 2000, 3260, 1300],
    )


def _worked_table() -> Table:
    """Figures of merit from the worked reactivity-insertion run, computed at report build time."""
    config, frame, summary, events = _worked_run()
    defaults = _package().simulation_defaults
    peak_power_time = float(frame.loc[frame["power_frac"].idxmax(), "time_s"])
    peak_fuel_time = float(frame.loc[frame["fuel_temp_c"].idxmax(), "time_s"])
    peak_secondary_time = float(frame.loc[frame["secondary_temp_c"].idxmax(), "time_s"])
    final = frame.iloc[-1]
    trip_event = next((event for event in events if "trip" in str(event["event"]).lower()), None)
    rows = [
        ("Integration steps", f"{len(frame)}", "one row per step at the 2.0 s step over 1800 s"),
        ("Insertion applied", f"{config.event_time_s:.0f} s", f"step of {config.reactivity_step_pcm:.0f} pcm, held thereafter"),
        ("Peak power fraction", f"{summary.max_power_frac:.4f}", f"reached at {peak_power_time:.0f} s"),
        (
            "Trip latched",
            "yes" if summary.trip_latched else "no",
            f"{trip_event['event']} at {float(trip_event['time_s']):.0f} s" if trip_event else "no trip logged",
        ),
        ("Overpower threshold", f"{defaults.trip_high_power_frac:g}", "the trip the peak power crossed"),
        ("Peak fuel temperature", f"{_kelvin(summary.max_fuel_temp_c)} K", f"reached at {peak_fuel_time:.0f} s"),
        ("Peak secondary temperature", f"{_kelvin(summary.max_secondary_temp_c)} K", f"reached at {peak_secondary_time:.0f} s"),
        (
            "High temperature trip setpoint",
            f"{_kelvin(defaults.trip_high_temp_c)} K",
            f"peak fuel temperature stayed {defaults.trip_high_temp_c - summary.max_fuel_temp_c:.0f} K below it",
        ),
        ("Minimum primary flow", f"{summary.min_primary_flow_frac:.3f}", "flow was not the perturbed quantity"),
        ("Drain opened", "yes" if summary.drain_opened else "no", "the drain arms on trip but only opens on a forced condition"),
        ("Final fuel temperature", f"{_kelvin(float(final['fuel_temp_c']))} K", "sitting on the tripped minimum salt temperature floor"),
        ("Final secondary temperature", f"{_kelvin(float(final['secondary_temp_c']))} K", "still falling at the end of the run"),
        ("Final power fraction", f"{float(final['power_frac']):.4f}", "the decay heat correlation, not a physical inventory"),
        ("Final mode", f"{summary.final_mode}", "the mode string the supervisory logic reports"),
        ("Discrete events logged", f"{len(events)}", "written to the event log and to the CSV export"),
    ]
    return Table(
        caption=(
            "Figures of merit from the worked reactivity-insertion transient, computed when this report was "
            "built. The case is the default plant package with a 600 pcm step inserted at 300 s, integrated "
            "for 1800 s at a 2.0 s step. Temperatures are converted from the degrees Celsius the engine "
            "stores."
        ),
        header=[Cell("Quantity"), Cell("Value", align="center"), Cell("Note")],
        rows=[[Cell(name), Cell(value, align="center"), Cell(note)] for name, value, note in rows],
        label="ch09_worked",
        column_widths=[2600, 1700, 5060],
    )


def _integrator_table() -> Table:
    """Integrator settings, typed from the module-level constants in ``numerics.integrators``."""
    rows = [
        ("Method", "Radau", "5th order implicit Runge-Kutta, L-stable, with an analytic Jacobian"),
        ("Point kinetics relative tolerance", "1e-8", "relative tolerance, tighter than SciPy's 1e-3 default"),
        ("Point kinetics absolute tolerance", "1e-12", "absolute tolerance"),
        ("Thermal relative tolerance", "1e-6", "keyword default on thermal-network reference integration"),
        ("Thermal absolute tolerance", "1e-9", "keyword default on thermal-network reference integration"),
        ("Output grid", "601 points", "output point count, a fixed grid independent of the internal steps"),
        ("Maximum internal step", "unbounded", "maximum internal step (s) defaults to None, which becomes infinity"),
        ("Asymptotic fit window", "last 40 percent", "asymptotic fit interval, the first 60 percent is discarded"),
        ("Reportable period ceiling", "1e6 s", "reported-period ceiling, beyond which None is returned"),
        ("Verification window", "16 periods", "verification duration in periods, floored at 60 s by minimum verification duration"),
    ]
    return Table(
        caption=(
            "Numerical controls for the independent reference integrators. Plant transient stages use the separately stated fixed-step and sequential-coupling procedures."
        ),
        header=[Cell("Setting"), Cell("Value", align="center"), Cell("Where it comes from")],
        rows=[[Cell(name), Cell(value, align="center"), Cell(source)] for name, value, source in rows],
        label="ch09_integrator",
        column_widths=[3000, 1700, 4660],
    )


def _actuation_table() -> Table:
    """Every actuation of every generated trip, with its declared delay, read from ``package.trips``."""
    rows: list[list[Cell]] = []
    for trip in _package().trips:
        for actuation in sorted(trip.actuations, key=lambda item: item.sequence):
            rows.append(
                [
                    Cell(trip.tag, align="center"),
                    Cell(f"{actuation.sequence}", align="center"),
                    Cell(actuation.action),
                    Cell(f"{actuation.target}", align="center"),
                    Cell(f"{actuation.delay_s:.0f}", align="center"),
                ]
            )
    return Table(
        caption=(
            "Actuation sequence of every generated trip, with the component tag each step commands and the "
            "declared delay in seconds. The delay column is the design intent recorded by the synthesis. "
            "The supervisory engine implements the 45 s delays, which gate the protective drain, and "
            "implements none of the others, so a zero in this column and a zero in the engine mean the same "
            "thing while the 30 s confirmation delay on RPS-103 does not appear in any trajectory."
        ),
        header=[
            Cell("Trip", align="center"),
            Cell("Step", align="center"),
            Cell("Action"),
            Cell("Target tag", align="center"),
            Cell("Delay (s)", align="center"),
        ],
        rows=rows,
        label="ch09_actuations",
        column_widths=[900, 700, 4200, 2160, 1400],
    )


def _config_field_table() -> Table:
    """Fields of ``SimulationCaseConfig``, with the defaults read from the model rather than retyped."""
    fields = SimulationCaseConfig.model_fields
    meaning = {
        "scenario": (
            "Registry identifier. Validated against REGISTRY ids(), and an unknown value raises with a suggestion.",
            "every case",
        ),
        "duration_s": ("End time of the run. The step count is the integer part of the ratio to time step (s), plus one.", "every case"),
        "dt_s": ("Fixed integration step. Must be positive, and nothing else about it is checked.", "every case"),
        "demand_final_frac": ("Power fraction the controller drives toward after the event.", "load follow step"),
        "reactivity_step_pcm": ("Magnitude of the imposed reactivity step, in pcm.", "reactivity insertion"),
        "manual_trip_time_s": ("Time the commanded trip is issued.", "manual trip, drain down demo"),
        "event_time_s": ("Time the initiating event is applied.", "the other five"),
    }
    rows: list[list[Cell]] = []
    for name, info in fields.items():
        description, used_by = meaning[name]
        default = info.get_default(call_default_factory=False)
        rows.append(
            [
                Cell(f"{name}"),
                Cell(f"{default!r}" if isinstance(default, str) else f"{default:g}", align="center"),
                Cell(used_by, align="center"),
                Cell(description),
            ]
        )
    return Table(
        caption=(
            "Every field of Simulation Case Config with the default read from the model at build time, the "
            "scenarios that read it, and what it controls. Seven fields is the whole configuration surface "
            "of the supervisory engine: there is no field for a ramp rate, a controller gain, a trip "
            "setpoint, or a failure of a protective actuation, because none of those is adjustable."
        ),
        header=[Cell("Field"), Cell("Default", align="center"), Cell("Read by", align="center"), Cell("What it controls")],
        rows=rows,
        label="ch09_config_fields",
        column_widths=[2000, 1200, 2200, 3960],
    )


def _phase_table() -> Table:
    """The worked transient sampled at the phase boundaries, read out of the live frame."""
    config, frame, _, events = _worked_run()
    trip = _trip_event(events)
    trip_time = trip[0] if trip else config.duration_s
    audit = _energy_audit()
    samples: list[tuple[float, str]] = [
        (0.0, "Initial condition"),
        (100.0, "Baseline drift"),
        (config.event_time_s - config.dt_s, "Last step before insertion"),
        (config.event_time_s, "Insertion applied"),
        (config.event_time_s + 8.0, "Power lag responding"),
        (trip_time - config.dt_s, "Last step below the overpower setpoint"),
        (trip_time, "Overpower trip latched"),
        (trip_time + config.dt_s, "First step on the decay correlation"),
        (trip_time + 45.0, "Drain path armed"),
        (600.0, "Cooldown on the primary conductance"),
        (900.0, "Cooldown continuing"),
        (audit["clamp_time_s"], "Fuel node reaches the tripped floor"),
        (float(frame["time_s"].iloc[-1]), "End of the run"),
    ]
    indexed = frame.set_index("time_s")
    rows: list[list[Cell]] = []
    for time_s, phase in samples:
        if time_s not in indexed.index:
            continue
        row = indexed.loc[time_s]
        rows.append(
            [
                Cell(f"{time_s:.0f}", align="center"),
                Cell(phase),
                Cell(f"{float(row['power_frac']):.4f}", align="center"),
                Cell(f"{_kelvin(float(row['fuel_temp_c']))}", align="center"),
                Cell(f"{_kelvin(float(row['secondary_temp_c']))}", align="center"),
                Cell(f"{row['mode']}", align="center"),
            ]
        )
    return Table(
        caption=(
            "The worked reactivity insertion sampled at the boundaries between its phases, read out of the "
            "trajectory at report build time. Temperatures are in kelvin, converted from the degrees Celsius "
            "the engine stores. The mode column is the string the supervisory logic reports, and it changes "
            "once, at the trip."
        ),
        header=[
            Cell("Time (s)", align="center"),
            Cell("Phase"),
            Cell("Power", align="center"),
            Cell("Fuel (K)", align="center"),
            Cell("Secondary (K)", align="center"),
            Cell("Mode", align="center"),
        ],
        rows=rows,
        label="ch09_phases",
        column_widths=[900, 2500, 1100, 1200, 1500, 2160],
    )


def _scenario_peak_table() -> Table:
    """Peak values of the four comparison cases side by side, all run at report build time."""
    rows: list[list[Cell]] = []
    for scenario, _, _frame, summary, events in _scenario_runs():
        spec = REGISTRY.get(scenario)
        trip = _trip_event(events)
        rows.append(
            [
                Cell(f"{scenario}"),
                Cell(spec.category.upper().replace("_", " "), align="center"),
                Cell(f"{summary.max_power_frac:.4f}", align="center"),
                Cell(f"{_kelvin(summary.max_fuel_temp_c)}", align="center"),
                Cell(f"{_kelvin(summary.max_secondary_temp_c)}", align="center"),
                Cell(f"{summary.min_primary_flow_frac:.3f}", align="center"),
                Cell("none" if trip is None else f"{trip[0]:.0f}", align="center"),
                Cell(f"{summary.final_mode}", align="center"),
            ]
        )
    return Table(
        caption=(
            "Peak values of four supervisory scenarios run side by side when this report was built, all on "
            "the default plant package, all for 3600 s at a 2.0 s step, all with the initiating event at "
            "300 s. The trip column is the time the protective trip latched. Peak power for the load follow "
            "case is the initial full-power condition rather than an excursion, because a downward demand "
            "step cannot raise the power."
        ),
        header=[
            Cell("Scenario"),
            Cell("Class", align="center"),
            Cell("Peak power", align="center"),
            Cell("Peak fuel (K)", align="center"),
            Cell("Peak sec. (K)", align="center"),
            Cell("Min flow", align="center"),
            Cell("Trip (s)", align="center"),
            Cell("Final mode", align="center"),
        ],
        rows=rows,
        label="ch09_scenario_peaks",
        column_widths=[1900, 700, 900, 1000, 1150, 900, 900, 1910],
    )


def _scenario_event_table() -> Table:
    """Every event the four comparison cases logged, in the order the engine wrote them."""
    rows: list[list[Cell]] = []
    for scenario, _, _, _, events in _scenario_runs():
        for position, event in enumerate(events):
            rows.append(
                [
                    Cell(f"{scenario}" if position == 0 else ""),
                    Cell(f"{float(event['time_s']):.0f}", align="center"),
                    Cell(str(event["event"])),
                ]
            )
    return Table(
        caption=(
            "Event histories for the four comparison cases. Each entry records a distinct control or protection condition. An armed action can carry a scheduled future time. The event time and action description should therefore be read together."
        ),
        header=[Cell("Scenario"), Cell("Time (s)", align="center"), Cell("Logged event")],
        rows=rows,
        label="ch09_scenario_events",
        column_widths=[2200, 1000, 6160],
    )


def _timestep_table() -> Table:
    """The worked case at six fixed steps, showing what does and does not converge."""
    rows: list[list[Cell]] = []
    for step, frame, summary, events in _timestep_study():
        trip = _trip_event(events)
        peak_time = float(frame.loc[frame["power_frac"].idxmax(), "time_s"])
        rows.append(
            [
                Cell(f"{step:g}", align="center"),
                Cell(f"{len(frame)}", align="center"),
                Cell(f"{summary.max_power_frac:.5f}", align="center"),
                Cell(f"{peak_time:.2f}", align="center"),
                Cell(f"{_kelvin(summary.max_fuel_temp_c)}", align="center"),
                Cell("none" if trip is None else f"{trip[0]:.2f}", align="center"),
                Cell(f"{_kelvin(float(frame['fuel_temp_c'].iloc[-1]))}", align="center"),
            ]
        )
    return Table(
        caption=(
            "The worked reactivity insertion repeated at six fixed steps spanning a factor of 32, run at "
            "report build time. Peak power converges onto the overpower setpoint from above, because the "
            "trip fires on the first sample that reaches the setpoint and the overshoot is the product of "
            "the step and the power slope. Peak fuel temperature converges on a value that the coarsest and "
            "the finest step agree on to within a fraction of a kelvin."
        ),
        header=[
            Cell("Step (s)", align="center"),
            Cell("Rows", align="center"),
            Cell("Peak power", align="center"),
            Cell("Peak at (s)", align="center"),
            Cell("Peak fuel (K)", align="center"),
            Cell("Trip (s)", align="center"),
            Cell("Final fuel (K)", align="center"),
        ],
        rows=rows,
        label="ch09_timestep",
        column_widths=[900, 900, 1200, 1400, 1400, 1300, 2260],
    )


def _verification_table() -> Table:
    """The claim surface of this chapter against the test that holds each claim.

    The status vocabulary is the one ``STATUS.md`` defines, so a reader can carry a row of this table
    straight into that file and find the same word.
    """
    rows = [
        (
            "Point kinetics integration reproduces the inhour period",
            "verified by unit test",
            "the corresponding analytical verification case, seven reactivities from +300 to -5000 pcm, 0.1 percent tolerance",
        ),
        (
            "The inhour relation inverts consistently",
            "verified by unit test",
            "the corresponding analytical verification case, eight periods from +1 s to -1000 s, agreement to 1e-9 relative",
        ),
        (
            "No reactivity gives a period shorter than the slowest precursor",
            "verified by unit test",
            "the corresponding analytical verification case, checked out to -20000 pcm",
        ),
        (
            "The prompt jump amplitude is recovered",
            "verified by unit test",
            "the corresponding analytical verification case, bracketed over the 0.05 s to 0.4 s window",
        ),
        (
            "A scram falls to the prompt-jump value and then onto the precursor tail",
            "verified by unit test",
            "the corresponding analytical verification case, -3000 pcm, monotone tail, strictly positive",
        ),
        (
            "An unperturbed equilibrium initial condition does not drift",
            "verified by unit test",
            "the corresponding analytical verification case for the reference solver and the corresponding analytical verification case for the neutronics engine",
        ),
        (
            "The lumped thermal network conserves energy with no source",
            "verified by unit test",
            "the corresponding analytical verification case, invariant to 1e-8 relative",
        ),
        (
            "A two-node network relaxes to the analytic exponential",
            "verified by unit test",
            "the corresponding analytical verification case, five decades of decay to 1e-5 relative",
        ),
        (
            "The six-node loop energy balance closes",
            "verified by integration test",
            "the corresponding analytical verification case, peak imbalance under 1e-3 of rated power",
        ),
        (
            "Decay heat decays rather than sitting on a floor",
            "verified by unit test",
            "the corresponding analytical verification case, under 0.006 at one day",
        ),
        (
            "A commanded trip latches and opens the drain",
            "verified by integration test",
            "the corresponding analytical verification case",
        ),
        (
            "A planned load follow completes without a protective action",
            "verified by integration test",
            "the corresponding analytical verification case",
        ),
        (
            "A loss of forced circulation trips and establishes natural circulation",
            "verified by integration test",
            "the corresponding analytical verification case",
        ),
        (
            "A freeze plug drain opens for a circulating-fuel architecture",
            "verified by integration test",
            "the corresponding analytical verification case",
        ),
        (
            "The registry is the only scenario library",
            "verified by unit test",
            "the corresponding analytical verification case",
        ),
        (
            "No shipped scenario asserts an initiating event frequency",
            "verified by unit test",
            "the corresponding analytical verification case",
        ),
        (
            "Precursor transport converges to a plug-flow reference",
            "analytical verification",
            "the corresponding analytical verification case, maximum group error decreases under refinement",
        ),
        (
            "Supervisory trajectories against a system code",
            "absent",
            "No comparison exists. The supervisory engine has no reference solution and none is claimed.",
        ),
        (
            "Transient temperatures against measured plant data",
            "unvalidated",
            "No measured transient data is carried in the repository for any variant the synthesis can produce.",
        ),
    ]
    return Table(
        caption=(
            "The transient claim surface of this chapter against the evidence for each claim, using the "
            "status vocabulary of verification evidence. Verified means a test compares the code against a closed-form "
            "result or an asserted property, not against a stored trajectory. Absent and unvalidated are "
            "distinct: absent means the comparison has not been attempted, unvalidated means the data needed "
            "to attempt it is not present."
        ),
        header=[Cell("Claim"), Cell("Status", align="center"), Cell("Evidence")],
        rows=[[Cell(claim), Cell(status, align="center"), Cell(evidence)] for claim, status, evidence in rows],
        label="ch09_verification",
        column_widths=[2900, 1600, 4860],
    )


# --------------------------------------------------------------------------- #
# Sections
# --------------------------------------------------------------------------- #


def _overview(out: Chapter) -> None:
    out.add(
        Paragraph(
            "A steady-state operating point answers one question. It states the temperatures, flows, and "
            "powers at which the plant closes its own energy balance. It says nothing about whether the "
            "plant can get to that point, whether it can leave it safely, or what happens on the way. A "
            "transient calculation answers the second class of question. It takes the operating point as "
            "an initial condition, applies a disturbance, and integrates the coupled system forward in "
            "time. The output is a trajectory rather than a number, and the engineering content is in the "
            "shape of that trajectory: how far a quantity moves, how fast, how long it takes to come back, "
            "and whether a protective action was needed."
        ),
        Paragraph(
            "Chapter 7 developed the point kinetics model and the reactivity balance. Chapter 8 developed "
            "the loop energy balance, the pressure drop, and the heat exchanger closure. Both were "
            "presented at a fixed operating point. This chapter couples them. The coupling is the reason "
            "the transient exists as a separate capability: the neutronics responds to temperature through "
            "the reactivity feedback, the temperature responds to power through the thermal capacitance, "
            "and neither problem has a solution in isolation once the time derivative is retained."
        ),
        Paragraph(
            "Four complementary transient formulations support the analysis. The supervisory model resolves controls, trips, and drain sequencing. The circulating-fuel model resolves power and spatial precursor inventories. The six-node thermal-hydraulic model resolves storage, heat transport, and phase indicators. Independent reference integrators provide tightly converged solutions for defined ordinary differential equations. Table {tab:ch09_engines} summarizes their roles."
        ),
        _engine_table(),
        Paragraph(
            "The four are not redundant and they are not interchangeable. Each was built for a different "
            "question, and reading a result from one as if it came from another is the most likely way to "
            "misuse this chapter. The supervisory engine will tell you whether the protection system acts "
            "and in what order. It will not tell you the prompt power excursion following a reactivity "
            "insertion, because it does not integrate point kinetics. The neutronics engine will tell you "
            "the reactivity balance and the shutdown margin. It will not tell you whether a cold leg "
            "freezes, because it has no phase change model. The thermal hydraulics engine will tell you "
            "whether a freeze plug melts. It carries power as an imposed boundary condition rather than as "
            "a solved variable."
        ),
        Paragraph(
            "Each scenario class in the registry is asked a different question. A normal operation scenario "
            "is asked whether the control system can execute a planned maneuver without the protection "
            "system intervening. An anticipated operational occurrence is asked whether a credible upset "
            "stays inside an operational envelope, so that the plant recovers without a protective action "
            "or with only a benign one. A design basis event is asked whether the protection system acts "
            "in time and whether the plant reaches a stable end state. A beyond design basis event is "
            "asked whether the passive features alone are sufficient when the active ones are gone. The "
            "categories are not severity labels. They are statements about what the calculation is for."
        ),
        Paragraph(
            "The transient formulations support comparative engineering studies over a common design basis. Their physical assumptions and integration procedures are stated below. Numerical refinement is used to assess the response to the selected events. The results identify the parameters and scenarios that warrant more detailed spatial analysis."
        ),
    )


def _coupled_system(out: Chapter) -> None:
    basis = _basis()
    kinetics = basis.kinetics
    defaults = _package().simulation_defaults
    ratio = kinetics.flowing_beta_eff / kinetics.static_beta_eff
    out.add(
        Heading(2, "The coupled system"),
        Paragraph(
            "The system integrated by the neutronics engine is the point kinetics equations of chapter 7 "
            "extended to a circulating fuel, coupled to a four-node lumped thermal network, closed by the "
            "reactivity feedback relation. This section writes the whole system out. The supervisory engine "
            "solves a reduced version of the same structure and the differences are stated where they "
            "arise, because the reduction is severe enough that the two should not be described as the "
            "same model with different parameters."
        ),
        Heading(3, "Point kinetics with circulating precursors"),
        Paragraph(
            "The power equation is the standard point kinetics balance of chapter 7 with one change. In a "
            "solid-fuelled reactor the delayed neutron precursors decay where they were born, so the "
            "delayed source is a single sum over the six groups. In a circulating-fuel reactor the "
            "precursors are carried out of the core by the flow, decay somewhere in the loop, and return "
            "depleted. The delayed source therefore has to be summed over loop regions as well as over "
            "groups, and each region contributes in proportion to how much a neutron born there is worth "
            "to the chain reaction."
        ),
        Equation(
            latex=(
                r"\frac{dP}{dt} = \frac{\rho(t) - \beta_{\mathrm{eff}}}{\Lambda} P "
                r"+ \sum_{i=1}^{6} \lambda_i \sum_{r=1}^{N_r} w_r C_{i,r}"
            ),
            label="ch09_pk_power",
            where=[
                ("P", "reactor power as a fraction of rated, dimensionless"),
                (r"\rho(t)", "total reactivity at time t, dimensionless, reported in pcm"),
                (r"\beta_{\mathrm{eff}}", "effective delayed neutron fraction used in the power equation, dimensionless"),
                (r"\Lambda", "prompt neutron generation time, in seconds"),
                (r"\lambda_i", "decay constant of delayed neutron group i, in reciprocal seconds"),
                ("N_r", "number of loop regions carrying precursors, dimensionless"),
                ("w_r", "neutronic importance weight of region r, dimensionless and unity in the core"),
                ("C_{i,r}", "precursor concentration of group i in region r, in the same normalization as P"),
            ],
        ),
        Paragraph(
            "The precursor equation carries production, decay, and advection. Production is shared among "
            "active core cells in proportion to their salt volume. Decay acts at the group decay constant. "
            "Advection transfers inventory between cells using residence times scaled by the flow fraction. "
            "The indices in the following equations refer to transport cells."
        ),
        Equation(
            latex=(
                r"\frac{dC_{i,r}}{dt} = \frac{\beta_i}{\Lambda} P \, s_r "
                r"- \lambda_i C_{i,r} + \sum_{s=1}^{N_r} A_{rs}(q_p) \, C_{i,s}"
            ),
            label="ch09_pk_precursor",
            where=[
                (r"\beta_i", "absolute yield fraction of delayed neutron group i, dimensionless"),
                (r"s_r", "cell share of core production, proportional to active-core salt volume"),
                (r"A_{rs}", "advection operator, in reciprocal seconds, defined by {eq:ch09_advection}"),
                ("q_p", "primary flow as a fraction of nominal, dimensionless"),
            ],
        ),
        Paragraph(
            "The circulating advection operator forms a closed directed path. Each cell transfers inventory to the next at the reciprocal of its transit time, and the final cell returns inventory to the core. Flow fraction scales these rates. The drain region is handled separately from circulation. Pump coastdown therefore changes both heat transport and the spatial delayed source."
        ),
        Equation(
            latex=(
                r"A_{rr} = -\frac{q_p}{\tau_r}, \quad A_{r+1,r} = +\frac{q_p}{\tau_r}, "
                r"\quad A_{1,N_c} = +\frac{q_p}{\tau_{N_c}}"
            ),
            label="ch09_advection",
            where=[
                (r"\tau_r", "salt residence time in region r, in seconds"),
                ("N_c", "index of the last region in the circulating loop, excluding the drain tank"),
            ],
        ),
        Paragraph(
            "The circulating effective delayed fraction is determined from the stationary transport solution. The importance-weighted decay source gives the delayed contribution to the power amplitude. The same stationary solution supplies the initial precursor field. This consistency makes the initial kinetic state stationary under its reference flow and reactivity."
        ),
        Equation(
            latex=(
                r"""\begin{aligned}
\beta_{\mathrm{eff}}^{\mathrm{flow}} &= \Lambda \sum_{i=1}^{6} \lambda_i \sum_{r=1}^{N_r} w_r \bar{C}_{i,r} \\
(\lambda_i \mathbf{I} - \mathbf{A}) \, \bar{C}_i &= \frac{\beta_i}{\Lambda} \mathbf{s}
\end{aligned}"""
            ),
            label="ch09_beta_flowing",
            where=[
                (r"\beta_{\mathrm{eff}}^{\mathrm{flow}}", "circulating effective delayed neutron fraction, dimensionless"),
                (r"\bar{C}_{i,r}", "equilibrium precursor concentration of group i in region r"),
                (r"\mathbf{A}", "advection operator of {eq:ch09_advection} evaluated at nominal flow"),
                (r"\mathbf{I}", "identity matrix of order N_r"),
                (r"\mathbf{s}", "normalized production weights over the active core cells"),
            ],
        ),
        Paragraph(
            f"For the default graphite-moderated fluoride variant the static sum of the group yields is "
            f"{kinetics.static_beta_eff:.5f} and the circulating value from {{eq:ch09_beta_flowing}} is "
            f"{kinetics.flowing_beta_eff:.5f}, a ratio of {ratio:.3f}. The delayed-fraction basis field on the "
            f"kinetics basis records its derivation from the refined equilibrium balance. The analytical "
            f"transport comparison in chapter 7 checks spatial convergence. The six-group data "
            f"themselves are reported in table {{tab:ch09_dnp}}. The prompt neutron generation time is "
            f"{kinetics.prompt_lifetime_s:.1e} s, and the basis sets the mean generation time equal to it, "
            f"so the two fields on kinetics basis are not independent."
        ),
        tables.delayed_neutron_groups(
            list(zip(kinetics.beta_groups, kinetics.decay_constants_s, strict=True)),
            label="ch09_dnp",
        ),
        Paragraph(
            "The supervisory engine does not integrate any of this. Its power variable is driven by a "
            "quasi-static gain and a first-order lag, described in section 9.3, and its state vector "
            "contains no precursor concentrations at all. That is the single largest difference between the "
            "two engines and it is the reason a reactivity insertion run on the supervisory engine shows no "
            "prompt jump. The distinction matters enough that it is repeated in the limits section."
        ),
        Heading(3, "The lumped thermal network"),
        Paragraph(
            "Every thermal model in the platform is a lumped capacitance network. A node is a volume "
            "assumed to be at a single temperature, it holds a heat capacity, and it exchanges heat with "
            "its neighbours through a conductance. The general form is one first-order equation per node."
        ),
        Equation(
            latex=r"C_n \frac{dT_n}{dt} = Q_n(t, \mathbf{T}) + \sum_{m \neq n} (UA)_{nm} \, (T_m - T_n)",
            label="ch09_thermal_node",
            where=[
                ("C_n", "thermal capacity of node n, in megajoules per kelvin"),
                ("T_n", "temperature of node n, in kelvin"),
                ("Q_n", "heat source applied to node n, in megawatts, which may depend on the whole state"),
                ("(UA)_{nm}", "conductance between nodes n and m, in megawatts per kelvin"),
            ],
        ),
        Paragraph(
            "A symmetric conductance matrix represents paired internal exchanges in the reference thermal network. Off-diagonal entries describe links between nodes. Each diagonal is the negative sum of its row's off-diagonal entries. This construction ensures that internal heat transfers cancel in the total energy balance. The verification comparison evaluates that identity independently of the integrated temperature response."
        ),
        Paragraph(
            "The supervisory engine carries two nodes and writes them out explicitly rather than assembling "
            "a matrix. The fuel node receives the fission and decay power and loses heat to the secondary "
            "node through the primary heat exchanger conductance, scaled by the primary flow fraction with "
            "a floor so that a fully stopped pump still conducts some heat."
        ),
        Equation(
            latex=(
                r"""\begin{aligned}
C_f \frac{dT_f}{dt} &= P_0 \, p(t) - Q_{\mathrm{pass}}(t) \\
&\quad - (UA)_p \max(T_f - T_s, 0) \max(q_p, 0.10)
\end{aligned}"""
            ),
            label="ch09_super_fuel",
            where=[
                ("C_f", f"fuel node capacity, {defaults.fuel_thermal_capacity_mj_per_c:.0f} MJ/K for the default package"),
                ("T_f", "fuel node temperature, in kelvin"),
                ("T_s", "secondary node temperature, in kelvin"),
                ("P_0", f"rated thermal power, {defaults.nominal_power_mwth:.0f} MW"),
                ("p(t)", "power fraction produced by the control and protection model, dimensionless"),
                ("(UA)_p", f"primary conductance, {defaults.primary_heat_transfer_mw_per_c:.2f} MW/K"),
                (r"Q_{\mathrm{pass}}", "passive cooling applied after a trip and after a drain, in megawatts"),
            ],
        ),
        Equation(
            latex=(
                r"""\begin{aligned}
C_s \frac{dT_s}{dt} &= (UA)_p \max(T_f - T_s, 0) \max(q_p, 0.10) \\
&\quad - (UA)_k \max(T_s - T_k, 0) \max(q_s \, a_k, 0.05)
\end{aligned}"""
            ),
            label="ch09_super_secondary",
            where=[
                ("C_s", f"secondary node capacity, {defaults.secondary_thermal_capacity_mj_per_c:.0f} MJ/K"),
                ("(UA)_k", f"sink conductance, {defaults.sink_heat_transfer_mw_per_c:.4f} MW/K"),
                ("T_k", f"sink reference temperature, {_kelvin(defaults.sink_reference_temp_c)} K"),
                ("q_s", "secondary flow as a fraction of nominal, dimensionless"),
                ("a_k", "heat sink availability, dimensionless and unity when the sink is intact"),
            ],
        ),
        Paragraph(
            "The nominal fuel and secondary temperatures define a stationary operating point for the supervisory energy balances. At rated power and unit flow, the primary transfer and external sink each remove the rated thermal input. This equilibrium prevents initialization drift from introducing an unintended temperature-feedback perturbation before the specified event."
        ),
        Equation(
            latex=r"\tau_f = \frac{C_f}{(UA)_p}, \quad \tau_s = \frac{C_s}{(UA)_k}",
            label="ch09_tau",
            where=[
                (
                    r"\tau_f",
                    f"fuel node time constant, {defaults.fuel_thermal_capacity_mj_per_c / defaults.primary_heat_transfer_mw_per_c:.0f} s",
                ),
                (
                    r"\tau_s",
                    f"secondary node time constant, {defaults.secondary_thermal_capacity_mj_per_c / defaults.sink_heat_transfer_mw_per_c:.0f} s",
                ),
            ],
        ),
        Paragraph(
            f"The numbers matter for what follows. The fuel node time constant is "
            f"{defaults.fuel_thermal_capacity_mj_per_c / defaults.primary_heat_transfer_mw_per_c:.0f} s and "
            f"the secondary node time constant is "
            f"{defaults.secondary_thermal_capacity_mj_per_c / defaults.sink_heat_transfer_mw_per_c:.0f} s. "
            f"The adiabatic heat-up rate at rated power, obtained by setting every loss term in "
            f"{{eq:ch09_super_fuel}} to zero, is "
            f"{defaults.nominal_power_mwth / defaults.fuel_thermal_capacity_mj_per_c:.3f} K/s. That is a "
            f"slow reactor. It means a complete loss of heat removal at full power needs on the order of "
            f"{(defaults.trip_high_temp_c - defaults.nominal_fuel_temp_c) * defaults.fuel_thermal_capacity_mj_per_c / defaults.nominal_power_mwth / 60.0:.0f} "
            f"minutes to drive the fuel node from its nominal temperature to the high temperature trip "
            f"setpoint, and it explains why almost no scenario in the supervisory engine trips on "
            f"temperature. They trip on flow, on power, or on command, long before the thermal inertia is "
            f"worked through."
        ),
        Paragraph(
            "The neutronics engine carries four nodes and derives its two principal conductances the same "
            "way, from the rated power divided by a declared nominal temperature difference. Its primary "
            f"conductance is the rated power divided by the nominal core temperature rise of 70 K, giving "
            f"{basis.nominal_power_mwth / 70.0:.3f} MW/K, and its sink conductance is the rated power "
            f"divided by the difference between the nominal secondary temperature and a fixed sink "
            f"temperature of 353 K. The moderator and structure nodes are coupled to the fuel node through "
            f"conductances that are fixed multiples of the rated power rather than derived from the nominal "
            f"temperatures, which is discussed in section 9.10 because it means those two nodes are not at "
            f"a fixed point at the start of a run."
        ),
        Heading(3, "Node count and what each node represents"),
        Paragraph(
            "The number of nodes is the single most consequential modelling choice in a lumped thermal "
            "network, because it fixes what the model can and cannot resolve. Table {tab:ch09_nodes} lists "
            "the inventory for all three engines."
        ),
        _node_table(),
        Paragraph(
            "The supervisory engine has two nodes and the reason is that two is the minimum number that can "
            "represent a heat source and a heat sink with a transport resistance between them. One node "
            "cannot: with a single capacitance there is no temperature difference to drive heat transfer, "
            "and the loss of heat sink scenario becomes indistinguishable from a loss of flow scenario. Two "
            "nodes give the model a primary temperature that the reactivity feedback can read and a "
            "secondary temperature that the heat rejection path can degrade independently. That is exactly "
            "the resolution the supervisory questions need, which are about the ordering and timing of "
            "protective actions rather than about temperatures."
        ),
        Paragraph(
            "The neutronics engine has four because the reactivity feedback in {eq:ch09_feedback} reads "
            "three separate temperatures with three separate coefficients. A fuel temperature coefficient "
            "acts on a timescale set by the salt capacitance. A moderator temperature coefficient acts on a "
            "much longer timescale set by the graphite mass, and in a thermal spectrum graphite reactor the "
            "two coefficients can have different signs and very different magnitudes. Lumping them would "
            "erase the distinction that makes the feedback interesting. The structure node exists because "
            "the vessel is a third thermal mass with a third time constant and its own small coefficient. "
            "The fourth node is the secondary side, which closes the energy balance."
        ),
        Paragraph(
            "The thermal hydraulics engine has six because it is asked about locations rather than about "
            "mechanisms. A freeze in a cold leg, a plug in a transfer line, and a drain tank that has to "
            "accept an inventory and cool it are all questions about a specific place in the plant, and a "
            "place has to be a node before its temperature can be asked for. The six are the core salt, "
            "the graphite, the vessel wall, the intermediate loop, the balance of plant fluid, and the "
            "drain tank. Adding a seventh would be straightforward and the assembly code does not care, but "
            "six is the number of distinct locations the scenario set asks about."
        ),
    )


def _feedback(out: Chapter) -> None:
    basis = _basis()
    feedback = basis.feedback
    defaults = _package().simulation_defaults
    out.add(
        Heading(2, "The feedback loop"),
        Paragraph(
            "Temperature feedback connects thermal storage to the neutron-amplitude equation. The reactivity response changes power, which changes the thermal source. Flow also affects precursor transport. Each feedback contribution is expressed as a prescribed coefficient multiplied by a departure from its reference state."
        ),
        Equation(
            latex=(
                r"""\begin{aligned}
\rho &= \rho_{\mathrm{ctrl}} + \alpha_f \Delta T_f + \alpha_m \Delta T_m + \alpha_c \Delta T_c \\
&\quad + \alpha_\rho (\phi - 1) + \alpha_v \varepsilon + \alpha_x \chi + \rho_{\mathrm{ext}}(t)
\end{aligned}"""
            ),
            label="ch09_feedback",
            where=[
                (r"\rho_{\mathrm{ctrl}}", "control element worth, positive when the rods are withdrawn from the reference position"),
                (r"\alpha_f", f"fuel temperature coefficient, {feedback.fuel_pcm_per_c:+.2f} pcm/K"),
                (r"\Delta T_f", "fuel temperature departure from nominal, in kelvin"),
                (r"\alpha_m", f"moderator temperature coefficient, {feedback.moderator_pcm_per_c:+.2f} pcm/K"),
                (r"\Delta T_m", "moderator temperature departure from nominal, in kelvin"),
                (r"\alpha_c", f"structure temperature coefficient, {feedback.structure_pcm_per_c:+.2f} pcm/K"),
                (r"\Delta T_c", "structure temperature departure from nominal, in kelvin"),
                (r"\alpha_\rho", f"density coefficient, {feedback.density_pcm_per_frac:+.0f} pcm per unit density fraction"),
                (r"\phi", "salt density as a fraction of the nominal value, dimensionless"),
                (r"\alpha_v", f"void coefficient, {feedback.void_pcm_per_frac:+.0f} pcm per unit gas fraction"),
                (r"\varepsilon", "entrained gas volume fraction, dimensionless"),
                (r"\alpha_x", f"composition coefficient, {feedback.composition_pcm_per_frac:+.0f} pcm per unit poison penalty"),
                (r"\chi", "composition penalty combining xenon, precipitated poison, and precipitated fissile material"),
                (r"\rho_{\mathrm{ext}}", "externally imposed reactivity from the scenario, in pcm"),
            ],
        ),
        Paragraph(
            "Table {tab:ch09_feedback} gives the feedback coefficients assigned to the reference variant. The synthesis parameterization assigns negative temperature coefficients. These are prescribed reduced-model inputs. A concept-specific evaluation can replace them with coefficients calculated for its geometry, composition, and neutron spectrum."
        ),
        _feedback_table(),
        Paragraph(
            "The sign of the fuel temperature coefficient is the single most important number in the table, "
            "and the physical statement behind it is worth writing out rather than asserting. Suppose the "
            "reactor is critical at its nominal temperature and a small positive reactivity is inserted. The "
            "power rises. Because the fuel salt has a finite heat capacity and the heat removal rate has "
            "not yet changed, the fuel temperature rises. Because the coefficient is negative, the rising "
            "temperature subtracts reactivity. The power stops rising when the temperature has risen far "
            "enough that the negative feedback exactly cancels the inserted reactivity. The reactor does not "
            "need an operator, a control rod, or a protection system to stop the excursion. It stops itself, "
            "at a new temperature, and the power returns to whatever the heat removal rate will sustain."
        ),
        Paragraph(
            f"The magnitude sets the price of that self-limitation in temperature. With a fuel coefficient "
            f"of {feedback.fuel_pcm_per_c:.2f} pcm/K, cancelling an inserted 600 pcm requires a fuel "
            f"temperature rise of {600.0 / abs(feedback.fuel_pcm_per_c):.0f} K if the fuel node carries the "
            f"whole burden. Adding the moderator coefficient of {feedback.moderator_pcm_per_c:.2f} pcm/K "
            f"once the graphite has warmed reduces that, but the graphite time constant is long, so the "
            f"early part of the transient is carried almost entirely by the fuel. A design with a weaker "
            f"coefficient pays more temperature for the same reactivity, which is why the coefficient rather "
            f"than merely its sign has to be reported."
        ),
        Paragraph(
            "Negative temperature feedback reduces power as temperature rises. The final temperature depends on the insertion, heat storage, and heat rejection. An excursion can remain bounded while exceeding a material temperature criterion. Transient interpretation therefore includes both power response and temperature response."
        ),
        Paragraph(
            "The supervisory engine reduces {eq:ch09_feedback} to a single term. It reads only the fuel "
            "temperature and applies a single coefficient held on reference operating conditions."
        ),
        Equation(
            latex=r"\rho_T = \alpha_T \, (T_f - T_{f,0})",
            label="ch09_super_feedback",
            where=[
                (r"\rho_T", "temperature feedback reactivity in the supervisory engine, in pcm"),
                (r"\alpha_T", f"temperature coefficient (pcm/K), {defaults.negative_temp_feedback_pcm_per_c:+.1f} pcm/K"),
                ("T_{f,0}", f"nominal fuel temperature, {_kelvin(defaults.nominal_fuel_temp_c)} K"),
            ],
        ),
        Paragraph(
            "The net reactivity in the supervisory engine is then assembled with a control term that is an "
            "explicit compensator on the feedback rather than a physical rod worth. The controller computes "
            "a bias from the demand error, subtracts the temperature feedback from it, clamps the result to "
            "the available rod authority, and the net reactivity is that clamped value plus the imposed "
            "scenario reactivity plus the temperature feedback again."
        ),
        Equation(
            latex=(
                r"\rho_{\mathrm{net}} = \max\left(-\rho_a, \min\left(\rho_a, g_d (d - 1) - \rho_T\right)\right) "
                r"+ \rho_{\mathrm{ext}} + \rho_T"
            ),
            label="ch09_super_net",
            where=[
                (r"\rho_a", f"rod authority pcm, {defaults.rod_authority_pcm:.0f} pcm"),
                ("g_d", "demand bias gain, 650 pcm per unit of demand error"),
                ("d", "demanded power fraction, dimensionless"),
                (r"\rho_{\mathrm{ext}}", "reactivity imposed by the scenario, in pcm"),
            ],
        ),
        Paragraph(
            "That structure has a consequence that is easy to miss and important to state. While the "
            "controller is inside its authority, the clamp is inactive and the temperature feedback term "
            "cancels exactly against the compensator, so the net reactivity is the demand bias plus the "
            "imposed scenario reactivity and nothing else. The temperature feedback has no effect on the "
            f"trajectory until the demand bias plus the feedback exceeds {defaults.rod_authority_pcm:.0f} "
            "pcm. In other words the self-limiting behaviour described above is present in the neutronics "
            "engine and is suppressed in the supervisory engine by its own rod controller. A reader who "
            "wants to see temperature feedback arrest an excursion has to use the neutronics engine."
        ),
        Paragraph(
            "The last piece of the supervisory loop is how a reactivity becomes a power. There is no "
            "kinetics equation. The net reactivity is converted to a requested power fraction by a fixed "
            "gain, penalties for degraded hydraulics and a degraded sink are subtracted, the request is "
            "clamped, and the actual power relaxes toward the request with a first-order lag."
        ),
        Equation(
            latex=(
                r"""\begin{aligned}
p^{*} &= d + \frac{\rho_{\mathrm{net}}}{2.2 \, \rho_a} - 0.25 \max(0, 0.9 - q_p) - \Delta p_k \\
\frac{dp}{dt} &= \frac{p^{*} - p}{\tau_p}
\end{aligned}"""
            ),
            label="ch09_super_power",
            where=[
                ("p^{*}", "requested power fraction, clamped to the interval 0.0 to 1.20"),
                (r"2.2 \, \rho_a", f"the reactivity-to-power gain denominator, {2.2 * defaults.rod_authority_pcm:.0f} pcm per unit power"),
                (r"\Delta p_k", "sink penalty, 0.12 scaled by the shortfall once sink availability falls below 0.5"),
                (r"\tau_p", "power response lag, 16 s"),
                ("p", "actual power fraction, clamped to the interval 0.0 to 1.25"),
            ],
        ),
        Paragraph(
            f"The gain denominator of {2.2 * defaults.rod_authority_pcm:.0f} pcm per unit of power fraction "
            "is a calibration constant with no derivation behind it. It is the number that makes a plausible "
            "reactivity insertion produce a plausible power change, and it plays the role that the prompt "
            "neutron generation time and the delayed fraction play in real kinetics. Section 9.10 returns to "
            "this. Figure {fig:ch09_reactivity} shows what the neutronics engine reports instead, which is "
            "the decomposed reactivity balance with every term in {eq:ch09_feedback} plotted separately."
        ),
        Figure(
            caption=(
                "Reactivity balance during a transient, as produced by the second row of the step 3 "
                "transient dashboard. Each component of {eq:ch09_feedback} is plotted separately in pcm "
                "against time, with the control term, the three temperature terms, the density and void "
                "terms, the composition term, and the externally imposed term shown as separate traces, and "
                "their sum overlaid. The event time and the trip time are marked as vertical rules."
            ),
            label="ch09_reactivity",
            placeholder="Figure: reactivity component decomposition against time, step 3 transient dashboard row 2",
        ),
        Paragraph(
            "The decomposition is the most useful single diagnostic the transient produces, because it "
            "converts the question of why the power did what it did into an arithmetic identity that can be "
            "read off the plot. If the power fell and the only negative term is the fuel temperature, the "
            "transient was arrested by feedback. If the only negative term is the control worth, it was "
            "arrested by the rods. Those are different safety arguments and the plot distinguishes them."
        ),
    )


def _integration(out: Chapter) -> None:
    out.add(
        Heading(2, "Time integration and coupled stages"),
        Paragraph(
            "The prompt neutron response, delayed precursor decay, fluid transport, and thermal storage introduce widely separated time scales. An implicit kinetics method permits stable integration across the rapidly decaying modes. Accuracy is still assessed by step refinement. Stability alone does not establish an accurate power history or a resolved event time."
        ),
        Heading(3, "Independent reference integration"),
        Paragraph(
            "The reference point-kinetics and thermal-network calculations use the fifth-order Radau IIA method with an analytical Jacobian. An embedded error estimate controls the internal step length. Relative and absolute tolerances are specified separately. A fixed output grid samples the continuous numerical solution independently of the internal accepted steps."
        ),
        _integrator_table(),
        Heading(3, "Plant integration sequence"),
        Paragraph(
            "The plant calculation advances kinetics, thermal states, flow, and control states in a prescribed sequence. The current thermal and hydraulic states supply feedback and transport coefficients to the kinetics stage. The resulting power supplies the thermal source. Updated temperatures affect the next stage through material properties and reactivity. This sequential exchange is a separate numerical approximation from the implicit solve inside the kinetics stage."
        ),
        Paragraph(
            "Circulating-fuel kinetics uses variable-step BDF2 by default. Backward Euler remains available for comparison and supplies startup and restart stages. A scheduled event is placed on an integration boundary. The state at the initial time is recorded before advancement. The final stage is shortened to end at the requested final time. These conventions preserve a direct relationship between reported time and integrated state."
        ),
        Paragraph(
            "The reduced six-node thermal-hydraulic model has its own integration sequence. Its flow and drain-relocation relaxation updates use the exact exponential response for a target held fixed during each stage. Thermal exchanges and external heat sources are then assembled with the declared node capacities. The time-step studies retain the complete sequence, including its sequential coupling."
        ),
        _actuation_table(),
        Paragraph(
            "An event history identifies the time and cause of protective actions. Continuous trajectories and discrete events are interpreted together. A temperature peak can move when a smaller time step changes the first sampled threshold crossing. Event timing is therefore examined alongside peak magnitude when assessing a transient refinement study."
        ),
    )


def _registry(out: Chapter) -> None:
    total = len(REGISTRY)
    with_frequency = sum(1 for spec in REGISTRY if spec.frequency_per_year is not None)
    external = sum(1 for spec in REGISTRY if spec.externally_initiated)
    counts = {category: len(REGISTRY.by_category(category)) for category in ("normal_operation", "aoo", "dbe", "bdbe")}
    out.add(
        Heading(2, "The scenario registry"),
        Paragraph(
            "The common scenario catalogue defines the initiating event, category, applicable plant configurations, and perturbation parameters for each transient. Table {tab:ch09_scenarios} lists the cases used by the evaluation framework. A shared definition supports comparison between the different physical formulations."
        ),
        tables.scenario_catalogue(label="ch09_scenarios"),
        Paragraph(
            "Scenario categories and physical perturbations are defined consistently across the transient formulations. Load following changes demand, pump events change forced circulation, and heat-sink events alter heat rejection. A case is selected according to its physical applicability to the declared plant. The same initiating event is therefore interpreted consistently when the response is examined with different model resolutions."
        ),
        _spec_field_table(),
        Paragraph(
            "Three fields carry most of the structure. The category field is restricted to the four event "
            "classes, and the restriction is enforced against the step 1 catalog rather than against a local "
            "list, so the two cannot drift. The families field is an ordered tuple rather than a set, "
            "because the order carries information: the first entry is the family the scenario is primarily "
            "an instance of, which is what the single-valued legacy contract reports, while membership tests "
            "use the whole tuple. Making it a tuple of several families is what resolved the drift, because "
            "a load follow genuinely is both a reactivity event and a thermal hydraulic event and the "
            "previous single-valued field forced a choice between two correct answers."
        ),
        Paragraph(
            "Perturbation parameters define the initiating event for each case. Event time denotes pump actuation in a circulation case and heat-sink loss in a cooling case. The scenario definition states this physical interpretation together with the magnitude and time dependence of the change."
        ),
        Paragraph(
            f"The four categories partition the registry as follows: {counts['normal_operation']} normal "
            f"operation scenarios, {counts['aoo']} anticipated operational occurrences, {counts['dbe']} "
            f"design basis events, and {counts['bdbe']} beyond design basis events. A normal operation "
            f"scenario represents something the plant is expected to do routinely, so the question is "
            f"whether the control system can do it without the protection system intervening. An anticipated "
            f"operational occurrence represents a fault expected at least once in the plant lifetime, so the "
            f"question is whether the plant stays inside an operational envelope. A design basis event is "
            f"credible but not expected, so the question is whether the protection system acts and whether a "
            f"stable end state is reached. A beyond design basis event is not expected at all, so the "
            f"question is what the passive features alone achieve."
        ),
        Paragraph(
            f"A fifth value, external, was used by the old libraries as a sentinel meaning that a scenario "
            f"should be offered regardless of which event classes the user selected. That conflated how a "
            f"scenario is initiated with how likely it is, and it put a value in the category field that the "
            f"step 1 catalog does not define. The sentinel is now the separate externally initiated flag, "
            f"which {external} scenarios carry, and those two scenarios also carry a real event class: a "
            f"station blackout and a seismic loss of power are both beyond design basis events. The flag "
            f"causes is applicable to return true unconditionally, on the reasoning that a plant does not "
            f"get to opt out of a seismic event by leaving a checkbox clear."
        ),
        Paragraph(
            f"Now the frequency field, which is the one that connects this chapter to chapter 11. "
            f"frequency per year exists because licensing basis event work needs an initiating event "
            f"frequency to place a scenario in a frequency band and compare it against a dose target. Of the "
            f"{total} scenarios in the registry, {with_frequency} carry an assigned frequency and "
            f"{total - with_frequency} do not. Every one of them leaves the field at None, and the frequency "
            f"column of table {{tab:ch09_scenarios}} reads not assigned for all {total} rows."
        ),
        Paragraph(
            "An initiating-event frequency is reported only when a source and value have been assigned. An unassigned frequency remains unspecified. A frequency uncertainty requires a corresponding central value and evidence basis. The present catalogue can support deterministic transient studies without assigning a probabilistic frequency to each scenario."
        ),
        Paragraph(
            "Event-frequency estimation is a cited-data task. The frequency bands described in Chapter 11 provide the classification framework. A scenario can be assigned to a band once its annual frequency and source have been established. The deterministic response and the frequency evidence are recorded separately."
        ),
        Paragraph(
            "The last structural property of the registry worth stating is the engine mapping. The engines "
            "field names which of the three engines can run a scenario, and the counts are checked by test: "
            "seven scenarios for the supervisory engine, sixteen for the neutronics engine, and twelve for "
            "the thermal hydraulics engine. Those sum to more than the registry size because several "
            "scenarios are offered to more than one engine, and loss of heat sink is offered to all three. "
            "A test also asserts that every scenario is reachable from at least one engine, so the registry "
            "cannot accumulate a specification that nothing can run."
        ),
    )


def chapter() -> Chapter:
    out = Chapter("TRANSIENT SIMULATION AND SCENARIO RESULTS")
    _overview(out)
    _coupled_system(out)
    _feedback(out)
    _integration(out)
    _registry(out)
    _results(out)
    from msr_em.report.content.advanced_methods import kinetics_derivation, relocation_derivation

    kinetics_derivation(out)
    relocation_derivation(out)
    return out


def _results(out: Chapter) -> None:
    config, frame, summary, events = _worked_run()
    out.add(
        Heading(2, "Computed reference cases"),
        Paragraph(
            f"The worked reactivity insertion starts at {config.event_time_s:.0f} s. "
            f"It produces {len(frame)} recorded states and {len(events)} logged events over "
            f"{config.duration_s:.0f} s. The tables below are calculated from the saved trajectories."
        ),
        _worked_table(),
        _scenario_peak_table(),
        _scenario_event_table(),
        _timestep_table(),
        Paragraph(
            "The time step study repeats the same case at six fixed steps. The event table records "
            "which protection and control actions occurred. Together they show how the numerical "
            "trajectory and supervisory logic respond to the same declared perturbation."
        ),
    )
