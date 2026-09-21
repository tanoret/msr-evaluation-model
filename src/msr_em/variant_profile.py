from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from msr_scope_v1 import ScopeV1


@dataclass(slots=True)
class VariantProfile:
    title: str
    summary: str
    layout_mode: str
    active_systems: list[str] = field(default_factory=list)
    emphasized_metrics: list[str] = field(default_factory=list)
    recommended_transients: list[str] = field(default_factory=list)
    hazards: list[str] = field(default_factory=list)
    modeling_flags: list[str] = field(default_factory=list)
    operator_focus: list[str] = field(default_factory=list)


_STEP_LABELS = {
    "step2": "Plant configuration and interfaces",
    "step3": "Neutronics and flowing-fuel kinetics",
    "step4": "Thermal-hydraulics and heat transfer",
}


def _nice(value: str) -> str:
    return value.replace("_", " ")


def build_variant_profile(scope: ScopeV1) -> VariantProfile:
    dv = scope.design_variant
    active_systems = [
        "reactor vessel and internals",
        "primary heat transport",
        "instrumentation, control, and protection",
        "containment and shielding",
    ]
    emphasized_metrics = ["shutdown margin", "peak salt temperature", "primary pressure"]
    recommended_transients = ["loss of heat sink", "pump coastdown", "manual trip"]
    hazards = ["thermal excursion", "inventory relocation", "radionuclide management"]
    modeling_flags = ["scope-driven plant baseline synthesis enabled"]
    operator_focus = ["startup permissives", "trip recovery", "heat sink availability"]

    if dv.fuel_form == "circulating_liquid_fuel":
        active_systems += ["fuel handling / makeup", "off-gas and cover gas"]
        emphasized_metrics += ["beta-effective shift", "precursor residence", "off-gas holdup"]
        recommended_transients += ["drain-down", "off-gas fault", "reactivity insertion"]
        hazards += ["delayed-neutron precursor washout", "gaseous source-term transport"]
        modeling_flags += ["precursor advection activated", "flowing-fuel chemistry activated"]
        operator_focus += ["cover gas pressure control", "salt cleanup and redox management"]
    else:
        modeling_flags += ["static-fuel kinetics mode"]

    if dv.intermediate_loop == "present":
        active_systems.append("intermediate heat transport")
        emphasized_metrics.append("primary-to-intermediate heat transfer")
        operator_focus.append("intermediate loop inventory control")
    else:
        hazards.append("direct power-block coupling risk")

    if dv.drain_system != "none_applicable":
        active_systems.append("shutdown drain and passive inventory control")
        emphasized_metrics += ["drain-tank coolability", "drained subcriticality"]
        recommended_transients += ["freeze-plug melt", "line plugging and restart"]
        hazards += ["premature drain initiation", "solidification in drain lines"]
        modeling_flags += ["drain logic activated", "phase-change transient tracking enabled"]

    if dv.neutron_spectrum == "thermal":
        layout_mode = "graphite moderated"
        emphasized_metrics += ["graphite temperature", "moderator feedback"]
        hazards += ["graphite thermal shock", "moderator aging"]
        modeling_flags += ["graphite heat-capacity and feedback model active"]
    else:
        layout_mode = "compact fast-spectrum"
        emphasized_metrics += ["fuel density feedback", "actinide inventory"]
        hazards += ["reduced delayed-neutron fraction sensitivity"]

    if dv.salt_family == "fluoride":
        emphasized_metrics += ["tritium production", "permeation flux"]
        hazards += ["tritium transport"]
        modeling_flags += ["fluoride salt property correlations active"]
    elif dv.salt_family == "chloride":
        emphasized_metrics += ["salt density margin", "corrosion index"]
        hazards += ["chloride alloy compatibility"]
        modeling_flags += ["chloride chemistry and materials emphasis"]

    if dv.primary_configuration == "pool_integral":
        layout_mode += " integral vessel"
        operator_focus.append("internal natural-circulation path verification")
    elif dv.primary_configuration == "hybrid":
        layout_mode += " hybrid"
    else:
        layout_mode += " loop"

    title = (
        f"{_nice(dv.salt_family).title()} / {_nice(dv.neutron_spectrum).title()} / "
        f"{_nice(dv.primary_configuration).title()} / {float(dv.target_power_mwth):g} MWth"
    )
    summary = (
        f"This configuration is a {_nice(dv.fuel_form)} MSR with {_nice(dv.primary_configuration)} architecture, "
        f"{_nice(dv.salt_family)} salt, and {_nice(dv.neutron_spectrum)} spectrum. "
        f"The EM should automatically emphasize {_nice(dv.drain_system)}, {_nice(dv.power_conversion)}, "
        f"and {_nice(dv.power_class)} deployment assumptions."
    )

    return VariantProfile(
        title=title,
        summary=summary,
        layout_mode=layout_mode,
        active_systems=list(dict.fromkeys(active_systems)),
        emphasized_metrics=list(dict.fromkeys(emphasized_metrics)),
        recommended_transients=list(dict.fromkeys(recommended_transients)),
        hazards=list(dict.fromkeys(hazards)),
        modeling_flags=list(dict.fromkeys(modeling_flags)),
        operator_focus=list(dict.fromkeys(operator_focus)),
    )


def activation_matrix(scope: ScopeV1) -> pd.DataFrame:
    dv = scope.design_variant
    rows = [
        {
            "step": _STEP_LABELS["step2"],
            "module": "Autonomous plant designer",
            "status": "active",
            "driver": "All variants need full system, interface, instrument, and control synthesis.",
        },
        {
            "step": _STEP_LABELS["step3"],
            "module": "OpenMC-ready branch-state deck",
            "status": "active",
            "driver": "All variants need state-point neutronics and transient-ready reactivity feedback data.",
        },
        {
            "step": _STEP_LABELS["step4"],
            "module": "Loop and heat-transfer solver",
            "status": "active",
            "driver": "All variants need thermal response and heat rejection paths.",
        },
        {
            "step": _STEP_LABELS["step3"],
            "module": "Flowing-fuel precursor transport",
            "status": "active" if dv.fuel_form == "circulating_liquid_fuel" else "reduced",
            "driver": "Enabled for circulating-fuel designs and reduced for static-fuel designs.",
        },
        {
            "step": _STEP_LABELS["step4"],
            "module": "Freeze-plug and drain transient model",
            "status": "active" if dv.drain_system != "none_applicable" else "inactive",
            "driver": "Driven by the selected drain-system architecture.",
        },
        {
            "step": _STEP_LABELS["step2"],
            "module": "Intermediate-loop plant topology",
            "status": "active" if dv.intermediate_loop == "present" else "inactive",
            "driver": "Controlled by the Step 1 intermediate-loop selection.",
        },
        {
            "step": _STEP_LABELS["step3"],
            "module": "Moderator feedback tracking",
            "status": "active" if dv.neutron_spectrum == "thermal" else "inactive",
            "driver": "Thermal-spectrum designs require explicit moderator / graphite response.",
        },
        {
            "step": _STEP_LABELS["step4"],
            "module": "Natural-circulation screening",
            "status": "active" if scope.operating_basis.natural_circulation_credit != "not_credited" else "standby",
            "driver": "Based on whether the scope credits natural circulation in operating or safety analysis.",
        },
    ]
    return pd.DataFrame(rows)


def readiness_items(scope: ScopeV1) -> list[dict[str, str]]:
    dv = scope.design_variant
    items = [
        {
            "title": "Geometry synthesis",
            "detail": f"{_nice(dv.primary_configuration).title()} topology will drive CAD-style layout and interface routing.",
        },
        {
            "title": "Controls synthesis",
            "detail": f"{_nice(dv.power_conversion).title()} heat sink and {_nice(dv.drain_system)} logic will shape permissives, trips, and setpoints.",
        },
        {
            "title": "Kinetics activation",
            "detail": "Precursor transport, depletion, and off-gas models are activated from the selected fuel form and salt family.",
        },
        {
            "title": "Thermal pathing",
            "detail": "Primary, intermediate, and balance-of-plant heat-rejection paths are generated from the active architecture.",
        },
    ]
    return items
