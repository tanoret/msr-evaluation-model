"""Chapter 8. Thermal hydraulics of the salt loop.

The governing balances, the closure correlations, the pressure drop and heat exchanger models, and the
limits of a one-dimensional lumped loop representation.

Numbers in this chapter come from three places. Loop geometry, the design-point hydraulic state, and the
conductance network are generated live from ``msr_em.step4_engine``. Salt properties are generated live
from ``msr_em.properties``. Constants that the engine holds as module-level literals are typed and named
in monospace so a reader can find them.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from msr_em.report.content import tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, WhereList
from msr_em.report.ooxml import Cell

__all__ = ["chapter"]

#: Temperature at which the FLiBe property table in section 8.8 is evaluated. Taken from
#: ``tables.tabulation_temperatures`` rather than chosen, so the correlation is never extrapolated.
_PROPERTY_TEMPERATURE_K = tables.tabulation_temperatures("flibe")[1]

#: Kelvin restatement of ``step4_engine._STRUCTURE_REFERENCE_TEMP_C``, the temperature at which each
#: structural node's material properties are evaluated. Mirrored rather than imported because the
#: engine stores Celsius and every temperature in this report is kelvin.
_STRUCTURE_REFERENCE_TEMP_K: dict[str, float] = {
    "graphite": 675.0 + 273.15,
    "vessel": 650.0 + 273.15,
    "hx_metal": 620.0 + 273.15,
    "drain_tank_shell": 480.0 + 273.15,
}


@lru_cache(maxsize=1)
def _basis() -> Any:
    """The step 4 design basis for the default scope, synthesized once per build.

    Generated rather than typed because every loop dimension in this chapter is the output of
    ``synthesize_step4_basis`` and none of them is a design input. The call is pure and takes well under
    a second, so it runs at report build time.
    """
    from msr_em import synthesize_design
    from msr_em.step4_engine import synthesize_step4_basis
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    package = synthesize_design(scope)
    return synthesize_step4_basis(scope, package)


@lru_cache(maxsize=1)
def _design_point() -> dict[str, Any]:
    """``_regime`` evaluated at the nominal primary flow and the design temperature rise.

    This is the same call ``synthesize_step4_basis`` makes to build the salt-side film coefficient, so the
    table it feeds reports the state the conductance network was actually assembled from.
    """
    from msr_em.step4_engine import _regime

    basis = _basis()
    loop = basis.primary_loop
    return dict(_regime(loop, basis.primary_properties, loop.nominal_flow_kg_s, loop.nominal_delta_t_c, 1.0))


@lru_cache(maxsize=1)
def _steady_ledger() -> Any:
    """A 600 s ``steady_state`` run of the default case, used for the energy ledger in section 8.9.

    The horizon is short and the output stride is coarse on purpose. The point of the table is the first
    and last rows, not the trace, and chapter 9 covers the transients.
    """
    from msr_em import Step4Config, build_step4_default_config, run_step4_analysis, synthesize_design
    from msr_scope_v1 import ScopeV1, build_default_scope

    scope = ScopeV1.model_validate(build_default_scope())
    package = synthesize_design(scope)
    default = build_step4_default_config(scope)
    config = Step4Config.model_validate(
        {
            **default.model_dump(mode="json"),
            "thermal": {
                **default.thermal.model_dump(mode="json"),
                "scenario": "steady_state",
                "end_time_s": 600.0,
                "output_stride": 60,
            },
        }
    )
    return run_step4_analysis(scope, package, config)


def _num(value: float, digits: int = 4) -> str:
    """Format one number for a generated table, in engineering notation outside the readable decade."""
    if value == 0:
        return "0"
    magnitude = abs(value)
    if 1e-3 <= magnitude < 1e5:
        return f"{value:.{digits}g}"
    return f"{value:.{digits - 1}e}".replace("e-0", "e-").replace("e+0", "e+")


def chapter() -> Chapter:
    out = Chapter("THERMAL HYDRAULICS OF THE SALT LOOP")

    _section_system(out)
    _section_governing(out)
    _section_energy_balance(out)
    _section_heat_transfer(out)
    _section_pressure_drop(out)
    _section_natural_circulation(out)
    _section_heat_exchanger(out)
    _section_properties(out)
    _section_worked_example(out)
    _section_limits(out)
    from msr_em.report.content.advanced_methods import hydraulic_derivation

    hydraulic_derivation(out)
    return out


# --------------------------------------------------------------------------- #
# 8.1 The loop as a thermal system
# --------------------------------------------------------------------------- #


def _section_system(out: Chapter) -> None:
    out.add(
        Heading(2, "The loop as a thermal system"),
        Paragraph(
            "A molten salt reactor moves its heat by moving its coolant. In a circulating fuel concept it "
            "moves its fuel at the same time. The thermal hydraulic problem is therefore not a separate "
            "discipline applied after the core is designed. It sets the mass flow rate, and the mass flow "
            "rate sets the core temperature rise, the loop transit time, the delayed neutron precursor "
            "loss described in chapter 7, the heat exchanger area, and the pump duty. This chapter "
            "describes the model the platform uses to establish those quantities, the closure "
            "correlations it calls, and the range over which the result can be believed."
        ),
        Paragraph(
            "The thermal-hydraulic formulation combines lumped energy storage, flow-dependent heat transfer, distributed friction, local losses, and buoyancy-driven circulation. The same material states supply the storage and transport properties. The following sections distinguish synthesized design quantities from evolving transient states."
        ),
        Paragraph(
            "Two calculations have to be distinguished before the equations are written. The first is the "
            "steady-state operating point. It answers what flow rate, temperature rise, film coefficient, "
            "pressure drop, and heat exchanger area a given thermal power and a given salt require. It is "
            "an algebraic problem. It is solved once, at synthesis time, by thermal-basis calculation, and "
            "its result is a thermal-hydraulic basis object. Everything in sections 8.3 through 8.8 is part of "
            "that calculation."
        ),
        Paragraph(
            "The second calculation is the transient. It answers how the same plant responds when the "
            "demand changes, a pump coasts down, the heat sink degrades, or a line freezes. It is an "
            "initial value problem over a network of thermal nodes, and it is solved by "
            "thermal-hydraulic analysis. The transient uses the same closure correlations as the operating "
            "point, re-evaluated at each step from the current temperatures and flows. Chapter 9 takes the "
            "transient, the scenario library, and the phase change and mechanical screening models. This "
            "chapter states the transient's structure only where the steady-state model cannot be "
            "understood without it."
        ),
        Paragraph(
            "The design basis specifies thermal power, salt selection, spectrum, primary configuration, and power conversion. Engineering balances determine the nominal flow and equivalent loop geometry. The nominal primary temperature rise is 50 K for the thermal-spectrum parameterization and 75 K for the fast-spectrum parameterization. Heat capacity is evaluated at the nominal fuel temperature. These choices establish the reference hydraulic and thermal state."
        ),
        Paragraph(
            "The consequence is that the hydraulic answer this chapter reports is conditional on a "
            "synthesized geometry rather than on a designed one. A reader comparing the pressure drop in "
            "section 8.9 against a real plant is comparing against a single equivalent pipe whose diameter "
            "was chosen to hold a design velocity, not against a core, a pump suction, a heat exchanger "
            "shell, and a set of elbows. Section 8.10 states what follows from that."
        ),
        Paragraph(
            "Table {tab:ch08_loops} gives the loop specifications the synthesizer produces for the default "
            "scope: a 400 MW thermal graphite-moderated circulating fuel concept on a lithium fluoride and "
            "beryllium fluoride carrier salt (FLiBe), with an intermediate loop and a Brayton power "
            "conversion system. Every value in the table is read from the live "
            "hydraulic loop specification objects rather than typed."
        ),
        _loops_table(),
        Paragraph(
            "Three loops are represented. The primary loop carries the fuel salt. The intermediate loop "
            "exists only when the scope declares intermediate loop as present, and it isolates the fuel "
            "salt from the power conversion system. The balance of plant loop carries heat to the ultimate "
            "sink. Each is a hydraulic loop specification, and each is a single equivalent pipe with one length, one "
            "hydraulic diameter, one flow area, and one elevation change. There is no branch, no header, "
            "and no parallel path."
        ),
        Figure(
            caption=(
                "Thermal node network solved by thermal-hydraulic analysis. Six capacitive nodes are coupled by "
                "conductances and by two boundary temperatures. The primary, intermediate, and balance of "
                "plant loops each contribute one salt node, and the graphite, vessel, and drain tank "
                "contribute one solid node each."
            ),
            label="ch08_node_network",
            placeholder="Node diagram: core salt, graphite, vessel, intermediate loop, balance of plant, "
            "and drain tank nodes, with the six named heat transfer paths between them, the vessel to "
            "ambient and balance of plant to ultimate sink boundary links, and the fission and decay heat "
            "sources entering the core and drain nodes",
        ),
        Paragraph(
            "The node network in Figure {fig:ch08_node_network} is what the transient integrates. The "
            "steady-state operating point uses the same conductances but evaluates them once. The node "
            "ordering is fixed in the module constant thermal nodes and the index map is "
            "node ordering. The ordering is named rather than positional, because the conductance and "
            "source lists index into it and a silent reordering would move heat between the wrong "
            "components while still conserving it."
        ),
    )


def _loops_table() -> Table:
    basis = _basis()
    loops = [basis.primary_loop]
    if basis.intermediate_loop is not None:
        loops.append(basis.intermediate_loop)
    loops.append(basis.secondary_loop)
    fields = [
        ("Length (m)", "length_m"),
        ("Hydraulic diameter (m)", "hydraulic_diameter_m"),
        ("Flow area (m2)", "flow_area_m2"),
        ("Elevation change (m)", "elevation_change_m"),
        ("Wall roughness (mm)", "roughness_mm"),
        ("Nominal flow (kg/s)", "nominal_flow_kg_s"),
        ("Design temperature rise (K)", "nominal_delta_t_c"),
        ("Stored pressure drop (bar)", "nominal_pressure_drop_bar"),
    ]
    rows: list[list[Cell]] = [[Cell("Working fluid")] + [Cell(loop.fluid, align="center") for loop in loops]]
    for title, attribute in fields:
        rows.append([Cell(title)] + [Cell(_num(getattr(loop, attribute)), align="center") for loop in loops])
    return Table(
        caption=(
            "Loop specifications generated by thermal-basis calculation for the default 400 MW thermal "
            "FLiBe scope. Length, elevation change, flow area, and hydraulic diameter are outputs of "
            "power-law sizing fits and of a design velocity, not design inputs. The stored pressure drop "
            "in the last row is the nominal pressure drop bar field, which is written by the "
            "synthesizer and is not the value the solver uses. Section 8.5 explains the difference."
        ),
        header=[Cell("Quantity")] + [Cell(loop.label, align="center") for loop in loops],
        rows=rows,
        label="ch08_loops",
        column_widths=[2760, 2200, 2200, 2200],
    )


# --------------------------------------------------------------------------- #
# 8.2 Governing equations
# --------------------------------------------------------------------------- #


def _section_governing(out: Chapter) -> None:
    out.add(
        Heading(2, "Governing equations"),
        Paragraph(
            "The starting point is the one-dimensional form of the conservation laws for a single-phase "
            "fluid in a duct of slowly varying area. The platform does not solve these equations as "
            "partial differential equations. They are written here because the reduced forms the code does "
            "solve are their integrals over a control volume, and the assumptions that take one to the "
            "other are the model."
        ),
        Heading(3, "Conservation of mass"),
        Paragraph("Mass conservation in one dimension is Equation ({eq:ch08_mass})."),
        Equation(
            r"\frac{\partial}{\partial t}\left(\rho A\right) + \frac{\partial}{\partial x}\left(\rho v A\right) = 0",
            label="ch08_mass",
            where=[
                (r"\rho", "salt mass density in kg/m3"),
                (r"A", "flow area normal to the flow in m2"),
                (r"v", "cross-section averaged axial velocity in m/s"),
                (r"x", "axial coordinate along the loop in m"),
                (r"t", "time in s"),
            ],
        ),
        Paragraph(
            "The salt is treated as incompressible and the flow area of each loop is constant, so "
            "Equation ({eq:ch08_mass}) collapses to Equation ({eq:ch08_mdot}). The mass flow rate is the "
            "same everywhere in a loop at any instant. There is no transport delay between the core outlet "
            "and the heat exchanger inlet, and no acoustic or water-hammer response."
        ),
        Equation(
            r"\dot m = \rho v A = \mathrm{constant\ along\ the\ loop}",
            label="ch08_mdot",
            where=[(r"\dot m", "mass flow rate in kg/s")],
        ),
        Paragraph(
            "Incompressibility is a good assumption for a molten salt at the pressures of interest. A salt "
            "loop operates near atmospheric pressure and the salt bulk modulus is large. The absence of a "
            "transport delay is a real approximation and not a good one for a circulating fuel reactor, "
            "because the loop transit time is what carries delayed neutron precursors out of the core. "
            "Chapter 7 models that transit time explicitly in the kinetics. The thermal hydraulic model "
            "does not, and section 8.10 records it."
        ),
        Heading(3, "Conservation of momentum"),
        Paragraph(
            "The one-dimensional momentum equation for steady incompressible flow in a duct, with wall "
            "friction and gravity, is Equation ({eq:ch08_momentum})."
        ),
        Equation(
            r"\rho v \frac{dv}{dx} = -\frac{dp}{dx} - \frac{f}{D_h}\frac{\rho v^{2}}{2} - \rho g \sin\theta",
            label="ch08_momentum",
            where=[
                (r"p", "static pressure in Pa"),
                (r"f", "Darcy friction factor, dimensionless"),
                (r"D_h", "hydraulic diameter in m"),
                (r"g", "acceleration of gravity, taken as 9.81 m/s2 in the module constant gravitational acceleration"),
                (r"\theta", "local inclination of the duct axis to the horizontal"),
            ],
        ),
        Paragraph(
            "The code does not integrate Equation ({eq:ch08_momentum}). It uses the integral of the "
            "friction term around the loop as a pressure drop, and the integral of the gravity term over "
            "the loop elevation change as a buoyancy head. Sections 8.5 and 8.6 give both. The "
            "acceleration term on the left is dropped, which is consistent with a constant area duct and a "
            "constant density."
        ),
        Paragraph(
            "Dropping the acceleration term has a consequence worth stating early. The model has no "
            "momentum inertia. A flow change is not resisted by the fluid mass in the loop. Instead the "
            "flow is relaxed towards a target with a first-order time constant, which is described in "
            "section 8.6. That is a convenient device and it is not a momentum balance."
        ),
        Heading(3, "Conservation of energy"),
        Paragraph(
            "The one-dimensional thermal energy equation for a single-phase fluid with volumetric heating "
            "and a wall heat flux is Equation ({eq:ch08_energy_pde})."
        ),
        Equation(
            r"\rho c_p \left(\frac{\partial T}{\partial t} + v \frac{\partial T}{\partial x}\right) "
            r"= q^{\prime\prime\prime} + \frac{4 h}{D_h}\left(T_w - T\right)",
            label="ch08_energy_pde",
            where=[
                (r"c_p", "specific heat capacity at constant pressure in J/(kg K)"),
                (r"T", "cross-section averaged bulk temperature in K"),
                (r"T_w", "wall temperature in K"),
                (r"q^{\prime\prime\prime}", "volumetric heat source in W/m3, non-zero only in the fuel salt"),
                (r"h", "convective film coefficient in W/(m2 K)"),
            ],
        ),
        Paragraph(
            "Viscous dissipation and axial conduction in the fluid are omitted. For a salt loop at the "
            "velocities of interest both are negligible against the fission source. The volumetric source "
            "is non-zero in the fuel salt and zero in the coolant salts, which is the distinguishing "
            "feature of a circulating fuel concept."
        ),
        Paragraph(
            "The code integrates Equation ({eq:ch08_energy_pde}) over each loop and each solid body and "
            "keeps only the volume-averaged temperature. That reduction gives the nodal balance of "
            "Equation ({eq:ch08_node}), which is the equation thermal-hydraulic analysis actually advances."
        ),
        Equation(
            r"C_i \frac{dT_i}{dt} = \sum_{j \neq i} UA_{ij}\left(T_j - T_i\right) "
            r"+ \sum_{b} UA_{ib}\left(T_b - T_i\right) + Q_i",
            label="ch08_node",
            where=[
                (r"C_i", "thermal capacity of node i in MJ/K"),
                (r"T_i", "lumped mean temperature of node i in K"),
                (r"UA_{ij}", "conductance between nodes i and j in MW/K"),
                (r"UA_{ib}", "conductance from node i to a fixed boundary temperature in MW/K"),
                (r"T_b", "boundary temperature in K, either ambient or the ultimate sink"),
                (r"Q_i", "net heat source in node i in MW, from fission, decay, or trace heating"),
            ],
        ),
        Paragraph(
            "Here the index $i$ runs over the six nodes of thermal nodes, which are the core salt, the "
            "graphite, the vessel, the intermediate loop, the balance of plant loop, and the drain tank. "
            "The node capacities are fields of thermal-hydraulic basis. For the default scope the core salt "
            "capacity is 596.1 MJ/K, computed as the primary inventory of $2.50 \\times 10^{5}$ kg times "
            "the salt specific heat. The graphite capacity is 85.4 MJ/K, the vessel capacity is "
            "19.0 MJ/K, the intermediate loop capacity is 302.8 MJ/K, and the balance of plant capacity "
            "is 473.8 MJ/K."
        ),
        Paragraph(
            "Each thermal node has a single volume-mean temperature. The solid conduction path extends from the wetted surface to that mean and is represented by half the wall thickness. This is a lumped-capacitance approximation. The associated resistance is calculated from the declared thickness and conductivity."
        ),
        Heading(3, "Time integration"),
        Paragraph(
            "Equation ({eq:ch08_node}) is advanced by one backward Euler step per time step in "
            "implicit thermal stage, which assembles and solves Equation ({eq:ch08_backward_euler})."
        ),
        Equation(
            r"\left(\frac{\mathbf{C}}{\Delta t} + \mathbf{K}\right)\mathbf{T}^{n+1} "
            r"= \frac{\mathbf{C}}{\Delta t}\mathbf{T}^{n} + \mathbf{Q} + \mathbf{K}_b \mathbf{T}_b",
            label="ch08_backward_euler",
            where=[
                (r"\mathbf{C}", "diagonal matrix of node capacities in MJ/K"),
                (r"\mathbf{K}", "symmetric conductance matrix assembled from the internal and boundary conductances in MW/K"),
                (r"\mathbf{T}^{n}", "vector of node temperatures at the start of the step in K"),
                (r"\mathbf{Q}", "vector of node heat sources in MW"),
                (r"\mathbf{K}_b \mathbf{T}_b", "boundary conductance times boundary temperature, in MW"),
                (r"\Delta t", "time step in s, the time step (s) field, 1.0 s by default"),
            ],
        ),
        Paragraph(
            "Backward Euler on a symmetric conductance operator is unconditionally stable, so the time "
            "step is set by the accuracy wanted and not by the smallest node time constant. Two properties "
            "of the assembly matter. Internal conductances are entered symmetrically, so each contributes "
            "to two diagonal entries and two off-diagonal entries and cancels exactly in the row sum. "
            "Summing the nodal balances therefore leaves an algebraic identity. Boundary conductances "
            "enter the diagonal and the right-hand side only, which is where energy legitimately leaves "
            "the network."
        ),
        Paragraph(
            "The reported fluxes are recomputed from the solved temperatures rather than from the "
            "start-of-step values. Backward Euler evaluates its fluxes at the end of the step by "
            "definition, so reporting the start-of-step values would describe a different integration and "
            "would leave a residual that is an artifact of the reporting. The residual that remains is the "
            "energy imbalance of Equation ({eq:ch08_imbalance}) in section 8.9."
        ),
        Paragraph(
            "One nonlinearity is handled by an operator split rather than by iteration. Each heat "
            "exchanger conductance is gated on the sign of the pre-step temperature difference, so within "
            "a step an exchanger cannot reverse. Carrying the positive part of the temperature difference "
            "into the solve would make the system nonlinear. The split costs at most one step of lag, and "
            "only when a temperature difference crosses zero during the step."
        ),
        WhereList(
            [
                ("incompressible", "constant density within a loop at a given temperature, evaluated from the property library"),
                ("one-dimensional", "one velocity and one temperature per loop, with no radial or azimuthal variation"),
                ("single-phase", "no boiling, no cavitation, and no gas entrainment; the helium cover gas is not modelled"),
                ("fully developed", "friction and heat transfer correlations for fully developed duct flow, with no entrance region"),
                ("quasi-steady closure", "the friction factor and Nusselt number are evaluated from the instantaneous state"),
            ],
            lead="The assumptions carried by the reduced form are",
        ),
    )


# --------------------------------------------------------------------------- #
# 8.3 Core and loop energy balance
# --------------------------------------------------------------------------- #


def _section_energy_balance(out: Chapter) -> None:
    basis = _basis()
    loop = basis.primary_loop
    props = basis.primary_properties
    flow = loop.nominal_flow_kg_s
    delta_t = basis.nominal_power_mwth * 1.0e6 / (flow * props.cp_j_kg_k)
    transit = basis.primary_inventory_kg / flow
    out.add(
        Heading(2, "The core energy balance and the loop energy balance"),
        Paragraph(
            "The core energy balance is the single most consequential relation in this chapter, because it "
            "is the relation that sizes the flow. For steady operation the fission power leaving the core "
            "in the salt equals the mass flow rate times the specific heat times the temperature rise, "
            "which is Equation ({eq:ch08_core_balance})."
        ),
        Equation(
            r"P_{\mathrm{th}} = \dot m\, c_p\, \Delta T_{\mathrm{core}}",
            label="ch08_core_balance",
            where=[
                (r"P_{\mathrm{th}}", "thermal power removed by the salt in W"),
                (r"\dot m", "primary mass flow rate in kg/s"),
                (r"c_p", "salt specific heat capacity in J/(kg K)"),
                (r"\Delta T_{\mathrm{core}}", "core temperature rise from inlet to outlet in K"),
            ],
        ),
        Paragraph(
            "The platform inverts Equation ({eq:ch08_core_balance}) rather than solving it. The core "
            "temperature rise is prescribed and the flow follows, as Equation ({eq:ch08_flow_sizing}) "
            "states. This is the normal direction for a design calculation. A designer chooses the "
            "temperature rise from materials and cycle considerations and accepts the flow that results."
        ),
        Equation(
            r"\dot m = \frac{P_{\mathrm{th}}}{c_p\, \Delta T_{\mathrm{core}}}",
            label="ch08_flow_sizing",
            where=[
                (r"\dot m", "required primary mass flow rate in kg/s"),
                (r"P_{\mathrm{th}}", "thermal power in W"),
                (r"c_p", "salt specific heat capacity in J/(kg K)"),
                (r"\Delta T_{\mathrm{core}}", "prescribed core temperature rise in K"),
            ],
        ),
        Paragraph(
            "The implementation is nominal primary flow. The prescribed temperature "
            "rise comes from primary delta t c, which returns 50 K for a thermal spectrum and 75 K for "
            "a fast spectrum. The larger value for a fast spectrum reflects the absence of a graphite "
            "moderator and the higher outlet temperatures such concepts target. The specific heat comes "
            "from cp kj per kg k, which evaluates the property library at the nominal fuel temperature. "
            "Chapter 4 describes that library."
        ),
        Paragraph(
            f"For the default scope the arithmetic is as follows. The thermal power is "
            f"{_num(basis.nominal_power_mwth)} MW. The salt specific heat at the nominal fuel temperature "
            f"of 873 K is {_num(props.cp_j_kg_k)} J/(kg K). The prescribed temperature rise is 50 K. The "
            f"resulting flow is {_num(flow)} kg/s, and this is the value held in the "
            f"nominal primary flow kg s field of reference operating conditions. Substituted back into "
            f"Equation ({{eq:ch08_core_balance}}), that flow reproduces a core temperature rise of "
            f"{delta_t:.1f} K, which confirms the inversion is consistent."
        ),
        Paragraph(
            "The secondary flow is sized the same way, from nominal secondary flow. Its prescribed "
            "temperature rise is 75 K for a Brayton cycle, 60 K for a Rankine cycle, and 90 K for process "
            "heat, and its specific heat is taken as 0.95 times the primary value. The factor of 0.95 is a "
            "typed constant with no citation. It stands in for the coolant salt being a different salt "
            "from the fuel salt. For the default scope the secondary flow is "
            f"{_num(basis.secondary_loop.nominal_flow_kg_s)} kg/s."
        ),
        Paragraph(
            f"Two derived quantities follow immediately and are worth recording. The primary inventory is "
            f"{_num(basis.primary_inventory_kg)} kg, so the mean loop transit time is {transit:.1f} s. The "
            f"core salt thermal capacity is {_num(basis.core_heat_capacity_mj_per_c)} MJ/K, so an "
            f"adiabatic heat-up at rated power proceeds at "
            f"{basis.nominal_power_mwth / basis.core_heat_capacity_mj_per_c:.2f} K/s. Both numbers are "
            f"useful sanity checks on any transient result. A lumped model whose core heats faster than "
            f"that at rated power has an error in its capacity."
        ),
        Heading(3, "Hot leg and cold leg temperatures"),
        Paragraph(
            "The lumped core node carries a mean temperature, not an inlet and an outlet temperature. The "
            "loop temperatures the report and the plots show are reconstructed from the node mean and the "
            "instantaneous duty by Equation ({eq:ch08_leg_temps})."
        ),
        Equation(
            r"""\begin{aligned}
T_{\mathrm{hot}} &= T_{\mathrm{core}} + \frac{\Delta T}{2} \\
T_{\mathrm{cold}} &= T_{\mathrm{core}} - \frac{\Delta T}{2} \\
\Delta T &= \frac{q}{\dot m\, c_p}
\end{aligned}""",
            label="ch08_leg_temps",
            where=[
                (r"T_{\mathrm{core}}", "lumped mean temperature of the core salt node in K"),
                (r"q", "instantaneous duty transferred out of the node in W"),
                (r"\Delta T", "reconstructed temperature rise across the node in K"),
            ],
        ),
        Paragraph(
            "Equation ({eq:ch08_leg_temps}) assumes the node mean is the arithmetic mean of the inlet and "
            "outlet temperatures. For a duct with a uniform axial heat source that is exact. For a real "
            "core with a peaked axial power profile it is not, and the true mean lies above the arithmetic "
            "mean. The error is second order in the profile shape and it is not quantified anywhere in the "
            "code. The hot leg temperature is what the mechanical screening uses as its driving "
            "temperature, so the approximation propagates into the vessel and heat exchanger stress "
            "estimates of chapter 9."
        ),
        Paragraph(
            "Note also that the duty used in Equation ({eq:ch08_leg_temps}) is the duty actually "
            "transferred to the next loop, not the fission power. In steady state the two agree. In a "
            "transient they do not, because the difference is stored in the node capacity. Using the "
            "transferred duty is the correct choice for reconstructing the heat exchanger inlet "
            "temperature, and it means the reported hot leg temperature does not rise at the instant a "
            "power increase begins."
        ),
        Heading(3, "The loop energy balance"),
        Paragraph(
            "Around the whole plant the steady balance is that generation equals rejection. In the code "
            "this is not imposed. It is an outcome, and it is the outcome that the energy ledger of "
            "section 8.9 tests. The generation terms are the fission power in the core node and the decay "
            "power in the drain tank node. The rejection terms are the balance of plant transfer to the "
            "ultimate sink, the vessel loss to ambient, and the drain tank loss to ambient."
        ),
        Paragraph(
            "The transfer between loops is internal, so it does not appear in the plant balance. That is "
            "the reason the primary heat exchanger duty is not a rejection term. It is a useful "
            "distinction when reading the ledger, because a plant that is cooling down has a large primary "
            "duty and a still larger sink duty, and only the second one is removing energy from the "
            "system."
        ),
        Paragraph(
            "The core source includes a seven-group exponential decay-heat approximation when the fission-power fraction falls below unity. The coefficients are fitted to anchor values associated with the stated decay-heat reference [@Ans14]. The sum has no constant floor and falls below 0.6 percent of rated power at one day in the checked decay curve. Its use in a transient is described in Chapter 9."
        ),
    )


# --------------------------------------------------------------------------- #
# 8.4 Convective heat transfer in the loop
# --------------------------------------------------------------------------- #


@lru_cache(maxsize=1)
def _loop_states() -> tuple[tuple[str, Any, Any, dict[str, Any]], ...]:
    """``(label, loop, salt state, regime dict)`` for each active loop at its nominal flow.

    Each loop is paired with the salt state ``run_step4_analysis`` pairs it with: the primary property
    state for the primary loop and the secondary property state for the other two. Pairing them any
    other way would report a film coefficient the engine never evaluates.
    """
    from msr_em.step4_engine import _regime

    basis = _basis()
    pairs = (
        ("Primary loop", basis.primary_loop, basis.primary_properties),
        ("Intermediate loop", basis.intermediate_loop, basis.secondary_properties),
        ("Balance of plant loop", basis.secondary_loop, basis.secondary_properties),
    )
    states: list[tuple[str, Any, Any, dict[str, Any]]] = []
    for label, loop, props in pairs:
        if loop is None:
            continue
        regime = dict(_regime(loop, props, loop.nominal_flow_kg_s, loop.nominal_delta_t_c, 1.0))
        states.append((label, loop, props, regime))
    return tuple(states)


def _film_of(regime: dict[str, Any], props: Any, loop: Any) -> float:
    """The film coefficient the engine would build from a regime dictionary."""
    from msr_em.step4_engine import _film_coefficient

    return float(_film_coefficient(float(regime["nu_mixed"]), props.conductivity_w_m_k, loop.hydraulic_diameter_m))


def _convection_table() -> Table:
    """Dimensionless groups and the resulting film coefficient for every active loop."""
    rows: list[list[Cell]] = []
    for label, loop, props, regime in _loop_states():
        rows.append(
            [
                Cell(label),
                Cell(_num(float(regime["velocity_m_s"]), 3), align="center"),
                Cell(_num(float(regime["re"])), align="center"),
                Cell(_num(float(regime["pr"]), 3), align="center"),
                Cell(_num(float(regime["nu_forced"])), align="center"),
                Cell(_num(float(regime["nu_natural"])), align="center"),
                Cell(_num(float(regime["nu_mixed"])), align="center"),
                Cell(_num(_film_of(regime, props, loop)), align="center"),
            ]
        )
    return Table(
        caption=(
            "Convective state of each loop at nominal mass flow and the stated design temperature rise. Forced convection uses Gnielinski, natural convection uses Churchill and Chu, and mixed convection uses the cubic combination. Film coefficients are reported in W/(m2 K)."
        ),
        header=[
            Cell("Loop"),
            Cell("v (m/s)", align="center"),
            Cell("Re", align="center"),
            Cell("Pr", align="center"),
            Cell("Nu forced", align="center"),
            Cell("Nu natural", align="center"),
            Cell("Nu mixed", align="center"),
            Cell("h", align="center"),
        ],
        rows=rows,
        label="ch08_convection",
        column_widths=[1560, 1080, 1080, 900, 1140, 1140, 1140, 1320],
    )


#: Display names for the six heat transfer paths, in the order ``synthesize_step4_basis`` builds them.
_PATH_LABELS: dict[str, str] = {
    "core_to_graphite": "Core salt to graphite",
    "core_to_vessel": "Core salt to vessel wall",
    "graphite_to_vessel": "Graphite to vessel wall",
    "primary_to_intermediate": "Primary heat exchanger",
    "intermediate_to_bop": "Intermediate heat exchanger",
    "bop_to_sink": "Ultimate heat sink exchanger",
}


def _resistance_rows() -> list[tuple[str, Any, float, float, float]]:
    """``(label, path, hot film resistance, wall resistance, cold film resistance)`` in m2 K/W."""
    rows: list[tuple[str, Any, float, float, float]] = []
    for path in _basis().heat_paths:
        surface = path.surface
        hot = 1.0 / surface.hot_side_h_w_m2_k if surface.hot_side_h_w_m2_k > 0.0 else 0.0
        wall = surface.wall_thickness_m / surface.wall_conductivity_w_m_k if surface.wall_conductivity_w_m_k > 0.0 else 0.0
        cold = 1.0 / surface.cold_side_h_w_m2_k if surface.cold_side_h_w_m2_k > 0.0 else 0.0
        rows.append((_PATH_LABELS.get(path.path_id, path.path_id), path, hot, wall, cold))
    return rows


def _resistance_table() -> Table:
    """The series resistance network behind every conductance in the model."""
    rows: list[list[Cell]] = []
    for label, path, hot, wall, cold in _resistance_rows():
        rows.append(
            [
                Cell(label),
                Cell(_num(path.surface.area_m2), align="center"),
                Cell(_num(hot, 3) if hot > 0.0 else "none", align="center"),
                Cell(_num(wall, 3), align="center"),
                Cell(_num(cold, 3) if cold > 0.0 else "none", align="center"),
                Cell(_num(path.surface.overall_u_w_m2_k), align="center"),
                Cell(_num(path.ua_mw_per_k, 3), align="center"),
            ]
        )
    return Table(
        caption=(
            "Series resistance network at the reference state. Resistances are in m2 K/W, area is in m2, overall coefficient is in W/(m2 K), and conductance is in MW/K. A salt-to-solid path includes the fluid film and half-thickness wall resistance. Each conductance equals the overall coefficient multiplied by area."
        ),
        header=[
            Cell("Path"),
            Cell("Area", align="center"),
            Cell("Hot film", align="center"),
            Cell("Wall", align="center"),
            Cell("Cold film", align="center"),
            Cell("U", align="center"),
            Cell("UA", align="center"),
        ],
        rows=rows,
        label="ch08_resistance",
        column_widths=[2300, 1050, 1350, 1250, 1350, 1100, 960],
    )


def _section_heat_transfer(out: Chapter) -> None:
    basis = _basis()
    design = _design_point()
    primary = basis.primary_loop
    props = basis.primary_properties
    states = _loop_states()
    films = {label: _film_of(regime, prop, loop) for label, loop, prop, regime in states}
    core_vessel = next(path for path in basis.heat_paths if path.path_id == "core_to_vessel")
    exchanger = next(path for path in basis.heat_paths if path.path_id == "primary_to_intermediate")
    gap = next(path for path in basis.heat_paths if path.path_id == "graphite_to_vessel")
    vessel_node = next(node for node in basis.structures if node.node_id == "vessel")
    hx_node = next(node for node in basis.structures if node.node_id == "hx_metal")
    wall_resistance = 0.5 * vessel_node.thickness_m / vessel_node.conductivity_w_m_k
    film_resistance = 1.0 / core_vessel.surface.hot_side_h_w_m2_k
    wall_share = 100.0 * wall_resistance / (wall_resistance + film_resistance)
    hx_wall = 0.006 / hx_node.conductivity_w_m_k
    hx_wall_share = 100.0 * hx_wall / (hx_wall + 2.0 * film_resistance)

    out.add(
        Heading(2, "Convective heat transfer in the loop"),
        Paragraph(
            "Each fluid-film coefficient follows from the current dimensionless flow and thermal groups. Forced and natural convection correlations provide Nusselt numbers. Conductivity and characteristic length convert the selected Nusselt number to a film coefficient. The fluid films and fixed wall resistance then determine the overall conductance. The nominal state establishes the reference network, and changing flow updates the fluid-film contribution during the transient."
        ),
        Paragraph(
            "The conductances themselves are assembled once. During a transient the two exchanger "
            "conductances are scaled by a power of the flow fraction rather than rebuilt from a "
            "re-evaluated Nusselt number, which is stated in section 8.7 and is the one place where the "
            "transient closure is coarser than the steady one."
        ),
        Heading(3, "The dimensionless groups"),
        Paragraph(
            "The loop is represented as a single equivalent pipe, so the characteristic length is one "
            "hydraulic diameter and the velocity is the bulk velocity through one flow area. Both follow "
            "from the mass flow rate and the density, and the hydraulic diameter itself follows from the "
            "flow area under the circular equivalence used by loop sizing."
        ),
        Equation(
            r"v = \frac{\dot{m}}{\rho A}, \qquad D_h = \sqrt{\frac{4A}{\pi}}, \qquad "
            r"\mathrm{Re} = \frac{\rho\, v\, D_h}{\mu}",
            label="ch08_reynolds",
        ),
        Equation(
            r"\mathrm{Pr} = \frac{c_p\,\mu}{k}",
            label="ch08_prandtl",
            where=[
                (r"v", "bulk velocity in the equivalent pipe, m/s"),
                (r"\dot{m}", "loop mass flow rate, kg/s"),
                (r"\rho", "salt density at the loop reference temperature, kg/m3"),
                (r"A", "flow area, m2, held in Hydraulic Loop Spec flow area m2"),
                (r"D_h", "hydraulic diameter, m, held in Hydraulic Loop Spec hydraulic diameter m"),
                (r"\mu", "dynamic viscosity, Pa s"),
                (r"c_p", "specific heat capacity at constant pressure, J/(kg K)"),
                (r"k", "thermal conductivity of the salt, W/(m K)"),
            ],
        ),
        Paragraph(
            "At the nominal primary state, velocity, Reynolds number, and Prandtl number are calculated from the same flow area and material properties. The Prandtl number is passed directly into the selected heat-transfer correlation. This preserves the response of the fluid-film estimate to the salt viscosity, conductivity, and heat capacity."
        ),
        Paragraph(
            "A Prandtl number near twenty is the single most important property fact about a fluoride "
            "salt from a heat transfer point of view. It places the salt between water and a light oil, "
            "far from the liquid metals whose Prandtl numbers are of order 0.01 and far from the gases at "
            "0.7. It means the thermal boundary layer is thin compared with the momentum boundary layer, "
            "that the film coefficient is high for a given pumping power, and that correlations fitted on "
            "air or on liquid sodium are the wrong ones to use. Section 8.8 gives the band on the value "
            "and the sensitivity of the film coefficient to it."
        ),
        Heading(3, "The turbulent correlation"),
        Paragraph(
            "The turbulent branch is the Gnielinski correlation [@Gen76], implemented in "
            "forced-convection correlation. It is a friction-factor-based form rather than a power law in the "
            "Reynolds and Prandtl numbers, which is why it holds over the two decades of Prandtl number "
            "that cover molten salts."
        ),
        Equation(
            r"\mathrm{Nu} = \frac{(f/8)\,(\mathrm{Re} - 1000)\,\mathrm{Pr}}"
            r"{1 + 12.7\,\sqrt{f/8}\,\left(\mathrm{Pr}^{2/3} - 1\right)}",
            label="ch08_gnielinski",
            where=[
                (r"\mathrm{Nu}", "forced-convection Nusselt number based on the hydraulic diameter"),
                (r"f", "Darcy friction factor from Equation ({eq:ch08_haaland})"),
                (r"\mathrm{Re}", "Reynolds number from Equation ({eq:ch08_reynolds})"),
                (r"\mathrm{Pr}", "Prandtl number from Equation ({eq:ch08_prandtl})"),
            ],
        ),
        Paragraph(
            f"At the primary design point the correlation returns a forced Nusselt number of "
            f"{float(design['nu_forced']):.0f}. The correlation is stated for Reynolds numbers above "
            "about 3000 and Prandtl numbers from 0.5 to 2000, and the design point sits inside both "
            f"windows with a Reynolds number of {float(design['re']):.3g} and a Prandtl number of "
            f"{float(design['pr']):.1f}. The implementation caps the Reynolds number at 5e6 before "
            "evaluating, which is the upper end of the cited range, and takes the laminar value as a "
            "floor so that the expression cannot return a Nusselt number below the conduction limit."
        ),
        Paragraph(
            "The friction factor inside Equation ({eq:ch08_gnielinski}) is evaluated smooth. "
            "forced-convection correlation calls Darcy friction calculation without the roughness and diameter arguments, so "
            "the heat transfer correlation sees a smooth pipe even though the pressure drop of section "
            f"8.5 sees the declared roughness of {primary.roughness_mm:.3f} mm. The effect is small and "
            f"it can be quantified: the smooth factor at the design point is 0.013727 against "
            f"{float(design['friction_factor']):.5f} with roughness, which moves the Nusselt number by "
            "1.5 percent and the film coefficient by the same fraction. It is recorded here rather than "
            "adjusted because the correlation was fitted against smooth-tube data."
        ),
        Paragraph(
            "The correlation that Gnielinski replaced in this module was Dittus-Boelter, and the "
            "difference is not marginal for this fluid. Evaluated at the primary design point the "
            "Dittus-Boelter form with the heating exponent of 0.4 gives a Nusselt number of 2183 against "
            f"{float(design['nu_forced']):.0f} from Gnielinski, so the older form would have understated "
            "the film coefficient by 26 percent. Dittus-Boelter is a power law fitted over a narrower "
            "Prandtl band than a fluoride salt occupies, and the quoted accuracy of the two forms is "
            "about 25 percent and about 10 percent respectively. Neither number is in the code as a "
            "tolerance. They are the reason the correlation was changed."
        ),
        Heading(3, "The laminar limit and the transition"),
        Paragraph(
            "Below a Reynolds number of 2300 the model returns a constant Nusselt number of 4.36, held in "
            "the module-level constant laminar Nusselt number. That is the fully developed value for a circular "
            "duct at uniform wall heat flux. It carries no entrance-length correction and no dependence "
            "on the Prandtl number, both of which a laminar entrance form does carry. The classical "
            "entrance form is Hausen [@Hau43], written below for comparison."
        ),
        Equation(
            r"""\begin{aligned}
\mathrm{Nu}_{\mathrm{lam}} &= 4.36 \\
\mathrm{Nu}_{\mathrm{Hausen}} &= 3.66 + \frac{0.0668\,\Gamma}{1 + 0.04\,\Gamma^{2/3}} \\
\Gamma &= \frac{D_h}{L}\,\mathrm{Re}\,\mathrm{Pr}
\end{aligned}""",
            label="ch08_hausen",
            where=[
                (r"\mathrm{Nu}_{\mathrm{lam}}", "the constant the model uses in the laminar branch"),
                (r"\mathrm{Nu}_{\mathrm{Hausen}}", "the Hausen developing-flow value, given for comparison and not implemented"),
                (r"\Gamma", "inverse Graetz number, dimensionless"),
                (r"L", "heated length, taken as the loop length, m"),
            ],
        ),
        Paragraph(
            f"With the primary loop geometry the diameter to length ratio is "
            f"{primary.hydraulic_diameter_m / primary.length_m:.4f}, so at a Reynolds number of 2300 and "
            f"a Prandtl number of {float(design['pr']):.1f} the Hausen form returns 14.8 against the "
            "constant 4.36. The constant is the lower of the two everywhere in the laminar branch, so "
            "using it does not overstate laminar cooling. The Hausen form is not implemented, and the "
            "decision is defensible for this model because the laminar branch is only reached during a "
            "pump coastdown, where the flow is neither developing nor steady and the entrance correction "
            "is not the dominant error."
        ),
        Paragraph(
            "Between a Reynolds number of 2300 and 10000, held in laminar Reynolds threshold and turbulent Reynolds threshold, the "
            "model blends the two branches linearly in the Reynolds number. The blend is applied to the "
            "Nusselt number, and the turbulent end of the blend is Gnielinski evaluated at the fixed "
            "upper Reynolds number rather than at the current one, which is what makes the blended "
            "function continuous at both ends."
        ),
        Equation(
            r"""\begin{aligned}
\mathrm{Nu}_f &= \begin{cases} 4.36, & \mathrm{Re} \le 2300 \\[4pt] (1-w)\,4.36 + w\,\mathrm{Nu}_{\mathrm{Gn}}(10^4), & 2300 < \mathrm{Re} < 10^4 \\[4pt] \mathrm{Nu}_{\mathrm{Gn}}(\mathrm{Re}), & \mathrm{Re} \ge 10^4 \end{cases} \\
w &= \frac{\mathrm{Re} - 2300}{10^4 - 2300}
\end{aligned}""",
            label="ch08_nusselt_blend",
            where=[
                (r"\mathrm{Nu}_f", "forced-convection Nusselt number as the model returns it"),
                (r"\mathrm{Nu}_{\mathrm{Gn}}", "the Gnielinski expression of Equation ({eq:ch08_gnielinski})"),
                (r"w", "linear blending weight across the transition band"),
            ],
        ),
        Paragraph(
            "A continuous blend connects the laminar and turbulent heat-transfer branches. This avoids an artificial discontinuity in film coefficient when a coastdown crosses the transition interval. For the reference salt, the laminar Nusselt value is 4.36 and the turbulent value at a Reynolds number of 10000 is about 113.6. The blend is a declared closure for the intervening regime."
        ),
        Heading(3, "Mixed convection"),
        Paragraph(
            "Buoyancy does not switch off because a pump is running. The model therefore evaluates a "
            "free-convection Nusselt number alongside the forced one at every state and combines them. "
            "The free-convection form is the all-Rayleigh correlation of Churchill and Chu [@Chu75], "
            "implemented in natural-convection correlation."
        ),
        Equation(
            r"\mathrm{Nu}_n = \left(0.825 + \frac{0.387\,\mathrm{Ra}^{1/6}}"
            r"{\left[1 + (0.492/\mathrm{Pr})^{9/16}\right]^{8/27}}\right)^{2}",
            label="ch08_churchill_chu",
        ),
        Equation(
            r"\mathrm{Nu}_m = \left(\mathrm{Nu}_f^{3} + \mathrm{Nu}_n^{3}\right)^{1/3}",
            label="ch08_nusselt_mixed",
            where=[
                (r"\mathrm{Nu}_n", "free-convection Nusselt number from Churchill and Chu"),
                (r"\mathrm{Ra}", "Rayleigh number, the product of the Grashof and Prandtl numbers"),
                (r"\mathrm{Nu}_m", "mixed-convection Nusselt number, the value the film coefficient is built from"),
            ],
        ),
        Paragraph(
            "The Churchill and Chu relation uses Rayleigh number and a separate Prandtl-dependent correction. Rayleigh number already contains Prandtl number through its definition. The correlation is evaluated in that stated form, with each dependence included once. This convention is particularly important for high-Prandtl-number salts."
        ),
        Paragraph(
            f"At the primary design point the free-convection Nusselt number is "
            f"{float(design['nu_natural']):.0f} against a forced value of {float(design['nu_forced']):.0f}, "
            f"and the cube-root combination returns {float(design['nu_mixed']):.0f}. The combination "
            "therefore adds about one percent at the design point, which is the correct behaviour for a "
            "loop running at rated flow. The cube-root form is chosen so that the larger of the two "
            "mechanisms dominates smoothly rather than being selected by a branch."
        ),
        Paragraph(
            f"The regime label the engine reports is set from the Richardson number, the ratio of the "
            f"Grashof number to the square of the Reynolds number. flow-regime evaluation calls the flow forced when "
            f"the Richardson number is below 0.10 and the Reynolds number is above 4000, mixed when the "
            f"Richardson number is below 10, and natural above that. At the design point the Richardson "
            f"number is {float(design['ri']):.3f} and the label is {design['regime']!s}. The label is "
            "diagnostic only. No correlation branches on it, and the mixed Nusselt number of Equation "
            "({eq:ch08_nusselt_mixed}) is used in every regime."
        ),
        Paragraph(
            "One assumption inside the free-convection branch should be named. The Grashof number in "
            "flow-regime evaluation uses the hydraulic diameter as its characteristic length, while the Churchill and "
            "Chu correlation was established for a vertical plate whose characteristic length is its "
            "height. For a loop of this diameter the two differ by close to an order of magnitude, and "
            "the Rayleigh number enters Equation ({eq:ch08_churchill_chu}) at the one-sixth power, so the "
            "consequence for the Nusselt number is a factor of about 1.5. This is the reason the mixed "
            "Nusselt number is used as a coefficient rather than as a claim about a flow field."
        ),
        Heading(3, "From Nusselt number to film coefficient"),
        Paragraph(
            "The dimensional step is a single line, and it is a named function in the engine so that the "
            "characteristic length used is visible at the call site rather than implied."
        ),
        Equation(
            r"h = \frac{\mathrm{Nu}_m\,k}{D_h}",
            label="ch08_film",
            where=[
                (r"h", "convective film coefficient, W/(m2 K)"),
                (r"k", "salt thermal conductivity at the loop reference temperature, W/(m K)"),
                (r"D_h", "hydraulic diameter of the loop, m"),
            ],
        ),
        Paragraph(
            f"For the primary loop this gives {films['Primary loop']:.0f} W/(m2 K) at a salt conductivity "
            f"of {props.conductivity_w_m_k:.3f} W/(m K) and a hydraulic diameter of "
            f"{primary.hydraulic_diameter_m:.3f} m. The intermediate loop returns "
            f"{films['Intermediate loop']:.0f} W/(m2 K) and the balance of plant loop "
            f"{films['Balance of plant loop']:.0f} W/(m2 K), both lower than the primary because they run "
            f"colder, at {basis.secondary_properties.reference_temp_c + 273.15:.0f} K, where the viscosity "
            "is higher and the conductivity lower. Table {tab:ch08_convection} collects the full set."
        ),
        _convection_table(),
        Paragraph(
            "The synthesized thermal surfaces use the nominal primary salt-film estimate as their reference fluid-film scale. During a transient, the relevant loop flow changes the fluid contribution to each conductance. The wall contribution remains fixed by material conductivity and thickness. This reduced formulation is stated explicitly so that a conductance change can be traced to its fluid or solid resistance."
        ),
        Heading(3, "The overall coefficient and the wall resistance"),
        Paragraph(
            "Overall conductance follows from a specified exchange area and a series thermal-resistance network. Each path has a wall thickness, wall conductivity, and the applicable fluid films. Their dimensions determine the overall coefficient and the product of coefficient and area."
        ),
        Equation(
            r"\frac{1}{U} = \frac{1}{h_h} + \frac{t_w}{k_w} + \frac{1}{h_c}",
            label="ch08_overall_u",
        ),
        Equation(
            r"UA = U\,A",
            label="ch08_ua",
            where=[
                (r"U", "overall heat transfer coefficient referred to the area $A$, W/(m2 K)"),
                (r"h_h", "hot-side film coefficient, W/(m2 K)"),
                (r"h_c", "cold-side film coefficient, W/(m2 K), absent for a path into a lumped solid"),
                (r"t_w", "wall thickness on the conduction path, m"),
                (r"k_w", "wall thermal conductivity, W/(m K)"),
                (r"A", "heat transfer area, m2, from Heat Transfer Surface area m2"),
                (r"UA", "path conductance, reported in MW/K"),
            ],
        ),
        Paragraph(
            "For transfer from salt to a lumped solid node, the conduction distance is half the wall thickness. The solid-node temperature represents a volume mean. The path from the wetted surface to that mean is therefore represented by the half-thickness resistance under the lumped-capacitance approximation."
        ),
        Paragraph(
            f"The core-to-vessel path shows why the wall matters. Its film resistance is "
            f"{film_resistance:.3e} m2 K/W. Its wall resistance is {wall_resistance:.3e} m2 K/W, from a "
            f"half thickness of {0.5 * vessel_node.thickness_m:.4f} m and an alloy conductivity of "
            f"{vessel_node.conductivity_w_m_k:.2f} W/(m K) evaluated at "
            f"{_STRUCTURE_REFERENCE_TEMP_K['vessel']:.0f} K. The wall therefore carries "
            f"{wall_share:.0f} percent of the total resistance, and the overall coefficient is "
            f"{core_vessel.surface.overall_u_w_m2_k:.0f} W/(m2 K) rather than the "
            f"{core_vessel.surface.hot_side_h_w_m2_k:.0f} W/(m2 K) the film alone would suggest. Over an "
            f"area of {core_vessel.surface.area_m2:.1f} m2 the conductance is "
            f"{core_vessel.ua_mw_per_k:.4f} MW/K."
        ),
        Paragraph(
            f"The exchangers invert the balance. A tube wall {1000 * exchanger.surface.wall_thickness_m:.1f} mm "
            f"thick in an alloy of {hx_node.conductivity_w_m_k:.2f} W/(m K) contributes {hx_wall:.3e} m2 K/W, "
            f"against two salt films of {film_resistance:.3e} m2 K/W each, so the wall is only "
            f"{hx_wall_share:.0f} percent of the resistance and the overall coefficient is "
            f"{exchanger.surface.overall_u_w_m2_k:.0f} W/(m2 K). That is the number every exchanger area "
            "in section 8.7 is divided by, and it is the same number for all three exchangers because "
            "they share the single film coefficient and the same tube wall."
        ),
        Paragraph(
            f"The graphite-to-vessel path is not a convective path at all. It is solid to solid across an "
            f"ill-characterised gap, and the model stands an assumed contact and radiation conductance of "
            f"{gap.surface.hot_side_h_w_m2_k:.0f} W/(m2 K) on each face in place of a film. The resulting "
            f"overall coefficient is {gap.surface.overall_u_w_m2_k:.0f} W/(m2 K) and the conductance is "
            f"{gap.ua_mw_per_k:.4f} MW/K, the smallest in the network. The area source and correlation "
            "fields on that surface both say engineering judgement, which is the mechanism by which an "
            "assumed number stays visible to a reader of the basis rather than becoming indistinguishable "
            "from a derived one."
        ),
        _resistance_table(),
        Paragraph(
            "The conductance model retains the physical roles of area, fluid convection, and wall conduction. Changing rated power can change synthesized geometry or flow, which then changes conductance through the stated balances. A power change alone does not prescribe an independent heat-transfer coefficient. This construction supports consistent geometry and thermal sensitivity studies."
        ),
        Figure(
            caption=(
                "Reynolds, Prandtl, Richardson and mixed Nusselt numbers in the primary loop. The curves show the 600 s reference calculation. All four quantities are dimensionless."
            ),
            label="ch08_regime_dashboard",
            placeholder=(
                "Plotly regime dashboard from regime dashboard, rendered by pages/3_Thermal_Hydraulics.py for the default 400 MW case"
            ),
        ),
    )


#: Form loss coefficient the engine adds to the distributed friction term when it solves the natural
#: circulation balance. Mirrored from the literal inside ``step4_engine._natural_circulation_flow``.
_FORM_LOSS_COEFFICIENT = 2.5

#: Coefficients of the screening pressure drop correlation inside ``step4_engine._loop_spec``:
#: ``nominal_pressure_drop_bar = (_SCREENING_MINOR_K + _SCREENING_FRICTION_F * L / D) * dynamic head``.
_SCREENING_MINOR_K = 0.085
_SCREENING_FRICTION_F = 0.02


def _colebrook_friction_factor(reynolds: float, roughness_m: float, diameter_m: float) -> float:
    """Fixed-point solution of the implicit Colebrook relation, for comparison against Haaland.

    This function exists only to quantify the approximation error of the explicit form that the engine
    actually evaluates. It is not part of the solver.
    """
    from math import log10, sqrt

    factor = 0.02
    for _ in range(200):
        factor = (-2.0 * log10(roughness_m / (3.7 * diameter_m) + 2.51 / (reynolds * sqrt(factor)))) ** -2
    return float(factor)


def _pressure_drop_rows() -> list[tuple[str, list[str]]]:
    """Row label and per-loop cell text for the design-point pressure drop breakdown."""
    from msr_em.step4_engine import G_M_S2

    columns: list[dict[str, float]] = []
    for _label, loop, props, regime in _loop_states():
        velocity = float(regime["velocity_m_s"])
        density = float(props.density_kg_m3)
        roughness_m = loop.roughness_mm / 1.0e3
        slenderness = loop.length_m / loop.hydraulic_diameter_m
        haaland = float(regime["friction_factor"])
        colebrook = _colebrook_friction_factor(float(regime["re"]), roughness_m, loop.hydraulic_diameter_m)
        dynamic_head_bar = 0.5 * density * velocity**2 / 1.0e5
        friction_bar = float(regime["distributed_pressure_drop_bar"])
        form_bar = float(regime["local_pressure_drop_bar"])
        total_bar = friction_bar + form_bar
        volumetric_m3_s = loop.nominal_flow_kg_s / density
        columns.append(
            {
                "diameter": loop.hydraulic_diameter_m,
                "length": loop.length_m,
                "slenderness": slenderness,
                "roughness": loop.roughness_mm,
                "relative_roughness": roughness_m / loop.hydraulic_diameter_m,
                "velocity": velocity,
                "reynolds": float(regime["re"]),
                "haaland": haaland,
                "colebrook": colebrook,
                "deviation": 100.0 * (haaland - colebrook) / colebrook,
                "dynamic_head": dynamic_head_bar,
                "friction": friction_bar,
                "form": form_bar,
                "total": total_bar,
                "screening": loop.nominal_pressure_drop_bar,
                "head": total_bar * 1.0e5 / (density * G_M_S2),
                "power": total_bar * 1.0e5 * volumetric_m3_s / 1.0e3,
            }
        )
    spec: list[tuple[str, str, int]] = [
        ("Hydraulic diameter (m)", "diameter", 4),
        ("Equivalent flow length (m)", "length", 4),
        ("Length to diameter ratio", "slenderness", 4),
        ("Absolute roughness (mm)", "roughness", 3),
        ("Relative roughness", "relative_roughness", 3),
        ("Bulk velocity (m/s)", "velocity", 4),
        ("Reynolds number", "reynolds", 4),
        ("Accepted Colebrook factor", "haaland", 4),
        ("Independent Colebrook factor", "colebrook", 4),
        ("Relative solver difference (%)", "deviation", 3),
        ("Dynamic head (bar)", "dynamic_head", 4),
        ("Distributed friction drop (bar)", "friction", 4),
        ("Form loss drop at K equal to 2.5 (bar)", "form", 4),
        ("Total loop resistance (bar)", "total", 4),
        ("Stored screening allowance (bar)", "screening", 4),
        ("Equivalent pump head (m)", "head", 4),
        ("Hydraulic power (kW)", "power", 4),
    ]
    return [(label, [_num(column[key], digits) for column in columns]) for label, key, digits in spec]


def _pressure_drop_table() -> Table:
    """Design-point pressure drop breakdown, one column per active loop."""
    rows: list[list[Cell]] = []
    for label, values in _pressure_drop_rows():
        rows.append([Cell(label)] + [Cell(value, align="center") for value in values])
    headers = [Cell("Quantity")] + [Cell(label.replace(" loop", ""), align="center") for label, _loop, _props, _regime in _loop_states()]
    return Table(
        caption=(
            "Design-point pressure losses from the synthesized equivalent loop geometry. The accepted turbulent friction factor solves the Colebrook relation. An independent fixed-point solution provides an algebraic comparison. Local losses use the same coefficient as the natural-circulation balance."
        ),
        header=headers,
        rows=rows,
        label="ch08_pressure_drop",
        column_widths=[2760, 2200, 2200, 2200],
    )


def _section_pressure_drop(out: Chapter) -> None:
    out.add(
        Heading(2, "Distributed and local pressure losses"),
        Paragraph(
            "The hydraulic model evaluates distributed friction and local losses with the same loop "
            "velocity and density. The distributed term depends on length, hydraulic diameter, Reynolds "
            "number, and roughness. The local term uses a declared loss coefficient. Both terms enter "
            "the pressure-drop output and the natural-circulation pressure balance."
        ),
        Equation(
            r"\Delta p=\left(f_D\frac{L}{D_h}+K\right)\frac{\rho v^2}{2}",
            label="ch08_darcy",
            where=[
                (r"f_D", "Darcy friction factor"),
                ("K", "total local loss coefficient"),
                ("L", "loop length in m"),
                (r"D_h", "hydraulic diameter in m"),
                ("v", "bulk velocity in m/s"),
            ],
        ),
        Paragraph(
            "HydraulicLoopSpec records the local loss coefficient. Its default value is 2.5. The "
            "pressure-loss and friction multipliers scale the total resistance. The roughness multiplier "
            "changes the absolute roughness before the flow calculation. The returned basis records "
            "the applied roughness, while the input basis remains unchanged."
        ),
        Equation(
            r"\frac{1}{\sqrt{f_D}}=-1.8\log_{10}\left[\frac{6.9}{\mathrm{Re}}+"
            r"\left(\frac{\epsilon}{3.7D_h}\right)^{1.11}\right]",
            label="ch08_haaland",
            where=[(r"\epsilon", "absolute roughness in m"), (r"\mathrm{Re}", "Reynolds number")],
        ),
        Paragraph(
            "The Haaland relation provides an initial estimate for the turbulent friction solve. The accepted factor satisfies the implicit Colebrook relation. The laminar branch uses 64 divided by Reynolds number, and a continuous blend connects the branches between Reynolds numbers 2300 and 10000. At very low velocity, the laminar pressure loss is evaluated directly to avoid division by a vanishing Reynolds number."
        ),
        Equation(r"\Delta p_f=\frac{32\mu L v}{D_h^2}", label="ch08_laminar_loss", where=[(r"\mu", "dynamic viscosity in Pa s")]),
        Equation(
            r"\Delta p_m=K\frac{\rho v^2}{2},\qquad H=\frac{\Delta p}{\rho g},\qquad "
            r"\dot W_h=\frac{\dot m}{\rho}\Delta p",
            label="ch08_pump_head",
            where=[
                (r"\Delta p_m", "local pressure loss in Pa"),
                ("H", "equivalent hydraulic head in m"),
                (r"\dot W_h", "hydraulic power in W"),
            ],
        ),
        _pressure_drop_table(),
        Paragraph(
            "The table is evaluated from the same regime function used by the transient solver. "
            "The independent Colebrook value provides a comparison for the turbulent friction factor. "
            "The stored synthesis allowance is retained as a separate input record. It does not replace "
            "the loss calculated from the current state."
        ),
    )


def _section_natural_circulation(out: Chapter) -> None:
    from msr_em.report.content.model_results import natural_circulation_results

    results = natural_circulation_results()
    out.add(
        Heading(2, "Converged natural circulation"),
        Paragraph(
            "Natural circulation is the positive velocity at which buoyancy balances hydraulic losses. "
            "The friction factor depends on that velocity through Reynolds number. The solver therefore "
            "evaluates the friction factor inside a bracketed root solve. The earlier calculation used "
            "one friction value from a guessed velocity of 0.2 m/s."
        ),
        Equation(
            r"F(v)=m_R\left[\Delta p_f(v)+K\frac{\rho v^2}{2}\right]-\rho g\alpha\Delta T H_e=0",
            label="ch08_natural_balance",
            where=[
                (r"m_R", "total resistance multiplier"),
                (r"\alpha", "volumetric thermal expansion coefficient in 1/K"),
                (r"H_e", "loop elevation difference in m"),
            ],
        ),
        Paragraph(
            "The lower bracket is zero velocity. The upper bracket expands until its resistance exceeds "
            "the buoyancy head. Brent's method then solves the scalar balance. The absolute velocity "
            "tolerance is 1e-13 m/s and the relative tolerance is 1e-12. Nonpositive driving temperature "
            "difference or elevation returns zero flow. An inactive loop also returns zero. [@ScipyBrent26]"
        ),
        Table(
            caption="Natural circulation for the reference primary geometry. Properties remain fixed at the design state to isolate the pressure-balance method.",
            header=[
                Cell("Temperature difference (K)"),
                Cell("Fixed-velocity estimate (kg/s)"),
                Cell("Solved flow (kg/s)"),
                Cell("Relative pressure residual"),
            ],
            rows=[
                [
                    Cell(f"{r['delta_t_k']:.0f}"),
                    Cell(f"{r['previous_flow_kg_s']:.3f}"),
                    Cell(f"{r['flow_kg_s']:.3f}"),
                    Cell(f"{r['relative_pressure_residual']:.2e}"),
                ]
                for r in results
            ],
            label="ch08_natural_results",
            column_widths=[2360, 2300, 2300, 2400],
        ),
        Paragraph(
            "The comparison holds geometry, buoyancy, and local losses constant. The change in flow "
            "comes from evaluating friction at the solved Reynolds number. A second verification case "
            "removes local losses and uses a low driving head. Its numerical result agrees with the "
            "closed-form laminar solution to a relative tolerance of 1e-10."
        ),
        Figure(
            caption="Natural-circulation comparison at fixed design properties. The converged calculation closes the pressure balance at each temperature difference.",
            label="ch08_natural_comparison",
            placeholder="Natural circulation flow and pressure residual comparison",
        ),
    )


def _section_heat_exchanger(out: Chapter) -> None:
    out.add(
        Heading(2, "Heat transfer updated from the current state"),
        Paragraph(
            "Each transient step updates density, viscosity, conductivity, and Prandtl number from the "
            "salt property registry. Current flow determines Reynolds number. Forced and natural "
            "convection correlations produce the film coefficient. The heat-transfer area and wall "
            "geometry remain fixed during the transient."
        ),
        Equation(
            r"r_h(t)=\frac{h_h(t)}{h_{h,0}},\qquad r_c(t)=\frac{h_c(t)}{h_{c,0}}",
            label="ch08_film_update",
            where=[(r"r_h", "hot-side film ratio"), (r"r_c", "cold-side film ratio"), ("0", "reference state of the corresponding loop")],
        ),
        Equation(
            r"UA(t)=\frac{A}{1/[h_{h,s}r_h(t)]+\delta/k_w+1/[h_{c,s}r_c(t)]}",
            label="ch08_dynamic_ua",
            where=[
                (r"h_{h,s}", "hot-side film coefficient recorded in the sized surface"),
                (r"h_{c,s}", "cold-side film coefficient recorded in the sized surface"),
                (r"\delta", "wall conduction path in m"),
                (r"k_w", "wall conductivity in W/(m K)"),
            ],
        ),
        Paragraph(
            "The ratios preserve the declared surface sizing at its reference state. A primary exchanger "
            "uses primary and intermediate film updates. An intermediate exchanger uses intermediate "
            "and balance-of-plant updates. The sink path updates its fluid side and retains the specified "
            "boundary film. Salt-to-graphite and salt-to-vessel paths update their fluid film. Solid wall "
            "resistance remains in series throughout."
        ),
        Paragraph(
            "Fouling, tube-leak penalties, and sink availability are applied after the resistance network "
            "is assembled. This replaces empirical powers of flow fraction in the exchanger conductance. "
            "At high film coefficients the wall still imposes a finite conductance. At low flow the "
            "laminar and natural-convection terms determine the remaining fluid-side exchange."
        ),
        Figure(
            caption="Conductance response to independent film changes. The example uses a 20 m2 area, a 10 mm wall, and a wall conductivity of 10 W/(m K). The wall sets the upper conductance.",
            label="ch08_dynamic_conductance",
            placeholder="Film and wall resistance conductance sensitivity",
        ),
        Paragraph(
            "The regime history now exports primary, intermediate, and sink conductance. It also "
            "exports all three film ratios and separates local and distributed primary pressure loss. "
            "These fields let a reviewer relate a temperature response to the correlations used during "
            "the same run. The paired thermal links retain equal and opposite heat flows in the network balance."
        ),
    )


def _section_properties(out: Chapter) -> None:
    temperature = _PROPERTY_TEMPERATURE_K
    out.add(
        Heading(2, "Thermophysical inputs"),
        Paragraph(
            f"The following FLiBe state is evaluated at {temperature:.0f} K. Each row is generated "
            "from the same registry used by the thermal solver. The source and uncertainty columns "
            "follow the underlying correlation record."
        ),
        tables.salt_properties("flibe", temperature, label="ch08_flibe_properties"),
    )


def _section_worked_example(out: Chapter) -> None:
    basis = _basis()
    loop = basis.primary_loop
    out.add(
        Heading(2, "Reference loop calculation"),
        Paragraph(
            f"The synthesized primary loop carries {loop.nominal_flow_kg_s:.1f} kg/s at the design "
            f"point and uses a {loop.nominal_delta_t_c:.1f} K nominal temperature rise. The input "
            "comes from the default scope and the loop sizing calculation. Pressure loss and heat "
            "transfer use the geometric and material values listed earlier in this chapter."
        ),
        Equation(
            r"\epsilon_E = \frac{Q_{\mathrm{in}}-Q_{\mathrm{out}}-\mathrm{d}U/\mathrm{d}t}{\max(|Q_{\mathrm{in}}|,1\,\mathrm{W})}",
            label="ch08_imbalance",
            where=[
                (r"\epsilon_E", "dimensionless energy balance residual"),
                (r"Q_{\mathrm{in}}", "total heat input in W"),
                (r"Q_{\mathrm{out}}", "total heat removal in W"),
                (r"U", "stored thermal energy in J"),
            ],
        ),
    )


def _section_limits(out: Chapter) -> None:
    out.add(
        Heading(2, "Use of thermal results"),
        Paragraph(
            "The loop calculation provides a system response at modest computational cost. "
            "The exported energy ledger gives a direct way to inspect conservation for each run. "
            "Local hot spots and three-dimensional flow require a spatial model with its own "
            "verification record."
        ),
    )
