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
for the reason given in :mod:tables.
"""

from __future__ import annotations

from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, bullets
from msr_em.report.ooxml import Cell
from msr_em.step3_engine import THERMAL_BETA, THERMAL_LAMBDA

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter("MODELS FOR MOLTEN SALT REACTOR ANALYSIS")
    _opening(out)
    _coupling(out)
    _kinetics(out)
    _remaining_phenomena(out)
    return out


def _remaining_phenomena(out: Chapter) -> None:
    sections = (
        (
            "Thermal hydraulics",
            "A system model closes mass, momentum, and energy balances over loop nodes. "
            "Film correlations and wall conduction close the heat transfer terms. Spatial CFD can resolve "
            "mixing and local wall temperatures. The present platform uses a lumped network, with its "
            "design-point geometry and property correlations exposed in chapter 8.",
        ),
        (
            "Salt properties",
            "Density, heat capacity, viscosity, and conductivity set the thermal and "
            "hydraulic response. The platform evaluates temperature-dependent correlations with stated "
            "windows and uncertainty bands. Appendix B lists the values used in the reference case.",
        ),
        (
            "Species transport",
            "Advection, decay, transfer to surfaces, and removal determine the "
            "distribution of mobile species. A resolved species model needs flow fields and boundary "
            "transfer laws. The platform's off-gas and chemistry calculations use aggregate inventories "
            "for design screening.",
        ),
        (
            "Depletion and thermochemistry",
            "Depletion changes nuclide inventories as power accumulates. "
            "Chemical equilibrium connects those inventories to salt composition and corrosion state. "
            "The current depletion and chemistry outputs are reduced-order projections and are reported "
            "separately from the transient state.",
        ),
        (
            "Structural response",
            "Temperature and pressure create stress in the vessel and heat "
            "exchanger. A screening calculation can rank components by stress ratio. A detailed assessment "
            "needs component geometry, load combinations, and material data at the exposure conditions.",
        ),
        (
            "Plant controls",
            "Sensor measurements, control commands, and protection trips alter the "
            "trajectory. The platform stores those connections in its design package and executes them "
            "in the supervisory simulator. Chapter 9 reports the event sequence for a worked case.",
        ),
        (
            "Evidence and validation",
            "An analytical reference can verify a numerical solver. An "
            "experimental benchmark tests the physical model. The platform records these as distinct "
            "evidence types. Chapter 12 lists the present test and benchmark inventory.",
        ),
    )
    for title, body in sections:
        out.add(Heading(2, title), Paragraph(body))
    out.add(
        Heading(2, "Model fidelity map"),
        Paragraph(
            "Table {tab:ch03_fidelity_map} links each physical discipline to the formulation used in this study and to methods that resolve additional spatial detail. Later chapters present the equations and numerical results for the selected formulations."
        ),
        Table(
            caption="Methods used in the platform and corresponding spatial analysis methods.",
            header=[Cell("Discipline"), Cell("Platform method"), Cell("Detailed method")],
            rows=[
                [Cell("Neutronics"), Cell("Point kinetics and loop precursor balance"), Cell("Transport with precursor advection")],
                [Cell("Thermal hydraulics"), Cell("Lumped salt and structure network"), Cell("Resolved flow and conjugate heat transfer")],
                [Cell("Geometry"), Cell("Faceted parametric assembly"), Cell("Solid CAD with clearance and fabrication rules")],
                [Cell("Chemistry"), Cell("Aggregate inventory proxies"), Cell("Species transport and equilibrium")],
                [Cell("Structures"), Cell("Stress screening"), Cell("Finite element load analysis")],
            ],
            label="ch03_fidelity_map",
            column_widths=[2000, 3520, 3840],
        ),
    )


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
        Paragraph("Written as a system of residuals, one per field, the problem takes the form of Equation ({eq:ch03_coupled})."),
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
                    "vector of nuclide and species concentrations in mol per cubic metre, including the delayed neutron precursors",
                ),
                (r"F_{\phi}", "residual of the neutron balance, whose coefficients depend on $T$ and $\\mathbf{c}$"),
                (
                    r"F_{T}",
                    "residual of the energy balance, whose source depends on $\\phi$ and whose advection depends on $\\mathbf{u}$",
                ),
                (
                    r"F_{u}",
                    "residual of the momentum balance, whose buoyancy term depends on $T$ and whose properties depend on $\\mathbf{c}$",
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
                "to close. The diagram shows thermal feedback and the coupling between salt flow and "
                "precursor transport."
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
            "The spread of time scales makes the coupled equations stiff. The reference prompt generation time is 3.5e-4 s. The delayed-group decay constants range from 0.0124 to 3.01 inverse seconds. Core and external-loop transit times are each 1.80 s. A core thermal capacitance of 596 MJ/K at 400 MW corresponds to an adiabatic heating rate of 0.67 K/s. Implicit kinetics integration addresses rapidly decaying modes, while time-step refinement measures the accuracy of the resolved transient."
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
            "The coupled transient calculation includes thermal feedback and circulating precursor transport. Power and all group inventories are advanced in one implicit BDF2 stage, with backward Euler startup and restarts. The engineering reference has eleven transport cells and six groups, giving 67 kinetic unknowns. Temperature supplies the reactivity feedback and flow scales the advection operator. Composition is held fixed during these transients. A separate depletion estimate does not alter the transient material state."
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
                    "concentration of precursor group $i$, carried in the same normalisation as $P$ so that it is also dimensionless",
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
                    "the sum of the $\\beta_i$ for a static fuel; for a circulating fuel it is smaller, as section 3.2.2 derives",
                ),
            ],
        ),
        Paragraph(
            "At zero reactivity, the stationary point-kinetics state satisfies $C_i=\\beta_iP/(\\Lambda\\lambda_i)$. Substitution into the power balance cancels prompt loss and delayed production exactly. This identity defines the initial precursor state for the stationary reference problem and verifies the normalization of the delayed source."
        ),
        Paragraph(
            "The six-group delayed-neutron representation originates in measurements of precursor decay following fission [@Kee65]. Table {tab:ch03_dnp_thermal} gives the thermal-spectrum parameter set used here. The same yields and decay constants define the numerical experiments in the subsequent kinetics chapter."
        ),
        tables.delayed_neutron_groups(
            list(zip(THERMAL_BETA.tolist(), THERMAL_LAMBDA.tolist(), strict=True)),
            label="ch03_dnp_thermal",
        ),
        Paragraph(
            "The prescribed thermal delayed yield totals 0.006502. The fast-spectrum set totals 0.00319. These values define the reactivity scale in the reduced model. The numerical studies retain the selected data while varying the discretization."
        ),
        Paragraph(
            "The function condense combines the six-group source into one, two, or three groups. "
            "The full six-group source remains available. Each reduced group retains the sum of its "
            "component yields. Its decay constant is the yield-weighted harmonic mean. This choice "
            "preserves equilibrium precursor inventory and the leading delayed term in the "
            "low-frequency inhour expansion. Chapter 7 gives the equations and conservation checks."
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
            "For positive delayed-group yields, the inhour roots interlace the negative decay constants. The dominant root lies above the least negative decay pole. Bracketing within that interval isolates the physically relevant asymptotic rate. At strongly negative reactivity, the dominant decay approaches the longest-lived precursor rate. This behavior provides an analytical check on subcritical kinetics."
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
                    "normalised fission source density in 1 per cubic metre per second, nonzero only where fuel is being fissioned",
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
                    "reduction factor for group $i$, dimensionless and bounded between $\\tau_c/(\\tau_c+\\tau_l)$ and 1",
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
            r"""\begin{aligned}
\frac{1}{v_g}\frac{\partial \phi_g}{\partial t} &= \nabla \cdot D_g \nabla \phi_g - \Sigma_{r,g}\phi_g \\
&\quad + \sum_{g'} \Sigma_{s,g' \rightarrow g}\phi_{g'} \\
&\quad + \chi_{p,g}\left(1 - \beta\right)\sum_{g'}\nu\Sigma_{f,g'}\phi_{g'} \\
&\quad + \chi_{d,g}\sum_i \lambda_i C_i
\end{aligned}""",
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
            "**Platform implementation.** The platform uses point kinetics coupled to a spatially "
            "refined precursor network. kinetics-basis calculation creates physical salt regions from "
            "the scope. transport-cell subdivision divides each circulating region into equal-volume "
            "cells while preserving its volume and transit time. precursor equilibrium solution solves "
            "the steady inventory balance on this mesh. The weighted delayed source determines "
            "Kinetics Basis flowing beta eff. Chapter 7 reports the value from the current design "
            "basis and compares spatial refinement against an analytical plug-flow case. "
            "Region importance weights are prescribed model inputs. The drain tank is isolated "
            "from the nominal circulating path. During a transient, coupled kinetics stage scales "
            "the conservative advection operator by state primary flow frac. Fission production "
            "is distributed across core cells in proportion to salt volume. This treatment connects "
            "pump coastdown, precursor redistribution, delayed yield, and power response. "
            "The exported history aggregates cell inventories into the original physical regions. "
            "Flux maps use a prescribed spatial shape. The transport status and effective multiplication factor fields "
            "separately identify whether an external neutron transport solution is available."
        ),
    )
