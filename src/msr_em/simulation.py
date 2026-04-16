from __future__ import annotations

from dataclasses import dataclass
from math import exp
from typing import Any

import pandas as pd

from .models import PlantDesignPackage, SimulationCaseConfig, SimulationSummary


SCENARIO_DESCRIPTIONS: dict[str, str] = {
    "load_follow_step": "Step change in demanded plant power with automatic control response.",
    "primary_pump_coastdown": "Primary circulation degrades after the event time and the protection logic must respond.",
    "loss_of_heat_sink": "Secondary heat removal / ultimate sink performance collapses and protective actions are evaluated.",
    "reactivity_insertion": "A positive reactivity insertion challenges the supervisory and protective control layers.",
    "manual_trip": "Operator-initiated trip demonstrating safe-state alignment and drain logic where applicable.",
    "drain_down_demo": "Forced shutdown with protective drain-path opening and drained-state cooling behavior.",
    "offgas_failure": "Off-gas train fault causes isolation / shutdown behavior while thermal systems continue to respond.",
}


@dataclass(slots=True)
class _ScenarioState:
    time_s: float
    demand_frac: float
    power_frac: float
    decay_power_frac: float
    fuel_temp_c: float
    secondary_temp_c: float
    primary_flow_frac: float
    secondary_flow_frac: float
    headspace_pressure_bar_g: float
    redox_index: float
    radiation_index: float
    trip_latched: bool
    drain_open: bool
    drain_fraction: float
    mode: str
    heat_sink_availability: float
    offgas_health: float
    notes: list[str]
    trip_start_time_s: float | None
    event_flags: set[str]


def scenario_labels() -> list[str]:
    return list(SCENARIO_DESCRIPTIONS.keys())


def scenario_description(scenario: str) -> str:
    return SCENARIO_DESCRIPTIONS.get(scenario, "")


def _has_drain_capability(package: PlantDesignPackage) -> bool:
    return any(component.kind == "drain_tank" for component in package.components)


def _drained_mode_name(package: PlantDesignPackage) -> str:
    for mode in package.modes:
        if mode.name == "drained_inventory_state":
            return mode.name
    return "safe_shutdown"


def _append_event(event_log: list[dict[str, Any]], time_s: float, event: str) -> None:
    if event_log and event_log[-1]["event"] == event:
        return
    event_log.append({"time_s": round(time_s, 1), "event": event})


def _mark_once(state: _ScenarioState, event_log: list[dict[str, Any]], key: str, time_s: float, event: str) -> None:
    if key in state.event_flags:
        return
    state.event_flags.add(key)
    _append_event(event_log, time_s, event)


def _initial_state(package: PlantDesignPackage) -> _ScenarioState:
    defaults = package.simulation_defaults
    mode = "steady_operation"
    if any(item.name == "load_following" for item in package.modes):
        mode = "load_following"
    return _ScenarioState(
        time_s=0.0,
        demand_frac=1.0,
        power_frac=1.0,
        decay_power_frac=0.0,
        fuel_temp_c=defaults.nominal_fuel_temp_c,
        secondary_temp_c=defaults.nominal_secondary_temp_c,
        primary_flow_frac=1.0,
        secondary_flow_frac=1.0,
        headspace_pressure_bar_g=1.0,
        redox_index=0.0,
        radiation_index=0.05,
        trip_latched=False,
        drain_open=False,
        drain_fraction=0.0,
        mode=mode,
        heat_sink_availability=1.0,
        offgas_health=1.0,
        notes=[],
        trip_start_time_s=None,
        event_flags=set(),
    )


def _target_demand(config: SimulationCaseConfig, time_s: float) -> float:
    if config.scenario == "load_follow_step" and time_s >= config.event_time_s:
        return max(0.0, min(1.2, config.demand_final_frac))
    return 1.0


def _apply_scenario_disturbances(
    package: PlantDesignPackage,
    config: SimulationCaseConfig,
    state: _ScenarioState,
    time_s: float,
    event_log: list[dict[str, Any]],
) -> dict[str, float]:
    defaults = package.simulation_defaults
    target_primary_flow = state.primary_flow_frac
    target_secondary_flow = state.secondary_flow_frac
    sink_availability = state.heat_sink_availability
    imposed_reactivity_pcm = 0.0
    offgas_health = state.offgas_health
    manual_trip = False

    if config.scenario == "primary_pump_coastdown" and time_s >= config.event_time_s:
        time_since = time_s - config.event_time_s
        target_primary_flow = max(0.2, exp(-time_since / 90.0))
        _mark_once(state, event_log, "primary_pump_coastdown", time_s, "Primary pump coastdown initiated")

    elif config.scenario == "loss_of_heat_sink" and time_s >= config.event_time_s:
        time_since = time_s - config.event_time_s
        target_secondary_flow = max(0.15, exp(-time_since / 120.0))
        sink_availability = max(0.1, exp(-time_since / 180.0))
        _mark_once(state, event_log, "loss_of_heat_sink", time_s, "Loss of heat sink initiated")

    elif config.scenario == "reactivity_insertion" and time_s >= config.event_time_s:
        imposed_reactivity_pcm = config.reactivity_step_pcm
        _mark_once(state, event_log, "reactivity_insertion", time_s, "Positive reactivity insertion applied")

    elif config.scenario == "manual_trip" and time_s >= config.manual_trip_time_s:
        manual_trip = True
        _mark_once(state, event_log, "manual_trip_command", time_s, "Manual trip command issued")

    elif config.scenario == "drain_down_demo" and time_s >= config.manual_trip_time_s:
        manual_trip = True
        _mark_once(state, event_log, "drain_demo_command", time_s, "Manual trip and drain-down demonstration started")

    elif config.scenario == "offgas_failure" and time_s >= config.event_time_s:
        time_since = time_s - config.event_time_s
        offgas_health = max(0.0, 1.0 - time_since / 60.0)
        _mark_once(state, event_log, "offgas_failure", time_s, "Off-gas cleanup degradation started")
        if offgas_health < 0.5:
            state.radiation_index = min(2.0, state.radiation_index + 0.03)

    if state.drain_open:
        target_primary_flow = max(0.05, target_primary_flow * (1.0 - 0.85 * state.drain_fraction))
        target_secondary_flow = max(target_secondary_flow, 0.35)
        sink_availability = max(sink_availability, 0.75)

    if state.trip_latched:
        imposed_reactivity_pcm = min(imposed_reactivity_pcm, -defaults.rod_authority_pcm)

    return {
        "target_primary_flow": target_primary_flow,
        "target_secondary_flow": target_secondary_flow,
        "sink_availability": sink_availability,
        "imposed_reactivity_pcm": imposed_reactivity_pcm,
        "offgas_health": offgas_health,
        "manual_trip": 1.0 if manual_trip else 0.0,
    }


def _update_control_state(
    package: PlantDesignPackage,
    config: SimulationCaseConfig,
    state: _ScenarioState,
    disturbances: dict[str, float],
    dt_s: float,
) -> None:
    defaults = package.simulation_defaults
    state.demand_frac = _target_demand(config, state.time_s)

    if state.trip_latched:
        state.demand_frac = 0.0

    desired_primary_flow = 0.95 + 0.15 * max(state.demand_frac - 1.0, 0.0)
    desired_secondary_flow = 0.95 + 0.20 * max(state.demand_frac - 1.0, 0.0)
    desired_primary_flow = min(desired_primary_flow, 1.15)
    desired_secondary_flow = min(desired_secondary_flow, 1.20)

    target_primary = min(desired_primary_flow, disturbances["target_primary_flow"])
    target_secondary = min(desired_secondary_flow, disturbances["target_secondary_flow"])

    flow_tau_primary = 18.0
    flow_tau_secondary = 24.0
    state.primary_flow_frac += (target_primary - state.primary_flow_frac) * dt_s / flow_tau_primary
    state.secondary_flow_frac += (target_secondary - state.secondary_flow_frac) * dt_s / flow_tau_secondary
    state.primary_flow_frac = max(0.0, min(1.2, state.primary_flow_frac))
    state.secondary_flow_frac = max(0.0, min(1.2, state.secondary_flow_frac))

    temp_feedback_pcm = defaults.negative_temp_feedback_pcm_per_c * (state.fuel_temp_c - defaults.nominal_fuel_temp_c)
    demand_bias_pcm = (state.demand_frac - 1.0) * 650.0
    control_authority_pcm = max(-defaults.rod_authority_pcm, min(defaults.rod_authority_pcm, demand_bias_pcm - temp_feedback_pcm))
    net_reactivity_pcm = control_authority_pcm + disturbances["imposed_reactivity_pcm"] + temp_feedback_pcm

    if state.trip_latched:
        state.power_frac = min(state.power_frac, 0.08)
        decay_floor = 0.012
        time_since_trip = max(0.0, state.time_s - state.trip_start_time_s) if state.trip_start_time_s is not None else 0.0
        state.decay_power_frac = decay_floor + 0.05 * exp(-time_since_trip / 900.0)
        state.power_frac = state.decay_power_frac
    else:
        requested_power = state.demand_frac + net_reactivity_pcm / max(defaults.rod_authority_pcm * 2.2, 1.0)
        hydraulic_penalty = 0.25 * max(0.0, 0.9 - state.primary_flow_frac)
        requested_power -= hydraulic_penalty
        if disturbances["sink_availability"] < 0.5:
            requested_power -= 0.12 * (0.5 - disturbances["sink_availability"]) / 0.5
        requested_power = max(0.0, min(1.20, requested_power))
        state.power_frac += (requested_power - state.power_frac) * dt_s / 16.0
        state.power_frac = max(0.0, min(1.25, state.power_frac))
        state.decay_power_frac = 0.0

    state.heat_sink_availability += (disturbances["sink_availability"] - state.heat_sink_availability) * dt_s / 30.0
    state.heat_sink_availability = max(0.0, min(1.0, state.heat_sink_availability))
    state.offgas_health += (disturbances["offgas_health"] - state.offgas_health) * dt_s / 25.0
    state.offgas_health = max(0.0, min(1.0, state.offgas_health))


def _update_thermal_state(package: PlantDesignPackage, state: _ScenarioState, dt_s: float) -> None:
    defaults = package.simulation_defaults
    nominal_power = defaults.nominal_power_mwth

    generated_heat_mw = nominal_power * state.power_frac
    primary_delta = max(state.fuel_temp_c - state.secondary_temp_c, 0.0)
    primary_transfer_mw = defaults.primary_heat_transfer_mw_per_c * primary_delta * max(state.primary_flow_frac, 0.10)

    passive_primary_cooling_mw = 0.0
    if state.trip_latched:
        passive_primary_cooling_mw += 0.08 * nominal_power
    if state.drain_open:
        passive_primary_cooling_mw += 0.10 * nominal_power * (0.5 + 0.5 * state.drain_fraction)

    secondary_delta = max(state.secondary_temp_c - defaults.sink_reference_temp_c, 0.0)
    sink_removal_mw = (
        defaults.sink_heat_transfer_mw_per_c
        * secondary_delta
        * max(state.secondary_flow_frac, 0.10)
        * max(state.heat_sink_availability, 0.05)
    )
    if state.drain_open:
        sink_removal_mw += 0.04 * nominal_power

    fuel_net_mw = generated_heat_mw - primary_transfer_mw - passive_primary_cooling_mw
    secondary_net_mw = primary_transfer_mw - sink_removal_mw

    fuel_temp_step = fuel_net_mw * dt_s / max(defaults.fuel_thermal_capacity_mj_per_c, 1.0)
    secondary_temp_step = secondary_net_mw * dt_s / max(defaults.secondary_thermal_capacity_mj_per_c, 1.0)

    state.fuel_temp_c += fuel_temp_step
    state.secondary_temp_c += secondary_temp_step

    min_temp = defaults.minimum_salt_temp_c - (30.0 if state.trip_latched else 0.0)
    state.fuel_temp_c = max(min_temp, state.fuel_temp_c)
    state.secondary_temp_c = max(defaults.ambient_temp_c, state.secondary_temp_c)

    state.headspace_pressure_bar_g = max(
        0.05,
        1.0 + 0.004 * (state.fuel_temp_c - defaults.nominal_fuel_temp_c) + 0.12 * max(state.drain_fraction - 0.2, 0.0),
    )
    state.redox_index += 0.0005 * max(state.fuel_temp_c - defaults.nominal_fuel_temp_c, 0.0) / 10.0
    if state.trip_latched:
        state.redox_index *= 0.999
    radiation_gain = 0.002 * max(state.power_frac, 0.02)
    radiation_gain += 0.01 * max(0.0, 1.0 - state.offgas_health)
    state.radiation_index = max(0.0, min(2.0, state.radiation_index + radiation_gain - 0.0015))


def _evaluate_protection(
    package: PlantDesignPackage,
    config: SimulationCaseConfig,
    state: _ScenarioState,
    disturbances: dict[str, float],
    event_log: list[dict[str, Any]],
) -> None:
    defaults = package.simulation_defaults
    has_drain = _has_drain_capability(package)
    thermal_trip = state.fuel_temp_c >= defaults.trip_high_temp_c
    flow_trip = state.primary_flow_frac <= defaults.trip_low_primary_flow_frac
    overpower_trip = state.power_frac >= defaults.trip_high_power_frac
    heat_sink_trip = state.secondary_temp_c >= defaults.nominal_secondary_temp_c + 50.0 or state.secondary_flow_frac <= 0.55
    radiation_trip = config.scenario == "offgas_failure" and (state.offgas_health <= 0.25 or state.radiation_index >= 0.75)
    manual_trip = bool(disturbances["manual_trip"])

    trip_reason = None
    if manual_trip:
        trip_reason = "Manual or commanded trip"
    elif thermal_trip:
        trip_reason = "High-high fuel salt temperature trip"
    elif flow_trip:
        trip_reason = "Low-low primary flow trip"
    elif overpower_trip:
        trip_reason = "High power / flux trip"
    elif heat_sink_trip:
        trip_reason = "Loss of heat sink / secondary flow trip"
    elif radiation_trip:
        trip_reason = "High radiation / off-gas fault trip"

    if trip_reason and not state.trip_latched:
        state.trip_latched = True
        state.mode = "safe_shutdown"
        state.trip_start_time_s = state.time_s
        _mark_once(state, event_log, f"trip::{trip_reason}", state.time_s, trip_reason)
        if has_drain:
            _mark_once(state, event_log, "drain_armed", state.time_s + defaults.passive_trip_delay_s, "Drain path armed")

    if state.trip_latched and has_drain:
        should_force_drain = config.scenario in {"drain_down_demo", "manual_trip"} or thermal_trip or flow_trip or heat_sink_trip
        if state.trip_start_time_s is not None and state.time_s >= (state.trip_start_time_s + defaults.passive_trip_delay_s) and should_force_drain:
            if not state.drain_open:
                state.drain_open = True
                _mark_once(state, event_log, "drain_open", state.time_s, "Protective drain path opened")
            state.drain_fraction = min(1.0, state.drain_fraction + config.dt_s / max(defaults.drain_time_constant_s, 1.0))
            if state.drain_fraction >= 0.98:
                state.mode = _drained_mode_name(package)
                _mark_once(state, event_log, "drain_complete", state.time_s, "Inventory fully transferred to drained state")

    if state.trip_latched and not state.drain_open:
        state.mode = "safe_shutdown"


def simulate_case(
    package: PlantDesignPackage,
    config: SimulationCaseConfig,
) -> tuple[pd.DataFrame, SimulationSummary, list[dict[str, Any]]]:
    if config.dt_s <= 0:
        raise ValueError("dt_s must be greater than zero.")
    if config.duration_s <= 0:
        raise ValueError("duration_s must be greater than zero.")

    state = _initial_state(package)
    defaults = package.simulation_defaults
    rows: list[dict[str, Any]] = []
    event_log: list[dict[str, Any]] = []
    if config.scenario == "load_follow_step":
        _append_event(event_log, 0.0, "Initial steady operation established")

    steps = int(config.duration_s / config.dt_s) + 1
    for step in range(steps):
        time_s = step * config.dt_s
        state.time_s = time_s
        disturbances = _apply_scenario_disturbances(package, config, state, time_s, event_log)
        _update_control_state(package, config, state, disturbances, config.dt_s)
        _update_thermal_state(package, state, config.dt_s)
        _evaluate_protection(package, config, state, disturbances, event_log)

        rows.append(
            {
                "time_s": round(time_s, 3),
                "demand_frac": state.demand_frac,
                "power_frac": state.power_frac,
                "fuel_temp_c": state.fuel_temp_c,
                "secondary_temp_c": state.secondary_temp_c,
                "primary_flow_frac": state.primary_flow_frac,
                "secondary_flow_frac": state.secondary_flow_frac,
                "headspace_pressure_bar_g": state.headspace_pressure_bar_g,
                "redox_index": state.redox_index,
                "radiation_index": state.radiation_index,
                "trip_latched": state.trip_latched,
                "drain_open": state.drain_open,
                "drain_fraction": state.drain_fraction,
                "heat_sink_availability": state.heat_sink_availability,
                "offgas_health": state.offgas_health,
                "mode": state.mode,
            }
        )

    frame = pd.DataFrame(rows)
    summary = SimulationSummary(
        scenario=config.scenario,
        trip_latched=bool(frame["trip_latched"].iloc[-1]),
        drain_opened=bool(frame["drain_open"].max()),
        max_fuel_temp_c=float(frame["fuel_temp_c"].max()),
        max_secondary_temp_c=float(frame["secondary_temp_c"].max()),
        max_power_frac=float(frame["power_frac"].max()),
        min_primary_flow_frac=float(frame["primary_flow_frac"].min()),
        final_mode=str(frame["mode"].iloc[-1]),
        notes=[
            scenario_description(config.scenario),
            f"Nominal thermal power basis: {defaults.nominal_power_mwth:g} MWth.",
            "Reduced-order dynamic model with supervisory control and trip logic derived from the generated design package.",
        ],
    )
    return frame, summary, event_log
