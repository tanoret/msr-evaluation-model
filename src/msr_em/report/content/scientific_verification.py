"""Numerical verification cases stated independently of software organization."""

from __future__ import annotations

import itertools
import math

from msr_em.report.content.advanced_methods import friction_table, relocation_table, table, temporal_table
from msr_em.report.content.model_results import friction_results, kinetics_temporal_results
from msr_em.report.document import Appendix, Chapter, Equation, Heading, Paragraph

CASES = [
    ("Closed-loop inventory", "Precursor transport", "Column sums and total equilibrium inventory", "Analytical conservation identity"),
    (
        "Plug-flow retention",
        "Precursor spatial approximation",
        "Groupwise retention at fixed transit time",
        "Analytical circulating-fuel relation",
    ),
    ("Condensed delayed groups", "Delayed-source reduction", "Total yield and equilibrium inventory", "Moments of the original group data"),
    ("Frozen kinetics transient", "Temporal integration", "Power fraction after a prescribed insertion", "Independent matrix exponential"),
    ("Block elimination", "Coupled linear algebra", "Full power and precursor state", "Independently assembled dense solve"),
    ("Turbulent friction", "Nonlinear hydraulic closure", "Implicit Colebrook residual", "Published implicit relation"),
    ("Laminar natural circulation", "Low-flow hydraulics", "Velocity under a fixed driving head", "Poiseuille pressure balance"),
    ("General natural circulation", "Mixed distributed and local loss", "Driving-head and resistance residual", "Direct pressure balance"),
    ("Film resistance", "Dynamic thermal conductance", "Conductance as either fluid film changes", "Series thermal-resistance network"),
    ("Scalar relaxation", "Flow response", "State after a fixed elapsed time", "Analytical exponential solution"),
    (
        "Incremental relocation",
        "Drain mass and exchange bookkeeping",
        "Transferred mass and uncapped energy",
        "Telescoping sum and analytical integral",
    ),
    ("Thermal exchange balance", "Network conservation", "Sum of internal heat transfers", "Pairwise cancellation"),
]


def chapter() -> Chapter:
    out = Chapter("NUMERICAL VERIFICATION AND COMPUTATIONAL EVIDENCE")
    out.add(
        Paragraph(
            "Verification examines whether the numerical calculation solves its stated mathematical model. The evidence presented here uses analytical solutions, independently assembled algebraic systems, and refinement studies. Each case has a defined observable and a reference that is independent of the numerical operation being assessed. Comparisons with measured plant behavior address a separate question and require matched experimental conditions."
        ),
        Heading(2, "Verification design"),
        Paragraph(
            "The studies separate physical parameters from numerical controls. The transit times, delayed-group yields, generation time, hydraulic geometry, and thermal properties remain fixed within each convergence comparison. Only the cell count, step length, or nonlinear solve is changed. This separation prevents a change in the physical case from being mistaken for improved numerical accuracy."
        ),
        table(
            "Verification cases and independent references.",
            "scientific_verification_matrix",
            ["Case", "Quantity", "Reference"],
            [[a, c, d] for a, b, c, d in CASES],
            [2600, 3400, 3360],
        ),
        Heading(2, "Error measures and observed order"),
        Equation(
            r"e_h=\frac{|q_h-q_*|}{|q_*|},\qquad p=\frac{\ln(e_h/e_{h/2})}{\ln 2}",
            "vv_error_order",
            [
                (r"q_h", "computed observable at step h"),
                (r"q_*", "independent nonzero reference"),
                (r"e_h", "relative error"),
                ("p", "observed convergence order"),
            ],
        ),
        Paragraph(
            "A relative error is appropriate when the reference has a meaningful nonzero scale. An absolute residual is used for an identity whose exact value is zero. Reporting the normalization is essential. A pressure residual in pascals, a dimensionless friction residual, and a relative power error cannot be compared as if they were the same measure. Each table identifies its quantity and units."
        ),
        Heading(2, "Reactor kinetics"),
        Paragraph(
            "The transport study uses core and external transit times of 1.8 s and zero external neutron importance. The number of cells per physical region increases from one to sixteen. The maximum group-retention error decreases from 0.12957 to 0.01250 against the plug-flow reference. The inventory balance remains exact under mesh refinement. The two observations establish different properties: convergence of the spatial approximation and conservation of the transported quantity."
        ),
        temporal_table("vv_temporal_results"),
        Paragraph(
            "The temporal study uses two core cells, two external cells, six delayed groups, and a prompt generation time of 3.5e-4 s. Initial precursor inventories are the steady solution of the same spatial operator. A 10 pcm insertion is applied with all coefficients held constant for 2 s. The reference state is the matrix exponential of that operator applied to the initial state. The finest BDF2 relative power error is 2.6064e-8. The backward Euler error at the same step is 1.7750e-5."
        ),
        Paragraph(
            "The block solution is compared with a dense coupled matrix for one, four, and sixteen spatial cells. The comparison includes both first-order and second-order diagonal coefficients. The full state agrees within floating-point accuracy and the normalized algebraic residual is below 1e-13. This comparison verifies elimination and state ordering. The temporal experiment then verifies the recurrence across many accepted stages."
        ),
        Heading(2, "Thermal hydraulics"),
        Paragraph(
            "The Colebrook study covers Reynolds numbers from 1e4 to 1e7 and relative roughness values from zero to 0.01. The maximum absolute implicit residual is below 2e-13. Natural circulation is checked against a laminar analytical case and against the full pressure balance at several driving temperature differences. Both distributed and local losses use the converged velocity."
        ),
        Paragraph(
            "The thermal-resistance study varies one fluid film at a time while holding the wall resistance fixed. The resulting conductance follows the reciprocal sum of resistances. An integrated coastdown calculation confirms that flow-dependent films change during the transient. The internal thermal exchange residual remains below 1e-7 MW in the checked case. This quantity tests assembly of paired exchanges and source terms."
        ),
        relocation_table("vv_relocation_results"),
        Paragraph(
            "The relocation experiment holds temperature contrast and heat capacity constant and omits the plant exchange cap. It is a manufactured verification of the incremental transfer calculation. Exact scalar relaxation determines the cumulative drained fraction. The difference between successive fractions determines transferred mass. The resulting energy integral agrees with the analytical value over the full tested range of step lengths."
        ),
        Heading(2, "Interpretation of the evidence"),
        Paragraph(
            "The verification cases establish conservation identities, algebraic equivalence, temporal convergence, nonlinear residual accuracy, and correct incremental accounting for the stated models. They do not assign experimental uncertainty to empirical closures. Material uncertainty, correlation uncertainty, spatial approximation, temporal approximation, and coupling error are carried as separate concepts throughout the analysis. This separation supports a traceable interpretation of the application results."
        ),
    )
    return out


def benchmark_specifications() -> Appendix:
    out = Appendix("E", "Numerical Verification Specifications")
    out.add(
        Paragraph(
            "This appendix defines the controlled calculations used to verify the refined methods. Each specification states the mathematical problem, the independent reference, and the observable. Numerical controls are varied while the physical inputs remain fixed. The specifications can be reproduced without knowledge of the organization of the computational implementation."
        )
    )
    descriptions = [
        (
            "Closed-loop inventory",
            "Construct a directed closed path with positive cell transit times. Assign each outgoing inventory flux to the next cell, including the final return connection. Use positive group yields and decay constants. Normalize the total production weight to unity.",
            "Sum every column of the advection operator. Each sum must vanish within floating-point precision. At unit power, solve the stationary precursor equations and sum the inventories in each group. Compare with the delayed yield divided by generation time and decay constant.",
            "Changing cell volumes changes concentrations. It must not create or remove total inventory. This comparison is performed on inventories so that unequal cell volumes do not obscure the conservation identity.",
        ),
        (
            "Spatial retention",
            "Set total core and external transit times to 1.8 s each. Use unit importance in the core and zero importance in the external loop. Divide each physical region into one, two, four, eight, or sixteen equal cells. Preserve region volume, transit time, and integrated production during subdivision.",
            "Compute the importance-weighted stationary decay source for each group. Normalize it by the corresponding static-fuel delayed yield. Compare with the analytical plug-flow retention expression. Report the maximum absolute group error and the yield-weighted total.",
            "The cell model approaches plug flow as the number of cells increases. A comparison at fixed total transit time isolates artificial residence-time spreading. Groupwise error is retained because yield weighting can conceal a large error in a low-yield group.",
        ),
        (
            "Delayed-group condensation",
            "Partition the original delayed groups into the desired reduced set. Sum yields within each partition. Determine each condensed decay constant from the yield-weighted harmonic formula.",
            "Compare the sum of original and condensed yields. Then compare the sum of yield divided by decay constant. Both moments should agree within floating-point precision. Check that each condensed decay constant lies within the range of its contributing constants.",
            "These conditions establish preservation of total delayed yield and equilibrium inventory. They provide a reproducible reduction rule. Dynamic memory changes can be examined separately by comparing transient responses at a common spatial and temporal resolution.",
        ),
        (
            "Temporal kinetics",
            "Use six delayed groups and four transport cells. Assign two cells to the core and two to the external loop. Set both region transit times to 1.8 s, external importance to zero, and prompt generation time to 3.5e-4 s. Initialize at stationary unit power and apply a constant 10 pcm insertion.",
            "Form the complete constant kinetics matrix independently. Apply its matrix exponential over 2 s to the initial state. Integrate the same problem with backward Euler and BDF2 at steps of 0.2, 0.1, 0.05, 0.025, and 0.0125 s. Compare final power using relative error.",
            "The reference does not use either time-stepping recurrence. BDF2 begins with one backward Euler step. No thermal feedback, coefficient changes, event restart, or power cap is active in this experiment. The observed order therefore pertains to the kinetics subsystem under smooth fixed coefficients.",
        ),
        (
            "Block elimination",
            "Construct positive delayed-group data and a conservative advection matrix. Form the fully coupled power and precursor matrix. Select a finite history vector and a positive step length. Repeat for several spatial dimensions and for diagonal coefficients of one and three halves.",
            "Solve the full matrix with a general dense method. Solve the same system by group elimination and the scalar Schur complement. Compare every state entry and the norm of the residual obtained by substitution into the original matrix.",
            "Agreement verifies the production coupling, delayed-source coupling, cell ordering, group ordering, and Schur denominator. A final-power comparison alone would not detect all errors in the spatial precursor distribution.",
        ),
        (
            "Implicit friction",
            "Use a unit hydraulic diameter and prescribed relative roughness values of zero, 1e-5, 1e-3, and 0.01. Evaluate Reynolds numbers of 1e4, 1e5, 1e6, and 1e7. These points lie on the turbulent branch.",
            "Substitute each accepted Darcy factor into the original Colebrook relation. Record the absolute dimensionless residual. Calculate the Haaland initialization at the same inputs and report its signed percentage difference from the implicit solution.",
            "A small nonlinear residual establishes that the stated implicit equation has been solved. The difference between explicit and implicit factors characterizes an algebraic approximation. Neither quantity is a measurement of roughness uncertainty or empirical model error.",
        ),
        (
            "Natural circulation",
            "Prescribe fluid density, viscosity, buoyancy head, loop length, hydraulic diameter, and local loss coefficient. Begin with a low-head case that remains laminar. Then increase the driving temperature difference across several representative conditions.",
            "For the laminar case, compare velocity with the root of the linear Poiseuille term plus the quadratic local-loss term. For all cases, substitute the solved velocity into the complete pressure balance and record the remaining pressure residual.",
            "The independent substitution must use the final velocity to determine Reynolds number and friction. A friction factor evaluated at an arbitrary fraction of nominal forced flow would not verify the coupled root problem.",
        ),
        (
            "Thermal resistance",
            "Prescribe an exchanger area, two fluid-film coefficients, a wall thickness, and a wall conductivity. Construct the total series resistance. Scale either fluid film while holding the other film and the wall fixed.",
            "Compare the resulting conductance with the reciprocal resistance sum. As a film becomes very large, check approach to the resistance of the remaining film and wall. As a film becomes small, check that the total conductance approaches the small-film conductance.",
            "The two limiting cases identify incorrect scaling of wall resistance or omission of one fluid film. The integrated transient comparison then checks that the flow-dependent film changes are propagated to the thermal network.",
        ),
        (
            "Scalar relaxation",
            "Choose a finite initial state, a finite target, and a positive response time. Hold the target fixed. Integrate to a common final time using several step lengths, including steps longer than the time constant.",
            "Compare every sampled state with the analytical exponential solution. Check that the state remains between the initial value and target. Subdivide one interval and verify that consecutive exact updates reproduce one update over the combined interval.",
            "The composition property is a direct consequence of the exponential solution. It verifies the scalar relaxation independently of the rest of the plant equations. A moving target introduces coupling error that is outside this constant-target experiment.",
        ),
        (
            "Incremental relocation",
            "Use an initial drained fraction of zero, a reference mass of 1200 kg, a response time of 90 s, a heat capacity of 2000 J per kilogram per kelvin, and a fixed temperature contrast of 100 K. Integrate to 100 s with steps from 0.1 to 20 s. Disable the exchange cap only in this manufactured calculation.",
            "Sum the incremental mass and its associated sensible-energy exchange. Compare mass with the analytical drained fraction multiplied by reference mass. Compare energy with mass times heat capacity and temperature contrast.",
            "The transferred mass is a telescoping sum. Previously transferred material cannot contribute a second time. This case isolates mass-transfer bookkeeping from temperature feedback, changing material properties, external heat losses, and the plant exchange cap.",
        ),
        (
            "Thermal exchange balance",
            "Assemble a network with fixed positive thermal capacitances. Specify finite node temperatures and paired internal conductances. Include declared external sources and sinks. Evaluate all exchange terms at the same stage state.",
            "Sum the node energy rates. Internal conductance terms must cancel pairwise. The remainder must equal the sum of external heat inputs. Repeat after changing a conductance and after enabling the fuel-to-drain exchange.",
            "This identity checks source signs and internal accounting. A separate time-step study is required for the integrated temperature history. Reporting both quantities avoids equating exact assembly conservation with exact temporal integration.",
        ),
    ]
    for title, setup, reference, interpretation in descriptions:
        out.add(
            Heading(2, title),
            Heading(3, "Problem definition"),
            Paragraph(setup),
            Heading(3, "Reference and observable"),
            Paragraph(reference),
            Heading(3, "Interpretation"),
            Paragraph(interpretation),
        )
    return out


def benchmark_results() -> Appendix:
    out = Appendix("F", "Detailed Numerical Verification Results")
    rows = kinetics_temporal_results()
    out.add(
        Paragraph(
            "The results below use the controlled problems defined in Appendix E. Values are retained at sufficient precision to permit independent comparison. Error measures are stated in each caption. The numerical tables are recalculated from the governing model and its independent reference when the report is assembled."
        ),
        Heading(2, "Temporal convergence"),
        temporal_table("appF_temporal"),
    )
    order_rows = []
    for first, second in itertools.pairwise(rows):
        order_rows.append(
            [
                f"{first['dt_s']:.4f} to {second['dt_s']:.4f}",
                f"{math.log2(first['backward_euler_error'] / second['backward_euler_error']):.4f}",
                f"{math.log2(first['bdf2_error'] / second['bdf2_error']):.4f}",
            ]
        )
    out.add(
        table(
            "Observed orders from consecutive step halvings.",
            "appF_orders",
            ["Step pair (s)", "Backward Euler order", "BDF2 order"],
            order_rows,
            [3000, 3180, 3180],
        ),
        Paragraph(
            "The BDF2 order approaches two as the step decreases. The first pair reflects startup and the mixture of kinetic modes. The finest pair provides a direct estimate in the smaller-step range. Backward Euler approaches first order over the same sequence. Both methods converge toward the same independently calculated reference power."
        ),
        Heading(2, "Implicit wall friction"),
        friction_table("appF_friction"),
    )
    for roughness in [0.0, 1e-5, 1e-3, 0.01]:
        selected = [r for r in friction_results() if r["roughness"] == roughness]
        out.add(
            Heading(3, f"Relative roughness {roughness:g}"),
            table(
                "Colebrook residual and explicit initialization for the stated roughness.",
                f"appF_residual_{str(roughness).replace('.', '_')}",
                ["Reynolds number", "Haaland factor", "Colebrook residual"],
                [[f"{r['reynolds']:.0e}", f"{r['haaland_factor']:.9f}", f"{r['residual']:.4e}"] for r in selected],
                [3000, 3180, 3180],
            ),
        )
    out.add(
        Paragraph(
            "For a smooth wall, friction continues to decrease with Reynolds number. At larger relative roughness, the high-Reynolds-number values approach a rough-wall asymptote. The tabulated residuals show that both regimes are solved to the same nonlinear tolerance. The explicit initialization can lie on either side of the accepted value."
        ),
        Heading(2, "Incremental relocation"),
        relocation_table("appF_relocation"),
        Paragraph(
            "The identical reported totals across the step sequence arise from an exact scalar response and a conservative incremental sum. They are expected for this manufactured problem. The full thermal transient has changing temperatures and an exchange cap, so its temperature history is evaluated with a separate refinement study."
        ),
        Heading(2, "Separation of numerical error sources"),
        table(
            "Interpretation of the reported numerical measures.",
            "appF_error_sources",
            ["Measure", "Controlled approximation", "Physical quantities held fixed"],
            [
                ["Precursor retention error", "Spatial transport discretization", "Transit times, yields, decay constants, importance"],
                ["Final power error", "Kinetics time discretization", "Transport matrix, insertion, initial inventory"],
                ["Colebrook residual", "Nonlinear root accuracy", "Reynolds number and relative roughness"],
                ["Pressure-balance residual", "Natural-circulation root accuracy", "Driving head, geometry, material state"],
                ["Relocation mass error", "Incremental accounting", "Reference mass and drain response time"],
                ["Internal energy residual", "Network assembly", "Node temperatures and conductances"],
            ],
            [2600, 3160, 3600],
        ),
    )
    return out
