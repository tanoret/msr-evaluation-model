"""Chapter 7. Neutronics and reactor kinetics.

Point kinetics with region-resolved precursor drift, the reactivity budget, decay heat, and the
OpenMC deck generator. Every number quoted in this chapter is either generated from the live modules
by the table builders at the bottom of this file, or was measured by running the default case.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from msr_em import synthesize_design
from msr_em.numerics import inhour_period
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, bullets
from msr_em.report.ooxml import Cell
from msr_em.step3_engine import build_step3_default_config, synthesize_step3_basis
from msr_em.step3_models import Step3DesignBasis
from msr_em.step4_engine import _DECAY_HEAT_GROUPS, _decay_heat_fraction
from msr_scope_v1 import ScopeV1, build_default_scope

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter("NEUTRONICS AND REACTOR KINETICS")
    _overview(out)
    _circulating_fuel(out)
    _point_kinetics(out)
    _delayed_data(out)
    _precursor_drift(out)
    _inhour(out)
    _reactivity_budget(out)
    _openmc(out)
    _decay_heat(out)
    _integration(out)
    _verification(out)
    _limits(out)
    return out


# --------------------------------------------------------------------------- #
# Section prose
# --------------------------------------------------------------------------- #


def _overview(out: Chapter) -> None:
    basis = _basis()
    out.add(
        Paragraph(
            "This chapter describes the neutronics and reactor kinetics capability of the platform. The "
            "capability is implemented in `msr_em.step3_engine`, with its data model in "
            "`msr_em.step3_models`, its verified integrators and its analytic reference in "
            "`msr_em.numerics.integrators` and `msr_em.numerics.inhour`, its Monte Carlo deck generator "
            "in `msr_em.step3_openmc`, and its artifact writer in `msr_em.step3_exports`. The "
            "user-facing workflow is `pages/2_Neutronics_Kinetics.py`."
        ),
        Paragraph(
            "The model is point kinetics with region-resolved delayed neutron precursor transport. It "
            "does not solve a neutron transport or diffusion equation. No spatial flux solution, no "
            "energy spectrum, and no depletion chain is computed anywhere in the chain described here. "
            "That statement is made at the start rather than only at the end because it determines what "
            "every result in this chapter means. Section 7.11 states the consequences in full."
        ),
        Paragraph(
            "The reference case used throughout is the default design scope, which is a "
            f"{basis.nominal_power_mwth:.0f} MW thermal circulating liquid fuel loop on a "
            "lithium fluoride and beryllium fluoride (FLiBe) carrier salt with graphite in the core. "
            "Chapter 5 describes how that scope is validated and synthesized into a plant, and chapter 6 "
            "describes the geometry and the topology graph that follow from it. Chapter 8 takes the "
            "thermal hydraulic side of the same plant, and chapter 9 takes the coupled transient. The "
            "numbers reported in this chapter were produced by running the default case."
        ),
        Paragraph(
            "The chapter is organized as follows. Section 7.1 states what distinguishes circulating fuel "
            "kinetics from static fuel kinetics. Section 7.2 gives the point kinetics equations and the "
            "assumption that makes them valid. Section 7.3 reports the delayed neutron data the code "
            "holds. Section 7.4 gives the precursor transport model and derives the effective delayed "
            "neutron fraction from it. Section 7.5 covers the inhour equation and the relationship "
            "between reactivity and period. Section 7.6 covers the reactivity coefficients and the "
            "reactivity budget. Section 7.7 describes the OpenMC interface. Section 7.8 describes decay "
            "heat. Section 7.9 covers time integration. Section 7.10 reports what is verified and how, "
            "and section 7.11 states what the model is not adequate for."
        ),
    )


def _circulating_fuel(out: Chapter) -> None:
    out.add(
        Heading(2, "Circulating fuel kinetics and static fuel kinetics"),
        Paragraph(
            "In a solid fuel reactor a delayed neutron precursor is born where it will decay. The fission "
            "that produces it and the beta decay that releases its neutron happen at the same point in "
            "the core, separated only in time. The delayed neutron fraction that appears in the kinetics "
            "equations is therefore the fraction the nuclear data gives, adjusted only for the relative "
            "worth of a delayed neutron, which is born at a lower energy than a prompt one."
        ),
        Paragraph(
            "A circulating fuel reactor breaks that identity. The salt carries its precursors out of the "
            "core while they are still alive. A precursor born in the core is advected into the upper "
            "plenum, through the pump, through the primary heat exchanger, down the return leg, and back "
            "into the core. If it decays anywhere along that path, its neutron is released where there is "
            "little or no fissile material at high importance, and the neutron does not contribute to the "
            "chain reaction in the core. The competition is between the precursor half-life and the loop "
            "transit time. Nothing about the fuel changes. The plant layout changes the kinetics."
        ),
        Paragraph(
            "The consequence is a reduction in the effective delayed neutron fraction, written "
            "$\\beta_{\\mathrm{eff}}$ throughout this chapter. A smaller $\\beta_{\\mathrm{eff}}$ means "
            "that a given reactivity insertion, expressed in absolute units, is a larger fraction of the "
            "delayed neutron fraction, so the power response is faster and the margin to prompt "
            "criticality is smaller. The reduction is not a correction of second order. For the reference "
            "case it is 31.2 percent, and section 7.4 derives that number. The dynamics that follow from "
            "it have been analyzed in detail for salt systems [@Kre08]."
        ),
        Paragraph(
            "Two further effects follow from the same transport and are treated differently by the code. "
            "The first is that a precursor which survives a full circuit returns to the core and decays "
            "there, so the delayed source in the core carries a memory of the power history one loop "
            "transit time earlier. The region model of section 7.4 represents that return, because the "
            "advection operator closes the loop back into the core. It represents it as a well-mixed "
            "residence time distribution in each region rather than as a pure time delay, which smears "
            "the returning population over a spread of arrival times. The second effect is that the "
            "fission heat is also carried out of the core, so the core outlet temperature and not the "
            "fuel centerline temperature is what the salt delivers to the heat exchanger. That belongs "
            "to the thermal model and chapter 8 returns to it."
        ),
        Paragraph(
            "The experimental basis for the reduction is the Molten Salt Reactor Experiment (MSRE). Its "
            "zero-power physics experiments measured the reactivity difference between pumped and static "
            "salt directly [@Pri68], and the pumped to static ratio that campaign established is the "
            "acceptance band the platform validates against. The `beta_eff_source` field of "
            "`KineticsBasis` records that band as 0.61 to 0.83 and names two Oak Ridge National "
            "Laboratory (ORNL) technical memoranda as its source. Those two memoranda are not carried in "
            "this report's bibliography, so the citable reference for the measurement here is the "
            "zero-power physics report [@Pri68]. The semiannual progress reports of the same program "
            "[@Orn68] carry the operating record that surrounds it."
        ),
        Paragraph(
            "The platform also supports a static salt fuel form, in which the salt is a coolant and the "
            "fuel is fixed. For that case `synthesize_step3_basis` sets `flowing_beta_eff` equal to "
            "`static_beta_eff` and writes a `beta_eff_source` string stating that there is no precursor "
            "transport. No loop regions are created, the advection operator is omitted from the "
            "integrated system, and no drain tank region appears. The test "
            "`test_static_salt_configuration_runs_without_flowing_fuel_requirement` asserts exactly that: "
            "the basis reports `fuel_form` of `static_salt_fuel`, the effective delayed fraction is "
            "positive, and no region with identifier `drain_tank` exists. The switch is the `fuel_form` "
            "field of the scope, not a configuration option of the kinetics model."
        ),
    )


def _point_kinetics(out: Chapter) -> None:
    out.add(
        Heading(2, "The point kinetics equations"),
        Paragraph(
            "Point kinetics is obtained by writing the neutron flux as the product of a time-dependent "
            "amplitude and a fixed spatial shape, then integrating the transport equation over space and "
            "energy against the adjoint flux of the reference state. The result is one ordinary "
            "differential equation for the amplitude and one for each delayed neutron precursor group. "
            "The derivation is standard and will not be reproduced here. What matters for this chapter is "
            "the form the code integrates and the assumption that makes the form valid."
        ),
        Paragraph(
            "The amplitude equation is the power equation. In the normalization the code uses, the "
            "dependent variable is the power fraction relative to rated power, and the precursor "
            "concentrations carry the same normalization."
        ),
        Equation(
            r"\frac{dP}{dt} = \frac{\rho(t) - \beta_{\mathrm{eff}}}{\Lambda} P "
            r"+ \sum_{i=1}^{G} \lambda_i C_i",
            label="ch07_power",
            where=[
                (r"P", "reactor power as a fraction of rated thermal power, dimensionless"),
                (r"t", "time in s"),
                (r"\rho", "reactivity, dimensionless, reported in the code in pcm where 1 pcm is $10^{-5}$"),
                (r"\beta_{\mathrm{eff}}", "effective delayed neutron fraction, dimensionless"),
                (r"\Lambda", "prompt neutron generation time in s, the field `prompt_lifetime_s`"),
                (r"G", "number of delayed neutron groups, the field `delayed_groups`, default 6"),
                (r"\lambda_i", "decay constant of precursor group $i$ in 1/s"),
                (r"C_i", "concentration of precursor group $i$ in the same power-fraction normalization as $P$"),
            ],
        ),
        Paragraph(
            "The precursor equations are the production and decay balance for each group. For a static "
            "fuel they are the following, and this is the form implemented in "
            "`msr_em.numerics.integrators.solve_point_kinetics`."
        ),
        Equation(
            r"\frac{dC_i}{dt} = \frac{\beta_i}{\Lambda} P - \lambda_i C_i, \quad i = 1 \ldots G",
            label="ch07_precursor",
            where=[
                (r"\beta_i", "delayed neutron fraction of group $i$, dimensionless, the array `beta_groups`"),
                (r"\Lambda", "prompt neutron generation time in s"),
                (r"\lambda_i", "decay constant of group $i$ in 1/s, the array `decay_constants_s`"),
                (r"P", "power fraction, dimensionless"),
            ],
        ),
        Paragraph(
            "Setting the time derivatives to zero at constant power gives the equilibrium precursor "
            "concentrations. This is the initial condition `solve_point_kinetics` uses when "
            "`initial_precursors` is not supplied, and it is the only initial condition that leaves an "
            "unperturbed reactor stationary. Starting anywhere else injects a prompt transient that has "
            "nothing to do with the case being run."
        ),
        Equation(
            r"C_i^{0} = \frac{\beta_i P^{0}}{\Lambda \lambda_i}",
            label="ch07_equilibrium",
            where=[
                (r"C_i^{0}", "equilibrium concentration of group $i$, in power-fraction units"),
                (r"P^{0}", "steady power fraction, dimensionless"),
            ],
        ),
        Paragraph(
            "Substituting Equation ({eq:ch07_equilibrium}) into Equation ({eq:ch07_power}) at zero "
            "reactivity returns $dP/dt = 0$ identically, because the delayed source "
            "$\\sum_i \\lambda_i C_i^{0}$ equals $\\beta_{\\mathrm{eff}} P^{0} / \\Lambda$ when "
            "$\\beta_{\\mathrm{eff}} = \\sum_i \\beta_i$. That identity is what the test "
            "`test_equilibrium_initial_condition_is_stationary` checks, and it is the check that catches "
            "a wrong factor of $\\Lambda$ in the precursor normalization. Section 7.4 shows that the "
            "identity has to be re-established, not assumed, once the precursors are allowed to move."
        ),
        Heading(3, "The assumption, and when it fails"),
        Paragraph(
            "Point kinetics is valid when the spatial and energy shape of the flux does not change. The "
            "amplitude may change by orders of magnitude, but every point in the core must change "
            "together, in the same proportion, with the same spectrum. Under that assumption the "
            "reactivity is a single number and the delayed source is a single sum. When the shape does "
            "change, the reactivity computed from a fixed shape is the wrong weighting of the "
            "perturbation, and there is no correction available inside the point model."
        ),
        Paragraph(
            "Four situations break the assumption. The first is a spatially localized perturbation in a "
            "core that is large compared with the neutron migration length, for example a single control "
            "element moving in a tall graphite core. The second is a transient fast enough that the shape "
            "cannot relax, which for a salt core means times comparable to the prompt neutron generation "
            "time. The third is a loosely coupled core, where two regions can oscillate against each "
            "other with the total power constant. The fourth is specific to a circulating fuel machine: "
            "the precursor population is inherently spatial, because it is advected. The code addresses "
            "the fourth by resolving the precursors into regions while keeping the flux amplitude a "
            "single unknown, which is a lumped parameter treatment of the transport and not a spatial "
            "solution of it."
        ),
        Paragraph(
            "The prompt neutron generation time is an input to the model and not a computed quantity. "
            "`synthesize_step3_basis` assigns it from the spectrum and the fuel form: $3.5 \\times "
            "10^{-4}$ s for a thermal spectrum circulating liquid fuel, $4.5 \\times 10^{-4}$ s for a "
            "thermal spectrum static fuel, $6.0 \\times 10^{-5}$ s for a fast spectrum circulating "
            "liquid fuel, and $9.0 \\times 10^{-5}$ s for a fast spectrum static fuel. These are "
            "literals in the module. They are the right order for the concepts concerned, and they are "
            "not traced to a calculation. The `KineticsBasis` field `mean_generation_time_s` is assigned "
            "the same value as `prompt_lifetime_s`, so the distinction between the prompt neutron "
            "lifetime and the generation time is not made anywhere in the platform. Where a distinction "
            "matters, the reader should treat the reported value as the generation time $\\Lambda$, "
            "because that is how it enters Equation ({eq:ch07_power})."
        ),
    )


# --------------------------------------------------------------------------- #
# Live objects. Built once per report build so no number in the prose can be stale.
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=1)
def _scope() -> ScopeV1:
    """The default design scope, validated through the same schema the application uses."""
    return ScopeV1.model_validate(build_default_scope())


@lru_cache(maxsize=1)
def _package():
    """The synthesized plant design package for the default scope, built once per build."""
    return synthesize_design(_scope())


@lru_cache(maxsize=1)
def _basis() -> Step3DesignBasis:
    """The step 3 design basis, which is where the kinetics parameters and feedback coefficients live."""
    scope = _scope()
    config = build_step3_default_config(scope)
    return synthesize_step3_basis(scope, _package(), config)


def _num(value: float, digits: int = 4) -> str:
    """Format one number for a generated table, in engineering notation outside the readable decade."""
    if value == 0:
        return "0"
    magnitude = abs(value)
    if 1e-3 <= magnitude < 1e5:
        return f"{value:.{digits}g}"
    return f"{value:.{digits - 1}e}".replace("e-0", "e-").replace("e+0", "e+")


# --------------------------------------------------------------------------- #
# 7.3 Delayed neutron data
# --------------------------------------------------------------------------- #


def _delayed_data(out: Chapter) -> None:
    basis = _basis()
    kinetics = basis.kinetics
    lambdas = np.asarray(kinetics.decay_constants_s, dtype=float)
    half_lives = np.log(2.0) / lambdas
    fast_total = 0.000140 + 0.000900 + 0.000750 + 0.000900 + 0.000320 + 0.000180
    out.add(
        Heading(2, "Delayed neutron data"),
        Paragraph(
            "The delayed neutron data is held as two module-level arrays per spectrum in "
            "`msr_em.step3_engine`. The thermal spectrum set is `THERMAL_BETA` and `THERMAL_LAMBDA`, and "
            "the fast spectrum set is `FAST_BETA` and `FAST_LAMBDA`. Both are six-group sets. "
            "`synthesize_step3_basis` selects between them on the `neutron_spectrum` field of the design "
            "variant, which is the same field that selects the feedback coefficient set of section 7.6 and "
            "the prompt generation time of section 7.2. There is no branch on fissile nuclide, on "
            "enrichment, or on burnup, so one array pair represents every thermal spectrum variant the "
            "platform admits."
        ),
        Paragraph(
            "Table {tab:ch07_dnp} reports the thermal set, which is the set the reference case uses. The "
            "absolute fractions, the relative fractions, and the decay constants are read from the live "
            f"`KineticsBasis` object. The group structure is the conventional six-group representation of "
            "uranium 235 thermal fission, in the form established by the measurements and the fitting "
            "procedure of Keepin [@Kee65]. Six groups is a fit to a continuous distribution of precursor "
            "half-lives and not a set of six nuclides, and the fit is what makes the group decay "
            "constants reproducible between evaluations while the yields are not."
        ),
        tables.delayed_neutron_groups(list(zip(kinetics.beta_groups, kinetics.decay_constants_s, strict=True)), label="ch07_dnp"),
        Paragraph(
            "The static delayed neutron fraction is the sum of the group yields. For the thermal set it is "
            f"$\\beta = {kinetics.static_beta_eff:.6f}$, which is {kinetics.static_beta_eff * 1.0e5:.1f} pcm, "
            "and it is stored as the `static_beta_eff` field of `KineticsBasis`. The fast set sums to "
            f"{fast_total:.6f}, which is {fast_total * 1.0e5:.1f} pcm, and is the value a fast spectrum "
            "variant carries. The reduction between the two reflects a different fissile vector rather "
            "than a spectral effect on a single nuclide, because a fast spectrum concept in this platform "
            "is a chloride salt loop on a transuranic feed."
        ),
        Paragraph(
            "The provenance of the numbers is worth stating precisely, because it bounds what the "
            "reactivity scale in this chapter means. The arrays are literals in the module. They agree "
            "with the widely tabulated uranium 235 six-group set to the precision printed, and the module "
            "does not name the evaluation they were transcribed from. `STATUS.md` records the claim that "
            "the six-group data is traced to a specific ENDF/B release as absent for that reason. Every "
            "reactivity in this chapter that is expressed as a fraction of the delayed neutron fraction, "
            "which includes the dollar scale of section 7.5 and the prompt criticality margin, therefore "
            "inherits the uncertainty of an untraced group yield set. The group decay constants are less "
            "exposed than the yields, because the decay constants are a fit to precursor half-lives that "
            "differ by a few percent between evaluations while the yields differ by more."
        ),
        Paragraph(
            "No adjoint weighting is applied to the group yields. The $\\beta_i$ in Table {tab:ch07_dnp} "
            "are physical yields, not importance-weighted ones, so the ratio of the effective delayed "
            "neutron fraction to the physical fraction that a static reactor carries because a delayed "
            "neutron is born at a lower energy than a prompt one is set to unity here. The only weighting "
            "the platform applies is the spatial importance weighting of section 7.4, which acts on where "
            "a precursor decays and not on what energy its neutron is born at. For a graphite moderated "
            "thermal core the energy weighting is a correction of a few percent and it is not applied."
        ),
        Paragraph(
            "The half-life column of Table {tab:ch07_dnp} is computed from the decay constant inside "
            "`tables.delayed_neutron_groups` rather than tabulated as an independent column, so the two "
            "cannot disagree. The test `tests/test_report_content.py::"
            "TestGeneratedTables::test_the_delayed_neutron_table_computes_the_half_life_from_the_decay_constant` "
            "holds that construction, and "
            "`tests/test_report_content.py::TestGeneratedTables::test_the_relative_fractions_sum_to_one` "
            "holds the normalization of the relative fraction column. The spread of half-lives is what "
            f"makes the circulating fuel problem of section 7.4 interesting: the longest-lived group has a "
            f"half-life of {half_lives[0]:.1f} s and a mean life of {1.0 / lambdas[0]:.1f} s, and the "
            f"shortest-lived group has a half-life of {half_lives[-1]:.3f} s. The loop transit time of the "
            "reference case falls between the two, so the loop removes the long-lived groups from the core "
            "far more effectively than the short-lived ones."
        ),
        Paragraph(
            "The number of groups the model carries is a configuration field and not a constant. "
            "`KineticsConfig.delayed_groups` defaults to 6 and its validator admits only the values 1, 2, "
            "3, 6, and 8. When the requested count differs from the length of the source array, "
            "`_condense` contracts the six-group set into the requested number of contiguous bins. The "
            "contraction is conservative in two quantities: the total yield and the yield-weighted mean "
            "decay constant of each bin."
        ),
        Equation(
            r"\tilde\beta_k = \sum_{i \in b_k} \beta_i, \qquad "
            r"\tilde\lambda_k = \frac{\sum_{i \in b_k} \beta_i \lambda_i}{\sum_{i \in b_k} \beta_i}",
            label="ch07_condense",
            where=[
                (r"\tilde\beta_k", "yield of condensed group $k$, dimensionless"),
                (r"\tilde\lambda_k", "yield-weighted mean decay constant of condensed group $k$ in 1/s"),
                (r"b_k", "set of source group indices assigned to condensed group $k$"),
                (r"\beta_i", "source group yield, dimensionless"),
                (r"\lambda_i", "source group decay constant in 1/s"),
            ],
        ),
        Paragraph(
            "The bin edges come from `numpy.linspace(0, 6, groups + 1)` truncated to integers, so the bins "
            "are contiguous in the source ordering and empty bins are dropped. One consequence follows "
            "directly and is worth recording. Requesting 8 groups from a six-group source produces empty "
            "bins, which are skipped, so the returned set has six groups and not eight. Requesting one "
            "group returns the total yield and the yield-weighted mean decay constant of the whole set. "
            "The total delayed neutron fraction is preserved at every setting, which is what keeps the "
            "static reactivity scale independent of the group count. The asymptotic period at a given "
            "reactivity is not preserved, because the period depends on the individual decay constants "
            "through Equation ({eq:ch07_inhour}) and a condensed set has a different root structure."
        ),
        Paragraph(
            "The prompt neutron generation time that accompanies the group data is discussed in section "
            f"7.2. For the reference case it is $\\Lambda = {kinetics.prompt_lifetime_s:.2e}$ s. The "
            f"ratio $\\beta / \\Lambda = {kinetics.static_beta_eff / kinetics.prompt_lifetime_s:.1f}$ 1/s "
            "is the prompt eigenvalue of the power equation at zero reactivity, and it is the quantity "
            "that makes the system stiff. Section 7.9 returns to it."
        ),
    )


# --------------------------------------------------------------------------- #
# 7.4 Delayed neutron precursor transport
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=1)
def _precursor_solution():
    """The region-resolved steady precursor field and its delayed-neutron source, solved live.

    This is the identical call ``synthesize_step3_basis`` makes to obtain ``flowing_beta_eff``, so the
    per-group table below reports the decomposition of the number the platform actually publishes rather
    than a re-derivation of it.
    """
    from msr_em.step3_engine import _advection_operator, _precursor_equilibrium

    basis = _basis()
    beta = np.asarray(basis.kinetics.beta_groups, dtype=float)
    lambdas = np.asarray(basis.kinetics.decay_constants_s, dtype=float)
    concentrations, source = _precursor_equilibrium(basis.regions, beta, lambdas, basis.kinetics.prompt_lifetime_s)
    operator = _advection_operator(basis.regions)
    return concentrations, source, operator


def _region_table() -> Table:
    """The region inventory, with the volumes, residence times and transfer rates read live."""
    basis = _basis()
    _, _, operator = _precursor_solution()
    roles = {
        "core": "Fission source, importance reference",
        "upper_plenum": "Off-gas takeoff",
        "pump_leg": "Transport only",
        "heat_exchanger": "Precipitation sink",
        "downcomer": "Precipitation sink, loop closure",
        "drain_tank": "Precipitation sink, isolated at nominal flow",
    }
    rows: list[list[Cell]] = []
    for index, region in enumerate(basis.regions):
        rate = -float(operator[index, index])
        rows.append(
            [
                Cell(f"`{region.region_id}`"),
                Cell(region.label),
                Cell(_num(region.salt_volume_m3), align="center"),
                Cell(_num(region.residence_time_s), align="center"),
                Cell(_num(rate) if rate > 0.0 else "0", align="center"),
                Cell(f"{region.importance_weight:.2f}", align="center"),
                Cell(roles[region.region_id]),
            ]
        )
    loop = [region for region in basis.regions if region.region_id != "drain_tank"]
    rows.append(
        [
            Cell("Loop total", bold=True),
            Cell("Circulating inventory", bold=True),
            Cell(_num(sum(region.salt_volume_m3 for region in loop)), align="center", bold=True),
            Cell(_num(sum(region.residence_time_s for region in loop)), align="center", bold=True),
            Cell("", align="center"),
            Cell("", align="center"),
            Cell(""),
        ]
    )
    return Table(
        caption=(
            "Loop regions generated by `synthesize_step3_basis` for the reference case, read from the live "
            "`RegionSpec` objects. The salt volume of every non-core region is a fixed fraction of the core "
            "salt volume and the residence time is the same fraction of the core residence time, so the "
            "volumes and the times are proportional by construction. The transfer rate is the reciprocal of "
            "the residence time and is the magnitude of the diagonal entry of the advection operator of "
            "Equation ({eq:ch07_advection}). The final row sums the five circulating regions: the drain tank "
            "is excluded because it is not connected to the loop at nominal flow."
        ),
        header=[
            Cell("Identifier"),
            Cell("Label"),
            Cell("Volume (m3)", align="center"),
            Cell("Residence (s)", align="center"),
            Cell("Rate (1/s)", align="center"),
            Cell("Weight", align="center"),
            Cell("Role in the model"),
        ],
        rows=rows,
        label="ch07_regions",
        column_widths=[1200, 1900, 1000, 1150, 1000, 800, 2310],
    )


def _group_reduction_table() -> Table:
    """Per-group decomposition of the circulating reduction, computed from the live steady solve."""
    basis = _basis()
    concentrations, _, _ = _precursor_solution()
    beta = np.asarray(basis.kinetics.beta_groups, dtype=float)
    lambdas = np.asarray(basis.kinetics.decay_constants_s, dtype=float)
    weights = np.asarray([region.importance_weight for region in basis.regions], dtype=float)
    prompt = basis.kinetics.prompt_lifetime_s
    rows: list[list[Cell]] = []
    for group in range(beta.size):
        contribution = prompt * lambdas[group] * float(np.sum(concentrations[group] * weights))
        total = float(np.sum(concentrations[group]))
        core_fraction = float(concentrations[group][0]) / total if total > 0.0 else 0.0
        rows.append(
            [
                Cell(str(group + 1), align="center"),
                Cell(f"{np.log(2.0) / lambdas[group]:.3g}", align="center"),
                Cell(f"{beta[group] * 1.0e5:.1f}", align="center"),
                Cell(f"{contribution * 1.0e5:.1f}", align="center"),
                Cell(f"{contribution / beta[group]:.3f}", align="center"),
                Cell(f"{core_fraction:.3f}", align="center"),
            ]
        )
    total_contribution = prompt * float(np.sum(lambdas[:, None] * concentrations * weights[None, :]))
    rows.append(
        [
            Cell("Total", align="center", bold=True),
            Cell("", align="center"),
            Cell(f"{float(np.sum(beta)) * 1.0e5:.1f}", align="center", bold=True),
            Cell(f"{total_contribution * 1.0e5:.1f}", align="center", bold=True),
            Cell(f"{total_contribution / float(np.sum(beta)):.3f}", align="center", bold=True),
            Cell("", align="center"),
        ]
    )
    return Table(
        caption=(
            "Per-group decomposition of the circulating reduction, computed at report build time from the "
            "same `_precursor_equilibrium` solve that `synthesize_step3_basis` calls. The static yield is "
            "the group entry of `beta_groups`. The effective yield is the importance-weighted delayed "
            "source that group contributes, converted back to a reactivity fraction by multiplying by "
            "$\\Lambda$. The retention is the ratio of the two, and the core-resident fraction is the "
            "share of that group's steady precursor population that sits in the core region. The total "
            "row reproduces the `static_beta_eff` and `flowing_beta_eff` fields of `KineticsBasis`."
        ),
        header=[
            Cell("Group", align="center"),
            Cell("Half-life (s)", align="center"),
            Cell("Static yield (pcm)", align="center"),
            Cell("Effective yield (pcm)", align="center"),
            Cell("Retention", align="center"),
            Cell("Core-resident fraction", align="center"),
        ],
        rows=rows,
        label="ch07_group_reduction",
        column_widths=[900, 1300, 1700, 1800, 1300, 2360],
    )


def _precursor_drift(out: Chapter) -> None:
    basis = _basis()
    kinetics = basis.kinetics
    package = _package()
    concentrations, source, operator = _precursor_solution()
    beta = np.asarray(kinetics.beta_groups, dtype=float)
    lambdas = np.asarray(kinetics.decay_constants_s, dtype=float)
    core = basis.regions[0]
    loop_regions = [region for region in basis.regions if region.region_id != "drain_tank"]
    transit = sum(region.residence_time_s for region in loop_regions)
    geometric_volume = float(np.pi * basis.core_radius_m**2 * basis.core_height_m)
    salt_fraction = core.salt_volume_m3 / geometric_volume
    volumetric_flow = package.simulation_defaults.nominal_primary_flow_kg_s / basis.density_kg_m3
    ratio = kinetics.flowing_beta_eff / kinetics.static_beta_eff
    n_unknowns = 1 + beta.size * len(basis.regions)
    weights = np.asarray([region.importance_weight for region in basis.regions], dtype=float)
    retention = kinetics.prompt_lifetime_s * lambdas * (concentrations @ weights) / beta

    out.add(
        Heading(2, "Delayed neutron precursor transport and the effective delayed fraction"),
        Paragraph(
            "This section describes the model that makes the kinetics of a circulating fuel machine "
            "different from the kinetics of a solid fuel machine, and it derives the effective delayed "
            "neutron fraction the rest of the platform uses. The model has five parts: a division of the "
            "primary circuit into regions, a residence time for each region, an advection operator built "
            "from those residence times, a precursor balance equation for each group in each region, and a "
            "steady solve of that balance whose delayed neutron source defines "
            "$\\beta_{\\mathrm{eff}}$. Each part is a few lines of `msr_em.step3_engine`, and the whole "
            "chain runs in under a millisecond, which is why it is evaluated at synthesis time for every "
            "design variant rather than tabulated."
        ),
        Paragraph(
            "The design choice that shapes the section is that $\\beta_{\\mathrm{eff}}$ is an output and "
            "not an input. An earlier version of the module carried the circulating reduction as one of "
            "three literals, 0.55, 0.75, or 0.45, selected on the design variant, and multiplied the "
            "static delayed fraction by it. Those literals had no derivation behind them and no "
            "sensitivity to the plant layout, so a change to the pump flow rate or to the heat exchanger "
            "volume left the kinetics untouched. The present code computes the reduction from the "
            "residence times, so the same flow rate that sets the core temperature rise in chapter 8 sets "
            "the delayed neutron fraction here. The `beta_eff_source` field of `KineticsBasis` carries the "
            "derivation as a string so that a consumer of the basis can report where the number came from."
        ),
        Heading(3, "The region model"),
        Paragraph(
            "The primary circuit is divided into regions, each a well-mixed volume with one precursor "
            "concentration per group. A region is defined by a `RegionSpec` record with seven fields: "
            "`region_id`, `label`, `salt_volume_m3`, `residence_time_s`, `importance_weight`, "
            "`offgas_takeoff`, `precipitation_sink`, and `is_core`. The first two are identity, the next "
            "three are the kinetics, and the last three are flags that the chemistry model and the "
            "reactivity weighting read. The region list is ordered, and the order is the flow path: the "
            "advection operator of Equation ({eq:ch07_advection}) is built from adjacency in that list."
        ),
        Paragraph(
            "The core region is created unconditionally. Its volume is the fuel salt volume inside the "
            "active core envelope, which follows from the synthesized core radius and height and from a "
            "salt volume fraction. The envelope volume is Equation ({eq:ch07_core_volume})."
        ),
        Equation(
            r"V_{\mathrm{env}} = \pi R^{2} H",
            label="ch07_core_volume",
            where=[
                (r"V_{\mathrm{env}}", "geometric volume of the active core envelope in m3"),
                (r"R", "core radius in m, the field `core_radius_m`"),
                (r"H", "core height in m, the field `core_height_m`"),
            ],
        ),
        Paragraph(
            f"For the reference case $R = {basis.core_radius_m:.4f}$ m and $H = {basis.core_height_m:.4f}$ m, "
            f"so $V_{{\\mathrm{{env}}}} = {geometric_volume:.4f}$ m3. Both dimensions are synthesized from "
            "the declared thermal power by the power-law fits described in chapter 6 and are not design "
            "inputs. The salt volume is a fraction of the envelope, given by `_fuel_salt_fraction`."
        ),
        Equation(
            r"V_{c} = f_{s} V_{\mathrm{env}}",
            label="ch07_salt_volume",
            where=[
                (r"V_{c}", "fuel salt volume in the core region in m3, the field `salt_volume_m3`"),
                (r"f_{s}", "fuel salt volume fraction of the core envelope, dimensionless"),
            ],
        ),
        Paragraph(
            "The fraction returned by `_fuel_salt_fraction` is 0.18 for a thermal spectrum with a "
            "moderator present, 0.68 for a circulating fuel with no moderator, and 0.78 for a static salt "
            "fuel. The reference case is graphite moderated and thermal, so "
            f"$f_{{s}} = {salt_fraction:.2f}$ and $V_{{c}} = {core.salt_volume_m3:.4f}$ m3. The value 0.18 "
            "is the salt fraction of a graphite channel lattice and it is a sizing assumption of the same "
            "kind as the core aspect ratio. The remaining 82 percent of the envelope is graphite, which is "
            "why the graphite thermal capacity of chapter 8 is large compared with the core salt capacity."
        ),
        Paragraph(
            "The residence time of a region is its volume divided by the volumetric flow rate through it. "
            "The volumetric flow follows from the nominal primary mass flow of the plant design package "
            "and the salt density, Equation ({eq:ch07_flow})."
        ),
        Equation(
            r"Q = \frac{\dot m}{\rho_{s}}, \qquad \tau_{r} = \frac{V_{r}}{Q}",
            label="ch07_flow",
            where=[
                (r"Q", "volumetric flow rate through the primary circuit in m3/s"),
                (r"\dot m", "nominal primary mass flow rate in kg/s, the field `nominal_primary_flow_kg_s`"),
                (r"\rho_{s}", "fuel salt density in kg/m3, the field `density_kg_m3`"),
                (r"\tau_{r}", "mean residence time of region $r$ in s, the field `residence_time_s`"),
                (r"V_{r}", "salt volume of region $r$ in m3"),
            ],
        ),
        Paragraph(
            f"For the reference case $\\dot m = {package.simulation_defaults.nominal_primary_flow_kg_s:.1f}$ kg/s "
            f"and $\\rho_{{s}} = {basis.density_kg_m3:.0f}$ kg/m3, so $Q = {volumetric_flow:.4f}$ m3/s and the "
            f"core residence time is $\\tau_{{c}} = {core.residence_time_s:.4f}$ s. The density is a single "
            "literal per salt family in `_density_kg_m3`, 3300 kg/m3 for a fluoride and 4100 kg/m3 for a "
            "chloride, and it is not taken from the temperature-dependent property library that chapter 8 "
            "uses. The two agree to within a few percent at the nominal core temperature, and the "
            "difference propagates into the residence times as a proportional scaling."
        ),
        Paragraph(
            "For a circulating liquid fuel four further regions are appended, in flow order: the upper "
            "plenum, the pump leg, the primary heat exchanger region, and the downcomer. Each is given a "
            "salt volume that is a fixed fraction of the core salt volume, 0.22, 0.14, 0.34, and 0.30 "
            "respectively, and a residence time that is the same fraction of the core residence time. The "
            "two assignments are consistent, because dividing a proportional volume by the same flow rate "
            "gives a proportional time, so no separate flow split is implied. The fractions sum to 1.00, "
            "which makes the external loop volume equal to the core volume. The loop transit time is "
            f"therefore {transit:.4f} s, of which half is spent inside the core and half outside it."
        ),
        Paragraph(
            "A fifth region, the drain tank, is appended whenever the scope declares a drain system. Its "
            "volume is 0.95 of the core salt volume and its residence time is the larger of 2.5 core "
            "residence times and 120 s, so for the reference case it is the 120 s floor. The drain tank is "
            "not part of the circulating path. `_flow_rates` skips any adjacency that involves it, so at "
            "nominal flow no precursor enters or leaves it, its steady concentration is zero, and it "
            "contributes nothing to the delayed source. It exists in the region list because the chemistry "
            "model uses it as a precipitation sink and because the transient relocates inventory into it "
            "when the drain opens."
        ),
        Paragraph(
            "The importance weight is the last kinetics field and the one that is not derived. It is the "
            "relative worth of a delayed neutron released in that region, and it is assigned as a literal: "
            "1.00 in the core, 0.62 in the upper plenum, 0.18 in the pump leg, 0.15 in the heat exchanger "
            "for a thermal spectrum and 0.12 for a fast one, 0.08 in the downcomer, and 0.02 in the drain "
            "tank. These are the adjoint-weighted worths that a transport solution would produce, entered "
            "as an engineering estimate. The ordering is physical: the upper plenum sits directly above the "
            "core and is partially coupled to it, and the downcomer is far enough away that a neutron born "
            "there is almost entirely lost. The weights are the one place in this section where a number is "
            "asserted rather than computed, and section 7.11 records them."
        ),
        Paragraph("Table {tab:ch07_regions} reports the region inventory the reference case produces."),
        _region_table(),
        Heading(3, "The advection operator"),
        Paragraph(
            "Precursor transport between regions is represented by a first-order transfer network. Each "
            "region is well mixed, so the rate at which it exports its contents is its inventory divided "
            "by its residence time, and the fractional rate is the reciprocal of the residence time. "
            "`_flow_rates` assembles those rates into a matrix whose entry $(r, s)$ is the fractional rate "
            "from region $r$ to region $s$. The matrix is a chain along the region ordering, with one extra "
            "entry that closes the loop from the downcomer back to the core. `_advection_operator` converts "
            "it into the operator that appears in the balance equation."
        ),
        Equation(
            r"A_{rs} = k_{s}\left(\delta_{r,\,\sigma(s)} - \delta_{rs}\right), \qquad k_{s} = \frac{1}{\tau_{s}}",
            label="ch07_advection",
            where=[
                (r"A_{rs}", "entry of the advection operator in 1/s, giving the rate at which region $s$ feeds region $r$"),
                (r"k_{s}", "fractional export rate of region $s$ in 1/s"),
                (r"\sigma(s)", "index of the region downstream of region $s$ in the flow path"),
                (r"\delta_{rs}", "Kronecker delta, 1 when the indices match and 0 otherwise"),
                (r"\tau_{s}", "residence time of region $s$ in s"),
            ],
        ),
        Paragraph(
            "Written this way the operator has a property the derivation depends on: every column sums to "
            "zero. The rate that leaves a region appears once on the diagonal with a negative sign and once "
            "off-diagonal with a positive sign in the row of the downstream region, so advection relocates "
            "precursors without creating or destroying them. That is what lets the steady state of the next "
            "subsection be read as a redistribution of the precursor population and the resulting "
            "$\\beta_{\\mathrm{eff}}$ reduction as a loss of worth rather than a loss of material. If the "
            "column sums were not zero the same solve would silently absorb a leak into the reported "
            "delayed fraction."
        ),
        Paragraph(
            "The operator carries a flow fraction argument. `_advection_operator(regions, flow_frac)` "
            "multiplies every rate by `flow_frac`, so a pump coastdown scales the whole transfer network "
            "down and the precursors become progressively more core-resident. At zero flow the operator is "
            "identically zero and the balance reduces to the static one, which recovers the static delayed "
            f"fraction of {kinetics.static_beta_eff * 1.0e5:.1f} pcm. The transient calls it with "
            "`state.primary_flow_frac`, so the effective delayed fraction of the integrated system rises "
            "during a flow reduction. The steady solve that defines the published "
            "`flowing_beta_eff` calls it at the default of 1.0, which is nominal flow."
        ),
        Paragraph(
            "For the reference case the diagonal of the operator is the transfer rate column of Table "
            f"{{tab:ch07_regions}}: {_num(-float(operator[0, 0]))} 1/s out of the core, "
            f"{_num(-float(operator[1, 1]))} 1/s out of the upper plenum, "
            f"{_num(-float(operator[2, 2]))} 1/s out of the pump leg, "
            f"{_num(-float(operator[3, 3]))} 1/s out of the heat exchanger, and "
            f"{_num(-float(operator[4, 4]))} 1/s out of the downcomer, which is the entry that returns to "
            "the core. The pump leg has the fastest rate because it has the smallest volume, and the core "
            "has the slowest because it has the largest. A precursor leaving the core is therefore swept "
            "through the three intermediate regions quickly and spends most of its out-of-core life in the "
            "heat exchanger and the downcomer."
        ),
        Paragraph(
            "The well-mixed treatment is an approximation to a plug flow transport with a fixed delay, and "
            "the two differ in a way worth naming once. A plug flow region returns its entire contents "
            "after exactly one residence time. A well-mixed region returns them with an exponential "
            "distribution of transit times whose mean is the residence time, so some precursors return "
            "much sooner and some much later. Five well-mixed regions in series produce a gamma-shaped "
            "transit time distribution that is a good deal narrower than one well-mixed region would give, "
            "which is part of why the circuit is divided into five rather than treated as one loop volume. "
            "The distinction matters for the frequency response of the reactor to a periodic perturbation "
            "and matters much less for the steady delayed fraction, which depends on the mean transit time "
            "through the region weights."
        ),
        Heading(3, "The balance equation"),
        Paragraph(
            "With the regions and the operator defined, the precursor balance is one ordinary differential "
            "equation for each group in each region. Production happens only in the core, because that is "
            "where fission happens. Decay happens everywhere at the group decay constant. Transport moves "
            "precursors along the loop. Equation ({eq:ch07_region_balance}) is the result, and it replaces "
            "Equation ({eq:ch07_precursor}) whenever the fuel form is a circulating liquid."
        ),
        Equation(
            r"\frac{dC_{ir}}{dt} = \frac{\beta_i}{\Lambda} P \,\delta_{r,c} - \lambda_i C_{ir} "
            r"+ \sum_{s} A_{rs} C_{is}",
            label="ch07_region_balance",
            where=[
                (r"C_{ir}", "concentration of precursor group $i$ in region $r$, in power-fraction units"),
                (r"\beta_i", "delayed neutron yield of group $i$, dimensionless"),
                (r"\Lambda", "prompt neutron generation time in s"),
                (r"P", "power fraction, dimensionless"),
                (r"\delta_{r,c}", "1 in the core region and 0 elsewhere, so production is confined to the core"),
                (r"\lambda_i", "decay constant of group $i$ in 1/s"),
                (r"A_{rs}", "advection operator of Equation ({eq:ch07_advection}) in 1/s"),
            ],
        ),
        Paragraph(
            "Two features of the equation follow from the code and are easy to misread. The first is that "
            "the production term carries no region volume. The concentrations are normalized to power "
            "fraction rather than to number density, so the production of group $i$ is "
            "$\\beta_i P / \\Lambda$ in total and it is deposited in the core entry of the source vector "
            "without division by the core volume. The volumes enter only through the residence times. The "
            "second is that the decay term is diagonal in both indices and identical in every region: a "
            "precursor does not decay faster because it is in the heat exchanger. Only its neutron's worth "
            "changes, and that enters at the source summation and not here."
        ),
        Paragraph(
            "The delayed neutron source that feeds the power equation is the importance-weighted sum of the "
            "decay rates over groups and regions, Equation ({eq:ch07_source}). This is the quantity that "
            "replaces $\\sum_i \\lambda_i C_i$ in Equation ({eq:ch07_power}) for a circulating fuel."
        ),
        Equation(
            r"S_{d} = \sum_{i=1}^{G} \lambda_i \sum_{r} w_{r} C_{ir}",
            label="ch07_source",
            where=[
                (r"S_{d}", "importance-weighted delayed neutron source in power fraction per s"),
                (r"w_{r}", "importance weight of region $r$, dimensionless, the field `importance_weight`"),
                (r"G", "number of delayed groups"),
            ],
        ),
        Heading(3, "The steady solve"),
        Paragraph(
            "Setting the left-hand side of Equation ({eq:ch07_region_balance}) to zero at constant power "
            "gives one linear system per group, Equation ({eq:ch07_steady}). `_precursor_equilibrium` "
            "assembles and solves it with `numpy.linalg.solve`, once per group, at a cost of six solves of "
            "a six by six system."
        ),
        Equation(
            r"\left(\lambda_i \mathbf{I} - \mathbf{A}\right) \mathbf{C}_i = \mathbf{S}_i, \qquad "
            r"S_{ir} = \frac{\beta_i}{\Lambda} P \,\delta_{r,c}",
            label="ch07_steady",
            where=[
                (r"\mathbf{I}", "identity matrix of size equal to the number of regions"),
                (r"\mathbf{A}", "advection operator of Equation ({eq:ch07_advection})"),
                (r"\mathbf{C}_i", "vector of steady concentrations of group $i$ over the regions"),
                (r"\mathbf{S}_i", "source vector of group $i$, non-zero only in the core entry"),
            ],
        ),
        Paragraph(
            "The system is non-singular for every group and the argument is short. $\\mathbf{A}$ has zero "
            "column sums, so adding $\\lambda_i > 0$ to the diagonal makes every column strictly dominant: "
            "the diagonal entry exceeds the sum of the magnitudes of the off-diagonal entries in its column "
            "by exactly $\\lambda_i$. A strictly column-dominant matrix is invertible. This is why the "
            "solve is a direct one and not an iteration with a convergence criterion, and why it cannot "
            "fail for any physically admissible residence time set. The same property also bounds the "
            "conditioning: the smallest singular value is at least $\\lambda_{\\min}$, so the solve is well "
            "conditioned for the slowest group and better conditioned for the faster ones."
        ),
        Paragraph(
            "The effective delayed neutron fraction is then defined by requiring that the delayed source of "
            "Equation ({eq:ch07_source}), evaluated on the steady field, equals "
            "$\\beta_{\\mathrm{eff}} P / \\Lambda$. That is exactly the identity Equation "
            "({eq:ch07_equilibrium}) establishes for a static fuel, and imposing it here is what makes the "
            "flowing case reduce to the static case in the right limit. Solving for "
            "$\\beta_{\\mathrm{eff}}$ gives Equation ({eq:ch07_betaeff})."
        ),
        Equation(
            r"\beta_{\mathrm{eff}} = \Lambda S_{d} "
            r"= \Lambda \sum_{i=1}^{G} \lambda_i \sum_{r} w_{r} C_{ir}",
            label="ch07_betaeff",
            where=[
                (r"\beta_{\mathrm{eff}}", "effective delayed neutron fraction, the field `flowing_beta_eff`"),
                (r"S_{d}", "delayed source of Equation ({eq:ch07_source}) evaluated at $P = 1$"),
            ],
        ),
        Paragraph(
            "The static limit is the check that the definition is the right one. Set $\\mathbf{A} = 0$, "
            "which is the static fuel case or equivalently zero flow. Equation ({eq:ch07_steady}) then "
            "gives $C_{ic} = \\beta_i P / (\\Lambda \\lambda_i)$ in the core and zero elsewhere, which is "
            "Equation ({eq:ch07_equilibrium}). Substituting into Equation ({eq:ch07_betaeff}) with "
            "$w_{c} = 1$ gives Equation ({eq:ch07_static_limit}). The definition therefore returns the sum "
            "of the group yields exactly, with no residual factor, and the code does not need a separate "
            "branch to produce the static answer: it produces it from the same expression."
        ),
        Equation(
            r"\beta_{\mathrm{eff}} \big|_{\mathbf{A} = 0} "
            r"= \Lambda \sum_{i} \lambda_i \frac{\beta_i}{\Lambda \lambda_i} = \sum_{i} \beta_i = \beta",
            label="ch07_static_limit",
            where=[(r"\beta", "static delayed neutron fraction, the field `static_beta_eff`")],
        ),
        Paragraph(
            "The circulating reduction is then a ratio of two evaluations of the same expression, Equation "
            "({eq:ch07_ratio}). It is reported as a ratio because that is the form the MSRE zero power "
            "measurement produced and therefore the form in which the platform can be compared against a "
            "measurement [@Pri68]."
        ),
        Equation(
            r"f = \frac{\beta_{\mathrm{eff}}}{\beta} "
            r"= \frac{\Lambda \sum_{i} \lambda_i \sum_{r} w_{r} C_{ir}}{\sum_{i} \beta_i}",
            label="ch07_ratio",
            where=[
                (r"f", "circulating to static ratio of the effective delayed neutron fraction, dimensionless"),
            ],
        ),
        Paragraph(
            "The same ratio can be written per group, Equation ({eq:ch07_group_ratio}), and the per-group "
            "form is the useful diagnostic because it separates the two competing time scales. A group "
            "whose mean life is short compared with the loop transit time decays before it leaves the core "
            "and is retained almost completely. A group whose mean life is long compared with the transit "
            "time distributes itself around the whole loop and is retained in proportion to the "
            "importance-weighted volume."
        ),
        Equation(
            r"f_i = \frac{\Lambda \lambda_i \sum_{r} w_{r} C_{ir}}{\beta_i}",
            label="ch07_group_ratio",
            where=[(r"f_i", "retention of group $i$, the ratio of its effective yield to its static yield")],
        ),
        Heading(3, "The reference case result"),
        Paragraph(
            "Table {tab:ch07_group_reduction} gives the per-group decomposition for the reference case, "
            "computed at report build time from the same `_precursor_equilibrium` call that the synthesizer "
            "makes. The retention column is Equation ({eq:ch07_group_ratio}) and the total row is Equation "
            "({eq:ch07_ratio})."
        ),
        _group_reduction_table(),
        Paragraph(
            f"The static delayed fraction is {kinetics.static_beta_eff * 1.0e5:.1f} pcm and the flowing "
            f"effective fraction is {kinetics.flowing_beta_eff * 1.0e5:.1f} pcm, so the ratio is "
            f"$f = {ratio:.4f}$. The reduction is {(1.0 - ratio) * 100.0:.1f} percent. The acceptance band "
            "the platform validates against is 0.61 to 0.83, which is the range the MSRE pumped against "
            "static reactivity measurements established and which the `beta_eff_source` string names, and "
            "the test asserts a slightly wider 0.60 to 0.85 so that a small change in the synthesized flow "
            "rate does not turn a physically reasonable answer into a failure. The test is "
            "`tests/test_step3_analysis.py::test_circulating_beta_reduction_is_derived_not_fitted`, and it "
            "asserts both the band and that `beta_eff_source` is non-empty, because a number that drives "
            "every reactivity trace in the platform has to be able to say where it came from."
        ),
        Paragraph(
            f"The per-group retentions run from {retention[0]:.4f} for the longest-lived group to "
            f"{retention[-1]:.4f} for the shortest-lived. "
            "The ordering is the expected one and its magnitude follows from the "
            f"time scales. The mean life of the slowest group is {1.0 / lambdas[0]:.1f} s against a loop "
            f"transit time of {transit:.2f} s, so that group is effectively uniformly distributed around "
            "the circuit and its retention approaches the importance-weighted volume fraction of the core. "
            f"The mean life of the fastest group is {1.0 / lambdas[5]:.3f} s, which is shorter than the "
            f"{core.residence_time_s:.2f} s core residence time, so most of that group decays before it "
            "reaches the upper plenum. Group 4 carries the largest static yield and sits in the middle of "
            "the range, which is why the overall ratio lands closer to the fast groups than a simple "
            "volume argument would suggest."
        ),
        Paragraph(
            "The core-resident fraction column gives the same story without the importance weights. It is "
            f"{float(concentrations[0][0] / concentrations[0].sum()):.3f} for the slowest group, which is "
            "the volume fraction of the core in the circulating inventory, and "
            f"{float(concentrations[5][0] / concentrations[5].sum()):.3f} for the fastest. The difference "
            "between the core-resident fraction and the retention is the contribution of the out-of-core "
            "regions at their reduced importance weights. For the slowest group the out-of-core half of the "
            "population contributes about a quarter of what it would contribute at unit weight, which is "
            "the weighted mean of 0.62, 0.18, 0.15, and 0.08 over the corresponding volumes."
        ),
        Paragraph(
            f"The delayed source at rated power is $S_{{d}} = {source:.4f}$ per s, and multiplying it by "
            f"$\\Lambda = {kinetics.prompt_lifetime_s:.2e}$ s returns the "
            f"{kinetics.flowing_beta_eff:.6f} stored in `flowing_beta_eff`. The two numbers are the same "
            "quantity in different units, and the report prints both because the source is what the power "
            "equation consumes while the fraction is what a reactivity in dollars is measured against."
        ),
        Heading(3, "Use in the transient"),
        Paragraph(
            "The steady solve does two jobs. The first is to supply `flowing_beta_eff`, which is the "
            "$\\beta_{\\mathrm{eff}}$ in the power equation and the denominator of the dollar scale. The "
            "second is to supply the initial precursor field: `_steady_precursors` calls the same function "
            "and `_initial_state` assigns its result to `state.precursor_matrix`. Using one solve for both "
            "is what makes an undisturbed reference state stationary. If the initial field and the "
            "$\\beta_{\\mathrm{eff}}$ came from different constructions, the delayed source at $t = 0$ "
            "would not equal $\\beta_{\\mathrm{eff}} P / \\Lambda$ and the power would move immediately. "
            "That was the behaviour of an earlier version, which placed the static equilibrium in the core "
            "and multiplied the loop regions by a weight: it over-predicted the delayed source by 62 "
            "percent and put the default case at a quasi-equilibrium power of 1.391, which tripped the "
            "overpower protection within one time step."
        ),
        Paragraph(
            "During the transient the precursors are advanced together with the power. `_update_kinetics` "
            "assembles one matrix over the unknown vector "
            "$[P, C_{1,1} \\ldots C_{1,R}, C_{2,1} \\ldots C_{G,R}]$ and takes one backward Euler step, "
            f"Equation ({{eq:ch07_transient_system}}). For the reference case the system has "
            f"{n_unknowns} unknowns, one power and {beta.size} groups over {len(basis.regions)} regions."
        ),
        Equation(
            r"\left(\mathbf{I} - \Delta t\, \mathbf{M}\right) \mathbf{y}^{n+1} = \mathbf{y}^{n}",
            label="ch07_transient_system",
            where=[
                (r"\mathbf{y}", "state vector of one power fraction followed by $G \\times R$ precursor concentrations"),
                (r"\mathbf{M}", "constant coefficient matrix of the coupled system at the current reactivity and flow"),
                (r"\Delta t", "kinetics substep in s, fixed at 0.05 s inside `run_transient_case`"),
                (r"R", "number of regions, 6 for the reference case"),
            ],
        ),
        Paragraph(
            "The blocks of $\\mathbf{M}$ are read directly off Equations ({eq:ch07_power}) and "
            "({eq:ch07_region_balance}). The power row holds $(\\rho - \\beta_{\\mathrm{eff}}) / \\Lambda$ "
            "on the diagonal and $\\lambda_i w_{r}$ in the precursor columns. The precursor rows hold "
            "$\\beta_i / \\Lambda$ in the power column of the core entry only, and "
            "$-\\lambda_i \\mathbf{I} + \\mathbf{A}$ in the diagonal block of each group. The advection "
            "operator is rebuilt at each step with the current `primary_flow_frac`, so a coastdown changes "
            "the operator and not just a coefficient. Solving power and precursors together rather than in "
            "sequence is what removes the explicit stability limit: the prompt eigenvalue at rated "
            f"conditions is $(\\rho - \\beta_{{\\mathrm{{eff}}}}) / \\Lambda \\approx "
            f"{-kinetics.flowing_beta_eff / kinetics.prompt_lifetime_s:.0f}$ 1/s, and forward Euler would "
            "need a step below $2 \\Lambda / (\\beta_{\\mathrm{eff}} - \\rho)$, which the fixed 0.05 s "
            "substep already violates for any positive reactivity insertion."
        ),
        Paragraph(
            "The tests that hold this section are three. "
            "`tests/test_step3_analysis.py::test_circulating_beta_reduction_is_derived_not_fitted` holds "
            "the ratio inside the measured band and holds the derivation string. "
            "`tests/test_step3_analysis.py::test_nominal_full_power_state_is_a_fixed_point` holds the "
            "consequence of using one solve for both jobs: a load follow requested to 100 percent of rated "
            "power must move the fuel temperature by less than 15 K, must not exceed 1.02 of rated power, "
            "and must not trip. "
            "`tests/test_step3_analysis.py::test_default_planned_load_follow_runs` holds that the precursor "
            "history is written to the output frame under the column `precursor_core`, so the region "
            "resolved field is reported and not only consumed internally. "
            "`tests/test_step3_analysis.py::test_static_salt_configuration_runs_without_flowing_fuel_requirement` "
            "holds the static branch."
        ),
        Figure(
            caption=(
                "Region-resolved delayed neutron precursor concentrations through a planned load follow. "
                "The core concentration responds to the power change within a few core residence times and "
                "the downcomer concentration follows it delayed by the loop transit time, which is the "
                "memory effect the advection operator represents."
            ),
            label="ch07_precursor_history",
            placeholder="Plotly precursor history from pages/2_Neutronics_Kinetics.py, planned load follow "
            "case, one trace per region from the precursor_history frame, with the power fraction on a "
            "secondary axis",
        ),
        Paragraph(
            "The dynamic behaviour the figure shows is the reason the region model is carried into the "
            "transient rather than collapsed into a single reduced $\\beta_{\\mathrm{eff}}$. A constant "
            "reduction factor would reproduce the steady delayed fraction and would miss the phase lag "
            "between the core source and the returning population entirely. The lag is what couples the "
            "kinetics to the loop transit time, and the analyses of salt system dynamics that establish its "
            "importance for stability treat it the same way [@Kre08]. Published neutronic benchmarks for "
            "fast spectrum salt concepts specify the circulating precursor treatment as part of the "
            "benchmark definition for the same reason [@Bro191]."
        ),
    )
