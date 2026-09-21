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
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table, WhereList, bullets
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
            "The model is implemented in `msr_em.step4_engine`. Its data types are defined in "
            "`msr_em.step4_models` and its plots in `msr_em.step4_plotly`. The user interface is the "
            "`pages/3_Thermal_Hydraulics.py` page of the application. Throughout this chapter the phrase "
            "step 4 refers to that module, because the platform numbers its analysis stages and the "
            "thermal hydraulic stage is the fourth."
        ),
        Paragraph(
            "Two calculations have to be distinguished before the equations are written. The first is the "
            "steady-state operating point. It answers what flow rate, temperature rise, film coefficient, "
            "pressure drop, and heat exchanger area a given thermal power and a given salt require. It is "
            "an algebraic problem. It is solved once, at synthesis time, by `synthesize_step4_basis`, and "
            "its result is a `Step4DesignBasis` object. Everything in sections 8.3 through 8.8 is part of "
            "that calculation."
        ),
        Paragraph(
            "The second calculation is the transient. It answers how the same plant responds when the "
            "demand changes, a pump coasts down, the heat sink degrades, or a line freezes. It is an "
            "initial value problem over a network of thermal nodes, and it is solved by "
            "`run_step4_analysis`. The transient uses the same closure correlations as the operating "
            "point, re-evaluated at each step from the current temperatures and flows. Chapter 9 takes the "
            "transient, the scenario library, and the phase change and mechanical screening models. This "
            "chapter states the transient's structure only where the steady-state model cannot be "
            "understood without it."
        ),
        Paragraph(
            "What is prescribed and what is solved matters more here than in most reduced-order models, "
            "because the loop geometry is not an input. The scope declares a thermal power, a salt family, "
            "a salt system, a neutron spectrum, a primary configuration, and whether an intermediate loop "
            "is present. Chapter 5 describes that schema. From those declarations `msr_em.synthesis` "
            "computes a nominal primary flow rate and a set of nominal temperatures, and "
            "`synthesize_step4_basis` computes a loop length, an elevation change, a flow area, and a "
            "hydraulic diameter from power-law sizing fits. The fits are uncited. They are engineering "
            "sizing relations and the module docstrings say so."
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
            "`HydraulicLoopSpec` objects rather than typed."
        ),
        _loops_table(),
        Paragraph(
            "Three loops are represented. The primary loop carries the fuel salt. The intermediate loop "
            "exists only when the scope declares `intermediate_loop` as present, and it isolates the fuel "
            "salt from the power conversion system. The balance of plant loop carries heat to the ultimate "
            "sink. Each is a `HydraulicLoopSpec`, and each is a single equivalent pipe with one length, one "
            "hydraulic diameter, one flow area, and one elevation change. There is no branch, no header, "
            "and no parallel path."
        ),
        Figure(
            caption=(
                "Thermal node network solved by `run_step4_analysis`. Six capacitive nodes are coupled by "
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
            "ordering is fixed in the module constant `_THERMAL_NODES` and the index map is "
            "`_NODE_INDEX`. The ordering is named rather than positional, because the conductance and "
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
            "Loop specifications generated by `synthesize_step4_basis` for the default 400 MW thermal "
            "FLiBe scope. Length, elevation change, flow area, and hydraulic diameter are outputs of "
            "power-law sizing fits and of a design velocity, not design inputs. The stored pressure drop "
            "in the last row is the `nominal_pressure_drop_bar` field, which is written by the "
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
                (r"g", "acceleration of gravity, taken as 9.81 m/s2 in the module constant `G_M_S2`"),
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
            "Equation ({eq:ch08_node}), which is the equation `run_step4_analysis` actually advances."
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
            "Here the index $i$ runs over the six nodes of `_THERMAL_NODES`, which are the core salt, the "
            "graphite, the vessel, the intermediate loop, the balance of plant loop, and the drain tank. "
            "The node capacities are fields of `Step4DesignBasis`. For the default scope the core salt "
            "capacity is 596.1 MJ/K, computed as the primary inventory of $2.50 \\times 10^{5}$ kg times "
            "the salt specific heat. The graphite capacity is 85.4 MJ/K, the vessel capacity is "
            "19.0 MJ/K, the intermediate loop capacity is 302.8 MJ/K, and the balance of plant capacity "
            "is 473.8 MJ/K."
        ),
        Paragraph(
            "The lumped form carries one assumption that is easy to miss. A node has a single temperature, "
            "so the resistance between a wetted surface and the node mean is the resistance over half the "
            "wall thickness and not the full thickness. The helper `_solid_surface` uses "
            "`0.5 * node.thickness_m` for exactly that reason. The lumped capacitance assumption it rests "
            "on is a statement that the Biot number of each solid node is small. The code does not check "
            "the Biot number, and its own docstring records the absence of that check as an open item."
        ),
        Heading(3, "Time integration"),
        Paragraph(
            "Equation ({eq:ch08_node}) is advanced by one backward Euler step per time step in "
            "`_implicit_thermal_step`, which assembles and solves Equation ({eq:ch08_backward_euler})."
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
                (r"\Delta t", "time step in s, the `dt_s` field, 1.0 s by default"),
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
        ),
        Paragraph(
            "The implementation is `msr_em.synthesis._nominal_primary_flow`. The prescribed temperature "
            "rise comes from `_primary_delta_t_c`, which returns 50 K for a thermal spectrum and 75 K for "
            "a fast spectrum. The larger value for a fast spectrum reflects the absence of a graphite "
            "moderator and the higher outlet temperatures such concepts target. The specific heat comes "
            "from `_cp_kj_per_kg_k`, which evaluates the property library at the nominal fuel temperature. "
            "Chapter 4 describes that library."
        ),
        Paragraph(
            f"For the default scope the arithmetic is as follows. The thermal power is "
            f"{_num(basis.nominal_power_mwth)} MW. The salt specific heat at the nominal fuel temperature "
            f"of 873 K is {_num(props.cp_j_kg_k)} J/(kg K). The prescribed temperature rise is 50 K. The "
            f"resulting flow is {_num(flow)} kg/s, and this is the value held in the "
            f"`nominal_primary_flow_kg_s` field of `SimulationDefaults`. Substituted back into "
            f"Equation ({{eq:ch08_core_balance}}), that flow reproduces a core temperature rise of "
            f"{delta_t:.1f} K, which confirms the inversion is consistent."
        ),
        Paragraph(
            "The secondary flow is sized the same way, from `_nominal_secondary_flow`. Its prescribed "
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
            r"T_{\mathrm{hot}} = T_{\mathrm{core}} + \frac{\Delta T}{2}, \quad "
            r"T_{\mathrm{cold}} = T_{\mathrm{core}} - \frac{\Delta T}{2}, \quad "
            r"\Delta T = \frac{q}{\dot m\, c_p}",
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
            "Decay heat is added to the core source term whenever the power fraction falls below one. The "
            "implementation is `_decay_heat_fraction`, a seven-group exponential sum fitted to anchor "
            "points from the light water reactor decay heat standard [@Ans14]. The fit has no constant "
            "floor, and `tests/test_step4_analysis.py::test_decay_heat_decays` holds it below 0.6 percent "
            "of rated power at one day. Chapter 9 uses it in anger. It is stated here because it is a "
            "source term in Equation ({eq:ch08_node}) and therefore part of the balance."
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
            "Convective state of each loop at its nominal mass flow rate and its own design temperature "
            "rise, generated from `msr_em.step4_engine._regime`. The forced Nusselt number is Gnielinski, "
            "the natural one is Churchill and Chu, and the mixed one is the cube-root combination of the "
            "two. The film coefficient is in W/(m2 K)."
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
            "Series resistance network for each heat transfer path of the default case. Resistances are in "
            "m2 K/W, the area is in m2, the overall coefficient is in W/(m2 K), and the conductance is in "
            "MW/K. A path with no cold-side entry transfers into a lumped solid whose temperature is the "
            "node mean, so its only wall term is the half thickness. Every row satisfies UA equal to U "
            "times A by construction, which is what "
            "`tests/test_step4_analysis.py::test_ua_is_derived_from_a_named_surface_not_from_power` checks."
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
            "Every conductance in Equation ({eq:ch08_node}) that crosses a salt boundary is built from a "
            "film coefficient, and every film coefficient in the platform comes from one chain of four "
            "functions in `msr_em.step4_engine`. `_regime` forms the dimensionless groups from the loop "
            "geometry, the salt property state and the mass flow rate. `_nusselt_forced` and "
            "`_nusselt_natural` convert those groups into Nusselt numbers. `_film_coefficient` performs "
            "the dimensional step to W/(m2 K). `_series_ua_mw_per_k` places the coefficient in series "
            "with the wall and multiplies by an area. The chain runs once inside "
            "`synthesize_step4_basis`, at the nominal flow and the design temperature rise, to build the "
            "conductance network, and it runs again at every time step inside `run_step4_analysis` to "
            "classify the flow regime and to report the dimensionless groups as a history."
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
            "flow area under the circular equivalence used by `_loop_spec`."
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
                (r"A", "flow area, m2, held in `HydraulicLoopSpec.flow_area_m2`"),
                (r"D_h", "hydraulic diameter, m, held in `HydraulicLoopSpec.hydraulic_diameter_m`"),
                (r"\mu", "dynamic viscosity, Pa s"),
                (r"c_p", "specific heat capacity at constant pressure, J/(kg K)"),
                (r"k", "thermal conductivity of the salt, W/(m K)"),
            ],
        ),
        Paragraph(
            f"At the primary design point the numbers are a velocity of {float(design['velocity_m_s']):.2f} m/s, "
            f"a Reynolds number of {float(design['re']):.3g}, and a Prandtl number of {float(design['pr']):.1f}. "
            f"The Prandtl number is the value the property library returns for FLiBe at "
            f"{props.reference_temp_c + 273.15:.0f} K and it is passed into the correlations unmodified. "
            "That is worth stating because it was not always true: the correlation previously clamped the "
            "Prandtl number into an air-like band before raising it to a power, which made the Nusselt "
            "number stop responding to the fluid. "
            "`tests/test_step4_analysis.py::test_prandtl_is_not_clamped_to_air_like_values` holds the "
            "clamp out by checking that the Nusselt number still falls when the Prandtl number is pushed "
            "below the old floor."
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
            "`_nusselt_forced`. It is a friction-factor-based form rather than a power law in the "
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
            "`_nusselt_forced` calls `_friction_factor` without the roughness and diameter arguments, so "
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
            "the module-level constant `_NU_LAMINAR`. That is the fully developed value for a circular "
            "duct at uniform wall heat flux. It carries no entrance-length correction and no dependence "
            "on the Prandtl number, both of which a laminar entrance form does carry. The classical "
            "entrance form is Hausen [@Hau43], written below for comparison."
        ),
        Equation(
            r"\mathrm{Nu}_{\mathrm{lam}} = 4.36, \qquad "
            r"\mathrm{Nu}_{\mathrm{Hausen}} = 3.66 + \frac{0.0668\,\Gamma}{1 + 0.04\,\Gamma^{2/3}}, \qquad "
            r"\Gamma = \frac{D_h}{L}\,\mathrm{Re}\,\mathrm{Pr}",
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
            "Between a Reynolds number of 2300 and 10000, held in `_RE_LAMINAR` and `_RE_TURBULENT`, the "
            "model blends the two branches linearly in the Reynolds number. The blend is applied to the "
            "Nusselt number, and the turbulent end of the blend is Gnielinski evaluated at the fixed "
            "upper Reynolds number rather than at the current one, which is what makes the blended "
            "function continuous at both ends."
        ),
        Equation(
            r"\mathrm{Nu}_f = \begin{cases} 4.36, & \mathrm{Re} \le 2300 \\[4pt] "
            r"(1-w)\,4.36 + w\,\mathrm{Nu}_{\mathrm{Gn}}(10^4), & 2300 < \mathrm{Re} < 10^4 \\[4pt] "
            r"\mathrm{Nu}_{\mathrm{Gn}}(\mathrm{Re}), & \mathrm{Re} \ge 10^4 \end{cases}, \qquad "
            r"w = \frac{\mathrm{Re} - 2300}{10^4 - 2300}",
            label="ch08_nusselt_blend",
            where=[
                (r"\mathrm{Nu}_f", "forced-convection Nusselt number as the model returns it"),
                (r"\mathrm{Nu}_{\mathrm{Gn}}", "the Gnielinski expression of Equation ({eq:ch08_gnielinski})"),
                (r"w", "linear blending weight across the transition band"),
            ],
        ),
        Paragraph(
            "The blend matters because of what the alternative does. A hard switch at a Reynolds number "
            "of 2300 puts a step change into the film coefficient, and a loop drifting across the "
            "transition during a coastdown then shows a discontinuity in cooling that no physical system "
            "exhibits. With the Prandtl number of this salt the jump would be more than a factor of "
            "three: the laminar value is 4.36 and the Gnielinski value at a Reynolds number of 10000 is "
            "113.6. `tests/test_step4_analysis.py::test_nusselt_is_continuous_across_laminar_turbulent_"
            "transition` holds the relative change across a Reynolds number of 2300 below 10 percent."
        ),
        Heading(3, "Mixed convection"),
        Paragraph(
            "Buoyancy does not switch off because a pump is running. The model therefore evaluates a "
            "free-convection Nusselt number alongside the forced one at every state and combines them. "
            "The free-convection form is the all-Rayleigh correlation of Churchill and Chu [@Chu75], "
            "implemented in `_nusselt_natural`."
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
            "The Prandtl number appears once in Equation ({eq:ch08_churchill_chu}), inside the bracketed "
            "correction, and the Rayleigh number that feeds it already contains the Prandtl number "
            "through its definition. Applying a further Prandtl correction to the Rayleigh number "
            "double-counts it, and for a fluid at a Prandtl number of twenty that inflates the free "
            "convection coefficient by a factor of about 2.7. Because natural circulation is the "
            "credited passive heat removal mechanism after a pump trip, the error ran in the optimistic "
            "direction on the transient where it matters most. "
            "`tests/test_step4_analysis.py::test_natural_convection_does_not_double_count_prandtl` holds "
            "the residual Prandtl sensitivity at fixed Rayleigh number below a factor of 1.5 over a "
            "twentyfold change in the Prandtl number, which is the signature of a single application."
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
            f"Grashof number to the square of the Reynolds number. `_regime` calls the flow forced when "
            f"the Richardson number is below 0.10 and the Reynolds number is above 4000, mixed when the "
            f"Richardson number is below 10, and natural above that. At the design point the Richardson "
            f"number is {float(design['ri']):.3f} and the label is {str(design['regime'])}. The label is "
            "diagnostic only. No correlation branches on it, and the mixed Nusselt number of Equation "
            "({eq:ch08_nusselt_mixed}) is used in every regime."
        ),
        Paragraph(
            "One assumption inside the free-convection branch should be named. The Grashof number in "
            "`_regime` uses the hydraulic diameter as its characteristic length, while the Churchill and "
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
            "One simplification in the assembly is worth a sentence. `synthesize_step4_basis` evaluates "
            "the salt film coefficient once, from the primary loop at its nominal state, and uses that "
            "single value on the salt side of every salt-to-solid path and on both sides of every "
            "exchanger. The primary hydraulic diameter is the only characteristic length the synthesizer "
            "establishes, so a path-specific length would be invented rather than derived, and the module "
            "docstring says so at the point of use."
        ),
        Heading(3, "The overall coefficient and the wall resistance"),
        Paragraph(
            "A film coefficient is not a conductance. The model reaches one by adding the resistances in "
            "series across the surface and then multiplying by an area. Both steps are forced by the "
            "`HeatTransferSurface` type in `msr_em.step4_models`, which requires an area, a named source "
            "for that area, a wall thickness and a wall conductivity before it will yield an overall "
            "coefficient."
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
                (r"A", "heat transfer area, m2, from `HeatTransferSurface.area_m2`"),
                (r"UA", "path conductance, reported in MW/K"),
            ],
        ),
        Paragraph(
            "For a path from salt into a lumped solid there is no cold-side film. The conduction path is "
            "half the wall thickness, not the whole of it, because the node temperature is a volume mean "
            "and the resistance from the wetted surface to that mean is the half thickness. That is the "
            "lumped-capacitance assumption written into the geometry, and the absence of a Biot number "
            "check against it is carried in `STATUS.md` as an open item."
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
            f"{gap.ua_mw_per_k:.4f} MW/K, the smallest in the network. The `area_source` and `correlation` "
            "fields on that surface both say engineering judgement, which is the mechanism by which an "
            "assumed number stays visible to a reader of the basis rather than becoming indistinguishable "
            "from a derived one."
        ),
        _resistance_table(),
        Paragraph(
            "The reason the surface type is mandatory is historical and specific. The exchanger "
            "conductance in this module was once set to 0.030 times the rated power in megawatts. A "
            "conductance has units of W/K and cannot be proportional to a power, and the consequence was "
            "that the same reactor rated at twice the power was given twice the conductance through an "
            "unchanged exchanger. Requiring an area and a resistance network makes that error "
            "unrepresentable, and "
            "`tests/test_step4_analysis.py::test_ua_is_derived_from_a_named_surface_not_from_power` "
            "checks every path in the basis for it."
        ),
        Figure(
            caption=(
                "Reynolds, Prandtl, Grashof, Rayleigh and Richardson numbers and the mixed Nusselt number "
                "for the primary and balance of plant loops over a transient, with the regime label "
                "annotated."
            ),
            label="ch08_regime_dashboard",
            placeholder=(
                "Plotly regime dashboard from `msr_em.step4_plotly.regime_dashboard`, rendered by "
                "pages/3_Thermal_Hydraulics.py for the default 400 MW case"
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
        friction_bar = float(regime["pressure_drop_bar"])
        form_bar = _FORM_LOSS_COEFFICIENT * dynamic_head_bar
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
        ("Haaland friction factor", "haaland", 4),
        ("Colebrook friction factor", "colebrook", 4),
        ("Haaland deviation (percent)", "deviation", 3),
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
    headers = [Cell("Quantity")] + [
        Cell(label.replace(" loop", ""), align="center") for label, _loop, _props, _regime in _loop_states()
    ]
    return Table(
        caption=(
            "Pressure drop breakdown at the design point, generated from the loop geometry in the step 4 "
            "basis and the friction factor in `msr_em.step4_engine._friction_factor`. The Colebrook row is "
            "computed in the report module by fixed-point iteration and is not part of the solver; it is "
            "present so the deviation of the explicit Haaland form can be read directly. The form loss row "
            "uses the same coefficient the engine applies in its natural circulation balance."
        ),
        header=headers,
        rows=rows,
        label="ch08_pressure_drop",
        column_widths=[2760, 2200, 2200, 2200],
    )


def _section_pressure_drop(out: Chapter) -> None:
    rows = {label: values for label, values in _pressure_drop_rows()}
    primary = _basis().primary_loop
    design = _design_point()
    out.add(
        Heading("8.5 Pressure drop, friction factor and pump head", level=2),
        Paragraph(
            "The hydraulic side of the model exists to answer two questions that the energy balance of "
            "section 8.3 cannot reach on its own. The first is how much pumping power the forced "
            "circulation loops require, because that power is a parasitic load on the plant and it appears "
            "in the core as a heat source. The second is how much resistance stands against the buoyancy "
            "head when the pumps stop, because that resistance sets the natural circulation flow that "
            "section 8.6 solves for. Both follow from a single loop resistance, expressed as a pressure "
            "drop at a stated flow rate, and both are computed inside "
            "`msr_em.step4_engine._regime`, which returns the drop as its `pressure_drop_bar` entry."
        ),
        Paragraph(
            "The loop is treated as one equivalent pipe. Its length, hydraulic diameter, flow area and "
            "absolute roughness are the four geometric numbers listed in table {tab:ch08_loops} and "
            "repeated with their derived ratios in table {tab:ch08_pressure_drop}. Everything in this "
            "section is the Darcy-Weisbach relation applied to that pipe, with a friction factor supplied "
            "by a correlation and a form loss supplied by a coefficient."
        ),
        Equation(
            latex=r"\Delta p_{f} = f\,\frac{L}{D_{h}}\,\frac{1}{2}\rho v^{2}",
            label="ch08_darcy",
            where=[
                (r"\Delta p_{f}", "distributed friction pressure drop around the loop, Pa"),
                ("f", "Darcy friction factor, dimensionless"),
                ("L", "equivalent flow length of the loop, m"),
                ("D_{h}", "hydraulic diameter of the equivalent pipe, m"),
                (r"\rho", "salt density at the loop bulk temperature, kg/m3"),
                ("v", "bulk velocity, equal to the mass flow rate divided by density and flow area, m/s"),
            ],
        ),
        Paragraph(
            "The group one half rho v squared is the dynamic head. Writing the drop as a friction factor "
            "times a slenderness ratio times a dynamic head separates the three things that can change "
            "independently. The slenderness ratio is fixed by geometry once the loop is sized. The dynamic "
            "head scales with the square of the flow rate at fixed geometry. The friction factor is the "
            "only term that carries any physics beyond that, and it is where the correlation choice "
            "matters. For the primary loop at the design point the three factors are "
            + _num(design["friction_factor"])
            + ", "
            + _num(primary.length_m / primary.hydraulic_diameter_m)
            + " and "
            + rows["Dynamic head (bar)"][0]
            + " bar, giving the "
            + rows["Distributed friction drop (bar)"][0]
            + " bar entry in table {tab:ch08_pressure_drop}."
        ),
        Paragraph(
            "Below a Reynolds number of `_RE_LAMINAR`, which the engine sets to 2300, the friction factor "
            "is the exact Poiseuille result for fully developed laminar flow in a circular duct. That "
            "branch needs no correlation and no roughness, because a laminar velocity profile does not "
            "interact with wall texture."
        ),
        Equation(
            latex=r"f_{\mathrm{lam}} = \frac{64}{Re}",
            label="ch08_poiseuille",
            where=[
                (r"f_{\mathrm{lam}}", "laminar Darcy friction factor, dimensionless"),
                ("Re", "Reynolds number defined by {eq:ch08_reynolds}"),
            ],
        ),
        Paragraph(
            "Above the laminar limit the friction factor depends on both the Reynolds number and the "
            "relative roughness, and the reference result is the implicit relation of Colebrook "
            "[@Col39]. It is implicit because the friction factor appears on both sides, so it must be "
            "solved iteratively."
        ),
        Equation(
            latex=(
                r"\frac{1}{\sqrt{f}} = -2\log_{10}\!\left[\frac{\varepsilon}{3.7\,D_{h}} "
                r"+ \frac{2.51}{Re\sqrt{f}}\right]"
            ),
            label="ch08_colebrook",
            where=[
                ("f", "Darcy friction factor, dimensionless"),
                (r"\varepsilon", "absolute wall roughness, m"),
                ("D_{h}", "hydraulic diameter, m"),
                ("Re", "Reynolds number, dimensionless"),
            ],
        ),
        Paragraph(
            "The engine does not iterate. It evaluates the explicit approximation of Haaland [@Haa83], "
            "which reproduces the Colebrook curve to within a few percent across the whole turbulent "
            "range and costs one logarithm."
        ),
        Equation(
            latex=(
                r"\frac{1}{\sqrt{f}} = -1.8\log_{10}\!\left[\frac{6.9}{Re} "
                r"+ \left(\frac{\varepsilon}{3.7\,D_{h}}\right)^{1.11}\right]"
            ),
            label="ch08_haaland",
            where=[
                ("f", "Darcy friction factor, dimensionless"),
                (r"\varepsilon", "absolute wall roughness, m"),
                ("D_{h}", "hydraulic diameter, m"),
                ("Re", "Reynolds number, dimensionless"),
            ],
        ),
        Paragraph(
            "Table {tab:ch08_pressure_drop} quantifies the substitution. The report module solves "
            "{eq:ch08_colebrook} by fixed-point iteration in `_colebrook_friction_factor`, purely so the "
            "comparison can be printed, and lists both values. On the primary loop the Haaland factor is "
            + rows["Haaland friction factor"][0]
            + " against a Colebrook value of "
            + rows["Colebrook friction factor"][0]
            + ", a deviation of "
            + rows["Haaland deviation (percent)"][0]
            + " percent. The intermediate and balance of plant loops deviate by "
            + rows["Haaland deviation (percent)"][1]
            + " and "
            + rows["Haaland deviation (percent)"][2]
            + " percent. All three are well inside the scatter of the roughness itself, which for a drawn "
            "or machined salt piping surface is not known to better than a factor of two before the loop "
            "is built."
        ),
        Paragraph(
            "The roughness does reach the answer. The relative roughness of the primary loop is "
            + rows["Relative roughness"][0]
            + ", small enough that the flow sits near the smooth-wall asymptote, and the Reynolds term "
            "still dominates the bracket of {eq:ch08_haaland}. Even so, dropping the roughness entirely "
            "changes the factor by about two percent, and the platform enforces that the argument is not "
            "ignored. The check is "
            "`tests/test_step4_analysis.py::test_friction_factor_consumes_roughness`, which evaluates "
            "`_friction_factor` at one Reynolds number with two different roughness values and requires "
            "the results to differ. An earlier version of the function accepted a roughness argument and "
            "never used it, so the test exists to keep a silently discarded argument from returning."
        ),
        Paragraph(
            "Between the two branches the engine interpolates rather than switching. The transition region "
            "runs from `_RE_LAMINAR` to `_RE_TURBULENT`, which is 2300 to 1e4, and inside it the factor is "
            "a linear blend of the laminar value at 2300 and the turbulent value at 1e4. The blend is not "
            "a physical model of transition. It is a device that keeps the factor continuous, because a "
            "step change in friction factor inside a transient solve produces a step change in the flow "
            "rate and the implicit thermal step of section 8.2 then has to absorb it."
        ),
        Equation(
            latex=(
                r"f = (1-\lambda)\,\frac{64}{Re_{\mathrm{lam}}} + \lambda\,f_{\mathrm{turb}}"
                r"(Re_{\mathrm{turb}}), \qquad "
                r"\lambda = \frac{Re - Re_{\mathrm{lam}}}{Re_{\mathrm{turb}} - Re_{\mathrm{lam}}}"
            ),
            label="ch08_friction_blend",
            where=[
                (r"\lambda", "blend fraction, zero at the laminar limit and one at the turbulent limit"),
                (r"Re_{\mathrm{lam}}", "laminar limit, 2300, held as `_RE_LAMINAR`"),
                (r"Re_{\mathrm{turb}}", "turbulent limit, 1e4, held as `_RE_TURBULENT`"),
                (r"f_{\mathrm{turb}}", "friction factor from {eq:ch08_haaland}"),
            ],
        ),
        Paragraph(
            "The two anchor values of the blend are 0.02783 at the laminar end and 0.03089 at the "
            "turbulent end for a smooth wall, so the interpolated band is narrow and the blend introduces "
            "no discontinuity worth reporting. The same blend structure appears in the Nusselt number of "
            "section 8.4, and for the same reason."
        ),
        Paragraph(
            "Bends, tees, valves, entrances, exits, headers and the tube bundles of the exchangers all "
            "remove head without contributing length. The standard treatment lumps them into a set of "
            "form loss coefficients, each multiplying the local dynamic head, and sums them into one loop "
            "coefficient."
        ),
        Equation(
            latex=r"\Delta p_{m} = \left(\sum_{i} K_{i}\right)\frac{1}{2}\rho v^{2}",
            label="ch08_minor",
            where=[
                (r"\Delta p_{m}", "total form loss pressure drop, Pa"),
                ("K_{i}", "form loss coefficient of fitting i, dimensionless"),
                (r"\rho", "salt density, kg/m3"),
                ("v", "bulk velocity in the reference cross section, m/s"),
            ],
        ),
        Paragraph(
            "The model does not carry a fitting list. It carries one number for the whole sum. In the "
            "natural circulation balance the coefficient is `_FORM_LOSS_COEFFICIENT`, equal to 2.5, added "
            "to the distributed term before the balance is solved. In the loop sizing correlation inside "
            "`_loop_spec` the coefficient is `_SCREENING_MINOR_K`, equal to 0.085, multiplying the same "
            "dynamic head. The two numbers describe the same fittings and differ by a factor of about "
            "thirty, which is the clearest single indicator that neither is a fitting inventory. A "
            "coefficient of 2.5 for a loop with several bends, an exchanger pass and a pump suction and "
            "discharge is a defensible screening value. A coefficient of 0.085 is not, and section 8.10 "
            "records it."
        ),
        Paragraph(
            "Adding the two contributions gives the total loop resistance, and dividing by the specific "
            "weight of the salt gives the head a pump must supply against it. Multiplying the resistance "
            "by the volumetric flow rate gives the hydraulic power delivered to the fluid, which is the "
            "pump shaft power before the efficiency of the pump and its drive are applied."
        ),
        Equation(
            latex=(
                r"\Delta p_{\mathrm{loop}} = \Delta p_{f} + \Delta p_{m}, \qquad "
                r"H = \frac{\Delta p_{\mathrm{loop}}}{\rho g}, \qquad "
                r"\dot W_{h} = \frac{\dot m}{\rho}\,\Delta p_{\mathrm{loop}}"
            ),
            label="ch08_pump_head",
            where=[
                (r"\Delta p_{\mathrm{loop}}", "total loop resistance at the stated flow rate, Pa"),
                ("H", "equivalent pump head, m of salt"),
                (r"\dot W_{h}", "hydraulic power delivered to the fluid, W"),
                (r"\dot m", "loop mass flow rate, kg/s"),
                ("g", "gravitational acceleration, 9.81 m/s2, held as `G_M_S2`"),
            ],
        ),
        Paragraph(
            "The resulting numbers are small. The primary loop resistance at the design point is "
            + rows["Total loop resistance (bar)"][0]
            + " bar, which is an equivalent head of "
            + rows["Equivalent pump head (m)"][0]
            + " m of salt and a hydraulic power of "
            + rows["Hydraulic power (kW)"][0]
            + " kW against a thermal rating of 400 MW. The intermediate and balance of plant loops give "
            + rows["Hydraulic power (kW)"][1]
            + " kW and "
            + rows["Hydraulic power (kW)"][2]
            + " kW. A pumping load of a few tens of kilowatts on a 400 MW thermal plant is two orders of "
            "magnitude below what a built salt loop of this duty requires."
        ),
        Paragraph(
            "The reason is geometric and it is worth stating plainly, because it propagates into every "
            "hydraulic number in this section. The loop sizing in `_loop_spec` fixes the design velocity "
            "at 1.25 m/s and then solves for the flow area that carries the rated volumetric flow at that "
            "velocity. At 400 MW thermal with a 45 K primary rise the rated flow is "
            + _num(primary.nominal_flow_kg_s)
            + " kg/s, which at the design point density is "
            + _num(primary.nominal_flow_kg_s / _basis().primary_properties.density_kg_m3)
            + " m3/s, and carrying that at 1.25 m/s requires a flow area of "
            + _num(primary.flow_area_m2)
            + " m2 and a hydraulic diameter of "
            + _num(primary.hydraulic_diameter_m)
            + " m. A single 1.3 m bore duct is not how a primary salt loop is built. A real loop uses "
            "several smaller pipes at higher velocity, and both the velocity and the diameter enter the "
            "resistance strongly: the drop scales with the square of the velocity and inversely with the "
            "diameter through the slenderness ratio. Two parallel pipes at half the area each and twice "
            "the velocity would raise the resistance by roughly an order of magnitude."
        ),
        Paragraph(
            "That one equivalent pipe is a deliberate choice for this milestone and not an oversight. The "
            "quantity the transient solver needs from the hydraulic side is the ratio of the buoyancy head "
            "to the loop resistance, and that ratio is much less sensitive to the sizing convention than "
            "either term alone, because raising the velocity raises the resistance and shrinking the "
            "diameter raises the buoyancy-driven velocity that the same head can sustain. The absolute "
            "pumping power is reported because the model computes it, and it is labelled in section 8.10 "
            "as a screening number rather than a design number."
        ),
        Paragraph(
            "One further number in table {tab:ch08_pressure_drop} deserves a note. The stored screening "
            "allowance is the `nominal_pressure_drop_bar` field of the loop specification, set once during "
            "synthesis from the correlation in `_loop_spec` using a constant friction factor of 0.02 held "
            "as `_SCREENING_FRICTION_F`. It is "
            + rows["Stored screening allowance (bar)"][0]
            + " bar for the primary loop against the "
            + rows["Distributed friction drop (bar)"][0]
            + " bar that the solved Haaland factor gives for the same geometry. The stored value is not "
            "used by the transient solver. The solver always re-evaluates {eq:ch08_darcy} at the current "
            "flow and the current density, so the stored field serves only as a synthesis-time record of "
            "what the sizing step assumed."
        ),
        _pressure_drop_table(),
        Paragraph(
            "During a transient the whole resistance scales. The `_regime` function takes a resistance "
            "multiplier argument that the scenario layer raises when a line is blocked, a valve is "
            "throttled or salt is freezing in a channel, and it multiplies the friction term directly. The "
            "same multiplier enters the natural circulation solve of section 8.6. Combined with the "
            "velocity dependence of {eq:ch08_darcy}, that gives the resistance a quadratic dependence on "
            "flow and a linear dependence on blockage, which is the pair of sensitivities a screening "
            "hydraulic model needs to have."
        ),
    )


# PART6
