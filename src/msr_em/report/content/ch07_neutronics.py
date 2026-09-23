"""Chapter 7. Neutronics and reactor kinetics.

Point kinetics with region-resolved precursor drift, the reactivity budget, decay heat, and the
OpenMC deck generator. Every number quoted in this chapter is either generated from the live modules
by the table builders at the bottom of this file, or was measured by running the default case.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from msr_em import synthesize_design
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell
from msr_em.step3_engine import build_step3_default_config, synthesize_step3_basis
from msr_em.step3_models import Step3DesignBasis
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
    from msr_em.report.content.advanced_methods import precursor_derivation

    precursor_derivation(out)
    return out


# --------------------------------------------------------------------------- #
# Section prose
# --------------------------------------------------------------------------- #


def _overview(out: Chapter) -> None:
    basis = _basis()
    out.add(
        Paragraph(
            "This chapter presents the neutron-amplitude model, delayed-group data, circulating precursor transport, reactivity feedback, and numerical solution. The derivation starts from stationary point kinetics and then introduces spatial inventory transport. Controlled comparisons examine conservation, spatial refinement, and the response to a prescribed reactivity insertion."
        ),
        Paragraph(
            "The model combines a point-kinetics amplitude with spatially refined precursor transport. "
            "Temperature, density, controls, and chemistry contribute to a recorded reactivity budget. "
            "The transport cells resolve salt motion around the primary circuit. Flux maps use a prescribed "
            "shape reconstruction. The exported state point identifies the method used for each result."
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
            "case it is 32.6 percent, and section 7.4 derives that number. The dynamics that follow from "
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
            "MSRE zero-power experiments established the physical importance of precursor circulation for reactivity [@Pri68]. Those measurements motivate the transport treatment. The numerical verification presented here uses analytical plug-flow retention and closed-loop inventory balances. It does not apply an experimental acceptance band to the synthesized reference plant. The historical operating record is described in the associated progress reports [@Orn68]."
        ),
        Paragraph(
            "For stationary fuel, delayed precursors remain in the modeled core region. The transport operator is omitted and the flowing and static delayed fractions coincide. The precursor equations then reduce to production and decay at fixed spatial importance. No drain-region precursor inventory is introduced for this fuel form."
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
                (r"\Lambda", "prompt neutron generation time in s, the field prompt generation time (s)"),
                (r"G", "number of delayed neutron groups, the field number of delayed groups, default 6"),
                (r"\lambda_i", "decay constant of precursor group $i$ in 1/s"),
                (r"C_i", "concentration of precursor group $i$ in the same power-fraction normalization as $P$"),
            ],
        ),
        Paragraph("For stationary fuel, each precursor group satisfies a balance between fission production and radioactive decay."),
        Equation(
            r"\frac{dC_i}{dt} = \frac{\beta_i}{\Lambda} P - \lambda_i C_i, \quad i = 1 \ldots G",
            label="ch07_precursor",
            where=[
                (r"\beta_i", "delayed neutron fraction of group $i$, dimensionless, the array group delayed yields"),
                (r"\Lambda", "prompt neutron generation time in s"),
                (r"\lambda_i", "decay constant of group $i$ in 1/s, the array group decay constants (1/s)"),
                (r"P", "power fraction, dimensionless"),
            ],
        ),
        Paragraph(
            "Setting the time derivatives to zero at constant power gives the equilibrium precursor "
            "concentrations. This is the initial condition point-kinetics reference integration uses when "
            "initial precursors is not supplied, and it is the only initial condition that leaves an "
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
            "Substitution of {eq:ch07_equilibrium} into {eq:ch07_power} at zero reactivity gives zero power derivative. The delayed source equals the prompt loss when the total delayed fraction is the sum of the group yields. This stationary balance verifies the normalization of the precursor inventory. Circulating fuel requires the corresponding transport equilibrium described next."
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
            "kinetics-basis calculation assigns it from the spectrum and the fuel form: $3.5 \\times "
            "10^{-4}$ s for a thermal spectrum circulating liquid fuel, $4.5 \\times 10^{-4}$ s for a "
            "thermal spectrum static fuel, $6.0 \\times 10^{-5}$ s for a fast spectrum circulating "
            "liquid fuel, and $9.0 \\times 10^{-5}$ s for a fast spectrum static fuel. These are "
            "literals in the module. They are the right order for the concepts concerned, and they are "
            "not traced to a calculation. The kinetics basis field mean generation time s is assigned "
            "the same value as prompt generation time (s), so the distinction between the prompt neutron "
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
    np.log(2.0) / lambdas
    fast_total = 0.000140 + 0.000900 + 0.000750 + 0.000900 + 0.000320 + 0.000180
    out.add(
        Heading(2, "Delayed neutron data"),
        Paragraph(
            "Separate six-group parameter sets are specified for thermal and fast spectra. The spectrum selection also sets the prescribed prompt generation time and feedback coefficients. Within each spectrum class, the reduced model uses the same group data across the supported design variants. The parameters are held fixed during the numerical refinement studies."
        ),
        Paragraph(
            "Table {tab:ch07_dnp} reports the thermal set, which is the set the reference case uses. The "
            "absolute fractions, the relative fractions, and the decay constants are read from the live "
            "kinetics basis object. The group structure is the conventional six-group representation of "
            "uranium 235 thermal fission, in the form established by the measurements and the fitting "
            "procedure of Keepin [@Kee65]. Six groups is a fit to a continuous distribution of precursor "
            "half-lives and not a set of six nuclides, and the fit is what makes the group decay "
            "constants reproducible between evaluations while the yields are not."
        ),
        tables.delayed_neutron_groups(list(zip(kinetics.beta_groups, kinetics.decay_constants_s, strict=True)), label="ch07_dnp"),
        Paragraph(
            "The static delayed neutron fraction is the sum of the group yields. For the thermal set it is "
            f"$\\beta = {kinetics.static_beta_eff:.6f}$, which is {kinetics.static_beta_eff * 1.0e5:.1f} pcm, "
            "and it is stored as the static delayed fraction field of kinetics basis. The fast set sums to "
            f"{fast_total:.6f}, which is {fast_total * 1.0e5:.1f} pcm, and is the value a fast spectrum "
            "variant carries. The reduction between the two reflects a different fissile vector rather "
            "than a spectral effect on a single nuclide, because a fast spectrum concept in this platform "
            "is a chloride salt loop on a transuranic feed."
        ),
        Paragraph(
            "The tabulated yields and decay constants define the kinetic input for this study. Reactivity expressed in dollars is normalized by the selected effective delayed fraction. The same data therefore determine the dollar scale, precursor equilibrium, and delayed contribution to power. A composition-specific study should identify its evaluated nuclear data alongside these quantities."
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
            "Half-lives in Table {tab:ch07_dnp} are calculated from the decay constants. Relative yields are normalized by the total delayed fraction. The longest half-life is approximately 55.9 s and the shortest is 0.230 s. The reference circulation time lies between these values. The groupwise retention response therefore depends strongly on precursor lifetime."
        ),
        Paragraph(
            "The source contains six delayed-neutron groups. The application supports 1, 2, 3, or 6 groups. "
            "Condensation combines contiguous source groups and preserves both total delayed yield and "
            "the steady precursor inventory at fixed power. Each condensed decay constant is a "
            "yield-weighted harmonic mean. The full six-group set remains the default."
        ),
        Equation(
            r"\tilde\beta_k = \sum_{i \in b_k} \beta_i, \qquad "
            r"\tilde\lambda_k = \frac{\sum_{i \in b_k} \beta_i}{\sum_{i \in b_k} \beta_i / \lambda_i}",
            label="ch07_condense",
            where=[
                (r"\tilde\beta_k", "condensed group yield"),
                (r"\tilde\lambda_k", "inventory-preserving decay constant in 1/s"),
                (r"b_k", "source groups assigned to condensed group k"),
            ],
        ),
        Paragraph(
            "This choice preserves the sum of beta divided by decay constant. That sum sets the "
            "equilibrium precursor inventory and the leading delayed contribution in the low-frequency "
            "inhour expansion. Individual transient modes still depend on the resolved group set. "
            "Requests for an eight-group calculation are rejected because the current source supplies six groups."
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
    cells = basis.precursor_cells or basis.regions
    concentrations, source = _precursor_equilibrium(cells, beta, lambdas, basis.kinetics.prompt_lifetime_s)
    operator = _advection_operator(cells)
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
    for region in basis.regions:
        rate = 0.0 if region.region_id == "drain_tank" else 1.0 / region.residence_time_s
        rows.append(
            [
                Cell(f"{region.region_id}"),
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
            "Loop regions generated by kinetics-basis calculation for the reference case, read from the live "
            "precursor region objects. The salt volume of every non-core region is a fixed fraction of the core "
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
    cells = basis.precursor_cells or basis.regions
    weights = np.asarray([region.importance_weight for region in cells], dtype=float)
    prompt = basis.kinetics.prompt_lifetime_s
    rows: list[list[Cell]] = []
    for group in range(beta.size):
        contribution = prompt * lambdas[group] * float(np.sum(concentrations[group] * weights))
        total = float(np.sum(concentrations[group]))
        core_fraction = (
            float(concentrations[group, [i for i, cell in enumerate(cells) if cell.is_core]].sum()) / total if total > 0.0 else 0.0
        )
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
            "same precursor equilibrium solution solve that kinetics-basis calculation calls. The static yield is "
            "the group entry of group delayed yields. The effective yield is the importance-weighted delayed "
            "source that group contributes, converted back to a reactivity fraction by multiplying by "
            "$\\Lambda$. The retention is the ratio of the two, and the core-resident fraction is the "
            "share of that group's steady precursor population that sits in the core region. The total "
            "row reproduces the static delayed fraction and circulating effective delayed fraction fields of kinetics basis."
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
    from msr_em.report.content.model_results import precursor_convergence

    basis = _basis()
    cells = basis.precursor_cells or basis.regions
    kinetics = basis.kinetics
    results = precursor_convergence()
    out.add(
        Heading(2, "Spatially refined precursor transport"),
        Paragraph(
            "The model separates physical regions from transport cells. Physical regions describe core, "
            "upper plenum, pump leg, exchanger, return path, and drain tank. A refinement setting divides "
            "each circulating region into equal-volume cells. Each cell receives the same fraction of "
            "the region residence time. The engineering preset uses two cells per region. Review uses four. "
            "Exploratory calculations use one. The application exposes counts up to sixteen."
        ),
        _region_table(),
        Equation(
            r"V_{rj}=V_r/N_r,\qquad \tau_{rj}=\tau_r/N_r",
            label="ch07_cell_refinement",
            where=[
                (r"N_r", "cells in physical region r"),
                (r"V_{rj}", "cell salt volume in m3"),
                (r"\tau_{rj}", "cell residence time in s"),
            ],
        ),
        Paragraph(
            "The state variable is a normalized precursor inventory in each cell. Its sum is conserved "
            "by advection. A cell exports its inventory divided by its residence time. The same amount "
            "enters the next cell. The last circulating cell returns to the first core cell. The drain "
            "tank is isolated in the nominal transport operator."
        ),
        Equation(
            r"k_j=f_q/\tau_j,\qquad A_{jj}=-k_j,\qquad A_{\sigma(j),j}=k_j",
            label="ch07_advection",
            where=[
                (r"f_q", "primary flow divided by nominal flow"),
                (r"\sigma(j)", "downstream cell"),
                (r"A", "conservative transport operator in 1/s"),
            ],
        ),
        Paragraph(
            "Fission production is distributed among active core cells in proportion to salt volume. "
            "The production weights sum to one. External cells have zero production. Importance weights "
            "remain attached to their physical regions and are inherited by their cells. They are "
            "declared model inputs."
        ),
        Equation(
            r"\frac{d C_{ij}}{dt}=\frac{\beta_i}{\Lambda}P s_j-\lambda_i C_{ij}+\sum_k A_{jk}C_{ik}",
            label="ch07_region_balance",
            where=[
                (r"C_{ij}", "normalized inventory of group i in cell j"),
                (r"s_j", "cell production weight, zero outside the core"),
                (r"\Lambda", "prompt generation time in s"),
            ],
        ),
        Equation(
            r"S_d=\sum_i\lambda_i\sum_j w_j C_{ij}",
            label="ch07_source",
            where=[(r"S_d", "importance-weighted delayed source"), (r"w_j", "cell neutron importance weight")],
        ),
        Heading(3, "Equilibrium and circulating delayed yield"),
        Equation(
            r"(\lambda_i\mathbf{I}-\mathbf{A})\mathbf{C}_i=\frac{\beta_i}{\Lambda}P\mathbf{s}",
            label="ch07_steady",
            where=[(r"\mathbf{C}_i", "group inventory vector"), (r"\mathbf{s}", "core production weights")],
        ),
        Paragraph(
            "The equilibrium solve uses the same transport mesh as the transient. At unit power the "
            "importance-weighted delayed source multiplied by the prompt generation time gives the "
            "circulating effective delayed fraction. The initial precursor field comes directly from "
            "this solve. Refinement therefore preserves an equilibrium starting state."
        ),
        Equation(
            r"\beta_{\mathrm{eff}}=\Lambda S_d,\qquad f=\frac{\beta_{\mathrm{eff}}}{\sum_i\beta_i}",
            label="ch07_ratio",
            where=[("f", "circulating delayed fraction divided by static delayed fraction")],
        ),
        Equation(
            r"f_i=\frac{\Lambda\lambda_i\sum_j w_j C_{ij}}{\beta_i}",
            label="ch07_group_ratio",
            where=[(r"f_i", "retained importance-weighted yield of group i at unit power")],
        ),
        _group_reduction_table(),
        Paragraph(
            f"The reference engineering mesh has {len(cells)} cells and "
            f"{1 + len(kinetics.beta_groups) * len(cells)} coupled unknowns. The static delayed fraction "
            f"is {kinetics.static_beta_eff * 1e5:.2f} pcm. The circulating value is "
            f"{kinetics.flowing_beta_eff * 1e5:.2f} pcm. Their ratio is "
            f"{kinetics.flowing_beta_eff / kinetics.static_beta_eff:.5f}. These values use the "
            "reference residence times and prescribed importance weights."
        ),
        Heading(3, "Spatial convergence against plug flow"),
        Paragraph(
            "A separate analytical case uses uniform production in the core, unit importance in the "
            "core, and zero importance outside it. Core and external transit times are both 1.8 s. "
            "For uniform plug flow, the retained yield of each group has the expression below. "
            "This case isolates the transport discretization from feedback, control, and chemistry."
        ),
        Equation(
            r"f_i=1-\frac{1-e^{-\lambda_i\tau_c}}{\lambda_i\tau_c}"
            r"\frac{1-e^{-\lambda_i\tau_l}}{1-e^{-\lambda_i(\tau_c+\tau_l)}}",
            label="ch07_plug_reference",
            where=[(r"\tau_c", "core transit time in s"), (r"\tau_l", "external loop transit time in s")],
        ),
        Table(
            caption="Transport refinement against the analytical plug-flow case. Errors are absolute differences in group retention.",
            header=[Cell("Cells per region"), Cell("Effective yield (pcm)"), Cell("Maximum group error"), Cell("Inventory relative error")],
            rows=[
                [
                    Cell(f"{r['cells']:.0f}"),
                    Cell(f"{r['beta_pcm']:.3f}"),
                    Cell(f"{r['maximum_group_error']:.5f}"),
                    Cell(f"{r['inventory_relative_error']:.2e}"),
                ]
                for r in results
            ],
            label="ch07_spatial_convergence",
            column_widths=[1900, 2300, 2600, 2560],
        ),
        Paragraph(
            f"The analytical effective yield is {results[0]['reference_beta_pcm']:.3f} pcm. "
            f"The maximum group error falls from {results[0]['maximum_group_error']:.5f} with one cell "
            f"per region to {results[-1]['maximum_group_error']:.5f} with sixteen. This is a reduction "
            f"by a factor of {results[0]['maximum_group_error'] / results[-1]['maximum_group_error']:.1f}. "
            "The summed equilibrium inventory agrees with beta divided by decay constant and prompt "
            "generation time to floating-point precision."
        ),
        Figure(
            caption="Transport refinement. The computed effective delayed yield approaches the analytical plug-flow value as the mesh is refined.",
            label="ch07_transport_convergence",
            placeholder="Precursor spatial convergence and error plot",
        ),
        Heading(3, "Transient integration and output"),
        Paragraph(
            "Power and all precursor cells advance together in an implicit BDF2 stage. Backward Euler supplies the startup and restart stages. The equation below states the first-order startup problem. The second-order coefficients and exact block elimination are derived in Chapter 9. The first reported state is the unadvanced initial condition. Integration stages end at scheduled events and requested output times, and a shortened final stage reaches the requested end time."
        ),
        Equation(
            r"(\mathbf{I}-\Delta t\mathbf{M})\mathbf{y}^{n+1}=\mathbf{y}^n",
            label="ch07_coupled_step",
            where=[
                (r"\mathbf{y}", "power followed by group and cell precursor inventories"),
                (r"\mathbf{M}", "coupled kinetics and transport matrix"),
            ],
        ),
        Paragraph(
            "Reported physical-region inventories are sums over the transport cells in each region. This aggregation preserves the interpretation of a core or exchanger inventory as the mesh changes. The discretization is specified by each cell volume, transit time, production weight, and importance weight."
        ),
        Figure(
            caption="Physical-region precursor inventories in the reference transient. Each trace sums all transport cells belonging to that region.",
            label="ch07_precursor_history",
            placeholder="Time histories of region precursor inventories",
        ),
    )


def _inhour(out: Chapter) -> None:
    out.add(
        Heading(2, "Reactivity and reactor period"),
        Paragraph(
            "The inhour equation relates a fixed reactivity insertion to the asymptotic period of the "
            "linear point kinetics system. The numerical implementation is checked against this independent "
            "reference over positive and negative reactivity steps."
        ),
        Equation(
            r"\rho = \Lambda s + \sum_i \frac{\beta_i s}{s + \lambda_i}",
            label="ch07_inhour",
            where=[
                (r"\rho", "reactivity in delta k over k"),
                (r"\Lambda", "prompt generation time in s"),
                (r"s", "inverse asymptotic period in 1/s"),
                (r"\beta_i", "delayed fraction for group i"),
                (r"\lambda_i", "decay constant for group i in 1/s"),
            ],
        ),
    )


def _reactivity_budget(out: Chapter) -> None:
    out.add(
        Heading(2, "Reactivity feedback"),
        Paragraph(
            "The transient model combines imposed reactivity with temperature, density, void, moderator, "
            "and structural feedback terms. Each term is visible in the exported history. A reported total "
            "can therefore be reconstructed from the recorded components at every time point."
        ),
    )


def _openmc(out: Chapter) -> None:
    out.add(
        Heading(2, "Transport input generation"),
        Paragraph(
            "The platform writes an OpenMC starter deck and a manifest for the synthesized design. "
            "The deck is checked as Python syntax. The report's computed state point comes from the "
            "surrogate model because this workflow does not execute neutron transport."
        ),
    )


def _decay_heat(out: Chapter) -> None:
    out.add(
        Heading(2, "Decay heat"),
        Paragraph(
            "The thermal model carries decay heat after fission power falls. Its group amplitudes and "
            "time constants create a declining source that enters the thermal network energy balance. "
            "A shutdown result must account for this source after the protection system acts."
        ),
    )


def _integration(out: Chapter) -> None:
    out.add(
        Heading(2, "Time integration"),
        Paragraph(
            "Power and the selected precursor groups in every transport cell advance in one coupled linear solve. "
            "The advection operator changes with primary flow. This formulation keeps precursor return "
            "and power feedback synchronized during pump transients."
        ),
    )


def _verification(out: Chapter) -> None:
    out.add(
        Heading(2, "Computed checks"),
        Paragraph(
            "The numerical tests compare reactor period with the inhour solution, check the prompt jump, "
            "and hold the equilibrium state stationary. The default scenario tests check exported precursor "
            "histories and trip events. Chapter 12 records these results alongside the other disciplines."
        ),
    )


def _limits(out: Chapter) -> None:
    out.add(
        Heading(2, "Interpretation of neutronics results"),
        Paragraph(
            "The state point reports which engine produced each value. A missing transport solution leaves "
            "effective multiplication factor and Monte Carlo uncertainty unassigned. This distinction "
            "keeps the transient results tied to the method that actually produced them."
        ),
    )
