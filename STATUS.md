# STATUS — what this platform actually does

This file is the **only** authoritative claim surface for this repository. It is machine-checked.

```bash
msr-em status-check      # run in CI as the `status-consistency` job
```

`status-check` parses the tables below, collects every pytest node id cited by a ✅ row, and runs
them. A ✅ whose test is missing, misnamed, skipped, or failing fails the build. **You cannot write
a ✅ here without a test.** That constraint is the point of the file.

Anything not listed below should be assumed absent.

---

## Legend

Adopted verbatim from `montecarlo_gpu/STATUS.md`.

| Symbol | Meaning |
|---|---|
| ✅ unit | Verified by a passing unit test named in the Evidence column |
| ✅ integration | Verified end-to-end across modules by a named passing test |
| ✅ benchmark | Reproduces a published experimental or analytical result within a stated tolerance |
| 🟡 partial | Implemented but known-incomplete; the gap is stated |
| ⚪ unvalidated | Runs and is self-consistent, but nothing external confirms the numbers |
| ❌ absent | Not implemented. Listed so its absence is not mistaken for presence |

The distinction between ⚪ and ✅ benchmark is the important one. Most of the physics in this
repository is ⚪ today: it executes, it is dimensionally consistent, and no published source has been
shown to agree with it.

---

## Scope capture (`msr_scope_v1`)

| Capability | Status | Evidence |
|---|---|---|
| ScopeV1 schema validates the default payload | ✅ unit | `tests/test_scope_models.py::test_default_scope_validates` |
| Fluoride salt requires a declared lithium basis | ✅ unit | `tests/test_scope_models.py::test_fluoride_requires_lithium_basis` |
| Load-follow requires a controls representation | ✅ unit | `tests/test_scope_models.py::test_load_follow_requires_controls` |
| Licensing context escalates evidence requirements | ✅ unit | `tests/test_scope_models.py::test_licensing_requires_stronger_evidence` |
| Scope rules cover all NEI 18-04 event categories | 🟡 partial | `aoo`/`dbe`/`bdbe` categories exist and gate scenarios, but no rule checks category coverage |

## Plant synthesis (`msr_em.synthesis`)

| Capability | Status | Evidence |
|---|---|---|
| Default scope yields an MSRR-like baseline architecture | ✅ unit | `tests/test_design_synthesis.py::test_default_scope_generates_expected_msrr_like_baseline` |
| Static-salt variant omits drain hardware | ✅ unit | `tests/test_design_synthesis.py::test_static_salt_design_omits_drain_hardware` |
| Component and interface tags are unique | ✅ unit | `tests/test_topology_integrity.py::test_component_tags_are_unique` |
| Interface endpoints resolve to real components | ✅ unit | `tests/test_topology_integrity.py::test_no_dangling_interface_endpoints` |
| Components are connected to the interface topology | ✅ unit | 0 % orphans at every detail level, down from 41–91 %. `tests/test_topology_integrity.py::test_components_are_connected_to_the_topology` |
| The interface graph is a single connected whole | ✅ unit | `tests/test_topology_integrity.py::test_the_graph_is_a_single_connected_whole` |
| The primary salt loop is a closed cycle in flow order | ✅ unit | Vessel → pump → hot leg → HX → cold leg. `tests/test_topology_integrity.py::test_the_primary_loop_is_a_closed_cycle` |
| The whole topology passes one validation call | ✅ unit | `tests/test_topology_integrity.py::test_the_whole_topology_validates` |
| Derived interfaces are marked as estimates, not facts | ✅ unit | `tests/test_topology_integrity.py::test_derived_interfaces_declare_themselves_as_estimates` |
| Interface routing is source-based rather than derived | 🟡 partial | The generator emits 10–22 interfaces; the rest are *derived* from component kind and system membership by the topology completion pass and are marked `generated_estimate`. Connectivity is sound but not sourced |
| Component sizing correlations are sourced | ⚪ unvalidated | Mass fits `2400·P^0.82` and loop length `18·P^0.28` have no citation |

## Material properties

| Capability | Status | Evidence |
|---|---|---|
| Single source of truth for material properties | ✅ unit | All engines resolve salt cp through `msr_em.properties.salt()`; the 1.9 / 1.8 / 1.65 kJ/kg-K three-way disagreement is gone. `tests/test_properties.py::test_salt_specific_heat_has_one_source_of_truth` |
| Graphite specific heat is physical | ✅ unit | Butland–Maddison (1973) evaluated at the node temperature: 1.8 kJ/kg-K at 650 °C, not the 710 J/kg-K room-temperature value. `tests/test_step4_analysis.py::test_graphite_node_specific_heat_is_physical` |
| Properties carry citations and validity ranges | ✅ unit | Every correlation in `properties/data/*.yaml` names a registered citation key, a `T_range_k` window and a σ, asserted over the whole catalogue. Extrapolation raises `PropertyRangeWarning`, promoted to an error by `filterwarnings` in `pyproject.toml`. `tests/test_properties.py::test_every_correlation_cites_a_registered_key`, `tests/test_properties.py::test_every_correlation_declares_a_validity_window`, `tests/test_properties.py::test_extrapolation_warns` |
| Temperature-dependent Hastelloy-N modulus | ✅ unit | Haynes H-2052 fit, 188.8 → 172.4 GPa over 800–1050 K. `tests/test_properties.py::test_hastelloy_n_modulus_and_allowable_stress_soften_with_temperature` |
| Allowable stress traceable to ASME BPVC III-5 | 🟡 partial | Temperature-dependent from ORNL/TM-5920 (123.6 → 104.1 MPa over 800–1050 K) instead of a hardcoded 110 / 95 MPa, but Hastelloy N is **not** ASME III-5 Class A code-qualified, so this is not a code allowable and the returned `method` says so. `tests/test_properties.py::test_hastelloy_n_modulus_and_allowable_stress_soften_with_temperature` |

## Neutronics (`msr_em.step3_engine`)

| Capability | Status | Evidence |
|---|---|---|
| Point-kinetics transient runs for the default scenario | ✅ unit | `tests/test_step3_analysis.py::test_default_planned_load_follow_runs` |
| Station blackout trips and opens the drain path | ✅ integration | `tests/test_step3_analysis.py::test_station_blackout_trips_and_exports` |
| Static-salt variant runs without circulating-fuel terms | ✅ unit | `tests/test_step3_analysis.py::test_static_salt_configuration_runs_without_flowing_fuel_requirement` |
| Export bundle contains the declared step-3 artifacts | ✅ integration | `tests/test_step3_analysis.py::test_station_blackout_trips_and_exports` |
| Emitted OpenMC deck is syntactically valid Python | ✅ unit | `tests/test_step3_analysis.py::test_default_planned_load_follow_runs` |
| Neutron transport is solved | ❌ absent | OpenMC is **never executed**; only an input-deck string is emitted. `StatePointSummary.transport_solved` is `False` on every path, so the absence is now machine-readable rather than implied |
| No fabricated `keff` is published | ✅ unit | `keff` is `None` when `transport_solved` is false, instead of the former `1/(1 − ρ·1e-5)` with `ρ ≡ 0`. All four consumers render "not solved". `tests/test_step3_analysis.py::test_no_fabricated_keff_is_published` |
| No Monte Carlo σ without Monte Carlo | ✅ unit | `_state_uncertainty_pcm` is deleted; `keff_sigma_pcm` is `None` rather than `1.1e5/√N` for a deterministic lookup. `tests/test_step3_analysis.py::test_no_monte_carlo_sigma_without_monte_carlo` |
| `engine_used` reflects what executed | ✅ unit | Reports `surrogate_branch_library`, the thing that produced the numbers, not `find_spec("openmc")`. `tests/test_step3_analysis.py::test_engine_used_reflects_what_executed` |
| Flux maps come from a transport solution | ❌ absent | Analytic shape `(1−r^1.8)^1.1·cos²(πζ/2)` — a shape assumption, not a solution |
| Circulating-precursor β_eff reduction is derived | ✅ unit | Equilibrium of the conservative transport-cell balance with volume-weighted core production and region importance. Engineering mode uses two cells per circulating region. `tests/test_step3_analysis.py::test_circulating_beta_reduction_is_derived_not_fitted`, `tests/test_model_refinement.py::test_precursor_mesh_preserves_volume_transit_time_and_inventory` |
| 6-group β/λ traced to an ENDF/B release | ❌ absent | Values present, evaluation not named |
| Temperature feedback coefficients sourced | ⚪ unvalidated | −3.8 / −1.4 pcm/°C, same order as MSRE but not traced to ORNL-TM-1647 |
| Point kinetics verified against the inhour equation | ✅ benchmark | `msr_em.numerics.solve_point_kinetics` (Radau, analytic Jacobian) reproduces the exact inhour period from +300 to −5000 pcm, recovers the prompt-jump ratio β/(β−ρ), and holds the equilibrium initial condition stationary. `tests/test_numerics.py::test_point_kinetics_reproduces_the_inhour_period`, `tests/test_numerics.py::test_prompt_jump_approximation_is_recovered`, `tests/test_numerics.py::test_equilibrium_initial_condition_is_stationary` |
| Transient power and precursors are solved together | ✅ unit | Coupled backward Euler over power and configurable precursor cells. Initial equilibrium, output time zero, and exact final time are checked. `tests/test_model_refinement.py::test_refined_equilibrium_is_the_initial_transient_state`, `tests/test_numerics.py::test_point_kinetics_reproduces_the_inhour_period` |
| Precursor transport spatial refinement | ✅ benchmark | Maximum group-retention error decreases from 0.12957 to 0.01250 for one to sixteen cells per region in the analytical equal-transit plug-flow case. `tests/test_model_refinement.py::test_precursor_retention_converges_to_analytical_plug_flow` |
| Delayed-group condensation preserves equilibrium inventory | ✅ unit | Yield-weighted harmonic decay constants preserve total beta and sum beta/lambda for 1, 2, 3, and 6 groups. `tests/test_model_refinement.py::test_group_condensation_preserves_yield_and_equilibrium_inventory` |
| The nominal full-power state is a steady state of the model | ✅ unit | The primary and sink conductances were tuned literals (`0.018·P_MW`, `0.015·P_MW`) set independently of the nominal temperatures, so at the starting state they removed 504 MW from a 400 MW core: the fuel cooled 610 → 256 °C *while making rated power*, and the negative temperature coefficient turned that cooldown into an overpower trip. `UA` is now derived as `P_rated / ΔT_nominal` from one `_nominal_temperatures` source, so full power at nominal temperatures balances identically. `tests/test_step3_analysis.py::test_nominal_full_power_state_is_a_fixed_point` |
| A planned load-follow settles at the demanded power | ✅ unit | An 80 % demand settled at 124 % and anything above 90 % tripped, because the spurious cooldown above fought an open-loop rod feedforward that was never calibrated against the model's own equilibrium. With the heat balance closed, the feedforward removed (measured: it worsened the approach undershoot from 0.450 to 0.108 at a 50 % demand) and integral action with anti-windup added to the rod controller, demands of 50 / 80 / 100 % all settle within 0.02 of target with no trip. `tests/test_step3_analysis.py::test_planned_load_follow_settles_at_the_demanded_power` |

## Thermal-hydraulics (`msr_em.step4_engine`)

| Capability | Status | Evidence |
|---|---|---|
| Default thermal transient runs and produces all histories | ✅ unit | `tests/test_step4_analysis.py::test_default_step4_runs` |
| Loss of forced circulation establishes natural circulation or drains | ✅ integration | `tests/test_step4_analysis.py::test_loss_of_forced_circulation_trips_and_establishes_natural_circulation` |
| Freeze-plug drain-down opens the drain for circulating fuel | ✅ integration | `tests/test_step4_analysis.py::test_freeze_plug_drain_down_opens_drain_for_circulating_fuel` |
| Static-salt variant runs with drain logic disabled | ✅ unit | `tests/test_step4_analysis.py::test_static_salt_configuration_runs_without_drain_logic` |
| Decay heat follows ANSI/ANS-5.1 | ✅ unit | Seven-group exponential sum fitted to ANSI/ANS-5.1 anchors, no constant floor: 0.44 % at 1 day against the former non-decaying 1.2 %. `tests/test_step4_analysis.py::test_decay_heat_decays` |
| Friction factor accounts for surface roughness | ✅ unit | Haaland (1983) consumes relative roughness at both call sites. `tests/test_step4_analysis.py::test_friction_factor_consumes_roughness` |
| Nusselt correlation is continuous through transition | ✅ unit | Laminar Nu = 4.36 blended into Gnielinski across 2300 ≤ Re ≤ 1e4; the >3× jump at Re = 2300 is gone. `tests/test_step4_analysis.py::test_nusselt_is_continuous_across_laminar_turbulent_transition` |
| Natural convection correlation is dimensionally correct | ✅ unit | Churchill–Chu (1975) applies the Pr correction once, to Ra = Gr·Pr. `tests/test_step4_analysis.py::test_natural_convection_does_not_double_count_prandtl` |
| UA derived from `h·A` | ✅ unit | Every `HeatTransferPath` carries a `HeatTransferSurface` with an area and an `area_source`; UA is assembled from a series resistance network, not `0.030·P_MW`. `tests/test_step4_analysis.py::test_ua_is_derived_from_a_named_surface_not_from_power` |
| State-dependent transient surface conductance | ✅ unit | Fluid films update at fixed area and wall geometry. Both film resistances and the wall limit are checked. `tests/test_model_refinement.py::test_dynamic_surface_respects_wall_resistance_and_each_film`, `tests/test_model_refinement.py::test_thermal_transient_records_dynamic_conductance_and_hydraulic_controls` |
| Natural circulation solves the pressure balance | ✅ benchmark | Brent root solve evaluates friction at the unknown velocity. Distributed and declared local losses are included. The laminar case matches the analytical Poiseuille solution. `tests/test_model_refinement.py::test_laminar_natural_circulation_matches_poiseuille_solution`, `tests/test_model_refinement.py::test_natural_circulation_closes_total_pressure_balance` |
| Energy conservation is enforced | ✅ unit | Internal conductances enter the assembled matrix antisymmetrically and cancel identically in the nodal sum: peak imbalance 1.7e-10 MW against 400 MW rated, which is round-off. `tests/test_step4_analysis.py::test_energy_closure_is_enforced` |
| Lumped-capacitance assumption is justified | ❌ absent | No Biot-number check. Node capacities are now real mass × cp, but nothing tests whether a single node per region is defensible |
| Prandtl number is not clamped | ✅ unit | Gnielinski is evaluated at the actual Pr instead of a floor at air-like values, so Nu keeps responding below Pr = 0.7. `tests/test_step4_analysis.py::test_prandtl_is_not_clamped_to_air_like_values` |
| Node thermal capacities are mass × cp | ✅ unit | The 0.012 factor on the salt nodes is removed: the core is 596 MJ/°C from its own inventory, not 7.15, giving an adiabatic heat-up of 0.67 °C/s at rated power rather than 55.9. `tests/test_step4_analysis.py::test_energy_closure_is_enforced` |
| Stiff network integration verified against an analytic solution | ✅ benchmark | `msr_em.numerics.solve_lumped_thermal` matches the two-node analytic exponential and conserves energy to round-off with no source. `tests/test_numerics.py::test_two_node_network_relaxes_to_the_analytic_exponential`, `tests/test_numerics.py::test_thermal_network_conserves_energy_without_a_source` |
| Transients integrated with a stable scheme | ✅ unit | Coupled backward-Euler step over all six thermal nodes. `_cap_temp_step` is deleted, and with it the 0.012 factor on the salt capacities that had made the core 83× too fast. `tests/test_step4_analysis.py::test_temperature_rate_limiters_are_gone` |

## Uncertainty quantification (`msr_em.sensitivity`)

| Capability | Status | Evidence |
|---|---|---|
| Latin hypercube sampling and SRC² decomposition | ⚪ unvalidated | Method is sound; it samples models that are themselves unvalidated |

## Visualisation and diagrams

| Capability | Status | Evidence |
|---|---|---|
| Plotly CAD, blueprint, network and controls figures build | ✅ unit | `tests/test_variant_and_plotly.py::test_cad_and_plotly_figures_build` |
| Step 3 and step 4 Plotly dashboards build | ✅ unit | `tests/test_variant_and_plotly.py::test_step3_and_step4_plotly_dashboards_build` |
| Variant profile and activation matrix build | ✅ unit | `tests/test_variant_and_plotly.py::test_variant_profile_and_activation_matrix` |
| PFD and P&ID SVG export | ✅ integration | `tests/test_simulation_and_exports.py::test_export_bundle_contains_expected_artifacts` |
| Deterministic diagram layout | ❌ absent | ~200 hardcoded coordinates; no layout algorithm |
| ISA-5.1 symbol library keyed by component kind | 🟡 partial | Balloon and valve helpers exist; dispatch is by tag-prefix string matching |
| Parametric solid geometry | 🟡 partial | `msr_em.cad.primitives`/`geometry`: refinable tessellation (cylinder volume error falls ≈4× per doubling of `segments`), watertight shells with the expected Euler characteristic, bore sized from `nominal_flow_kg_s` and the cited salt density, wall thickness from `design_pressure_bar_g`. 63 of 85 dimensions on the default plant are still prefixed `assumed_`, and there is no boolean modeller, so nozzles are ports rather than penetrations. `tests/test_cad_geometry.py::test_cylinder_volume_converges_under_refinement`, `tests/test_cad_geometry.py::test_dimensions_are_derived_from_the_component_spec`, `tests/test_cad_geometry.py::test_every_dimension_has_a_basis_and_assumptions_are_labelled` |
| STEP / STL / BREP export | 🟡 partial | `msr_em.cad.export_step` writes ISO 10303-21 declaring AP242, one `PRODUCT_DEFINITION` per component under one assembly, validated for referential closure before it is written. Faceted planar B-rep over `POLY_LOOP`, **not** analytic NURBS, so a strict AP242 `advanced_face` conformance checker will flag it. `export_stl` writes binary and ASCII STL. `tests/test_cad_geometry.py::test_step_file_is_referentially_closed`, `tests/test_cad_geometry.py::test_step_validator_detects_corruption`, `tests/test_cad_geometry.py::test_binary_stl_byte_layout_matches_the_specification` |
| Plant assembly with routed interfaces | 🟡 partial | Functional plant areas, nested reactor parts, below-grade drain cell, building cutaways, and orthogonal physical pipe routes checked against independent equipment envelopes. Containment covers the nuclear areas. Full solid and pipe-to-pipe interference checks remain open. `tests/test_plant_arrangement.py`, `tests/test_cad_geometry.py::test_pipe_runs_connect_the_ports_they_claim` |
| CAD workspace in Plant Designer | ✅ integration | Layout and CAD share assembly coordinates. The workspace provides building cutaways, reactor internal views, component isolation, filters, sections, nozzles, dimensions, routes, and clearances. All four detail levels and stale-filter transitions are exercised. Validated faceted STEP, STL, and a reproducible package include buildings, area bounds, and parent relationships. `tests/test_plant_arrangement.py::test_page_switches_all_detail_levels_and_discards_stale_filters`, `tests/test_cad_workspace.py` |
| BIM (IFC / COBie / BCF) | ❌ absent | The "BIM" view is Three.js r128 primitives from a CDN. It is 3D visualisation, not BIM |
| DEXPI P&ID export | ❌ absent | Not implemented |

## HAZOP and licensing basis events

| Capability | Status | Evidence |
|---|---|---|
| IEC 61882 guideword-driven HAZOP | ✅ unit | `msr_em.hazop`: guideword × parameter matrix with applicability rules, nodes derived from the package topology rather than hand-written, 482 deviations on the default scope each carrying a non-empty basis, and a coverage report naming the 4 uncovered components and the rule tables never reached. `tests/test_hazop.py::test_every_guideword_and_parameter_is_specified_and_reachable`, `tests/test_hazop.py::test_nodes_are_derived_from_the_topology_not_hand_written` |
| NEI 18-04 LBE classification and F-C evaluation | 🟡 partial | The classifier is built and exercised, but on real data it classifies **nothing**: every `ScenarioSpec` has `frequency_per_year=None`, and NEI 18-04 assigns the class *from* the frequency, so all 482 deviations return "unclassified — no cited frequency". Declared scenario tags are reported separately through `declared_class()` and never presented as computed. `tests/test_hazop.py::test_no_registry_scenario_can_be_classified`, `tests/test_hazop.py::test_classify_does_return_a_class_when_a_sourced_frequency_exists` |
| F-C curve evaluation | ❌ absent | No NEI 18-04 F-C anchor point has been transcribed, so no frequency band carries a dose target and `evaluate()` returns `(None, reason)` on every input — never `True` or `False`. The machinery exists; the cited data does not. `tests/test_known_defects.py::test_fc_curve_evaluation_reaches_a_verdict` |
| Simulation-linked (computed) consequences | ❌ absent | Consequences are rule-table prose. Nothing runs step 3 or step 4 to compute the consequence of a deviation |

## Simulation and exports

| Capability | Status | Evidence |
|---|---|---|
| Load-follow case runs without spurious trip | ✅ unit | `tests/test_simulation_and_exports.py::test_load_follow_case_runs_without_trip` |
| Manual trip opens the drain path | ✅ unit | `tests/test_simulation_and_exports.py::test_manual_trip_opens_drain_for_default_scope` |
| Export bundle contains the declared artifacts | ✅ integration | `tests/test_simulation_and_exports.py::test_export_bundle_contains_expected_artifacts` |
| Unified scenario registry | ✅ unit | `msr_em.scenarios.REGISTRY` holds 25 specs and is the single definition; the three formerly disagreeing hardcoded libraries in `step3_engine`, `step4_engine` and `simulation` are now read-only projections of it, and every identifier the old literals accepted is still accepted. `tests/test_scenario_registry.py::TestEnginesReadTheRegistry::test_engine_libraries_are_registry_projections`, `tests/test_scenario_registry.py::TestRegistry::test_ids_are_unique` |
| Run results are persisted | ❌ absent | `AnalysisEntry` is defined and never written anywhere |
| Reproducible run IDs from an input content hash | ❌ absent | Not implemented |

## Engineering infrastructure

| Capability | Status | Evidence |
|---|---|---|
| Installable package, no `sys.path` manipulation | ✅ unit | `tests/test_packaging.py::test_no_sys_path_manipulation_in_entry_points` |
| `STATUS.md` claims are machine-checked | ✅ unit | `tests/test_status_file.py::test_every_verified_row_names_an_existing_test` |
| Known defects are tracked as strict-xfail | ✅ unit | An open ledger entry must be `xfail(strict=True)` with a reason naming a source location, so a fix cannot land silently. A cleared entry is relocated to the test module for the code it constrains and recorded in the ledger's `CLEARED` manifest; the destination is resolved by import (so relocating and deleting are distinguishable) and must still be cited by a row here (so relocating cannot orphan the claim). `tests/test_status_file.py::test_open_defect_ledger_entries_are_strict`, `tests/test_status_file.py::test_every_cleared_defect_still_has_a_live_test`, `tests/test_status_file.py::test_every_cleared_defect_is_still_cited_by_a_status_row`, `tests/test_status_file.py::test_the_ledger_records_every_phase_that_claimed_a_fix` |
| Verification against analytical solutions | 🟡 partial | The two integrators are verified against closed-form solutions — the inhour equation, the prompt-jump ratio, and the two-node exponential — but only the integrators are. No engine output is verified against an analytic case, and there is no systematic benchmark suite. `tests/test_numerics.py::test_point_kinetics_reproduces_the_inhour_period`, `tests/test_numerics.py::test_two_node_network_relaxes_to_the_analytic_exponential`, `tests/test_numerics.py::test_thermal_network_reaches_the_source_balanced_steady_state` |
| A V&V evidence format that refuses to overstate | ✅ unit | `msr_em.vv`: a `BenchmarkRecord` cannot yield a passing status against a reference value nobody confirmed transcribing, however well the numbers agree, and the pass/fail decision is reconstructible from the stored record without rerunning the test that wrote it. `tests/test_vv_records.py::TestTranscriptionGate::test_perfect_agreement_on_an_unconfirmed_reference_does_not_pass`, `tests/test_vv_records.py::TestTranscriptionGate::test_a_passing_status_cannot_be_constructed_directly_without_confirmation` |
| Validation against MSRE / ARE | ❌ absent | The matrix machinery above exists and is tested; **zero records are populated**, so `load_records()` returns an empty list and `summarise()` reports 0 validation cases. Transcribing an MSRE or ARE measurement is a cited-data task, not a code task |
| Requirements traceability matrix | ❌ absent | Not implemented |

---

## Honest summary

The scaffolding works and is tested: scope capture, plant synthesis, export bundles, and the
visualisation layer all run and are exercised by CI.

The **physics is not validated**. A set of defects that made the numbers indefensible has been
cleared: `keff` is no longer an algebraic identity, decay heat decays, UA is assembled from a named
surface rather than scaled from power, and both transients are integrated with implicit schemes that
are verified against closed-form solutions. What remains is the harder problem. Neutron transport is
still never solved, no engine output is compared against a published measurement, and the validation
matrix holds zero records. Do not use the numbers this platform produces for any engineering or
regulatory purpose.

Every cleared defect and every open one is recorded in
[`tests/test_known_defects.py`](tests/test_known_defects.py). An open entry is a strict-xfail, so
when the defect is fixed the test turns XPASS, which pytest reports as a failure, forcing the
corresponding row above to be updated. A cleared entry is relocated to the test module for the code
it constrains and must still be cited by a row here, so a fix cannot orphan the claim.
