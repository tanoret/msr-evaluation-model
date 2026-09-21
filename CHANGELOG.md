# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Entries describe what changed and, for physics, what the number was before and after. A changelog
entry is not evidence — the `STATUS.md` row and its test are.

## [Unreleased]

### Added — a V&V evidence format, and two corrected status rows

- `msr_em.vv`: `BenchmarkRecord` / `BenchmarkStatus` plus a matrix renderer. A reference value nobody
  confirmed transcribing cannot produce a passing case however well the numbers agree
  (`transcription_confirmed` gates `BenchmarkStatus`), and the pass/fail decision is reconstructible
  from the stored JSON without rerunning the test that wrote it. **Zero records are populated**:
  `load_records()` returns an empty list, so `STATUS.md` still marks validation against MSRE / ARE ❌.
  Transcribing a measurement is a cited-data task, not a code task.
- Corrected "Verification against analytical solutions" from ❌ to 🟡. It contradicted the ✅ benchmark
  rows P3 added; the integrators *are* verified against closed-form solutions, but only the
  integrators are, and no engine output is.
- `q_graphite_vessel` in `step4_engine` was computed and discarded while its two sibling fluxes were
  reported. It now appears in the energy history as `q_graphite_vessel_mw`.

### Added — P8 parametric solid geometry and STEP / STL export

- `msr_em.cad`: `primitives` (refinable tessellation, watertight-shell and Euler-characteristic
  validation), `geometry` (dimensions derived from the component spec — bore from
  `nominal_flow_kg_s` and the cited salt density, wall thickness from `design_pressure_bar_g`),
  `assembly` (primary loop laid out in flow order, all 17 interfaces routed as polylines whose
  endpoints coincide with the ports they claim), `export_step` (ISO 10303-21 / AP242) and
  `export_stl` (binary and ASCII).
- The STEP writer validates referential closure *before* writing: 53 solids and 175 513 entities on
  the default plant, with a corruption-detection test proving the validator is not vacuous.
- Honest limits, recorded as 🟡 rather than ✅: the B-rep is faceted planar over `POLY_LOOP`, not
  analytic NURBS, so a strict AP242 `advanced_face` checker will flag it; 63 of 85 dimensions on the
  default plant are still prefixed `assumed_`; there is no boolean modeller, so nozzles are ports
  rather than penetrations; and layout is by azimuth on a ring, not a clearance optimiser.
- `msr_em.cad.*` added to the mypy strict override list.

### Added — P7 IEC 61882 HAZOP and NEI 18-04 licensing-basis events

- `msr_em.hazop`: a guideword × parameter matrix with applicability rules, nodes derived from the
  P6 plant topology rather than hand-written, and 482 deviations on the default scope each carrying
  a non-empty basis. A coverage report names the 4 uncovered components and the rule tables that are
  never reached, so the matrix cannot claim completeness it does not have.
- The NEI 18-04 classifier is built and exercised but classifies **nothing** on real data: every
  `ScenarioSpec` has `frequency_per_year=None` and NEI 18-04 assigns the class *from* the frequency,
  so all 482 deviations return "unclassified — no cited frequency". Declared scenario tags are
  reported separately through `declared_class()` and never presented as computed. Both directions are
  tested (`test_no_registry_scenario_can_be_classified` and
  `test_classify_does_return_a_class_when_a_sourced_frequency_exists`).
- F-C curve evaluation is **absent**, not partial: no NEI 18-04 anchor point has been transcribed, so
  no frequency band carries a dose target and `evaluate()` returns `(None, reason)` on every input.
  This is the one open entry in the defect ledger; transcribing the anchors turns it XPASS.

### Fixed — P5 magic calibration factors, and a reference state that was not a steady state

- **The nominal full-power state is now a fixed point of the model.** The primary and sink
  conductances in `step3_engine._update_thermal` were tuned literals (`0.018·P_MW`, `0.015·P_MW`) set
  independently of the nominal temperatures, and nothing checked that the state the transient starts
  from was a steady state. It was not: at the initial state they removed 504 MW from a 400 MW core,
  so the fuel cooled 610 → 256 °C *while making rated power*, and because the fuel temperature
  coefficient is negative that cooldown was a positive reactivity insertion. `UA` is now derived as
  `P_rated / ΔT_nominal`, and the nominal temperatures — previously bare literals repeated in four
  places — come from one `_nominal_temperatures` source that the feedback terms also read.
- **A planned load-follow now follows the load.** An 80 % demand settled at 124 % and anything above
  90 % tripped on overpower. With the heat balance closed, integral action with anti-windup added to
  the rod controller, and the uncalibrated open-loop rod feedforward removed, demands of 50 / 80 /
  100 % all settle within 0.02 of target with no trip. Removing the feedforward was measured, not
  assumed: it worsened the approach undershoot from 0.450 to 0.108 at a 50 % demand once the loop
  closed the position itself.
- Circulating β_eff is derived rather than fitted. The literals 0.55 / 0.75 / 0.45 are replaced by
  the steady state of the region-resolved precursor balance `(λ_i I − A) C_i = β_i/Λ` over the six
  loop regions, importance-weighted; the result is 0.688 of static, inside the 0.61–0.83 MSRE band
  (ORNL-TM-1647, ORNL-TM-4189). The same solve supplies the initial precursor field, which is what
  makes an undisturbed steady state stationary: the old field over-predicted the delayed source by
  62 % and put the default case at a quasi-equilibrium power of 1.391.
- A dead statement in `step4_engine` (`10.0 * basis.nominal_power_mwth`, computed and discarded) meant
  the structure node was updated with no capacity divisor. Restored.

### Fixed — P4 reported fidelity

- `keff` is `None` when no transport is solved, instead of `1/(1 − ρ·1e-5)` with `ρ ≡ 0` — an
  algebraic identity that evaluated to exactly 1.0 for every input and was displayed as a criticality
  result. All four consumers render "not solved".
- `_state_uncertainty_pcm` is deleted. It returned `max(4.0, 1.1e5/√N)`: a Monte Carlo sampling
  standard deviation for a deterministic table lookup, which shrank as the user raised a particle
  count that nothing consumed.
- `engine_used` is the literal name of what produced the numbers (`surrogate_branch_library`), not
  `"openmc"` selected by `find_spec("openmc")`. Importability is not execution; a user with OpenMC
  installed previously saw surrogate numbers labelled as transport results. The claim that was
  implied is now carried explicitly by `transport_solved`.

### Fixed — P3 stable integration

- `msr_em.numerics`: `solve_point_kinetics` (Radau with an analytic Jacobian) and
  `solve_lumped_thermal` (backward Euler). Verified against the inhour equation from +300 to
  −5000 pcm, the prompt-jump ratio `β/(β−ρ)`, and the two-node analytic exponential.
- `_cap_temp_step` is deleted, and with it the 0.012 factor on the salt node capacities that it
  existed to hide. The clip was 3–5 °C/s against a core whose true adiabatic heat-up at rated power
  is 0.67 °C/s, so *every* transient ran into it and the reported trace was the clip's shape rather
  than the reactor's. Node capacities are now mass × cp: the core is 596 MJ/°C from its own
  inventory, not 7.15.
- Step 3 integrates power and precursors together in one backward-Euler step over the coupled
  37-unknown system (1 + 6 groups × 6 regions), replacing forward Euler at dt = 0.05 s against a
  Λ = 3.5e-4 s prompt time constant.
- Energy closure is enforced rather than computed and ignored. Internal conductances enter the
  assembled matrix antisymmetrically and cancel identically in the nodal sum: peak imbalance
  1.7e-10 MW against 400 MW rated, which is round-off.

### Fixed — P2 heat-transfer correlations

- Decay heat follows a seven-group exponential sum fitted to ANSI/ANS-5.1 anchors, with no constant
  floor: 0.44 % at one day, against a former 1.2 % that persisted to 1e6 s and meant a shutdown case
  never cooled.
- Nusselt is continuous through transition: laminar `Nu = 4.36` blended into Gnielinski across
  2300 ≤ Re ≤ 1e4, removing a >3× discontinuity at Re = 2300.
- Friction factor is Haaland (1983) at both call sites, so the entered surface roughness changes the
  answer. It previously did not: the fit was smooth-pipe Blasius.
- Natural convection is Churchill–Chu (1975), applying the Pr correction once to `Ra = Gr·Pr`. The
  previous `0.13·(Ra·Pr)^(1/3)` counted it twice.
- `UA` is assembled from a series resistance network over a named `HeatTransferSurface` with an area
  and an `area_source`, replacing `UA = 0.030·P_MW` — a conductance proportional to a power, which is
  dimensionally impossible.

### Added — P1 the cited-properties layer

- `msr_em.properties`: `UncertainValue`, a citation registry, and per-material YAML with a
  `T_range_k` validity window and a σ on **every** correlation, asserted over the whole catalogue
  rather than on a hand-picked salt. `UncertainValue` refuses to construct a σ without a `source`, so
  the P4 fabricated-error-bar pattern is prohibited at the type level. Extrapolation raises
  `PropertyRangeWarning`, promoted to an error under pytest by `filterwarnings`.
- Salt cp has one source of truth. It previously disagreed three ways — 1.9 / 1.8 / 1.65 kJ/kg-K
  across `step4_engine`, `synthesis` and `step3_openmc` — so the plant the user designed, the plant
  thermal-hydraulics analysed, and the plant OpenMC was given a deck for had three different heat
  capacities.
- Graphite cp is Butland–Maddison (1973) at the node temperature: 1.8 kJ/kg-K at 650 °C, not the
  710 J/kg-K room-temperature value, which was 2.4× low.
- Hastelloy N modulus is a Haynes H-2052 fit (188.8 → 172.4 GPa over 800–1050 K) and the allowable
  stress is ORNL/TM-5920 (123.6 → 104.1 MPa), replacing a constant 180 GPa and a hardcoded
  110 / 95 MPa. The alloy is **not** ASME III-5 Class A code-qualified and the returned `method` says
  so, which is why that row is 🟡 and not ✅.
- Prandtl is no longer clamped to a 0.7 air-like floor before entering Gnielinski.

### Added — P6 one scenario library, and a traversable plant graph

- `msr_em.scenarios`: one `ScenarioSpec` / `ScenarioRegistry` replacing the three hardcoded scenario
  libraries (`simulation.SCENARIO_DESCRIPTIONS` 7 ids, `step3_engine.SCENARIO_LIBRARY` 16,
  `step4_engine.SCENARIO_LIBRARY` 12). The three had already drifted on the family of
  `planned_load_follow` and `heat_exchanger_tube_leak` and on the category of `station_blackout`, which
  changed *which scenarios an engine offered* depending on which engine asked. All three now read the
  registry; the engine counts are unchanged at 7 / 16 / 12 and no scenario was dropped or invented.
- Two corrections the unification forced. `category` is now restricted to the four NEI 18-04 event
  classes taken from `msr_scope_v1.catalogs.EVENT_CATEGORIES`; the engines' fifth value `"external"`
  was a sentinel meaning "offer regardless of scope selections", which conflated how an event is
  *initiated* with how *likely* it is, and is now the separate `externally_initiated` flag.
  `frequency_per_year` requires a non-empty `frequency_source`, so the `1.1e5/√N` pattern cannot be
  reproduced for event frequencies; no shipped spec asserts a frequency, because populating them is a
  cited-data task.
- `msr_em.topology.TopologyBuilder` / `PlantTopology`: a validated `networkx` graph over
  `PlantDesignPackage`, with `primary_loop_cycle()`, `primary_loop_flow_order()`,
  `system_boundary_interfaces()`, `connected_components()` and one `require_valid()` call. This is the
  substrate P7 seeds HAZOP nodes from.
- Referential-integrity validation on `PlantDesignPackage` itself: duplicate component or interface
  tags, self-loops, and interface endpoints that resolve to no component are now rejected at
  construction rather than discovered by a renderer.
- `tests/test_scenario_registry.py` (36 tests) and a rewritten `tests/test_topology_integrity.py`
  (40 tests, including a 60-combination design-variant sweep).

### Fixed — P6

- Topology completion in `synthesis.py`. Measured on the default scope, before → after:

  | `detail_level` | components | interfaces | orphans | dangling | islands | primary cycle |
  |---|---|---|---|---|---|---|
  | minimal | 17 | 10 → 17 | 41 % → 0 % | 0 | 1 | found |
  | standard | 55 | 12 → 57 | 80 % → 0 % | 1 → 0 | 1 | none → found |
  | detailed | 92 | 17 → 94 | 83 % → 0 % | 1 → 0 | 1 | none → found |
  | comprehensive | 249 | 22 → 251 | 91 % → 0 % | 1 → 0 | 1 | none → found |

  The component generators emitted components 4.5× faster than interfaces, so connectivity did not
  scale with detail level. Four passes now repair the dangling endpoint, renumber duplicate tags,
  close the primary salt loop in flow order (vessel → pump → hot leg → HX → cold leg, the MSRE
  pump-at-core-outlet arrangement the minimal level already produced), and connect the remainder
  within and then across systems.
- Every derived connection is marked `generated_estimate`, carries a basis note saying why it exists,
  and is recorded in `design_assumptions` — asserted by
  `test_derived_interfaces_declare_themselves_as_estimates`. Connectivity is now sound but *derived*,
  not sourced, and `STATUS.md` says so in a 🟡 row rather than claiming the interfaces are real.
- A renumbered duplicate tag records the rename in its own `BasisRecord.notes` and keeps its basis
  *status*: only its label changed, so it is exactly as well founded as it was.
- This is the root cause behind both `DEBUG_BIM_CONNECTIONS.md` ("skipped" 3D interfaces) and the
  fragile P&ID tag lookup at `diagram_svg.py:1363-1382`. Fixed at the source, not worked around.

### Added — P0 foundations and structural honesty

- `pyproject.toml` with a src layout, pinned dependency floors, `ruff`, `mypy` (strict on the
  modules where correctness is load-bearing), `pytest`, and `coverage` configuration.
  `pip install -e ".[dev]"` now works and is required.
- `STATUS.md`: the single authoritative claim surface, using the `montecarlo_gpu` legend
  (✅ unit / ✅ integration / ✅ benchmark / 🟡 partial / ⚪ unvalidated / ❌ absent) and its rule
  that **every ✅ names a CI-runnable test**.
- `msr_em.status` and `msr-em status-check`: parses `STATUS.md`, collects the pytest node ids cited
  by ✅ rows, runs them, and fails if any is missing, misnamed, skipped, or failing. A ✅ row may not
  cite the defect ledger; an ❌ row may cite only the defect ledger. Wired into CI as the
  `status-consistency` job and into `pre-commit`.
- `tests/test_known_defects.py`: the verified defects encoded as **strict** xfails asserting correct
  behaviour. Under `xfail_strict = true` a fix turns XPASS, which pytest reports as a failure,
  so a defect cannot be fixed silently.
- `tests/test_status_file.py`: enforces that every ledger xfail is strict, carries a reason, and
  names a source location; and that every `STATUS.md` ✅ cites a collectable test.
- `tests/test_packaging.py`: fails if any entry point mutates `sys.path` or places module-level
  imports after code.
- `msr_em.topology`: referential-integrity inspection of the component/interface graph
  (`dangling_endpoints`, `orphan_component_tags`, `orphan_fraction`). P6 extends it with
  `TopologyBuilder`.
- `tests/test_topology_integrity.py`: ratchets the measured orphan rate so the defect can shrink but
  never grow.
- `.github/workflows/ci.yml` (3.11/3.12 matrix: ruff → mypy → pytest → coverage gate, plus
  `status-consistency`, `known-defects`, and `app-smoke` jobs), `.pre-commit-config.yaml`,
  `codecov.yml`, `CONTRIBUTING.md`, `DEVELOPER_SETUP.md`, this file.

### Changed

- Removed the duplicated `sys.path.insert` block and every `# noqa: E402` suppression from all eight
  entry points (`app.py` and the seven `pages/*.py`) plus the test modules. The editable install
  replaces them.
- Migrated `tests/` from `unittest` to pytest. Session-scoped `default_scope` / `default_package`
  fixtures in `tests/conftest.py` replace the per-test `setUp` that dominated the old runtime.

### Documentation

- Moved eleven stale progress and fix-summary documents to `docs/archive/2026-cleanup/` with a
  `README.md` recording what they got wrong. The clearest case is `DEBUG_BIM_CONNECTIONS.md`, which
  reports skipped 3D interfaces as a rendering problem; the measured cause is that 80–91 % of
  synthesised components have no interface at all, and one interface (`L-300`) references a component
  tag (`OG-301`) that is never generated.
- Moved `ISA_SYMBOLS.md`, `QUICK_START.md`, and `QUICK_REFERENCE_GUIDE.md` to `docs/user/`.

### Defects recorded by P0

Measured against the default scope on 2026-09. Each entered the ledger as a strict xfail asserting
correct behaviour. **All thirteen have since been fixed** by P1–P5 above; the assertions were moved to
the test modules for the code they constrain and are recorded in `tests/test_known_defects.py`'s
`CLEARED` manifest, which resolves each destination by import so that relocating a test is
distinguishable from deleting it. The measurements are kept here because the *before* number is the
part a changelog is for.

| Defect | Location | Measured before the fix |
|---|---|---|
| `keff` is an algebraic identity | `step3_engine.py:376,397` | `keff == 1.0` exactly, for all inputs |
| Monte Carlo σ reported without Monte Carlo | `step3_engine.py:343-345,398` | `keff_sigma_pcm = 17.96` from `1.1e5/√N` |
| `engine_used` set by import check, not execution | `step3_engine.py:393-395` | OpenMC never runs |
| Graphite cp too low by 2.4× | `step4_engine.py:293` | 710 vs ~1700–1800 J/kg-K at 600–700 °C |
| Salt cp disagrees across three modules | `step4_engine.py:185`, `synthesis.py:127-133`, `step3_openmc.py:13-26` | 1.9 / 1.8 / 1.65 kJ/kg-K |
| Decay heat never decays | `step4_engine.py:576-578` | 1.2 % floor persists at 1e6 s |
| Nu discontinuous at transition | `step4_engine.py:588-593` | 4.36 → ~14 across Re = 2300 |
| Roughness defined but never consumed | `step4_engine.py:581-585` | smooth-pipe Blasius only |
| UA proportional to power | `step4_engine.py:427-433` | `UA = 0.030·P_MW`, dimensionally impossible |
| Pr double-counted in natural convection | `step4_engine.py:596-599` | `0.13·(Ra·Pr)^(1/3)`; Ra already contains Pr |
| Energy imbalance computed and ignored | `step4_engine.py:1021-1031` | no assertion on closure |
| Stiff ODEs on explicit Euler with dT/dt clipping | `step3_engine.py:740-741`, `step4_engine.py:956-972` | clipped to 3–5 °C/s |
| β_eff reduction from bare literals | `step3_engine.py:251-252` | 0.55 / 0.75 / 0.45, no source |

The component orphan rate and the dangling `L-300` → `OG-301` endpoint were also recorded here; both
were fixed in P6 and their ledger entries were promoted to real tests in
`tests/test_topology_integrity.py`.

## [0.2.0] — prior state

Initial model plus sensitivity-study capability. See `git log` for detail; the progress documents
from this period are archived under `docs/archive/2026-cleanup/` and should not be read as a
description of capability.
