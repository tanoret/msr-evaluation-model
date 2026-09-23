"""Scientific derivations and reproducible numerical experiments for the refined solvers."""

from __future__ import annotations

from msr_em.report.content.model_results import friction_results, kinetics_temporal_results, relocation_results
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell


def table(caption, label, headers, rows, widths):
    return Table(
        caption=caption,
        label=label,
        header=[Cell(x) for x in headers],
        rows=[[Cell(str(x)) for x in row] for row in rows],
        column_widths=widths,
    )


def precursor_derivation(out: Chapter) -> None:
    out.add(
        Heading(2, "Conservative precursor transport and spatial refinement"),
        Paragraph(
            "The transported unknown is the precursor inventory in a control volume, normalized to rated power. This choice separates inventory conservation from the local concentration. Let a physical region be divided into cells. Each cell has a volume, a transit time, a fission production weight, and a neutron importance. The first two quantities determine transport. The last two determine production and the contribution of decay to the neutron population. These quantities have different physical roles and are specified separately."
        ),
        Equation(
            r"N_{g,j}=V_j c_{g,j},\qquad q_{j+1/2}=Q c_{g,j}",
            "refine_inventory",
            [
                (r"N_{g,j}", "normalized inventory of delayed group g in cell j"),
                (r"V_j", "cell volume in cubic metres"),
                (r"c_{g,j}", "inventory concentration"),
                ("Q", "volumetric flow rate in cubic metres per second"),
                (r"q_{j+1/2}", "upwind inventory flux leaving cell j"),
            ],
        ),
        Paragraph(
            "Integration of the local transport equation over a cell converts the divergence into a difference of interface fluxes. The outgoing flux is evaluated with the concentration in the upstream cell. This first-order upwind construction produces a one-way transport operator along the directed loop. The connection from the final external cell to the first core cell closes the circulation path. A closed path is essential because surviving precursors can pass through the core repeatedly."
        ),
        Equation(
            r"\frac{dN_{g,j}}{dt}=\frac{\beta_g}{\Lambda}s_jP-\lambda_gN_{g,j}+\frac{N_{g,j-1}}{\tau_{j-1}}-\frac{N_{g,j}}{\tau_j}",
            "refine_cell",
            [
                (r"\beta_g", "delayed yield of group g"),
                (r"\Lambda", "prompt generation time in seconds"),
                (r"s_j", "fraction of fission production assigned to cell j"),
                ("P", "power relative to rated power"),
                (r"\lambda_g", "decay constant in inverse seconds"),
                (r"\tau_j", "cell transit time, equal to cell volume divided by volumetric flow"),
            ],
        ),
        Paragraph(
            "The cell equation assumes a uniform concentration within each cell during the flux evaluation. Its spatial error can be reduced by subdivision. If a physical region is divided into m equal cells, each cell receives one mth of the region volume and one mth of its transit time. Core production is divided using the same volume fractions. Neutron importance is inherited from the physical region. The physical inventory, total transit time, and integrated production therefore remain fixed as the mesh is refined."
        ),
        Equation(
            r"\sum_j s_j=1,\qquad \mathbf{1}^{T}A=0",
            "refine_conserve",
            [
                (r"s_j", "normalized production weight"),
                ("A", "closed-loop inventory advection matrix in inverse seconds"),
                (r"\mathbf{1}", "vector whose entries are all unity"),
            ],
        ),
        Paragraph(
            "Every outgoing transport contribution appears as an incoming contribution in another cell. The columns of the advection matrix therefore sum to zero. Summing the cell equations eliminates advection exactly. The resulting total-inventory equation is independent of the number of cells. This is a stronger conservation requirement than agreement of the power response alone. A power trace can appear reasonable while precursor inventory drifts between regions."
        ),
        Equation(
            r"\frac{d}{dt}\sum_j N_{g,j}=\frac{\beta_g}{\Lambda}P-\lambda_g\sum_j N_{g,j}",
            "refine_total",
            [
                (r"N_{g,j}", "inventory of group g in cell j"),
                (r"\beta_g", "delayed yield"),
                (r"\Lambda", "prompt generation time"),
                ("P", "normalized power"),
                (r"\lambda_g", "group decay constant"),
            ],
        ),
        Paragraph(
            "At constant unit power, the total equilibrium inventory is the delayed yield divided by the product of generation time and decay constant. Circulation changes its spatial distribution. It also changes the fraction of decays that occur at locations with appreciable neutron importance. The total equilibrium inventory itself is preserved by closed-loop advection. This identity provides an analytical check for every decay group and every transport mesh."
        ),
        Equation(
            r"\sum_j N_{g,j}^{*}=\frac{\beta_g}{\Lambda\lambda_g},\qquad D_g=\lambda_g\mathbf{w}^{T}\mathbf{N}_g",
            "refine_equilibrium",
            [
                (r"N_{g,j}^{*}", "steady inventory at unit power"),
                (r"D_g", "importance-weighted delayed source"),
                (r"\mathbf{w}", "cell neutron-importance vector"),
                (r"\mathbf{N}_g", "vector of group inventories"),
            ],
        ),
        Paragraph(
            "The importance vector weights the contribution of precursor decay to the power amplitude. A unit weight in the core and a zero weight in the external loop defines a transparent verification case. A nonzero external weight can represent a prescribed effective contribution. Such a choice changes the neutron source without changing inventory conservation. The importance distribution is held fixed during the analytical mesh study so that only the spatial transport approximation changes."
        ),
        Heading(3, "Residence-time interpretation"),
        Paragraph(
            "A single well-mixed cell has an exponential residence-time distribution. A sequence of equal cells has an Erlang distribution. The mean transit time equals the sum of cell transit times. Its variance decreases in inverse proportion to the number of cells. Refinement therefore reduces the artificial spread of arrival times and approaches plug flow while retaining a small system of ordinary differential equations."
        ),
        Equation(
            r"\overline{t}=\tau,\qquad \sigma_t^2=\frac{\tau^2}{m}",
            "refine_residence",
            [
                (r"\overline{t}", "mean transit time through a region"),
                (r"\tau", "specified region transit time"),
                (r"\sigma_t^2", "residence-time variance"),
                ("m", "number of equal well-mixed cells in the region"),
            ],
        ),
        Paragraph(
            "This interpretation explains the transport mesh trend. Long-lived groups survive most of a circuit and respond mainly to the fraction of time spent in the core. Short-lived groups respond more strongly to the distribution of return times. A mesh study must therefore inspect groupwise retention as well as the yield-weighted total. A small total error can conceal errors of opposite sign among groups."
        ),
        Heading(3, "Moment-preserving condensation of delayed groups"),
        Paragraph(
            "When several delayed groups are condensed, two steady quantities can be retained exactly. The condensed delayed yield equals the sum of the original yields. The condensed equilibrium inventory equals the sum of the original equilibrium inventories. These conditions determine a yield-weighted harmonic decay constant. This construction is useful when comparing reduced kinetic descriptions at a common steady state."
        ),
        Equation(
            r"\beta_G=\sum_{g\in G}\beta_g,\qquad \lambda_G=\frac{\beta_G}{\sum_{g\in G}\beta_g/\lambda_g}",
            "refine_condense",
            [
                (r"\beta_G", "yield of a condensed group"),
                (r"\lambda_G", "decay constant of the condensed group"),
                ("G", "set of original groups included in the condensation"),
                (r"\beta_g,\lambda_g", "original delayed yield and decay constant"),
            ],
        ),
        Paragraph(
            "The condensed decay constant lies between the smallest and largest constants in its group when all yields are positive. The construction preserves the zero-frequency response associated with equilibrium inventory. A transient calculation with fewer groups still changes the shape of the delayed memory kernel. Group reduction is therefore examined at a fixed spatial mesh and fixed time step. Spatial refinement, temporal refinement, and group condensation are three separate numerical choices."
        ),
    )


def kinetics_derivation(out: Chapter) -> None:
    out.add(
        Heading(2, "Second-order implicit kinetics and block elimination"),
        Paragraph(
            "Power and all transported precursor groups are advanced together. With coefficients held fixed during one integration stage, their equations form a linear system. The coefficient matrix contains a scalar prompt term, one transport and decay block for each group, and the production and delayed-source couplings between power and those blocks. The shared power amplitude couples all groups even though one precursor group does not transform into another."
        ),
        Equation(
            r"\frac{d\mathbf{y}}{dt}=M\mathbf{y},\qquad \mathbf{y}=(P,\mathbf{N}_1,\ldots,\mathbf{N}_G)^T",
            "bdf_system",
            [
                (r"\mathbf{y}", "power and precursor state vector"),
                ("M", "frozen kinetics matrix in inverse seconds"),
                ("G", "number of delayed groups"),
                (r"\mathbf{N}_g", "inventory vector for group g"),
            ],
        ),
        Paragraph(
            "The default kinetics integrator uses the two-step backward differentiation formula, BDF2. Its derivative approximation follows by differentiating the quadratic polynomial through the current and two preceding solution times. The method is implicit because the kinetics source is evaluated at the new state. The coefficient formula below also permits a shorter step at a prescribed event time. A published stability analysis addresses variable-step BDF methods [@LiLiao22]."
        ),
        Equation(
            r"a_0\mathbf{y}_{n+1}-a_1\mathbf{y}_n-a_2\mathbf{y}_{n-1}=h_nM_{n+1}\mathbf{y}_{n+1}",
            "bdf_update",
            [
                (r"h_n", "current step length in seconds"),
                (r"a_0,a_1,a_2", "dimensionless differentiation coefficients"),
                (r"M_{n+1}", "kinetics matrix supplied to the implicit stage"),
                (r"\mathbf{y}_n", "accepted state at the preceding time"),
            ],
        ),
        Equation(
            r"r=\frac{h_n}{h_{n-1}},\qquad a_0=\frac{1+2r}{1+r},\qquad a_1=1+r,\qquad a_2=-\frac{r^2}{1+r}",
            "bdf_weights",
            [
                ("r", "ratio of consecutive step lengths"),
                (r"h_{n-1}", "previous accepted step length"),
                (r"a_0,a_1,a_2", "weights in the variable-step BDF2 equation"),
            ],
        ),
        Paragraph(
            "For equal steps the weights are three halves, two, and minus one half. The resulting derivative is exact for quadratic time histories. A smooth solution has a derivative truncation error proportional to the square of the step length. The first stage uses backward Euler because a second history state is not yet available. One backward Euler startup step has a local state error of second order, which is compatible with second-order global convergence on a smooth fixed interval."
        ),
        Equation(
            r"\left(a_0I-hM\right)\mathbf{y}_{n+1}=\mathbf{b},\qquad \mathbf{b}=a_1\mathbf{y}_n+a_2\mathbf{y}_{n-1}",
            "bdf_linear",
            [
                ("I", "identity matrix"),
                ("h", "current time step"),
                (r"\mathbf{b}", "history contribution to the new linear system"),
                ("M", "stage kinetics matrix"),
            ],
        ),
        Paragraph(
            "A direct solution of the complete matrix is mathematically valid but repeats work across uncoupled precursor groups. Exact block elimination uses the structure of the equations. The method first determines the response of each group to its history and to a unit new power amplitude. Substitution into the power equation then leaves one scalar equation. Recovering the group inventories completes the solve. All power-to-precursor and precursor-to-power couplings are retained."
        ),
        Equation(
            r"B_g=(a_0+h\lambda_g)I-hA,\qquad \mathbf{u}_g=B_g^{-1}\mathbf{b}_g",
            "schur_block",
            [
                (r"B_g", "implicit transport and decay matrix for group g"),
                ("A", "conservative precursor advection matrix"),
                (r"\mathbf{b}_g", "group portion of the history vector"),
                (r"\mathbf{u}_g", "group history response"),
            ],
        ),
        Equation(
            r"\mathbf{v}_g=B_g^{-1}\left(\frac{h\beta_g}{\Lambda}\mathbf{s}\right),\qquad \mathbf{N}_{g,n+1}=\mathbf{u}_g+\mathbf{v}_gP_{n+1}",
            "schur_response",
            [
                (r"\mathbf{v}_g", "precursor response to a unit new power amplitude"),
                (r"\mathbf{s}", "normalized production vector"),
                (r"\beta_g", "group delayed yield"),
                (r"\Lambda", "prompt generation time"),
            ],
        ),
        Paragraph(
            "The inverse notation denotes a linear solve. No explicit inverse matrix is formed. The two right-hand sides for a group are solved together. This permits reuse of the same matrix factorization for the history and power responses. Each group matrix has the number of spatial cells as its dimension. The full kinetics matrix has one plus the product of the numbers of groups and cells as its dimension."
        ),
        Equation(
            r"P_{n+1}=\frac{b_P+h\sum_g\lambda_g\mathbf{w}^{T}\mathbf{u}_g}{a_0-ha_P-h\sum_g\lambda_g\mathbf{w}^{T}\mathbf{v}_g}",
            "schur_power",
            [
                (r"b_P", "power entry of the history vector"),
                (r"a_P", "prompt coefficient in the power equation, in inverse seconds"),
                (r"\mathbf{w}", "neutron-importance vector"),
                (r"\mathbf{u}_g,\mathbf{v}_g", "group history and unit-power responses"),
            ],
        ),
        Paragraph(
            "The denominator is the scalar Schur complement. It includes the feedback of the newly produced precursors on the new power. Omitting that term would split the power and precursor updates and change the method. A singular or nonfinite denominator is treated as a failed solve. Numerical verification compares the block solution with an independently assembled dense system. The comparison is made for several mesh sizes and for both backward Euler and BDF2 diagonal coefficients."
        ),
        Heading(3, "Startup, discontinuities, and admissibility"),
        Paragraph(
            "BDF2 history assumes a smooth local trajectory. A scheduled reactivity change, a protective trip, or a change in fuel relocation can violate that assumption. History is restarted at these changes. A restart uses backward Euler for the next stage and then builds a new history from accepted states. Active drain relocation also uses restarts because it changes the interpretation of the precursor inventory between successive stages."
        ),
        Paragraph(
            "The accepted ratio of consecutive BDF2 steps lies between one quarter and two. A ratio outside this interval triggers a first-order restart. This bound is an operational choice for the present integration sequence. It avoids carrying an ill-conditioned history combination through a very short event-alignment step. The formula itself is still evaluated with the actual ratio whenever the history is retained."
        ),
        Paragraph(
            "Second-order multistep methods do not guarantee nonnegative solutions for every step length. After each BDF2 solve, power and precursor inventories are checked for finiteness and nonnegativity within a small floating-point tolerance. A failed admissibility check causes the stage to be repeated with backward Euler. The calculation records the number of these retries. Persistent negative or nonfinite states terminate the calculation with a numerical failure. This diagnostic separates an accepted physical trajectory from a failed algebraic stage."
        ),
        Paragraph(
            "The reactor kinetics stage is second order for smooth coefficients supplied consistently to that stage. The complete plant calculation advances thermal, hydraulic, chemistry, and control quantities sequentially. These exchanges introduce a separate coupling error. The temporal convergence experiment in this chapter therefore holds the kinetics coefficients constant and compares with an exact matrix exponential. It measures the kinetics discretization directly. Whole-plant time-step studies retain the complete coupling sequence and are reported separately."
        ),
        temporal_table("bdf_convergence"),
        Figure(
            "Temporal convergence of the coupled power and precursor equations against a matrix-exponential reference. All curves use the same four-cell transport operator and six delayed groups.",
            "bdf_convergence_figure",
            "Logarithmic power-error comparison for backward Euler and BDF2",
        ),
        Paragraph(
            "The observed error trend confirms the expected orders. Halving the step approximately halves the backward Euler error and reduces the BDF2 error by about a factor of four in the asymptotic range. The reference solution is independent of either time-stepping recurrence. The study fixes the spatial operator, initial inventory, total duration, and reactivity insertion. The reduction is therefore attributable to temporal integration rather than a change in physical inputs."
        ),
    )


def temporal_table(label):
    rows = kinetics_temporal_results()
    return table(
        "Power error at 2 s for a constant 10 pcm insertion. The reference power fraction is 1.04612328653.",
        label,
        ["Step (s)", "Backward Euler error", "BDF2 error", "Error ratio"],
        [
            [
                f"{r['dt_s']:.4f}",
                f"{r['backward_euler_error']:.6e}",
                f"{r['bdf2_error']:.6e}",
                f"{r['backward_euler_error'] / r['bdf2_error']:.1f}",
            ]
            for r in rows
        ],
        [1560, 2600, 2600, 2600],
    )


def hydraulic_derivation(out: Chapter) -> None:
    out.add(
        Heading(2, "Implicit wall-friction closure"),
        Paragraph(
            "The turbulent hydraulic resistance is obtained from the implicit Colebrook relation [@Colebrook39]. The inputs are Reynolds number and relative wall roughness. Solving the relation removes the approximation error of an explicit friction estimate. The hydraulic calculation uses the resulting Darcy friction factor in both the reported pressure loss and the natural-circulation pressure balance. The forced-convection heat-transfer correlation retains its own stated friction expression."
        ),
        Equation(
            r"\frac{1}{\sqrt{f}}=-2\log_{10}\left(\frac{\epsilon}{3.7D}+\frac{2.51}{\mathrm{Re}\sqrt{f}}\right)",
            "colebrook_implicit",
            [
                ("f", "Darcy friction factor"),
                (r"\epsilon", "absolute roughness"),
                ("D", "hydraulic diameter in the same length units as roughness"),
                (r"\mathrm{Re}", "Reynolds number"),
            ],
        ),
        Paragraph(
            "The transformed unknown is the reciprocal square root of the friction factor. It is positive and varies over a modest range in ordinary turbulent pipe flow. This transformation avoids iteration on a small friction factor and gives a residual with a positive analytical derivative. For positive Reynolds number and nonnegative roughness, the residual is strictly increasing. A bracketed root is therefore unique."
        ),
        Equation(
            r"x=f^{-1/2},\qquad F(x)=x+2\log_{10}(a+bx),\qquad a=\frac{\epsilon}{3.7D},\quad b=\frac{2.51}{\mathrm{Re}}",
            "colebrook_residual",
            [
                ("x", "transformed friction unknown"),
                ("F", "dimensionless Colebrook residual"),
                ("a", "roughness contribution"),
                ("b", "viscous contribution coefficient"),
            ],
        ),
        Equation(
            r"F'(x)=1+\frac{2b}{\ln(10)(a+bx)},\qquad x_{k+1}=x_k-\frac{F(x_k)}{F'(x_k)}",
            "colebrook_newton",
            [(r"F'", "derivative of the residual"), ("k", "nonlinear iteration index"), (r"x_k", "current transformed friction estimate")],
        ),
        Paragraph(
            "An explicit Haaland estimate supplies the initial value. Newton iteration then solves the Colebrook equation to a residual tolerance of 2e-13. The maximum number of Newton iterations is twelve. A bracketed root method provides a fallback if Newton iteration fails to converge. The final friction factor is obtained by squaring the reciprocal of the converged transformed unknown. Thus the explicit estimate affects initialization while the implicit residual determines the accepted friction factor."
        ),
        Heading(3, "Laminar and transitional flow"),
        Paragraph(
            "The laminar Darcy friction factor is 64 divided by Reynolds number. Between Reynolds numbers 2300 and 10000, a continuous linear blend connects the laminar factor and the turbulent factor. This interpolation is a declared transitional-flow closure. The Colebrook residual check applies to the turbulent branch. A blended transitional value is not expected to satisfy the pure turbulent equation."
        ),
        Equation(
            r"f=(1-\theta)\frac{64}{\mathrm{Re}}+\theta f_C,\qquad \theta=\frac{\mathrm{Re}-2300}{10000-2300}",
            "colebrook_transition",
            [
                ("f", "transitional Darcy friction factor"),
                (r"f_C", "Colebrook turbulent factor"),
                (r"\theta", "blend fraction within the specified transition interval"),
                (r"\mathrm{Re}", "Reynolds number between 2300 and 10000"),
            ],
        ),
        Paragraph(
            "At vanishing velocity, the friction factor itself diverges while the laminar pressure loss approaches zero linearly. The low-flow calculation therefore evaluates the pressure loss from its finite velocity form. Local losses remain quadratic in velocity. This formulation gives a continuous residual for a buoyancy-driven root solve and avoids dividing by a nearly zero Reynolds number."
        ),
        Heading(3, "Coupled pressure balance"),
        Paragraph(
            "Natural circulation is determined by balancing buoyancy head against distributed and local resistance. Density, viscosity, roughness, and geometry are fixed at the state supplied to the hydraulic stage. Trial velocity determines Reynolds number. Reynolds number determines friction. The residual is then evaluated with that same trial velocity. A root solve therefore enforces consistency among velocity, flow regime, friction factor, and pressure loss."
        ),
        Equation(
            r"R(v)=\Delta p_b-\left[f(v)\frac{L}{D}+K\right]\frac{\rho v^2}{2}",
            "hydraulic_root_detail",
            [
                (r"R(v)", "pressure-balance residual in pascals"),
                (r"\Delta p_b", "buoyancy driving pressure"),
                ("L", "equivalent flow length"),
                ("K", "total local loss coefficient"),
                (r"\rho", "mass density"),
                ("v", "trial bulk velocity"),
            ],
        ),
        Paragraph(
            "The no-flow lower bracket has zero hydraulic resistance. The upper bracket is expanded until resistance exceeds the driving head. A bracketed solve then locates the nonnegative root. Zero or adverse driving head returns zero forward natural circulation under the present directional model. The mass flow follows from density, flow area, and the root velocity. A prescribed fraction of nominal forced flow is no longer required to estimate the friction factor inside this balance."
        ),
        friction_table("colebrook_values"),
        Figure(
            "Darcy friction factors from the implicit Colebrook relation over four relative roughness values. The curves cover Reynolds numbers from ten thousand to ten million.",
            "colebrook_figure",
            "Colebrook friction curves at four relative roughness values",
        ),
        Paragraph(
            "The verification grid spans smooth and rough walls over three decades of turbulent Reynolds number. The largest absolute Colebrook residual is below 2e-13. This quantity measures the accuracy of the nonlinear solve. It does not represent the empirical uncertainty of the friction relation. The comparison with the explicit estimate reports a closure difference under identical hydraulic inputs."
        ),
    )


def friction_table(label):
    rows = friction_results()
    return table(
        "Implicit friction solutions and differences from the Haaland initialization.",
        label,
        ["Reynolds number", "Relative roughness", "Darcy factor", "Haaland difference (%)"],
        [[f"{r['reynolds']:.0e}", f"{r['roughness']:.0e}", f"{r['factor']:.7f}", f"{100 * r['relative_difference']:.4f}"] for r in rows],
        [2300, 2300, 2300, 2460],
    )


def relocation_derivation(out: Chapter) -> None:
    out.add(
        Heading(2, "Exact relaxation and incremental fuel relocation"),
        Paragraph(
            "Several reduced plant responses are represented by first-order relaxation toward a target. Examples are the approach of loop flow to its current hydraulic target and the opening response of a drain path. The target and time constant are frozen during a stage. Under this assumption, the scalar differential equation has a closed-form solution. Using that solution removes the time-discretization error of an explicit Euler relaxation step."
        ),
        Equation(
            r"\frac{dx}{dt}=\frac{x_{\mathrm{tar}}-x}{\tau},\qquad x_{n+1}=x_{\mathrm{tar}}+(x_n-x_{\mathrm{tar}})e^{-h/\tau}",
            "relax_exact",
            [
                ("x", "relaxing flow or relocation state"),
                (r"x_{\mathrm{tar}}", "target held fixed during the stage"),
                (r"\tau", "positive response time constant"),
                ("h", "stage duration"),
            ],
        ),
        Paragraph(
            "The exponential weight lies between zero and one for a nonnegative step. The updated value therefore lies between the old state and its target. This prevents numerical overshoot in the scalar relaxation even when the time step exceeds the response time. For a small ratio of step length to time constant, an accurate evaluation of one minus the exponential avoids cancellation. The same analytical expression is used at all ratios."
        ),
        Equation(
            r"x_{n+1}=x_n+(x_{\mathrm{tar}}-x_n)\left(1-e^{-h/\tau}\right)",
            "relax_increment",
            [
                (r"x_n", "accepted state at the start of the stage"),
                (r"x_{n+1}", "updated state"),
                (r"x_{\mathrm{tar}}", "stage target"),
                ("h", "nonnegative stage duration"),
                (r"\tau", "relaxation time"),
            ],
        ),
        Paragraph(
            "For draining, the state is the cumulative fraction of the reference fuel inventory transferred to the drain region. Its target is unity after drain actuation. The mass transferred during a stage depends on the increment of that cumulative fraction. Multiplying total inventory by the cumulative fraction and dividing by the current step would repeatedly count material that moved during earlier stages. The rate used in heat transfer is therefore constructed from the difference of consecutive fractions."
        ),
        Equation(
            r"\Delta m_n=M_0(d_{n+1}-d_n),\qquad \dot m_{d,n}=\frac{\Delta m_n}{h_n}",
            "drain_increment",
            [
                (r"M_0", "reference drainable fuel mass in kilograms"),
                (r"d_n", "cumulative drained fraction at the start of the stage"),
                (r"\Delta m_n", "mass transferred during the stage"),
                (r"\dot m_{d,n}", "stage-average relocation mass flow in kilograms per second"),
            ],
        ),
        Paragraph(
            "The incremental definition has a telescoping conservation identity. Summing transferred mass over all stages gives the reference mass multiplied by the net change in drained fraction. The identity is independent of the spacing of output times. It also holds when stages have different lengths. A constant-target manufactured case can therefore verify the update without a plant-specific thermal model."
        ),
        Equation(
            r"\sum_{n=0}^{N-1}\dot m_{d,n}h_n=M_0(d_N-d_0)",
            "drain_mass_sum",
            [
                ("N", "number of completed stages"),
                (r"d_0,d_N", "initial and final cumulative drained fractions"),
                (r"M_0", "reference fuel mass"),
                (r"h_n", "duration of stage n"),
            ],
        ),
        Paragraph(
            "The relocation heat-exchange term uses this average mass flow, the current salt heat capacity, and the positive temperature difference between the fuel and drain nodes. Equal and opposite terms are applied to the two nodes. This construction avoids creating net energy through an internal exchange. The network retains its prescribed node heat capacities during a run. Relocation here supplies a reduced inter-node exchange term; the node capacitances are not recomputed from a moving-boundary inventory."
        ),
        Equation(
            r"Q_{d,n}^{*}=\dot m_{d,n}c_p\max(T_f-T_d,0),\qquad Q_{d,n}=\min(Q_{d,n}^{*},0.35P_{\mathrm{rated}})",
            "drain_heat",
            [
                (r"Q_{d,n}^{*}", "uncapped relocation heat-transfer rate"),
                (r"Q_{d,n}", "applied relocation exchange rate"),
                (r"c_p", "specific heat capacity"),
                (r"T_f,T_d", "fuel and drain node temperatures"),
                (r"P_{\mathrm{rated}}", "rated thermal power in the same power units"),
            ],
        ),
        Paragraph(
            "The applied exchange is capped at 35 percent of rated thermal power in the reduced thermal network. The cap is part of the plant model and is held fixed in comparisons. The manufactured relocation experiment below deliberately evaluates the uncapped transfer at constant temperature contrast. Its exact energy integral can then be calculated analytically. Plant transients use the temperature-dependent and capped exchange stated above."
        ),
        Equation(
            r"E_d=M_0c_p\Delta T\left(1-e^{-t/\tau_d}\right)",
            "drain_energy_exact",
            [
                (r"E_d", "uncapped transferred energy for zero initial drained fraction"),
                (r"M_0", "reference drainable mass"),
                (r"c_p", "constant specific heat capacity"),
                (r"\Delta T", "constant positive temperature contrast"),
                (r"\tau_d", "drain response time"),
                ("t", "elapsed drain time"),
            ],
        ),
        relocation_table("relocation_results"),
        Figure(
            "Mass transferred by the exact drain relaxation at several time steps. Symbols are stage values and the solid curve is the analytical solution.",
            "relocation_figure",
            "Drain mass history compared with an analytical exponential",
        ),
        Paragraph(
            "The manufactured case uses a reference mass of 1200 kg, a heat capacity of 2000 J per kilogram per kelvin, a temperature contrast of 100 K, and a drain time constant of 90 s. After 100 s, the transferred mass is 804.968415 kg and the uncapped energy is 160.993683 MJ. The computed totals remain equal to these references over time steps from 0.1 to 20 s. The equality follows from exact relaxation and incremental accounting, rather than from a fitted correction."
        ),
        Heading(3, "Energy balance of the thermal network"),
        Paragraph(
            "Internal thermal links are assembled in opposing pairs. A positive transfer leaving one node enters the connected node with the same magnitude. For fixed node heat capacities, the sum of all internal exchanges is zero. Only reactor heat, decay heat, and transfers to external sinks change the total stored thermal energy. This cancellation is checked at each assembled network stage."
        ),
        Equation(
            r"E=\sum_i C_iT_i,\qquad \frac{dE}{dt}=\sum_i Q_i^{\mathrm{ext}}",
            "network_energy_detail",
            [
                ("E", "stored energy relative to the chosen temperature reference"),
                (r"C_i", "fixed thermal capacitance of node i"),
                (r"T_i", "node temperature"),
                (r"Q_i^{\mathrm{ext}}", "net external heat input to node i"),
            ],
        ),
        Paragraph(
            "A small network residual establishes consistency of source signs and internal transfers. It does not measure the accuracy of heat-transfer coefficients or the temporal error in the temperature history. These questions require separate comparisons. The report therefore presents pressure-root residuals, thermal exchange balances, kinetics convergence, and manufactured relocation totals as distinct results."
        ),
    )


def relocation_table(label):
    rows = relocation_results()
    return table(
        "Manufactured uncapped relocation at 100 s with constant temperature contrast.",
        label,
        ["Step (s)", "Transferred mass (kg)", "Computed energy (MJ)", "Analytical energy (MJ)"],
        [[f"{r['dt_s']:.1f}", f"{r['mass_kg']:.6f}", f"{r['energy_mj']:.6f}", f"{r['exact_energy_mj']:.6f}"] for r in rows],
        [1560, 2600, 2600, 2600],
    )
