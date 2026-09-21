"""Chapter 3. Models For Molten Salt Reactor Analysis.

Literature review of MSR modeling approaches by phenomenon.

Organisation
------------
By phenomenon, not by code. Each level-2 section states the range of fidelity the published
literature offers for one phenomenon, gives the governing equations and the closure relations, and
closes with a single paragraph that says where this platform sits on that range and why.

The "where the platform sits" paragraphs are the load-bearing part of the chapter, and every claim
in them was checked against the source before it was written. The files read were
``msr_em.step3_engine``, ``msr_em.step4_engine``, ``msr_em.properties``,
``msr_em.numerics.inhour``, ``msr_em.numerics.integrators``, and ``STATUS.md``.

Tables that state a number the platform holds are generated from the live objects rather than typed,
for the reason given in :mod:`msr_em.report.content.tables`.
"""

from __future__ import annotations

from msr_em import properties
from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, bullets
from msr_em.report.ooxml import Cell
from msr_em.step3_engine import FAST_BETA, THERMAL_BETA, THERMAL_LAMBDA
from msr_em.step4_engine import _DECAY_HEAT_GROUPS, _decay_heat_fraction

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter("MODELS FOR MOLTEN SALT REACTOR ANALYSIS")
    _opening(out)
    _coupling(out)
    _kinetics(out)
    return out


# --------------------------------------------------------------------------- #
# Chapter opening
# --------------------------------------------------------------------------- #


def _opening(out: Chapter) -> None:
    out.add(
        Paragraph(
            "This chapter reviews the models that are used to analyze molten salt reactors (MSRs). It "
            "is organized by phenomenon rather than by code. A review organized by code answers the "
            "question of what a particular tool can do. A review organized by phenomenon answers the "
            "question a design engineer actually has, which is what range of fidelity exists for the "
            "physics in front of them and what the consequence of choosing a point in that range will "
            "be. The second question is the one this report has to answer, because the platform "
            "described in the chapters that follow occupies a specific and deliberately low point on "
            "several of those ranges."
        ),
        Paragraph(
            "Each section is built the same way. The governing equations are stated with every symbol "
            "defined. The closure relations are given with the source they come from and the range over "
            "which that source states them to apply. The available fidelity is then laid out as a "
            "ladder, from the cheapest defensible treatment to the most expensive one in current use. "
            "Each section closes with one paragraph that states which rung the platform stands on, what "
            "in the source code puts it there, and what the resulting model cannot be used for. Those "
            "closing paragraphs were written after reading the implementation, not from the "
            "documentation, and the function and field names they cite are the real ones."
        ),
        Paragraph(
            "Two omissions are stated at the front so that they are not read as gaps in the review. The "
            "platform does not transport species and it does not perform depletion or equilibrium "
            "thermochemistry. Sections 3.5 and 3.6 review both bodies of literature in full, because "
            "they define what the next capability has to do and because a reader has to be able to see "
            "what is missing in order to judge what is present. Neither section describes platform "
            "behaviour, and both say so explicitly."
        ),
        Paragraph(
            "The closing section of the chapter, section 3.10, collects the review into a single "
            "fidelity map. One row per phenomenon, with the highest fidelity available in the "
            "literature, what the platform implements, and what the platform's implementation is not "
            "adequate for. A reader who wants only the summary judgement can read Table "
            "{tab:ch03_fidelity_map} and stop there."
        ),
    )


# --------------------------------------------------------------------------- #
# 3.1 Coupling structure
# --------------------------------------------------------------------------- #


def _coupling(out: Chapter) -> None:
    out.add(
        Heading(2, "The coupling structure of the MSR modeling problem"),
        Paragraph(
            "An MSR analysis is coupled before any modeling choice is made. This is not a statement "
            "about solver architecture. It is a statement about the physics, and it holds at every "
            "level of fidelity including the lowest."
        ),
        Paragraph(
            "The chain is short enough to state one link per sentence. The fission rate depends on the "
            "neutron flux. The flux depends on temperature, through the Doppler broadening of the "
            "resonances and through the density of a fuel that is free to expand. The flux also depends "
            "on the flow, because the salt carries its delayed neutron precursors out of the core while "
            "they are still alive. The temperature depends on the flow, because the flow is what removes "
            "the heat. The flow depends on the salt density and viscosity, and under natural circulation "
            "it depends on the thermal expansion coefficient as well. Those properties depend on "
            "temperature and on composition. The composition depends on burnup, on the chemistry of the "
            "off-gas system, and on whatever an online processing system removes. Burnup depends on the "
            "fission rate, which closes the loop."
        ),
        Paragraph(
            "Written as a system of residuals, one per field, the problem takes the form of Equation "
            "({eq:ch03_coupled})."
        ),
        Equation(
            r"\begin{cases} F_{\phi}\left(\phi, T, \mathbf{u}, \mathbf{c}\right) = 0 \\ "
            r"F_{T}\left(\phi, T, \mathbf{u}, \mathbf{c}\right) = 0 \\ "
            r"F_{u}\left(T, \mathbf{u}, \mathbf{c}\right) = 0 \\ "
            r"F_{c}\left(\phi, T, \mathbf{u}, \mathbf{c}\right) = 0 \end{cases}",
            label="ch03_coupled",
            where=[
                (r"\phi", "neutron flux field, in neutrons per square metre per second"),
                (r"T", "temperature field of salt, moderator, and structure, in K"),
                (r"\mathbf{u}", "salt velocity field, in m/s"),
                (
                    r"\mathbf{c}",
                    "vector of nuclide and species concentrations in mol per cubic metre, including the "
                    "delayed neutron precursors",
                ),
                (r"F_{\phi}", "residual of the neutron balance, whose coefficients depend on $T$ and $\\mathbf{c}$"),
                (
                    r"F_{T}",
                    "residual of the energy balance, whose source depends on $\\phi$ and whose advection "
                    "depends on $\\mathbf{u}$",
                ),
                (
                    r"F_{u}",
                    "residual of the momentum balance, whose buoyancy term depends on $T$ and whose "
                    "properties depend on $\\mathbf{c}$",
                ),
                (
                    r"F_{c}",
                    "residual of the species and nuclide balances, whose production depends on $\\phi$ and "
                    "whose transport depends on $\\mathbf{u}$",
                ),
            ],
        ),
        Paragraph(
            "Every field appears in the argument list of at least three of the four residuals. That is "
            "the formal content of the claim that the problem is coupled. The dependency structure is "
            "drawn as a directed graph in Figure {fig:ch03_coupling}, where an arrow from one field to "
            "another means that the first enters the equation which determines the second."
        ),
        Figure(
            caption=(
                "Dependency structure of the MSR modeling problem. Nodes are fields, arrows are "
                "dependencies, and a cycle in the graph is a feedback loop that a solution strategy has "
                "to close. Three cycles are marked: the thermal feedback cycle, the precursor drift "
                "cycle, and the composition cycle."
            ),
            label="ch03_coupling",
            placeholder="Directed graph with nodes for neutron flux, temperature, velocity, salt "
            "properties, precursor concentration, and nuclide composition. Arrows: flux to temperature "
            "(fission power), temperature to flux (Doppler and density feedback), temperature to "
            "properties, properties to velocity, velocity to temperature (advection), velocity to "
            "precursor concentration (drift), precursor concentration to flux (delayed source), flux to "
            "composition (burnup), composition to properties, composition to flux (poisons). The three "
            "cycles drawn in different line styles.",
        ),
        Paragraph(
            "The cycles are the part that matters. A dependency graph without cycles can be solved by "
            "ordering the calculations and running each one once. A graph with cycles cannot. Three "
            "cycles are present in every MSR concept, and they have different time constants."
        ),
        *bullets(
            [
                "**The thermal feedback cycle.** Flux raises temperature, temperature reduces "
                "reactivity, and reduced reactivity lowers the flux. This cycle is present in every "
                "reactor. Its time constant is the thermal time constant of the fuel, which in a liquid "
                "fuel is the core residence time rather than a pellet conduction time.",
                "**The precursor drift cycle.** Flow removes precursors from the core, the delayed "
                "neutron source falls, the effective delayed neutron fraction falls, and the kinetic "
                "response to any reactivity change becomes faster. Flow is set by the pump and by "
                "buoyancy, and buoyancy is set by temperature, so a thermal transient changes the "
                "kinetics parameters. This cycle exists only in a circulating fuel reactor.",
                "**The composition cycle.** Fission changes the nuclide inventory, the inventory changes "
                "the poison load and the salt properties, and the properties change the heat removal and "
                "the flow. Its time constant ranges from seconds for xenon stripping to months for "
                "actinide buildup.",
            ]
        ),
        Paragraph(
            "The spread of time constants is what makes the problem stiff. In the platform's baseline "
            "design the prompt neutron generation time is 3.5e-4 s, the delayed neutron decay constants "
            "span 0.0124 1/s to 3.01 1/s, the core residence time is 1.80 s, the external loop transit "
            "time is 1.80 s, and a core thermal capacity of 596 MJ/K against 400 MW thermal gives an "
            "adiabatic heat-up rate of 0.67 K/s. Six orders of magnitude separate the fastest mode from "
            "the slowest one of interest. A method that resolves the fastest mode explicitly needs "
            "roughly five million steps to cover an hour of plant time, which is why both integrators in "
            "`msr_em.numerics.integrators` are implicit."
        ),
        Paragraph(
            "Two families of solution strategy are in use for the full problem. In an operator-split or "
            "loosely coupled scheme each physics is solved with the other fields held fixed, and the "
            "fields are exchanged between steps. This is cheap, it reuses single-physics solvers "
            "unchanged, and it is first-order accurate in the coupling at best. In a tightly coupled "
            "scheme the residuals of Equation ({eq:ch03_coupled}) are driven to zero together, either by "
            "Picard iteration within a step or by a Jacobian-free Newton-Krylov solve on the full "
            "system. MOOSE supports both, and provides the field transfers and the convergence control "
            "that make the choice a runtime option rather than a rewrite [@Mar211]."
        ),
        Paragraph(
            "For salt systems the coupled framework has been extended in two directions that matter to "
            "this review. A workflow for transient multiphysics simulation of MSR systems has been "
            "demonstrated, including the coupling of neutronics to a flowing fuel [@Abo212]. A "
            "computational framework for multiphysics multiphase species transport has been developed, "
            "which adds the liquid, wall, and gas-phase paths that section 3.5 reviews [@Tan24]. "
            "Together those two references define the upper end of the fidelity ladder for almost every "
            "phenomenon in this chapter, and each later section refers back to them rather than "
            "restating them."
        ),
        Paragraph(
            "A reduced-order model is free to sit low on the fidelity ladder for each individual "
            "physics. It is not free to remove a cycle. Removing the thermal feedback cycle produces a "
            "reactor that does not self-regulate. Removing the precursor drift cycle produces a reactor "
            "whose kinetics do not respond to a pump trip. Removing the composition cycle produces a "
            "reactor whose reactivity balance is constant over a campaign. Each of those is a "
            "qualitative error rather than a quantitative one, and no amount of tuning inside the "
            "remaining physics repairs it. This is the criterion by which the platform's reductions were "
            "chosen, and the criterion by which they should be judged."
        ),
        Paragraph(
            "**Where the platform sits.** The platform implements the thermal feedback cycle and the "
            "precursor drift cycle, and does not implement the composition cycle. In "
            "`msr_em.step3_engine`, `_update_kinetics` assembles one backward Euler step over a single "
            "coupled system of 37 unknowns, being one power plus six delayed groups on each of six loop "
            "regions, so power and the precursor field advance together rather than in sequence. "
            "Temperature feedback enters through `FeedbackCoefficients` and the primary flow fraction "
            "scales the advection operator, so both cycles close within a step. The composition cycle is "
            "absent. `run_depletion_case` is an uncoupled bookkeeping calculation whose output is never "
            "returned to the transient, and salt properties are evaluated as functions of temperature "
            "alone. Coupling between the two engines is one-way, since `run_step4_analysis` accepts a "
            "`step3_bundle` argument while `run_step3_analysis` accepts nothing from step 4. The "
            "platform is therefore adequate for showing that a design self-regulates and responds to a "
            "loss of flow, and is not adequate for any question whose answer depends on composition "
            "change."
        ),
    )


# --------------------------------------------------------------------------- #
# 3.2 Neutron kinetics with a circulating fuel
# --------------------------------------------------------------------------- #


def _kinetics(out: Chapter) -> None:
    out.add(
        Heading(2, "Neutron kinetics with a circulating fuel"),
        Paragraph(
            "Kinetics is the phenomenon on which a circulating fuel differs most sharply from every "
            "other reactor, and it is the one for which the MSR literature contains the most "
            "development. This section starts from the standard point kinetics equations, derives the "
            "modification a circulating fuel requires, gives the closed-form result for a plug-flow "
            "loop, and then sets out the fidelity ladder."
        ),
        Heading(3, "The point kinetics equations"),
        Paragraph(
            "Point kinetics follows from separating the neutron flux into an amplitude and a fixed shape "
            "function, then projecting the time-dependent transport equation onto the adjoint flux of "
            "the critical state. The shape is assumed not to change. What remains is one ordinary "
            "differential equation for the amplitude and one for each delayed neutron precursor group, "
            "given as Equations ({eq:ch03_pk_power}) and ({eq:ch03_pk_precursor})."
        ),
        Equation(
            r"\frac{dP}{dt} = \frac{\rho\left(t\right) - \beta_{\mathrm{eff}}}{\Lambda} P\left(t\right) "
            r"+ \sum_{i=1}^{N} \lambda_i C_i\left(t\right)",
            label="ch03_pk_power",
            where=[
                (r"P", "reactor power, normalised to the rated value so that it is dimensionless"),
                (r"t", "time in s"),
                (r"\rho", "reactivity, dimensionless, reported in the platform in pcm where 1 pcm is 1e-5"),
                (r"\beta_{\mathrm{eff}}", "effective delayed neutron fraction, dimensionless"),
                (r"\Lambda", "prompt neutron generation time in s"),
                (r"N", "number of delayed neutron groups, six in the platform's default configuration"),
                (r"\lambda_i", "decay constant of precursor group $i$, in 1/s"),
                (
                    r"C_i",
                    "concentration of precursor group $i$, carried in the same normalisation as $P$ so "
                    "that it is also dimensionless",
                ),
            ],
        ),
        Equation(
            r"\frac{dC_i}{dt} = \frac{\beta_i}{\Lambda} P\left(t\right) - \lambda_i C_i\left(t\right), "
            r"\quad i = 1, \ldots, N",
            label="ch03_pk_precursor",
            where=[
                (r"\beta_i", "delayed neutron fraction of group $i$, dimensionless"),
                (
                    r"\beta_{\mathrm{eff}}",
                    "the sum of the $\\beta_i$ for a static fuel; for a circulating fuel it is smaller, "
                    "as section 3.2.2 derives",
                ),
            ],
        ),
        Paragraph(
            "The equilibrium condition of Equations ({eq:ch03_pk_power}) and ({eq:ch03_pk_precursor}) "
            "at zero reactivity is $C_i = \\beta_i P / (\\Lambda \\lambda_i)$. That normalisation is the "
            "usual place an implementation goes wrong, because omitting the $\\Lambda$ scales the "
            "delayed source by a factor of order 3e-4 and the power collapses within a step. "
            "`solve_point_kinetics` in `msr_em.numerics.integrators` uses that equilibrium as its "
            "default initial condition and `tests/test_numerics.py` asserts that the default condition "
            "does not drift."
        ),
        Paragraph(
            "The group constants are experimental data. The six-group representation and the "
            "measurements behind it are due to Keepin [@Kee65], and every modern evaluation is a "
            "refitting of the same class of experiment. Table {tab:ch03_dnp_thermal} gives the set the "
            "platform uses for a thermal spectrum concept, read from the live arrays `THERMAL_BETA` and "
            "`THERMAL_LAMBDA` in `msr_em.step3_engine` so that the table cannot disagree with the model."
        ),
        tables.delayed_neutron_groups(
            list(zip(THERMAL_BETA.tolist(), THERMAL_LAMBDA.tolist(), strict=True)),
            label="ch03_dnp_thermal",
        ),
        Paragraph(
            f"The total delayed neutron fraction of that set is {float(THERMAL_BETA.sum()):.6g}. A "
            "separate array, `FAST_BETA`, holds a fast-spectrum set whose total is "
            f"{float(FAST_BETA.sum()):.6g}, roughly half the thermal value, which is the expected "
            "consequence of fissioning plutonium and higher actinides rather than uranium-235. The "
            "platform selects between the two on `neutron_spectrum` alone. Neither array is traced to a "
            "named evaluated nuclear data file release, and `STATUS.md` records that gap as absent "
            "rather than unvalidated, because the values are present and only their provenance is "
            "missing. A user who needs kinetics data for a licensing calculation should replace both "
            "arrays with a cited evaluation."
        ),
        Paragraph(
            "The function `_condense` reduces the six-group set to one, two, three, or eight groups on "
            "request, conserving the total fraction and taking a fraction-weighted mean of the decay "
            "constants within each merged block. Condensation preserves the total delayed source at "
            "steady state and does not preserve the shape of the transient response, so a condensed set "
            "is a speed option and not an equivalent model."
        ),
        Paragraph(
            "For a step change in reactivity the system of Equations ({eq:ch03_pk_power}) and "
            "({eq:ch03_pk_precursor}) is linear with constant coefficients, and its asymptotic behaviour "
            "is a pure exponential whose rate satisfies the inhour equation, Equation "
            "({eq:ch03_inhour}). This is an exact result rather than an approximation, which is what "
            "makes it usable as a verification reference."
        ),
        Equation(
            r"\rho = s \Lambda + \sum_{i=1}^{N} \frac{\beta_i s}{s + \lambda_i}",
            label="ch03_inhour",
            where=[
                (r"s", "asymptotic growth rate in 1/s, the reciprocal of the stable reactor period"),
                (r"\rho", "step reactivity, dimensionless"),
                (r"\Lambda", "prompt neutron generation time in s"),
                (r"\beta_i", "delayed neutron fraction of group $i$"),
                (r"\lambda_i", "decay constant of group $i$ in 1/s"),
            ],
        ),
        Paragraph(
            "With $N$ delayed groups Equation ({eq:ch03_inhour}) has $N+1$ real roots that interlace the "
            "negative decay constants, so exactly one root lies above the smallest $-\\lambda_i$ and "
            "that root is the dominant one. `inhour_period` in `msr_em.numerics.inhour` exploits the "
            "interlacing to bracket the dominant root and bisect on it, rather than using a general root "
            "finder that could be thrown across a pole. The same property gives a physical statement "
            "worth recording: the negative period is bounded below by the longest-lived precursor no "
            "matter how negative the reactivity, so no scram produces an arbitrarily short negative "
            "period, and `inhour_reactivity` raises rather than extrapolating when asked for one."
        ),
        Heading(3, "The circulating fuel modification"),
        Paragraph(
            "In a circulating fuel reactor Equation ({eq:ch03_pk_precursor}) is wrong, because a "
            "precursor born in the core does not stay there. The precursor is a chemical species "
            "dissolved in a moving liquid, and its balance is a transport equation rather than an "
            "ordinary differential equation. The correct local statement is Equation "
            "({eq:ch03_precursor_transport})."
        ),
        Equation(
            r"\frac{\partial C_i}{\partial t} + \nabla \cdot \left(\mathbf{u} C_i\right) = "
            r"\nabla \cdot \left(D_t \nabla C_i\right) + \frac{\beta_i}{\Lambda} S\left(\mathbf{r}, t\right) "
            r"- \lambda_i C_i",
            label="ch03_precursor_transport",
            where=[
                (r"C_i", "local concentration of precursor group $i$, in 1 per cubic metre"),
                (r"\mathbf{u}", "salt velocity field in m/s"),
                (r"D_t", "effective turbulent diffusivity of the precursor in the salt, in square metres per second"),
                (
                    r"S",
                    "normalised fission source density in 1 per cubic metre per second, nonzero only where "
                    "fuel is being fissioned",
                ),
                (r"\mathbf{r}", "position vector in m"),
                (r"\lambda_i", "decay constant of group $i$ in 1/s"),
                (r"\beta_i, \Lambda", "as defined for Equation ({eq:ch03_pk_precursor})"),
            ],
        ),
        Paragraph(
            "Three consequences follow, and they are the whole of the circulating fuel kinetics problem. "
            "The salt carries its precursors out of the core. A fraction of them decay in the external "
            "loop, where the neutron they emit is born outside the multiplying region and is almost "
            "entirely lost. The precursors that survive the loop transit return to the core and "
            "contribute there, delayed by the transit time rather than only by their own half-life."
        ),
        Paragraph(
            "The effect on the amplitude equation is expressed by replacing $\\beta_i$ with an effective "
            "value. The formal definition is an adjoint-weighted ratio of the delayed source in the "
            "flowing state to the delayed source in the static state, Equation ({eq:ch03_beta_eff})."
        ),
        Equation(
            r"\frac{\beta_{\mathrm{eff},i}}{\beta_i} = "
            r"\frac{\int \phi^{*}\left(\mathbf{r}\right) \chi_d \lambda_i C_i\left(\mathbf{r}\right) \, dV}"
            r"{\int \phi^{*}\left(\mathbf{r}\right) \chi_d \lambda_i C_i^{0}\left(\mathbf{r}\right) \, dV}",
            label="ch03_beta_eff",
            where=[
                (r"\beta_{\mathrm{eff},i}", "effective delayed neutron fraction of group $i$ for the flowing state"),
                (r"\phi^{*}", "adjoint flux of the critical state, which weights a neutron by its importance"),
                (r"\chi_d", "delayed neutron emission spectrum, integrated over energy in this reduced form"),
                (r"C_i", "steady precursor field of the flowing state, from Equation ({eq:ch03_precursor_transport})"),
                (r"C_i^{0}", "steady precursor field the same fission source would produce with no flow"),
                (r"dV", "volume element, integrated over the whole salt inventory"),
            ],
        ),
        Paragraph(
            "Equation ({eq:ch03_beta_eff}) is the definition and not a recipe, because it needs both the "
            "adjoint flux and the flowing precursor field. The useful engineering result is what it "
            "reduces to for a plug-flow loop in which the fission source is uniform over the core, the "
            "adjoint weight is one inside the core and zero outside it, and axial mixing is neglected. "
            "Integrating Equation ({eq:ch03_precursor_transport}) along a fluid element's path through "
            "the core and then around the external loop, and requiring the result to be periodic, gives "
            "Equation ({eq:ch03_plug_flow})."
        ),
        Equation(
            r"\frac{\beta_{\mathrm{eff},i}}{\beta_i} = 1 - "
            r"\frac{1 - \exp\left(-\lambda_i \tau_c\right)}{\lambda_i \tau_c} \cdot "
            r"\frac{1 - \exp\left(-\lambda_i \tau_l\right)}{1 - \exp\left(-\lambda_i \left(\tau_c + \tau_l\right)\right)}",
            label="ch03_plug_flow",
            where=[
                (r"\tau_c", "core residence time in s, being the core salt volume divided by the volumetric flow"),
                (r"\tau_l", "external loop transit time in s, for the salt outside the core"),
                (r"\lambda_i", "decay constant of group $i$ in 1/s"),
                (
                    r"\beta_{\mathrm{eff},i}/\beta_i",
                    "reduction factor for group $i$, dimensionless and bounded between "
                    "$\\tau_c/(\\tau_c+\\tau_l)$ and 1",
                ),
            ],
        ),
        Paragraph(
            "Three limits confirm the form. As $\\tau_l \\rightarrow 0$ the second factor vanishes and "
            "the ratio goes to 1, which is the static result. As $\\lambda_i \\rightarrow \\infty$ the "
            "first factor vanishes and the ratio again goes to 1, because a precursor with a half-life "
            "much shorter than the core residence time decays before it can leave. As $\\lambda_i "
            "\\rightarrow 0$ the ratio goes to $\\tau_c/(\\tau_c + \\tau_l)$, which is the fraction of "
            "the loop inventory that is inside the core at any instant, and is the right answer for a "
            "precursor that never decays."
        ),
        Paragraph(
            "Evaluated for the platform's baseline geometry, where $\\tau_c$ and $\\tau_l$ are both "
            "1.80 s, Equation ({eq:ch03_plug_flow}) gives group reduction factors of 0.500, 0.500, "
            "0.502, 0.512, 0.624, and 0.817 in order of increasing decay constant. The fraction-weighted "
            "total is 0.533. The long-lived groups, which carry most of the total fraction, are reduced "
            "almost to the inventory limit of 0.5, and only the shortest-lived group is substantially "
            "retained. Figure {fig:ch03_beta_transit} shows the dependence on loop transit time at fixed "
            "core residence time, which is the form in which the result is useful during layout, because "
            "loop transit time is a consequence of piping length and pump head."
        ),
        Figure(
            caption=(
                "Effective delayed neutron fraction of a circulating fuel, normalised to the static "
                "value, against external loop transit time at fixed core residence time. Curves are "
                "drawn per delayed group and for the fraction-weighted total, from Equation "
                "({eq:ch03_plug_flow}). The horizontal asymptote of the total is set by the ratio of "
                "core salt volume to total salt volume."
            ),
            label="ch03_beta_transit",
            placeholder="Line plot: x axis external loop transit time from 0 s to 20 s, y axis "
            "beta_eff/beta from 0 to 1. Seven curves, one per delayed group plus the weighted total, "
            "evaluated from Equation for the plug-flow reduction at a core residence time of 1.80 s. "
            "Mark the platform's operating point at 1.80 s and the inventory asymptote.",
        ),
        Paragraph(
            "The measured basis for all of this is the MSRE. The zero-power physics experiments "
            "characterised the reactor with the fuel pumped and with the fuel static, so the reduction "
            "is available as a measured difference rather than only as a calculation [@Pri68], and the "
            "program progress reports carry the supporting rod-worth and period measurements [@Orn68]. "
            "The dynamics that follow from a reduced and flow-dependent $\\beta_{\\mathrm{eff}}$, "
            "including the stability of the coupled system and the response to a pump trip, have been "
            "analyzed in detail for MSR concepts generally [@Kre08]."
        ),
        Heading(3, "The fidelity ladder"),
        Paragraph(
            "Four rungs are in current use. They are listed in increasing order of cost, and the "
            "distinction between them is what the model does with the precursor field rather than what "
            "it does with the flux."
        ),
        *bullets(
            [
                "**Point kinetics with a drift correction.** Equations ({eq:ch03_pk_power}) and "
                "({eq:ch03_pk_precursor}) are integrated with $\\beta_{\\mathrm{eff}}$ reduced by a "
                "factor taken from Equation ({eq:ch03_plug_flow}) or from a measurement. The precursor "
                "field is not resolved. The correction is a constant, so the model cannot represent a "
                "change in flow.",
                "**Point kinetics with an explicit precursor advection equation.** The loop is divided "
                "into regions, each precursor group is given one unknown per region, and the advection "
                "between regions is written as a transfer matrix. The reduction in "
                "$\\beta_{\\mathrm{eff}}$ is then an output of the model rather than an input, and it "
                "responds to flow.",
                "**Multigroup diffusion or transport with precursor transport.** The flux shape is "
                "solved rather than assumed, and the precursor concentrations are advected on the same "
                "mesh. This is the first rung on which a local power peak, a rod shadow, or an "
                "asymmetric flow distribution changes the answer.",
                "**Continuous-energy Monte Carlo with a moving precursor source.** The transport "
                "solution is essentially exact for a given cross section library, and the delayed source "
                "is placed where the precursor field says it decayed. Cost is high enough that this rung "
                "is used to produce reference solutions and kinetics parameters, not to run transients.",
            ]
        ),
        Paragraph(
            "The second rung is the one worth writing down, because it is where a reduced-order platform "
            "can sit while still responding to flow. Discretising Equation "
            "({eq:ch03_precursor_transport}) over a small number of well-mixed loop regions and taking "
            "the steady state gives one linear system per delayed group, Equation "
            "({eq:ch03_region_balance})."
        ),
        Equation(
            r"\left(\lambda_i \mathbf{I} - \mathbf{A}\right) \mathbf{C}_i = \mathbf{S}_i, \qquad "
            r"\mathbf{S}_i = \frac{\beta_i P}{\Lambda} \mathbf{e}_{\mathrm{core}}",
            label="ch03_region_balance",
            where=[
                (r"\mathbf{C}_i", "vector of precursor concentrations of group $i$, one entry per loop region"),
                (r"\mathbf{I}", "identity matrix of size equal to the number of regions"),
                (
                    r"\mathbf{A}",
                    "advection operator in 1/s, whose off-diagonal entries are the inverse residence "
                    "times of the donating regions and whose column sums are zero",
                ),
                (r"\mathbf{S}_i", "production vector in 1/s, nonzero only in the region where fission occurs"),
                (r"\mathbf{e}_{\mathrm{core}}", "unit vector selecting the core region"),
                (r"P", "power, normalised to the rated value"),
                (r"\lambda_i, \beta_i, \Lambda", "as defined for Equation ({eq:ch03_pk_precursor})"),
            ],
        ),
        Paragraph(
            "The zero column sums of $\\mathbf{A}$ are the property that makes the result interpretable. "
            "Every rate that leaves a region is added to exactly one other region, so advection "
            "relocates precursors without creating or destroying them, and the reduction in the delayed "
            "source is therefore a loss of importance rather than a loss of mass. The same property "
            "makes $\\lambda_i \\mathbf{I} - \\mathbf{A}$ strictly column-dominant and hence "
            "non-singular for every group with $\\lambda_i > 0$, so Equation "
            "({eq:ch03_region_balance}) is one direct solve and not an iteration."
        ),
        Paragraph(
            "The third rung requires the flux itself. In multigroup diffusion the time-dependent balance "
            "for a circulating fuel is Equation ({eq:ch03_multigroup}), which differs from the "
            "static-fuel form only in that the last term is fed by a precursor field that was advected "
            "rather than by one in local equilibrium with the flux."
        ),
        Equation(
            r"\frac{1}{v_g}\frac{\partial \phi_g}{\partial t} = \nabla \cdot D_g \nabla \phi_g "
            r"- \Sigma_{r,g}\phi_g + \sum_{g'} \Sigma_{s,g' \rightarrow g}\phi_{g'} "
            r"+ \chi_{p,g}\left(1 - \beta\right)\sum_{g'}\nu\Sigma_{f,g'}\phi_{g'} "
            r"+ \chi_{d,g}\sum_i \lambda_i C_i",
            label="ch03_multigroup",
            where=[
                (r"\phi_g", "scalar flux of energy group $g$, in neutrons per square metre per second"),
                (r"v_g", "mean neutron speed of group $g$ in m/s"),
                (r"D_g", "diffusion coefficient of group $g$ in m"),
                (r"\Sigma_{r,g}", "macroscopic removal cross section of group $g$ in 1/m"),
                (r"\Sigma_{s,g' \rightarrow g}", "macroscopic scattering cross section from group $g'$ into group $g$ in 1/m"),
                (r"\nu\Sigma_{f,g'}", "neutron production cross section of group $g'$ in 1/m"),
                (r"\chi_{p,g}", "prompt fission spectrum fraction emitted into group $g$, dimensionless"),
                (r"\chi_{d,g}", "delayed neutron spectrum fraction emitted into group $g$, dimensionless"),
                (r"\beta", "total delayed neutron fraction, dimensionless"),
                (r"C_i", "advected precursor field of group $i$, from Equation ({eq:ch03_precursor_transport})"),
            ],
        ),
        Paragraph(
            "At the top of the ladder the reference for MSR neutronics is the benchmark performed for "
            "the molten salt fast reactor within the EVOL project, which compared continuous-energy "
            "Monte Carlo and deterministic solutions of the same specified geometry and composition "
            "[@Bro191]. That benchmark is the only widely available MSR neutronics problem with a "
            "published multi-code solution, and section 3.9 returns to what a reduced-order platform can "
            "and cannot take from it."
        ),
        Paragraph(
            "**Where the platform sits.** The platform stands on the second rung and does not attempt "
            "the third or fourth. `synthesize_step3_basis` builds between one and six loop regions from "
            "the scope, computes the core residence time as the core salt volume over the volumetric "
            "flow, solves Equation ({eq:ch03_region_balance}) in `_precursor_equilibrium`, and sets "
            "`KineticsBasis.flowing_beta_eff` to the importance-weighted delayed source that results. "
            "For the baseline design this gives 0.004473 against a static 0.006502, a ratio of 0.688, "
            "which is higher than the plug-flow value of 0.533 quoted above because the platform assigns "
            "nonzero importance weights of 0.62, 0.18, 0.15, 0.08, and 0.02 to the five out-of-core "
            "regions whereas the plug-flow reduction assumes zero. Those weights are literals in "
            "`synthesize_step3_basis` and are not derived from an adjoint calculation, so the difference "
            "between 0.688 and 0.533 is a modeling assumption and not a result. During a transient "
            "`_update_kinetics` scales the advection operator by `state.primary_flow_frac`, so the "
            "kinetics do respond to a pump coastdown. What the platform does not do is solve for the "
            "flux: `STATUS.md` records neutron transport as absent, `StatePointSummary.transport_solved` "
            "is false on every path, `keff` is returned as `None` rather than fabricated, and the flux "
            "maps from `_generate_flux_maps` are an analytic shape of the form $(1 - r^{1.8})^{1.1}$ "
            "radially and $\\cos^2(\\pi \\zeta / 2)$ axially. The kinetics model is therefore adequate "
            "for a scoping study of transient response and for sizing a control system, and it is not "
            "adequate for any statement about criticality, about local power peaking, or about a "
            "reactivity coefficient, all of which require the transport solution the platform does not "
            "perform."
        ),
    )
