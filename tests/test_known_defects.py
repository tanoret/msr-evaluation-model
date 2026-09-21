"""Ledger of measured defects, and where the test that closed each one now lives.

A defect enters this file as a test that asserts *correct* behaviour, marked ``xfail(strict=True)``.
Strictness is the point: when the behaviour becomes correct the test turns XPASS, which pytest
reports as a **failure**, so a fix cannot land without being acknowledged here.

Workflow when a defect is fixed:

1. move the test to the test module for the code it constrains -- a fixed defect is not a ledger
   entry any more, it is a property of that module that has to keep holding, and it belongs next to
   the other properties of that module;
2. record the destination in :data:`CLEARED`;
3. move the ``STATUS.md`` row to ✅ and cite the test at its **new** location.

Step 3 is enforced by ``msr-em status-check``, which rejects a ✅ row that cites this file. Without
that rule the ledger would accumulate green entries and stop being a list of open problems.

:data:`CLEARED` exists because relocating a test and deleting it are the same thing from the
ledger's point of view, and deleting the assertions is the other way to make this file look healthy.
The checks over it live in ``tests/test_status_file.py`` alongside the other rules about this
ledger, and because the ✅ row for the ledger cannot cite the ledger itself: every entry is resolved
by import there, so removing a relocated test fails rather than passing silently.

This file is therefore data and open defects only. Nothing here asserts that the ledger is
well-formed; that is the meta-test module's job.

A short open list is not a claim that the platform is correct -- it is a claim about this list, and
the list only contains what someone measured. ``STATUS.md`` carries the unvalidated (⚪) and absent
(❌) rows, which is where the real gaps are recorded.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest


@dataclass(frozen=True, slots=True)
class ClearedDefect:
    """One fixed defect, and the test that now holds the boundary."""

    #: Phase in the remediation plan that cleared it.
    phase: str
    #: What was actually wrong, in one line.
    defect: str
    #: Module name of the test file the assertion moved to, without the ``tests/`` prefix.
    module: str
    #: Test function name within that module.
    test: str

    @property
    def node_id(self) -> str:
        return f"tests/{self.module}.py::{self.test}"


CLEARED: tuple[ClearedDefect, ...] = (
    # ---------------------------------------------------------------- P1 — properties
    ClearedDefect(
        "P1",
        "graphite cp pinned at its 710 J/(kg K) room-temperature value, ~2.4x low at 650 C",
        "test_step4_analysis",
        "test_graphite_node_specific_heat_is_physical",
    ),
    ClearedDefect(
        "P1",
        "salt cp disagreed three ways between synthesis, step4_engine and step3_openmc (2.0 / 1.9 / 1.65 kJ/(kg K))",
        "test_properties",
        "test_salt_specific_heat_has_one_source_of_truth",
    ),
    ClearedDefect(
        "P1",
        "Prandtl number clamped to a 0.7 air-like floor before entering Gnielinski",
        "test_step4_analysis",
        "test_prandtl_is_not_clamped_to_air_like_values",
    ),
    # ---------------------------------------------------------- P2 — heat transfer
    ClearedDefect(
        "P2",
        "decay heat had a constant floor, so a shutdown case never cooled",
        "test_step4_analysis",
        "test_decay_heat_decays",
    ),
    ClearedDefect(
        "P2",
        "Nusselt switched discontinuously at Re = 2300",
        "test_step4_analysis",
        "test_nusselt_is_continuous_across_laminar_turbulent_transition",
    ),
    ClearedDefect(
        "P2",
        "friction factor was a smooth-pipe fit, so the entered roughness changed nothing",
        "test_step4_analysis",
        "test_friction_factor_consumes_roughness",
    ),
    ClearedDefect(
        "P2",
        "UA set to 0.030 * P_MW, a conductance proportional to a power",
        "test_step4_analysis",
        "test_ua_is_derived_from_a_named_surface_not_from_power",
    ),
    ClearedDefect(
        "P2",
        "natural-convection correlation applied the Pr correction twice",
        "test_step4_analysis",
        "test_natural_convection_does_not_double_count_prandtl",
    ),
    ClearedDefect(
        "P2/P3",
        "step 4 nodal energy balance did not close",
        "test_step4_analysis",
        "test_energy_closure_is_enforced",
    ),
    # ------------------------------------------------------- P3 — time integration
    ClearedDefect(
        "P3",
        "_cap_temp_step clipped dT/dt to hide an unstable explicit integrator, paired with 0.012x heat capacities",
        "test_step4_analysis",
        "test_temperature_rate_limiters_are_gone",
    ),
    ClearedDefect(
        "P3",
        "point kinetics integrated explicitly through its own prompt eigenvalue",
        "test_numerics",
        "test_point_kinetics_reproduces_the_inhour_period",
    ),
    # ------------------------------------------------- P4 — reported fidelity
    ClearedDefect(
        "P4",
        "keff was 1 / (1 - rho * 1e-5) with rho identically zero, i.e. exactly 1.0 by construction",
        "test_step3_analysis",
        "test_no_fabricated_keff_is_published",
    ),
    ClearedDefect(
        "P4",
        "a Monte Carlo sigma was synthesised from a particle count that nothing consumed",
        "test_step3_analysis",
        "test_no_monte_carlo_sigma_without_monte_carlo",
    ),
    ClearedDefect(
        "P4",
        "engine_used was set to 'openmc' by find_spec, reporting importability as execution",
        "test_step3_analysis",
        "test_engine_used_reflects_what_executed",
    ),
    # ------------------------------------------------ P5 — magic calibration factors
    ClearedDefect(
        "P5",
        "circulating beta_eff reduction was the literals 0.55 / 0.75 / 0.45 selected per variant",
        "test_step3_analysis",
        "test_circulating_beta_reduction_is_derived_not_fitted",
    ),
    ClearedDefect(
        "P5",
        "step 3 thermal conductances were tuned independently of the nominal temperatures, so the "
        "reference state was not a steady state: the fuel cooled 610 -> 256 C at rated power and the "
        "negative temperature coefficient turned that into an overpower trip",
        "test_step3_analysis",
        "test_nominal_full_power_state_is_a_fixed_point",
    ),
    ClearedDefect(
        "P5",
        "the load-follow rod feedforward was uncalibrated, so an 80 % demand settled at 124 % and a 90 % demand tripped",
        "test_step3_analysis",
        "test_planned_load_follow_settles_at_the_demanded_power",
    ),
)


# --------------------------------------------------------------------------- #
# Open defects
# --------------------------------------------------------------------------- #


@pytest.mark.xfail(
    strict=True,
    reason=(
        "src/msr_em/hazop/lbe.py:373 — evaluate() can never return True or False. Every FrequencyBand "
        "in _BANDS has dose_target_msv=None because no anchor point of the NEI 18-04 F-C target curve "
        "has been transcribed from the document, so there is nothing to compare a dose against. The "
        "machinery is in place and returns (None, reason); what is missing is cited data, not code. "
        "Clearing this means transcribing the anchors with a citation registry entry, at which point "
        "this test XPASSes and the STATUS.md row has to move off ❌."
    ),
)
def test_fc_curve_evaluation_reaches_a_verdict() -> None:
    """A licensing-basis-event screen that cannot return a verdict is not a screen.

    Stated over the bands rather than over one hand-built point, so transcribing a single anchor to
    make it pass would not be enough: the classifier has to be able to reach a verdict for whichever
    band a scenario actually lands in.
    """
    from msr_em.hazop.lbe import FREQUENCY_BANDS, FCPoint, evaluate

    assert FREQUENCY_BANDS, "no frequency bands defined at all"
    unresolved: list[str] = []
    for band in FREQUENCY_BANDS:
        # A frequency inside the band, and a dose low enough that any plausible target accepts it --
        # the assertion is about reaching a verdict, not about which verdict.
        lower = band.lower_per_year if band.lower_per_year is not None else 1e-9
        frequency = lower * 2.0 if band.upper_per_year is None else (lower + band.upper_per_year) / 2.0
        verdict, reason = evaluate(FCPoint(label=f"probe_{band.lbe_class.value}", frequency_per_year=frequency, dose_msv=1.0e-6))
        if verdict is None:
            unresolved.append(f"{band.lbe_class.value}: {reason}")
    assert unresolved == [], "bands with no transcribed F-C dose target:\n  " + "\n  ".join(unresolved)
