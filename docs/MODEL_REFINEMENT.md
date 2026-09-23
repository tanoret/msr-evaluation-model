# Reactor model refinement

## Precursor transport

`KineticsConfig.transport_cells_per_region` divides each circulating physical region into
1 to 16 equal-volume cells. Each cell receives the same fraction of the region transit time.
The engineering preset uses 2 cells, review uses 4, and exploratory uses 1.
The drain tank remains outside the nominal circulating path.

Precursor states are normalized inventories. Advection transfers each cell's outflow to its
successor. The transport matrix has zero column sums. Fission production is distributed among
active core cells by salt volume. The equilibrium and transient calculations use the same mesh.
`Step3DesignBasis.precursor_cells` records cells and parent regions. Region history columns sum
all child inventories, preserving their meaning as resolution changes.

Delayed-group reduction supports 1, 2, 3, and 6 groups. A condensed group has total yield
`sum(beta)` and decay constant `sum(beta) / sum(beta/lambda)`. This preserves equilibrium
precursor inventory and the leading delayed term in the low-frequency inhour expansion.
The six-group source cannot supply an independent eight-group model, so that request now fails validation.

The first transient row is the initial state. Integration stops at event and output boundaries.
The final partial interval reaches the requested end time. Spatial refinement and the internal
time step remain separate controls. Backward Euler is first order in time.

## Hydraulic balance

Natural circulation solves buoyancy equal to distributed friction plus local losses.
The friction factor is reevaluated at each trial velocity. A bracket expands from zero velocity
until it encloses the root. SciPy's Brent solver uses an absolute velocity tolerance of 1e-13 m/s
and a relative tolerance of 1e-12. Zero driving head returns zero flow.

The laminar loss is evaluated as `32 mu L v / D²`, including its continuous zero-flow limit.
`HydraulicLoopSpec.local_loss_coefficient` defaults to 2.5. Both local and distributed losses
appear in the pressure balance and the reported pressure drop. Friction and pressure-loss
multipliers scale resistance. Roughness controls change the run's copied basis, preserving the input.

## Thermal coupling

Heat-transfer areas and wall geometry remain fixed during a transient. Fluid films update from
current properties, Reynolds number, and the existing mixed-convection correlation. Each film
is scaled relative to its corresponding loop's reference state. The sized surface film values,
area, and wall conduction path determine the resulting series resistance.

The primary exchanger updates both primary and intermediate films. The intermediate exchanger
updates intermediate and balance-of-plant films. The sink updates its fluid-side film. Salt-to-solid
paths update the salt film. Fouling and availability factors are applied after assembling the
resistance network. Equal and opposite internal heat flows retain network energy conservation.

New `regime_history` fields include:

- `primary_ua_mw_per_k`, `intermediate_ua_mw_per_k`, and `sink_ua_mw_per_k`
- `primary_film_ratio`, `intermediate_film_ratio`, and `secondary_film_ratio`
- `primary_local_pressure_drop_bar` and `primary_distributed_pressure_drop_bar`

## Numerical evidence

The analytical precursor test uses equal 1.8 s core and external transit times with zero external
importance. One to sixteen cells per region reduces maximum group-retention error from 0.12957
to 0.01250. The analytical effective yield is 346.285 pcm; the sixteen-cell result is 349.768 pcm.

The natural-circulation solver agrees with the analytical laminar solution to a relative tolerance
of 1e-10. The reference temperature-difference sweep closes total pressure balance with a maximum
relative residual below 7e-13. Film tests check each resistance independently and the wall-conduction
upper bound. An integrated coastdown checks an energy residual below 1e-7 MW.

These are numerical and analytical verification results. Experimental plant accuracy requires a
separate comparison with measured cases and specified geometry.

```bash
PYTHONPATH=src python -m pytest tests/test_model_refinement.py tests/test_step3_analysis.py tests/test_step4_analysis.py -q
PYTHONPATH=src python -m msr_em.cli report -o report/out/MSR_EM_Technical_Report_Final.docx
```

The report generates its comparison tables from `report/content/model_results.py` and its figures
from `report/figures.py`. The CAD chapter includes all four inventory levels at 24 circumferential
segments. All graphics are generated from model data and geometry.

## Second refinement pass

`KineticsConfig.time_integrator` now defaults to `bdf2`. The previous `backward_euler`
choice remains available in the kinetics page. Variable-step BDF2 uses the actual consecutive
step ratio. Startup, event boundaries, and discontinuous trip or drain changes restart the
history. Ratios outside [0.25, 2] also restart. A nonpositive BDF2 result is retried with backward
Euler; the output records `kinetics_positivity_restarts`. A failed retry raises an explicit error.
This is a second-order kinetics stage. Sequential coupling to the rest of the plant still has
its own temporal error.

`numerics/precursor.py` solves each implicit group block with two right-hand sides and closes
the power equation through its exact scalar Schur complement. It retains all power and precursor
coupling and avoids factorizing the entire group-by-cell matrix. The independent dense comparison
checks the complete state and residual at multiple spatial dimensions.

Turbulent hydraulic friction now solves Colebrook in the variable `x = 1/sqrt(f)`. Newton iteration
uses the analytical derivative, a Haaland initial guess, and a bracketed fallback. The residual
tolerance is 2e-13. The laminar branch and the continuous transitional blend are retained. The
Gnielinski heat-transfer expression retains its separately specified friction approximation.

The thermal-hydraulic engine uses exact frozen-target exponential updates for loop-flow relaxation
and the cumulative drained fraction. The drain mass-flow rate uses the change in fraction during
the current stage. Previously, cumulative transferred inventory was counted again in every stage.
The paired heat exchange retains the existing 35 percent rated-power cap. Node heat capacities
remain fixed; this change does not introduce a moving-inventory enthalpy model.

The constant-coefficient kinetics case has a reference final power of 1.04612328653 at 2 s.
At a 0.0125 s step, backward Euler relative error is 1.774982e-5 and BDF2 error is 2.606423e-8.
The 16-point Colebrook grid has a maximum residual of 1.51e-13. A manufactured uncapped relocation
case transfers 804.968415 kg and 160.993683 MJ after 100 s, independently of step size over 0.1 to 20 s.

The scientific report now derives the finite-volume balance, residence-time moments, group
condensation, variable-step recurrence, Schur elimination, friction residual, and incremental
relocation identities. Verification appendices describe reproducible mathematical cases instead
of source paths and test identifiers. A document-content check rejects local implementation paths.

After rendering the report to PDF and extracting its page text with Poppler, the editable contents
and figure-list fields can be populated without changing the equations or other document content:

```bash
python scripts/cache_report_listings.py report/out/MSR_EM_Technical_Report_Final.docx /path/to/rendered-page-text.txt
```

Render the document again after this step. The body restarts its page numbering after the front
matter, so the populated listings do not move the printed page references in the body. Repeating
the listing update replaces the cached field result. It preserves the live Word field instructions.
