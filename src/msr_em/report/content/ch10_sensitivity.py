"""Chapter 10. Sensitivity and uncertainty analysis: the sampling scheme, the index, and its limits.

The worked study in this chapter is run when the chapter is built, not transcribed. Every ranked index,
every time slice, and every sample-size comparison comes from
:func:`msr_em.sensitivity.run_simulation_sensitivity` called on the default design, so the numbers in the
report and the numbers the platform produces cannot differ. The cost is about fifteen seconds of build
time, which buys a worked example that cannot go stale.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, bullets
from msr_em.report.ooxml import Cell

__all__ = ["chapter"]

#: Quantity of interest for the worked study. A fuel temperature is chosen because it is the response
#: every parameter in the input set can reach, and because it is the response a safety case is built on.
_QOI = "fuel_temp_c"

#: ``(n_samples, seed)`` pairs run for the worked study. 60 and 42 are the defaults of
#: ``run_simulation_sensitivity``; the others exist to report how far the index moves when only the
#: sampling changes.
_RUNS: tuple[tuple[int, int], ...] = ((30, 42), (60, 42), (120, 42), (60, 7))

#: The reference run, whose ranking is the one the prose quotes.
_BASE: tuple[int, int] = (60, 42)

#: Times at which the time-resolved indices are tabulated, in seconds.
_SLICES: tuple[float, ...] = (0.0, 300.0, 900.0, 1800.0, 3600.0)


@lru_cache(maxsize=1)
def _study() -> dict[str, Any]:
    """Run the worked sensitivity study on the default design and hold everything the chapter quotes.

    Imported inside the function because :mod:`msr_em.sensitivity` imports Plotly at module scope and
    Plotly is an optional dependency of the package. A core install must still be able to build the
    report.

    A ``None`` result is raised rather than worked around. ``run_simulation_sensitivity`` returns ``None``
    when too few samples completed or when the requested column is absent, and a chapter that quietly
    skipped its own worked example would be worse than a build that stops.
    """
    from msr_em import synthesize_design
    from msr_em.models import SimulationCaseConfig
    from msr_em.sensitivity import run_simulation_sensitivity, simulation_uncertain_params
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    package = synthesize_design(scope)
    config = SimulationCaseConfig()
    params = list(simulation_uncertain_params(package))

    runs: dict[tuple[int, int], Any] = {}
    for samples, seed in _RUNS:
        frame = run_simulation_sensitivity(package, config, params, _QOI, n_samples=samples, seed=seed)
        if frame is None:
            raise RuntimeError(f"the worked sensitivity study returned no result at N={samples}, seed={seed}")
        runs[(samples, seed)] = frame

    flat = run_simulation_sensitivity(package, config, params, "power_frac", n_samples=_BASE[0], seed=_BASE[1])
    if flat is None:
        raise RuntimeError("the degenerate-case demonstration returned no result")

    return {"config": config, "params": params, "runs": runs, "flat": flat}


def _means(frame: Any, params: list[Any]) -> dict[str, float]:
    """Time-averaged index per parameter, which is the quantity the ranking bar chart plots."""
    return {item.name: float(frame[item.name].mean()) for item in params}


def _ranked(frame: Any, params: list[Any]) -> list[tuple[Any, float]]:
    means = _means(frame, params)
    return sorted(((item, means[item.name]) for item in params), key=lambda pair: -pair[1])


def _percent(value: float) -> str:
    return f"{value * 100:.1f} %"


@lru_cache(maxsize=1)
def _output_columns() -> dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]]:
    """The real-valued and the non-numeric columns of each engine's history frame.

    Read off live frames rather than transcribed, because the set of columns a sweep can target is
    exactly the set of columns the engine writes. The split by dtype matters: the drivers accept any
    column name and do not check that the series is real valued, so the second group is the set of names
    that will produce an index without producing a meaning.
    """
    from msr_em import (
        build_step3_default_config,
        build_step4_default_config,
        run_step3_analysis,
        run_step4_analysis,
        synthesize_design,
    )
    from msr_em.models import SimulationCaseConfig
    from msr_em.simulation import simulate_case
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    package = synthesize_design(scope)
    supervisory, _, _ = simulate_case(package, SimulationCaseConfig())
    step3 = run_step3_analysis(scope, package, build_step3_default_config(scope))
    step4 = run_step4_analysis(scope, package, build_step4_default_config(scope), step3_bundle=step3)

    out: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {}
    for key, frame_name, frame in (
        ("simulation", "`simulate_case` frame", supervisory),
        ("step3", "`transient_history`", step3.transient_history),
        ("step4", "`thermal_history`", step4.thermal_history),
    ):
        numeric: list[str] = []
        other: list[str] = []
        for column in frame.columns:
            if column == "time_s":
                continue
            kind = frame[column].dtype.kind
            (numeric if kind in "fiu" else other).append(column)
        out[key] = (frame_name, tuple(numeric), tuple(other))
    return out


@lru_cache(maxsize=1)
def _design_correlation() -> tuple[tuple[int, float, float, float], ...]:
    """Worst spurious pairwise correlation in the sampler's design matrix, measured.

    ``_lhs`` is private, and it is called here because the design matrix is not otherwise reachable
    through the module's public surface. The measurement is the point: the sampler stratifies each column
    independently and applies no rank-correlation control, so the columns of a finished design are only
    approximately orthogonal, and the regression that follows assumes rather more than that.

    Returns one row per sample size: the size, the mean over 200 seeds of the largest absolute
    off-diagonal correlation, the worst of those 200, and the value at the default seed of 42.
    """
    import numpy as np

    from msr_em.sensitivity import _lhs

    dimension = len(_study()["params"])
    rows: list[tuple[int, float, float, float]] = []
    for samples in (30, 60, 120):
        worst: list[float] = []
        for seed in range(200):
            design = _lhs(samples, dimension, np.random.default_rng(seed))
            matrix = np.corrcoef(design.T)
            np.fill_diagonal(matrix, 0.0)
            worst.append(float(np.abs(matrix).max()))
        at_default = worst[_BASE[1]]
        rows.append((samples, float(np.mean(worst)), float(np.max(worst)), at_default))
    return tuple(rows)


def chapter() -> Chapter:
    out = Chapter("SENSITIVITY AND UNCERTAINTY ANALYSIS")
    out.add(
        Paragraph(
            "A sensitivity number reported without its method is not an engineering result. It is a "
            "ranking of parameter names with a decimal attached, and a reader has no way to tell whether "
            "it came from a derivative, from a regression on a sample, or from a difference between two "
            "runs. The three answer different questions, they can disagree about which parameter matters "
            "most, and the disagreement is not a numerical detail. This chapter therefore states the "
            "method before it states any number, and it states what the code actually does rather than "
            "what a sensitivity chapter conventionally describes."
        ),
        Paragraph(
            "The short statement of what the platform implements is this. The module "
            "`msr_em.sensitivity` does not compute a derivative. It draws a Latin hypercube sample over "
            "declared intervals on a fixed list of input parameters, re-runs the analysis engine once per "
            "sample, fits a linear regression of the standardised response on the standardised inputs at "
            "every time step, squares the regression coefficients, and normalises the squares to sum to "
            "one. The result is a time-resolved variance budget. It is a global measure over the declared "
            "intervals, not a local derivative, and the chapter is organised around that distinction "
            "because the interpretation of every table here depends on it."
        ),
        Paragraph(
            "Two further statements belong at the front, because they bound what follows. First, the "
            "property uncertainty the platform carries is never propagated into an engine result. Every "
            "property value that leaves `msr_em.properties` has a standard deviation attached, and no "
            "engine consumes it. The sensitivity module perturbs engine configuration parameters instead, "
            "over intervals defined in its own source and unconnected to the property registry. Second, "
            "there is no test anywhere in the suite that exercises the sensitivity module, and the "
            "capability matrix records it as unvalidated on that basis. Both statements are developed at "
            "length below. Neither is a criticism of the method; both are limits on what a number "
            "produced by the method can be used for."
        ),
    )

    out.add(
        Heading(2, "Why a fast model is swept and a slow model is not"),
        Paragraph(
            "The argument for a reduced-order platform is not that a reduced-order answer is better than a "
            "high-fidelity one. It plainly is not. The argument is that a model which runs in a second can "
            "be run a thousand times, and a model which runs overnight cannot. That difference is not one "
            "of degree. It changes the class of question the model can answer."
        ),
        Paragraph(
            "A model that is run once answers a question about a design point. Given this power, this "
            "loop, this heat exchanger conductance, what is the peak fuel temperature. That is a useful "
            "answer and it is the answer a coupled multiphysics calculation is built to give well "
            "[@Mar211] [@Tan24]. A model that can be run a thousand times answers a different question. "
            "Given that the heat exchanger conductance is known to within twenty per cent and the rated "
            "power to within seven, which of the two should the next measurement campaign reduce, and by "
            "how much would the peak temperature band narrow if it did. The second question is the one "
            "that decides where money goes."
        ),
        Paragraph(
            "The worked study in this chapter took sixty runs of a one hour transient at a two second "
            f"time step, which is {_BASE[0]} evaluations of a {int(_study()['config'].duration_s / _study()['config'].dt_s)} "
            "step integration, and it completed in a few seconds. The same sweep against a coupled "
            "neutronics and thermal hydraulics model with a real mesh is a cluster job measured in days. "
            "This is the whole of the case for the reduced-order layer, and it is also the whole of the "
            "case for reading its output with care, since the sweep is cheap precisely because the model "
            "underneath it is simple."
        ),
        Paragraph(
            "It is worth being exact about what a local derivative does and does not tell you, because the "
            "platform reports something else and the difference is easy to lose. A local derivative of the "
            "response with respect to one input, evaluated at one design point, answers the question: if I "
            "change this input by a small amount and hold everything else fixed, how much does the "
            "response move. It is the right question when the change really is small, when the response is "
            "smooth, and when a gradient is what is wanted, as in an optimisation or in a first-order "
            "error propagation."
        ),
        Paragraph(
            "A local derivative does not answer four questions that engineers routinely ask of a "
            "sensitivity table. It does not say how much of the response variation is due to each input, "
            "because that requires the size of each input's uncertainty as well as the derivative. It does "
            "not say whether two inputs interact, because a derivative with respect to one input holds the "
            "others fixed by construction. It does not say whether the ranking survives away from the "
            "design point, because a derivative is a statement about a point and the model may be strongly "
            "curved. And it says nothing about a threshold: a trip setpoint, a freezing margin, or a "
            "boiling margin is a discontinuity, and a derivative evaluated on one side of a discontinuity "
            "carries no information about the other side."
        ),
        Paragraph(
            "The platform's sampled variance budget answers the first of those four and part of the third, "
            "because it averages over a declared interval rather than evaluating at a point. It does not "
            "answer the second, because the regression it fits has no interaction terms. It answers the "
            "fourth only in the weak sense that a threshold crossed by some samples and not by others will "
            "show up as a response variance the linear fit cannot explain, which the platform computes and "
            "then discards. All four statements are developed in the sections that follow."
        ),
    )
    return out


# --------------------------------------------------------------------------- #
# Tables specific to this chapter
# --------------------------------------------------------------------------- #


def _ranking_table() -> Table:
    """The worked study's ranking, sorted by the index the platform reports."""
    study = _study()
    params = study["params"]
    frame = study["runs"][_BASE]
    ranking = _ranked(frame, params)
    total = sum(value for _, value in ranking)
    rows: list[list[Cell]] = []
    for position, (item, value) in enumerate(ranking, start=1):
        series = frame[item.name]
        rows.append(
            [
                Cell(str(position), align="center"),
                Cell(f"`{item.name}`"),
                Cell(_percent(value), align="center"),
                Cell(_percent(float(series.min())), align="center"),
                Cell(_percent(float(series.max())), align="center"),
                Cell(f"{item.lower:.3g} to {item.upper:.3g} {item.units}".strip()),
            ]
        )
    rows.append(
        [
            Cell("", align="center"),
            Cell("Sum", bold=True),
            Cell(_percent(total), align="center", bold=True),
            Cell("", align="center"),
            Cell("", align="center"),
            Cell(""),
        ]
    )
    return Table(
        caption=(
            f"Worked sensitivity study for the default {int(_study()['config'].duration_s)} s "
            f"`{_study()['config'].scenario}` case, ranked by the time-averaged normalised SRC squared "
            f"index for the `{_QOI}` response at N = {_BASE[0]} Latin hypercube samples and seed "
            f"{_BASE[1]}. The minimum and maximum columns are over the {len(frame)} time steps of the run, "
            "so a parameter with a small mean and a large maximum matters briefly rather than not at all. "
            "The indices sum to unity by construction and not as a result of the calculation."
        ),
        header=[
            Cell("Rank", align="center"),
            Cell("Parameter"),
            Cell("Mean index", align="center"),
            Cell("Minimum", align="center"),
            Cell("Maximum", align="center"),
            Cell("Sampling interval"),
        ],
        rows=rows,
        label="ch10_ranking",
        column_widths=[800, 2700, 1200, 1100, 1100, 2460],
    )


def _time_slice_table() -> Table:
    """The same indices at five instants, which is the information the mean discards."""
    study = _study()
    params = study["params"]
    frame = study["runs"][_BASE]
    order = [item for item, _ in _ranked(frame, params)]
    rows: list[list[Cell]] = []
    for instant in _SLICES:
        match = frame[frame["time_s"] == instant]
        if match.empty:
            raise ValueError(f"the worked study has no sample at t = {instant} s")
        row = match.iloc[0]
        rows.append([Cell(f"{instant:.0f}", align="center")] + [Cell(_percent(float(row[item.name])), align="center") for item in order])
    width = (9360 - 1260) // len(order)
    return Table(
        caption=(
            "Sensitivity indices of the worked study at five instants, in the same column order as the "
            "ranking. The budget is not constant: the parameter that dominates the response while the "
            "demand is ramping is not the parameter that dominates it once the loop has settled. A single "
            "ranked bar chart is a time average over this table and hides the change."
        ),
        header=[Cell("Time (s)", align="center")] + [Cell(f"`{item.name}`", align="center") for item in order],
        rows=rows,
        label="ch10_time_slices",
        column_widths=[9360 - width * len(order)] + [width] * len(order),
    )


def _convergence_table() -> Table:
    """How far the reported index moves when only the sample size or the seed changes."""
    study = _study()
    params = study["params"]
    order = [item for item, _ in _ranked(study["runs"][_BASE], params)]
    rows: list[list[Cell]] = []
    for samples, seed in _RUNS:
        means = _means(study["runs"][(samples, seed)], params)
        rows.append(
            [Cell(f"{samples}", align="center"), Cell(f"{seed}", align="center")]
            + [Cell(_percent(means[item.name]), align="center") for item in order]
        )
    width = (9360 - 1600) // len(order)
    return Table(
        caption=(
            "The same study at three sample sizes and two seeds. Nothing about the model changes between "
            "these rows; only the sample changes. The spread across the rows is therefore sampling noise "
            "on the reported index, and it is the quantity a reader needs in order to judge whether two "
            "adjacent bars on a ranking chart are actually distinguishable. The platform reports no such "
            "interval and offers no convergence check, so this table was assembled by calling the driver "
            "four times."
        ),
        header=[Cell("N", align="center"), Cell("Seed", align="center")]
        + [Cell(f"`{item.name}`", align="center") for item in order],
        rows=rows,
        label="ch10_convergence",
        column_widths=[800, 800 + 9360 - 1600 - width * len(order)] + [width] * len(order),
    )


def _design_correlation_table() -> Table:
    """Measured non-orthogonality of the sampler's design matrix."""
    rows = [
        [
            Cell(str(samples), align="center"),
            Cell(f"{mean:.3f}", align="center"),
            Cell(f"{worst:.3f}", align="center"),
            Cell(f"{at_default:.3f}", align="center"),
        ]
        for samples, mean, worst, at_default in _design_correlation()
    ]
    return Table(
        caption=(
            f"Largest absolute pairwise correlation between the {len(_study()['params'])} columns of the "
            "Latin hypercube design, measured over 200 seeds at each sample size. A perfectly orthogonal "
            "design would read zero. The sampler stratifies each column independently and applies no "
            "rank-correlation control, so the residual correlation falls only as the reciprocal square "
            "root of the sample size. The consequence is stated in the text: the standardised regression "
            "coefficients are not independent, and the split of the budget between two parameters whose "
            "columns happen to be correlated in a given design is partly an artefact of that design."
        ),
        header=[
            Cell("Samples", align="center"),
            Cell("Mean over 200 seeds", align="center"),
            Cell("Worst over 200 seeds", align="center"),
            Cell(f"At the default seed {_BASE[1]}", align="center"),
        ],
        rows=rows,
        label="ch10_design_correlation",
        column_widths=[1560, 2600, 2600, 2600],
    )


def _output_table() -> Table:
    """Every response a sweep can target, read off the engines' own history frames."""
    columns = _output_columns()
    drivers = (
        ("simulation", "Simulation Lab"),
        ("step3", "Step 3 kinetics"),
        ("step4", "Step 4 thermal"),
    )
    rows: list[list[Cell]] = []
    for key, name in drivers:
        frame_name, numeric, other = columns[key]
        rows.append(
            [
                Cell(name),
                Cell(frame_name),
                Cell(f"{len(numeric)}", align="center"),
                Cell(", ".join(f"`{column}`" for column in numeric)),
                Cell(", ".join(f"`{column}`" for column in other) or "none"),
            ]
        )
    return Table(
        caption=(
            "Responses a sensitivity sweep can target, read off the history frame each engine produces on "
            "the default design. The driver takes the response as a column name and does not check that "
            "the column is a real-valued series, so the last column lists the names that will be accepted "
            "and will produce an index that has no meaning. A latched boolean flag returns the equal split "
            "described in the text, and a categorical mode column raises inside the statistics rather than "
            "being rejected at the interface."
        ),
        header=[
            Cell("Driver"),
            Cell("Frame"),
            Cell("Real-valued", align="center"),
            Cell("Columns that can be selected as the response"),
            Cell("Columns that are not real valued"),
        ],
        rows=rows,
        label="ch10_outputs",
        column_widths=[1300, 1500, 1000, 3560, 2000],
    )
