from __future__ import annotations

from collections.abc import Callable
from hashlib import sha1

from msr_scope_v1 import ScopeV1

from .diagram_svg import render_pfd_svg, render_pid_svg
from .models import (
    ActuationSpec,
    BasisRecord,
    ComponentSpec,
    ControlLoopSpec,
    InstrumentSpec,
    InterfaceSpec,
    ModeSpec,
    PlantDesignPackage,
    SequenceStep,
    SetpointSpec,
    SimulationDefaults,
    SystemSpec,
    TripSpec,
)
from .properties import celsius, salt, salt_for_family

# Imported rather than restated so that the repair below targets exactly the systems the topology
# validator searches for the primary loop. If the two lists drifted, synthesis would "repair" a loop
# the validator does not look at.
from .topology import PRIMARY_LOOP_SYSTEMS

MSRR_ARCHETYPE_REFS = [
    "Evaluation_Model_Plan_v2 Step 2 requirements",
    "Scope & Decision Framework Step 1 design variants",
    "MSRR FEED system architecture, PFD/P&ID, controls, and I&C summary",
]


def _basis(status: str, note: str, source_refs: list[str] | None = None) -> BasisRecord:
    return BasisRecord(status=status, notes=note, source_refs=source_refs or [])


def _is_msrr_like(scope: ScopeV1) -> bool:
    dv = scope.design_variant
    return (
        dv.fuel_form == "circulating_liquid_fuel"
        and dv.salt_family == "fluoride"
        and dv.neutron_spectrum == "thermal"
        and dv.primary_configuration == "loop"
        and dv.drain_system == "freeze_plug_and_drain_tank"
    )


def _variant_id(scope: ScopeV1) -> str:
    dv = scope.design_variant
    raw = "|".join(
        [
            dv.fuel_form,
            dv.salt_family,
            dv.neutron_spectrum,
            dv.primary_configuration,
            dv.drain_system,
            dv.moderator,
            dv.intermediate_loop,
            dv.power_conversion,
            dv.power_class,
        ]
    )
    return sha1(raw.encode("utf-8")).hexdigest()[:12]


def _salt_name(scope: ScopeV1) -> str:
    dv = scope.design_variant
    if dv.salt_system == "custom":
        return "custom molten salt"
    return dv.salt_system.replace("_", " ")


def _secondary_salt_name(scope: ScopeV1) -> str:
    if scope.design_variant.salt_family == "fluoride":
        return "clean fluoride secondary salt"
    if scope.design_variant.salt_family == "chloride":
        return "clean chloride secondary salt"
    return "secondary heat transport fluid"


def _nominal_fuel_temp_c(scope: ScopeV1) -> float:
    dv = scope.design_variant
    if dv.salt_family == "chloride":
        base = 700.0
    else:
        base = 650.0
    if dv.neutron_spectrum == "thermal":
        base -= 30.0
    if dv.power_class == "test_or_micro":
        base -= 20.0
    if _is_msrr_like(scope):
        return 600.0
    return base


def _minimum_salt_temp_c(scope: ScopeV1, nominal_temp_c: float) -> float:
    if _is_msrr_like(scope):
        return 550.0
    if scope.design_variant.salt_family == "fluoride":
        return max(480.0, nominal_temp_c - 110.0)
    return max(420.0, nominal_temp_c - 140.0)


def _design_max_temp_c(scope: ScopeV1, nominal_temp_c: float) -> float:
    if _is_msrr_like(scope):
        return 700.0
    return nominal_temp_c + 120.0


def _primary_design_pressure_bar_g(scope: ScopeV1) -> float:
    if _is_msrr_like(scope):
        return 4.1
    if scope.design_variant.primary_configuration == "pool_integral":
        return 3.0
    if scope.design_variant.primary_configuration == "hybrid":
        return 4.8
    return 5.0 if scope.design_variant.power_class == "commercial" else 4.0


def _secondary_design_pressure_bar_g(scope: ScopeV1, primary_bar_g: float) -> float:
    return primary_bar_g + 0.7


def _power_mw(scope: ScopeV1) -> float:
    return float(scope.design_variant.target_power_mwth)


def _salt_cp_j_kg_k(salt_family: str, temp_c: float, salt_system: str | None = None) -> float:
    """Salt specific heat in J/(kg K) at ``temp_c``, from the cited property package.

    This function exists so that there is exactly one place in the repository that answers "what is
    the specific heat of this salt". Before it, the same quantity appeared as 2.0 kJ/(kg K) here,
    1.9 in ``step4_engine`` and 1.65 in ``step3_engine`` — three different answers to one question,
    none of them carrying a source. All three now resolve through
    :func:`msr_em.properties.salt`, so the number can only be changed by editing a YAML entry that
    has a citation, a validity window and a sigma attached to it.

    ``clamp_to_range`` is on because the synthesiser is asked for properties at scoping temperatures
    that can sit below the liquid-salt fit windows (a chloride scope at 420 C, say). Holding the
    correlation at its window edge and recording that substitution in the returned ``method`` is
    preferable to extrapolating a linear density fit into a region where it returns nonsense.
    """
    state = salt(salt_for_family(salt_family, salt_system), celsius(temp_c), clamp_to_range=True)
    return float(state.cp.value)


def _cp_kj_per_kg_k(scope: ScopeV1) -> float:
    """Salt specific heat in kJ/(kg K) at the scope's nominal fuel temperature.

    Evaluated at the operating temperature rather than returned as a constant: FLiBe cp is nearly
    flat with temperature but the chlorides are not, and a flow rate sized from a cp evaluated at the
    wrong temperature is wrong by the same fraction.
    """
    dv = scope.design_variant
    return _salt_cp_j_kg_k(dv.salt_family, _nominal_fuel_temp_c(scope), dv.salt_system) / 1000.0


def _primary_delta_t_c(scope: ScopeV1) -> float:
    if scope.design_variant.neutron_spectrum == "fast":
        return 75.0
    return 50.0


def _secondary_delta_t_c(scope: ScopeV1) -> float:
    if scope.design_variant.power_conversion == "process_heat":
        return 90.0
    if scope.design_variant.power_conversion == "rankine":
        return 60.0
    return 75.0


def _nominal_primary_flow(scope: ScopeV1) -> float:
    power = _power_mw(scope)
    cp = _cp_kj_per_kg_k(scope)
    return max(1.0, power * 1000.0 / (cp * _primary_delta_t_c(scope)))


def _nominal_secondary_flow(scope: ScopeV1) -> float:
    power = _power_mw(scope)
    cp = max(1.0, _cp_kj_per_kg_k(scope) * 0.95)
    return max(1.0, power * 1000.0 / (cp * _secondary_delta_t_c(scope)))


def _secondary_hot_temp_c(scope: ScopeV1, nominal_temp_c: float) -> float:
    if scope.design_variant.intermediate_loop == "present":
        return nominal_temp_c - 80.0
    return nominal_temp_c - 60.0


def _sink_reference_temp_c(scope: ScopeV1, secondary_hot_temp_c: float) -> float:
    mode = scope.design_variant.power_conversion
    if mode == "brayton":
        return secondary_hot_temp_c - 130.0
    if mode == "rankine":
        return secondary_hot_temp_c - 220.0
    if mode == "process_heat":
        return secondary_hot_temp_c - 60.0
    if mode == "hybrid":
        return secondary_hot_temp_c - 160.0
    return secondary_hot_temp_c - 180.0


# ============================================================================
# Component Generation Helper Functions for Expanded Detail Levels
# ============================================================================


def _create_pump_set(
    base_tag: str,
    system_id: str,
    count: int,
    zone: str,
    fluid: str,
    material: str,
    design_temperature_c: float,
    design_pressure_bar_g: float,
    nominal_flow_kg_s: float | None,
    status: str,
    refs: list[str],
    name_prefix: str = "Primary circulation pump",
    kind: str = "pump",
) -> list[ComponentSpec]:
    """Generate a set of pump components with sequential tags."""
    pumps = []
    for i in range(count):
        tag_num = int(base_tag.split("-")[1]) + i
        tag = f"{base_tag.split('-')[0]}-{tag_num}"
        pumps.append(
            ComponentSpec(
                tag=tag,
                system_id=system_id,
                kind=kind,
                name=f"{name_prefix} {i + 1}" if count > 1 else name_prefix,
                description=f"Forced circulation pump providing primary flow through loop {i + 1 if count > 1 else ''}.",
                zone=zone,
                fluid=fluid,
                material=material,
                design_temperature_c=design_temperature_c,
                design_pressure_bar_g=design_pressure_bar_g,
                nominal_flow_kg_s=nominal_flow_kg_s / count if nominal_flow_kg_s else None,
                basis=_basis(status, f"Pump {i + 1} of {count} in parallel configuration.", refs),
            )
        )
    return pumps


def _create_heat_exchangers(
    base_tag: str,
    system_id: str,
    count: int,
    zone: str,
    fluid: str,
    material: str,
    design_temperature_c: float,
    design_pressure_bar_g: float,
    status: str,
    refs: list[str],
    name_prefix: str = "Primary heat exchanger",
    kind: str = "heat_exchanger",
) -> list[ComponentSpec]:
    """Generate a set of heat exchanger components with sequential tags."""
    exchangers = []
    for i in range(count):
        tag_num = int(base_tag.split("-")[1]) + i
        tag = f"{base_tag.split('-')[0]}-{tag_num}"
        exchangers.append(
            ComponentSpec(
                tag=tag,
                system_id=system_id,
                kind=kind,
                name=f"{name_prefix} {i + 1}" if count > 1 else name_prefix,
                description=f"Shell-and-tube heat exchanger unit {i + 1 if count > 1 else ''} for heat transfer between primary and secondary circuits.",
                zone=zone,
                fluid=fluid,
                material=material,
                design_temperature_c=design_temperature_c,
                design_pressure_bar_g=design_pressure_bar_g,
                basis=_basis(status, f"Heat exchanger {i + 1} of {count} in parallel heat removal.", refs),
            )
        )
    return exchangers


def _create_instrumentation_set(
    base_tag: str,
    system_id: str,
    locations: list[tuple[str, str]],  # list of (location_description, measurement_type)
    zone: str,
    status: str,
    refs: list[str],
    kind_suffix: str = "temperature",  # e.g., "temperature", "pressure", "flow"
) -> list[ComponentSpec]:
    """Generate a set of instrumentation components at different locations."""
    instruments = []
    for i, (location_desc, measurement_type) in enumerate(locations):
        tag_num = int(base_tag.split("-")[1]) + i
        tag = f"{base_tag.split('-')[0]}-{tag_num}"
        instruments.append(
            ComponentSpec(
                tag=tag,
                system_id=system_id,
                kind=f"{measurement_type}_transmitter",
                name=f"{measurement_type.title()} transmitter - {location_desc}",
                description=f"{measurement_type.title()} measurement at {location_desc} for process monitoring and control.",
                zone=zone,
                material="High-temperature instrumentation",
                basis=_basis(status, f"{measurement_type.title()} monitoring at {location_desc}.", refs),
            )
        )
    return instruments


def _create_piping_valves(
    base_tag: str,
    system_id: str,
    segments: list[tuple[str, str]],  # list of (valve_name, valve_type)
    zone: str,
    fluid: str,
    material: str,
    design_temperature_c: float,
    design_pressure_bar_g: float,
    status: str,
    refs: list[str],
) -> list[ComponentSpec]:
    """Generate a set of piping and valve components."""
    valves = []
    for i, (valve_name, valve_type) in enumerate(segments):
        tag_num = int(base_tag.split("-")[1]) + i
        tag = f"{base_tag.split('-')[0]}-{tag_num}"
        fail_safe = "fail_closed" if "isolation" in valve_type else None
        valves.append(
            ComponentSpec(
                tag=tag,
                system_id=system_id,
                kind=valve_type,
                name=valve_name,
                description=f"{valve_name} providing flow control or isolation in {system_id} system.",
                zone=zone,
                fluid=fluid,
                material=material,
                design_temperature_c=design_temperature_c,
                design_pressure_bar_g=design_pressure_bar_g,
                fail_safe_position=fail_safe,
                basis=_basis(status, f"{valve_type.title()} valve for process control/isolation.", refs),
            )
        )
    return valves


def _systems(scope: ScopeV1, source_based: bool) -> list[SystemSpec]:
    dv = scope.design_variant
    status = "source_based" if source_based else "generated_estimate"
    refs = MSRR_ARCHETYPE_REFS if source_based else ["Step 1 scope-driven autonomous synthesis"]
    systems = [
        SystemSpec(
            system_id="reactor",
            name="Reactor System",
            category="nuclear island",
            description="Core, vessel boundary, control elements, internal structures, and shutdown inventory interface.",
            basis=_basis(status, "Includes all hardware required to sustain reactivity control and heat generation.", refs),
        ),
        SystemSpec(
            system_id="primary_heat_transport",
            name="Primary Heat Transport",
            category="process",
            description="Primary circulation, primary heat exchanger, and fuel or coolant transport hardware.",
            basis=_basis(status, "Required for all selected variants.", refs),
        ),
        SystemSpec(
            system_id="chemistry_redox",
            name="Salt Chemistry and Redox Control",
            category="process support",
            description="Sampling, impurity control, redox adjustment, and coupon management for compatibility and source-term control.",
            basis=_basis(
                status,
                "Included because the Step 2 requirements explicitly call for materials, impurities, and critical measurements.",
                refs,
            ),
        ),
        SystemSpec(
            system_id="offgas_covergas",
            name="Off-Gas and Cover Gas",
            category="radiological control",
            description="Cover gas, holdup, cleanup, recycle, vent monitoring, and containment interfaces for gaseous inventories.",
            basis=_basis(status, "Included for liquid-fueled MSR source-term and tritium/radionuclide management requirements.", refs),
        ),
        SystemSpec(
            system_id="instrumentation_controls",
            name="Instrumentation, Control, and Protection",
            category="controls",
            description="PCMS/PSMS-style control, interlocks, trips, annunciation, permissives, and operator interfaces.",
            basis=_basis(status, "Included because Step 2 requires control logic, setpoints, and protection actions.", refs),
        ),
        SystemSpec(
            system_id="electrical_power",
            name="Electrical Power and UPS",
            category="balance of plant",
            description="Normal power, UPS-backed monitoring, grounding, penetrations, and safety-significant power segregation.",
            basis=_basis(
                status, "Included because the FEED study identifies power, UPS, and penetration requirements as design drivers.", refs
            ),
        ),
        SystemSpec(
            system_id="containment_auxiliary",
            name="Containment, Shielding, and Auxiliary Heat Removal",
            category="functional containment",
            description="Functional containment, shielding, auxiliary cooling, and monitored release boundaries.",
            basis=_basis(
                status, "Included because PIRT and FEED basis emphasize functional containment and auxiliary heat rejection paths.", refs
            ),
        ),
    ]
    if dv.fuel_form == "circulating_liquid_fuel":
        systems.append(
            SystemSpec(
                system_id="fuel_handling_feed",
                name="Fuel Handling and Feed",
                category="fuel cycle",
                description="Fuel receipt, storage, transfer, batch or continuous makeup, and fuel addition interfaces.",
                basis=_basis(
                    status, "Selected because the chosen design has circulating liquid fuel and online or batch feed capability.", refs
                ),
            )
        )
    if dv.drain_system != "none_applicable":
        systems.append(
            SystemSpec(
                system_id="shutdown_drain",
                name="Shutdown Drain and Inventory Control",
                category="passive safety",
                description="Freeze plug and/or drain tank, passive inventory relocation, and drained safe configuration.",
                basis=_basis(status, "Included because the Step 1 selection requires a drain-capable shutdown path.", refs),
            )
        )
    if dv.intermediate_loop == "present":
        systems.append(
            SystemSpec(
                system_id="secondary_or_intermediate",
                name="Intermediate / Secondary Heat Transport",
                category="balance of plant",
                description="Non-radioactive heat transport between the primary boundary and the power or process interface.",
                basis=_basis(status, "Included because an intermediate loop is explicitly selected.", refs),
            )
        )
    if dv.power_conversion != "not_yet_defined":
        systems.append(
            SystemSpec(
                system_id="power_conversion",
                name="Power Conversion or Process Heat Interface",
                category="balance of plant",
                description="Brayton, Rankine, process heat, or hybrid conversion boundary and control interface.",
                basis=_basis(status, "Included because a downstream heat-use pathway is selected.", refs),
            )
        )
    return systems


def _components(scope: ScopeV1) -> tuple[list[ComponentSpec], list[InterfaceSpec], list[str]]:
    dv = scope.design_variant
    source_based = _is_msrr_like(scope)
    refs = MSRR_ARCHETYPE_REFS if source_based else ["Step 1 scope-driven autonomous synthesis"]
    basis_status = "source_based" if source_based else "generated_estimate"
    nominal_temp = _nominal_fuel_temp_c(scope)
    minimum_temp = _minimum_salt_temp_c(scope, nominal_temp)
    design_temp = _design_max_temp_c(scope, nominal_temp)
    primary_bar = _primary_design_pressure_bar_g(scope)
    secondary_bar = _secondary_design_pressure_bar_g(scope, primary_bar)
    _power_mw(scope)
    primary_flow = _nominal_primary_flow(scope)
    secondary_flow = _nominal_secondary_flow(scope)
    secondary_hot = _secondary_hot_temp_c(scope, nominal_temp)
    sink_ref = _sink_reference_temp_c(scope, secondary_hot)

    components: list[ComponentSpec] = []
    interfaces: list[InterfaceSpec] = []
    assumptions: list[str] = []

    reactor_name = "Integral reactor vessel" if dv.primary_configuration == "pool_integral" else "Reactor vessel"
    reactor_desc = (
        "Single vessel integrating core, headspace, internal heat exchangers, and primary pumps."
        if dv.primary_configuration == "pool_integral"
        else "Primary nuclear boundary containing the core, headspace, and main fuel or coolant inventory."
    )
    components.append(
        ComponentSpec(
            tag="R-100",
            system_id="reactor",
            kind="reactor_vessel",
            name=reactor_name,
            description=reactor_desc,
            zone="reactor cell",
            fluid=_salt_name(scope),
            material="316H stainless steel"
            if source_based
            else ("Ni-based salt-compatible alloy" if dv.salt_family == "chloride" else "Hastelloy-N class alloy"),
            design_temperature_c=design_temp,
            design_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow if dv.fuel_form == "circulating_liquid_fuel" else None,
            basis=_basis(basis_status, "Primary boundary temperature and pressure aligned to the selected architecture.", refs),
        )
    )

    if dv.neutron_spectrum == "thermal":
        components.append(
            ComponentSpec(
                tag="M-101",
                system_id="reactor",
                kind="moderator",
                name="Graphite moderator assembly" if dv.moderator == "graphite_in_core" else "External / reflector graphite",
                description="Moderator and reflector system required for the selected thermal-spectrum configuration.",
                zone="reactor cell",
                material="Nuclear grade graphite",
                design_temperature_c=design_temp - 20.0,
                basis=_basis(
                    basis_status,
                    "Thermal-spectrum configuration requires graphite or other moderator per Step 1 selection.",
                    refs,
                ),
            )
        )

    components.append(
        ComponentSpec(
            tag="CR-101",
            system_id="reactor",
            kind="control_rod_drive",
            name="Reactivity control elements",
            description="Control elements and drives for startup, shutdown margin management, and maneuvering.",
            zone="reactor head / control room interface",
            material="High-temperature absorber and drive hardware",
            fail_safe_position="insert on de-energize",
            basis=_basis(basis_status, "Required for all selected configurations to support startup and protective insertion.", refs),
        )
    )

    if dv.fuel_form == "circulating_liquid_fuel":
        feed_desc = "Online fuel / makeup salt addition skid" if dv.online_processing != "none" else "Batch fuel and makeup skid"
        components.append(
            ComponentSpec(
                tag="F-101",
                system_id="fuel_handling_feed",
                kind="fuel_feed",
                name=feed_desc,
                description="Fuel receipt, transfer, makeup addition, and shielded connection system.",
                zone="fuel handling cell",
                fluid=_salt_name(scope),
                material="Shielded salt-compatible process equipment",
                design_temperature_c=design_temp,
                design_pressure_bar_g=primary_bar,
                basis=_basis(basis_status, "Liquid-fueled design requires fuel handling / transfer interfaces.", refs),
            )
        )
        interfaces.append(
            InterfaceSpec(
                tag="L-101",
                source_tag="F-101",
                target_tag="R-100",
                medium=_salt_name(scope),
                role="fuel makeup / batch transfer",
                nominal_temperature_c=minimum_temp + 20.0,
                nominal_pressure_bar_g=primary_bar,
                nominal_flow_kg_s=max(primary_flow * 0.01, 0.1),
                radioactivity_class="radioactive",
                basis=_basis(basis_status, "Feed and transfer interface sized as a conceptual fraction of nominal circulation flow.", refs),
            )
        )
    else:
        components.append(
            ComponentSpec(
                tag="FA-101",
                system_id="reactor",
                kind="fuel_assembly",
                name="Static salt fuel assembly set",
                description="Immobilized salt-bearing fuel assemblies within a cooled reactor vessel.",
                zone="reactor cell",
                material="Fuel tubes / matrix with static salt inventory",
                design_temperature_c=design_temp,
                design_pressure_bar_g=primary_bar,
                basis=_basis(
                    "generated_estimate", "Static-salt fuel modeled as sealed fuel assemblies with no circulating fissile inventory.", refs
                ),
            )
        )

    components.append(
        ComponentSpec(
            tag="C-201",
            system_id="chemistry_redox",
            kind="chemistry_skid",
            name="Chemistry and redox control skid",
            description="Sampling, impurity accounting, redox control additions, and corrosion coupon management.",
            zone="chemistry and sample cell",
            fluid=_salt_name(scope),
            material="Salt-compatible instrumentation and handling hardware",
            design_temperature_c=design_temp,
            design_pressure_bar_g=primary_bar,
            basis=_basis(
                basis_status,
                "Included because the requirements explicitly call for salt composition, impurities, and redox measurements.",
                refs,
            ),
        )
    )

    components.append(
        ComponentSpec(
            tag="V-301",
            system_id="offgas_covergas",
            kind="cover_gas_vessel",
            name="Cover gas / helium inventory vessel",
            description="Clean cover-gas supply and pressure-balance interface for reactor headspace and salt handling operations.",
            zone="gas management enclosure",
            fluid="helium cover gas",
            material="High-temperature gas service vessel",
            design_temperature_c=min(350.0, nominal_temp),
            design_pressure_bar_g=max(primary_bar + 1.0, 6.0),
            basis=_basis(basis_status, "Cover gas and gas management are required for all selected liquid-salt architectures.", refs),
        )
    )

    components.append(
        ComponentSpec(
            tag="OG-301",
            system_id="offgas_covergas",
            kind="offgas_holdup",
            name="Off-gas holdup and cleanup train",
            description="Holdup, particulate removal, adsorber/cold-trap style cleanup, recycle, and monitored release boundary.",
            zone="off-gas enclosure",
            fluid="off-gas / fission gas stream",
            material="Corrosion-resistant gas handling hardware",
            design_temperature_c=min(500.0, nominal_temp),
            design_pressure_bar_g=max(primary_bar, 2.0),
            basis=_basis(
                basis_status,
                "Off-gas holdup and cleanup are included because source term and noble gas management are in the plan requirements.",
                refs,
            ),
        )
    )

    primary_pump_zone = "integral vessel internals" if dv.primary_configuration == "pool_integral" else "primary loop cell"
    components.append(
        ComponentSpec(
            tag="P-401",
            system_id="primary_heat_transport",
            kind="primary_pump",
            name="Primary circulation pump",
            description="Maintains primary salt or primary coolant circulation through the main heat transfer path.",
            zone=primary_pump_zone,
            fluid=_salt_name(scope),
            material="Salt-compatible high-temperature pump",
            design_temperature_c=design_temp,
            design_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow,
            fail_safe_position="de-energized coastdown",
            basis=_basis(basis_status, "Nominal flow derived from thermal power, salt heat capacity, and target temperature rise.", refs),
        )
    )

    primary_hx_name = "Integral internal heat exchanger" if dv.primary_configuration == "pool_integral" else "Primary heat exchanger"
    components.append(
        ComponentSpec(
            tag="E-401",
            system_id="primary_heat_transport",
            kind="primary_hx",
            name=primary_hx_name,
            description="Transfers heat from the primary boundary to the intermediate or secondary transport system.",
            zone="reactor cell" if dv.primary_configuration == "pool_integral" else "primary heat transport cell",
            fluid=f"{_salt_name(scope)} to {_secondary_salt_name(scope)}",
            material="High-temperature salt-compatible heat exchanger alloy",
            design_temperature_c=design_temp,
            design_pressure_bar_g=secondary_bar,
            nominal_flow_kg_s=secondary_flow,
            basis=_basis(basis_status, "Required for all selected variants to move heat to the non-primary side.", refs),
        )
    )

    if dv.drain_system != "none_applicable":
        drain_name = {
            "freeze_plug_and_drain_tank": "Freeze plug and drain tank",
            "passive_gravity_drain": "Passive gravity drain receiver",
            "active_drain": "Active drain receiver",
        }[dv.drain_system]
        components.append(
            ComponentSpec(
                tag="D-501",
                system_id="shutdown_drain",
                kind="drain_tank",
                name=drain_name,
                description="Maintains a subcritical, coolable inventory following protective salt relocation.",
                zone="shielded drain cell",
                fluid=_salt_name(scope),
                material="Salt-compatible drain tank / receiver alloy",
                design_temperature_c=design_temp,
                design_pressure_bar_g=primary_bar,
                basis=_basis(basis_status, "Included because the selected design requires an engineered or passive drain path.", refs),
            )
        )
        interfaces.append(
            InterfaceSpec(
                tag="L-501",
                source_tag="R-100",
                target_tag="D-501",
                medium=_salt_name(scope),
                role="protective drain / dump path",
                nominal_temperature_c=nominal_temp,
                nominal_pressure_bar_g=primary_bar,
                nominal_flow_kg_s=max(primary_flow * 1.5, 1.0),
                radioactivity_class="radioactive",
                basis=_basis(basis_status, "Drain path sized to support rapid inventory relocation in transients.", refs),
            )
        )
        assumptions.append(
            "Drain system was synthesized as a credited protective path because the Step 1 scope selected a drain-capable architecture."
        )
        if dv.drain_system == "freeze_plug_and_drain_tank":
            components.append(
                ComponentSpec(
                    tag="FP-501",
                    system_id="shutdown_drain",
                    kind="freeze_plug",
                    name="Freeze plug actuator",
                    description="Dedicated cooled section / actuator that opens the drain path under protective or loss-power conditions.",
                    zone="reactor cell",
                    fluid=_salt_name(scope),
                    material="Salt-compatible freeze section and cooling assembly",
                    design_temperature_c=minimum_temp,
                    basis=_basis(
                        basis_status, "Freeze-plug concept synthesized directly from the selected architecture and MSR precedent.", refs
                    ),
                )
            )
    else:
        assumptions.append(
            "No liquid-fuel drain hardware was generated because the Step 1 scope selected a static-salt or not-applicable drain architecture."
        )

    components.append(
        ComponentSpec(
            tag="P-601",
            system_id="secondary_or_intermediate" if dv.intermediate_loop == "present" else "power_conversion",
            kind="secondary_pump",
            name="Secondary / intermediate loop pump",
            description="Maintains non-primary heat transport to the power or process interface and decay heat rejection path.",
            zone="secondary heat transport cell",
            fluid=_secondary_salt_name(scope),
            material="Clean salt or working-fluid service pump",
            design_temperature_c=max(secondary_hot + 40.0, 250.0),
            design_pressure_bar_g=secondary_bar,
            nominal_flow_kg_s=secondary_flow,
            fail_safe_position="de-energized coastdown",
            basis=_basis(
                "generated_estimate", "Generated for any design with an external intermediate or secondary heat transport path.", refs
            ),
        )
    )

    power_name_map = {
        "brayton": "Brayton power block interface",
        "rankine": "Rankine steam generator / turbine interface",
        "process_heat": "Process heat user interface",
        "hybrid": "Hybrid power and process heat interface",
        "not_yet_defined": "Ultimate heat rejection interface",
    }
    components.append(
        ComponentSpec(
            tag="PB-701",
            system_id="power_conversion" if dv.power_conversion != "not_yet_defined" else "secondary_or_intermediate",
            kind="power_block",
            name=power_name_map[dv.power_conversion],
            description="Downstream heat-use boundary used for electrical generation or direct process heat delivery.",
            zone="balance-of-plant interface",
            fluid="working fluid / process interface",
            design_temperature_c=max(sink_ref + 60.0, 120.0),
            design_pressure_bar_g=max(secondary_bar - 0.5, 1.0),
            basis=_basis("generated_estimate", "Conceptual heat-use interface based on the selected power-conversion mode.", refs),
        )
    )

    sink_name = "Air radiator / decay heat air cooler" if source_based else "Ultimate heat sink interface"
    components.append(
        ComponentSpec(
            tag="UHS-801",
            system_id="containment_auxiliary",
            kind="ultimate_heat_sink",
            name=sink_name,
            description="Ultimate heat sink, air cooler, or user-defined service that supports normal heat rejection and safe shutdown cooling.",
            zone="auxiliary heat removal boundary",
            fluid="air / cooling service / process sink",
            design_temperature_c=max(sink_ref + 20.0, 80.0),
            basis=_basis(
                "generated_estimate", "Heat sink basis inferred from selected power-conversion and natural-circulation selections.", refs
            ),
        )
    )

    components.append(
        ComponentSpec(
            tag="AHR-801",
            system_id="containment_auxiliary",
            kind="decay_heat_remover",
            name="Auxiliary / decay heat removal train",
            description="Independent or diverse removal path for cell cooling, functional containment, and long-term safe shutdown heat rejection.",
            zone="auxiliary systems cell",
            fluid="air / secondary salt / service fluid",
            material="Functional containment and cooling hardware",
            basis=_basis(
                "generated_estimate",
                "Included because event sets require loss-of-flow / loss-of-heat-sink coping and drained-state coolability.",
                refs,
            ),
        )
    )

    components.append(
        ComponentSpec(
            tag="CN-901",
            system_id="containment_auxiliary",
            kind="containment",
            name="Functional containment and shielding boundary",
            description="Low-pressure functional containment, shield blocks, monitored penetrations, and filtered release boundary.",
            zone="reactor cell and surrounding shield",
            material="Concrete, steel shell, penetrations, and filtered vent structures",
            design_pressure_bar_g=0.2,
            basis=_basis(basis_status, "Functional containment is synthesized as a required barrier for all selected architectures.", refs),
        )
    )

    components.append(
        ComponentSpec(
            tag="EL-901",
            system_id="electrical_power",
            kind="electrical_distribution",
            name="Electrical distribution and UPS",
            description="Normal power, UPS-backed monitoring, safety-significant segregation, grounding, and penetration support.",
            zone="electrical room / control room boundary",
            basis=_basis(
                (source_based and "source_based") or "generated_estimate",
                "Included because power, UPS, and penetrations are Step 2 baseline requirements.",
                refs,
            ),
        )
    )

    # Interfaces
    interfaces.extend(
        [
            InterfaceSpec(
                tag="L-401",
                source_tag="R-100",
                target_tag="P-401",
                medium=_salt_name(scope) if dv.fuel_form == "circulating_liquid_fuel" else _secondary_salt_name(scope),
                role="primary circulation outflow",
                nominal_temperature_c=nominal_temp,
                nominal_pressure_bar_g=primary_bar,
                nominal_flow_kg_s=primary_flow,
                radioactivity_class="radioactive",
                basis=_basis(basis_status, "Primary outflow path from the reactor boundary.", refs),
            ),
            InterfaceSpec(
                tag="L-402",
                source_tag="P-401",
                target_tag="E-401",
                medium=_salt_name(scope) if dv.fuel_form == "circulating_liquid_fuel" else _secondary_salt_name(scope),
                role="hot-side primary transport",
                nominal_temperature_c=nominal_temp,
                nominal_pressure_bar_g=primary_bar,
                nominal_flow_kg_s=primary_flow,
                radioactivity_class="radioactive" if dv.fuel_form == "circulating_liquid_fuel" else "clean",
                basis=_basis(basis_status, "Primary heat transfer approach line.", refs),
            ),
            InterfaceSpec(
                tag="L-403",
                source_tag="E-401",
                target_tag="R-100",
                medium=_salt_name(scope) if dv.fuel_form == "circulating_liquid_fuel" else _secondary_salt_name(scope),
                role="cooled primary return",
                nominal_temperature_c=nominal_temp - _primary_delta_t_c(scope),
                nominal_pressure_bar_g=primary_bar - 0.3,
                nominal_flow_kg_s=primary_flow,
                radioactivity_class="radioactive" if dv.fuel_form == "circulating_liquid_fuel" else "clean",
                basis=_basis(basis_status, "Primary return line after main heat exchange.", refs),
            ),
            InterfaceSpec(
                tag="L-601",
                source_tag="P-601",
                target_tag="E-401",
                medium=_secondary_salt_name(scope),
                role="secondary / intermediate feed to primary HX",
                nominal_temperature_c=secondary_hot - _secondary_delta_t_c(scope),
                nominal_pressure_bar_g=secondary_bar,
                nominal_flow_kg_s=secondary_flow,
                radioactivity_class="clean",
                basis=_basis("generated_estimate", "Non-primary loop approach path.", refs),
            ),
            InterfaceSpec(
                tag="L-602",
                source_tag="E-401",
                target_tag="PB-701",
                medium=_secondary_salt_name(scope),
                role="heated secondary / working-fluid boundary",
                nominal_temperature_c=secondary_hot,
                nominal_pressure_bar_g=secondary_bar - 0.2,
                nominal_flow_kg_s=secondary_flow,
                radioactivity_class="clean",
                basis=_basis("generated_estimate", "Heat delivery path to power conversion or process user.", refs),
            ),
            InterfaceSpec(
                tag="L-603",
                source_tag="PB-701",
                target_tag="UHS-801",
                medium="rejected heat",
                role="ultimate heat sink",
                nominal_temperature_c=sink_ref,
                nominal_flow_kg_s=secondary_flow,
                radioactivity_class="clean",
                basis=_basis("generated_estimate", "Heat rejection path to the ultimate sink.", refs),
            ),
            InterfaceSpec(
                tag="L-301",
                source_tag="R-100",
                target_tag="OG-301",
                medium="cover gas / off-gas",
                role="headspace gas removal",
                nominal_temperature_c=min(nominal_temp, 500.0),
                nominal_pressure_bar_g=max(primary_bar - 0.5, 0.1),
                nominal_flow_kg_s=max(primary_flow * 0.001, 0.05),
                radioactivity_class="radioactive",
                basis=_basis(basis_status, "Off-gas interface synthesized from liquid-salt headspace management requirements.", refs),
            ),
            InterfaceSpec(
                tag="L-302",
                source_tag="V-301",
                target_tag="R-100",
                medium="helium cover gas",
                role="makeup / pressure balance",
                nominal_pressure_bar_g=max(primary_bar, 1.0),
                nominal_flow_kg_s=max(primary_flow * 0.0005, 0.02),
                radioactivity_class="clean",
                basis=_basis(basis_status, "Cover gas makeup path.", refs),
            ),
        ]
    )

    assumptions.extend(
        [
            f"Nominal primary salt temperature was synthesized as {nominal_temp:.0f} C using salt-family, spectrum, and power-class heuristics.",
            f"Minimum salt temperature for simulation and controls was synthesized as {minimum_temp:.0f} C; final licensing setpoints remain to be validated.",
            f"Nominal primary and secondary flows were derived from thermal power and assumed salt heat capacities ({primary_flow:.1f} kg/s primary, {secondary_flow:.1f} kg/s secondary).",
            f"Ultimate heat sink reference temperature was synthesized as {sink_ref:.0f} C from the selected power-conversion mode.",
            "Generated PFD and P&ID are conceptual digital-engineering artifacts intended to structure later detailed design, not final construction drawings.",
        ]
    )

    return components, interfaces, assumptions


# ============================================================================
# Expanded System and Component Synthesis for Higher Detail Levels
# ============================================================================


def _expanded_systems(scope: ScopeV1, source_based: bool, detail_level: str) -> list[SystemSpec]:
    """
    Generate expanded system list with subsystems for higher detail levels.

    Args:
        scope: Step 1 scope configuration
        source_based: Whether this is an MSRR-like design (uses source references)
        detail_level: Target detail level (standard, detailed, comprehensive)

    Returns:
        List of SystemSpec with decomposed subsystems based on detail level
    """
    dv = scope.design_variant
    status = "source_based" if source_based else "generated_estimate"
    refs = MSRR_ARCHETYPE_REFS if source_based else ["Step 1 scope-driven autonomous synthesis"]
    systems: list[SystemSpec] = []

    # Always include reactor subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="reactor_core",
                name="Reactor Core System",
                category="nuclear island",
                description="Reactor vessel, core internals, reflector assembly, core support structure, thermal shield, neutron shield, biological shield.",
                basis=_basis(status, "Core system hardware required for reactivity control and heat generation.", refs),
            ),
            SystemSpec(
                system_id="moderator_reflector",
                name="Moderator and Reflector System",
                category="nuclear island",
                description="Graphite moderator blocks, reflector sections, moderator support structures, graphite cooling assemblies.",
                basis=_basis(status, "Moderator and reflector components for thermal spectrum operation.", refs),
            )
            if dv.neutron_spectrum == "thermal"
            else None,
            SystemSpec(
                system_id="reactivity_control",
                name="Reactivity Control System",
                category="nuclear island",
                description="Control rod assemblies, control rod drives, shim rods, regulating rods, safety rods, rod position indicators, scram mechanisms.",
                basis=_basis(status, "Reactivity control hardware for startup, shutdown margin, and maneuvering.", refs),
            ),
            SystemSpec(
                system_id="reactor_auxiliary",
                name="Reactor Auxiliary Systems",
                category="nuclear island",
                description="Core access equipment, vessel head cooling, reactor cavity cooling, biological shield cooling.",
                basis=_basis(status, "Auxiliary systems supporting reactor operations and maintenance.", refs),
            ),
        ]
    )
    systems = [s for s in systems if s is not None]

    # Add primary heat transport subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="primary_circulation",
                name="Primary Circulation System",
                category="process",
                description="Primary pumps, hot leg piping, cold leg piping, primary expansion tank, primary drain valves, flow measurement stations.",
                basis=_basis(status, "Primary circulation hardware for fuel/coolant transport.", refs),
            ),
            SystemSpec(
                system_id="primary_heat_exchangers",
                name="Primary Heat Exchangers",
                category="process",
                description="Shell-and-tube heat exchangers, tube bundles, tube sheets, expansion joints, thermal baffles.",
                basis=_basis(status, "Primary-to-secondary heat transfer equipment.", refs),
            ),
            SystemSpec(
                system_id="primary_heating",
                name="Primary Salt Heating System",
                category="process support",
                description="Vessel heaters, piping trace heaters, heat exchanger heaters, freeze valve heaters.",
                basis=_basis(status, "Heating system to maintain salt above freezing point.", refs),
            ),
            SystemSpec(
                system_id="primary_pressure_control",
                name="Primary Pressure Control",
                category="process support",
                description="Pressurizer, pressure relief valves, rupture disks, pressure transmitters.",
                basis=_basis(status, "Pressure control and relief for primary circuit.", refs),
            ),
            SystemSpec(
                system_id="primary_piping_valves",
                name="Primary Piping and Valves",
                category="process",
                description="Isolation valves, check valves, freeze valves, pipe supports, expansion joints, bellows.",
                basis=_basis(status, "Primary circuit piping and valve infrastructure.", refs),
            ),
        ]
    )

    # Add secondary/intermediate systems if present
    if dv.intermediate_loop == "present":
        systems.extend(
            [
                SystemSpec(
                    system_id="secondary_circulation",
                    name="Secondary Circulation System",
                    category="balance of plant",
                    description="Secondary pumps, secondary piping, secondary expansion tank, secondary drain system.",
                    basis=_basis(status, "Secondary/intermediate circulation for non-radioactive heat transport.", refs),
                ),
                SystemSpec(
                    system_id="intermediate_hx",
                    name="Intermediate Heat Exchangers",
                    category="balance of plant",
                    description="Intermediate heat exchanger units, air blast coolers, emergency cooling loops.",
                    basis=_basis(status, "Intermediate heat exchange to power conversion interface.", refs),
                ),
                SystemSpec(
                    system_id="secondary_heating_pressure",
                    name="Secondary Heating and Pressure Control",
                    category="balance of plant",
                    description="Secondary heaters, secondary pressurizer, secondary relief system.",
                    basis=_basis(status, "Secondary circuit heating and pressure control.", refs),
                ),
            ]
        )

    # Add fuel handling subsystems if circulating liquid fuel
    if dv.fuel_form == "circulating_liquid_fuel":
        systems.extend(
            [
                SystemSpec(
                    system_id="fuel_storage",
                    name="Fuel Receipt and Storage",
                    category="fuel cycle",
                    description="Fuel receipt station, fuel storage tanks, fuel transfer pumps, fuel preheating system.",
                    basis=_basis(status, "Fuel receipt, storage, and preparation infrastructure.", refs),
                ),
                SystemSpec(
                    system_id="fuel_addition",
                    name="Fuel Addition System",
                    category="fuel cycle",
                    description="Batch addition tank, metering pumps, addition line heaters, addition line valves.",
                    basis=_basis(status, "Fuel makeup and addition system for online or batch feed.", refs),
                ),
                SystemSpec(
                    system_id="fuel_processing",
                    name="Online Processing System",
                    category="fuel cycle",
                    description="Processing loop, fluorination equipment, reduction equipment, distillation columns.",
                    basis=_basis(status, "Online fuel processing for fission product removal.", refs),
                )
                if dv.online_processing != "none"
                else None,
                SystemSpec(
                    system_id="waste_salt",
                    name="Waste Salt Handling",
                    category="fuel cycle",
                    description="Waste salt tanks, waste transfer system, waste solidification.",
                    basis=_basis(status, "Waste salt handling and disposal infrastructure.", refs),
                ),
            ]
        )
        systems = [s for s in systems if s is not None]

    # Add chemistry and redox subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="salt_sampling",
                name="Salt Sampling System",
                category="process support",
                description="Sampling stations, sample capsules, sample transfer system, shielded sample cave.",
                basis=_basis(status, "Salt sampling infrastructure for chemistry monitoring.", refs),
            ),
            SystemSpec(
                system_id="redox_control",
                name="Redox Control System",
                category="process support",
                description="Redox measurement cells, beryllium addition system, hydrogen injection system, redox control skid.",
                basis=_basis(status, "Redox control for corrosion management.", refs),
            ),
            SystemSpec(
                system_id="corrosion_monitoring",
                name="Corrosion Monitoring",
                category="process support",
                description="Corrosion coupon stations, electrochemical probes, tellurium monitors.",
                basis=_basis(status, "Corrosion monitoring and materials surveillance.", refs),
            ),
        ]
    )

    # Add off-gas and cover gas subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="cover_gas_supply",
                name="Cover Gas Supply System",
                category="radiological control",
                description="Helium supply tanks, pressure regulators, purification beds, moisture traps.",
                basis=_basis(status, "Cover gas supply and purification infrastructure.", refs),
            ),
            SystemSpec(
                system_id="offgas_collection",
                name="Off-Gas Collection System",
                category="radiological control",
                description="Off-gas header, separation tanks, gas compressors.",
                basis=_basis(status, "Off-gas collection from reactor headspace.", refs),
            ),
            SystemSpec(
                system_id="offgas_treatment",
                name="Off-Gas Treatment System",
                category="radiological control",
                description="Holdup tanks for decay time, particulate filters, charcoal delay beds, chemical traps, xenon recovery system.",
                basis=_basis(status, "Off-gas treatment and holdup for decay.", refs),
            ),
            SystemSpec(
                system_id="offgas_disposal",
                name="Off-Gas Monitoring and Disposal",
                category="radiological control",
                description="Radiation monitors, stack discharge system, stack filters, stack monitoring.",
                basis=_basis(status, "Off-gas monitoring and controlled release.", refs),
            ),
        ]
    )

    # Add shutdown/drain subsystems if drain system present
    if dv.drain_system != "none_applicable":
        systems.extend(
            [
                SystemSpec(
                    system_id="freeze_plug_system",
                    name="Freeze Plug System",
                    category="passive safety",
                    description="Freeze plug assemblies, freeze plug cooling, freeze plug heating, freeze plug monitoring.",
                    basis=_basis(status, "Freeze plug passive shutdown initiation system.", refs),
                )
                if dv.drain_system == "freeze_plug_and_drain_tank"
                else None,
                SystemSpec(
                    system_id="drain_tanks",
                    name="Drain Tank System",
                    category="passive safety",
                    description="Primary drain tank, flush salt tank, drain tank cooling, drain tank heating, drain tank instrumentation.",
                    basis=_basis(status, "Drain tank infrastructure for passive shutdown inventory.", refs),
                ),
                SystemSpec(
                    system_id="drain_transfer",
                    name="Drain Transfer System",
                    category="passive safety",
                    description="Drain transfer lines, drain isolation valves, vent system.",
                    basis=_basis(status, "Drain transfer piping and isolation.", refs),
                ),
            ]
        )
        systems = [s for s in systems if s is not None]

    # Add instrumentation and control subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="nuclear_instrumentation",
                name="Nuclear Instrumentation",
                category="controls",
                description="Source range detectors, intermediate range detectors, power range detectors, neutron flux computers.",
                basis=_basis(status, "Nuclear instrumentation for power monitoring and control.", refs),
            ),
            SystemSpec(
                system_id="process_instrumentation",
                name="Process Instrumentation",
                category="controls",
                description="Temperature transmitters, flow transmitters, pressure transmitters, level transmitters at process locations.",
                basis=_basis(status, "Process instrumentation for monitoring and control.", refs),
            ),
            SystemSpec(
                system_id="control_system",
                name="Control System",
                category="controls",
                description="Main control board, auxiliary control board, control computers, data acquisition system, safety parameter display.",
                basis=_basis(status, "Control room and control system infrastructure.", refs),
            ),
            SystemSpec(
                system_id="protection_system",
                name="Protection System",
                category="controls",
                description="Reactor protection system, engineered safety features actuation, trip logic channels.",
                basis=_basis(status, "Protection system for automatic safety actions.", refs),
            ),
            SystemSpec(
                system_id="radiation_monitoring",
                name="Radiation Monitoring",
                category="radiological control",
                description="Area monitors, airborne monitors, liquid monitors, stack monitors, personnel monitors.",
                basis=_basis(status, "Radiation monitoring for plant safety and environmental protection.", refs),
            ),
        ]
    )

    # Add electrical power subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="normal_power",
                name="Normal Power Distribution",
                category="balance of plant",
                description="Main transformers, switchgear, motor control centers, distribution panels.",
                basis=_basis(status, "Normal power distribution infrastructure.", refs),
            ),
            SystemSpec(
                system_id="emergency_power",
                name="Emergency Power",
                category="balance of plant",
                description="Diesel generators, battery banks, inverters, emergency switchgear.",
                basis=_basis(status, "Emergency power for safety systems.", refs),
            ),
            SystemSpec(
                system_id="ups_system",
                name="Uninterruptible Power Supply",
                category="balance of plant",
                description="UPS units, UPS distribution, critical instrument power.",
                basis=_basis(status, "UPS for critical instrumentation and control.", refs),
            ),
            SystemSpec(
                system_id="grounding_lightning",
                name="Grounding and Lightning Protection",
                category="balance of plant",
                description="Grounding grid, lightning rods, surge protection.",
                basis=_basis(status, "Grounding and lightning protection infrastructure.", refs),
            ),
        ]
    )

    # Add containment and auxiliary subsystems
    systems.extend(
        [
            SystemSpec(
                system_id="containment_structure",
                name="Containment Structure",
                category="functional containment",
                description="Containment vessel, containment isolation valves, personnel airlocks, equipment hatch, containment penetrations.",
                basis=_basis(status, "Functional containment boundary and penetrations.", refs),
            ),
            SystemSpec(
                system_id="containment_ventilation",
                name="Containment Ventilation",
                category="functional containment",
                description="Ventilation fans, HEPA filters, charcoal filters, ductwork, dampers.",
                basis=_basis(status, "Containment ventilation and filtration.", refs),
            ),
            SystemSpec(
                system_id="auxiliary_heat_removal",
                name="Auxiliary Heat Removal",
                category="functional containment",
                description="Auxiliary cooling loops, air blast coolers, natural circulation dampers.",
                basis=_basis(status, "Auxiliary heat removal for decay heat management.", refs),
            ),
            SystemSpec(
                system_id="shield_cooling",
                name="Shield Cooling System",
                category="functional containment",
                description="Shield cooling pumps, shield cooling heat exchangers, shield cooling piping.",
                basis=_basis(status, "Shield cooling for biological protection.", refs),
            ),
            SystemSpec(
                system_id="cell_hvac",
                name="Cell Heating and Cooling",
                category="functional containment",
                description="Cell coolers, cell heaters, cell ventilation, cell pressure control.",
                basis=_basis(status, "Cell HVAC for equipment environmental control.", refs),
            ),
        ]
    )

    # Add power conversion system if defined
    if dv.power_conversion != "not_yet_defined":
        systems.append(
            SystemSpec(
                system_id="power_conversion",
                name="Power Conversion or Process Heat Interface",
                category="balance of plant",
                description="Brayton, Rankine, process heat, or hybrid conversion boundary and control interface.",
                basis=_basis(status, "Power conversion interface for heat utilization.", refs),
            )
        )

    # Add balance of plant systems for comprehensive detail level
    if detail_level == "comprehensive":
        systems.extend(
            [
                SystemSpec(
                    system_id="service_water",
                    name="Service Water System",
                    category="balance of plant",
                    description="Service water pumps, heat exchangers, cooling towers, distribution piping.",
                    basis=_basis(status, "Service water for plant cooling loads.", refs),
                ),
                SystemSpec(
                    system_id="instrument_air",
                    name="Instrument Air System",
                    category="balance of plant",
                    description="Air compressors, air dryers, receivers, distribution piping.",
                    basis=_basis(status, "Instrument air for pneumatic controls and actuation.", refs),
                ),
                SystemSpec(
                    system_id="fire_protection",
                    name="Fire Protection System",
                    category="balance of plant",
                    description="Fire pumps, sprinkler systems, fire detection, fire suppression.",
                    basis=_basis(status, "Fire protection infrastructure.", refs),
                ),
                SystemSpec(
                    system_id="radioactive_waste",
                    name="Radioactive Waste System",
                    category="radiological control",
                    description="Liquid waste tanks, solid waste handling, waste packaging, waste storage.",
                    basis=_basis(status, "Radioactive waste handling and storage.", refs),
                ),
                SystemSpec(
                    system_id="control_facilities",
                    name="Plant Control Room and Facilities",
                    category="balance of plant",
                    description="Control room, auxiliary control room, technical support center, emergency operations facility.",
                    basis=_basis(status, "Control room and operational facilities.", refs),
                ),
            ]
        )

    return systems


def _expanded_components(scope: ScopeV1, detail_level: str) -> tuple[list[ComponentSpec], list[InterfaceSpec], list[str]]:
    """
    Generate expanded component list for higher detail levels.

    Args:
        scope: Step 1 scope configuration
        detail_level: Target detail level (standard, detailed, comprehensive)

    Returns:
        Tuple of (components, interfaces, assumptions)
    """
    dv = scope.design_variant
    source_based = _is_msrr_like(scope)
    refs = MSRR_ARCHETYPE_REFS if source_based else ["Step 1 scope-driven autonomous synthesis"]
    basis_status = "source_based" if source_based else "generated_estimate"

    # Calculate design parameters
    nominal_temp = _nominal_fuel_temp_c(scope)
    minimum_temp = _minimum_salt_temp_c(scope, nominal_temp)
    design_temp = _design_max_temp_c(scope, nominal_temp)
    primary_bar = _primary_design_pressure_bar_g(scope)
    secondary_bar = _secondary_design_pressure_bar_g(scope, primary_bar)
    power = _power_mw(scope)
    primary_flow = _nominal_primary_flow(scope)
    secondary_flow = _nominal_secondary_flow(scope)
    secondary_hot = _secondary_hot_temp_c(scope, nominal_temp)
    sink_ref = _sink_reference_temp_c(scope, secondary_hot)

    components: list[ComponentSpec] = []
    interfaces: list[InterfaceSpec] = []
    assumptions: list[str] = []

    # ========================================================================
    # REACTOR CORE SYSTEM COMPONENTS (R-100 to R-107)
    # ========================================================================

    # R-100: Reactor vessel
    reactor_name = "Integral reactor vessel" if dv.primary_configuration == "pool_integral" else "Reactor vessel"
    reactor_desc = (
        "Single vessel integrating core, headspace, internal heat exchangers, and primary pumps."
        if dv.primary_configuration == "pool_integral"
        else "Primary nuclear boundary containing the core, headspace, and main fuel or coolant inventory."
    )
    components.append(
        ComponentSpec(
            tag="R-100",
            system_id="reactor_core",
            kind="reactor_vessel",
            name=reactor_name,
            description=reactor_desc,
            zone="reactor cell",
            fluid=_salt_name(scope),
            material="316H stainless steel"
            if source_based
            else ("Ni-based salt-compatible alloy" if dv.salt_family == "chloride" else "Hastelloy-N class alloy"),
            design_temperature_c=design_temp,
            design_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow if dv.fuel_form == "circulating_liquid_fuel" else None,
            basis=_basis(basis_status, "Primary boundary temperature and pressure aligned to the selected architecture.", refs),
        )
    )

    # R-101: Core internals
    components.append(
        ComponentSpec(
            tag="R-101",
            system_id="reactor_core",
            kind="core_internals",
            name="Core internal structures",
            description="Internal flow distribution, core support grid, and structural components within reactor vessel.",
            zone="reactor cell",
            material="Hastelloy-N or Inconel structural components",
            design_temperature_c=design_temp,
            design_pressure_bar_g=primary_bar,
            basis=_basis(basis_status, "Core internals provide flow distribution and structural support.", refs),
        )
    )

    # R-102: Reflector assembly (if thermal spectrum)
    if dv.neutron_spectrum == "thermal":
        components.append(
            ComponentSpec(
                tag="R-102",
                system_id="reactor_core",
                kind="reflector",
                name="Radial reflector assembly",
                description="Graphite radial reflector surrounding core region for neutron economy.",
                zone="reactor cell",
                material="Nuclear grade graphite",
                design_temperature_c=design_temp - 20.0,
                basis=_basis(basis_status, "Radial reflector required for thermal spectrum neutron economy.", refs),
            )
        )

    # R-103: Core support structure
    components.append(
        ComponentSpec(
            tag="R-103",
            system_id="reactor_core",
            kind="support_structure",
            name="Core support structure",
            description="Lower core support structure and vessel skirt attachment.",
            zone="reactor cell",
            material="High-temperature structural alloy",
            design_temperature_c=design_temp,
            basis=_basis(basis_status, "Core support structure provides mechanical support for reactor internals.", refs),
        )
    )

    # R-104: Thermal shield
    components.append(
        ComponentSpec(
            tag="R-104",
            system_id="reactor_core",
            kind="thermal_shield",
            name="Thermal shield",
            description="Thermal shielding between reactor vessel and biological shield to manage heat loads.",
            zone="reactor cell",
            material="Stainless steel thermal shield",
            design_temperature_c=min(400.0, design_temp - 100.0),
            basis=_basis(basis_status, "Thermal shield protects biological shield from high temperatures.", refs),
        )
    )

    # R-105: Neutron shield
    components.append(
        ComponentSpec(
            tag="R-105",
            system_id="reactor_core",
            kind="neutron_shield",
            name="Neutron shield",
            description="Neutron shielding materials surrounding vessel to reduce neutron flux to biological shield.",
            zone="reactor cell",
            material="Borated concrete or steel/polyethylene composite",
            basis=_basis(basis_status, "Neutron shield reduces activation of biological shield.", refs),
        )
    )

    # R-106: Biological shield
    components.append(
        ComponentSpec(
            tag="R-106",
            system_id="reactor_core",
            kind="biological_shield",
            name="Biological shield",
            description="Primary biological shielding structure providing gamma and neutron attenuation.",
            zone="reactor cell perimeter",
            material="High-density concrete with rebar",
            basis=_basis(basis_status, "Biological shield provides personnel radiation protection.", refs),
        )
    )

    # R-107: Vessel head assembly
    components.append(
        ComponentSpec(
            tag="R-107",
            system_id="reactor_core",
            kind="vessel_head",
            name="Reactor vessel head assembly",
            description="Removable vessel head with penetrations for control rods, instrumentation, and off-gas.",
            zone="reactor cell",
            material="Same as reactor vessel",
            design_temperature_c=min(design_temp, nominal_temp + 50.0),
            design_pressure_bar_g=primary_bar,
            basis=_basis(basis_status, "Vessel head provides access for control rods and instrumentation.", refs),
        )
    )

    # ========================================================================
    # MODERATOR AND REFLECTOR SYSTEM (M-110 to M-116) - if thermal spectrum
    # ========================================================================

    if dv.neutron_spectrum == "thermal":
        # M-110: Graphite moderator blocks
        components.append(
            ComponentSpec(
                tag="M-110",
                system_id="moderator_reflector",
                kind="moderator",
                name="Graphite moderator blocks",
                description="Graphite moderator block assembly within core region for thermal neutron moderation.",
                zone="reactor cell",
                material="Nuclear grade graphite (grade NBG-18 or equivalent)",
                design_temperature_c=design_temp - 20.0,
                basis=_basis(basis_status, "Graphite moderator required for thermal spectrum operation.", refs),
            )
        )

        # M-111: Moderator support structures
        components.append(
            ComponentSpec(
                tag="M-111",
                system_id="moderator_reflector",
                kind="moderator_support",
                name="Moderator support grid",
                description="Support grid and alignment structure for moderator blocks.",
                zone="reactor cell",
                material="Hastelloy-N or Inconel grid structure",
                design_temperature_c=design_temp,
                basis=_basis(basis_status, "Support structure maintains moderator block alignment.", refs),
            )
        )

        # M-112: Top reflector assembly
        components.append(
            ComponentSpec(
                tag="M-112",
                system_id="moderator_reflector",
                kind="reflector",
                name="Top reflector assembly",
                description="Graphite top reflector above active core region.",
                zone="reactor cell",
                material="Nuclear grade graphite",
                design_temperature_c=design_temp - 20.0,
                basis=_basis(basis_status, "Top reflector improves axial neutron economy.", refs),
            )
        )

        # M-113: Bottom reflector assembly
        components.append(
            ComponentSpec(
                tag="M-113",
                system_id="moderator_reflector",
                kind="reflector",
                name="Bottom reflector assembly",
                description="Graphite bottom reflector below active core region.",
                zone="reactor cell",
                material="Nuclear grade graphite",
                design_temperature_c=design_temp - 20.0,
                basis=_basis(basis_status, "Bottom reflector improves axial neutron economy.", refs),
            )
        )

        # M-114: Moderator cooling passages
        components.append(
            ComponentSpec(
                tag="M-114",
                system_id="moderator_reflector",
                kind="cooling_system",
                name="Moderator cooling passages",
                description="Dedicated cooling passages or channels for moderator temperature management.",
                zone="reactor cell",
                material="Graphite with machined cooling channels",
                design_temperature_c=design_temp,
                basis=_basis(basis_status, "Moderator cooling manages graphite temperature limits.", refs),
            )
        )

        # M-115: Moderator instrumentation penetrations
        components.append(
            ComponentSpec(
                tag="M-115",
                system_id="moderator_reflector",
                kind="instrumentation_penetration",
                name="Moderator instrumentation penetrations",
                description="Instrumentation channels for moderator temperature and flux monitoring.",
                zone="reactor cell",
                material="High-temperature instrumentation thimbles",
                design_temperature_c=design_temp,
                basis=_basis(basis_status, "Instrumentation penetrations enable moderator monitoring.", refs),
            )
        )

        # M-116: Reflector hold-down structure
        components.append(
            ComponentSpec(
                tag="M-116",
                system_id="moderator_reflector",
                kind="hold_down",
                name="Reflector hold-down structure",
                description="Mechanical restraint structure preventing moderator flotation or displacement.",
                zone="reactor cell",
                material="Structural alloy hold-down assembly",
                design_temperature_c=design_temp,
                basis=_basis(basis_status, "Hold-down structure prevents moderator displacement during operation.", refs),
            )
        )

    # ========================================================================
    # REACTIVITY CONTROL SYSTEM (CR-120 to CR-128)
    # ========================================================================

    # CR-120-122: Control rod assemblies (3 rods)
    for i in range(3):
        components.append(
            ComponentSpec(
                tag=f"CR-{120 + i}",
                system_id="reactivity_control",
                kind="control_rod",
                name=f"Control rod assembly {i + 1}",
                description=f"Absorber rod assembly {i + 1} for reactivity control and shutdown.",
                zone="reactor head / control room interface",
                material="Boron carbide or gadolinium-bearing absorber",
                design_temperature_c=design_temp + 50.0,
                fail_safe_position="insert on de-energize",
                basis=_basis(basis_status, f"Control rod {i + 1} provides reactivity control authority.", refs),
            )
        )

    # CR-123-125: Control rod drives (3 drives)
    for i in range(3):
        components.append(
            ComponentSpec(
                tag=f"CR-{123 + i}",
                system_id="reactivity_control",
                kind="control_rod_drive",
                name=f"Control rod drive mechanism {i + 1}",
                description=f"Electromechanical drive for control rod {i + 1} with position indication.",
                zone="reactor head / control room interface",
                material="High-temperature drive mechanism",
                fail_safe_position="release on de-energize",
                basis=_basis(basis_status, f"Rod drive {i + 1} provides precise position control.", refs),
            )
        )

    # CR-126: Rod position indicators
    components.append(
        ComponentSpec(
            tag="CR-126",
            system_id="reactivity_control",
            kind="position_indicator",
            name="Rod position indication system",
            description="Position indication instrumentation for all control rods.",
            zone="control room",
            material="Position sensing instrumentation",
            basis=_basis(basis_status, "Rod position indication enables reactivity management.", refs),
        )
    )

    # CR-127: Scram accumulator
    components.append(
        ComponentSpec(
            tag="CR-127",
            system_id="reactivity_control",
            kind="scram_actuator",
            name="Scram accumulator system",
            description="Pneumatic or spring-loaded accumulator for rapid scram insertion.",
            zone="reactor head area",
            material="Pneumatic accumulator hardware",
            fail_safe_position="rapid insertion on trip signal",
            basis=_basis(basis_status, "Scram actuator provides rapid shutdown on protection signal.", refs),
        )
    )

    # CR-128: Rod drive cooling system
    components.append(
        ComponentSpec(
            tag="CR-128",
            system_id="reactivity_control",
            kind="cooling_system",
            name="Rod drive cooling system",
            description="Forced air or water cooling for control rod drive mechanisms.",
            zone="reactor head area",
            material="Air or water cooling system",
            basis=_basis(basis_status, "Drive cooling maintains electronics temperature limits.", refs),
        )
    )

    # ========================================================================
    # REACTOR AUXILIARY SYSTEMS (RA-130 to RA-133)
    # ========================================================================

    # RA-130: Core access equipment
    components.append(
        ComponentSpec(
            tag="RA-130",
            system_id="reactor_auxiliary",
            kind="access_equipment",
            name="Core access and maintenance equipment",
            description="Manipulators, access ports, and specialized tooling for core maintenance.",
            zone="reactor cell",
            material="Shielded access and handling equipment",
            basis=_basis(basis_status, "Access equipment enables core inspection and maintenance.", refs),
        )
    )

    # RA-131: Vessel head cooling
    components.append(
        ComponentSpec(
            tag="RA-131",
            system_id="reactor_auxiliary",
            kind="cooling_system",
            name="Vessel head cooling system",
            description="Forced air or water cooling for reactor vessel head to protect seals and instrumentation.",
            zone="reactor head area",
            material="Air or water cooling distribution",
            basis=_basis(basis_status, "Head cooling protects seals and penetrations from high temperatures.", refs),
        )
    )

    # RA-132: Reactor cavity cooling
    components.append(
        ComponentSpec(
            tag="RA-132",
            system_id="reactor_auxiliary",
            kind="cooling_system",
            name="Reactor cavity cooling system",
            description="Cooling system for reactor cavity to manage concrete temperatures.",
            zone="reactor cavity",
            material="Water or air cooling piping",
            basis=_basis(basis_status, "Cavity cooling maintains concrete within design temperature limits.", refs),
        )
    )

    # RA-133: Biological shield cooling
    components.append(
        ComponentSpec(
            tag="RA-133",
            system_id="reactor_auxiliary",
            kind="cooling_system",
            name="Biological shield cooling loops",
            description="Cooling loops embedded in biological shield for temperature management.",
            zone="biological shield",
            material="Embedded cooling tubes in concrete",
            basis=_basis(basis_status, "Shield cooling prevents thermal degradation of concrete.", refs),
        )
    )

    # ========================================================================
    # PRIMARY CIRCULATION SYSTEM (P-200 to P-212)
    # ========================================================================

    # P-200-201: Primary pumps (2 pumps in parallel for standard/detailed, 4 for comprehensive)
    num_pumps = 4 if detail_level == "comprehensive" else 2
    components.extend(
        _create_pump_set(
            base_tag="P-200",
            system_id="primary_circulation",
            count=num_pumps,
            zone="primary pump cell",
            fluid=_salt_name(scope),
            material="Hastelloy-N or equivalent salt-compatible alloy",
            design_temperature_c=nominal_temp,
            design_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow,
            status=basis_status,
            refs=refs,
            name_prefix="Primary circulation pump",
            kind="primary_pump",
        )
    )

    # P-204/206: Hot leg piping segments
    next_tag = 200 + num_pumps
    components.append(
        ComponentSpec(
            tag=f"P-{next_tag}",
            system_id="primary_circulation",
            kind="piping",
            name="Primary hot leg piping",
            description="Hot leg piping from reactor outlet to primary heat exchangers.",
            zone="primary loop hot leg",
            fluid=_salt_name(scope),
            material="Hastelloy-N class alloy",
            design_temperature_c=nominal_temp + 10.0,
            design_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow,
            basis=_basis(basis_status, "Hot leg piping transports fuel/coolant to heat exchangers.", refs),
        )
    )

    # P-205/207: Cold leg piping
    components.append(
        ComponentSpec(
            tag=f"P-{next_tag + 1}",
            system_id="primary_circulation",
            kind="piping",
            name="Primary cold leg piping",
            description="Cold leg piping from heat exchanger outlet to reactor inlet.",
            zone="primary loop cold leg",
            fluid=_salt_name(scope),
            material="Hastelloy-N class alloy",
            design_temperature_c=nominal_temp - 100.0,
            design_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow,
            basis=_basis(basis_status, "Cold leg piping returns cooled salt to reactor.", refs),
        )
    )

    # P-206/208: Primary expansion tank
    components.append(
        ComponentSpec(
            tag=f"P-{next_tag + 2}",
            system_id="primary_circulation",
            kind="expansion_tank",
            name="Primary expansion tank",
            description="Expansion tank for primary circuit to accommodate thermal expansion and maintain pressure.",
            zone="primary auxiliary",
            fluid=_salt_name(scope),
            material="Hastelloy-N vessel",
            design_temperature_c=nominal_temp,
            design_pressure_bar_g=primary_bar + 0.5,
            basis=_basis(basis_status, "Expansion tank accommodates thermal expansion of primary salt.", refs),
        )
    )

    # P-207/209-210/212: Primary drain valves (2-3 valves)
    components.extend(
        _create_piping_valves(
            base_tag=f"P-{next_tag + 3}",
            system_id="primary_circulation",
            segments=[
                ("Primary loop isolation valve 1", "isolation_valve"),
                ("Primary loop isolation valve 2", "isolation_valve"),
                ("Primary loop drain valve", "drain_valve"),
            ],
            zone="primary piping",
            fluid=_salt_name(scope),
            material="Hastelloy-N valve bodies",
            design_temperature_c=nominal_temp,
            design_pressure_bar_g=primary_bar,
            status=basis_status,
            refs=refs,
        )
    )

    # P-211/213-212/214: Flow measurement stations (2 locations)
    next_tag + 6
    components.extend(
        _create_instrumentation_set(
            base_tag=f"P-{next_tag + 6}",
            system_id="primary_circulation",
            locations=[
                ("primary hot leg", "flow"),
                ("primary cold leg", "flow"),
            ],
            zone="primary loop",
            status=basis_status,
            refs=refs,
        )
    )

    # Update assumptions
    assumptions.extend(
        [
            f"Primary circulation system synthesized with {num_pumps} pumps in parallel configuration.",
            "Primary loop piping sized for nominal flow with adequate margin for thermal expansion.",
            "Flow measurement provided at hot and cold leg locations for process control and protection.",
        ]
    )

    # ========================================================================
    # Add interfaces for primary circulation
    # ========================================================================

    interfaces.append(
        InterfaceSpec(
            tag="L-200",
            source_tag="R-100",
            target_tag=f"P-{next_tag}",
            medium=_salt_name(scope),
            role="primary hot leg",
            nominal_temperature_c=nominal_temp,
            nominal_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow,
            radioactivity_class="radioactive" if dv.fuel_form == "circulating_liquid_fuel" else "activated",
            basis=_basis(basis_status, "Hot leg interface from reactor to heat exchangers.", refs),
        )
    )

    interfaces.append(
        InterfaceSpec(
            tag="L-201",
            source_tag=f"P-{next_tag + 1}",
            target_tag="R-100",
            medium=_salt_name(scope),
            role="primary cold leg",
            nominal_temperature_c=nominal_temp - 100.0,
            nominal_pressure_bar_g=primary_bar,
            nominal_flow_kg_s=primary_flow,
            radioactivity_class="radioactive" if dv.fuel_form == "circulating_liquid_fuel" else "activated",
            basis=_basis(basis_status, "Cold leg interface from heat exchangers to reactor.", refs),
        )
    )

    # ========================================================================
    # PRIMARY HEAT EXCHANGERS (E-220 to E-228)
    # ========================================================================

    num_hx = 4 if detail_level == "comprehensive" else 2
    components.extend(
        _create_heat_exchangers(
            base_tag="E-220",
            system_id="primary_heat_exchangers",
            count=num_hx,
            zone="heat exchanger cell",
            fluid=_salt_name(scope),
            material="Hastelloy-N shell and tubes",
            design_temperature_c=nominal_temp,
            design_pressure_bar_g=primary_bar,
            status=basis_status,
            refs=refs,
            name_prefix="Primary heat exchanger",
        )
    )

    # ========================================================================
    # Add critical components for Step3/Step4 compatibility
    # These mirror the original _components() to ensure existing code works
    # ========================================================================

    # Chemistry system (simplified from original)
    components.append(
        ComponentSpec(
            tag="C-500",
            system_id="salt_sampling",
            kind="chemistry_skid",
            name="Chemistry and redox control skid",
            description="Sampling, impurity accounting, redox control additions, and corrosion coupon management.",
            zone="chemistry and sample cell",
            fluid=_salt_name(scope),
            material="Salt-compatible instrumentation and handling hardware",
            design_temperature_c=design_temp,
            design_pressure_bar_g=primary_bar,
            basis=_basis(basis_status, "Chemistry control for salt composition and redox management.", refs),
        )
    )

    # Cover gas system
    components.append(
        ComponentSpec(
            tag="V-600",
            system_id="cover_gas_supply",
            kind="cover_gas_vessel",
            name="Cover gas / helium inventory vessel",
            description="Clean cover-gas supply and pressure-balance interface for reactor headspace.",
            zone="gas management enclosure",
            fluid="helium cover gas",
            material="High-temperature gas service vessel",
            design_temperature_c=min(350.0, nominal_temp),
            design_pressure_bar_g=primary_bar + 1.0,
            basis=_basis(basis_status, "Cover gas supply maintains reactor headspace pressure.", refs),
        )
    )

    # Off-gas treatment
    components.append(
        ComponentSpec(
            tag="OG-610",
            system_id="offgas_treatment",
            kind="offgas_holdup",
            name="Off-gas holdup and cleanup train",
            description="Holdup, filtration, delay beds, and cleanup for fission product and tritium management.",
            zone="off-gas treatment cell",
            fluid="helium with fission products",
            material="Shielded holdup tanks and charcoal beds",
            design_pressure_bar_g=primary_bar + 0.5,
            basis=_basis(basis_status, "Off-gas system manages gaseous fission products and tritium.", refs),
        )
    )

    # Fuel handling (if circulating liquid fuel)
    if dv.fuel_form == "circulating_liquid_fuel":
        components.append(
            ComponentSpec(
                tag="F-400",
                system_id="fuel_addition",
                kind="fuel_feed",
                name="Fuel makeup and addition skid",
                description="Fuel receipt, transfer, makeup addition, and shielded connection system.",
                zone="fuel handling cell",
                fluid=_salt_name(scope),
                material="Shielded salt-compatible process equipment",
                design_temperature_c=design_temp,
                design_pressure_bar_g=primary_bar,
                basis=_basis(basis_status, "Fuel addition system for makeup and batch operations.", refs),
            )
        )

        interfaces.append(
            InterfaceSpec(
                tag="L-400",
                source_tag="F-400",
                target_tag="R-100",
                medium=_salt_name(scope),
                role="fuel makeup / batch transfer",
                nominal_temperature_c=minimum_temp + 20.0,
                nominal_pressure_bar_g=primary_bar,
                nominal_flow_kg_s=max(primary_flow * 0.01, 0.1),
                radioactivity_class="radioactive",
                basis=_basis(basis_status, "Fuel transfer interface from addition system to reactor.", refs),
            )
        )

    # Shutdown and drain system (if present)
    if dv.drain_system != "none_applicable":
        components.append(
            ComponentSpec(
                tag="D-700",
                system_id="drain_tanks",
                kind="drain_tank",
                name="Primary drain tank",
                description="Passively cooled drain tank for safe shutdown inventory retention.",
                zone="drain tank cell",
                fluid=_salt_name(scope),
                material="Hastelloy-N drain vessel",
                design_temperature_c=design_temp,
                design_pressure_bar_g=0.5,
                basis=_basis(basis_status, "Drain tank provides passive shutdown heat removal.", refs),
            )
        )

        if dv.drain_system == "freeze_plug_and_drain_tank":
            components.append(
                ComponentSpec(
                    tag="FP-701",
                    system_id="freeze_plug_system",
                    kind="freeze_plug",
                    name="Freeze plug actuator assembly",
                    description="Freeze plug with active cooling and passive melting for drain initiation.",
                    zone="drain line / reactor vessel interface",
                    fluid=_salt_name(scope),
                    material="Freeze plug assembly with cooling jacket",
                    design_temperature_c=design_temp,
                    fail_safe_position="melt on loss of cooling",
                    basis=_basis(basis_status, "Freeze plug enables passive drain on loss of cooling.", refs),
                )
            )

            interfaces.append(
                InterfaceSpec(
                    tag="L-700",
                    source_tag="R-100",
                    target_tag="D-700",
                    medium=_salt_name(scope),
                    role="passive protective drain path",
                    nominal_temperature_c=nominal_temp,
                    nominal_pressure_bar_g=0.1,
                    nominal_flow_kg_s=primary_flow * 0.5,
                    radioactivity_class="radioactive" if dv.fuel_form == "circulating_liquid_fuel" else "activated",
                    basis=_basis(basis_status, "Drain interface for passive shutdown inventory transfer.", refs),
                )
            )

    # Secondary/intermediate system (if present)
    if dv.intermediate_loop == "present":
        components.extend(
            _create_pump_set(
                base_tag="P-600",
                system_id="secondary_circulation",
                count=2,
                zone="secondary pump cell",
                fluid="secondary salt (NaNO3-KNO3 or FLiNaK)",
                material="Stainless steel or Hastelloy-N",
                design_temperature_c=secondary_hot,
                kind="secondary_pump",
                design_pressure_bar_g=secondary_bar,
                nominal_flow_kg_s=secondary_flow,
                status=basis_status,
                refs=refs,
                name_prefix="Secondary circulation pump",
            )
        )

        components.extend(
            _create_heat_exchangers(
                base_tag="IHX-320",
                system_id="intermediate_hx",
                count=2,
                zone="intermediate heat exchanger cell",
                fluid="secondary salt",
                material="Stainless steel shell and tubes",
                design_temperature_c=secondary_hot,
                design_pressure_bar_g=secondary_bar,
                status=basis_status,
                refs=refs,
                name_prefix="Intermediate heat exchanger",
            )
        )

        interfaces.extend(
            [
                InterfaceSpec(
                    tag="L-600",
                    source_tag="E-220",
                    target_tag="P-600",
                    medium="secondary salt",
                    role="secondary hot leg",
                    nominal_temperature_c=secondary_hot,
                    nominal_pressure_bar_g=secondary_bar,
                    nominal_flow_kg_s=secondary_flow,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Secondary hot leg from primary HX to intermediate HX.", refs),
                ),
                InterfaceSpec(
                    tag="L-601",
                    source_tag="IHX-320",
                    target_tag="E-220",
                    medium="secondary salt",
                    role="secondary cold leg",
                    nominal_temperature_c=secondary_hot - 100.0,
                    nominal_pressure_bar_g=secondary_bar,
                    nominal_flow_kg_s=secondary_flow,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Secondary cold leg return to primary HX.", refs),
                ),
            ]
        )

    # Power conversion interface (if defined)
    if dv.power_conversion != "not_yet_defined":
        components.append(
            ComponentSpec(
                tag="PB-700",
                system_id="power_conversion",
                kind="power_block",
                name=f"{dv.power_conversion.replace('_', ' ').title()} power block interface",
                description=f"Heat transfer interface to {dv.power_conversion} power conversion system.",
                zone="power conversion boundary",
                fluid="working fluid per conversion mode",
                material="Heat exchanger and control interface hardware",
                design_temperature_c=secondary_hot if dv.intermediate_loop == "present" else nominal_temp - 50.0,
                design_pressure_bar_g=secondary_bar if dv.intermediate_loop == "present" else primary_bar,
                basis=_basis(basis_status, "Power block interface for heat utilization.", refs),
            )
        )

        components.append(
            ComponentSpec(
                tag="UHS-800",
                system_id="auxiliary_heat_removal",
                kind="ultimate_heat_sink",
                name="Ultimate heat sink",
                description="Final heat rejection to atmosphere, cooling tower, or service water.",
                zone="heat rejection area",
                fluid="air / water",
                material="Air-cooled or water-cooled heat rejection equipment",
                design_temperature_c=sink_ref + 20.0,
                basis=_basis(basis_status, "Ultimate heat sink for final heat rejection.", refs),
            )
        )

    # Auxiliary heat removal (always present)
    components.append(
        ComponentSpec(
            tag="AHR-801",
            system_id="auxiliary_heat_removal",
            kind="decay_heat_remover",
            name="Auxiliary / decay heat removal train",
            description="Independent heat removal path for cell cooling and long-term shutdown heat rejection.",
            zone="auxiliary systems cell",
            fluid="air / secondary salt / service fluid",
            material="Functional containment and cooling hardware",
            basis=_basis(basis_status, "Auxiliary heat removal for loss-of-flow / loss-of-heat-sink events.", refs),
        )
    )

    # Containment and shielding
    components.append(
        ComponentSpec(
            tag="CN-1000",
            system_id="containment_structure",
            kind="containment",
            name="Functional containment and shielding boundary",
            description="Low-pressure functional containment, shield blocks, monitored penetrations, and filtered release boundary.",
            zone="reactor cell and surrounding shield",
            material="Concrete, steel shell, penetrations, and filtered vent structures",
            design_pressure_bar_g=0.2,
            basis=_basis(basis_status, "Functional containment barrier for all selected architectures.", refs),
        )
    )

    # Electrical power distribution
    components.append(
        ComponentSpec(
            tag="EL-900",
            system_id="normal_power",
            kind="electrical_distribution",
            name="Electrical distribution and UPS interface",
            description="Normal power, UPS-backed instrumentation power, and grounding infrastructure.",
            zone="electrical rooms",
            material="Switchgear, transformers, UPS units, and grounding grid",
            basis=_basis(basis_status, "Electrical power distribution for all plant loads.", refs),
        )
    )

    # ========================================================================
    # ADD AUXILIARY SYSTEM INTERFACES (connects previously disconnected components)
    # ========================================================================

    # Off-gas system interfaces
    if any(c.tag.startswith("OG-") for c in components):
        interfaces.append(
            InterfaceSpec(
                tag="L-300",
                source_tag="R-100",
                target_tag="OG-301",
                medium="cover gas / off-gas",
                role="off-gas collection from reactor headspace",
                nominal_temperature_c=nominal_temp - 50.0,
                nominal_pressure_bar_g=primary_bar,
                nominal_flow_kg_s=max(primary_flow * 0.001, 0.01),
                radioactivity_class="radioactive",
                basis=_basis(basis_status, "Off-gas interface collects fission products and noble gases.", refs),
            )
        )

    # Cover gas interfaces
    if any(c.tag.startswith("V-3") for c in components):
        interfaces.append(
            InterfaceSpec(
                tag="L-310",
                source_tag="V-301",
                target_tag="R-100",
                medium="inert cover gas (helium or argon)",
                role="cover gas supply to reactor headspace",
                nominal_temperature_c=minimum_temp,
                nominal_pressure_bar_g=primary_bar + 0.1,
                nominal_flow_kg_s=max(primary_flow * 0.0005, 0.005),
                radioactivity_class="clean",
                basis=_basis(basis_status, "Cover gas maintains inert headspace and pressure control.", refs),
            )
        )

    # Auxiliary heat removal interfaces
    interfaces.extend(
        [
            InterfaceSpec(
                tag="L-800",
                source_tag="R-100",
                target_tag="AHR-801",
                medium="thermal radiation and natural circulation",
                role="passive decay heat removal from reactor",
                nominal_temperature_c=nominal_temp,
                nominal_pressure_bar_g=0.0,
                nominal_flow_kg_s=max(power * 0.03, 0.5),  # ~3% of thermal power as decay heat
                radioactivity_class="non-radioactive",
                basis=_basis(basis_status, "Auxiliary heat removal provides passive shutdown cooling.", refs),
            ),
        ]
    )

    # Power block and heat sink interfaces (if present)
    if any(c.tag.startswith("PB-") for c in components):
        if dv.intermediate_loop == "present":
            # Secondary loop to power block
            interfaces.extend(
                [
                    InterfaceSpec(
                        tag="L-700-hot",
                        source_tag="IHX-320",
                        target_tag="PB-700",
                        medium="tertiary working fluid (steam/water/CO2)",
                        role="hot leg to power conversion",
                        nominal_temperature_c=secondary_hot - 20.0,
                        nominal_pressure_bar_g=secondary_bar - 1.0,
                        nominal_flow_kg_s=secondary_flow,
                        radioactivity_class="non-radioactive",
                        basis=_basis(basis_status, "Tertiary loop delivers heat to power conversion.", refs),
                    ),
                    InterfaceSpec(
                        tag="L-700-cold",
                        source_tag="PB-700",
                        target_tag="IHX-320",
                        medium="tertiary working fluid return",
                        role="cold leg from power conversion",
                        nominal_temperature_c=sink_ref + 30.0,
                        nominal_pressure_bar_g=secondary_bar - 2.0,
                        nominal_flow_kg_s=secondary_flow,
                        radioactivity_class="non-radioactive",
                        basis=_basis(basis_status, "Cooled tertiary fluid returns to intermediate HX.", refs),
                    ),
                ]
            )
        else:
            # Direct primary to power block (less common)
            interfaces.extend(
                [
                    InterfaceSpec(
                        tag="L-700-hot",
                        source_tag="E-220",
                        target_tag="PB-700",
                        medium="secondary salt to power block",
                        role="hot leg to power conversion",
                        nominal_temperature_c=secondary_hot if dv.intermediate_loop == "present" else nominal_temp - 50.0,
                        nominal_pressure_bar_g=secondary_bar,
                        nominal_flow_kg_s=secondary_flow,
                        radioactivity_class="non-radioactive",
                        basis=_basis(basis_status, "Heat delivery to power conversion system.", refs),
                    ),
                ]
            )

    # Ultimate heat sink interfaces
    if any(c.tag.startswith("UHS-") for c in components):
        interfaces.extend(
            [
                InterfaceSpec(
                    tag="L-801",
                    source_tag="PB-700",
                    target_tag="UHS-800",
                    medium="rejected heat to atmosphere/cooling water",
                    role="waste heat rejection",
                    nominal_temperature_c=sink_ref + 10.0,
                    nominal_pressure_bar_g=0.0,
                    nominal_flow_kg_s=power * 0.65,  # ~65% heat rejection at typical efficiency
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Final heat rejection to ultimate heat sink.", refs),
                ),
                InterfaceSpec(
                    tag="L-802",
                    source_tag="AHR-801",
                    target_tag="UHS-800",
                    medium="auxiliary cooling heat transfer",
                    role="decay heat rejection",
                    nominal_temperature_c=sink_ref + 5.0,
                    nominal_pressure_bar_g=0.0,
                    nominal_flow_kg_s=power * 0.03,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Auxiliary heat removal path to ultimate heat sink.", refs),
                ),
            ]
        )

    # ========================================================================
    # ADD DETAIL-LEVEL-SPECIFIC COMPONENTS
    # ========================================================================

    if detail_level in ["detailed", "comprehensive"]:
        # Add instrumentation components for detailed levels
        instruments_detailed = []
        for i in range(1, 9):
            instruments_detailed.append(
                ComponentSpec(
                    tag=f"TT-20{i}",
                    system_id="process_instrumentation",
                    kind="temperature_transmitter",
                    name=f"Temperature transmitter {i}",
                    description=f"Redundant temperature measurement point {i} in primary loop.",
                    zone="reactor cell",
                    material="Thermocouple or RTD with transmitter",
                    design_temperature_c=design_temp,
                    basis=_basis(basis_status, "Distributed temperature monitoring for primary loop.", refs),
                )
            )
        components.extend(instruments_detailed)

        # Add pressure and flow instrumentation
        for i in range(1, 5):
            components.extend(
                [
                    ComponentSpec(
                        tag=f"PT-30{i}",
                        system_id="process_instrumentation",
                        kind="pressure_transmitter",
                        name=f"Pressure transmitter {i}",
                        description=f"Pressure monitoring point {i} in primary system.",
                        zone="reactor cell",
                        material="Pressure transmitter with process isolator",
                        design_pressure_bar_g=primary_bar * 1.5,
                        basis=_basis(basis_status, "Distributed pressure monitoring.", refs),
                    ),
                    ComponentSpec(
                        tag=f"FT-40{i}",
                        system_id="process_instrumentation",
                        kind="flow_transmitter",
                        name=f"Flow transmitter {i}",
                        description=f"Flow measurement point {i} for primary circulation.",
                        zone="primary loop",
                        material="Magnetic flowmeter or venturi with DP transmitter",
                        nominal_flow_kg_s=primary_flow / num_pumps,
                        basis=_basis(basis_status, "Flow monitoring for each circulation loop.", refs),
                    ),
                ]
            )

        # Add valve components for detailed level
        for i in range(1, 7):
            components.append(
                ComponentSpec(
                    tag=f"V-50{i}",
                    system_id="primary_piping_valves",
                    kind="isolation_valve",
                    name=f"Primary isolation valve {i}",
                    description="Isolation valve for maintenance or emergency isolation.",
                    zone="primary piping",
                    fluid=_salt_name(scope),
                    material="High-temperature valve with salt-compatible seals",
                    design_temperature_c=design_temp,
                    design_pressure_bar_g=primary_bar,
                    fail_safe_position="last position on loss of power",
                    basis=_basis(basis_status, "Isolation valves for system segmentation.", refs),
                )
            )

        # Add secondary loop valves and instrumentation
        for i in range(1, 5):
            components.extend(
                [
                    ComponentSpec(
                        tag=f"V-60{i}",
                        system_id="secondary_piping_valves",
                        kind="control_valve",
                        name=f"Secondary control valve {i}",
                        description=f"Flow control valve {i} in secondary loop.",
                        zone="secondary piping",
                        fluid="secondary salt",
                        material="Control valve with pneumatic actuator",
                        design_temperature_c=secondary_hot,
                        design_pressure_bar_g=secondary_bar,
                        fail_safe_position="fail open",
                        basis=_basis(basis_status, "Secondary loop flow control.", refs),
                    ),
                    ComponentSpec(
                        tag=f"TT-70{i}",
                        system_id="process_instrumentation",
                        kind="temperature_transmitter",
                        name=f"Secondary temperature transmitter {i}",
                        description=f"Temperature monitoring in secondary loop {i}.",
                        zone="secondary piping",
                        material="Thermocouple with transmitter",
                        design_temperature_c=secondary_hot,
                        basis=_basis(basis_status, "Secondary loop temperature monitoring.", refs),
                    ),
                ]
            )

        # Add chemistry and sampling components for detailed levels
        components.extend(
            [
                ComponentSpec(
                    tag="CS-400",
                    system_id="salt_sampling",
                    kind="sampling_station",
                    name="Salt sampling and analysis station",
                    description="Sampling system for primary salt chemistry and impurity monitoring.",
                    zone="chemistry cell",
                    fluid=_salt_name(scope),
                    material="Sampling lines and analysis equipment",
                    design_temperature_c=nominal_temp,
                    design_pressure_bar_g=primary_bar,
                    basis=_basis(basis_status, "Chemistry monitoring ensures salt quality.", refs),
                ),
                ComponentSpec(
                    tag="RC-410",
                    system_id="redox_control",
                    kind="redox_controller",
                    name="Redox potential control system",
                    description="Chemical addition system for redox potential management and corrosion control.",
                    zone="chemistry cell",
                    fluid="reducing gas (H2) or oxidizing additives",
                    material="Gas control and injection equipment",
                    design_temperature_c=minimum_temp,
                    basis=_basis(basis_status, "Redox control mitigates corrosion.", refs),
                ),
                ComponentSpec(
                    tag="OG-302",
                    system_id="offgas_collection",
                    kind="offgas_compressor",
                    name="Off-gas compression system",
                    description="Compressor for off-gas collection and transfer to holdup volume.",
                    zone="off-gas cell",
                    fluid="noble gases and volatile fission products",
                    material="Hermetic compressor",
                    design_temperature_c=minimum_temp,
                    design_pressure_bar_g=5.0,
                    basis=_basis(basis_status, "Compression enables off-gas storage and decay.", refs),
                ),
                ComponentSpec(
                    tag="OG-303",
                    system_id="offgas_treatment",
                    kind="offgas_filter",
                    name="Off-gas filtration and scrubber",
                    description="Particulate filters and chemical scrubbers for off-gas cleanup before holdup.",
                    zone="off-gas cell",
                    fluid="off-gas stream",
                    material="HEPA filters and chemical scrubbers",
                    design_temperature_c=minimum_temp,
                    basis=_basis(basis_status, "Off-gas cleanup reduces release of particulates.", refs),
                ),
                ComponentSpec(
                    tag="OG-304",
                    system_id="offgas_disposal",
                    kind="stack_release",
                    name="Monitored stack release point",
                    description="Final release point with radiation monitoring for delayed off-gas after holdup decay.",
                    zone="off-gas release",
                    fluid="decayed noble gases",
                    material="Stack and radiation monitors",
                    basis=_basis(basis_status, "Monitored release after adequate decay holdup time.", refs),
                ),
                ComponentSpec(
                    tag="CV-350",
                    system_id="containment_ventilation",
                    kind="ventilation_system",
                    name="Containment ventilation and filtering",
                    description="HVAC system for cell atmosphere control with HEPA filtration.",
                    zone="containment cells",
                    fluid="cell atmosphere (air or inert gas)",
                    material="HVAC equipment and HEPA filter banks",
                    basis=_basis(basis_status, "Cell ventilation maintains sub-atmospheric pressure and air quality.", refs),
                ),
                ComponentSpec(
                    tag="SC-810",
                    system_id="shield_cooling",
                    kind="shield_cooler",
                    name="Biological shield cooling system",
                    description="Active cooling for concrete biological shields to prevent degradation.",
                    zone="shield structures",
                    fluid="cooling water or air",
                    material="Embedded cooling pipes and circulation equipment",
                    basis=_basis(basis_status, "Shield cooling prevents thermal degradation of concrete.", refs),
                ),
            ]
        )

        # Add interfaces for new detailed components
        interfaces.extend(
            [
                InterfaceSpec(
                    tag="L-400",
                    source_tag="R-100",
                    target_tag="CS-400",
                    medium=_salt_name(scope),
                    role="salt sampling extraction",
                    nominal_temperature_c=nominal_temp,
                    nominal_pressure_bar_g=primary_bar,
                    nominal_flow_kg_s=0.01,
                    radioactivity_class="radioactive",
                    basis=_basis(basis_status, "Sampling interface for chemistry monitoring.", refs),
                ),
                InterfaceSpec(
                    tag="L-411",
                    source_tag="RC-410",
                    target_tag="R-100",
                    medium="redox control gas",
                    role="chemical addition for redox control",
                    nominal_temperature_c=minimum_temp,
                    nominal_pressure_bar_g=primary_bar + 0.5,
                    nominal_flow_kg_s=0.001,
                    radioactivity_class="clean",
                    basis=_basis(basis_status, "Redox control gas injection interface.", refs),
                ),
                InterfaceSpec(
                    tag="L-302",
                    source_tag="OG-301",
                    target_tag="OG-302",
                    medium="raw off-gas",
                    role="off-gas collection to compression",
                    nominal_temperature_c=minimum_temp,
                    nominal_pressure_bar_g=primary_bar - 0.1,
                    nominal_flow_kg_s=0.01,
                    radioactivity_class="radioactive",
                    basis=_basis(basis_status, "Off-gas collection to compression system.", refs),
                ),
                InterfaceSpec(
                    tag="L-303",
                    source_tag="OG-302",
                    target_tag="OG-303",
                    medium="compressed off-gas",
                    role="off-gas to treatment",
                    nominal_temperature_c=minimum_temp,
                    nominal_pressure_bar_g=5.0,
                    nominal_flow_kg_s=0.01,
                    radioactivity_class="radioactive",
                    basis=_basis(basis_status, "Compressed off-gas to filtration and scrubbing.", refs),
                ),
                InterfaceSpec(
                    tag="L-304",
                    source_tag="OG-303",
                    target_tag="OG-304",
                    medium="treated off-gas",
                    role="off-gas to holdup and release",
                    nominal_temperature_c=minimum_temp,
                    nominal_pressure_bar_g=4.0,
                    nominal_flow_kg_s=0.01,
                    radioactivity_class="radioactive",
                    basis=_basis(basis_status, "Treated off-gas to monitored release after decay.", refs),
                ),
            ]
        )

    # Add comprehensive-level components (balance of plant details)
    if detail_level == "comprehensive":
        # Add extensive piping segments for comprehensive visualization
        pipe_segments = []
        for i in range(1, 21):  # 20 primary piping segments
            pipe_segments.append(
                ComponentSpec(
                    tag=f"PP-10{i:02d}",
                    system_id="primary_piping_valves",
                    kind="pipe_segment",
                    name=f"Primary piping segment {i}",
                    description=f"Primary loop piping run {i}.",
                    zone="primary piping",
                    fluid=_salt_name(scope),
                    material="Hastelloy-N piping with insulation",
                    design_temperature_c=design_temp,
                    design_pressure_bar_g=primary_bar,
                    basis=_basis(basis_status, "Primary piping network segment.", refs),
                )
            )
        for i in range(1, 16):  # 15 secondary piping segments
            pipe_segments.append(
                ComponentSpec(
                    tag=f"SP-20{i:02d}",
                    system_id="secondary_piping_valves",
                    kind="pipe_segment",
                    name=f"Secondary piping segment {i}",
                    description=f"Secondary loop piping run {i}.",
                    zone="secondary piping",
                    fluid="secondary salt",
                    material="Stainless steel piping with insulation",
                    design_temperature_c=secondary_hot,
                    design_pressure_bar_g=secondary_bar,
                    basis=_basis(basis_status, "Secondary piping network segment.", refs),
                )
            )
        components.extend(pipe_segments)

        # Add additional instrumentation for comprehensive
        for i in range(1, 11):
            components.extend(
                [
                    ComponentSpec(
                        tag=f"LT-80{i}",
                        system_id="process_instrumentation",
                        kind="level_transmitter",
                        name=f"Level transmitter {i}",
                        description=f"Level monitoring for tank or vessel {i}.",
                        zone="process area",
                        material="Level transmitter with appropriate range",
                        basis=_basis(basis_status, "Level monitoring for inventory tracking.", refs),
                    ),
                    ComponentSpec(
                        tag=f"RM-90{i}",
                        system_id="radiation_monitoring",
                        kind="radiation_monitor",
                        name=f"Radiation monitor {i}",
                        description=f"Area radiation monitor {i} for worker protection.",
                        zone="plant areas",
                        material="Gamma and neutron radiation detector",
                        basis=_basis(basis_status, "Radiation monitoring for occupational safety.", refs),
                    ),
                ]
            )

        # Add comprehensive heat exchanger details (tubes, headers, etc.)
        hx_details = []
        for hx_num in range(num_hx):
            for detail_num in range(1, 4):
                hx_details.append(
                    ComponentSpec(
                        tag=f"E-22{hx_num}-D{detail_num}",
                        system_id="primary_heat_exchangers",
                        kind="hx_component",
                        name=f"HX-{hx_num} detail component {detail_num}",
                        description=f"Heat exchanger internal component: {'tube bundle' if detail_num == 1 else 'shell header' if detail_num == 2 else 'support structure'}.",
                        zone="heat exchanger cell",
                        material="Hastelloy-N",
                        design_temperature_c=nominal_temp,
                        design_pressure_bar_g=primary_bar,
                        basis=_basis(basis_status, "Heat exchanger detailed component.", refs),
                    )
                )
        components.extend(hx_details)

        # Add pump details (impeller, casing, motor, etc.)
        for pump_num in range(num_pumps):
            components.extend(
                [
                    ComponentSpec(
                        tag=f"P-20{pump_num}-M",
                        system_id="primary_circulation",
                        kind="pump_motor",
                        name=f"Primary pump {pump_num} motor",
                        description=f"Electric motor for primary pump {pump_num}.",
                        zone="primary pump cell",
                        material="Electric motor with VFD",
                        basis=_basis(basis_status, "Pump motor provides circulation power.", refs),
                    ),
                    ComponentSpec(
                        tag=f"P-20{pump_num}-I",
                        system_id="primary_circulation",
                        kind="pump_impeller",
                        name=f"Primary pump {pump_num} impeller",
                        description=f"Impeller assembly for primary pump {pump_num}.",
                        zone="primary pump cell",
                        fluid=_salt_name(scope),
                        material="Hastelloy-N impeller",
                        design_temperature_c=nominal_temp,
                        basis=_basis(basis_status, "Pump impeller provides fluid momentum.", refs),
                    ),
                    ComponentSpec(
                        tag=f"P-20{pump_num}-S",
                        system_id="primary_circulation",
                        kind="pump_seal",
                        name=f"Primary pump {pump_num} shaft seal",
                        description="Mechanical seal assembly for shaft penetration.",
                        zone="primary pump cell",
                        material="Mechanical seal or frozen seal",
                        design_temperature_c=nominal_temp,
                        design_pressure_bar_g=primary_bar,
                        basis=_basis(basis_status, "Shaft seal prevents leakage.", refs),
                    ),
                ]
            )

        # Add balance of plant systems
        components.extend(
            [
                ComponentSpec(
                    tag="SW-500",
                    system_id="service_water",
                    kind="service_water_system",
                    name="Service water distribution system",
                    description="Non-safety-related service water for plant support systems and cooling.",
                    zone="service water area",
                    fluid="demineralized water",
                    material="Stainless steel piping and pumps",
                    design_pressure_bar_g=10.0,
                    basis=_basis(basis_status, "Service water supports auxiliary cooling needs.", refs),
                ),
                ComponentSpec(
                    tag="IA-510",
                    system_id="instrument_air",
                    kind="instrument_air_system",
                    name="Instrument air compression and distribution",
                    description="Compressed air system for pneumatic actuators and instruments.",
                    zone="mechanical systems area",
                    fluid="compressed air",
                    material="Air compressors and distribution piping",
                    design_pressure_bar_g=8.0,
                    basis=_basis(basis_status, "Instrument air provides pneumatic actuation.", refs),
                ),
                ComponentSpec(
                    tag="FP-520",
                    system_id="fire_protection",
                    kind="fire_suppression",
                    name="Fire detection and suppression system",
                    description="Fire detection, alarm, and automated suppression for plant areas.",
                    zone="plant-wide",
                    fluid="water or inert gas",
                    material="Fire detection and suppression equipment",
                    basis=_basis(basis_status, "Fire protection for plant safety.", refs),
                ),
                ComponentSpec(
                    tag="RW-530",
                    system_id="radioactive_waste",
                    kind="waste_storage",
                    name="Radioactive waste storage and processing",
                    description="Collection, processing, and storage of solid and liquid radioactive waste.",
                    zone="radioactive waste area",
                    fluid="various waste streams",
                    material="Shielded tanks and processing equipment",
                    basis=_basis(basis_status, "Waste management for operational wastes.", refs),
                ),
                ComponentSpec(
                    tag="CR-900",
                    system_id="control_facilities",
                    kind="control_room",
                    name="Main control room",
                    description="Staffed control room with operator interface, displays, and manual controls.",
                    zone="control building",
                    material="Control consoles, displays, and communication equipment",
                    basis=_basis(basis_status, "Control room for plant operation and monitoring.", refs),
                ),
                ComponentSpec(
                    tag="EP-910",
                    system_id="emergency_power",
                    kind="diesel_generator",
                    name="Emergency diesel generator",
                    description="Standby generator for loss of normal power scenarios.",
                    zone="electrical building",
                    fluid="diesel fuel",
                    material="Diesel generator set with fuel tank",
                    basis=_basis(basis_status, "Emergency power for safety systems.", refs),
                ),
                ComponentSpec(
                    tag="UPS-920",
                    system_id="ups_system",
                    kind="ups_battery_bank",
                    name="Uninterruptible power supply",
                    description="Battery-backed UPS for critical instrumentation and control during transients.",
                    zone="electrical room",
                    material="UPS units and battery banks",
                    basis=_basis(basis_status, "UPS provides continuous power to safety systems.", refs),
                ),
            ]
        )

        # Add more comprehensive instrumentation and control components
        for i in range(1, 21):  # 20 additional control system components
            components.append(
                ComponentSpec(
                    tag=f"CS-10{i:02d}",
                    system_id="control_system",
                    kind="controller",
                    name=f"Process controller {i}",
                    description=f"PID controller {i} for process control loops.",
                    zone="control system",
                    material="Digital controller with I/O modules",
                    basis=_basis(basis_status, "Process controllers implement control algorithms.", refs),
                )
            )

        # Add electrical distribution components
        for i in range(1, 11):
            components.extend(
                [
                    ComponentSpec(
                        tag=f"PNL-{i}",
                        system_id="normal_power",
                        kind="electrical_panel",
                        name=f"Electrical distribution panel {i}",
                        description=f"Power distribution panel {i} for plant loads.",
                        zone="electrical rooms",
                        material="Switchgear and circuit breakers",
                        basis=_basis(basis_status, "Electrical panels distribute power to loads.", refs),
                    ),
                    ComponentSpec(
                        tag=f"TR-{i}",
                        system_id="normal_power",
                        kind="transformer",
                        name=f"Power transformer {i}",
                        description=f"Voltage transformation unit {i}.",
                        zone="electrical yard",
                        material="Oil-filled or dry-type transformer",
                        basis=_basis(basis_status, "Transformers provide voltage levels for different loads.", refs),
                    ),
                ]
            )

        # Add HVAC components for comprehensive detail
        for i in range(1, 7):
            components.extend(
                [
                    ComponentSpec(
                        tag=f"HVAC-{i}",
                        system_id="cell_hvac",
                        kind="hvac_unit",
                        name=f"HVAC unit {i}",
                        description=f"Heating, ventilation, and air conditioning unit {i} for plant areas.",
                        zone=f"plant area {i}",
                        fluid="conditioned air",
                        material="HVAC equipment with filters and controls",
                        basis=_basis(basis_status, "HVAC maintains environmental conditions.", refs),
                    ),
                    ComponentSpec(
                        tag=f"HEPA-{i}",
                        system_id="containment_ventilation",
                        kind="hepa_filter",
                        name=f"HEPA filter bank {i}",
                        description=f"High-efficiency particulate air filter bank {i}.",
                        zone=f"ventilation system {i}",
                        fluid="exhaust air",
                        material="HEPA filter assemblies",
                        basis=_basis(basis_status, "HEPA filters prevent radioactive particulate release.", refs),
                    ),
                ]
            )

        # Add support structure components
        for i in range(1, 16):
            components.append(
                ComponentSpec(
                    tag=f"STR-{i}",
                    system_id="containment_structure",
                    kind="support_structure",
                    name=f"Structural support {i}",
                    description=f"Major structural support element {i} for equipment and piping.",
                    zone="plant structure",
                    material="Structural steel or reinforced concrete",
                    basis=_basis(basis_status, "Structural supports provide seismic and load support.", refs),
                )
            )

        # Interfaces for comprehensive-level balance of plant
        interfaces.extend(
            [
                InterfaceSpec(
                    tag="L-500",
                    source_tag="SW-500",
                    target_tag="UHS-800",
                    medium="service cooling water",
                    role="cooling water supply to heat sink",
                    nominal_temperature_c=sink_ref,
                    nominal_pressure_bar_g=5.0,
                    nominal_flow_kg_s=power * 0.5,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Service water provides cooling medium to heat rejection.", refs),
                ),
                InterfaceSpec(
                    tag="L-510",
                    source_tag="IA-510",
                    target_tag="R-100",
                    medium="instrument air",
                    role="pneumatic control air supply",
                    nominal_temperature_c=minimum_temp,
                    nominal_pressure_bar_g=7.0,
                    nominal_flow_kg_s=0.1,
                    radioactivity_class="clean",
                    basis=_basis(basis_status, "Instrument air for valve actuators and controls.", refs),
                ),
                InterfaceSpec(
                    tag="L-901",
                    source_tag="EL-900",
                    target_tag="CR-900",
                    medium="electrical power",
                    role="power distribution to control room",
                    nominal_temperature_c=minimum_temp,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Electrical power for control room operation.", refs),
                ),
                InterfaceSpec(
                    tag="L-911",
                    source_tag="EP-910",
                    target_tag="EL-900",
                    medium="emergency electrical power",
                    role="backup power supply",
                    nominal_temperature_c=minimum_temp,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "Emergency generator supplies power on loss of normal power.", refs),
                ),
                InterfaceSpec(
                    tag="L-921",
                    source_tag="UPS-920",
                    target_tag="EL-900",
                    medium="UPS electrical power",
                    role="uninterruptible power for critical loads",
                    nominal_temperature_c=minimum_temp,
                    radioactivity_class="non-radioactive",
                    basis=_basis(basis_status, "UPS provides continuous power to safety instrumentation.", refs),
                ),
            ]
        )

    # Update assumptions
    assumptions.extend(
        [
            f"Reactor core system synthesized with {7 if dv.neutron_spectrum != 'thermal' else 8} major components including vessel, internals, shields.",
            "Moderator and reflector system added with 7 components for thermal spectrum operation."
            if dv.neutron_spectrum == "thermal"
            else "No moderator system required for fast/epithermal spectrum.",
            "Reactivity control system includes 3 control rod assemblies with drives and position indication.",
            f"Primary heat transport synthesized with {num_hx} heat exchangers in parallel configuration.",
            "Secondary/intermediate system added with circulation pumps and heat exchangers."
            if dv.intermediate_loop == "present"
            else "No intermediate loop in this configuration.",
            "Fuel handling system added for circulating liquid fuel operations."
            if dv.fuel_form == "circulating_liquid_fuel"
            else "Static fuel configuration - no fuel handling system.",
            "Shutdown drain system added with drain tank and freeze plug."
            if dv.drain_system != "none_applicable"
            else "No drain system in this configuration.",
            f"Auxiliary systems (off-gas, chemistry, heat removal) connected via {len([i for i in interfaces if i.tag.startswith('L-')])} interfaces.",
            f"Detail level '{detail_level}' generated {len(components)} components and {len(interfaces)} interfaces.",
            "Component positions for visualization will be calculated algorithmically based on system grouping.",
            "All component tags follow systematic numbering scheme: subsystem groups in 100s intervals.",
        ]
    )

    # Return the expanded component set with interfaces and assumptions
    return components, interfaces, assumptions


def _instruments(scope: ScopeV1, defaults: SimulationDefaults) -> list[InstrumentSpec]:
    source_based = _is_msrr_like(scope)
    refs = MSRR_ARCHETYPE_REFS if source_based else ["Step 1 scope-driven autonomous synthesis"]
    basis_status = "source_based" if source_based else "generated_estimate"
    instruments = [
        InstrumentSpec(
            tag="TT-101",
            measured_variable="fuel_salt_temperature",
            service="primary salt outlet temperature",
            location_tag="R-100",
            measurement_range=f"0 to {defaults.trip_high_temp_c + 50:.0f} C",
            uncertainty="+/-2 C",
            safety_significant=True,
            basis=_basis(basis_status, "Critical thermal protection and control measurement.", refs),
        ),
        InstrumentSpec(
            tag="FT-101",
            measured_variable="primary_salt_flow",
            service="primary circulation flow",
            location_tag="P-401",
            measurement_range=f"0 to {defaults.nominal_primary_flow_kg_s * 1.2:.1f} kg/s",
            uncertainty="+/-2% of reading",
            safety_significant=True,
            basis=_basis(basis_status, "Primary flow is a critical trip and control variable.", refs),
        ),
        InstrumentSpec(
            tag="PT-101",
            measured_variable="primary_pressure",
            service="reactor / primary loop pressure",
            location_tag="R-100",
            measurement_range=f"-0.2 to {defaults.trip_high_temp_c / 100 + 8:.1f} bar(g)",
            uncertainty="+/-0.25% of span",
            safety_significant=True,
            basis=_basis(basis_status, "Primary pressure is used for protection and operator monitoring.", refs),
        ),
        InstrumentSpec(
            tag="NT-101",
            measured_variable="neutron_flux",
            service="source / intermediate / power range nuclear instrumentation",
            location_tag="R-100",
            measurement_range="startup source range through 120% rated power",
            uncertainty="configuration-dependent; modeled as calibrated ranges with channel voting",
            safety_significant=True,
            basis=_basis(basis_status, "Flux channels are required for startup, overpower protection, and operator awareness.", refs),
        ),
        InstrumentSpec(
            tag="TT-201",
            measured_variable="secondary_salt_temperature",
            service="secondary / intermediate loop hot-leg temperature",
            location_tag="E-401",
            measurement_range=f"0 to {defaults.nominal_secondary_temp_c + 150:.0f} C",
            uncertainty="+/-2 C",
            safety_significant=True,
            basis=_basis("generated_estimate", "Critical to heat-sink control and loss-of-heat-sink detection.", refs),
        ),
        InstrumentSpec(
            tag="FT-201",
            measured_variable="secondary_salt_flow",
            service="secondary / intermediate circulation flow",
            location_tag="P-601",
            measurement_range=f"0 to {defaults.nominal_secondary_flow_kg_s * 1.2:.1f} kg/s",
            uncertainty="+/-2% of reading",
            safety_significant=True,
            basis=_basis("generated_estimate", "Secondary flow is required for power conversion and heat rejection control.", refs),
        ),
        InstrumentSpec(
            tag="AIT-301",
            measured_variable="redox_potential",
            service="salt chemistry and corrosion control",
            location_tag="C-201",
            measurement_range="configured project-specific millivolt window",
            uncertainty="+/-20 mV equivalent",
            safety_significant=True,
            basis=_basis(basis_status, "Redox is called out directly in Step 2 as critical to analysis.", refs),
        ),
        InstrumentSpec(
            tag="RIT-301",
            measured_variable="radiation_monitor",
            service="area and off-gas radiation monitoring",
            location_tag="OG-301",
            measurement_range="design-specific area/CAM range with alarm and trip thresholds",
            uncertainty="detector- and calibration-dependent",
            safety_significant=True,
            basis=_basis(basis_status, "Radiation monitoring is part of the FEED I&C and acceptance basis.", refs),
        ),
        InstrumentSpec(
            tag="PT-302",
            measured_variable="offgas_pressure",
            service="off-gas holdup and cleanup pressure",
            location_tag="OG-301",
            measurement_range="-0.2 to 10 bar(g)",
            uncertainty="+/-0.25% of span",
            safety_significant=True,
            basis=_basis(basis_status, "Used to protect holdup, cleanup, and functional containment boundaries.", refs),
        ),
    ]
    if scope.design_variant.neutron_spectrum == "thermal":
        instruments.append(
            InstrumentSpec(
                tag="TT-102",
                measured_variable="moderator_temperature",
                service="graphite / moderator temperature",
                location_tag="M-101",
                measurement_range=f"0 to {defaults.trip_high_temp_c + 20:.0f} C",
                uncertainty="+/-5 C",
                safety_significant=True,
                basis=_basis(basis_status, "Thermal-spectrum graphite designs require moderator thermal surveillance.", refs),
            )
        )
    return instruments


def _controls(scope: ScopeV1, defaults: SimulationDefaults) -> tuple[list[ControlLoopSpec], list[TripSpec], str]:
    source_based = _is_msrr_like(scope)
    refs = MSRR_ARCHETYPE_REFS if source_based else ["Step 1 scope-driven autonomous synthesis"]
    status = "source_based" if source_based else "generated_estimate"
    loops = [
        ControlLoopSpec(
            tag="PIC-101",
            name="Reactor power supervisory control",
            objective="Match demanded thermal power while preserving shutdown margin and negative temperature feedback.",
            measured_variable="neutron flux / inferred thermal power",
            manipulated_variable="control element position demand",
            actuator_tag="CR-101",
            fail_safe_position="insert",
            setpoints=[
                SetpointSpec(name="rated_power", value=defaults.nominal_power_mwth, unit="MWth", status=status),
                SetpointSpec(name="normal_demand_high", value=1.0, unit="fraction of rated", status=status),
            ],
            basis=_basis(
                status, "Supervisory power loop synthesized from Step 1 load-follow and controls representation selections.", refs
            ),
        ),
        ControlLoopSpec(
            tag="FIC-101",
            name="Primary circulation control",
            objective="Maintain sufficient primary circulation and target core-to-HX temperature rise.",
            measured_variable="primary salt flow",
            manipulated_variable="primary pump speed",
            actuator_tag="P-401",
            fail_safe_position="coastdown",
            setpoints=[
                SetpointSpec(name="nominal_primary_flow", value=defaults.nominal_primary_flow_kg_s, unit="kg/s", status=status),
                SetpointSpec(name="low_alarm_flow", value=0.85, unit="fraction of nominal", status=status),
            ],
            basis=_basis(status, "Primary flow loop generated as a required process control and protective variable.", refs),
        ),
        ControlLoopSpec(
            tag="TIC-201",
            name="Secondary heat removal control",
            objective="Maintain the selected hot-leg temperature and heat sink duty under normal and load-follow conditions.",
            measured_variable="secondary salt temperature",
            manipulated_variable="secondary pump speed / heat sink demand",
            actuator_tag="P-601",
            fail_safe_position="drive to available safe duty",
            setpoints=[
                SetpointSpec(name="secondary_hot_leg", value=defaults.nominal_secondary_temp_c, unit="C", status=status),
            ],
            basis=_basis("generated_estimate", "Secondary control required for any external heat-use boundary.", refs),
        ),
        ControlLoopSpec(
            tag="PIC-301",
            name="Cover gas pressure control",
            objective="Maintain stable headspace pressure and support drain, transfer, and off-gas interfaces.",
            measured_variable="primary / headspace pressure",
            manipulated_variable="helium makeup / vent valve demand",
            actuator_tag="V-301",
            fail_safe_position="isolate and vent to protected path",
            setpoints=[
                SetpointSpec(
                    name="reactor_headspace_pressure",
                    value=1.0,
                    unit="bar(g) nominal bias",
                    status="placeholder",
                    note="Finalize from detailed pressure-balance design.",
                ),
            ],
            basis=_basis(
                status, "Gas management and pressure balancing follow the FEED gas/off-gas architecture and Step 2 baseline needs.", refs
            ),
        ),
    ]
    if scope.design_variant.fuel_form == "circulating_liquid_fuel":
        loops.append(
            ControlLoopSpec(
                tag="AIC-301",
                name="Salt redox and chemistry control",
                objective="Maintain corrosion-compatible redox conditions and bounded impurity evolution over time.",
                measured_variable="redox potential",
                manipulated_variable="reductant / chemistry addition rate",
                actuator_tag="C-201",
                fail_safe_position="hold last safe addition and alarm",
                setpoints=[
                    SetpointSpec(
                        name="redox_window",
                        unit="mV equivalent",
                        status="placeholder",
                        note="Project-specific electrochemical window required.",
                    ),
                ],
                basis=_basis(status, "Redox control loop generated because chemistry is explicitly in scope.", refs),
            )
        )
    if scope.design_variant.drain_system == "freeze_plug_and_drain_tank":
        loops.append(
            ControlLoopSpec(
                tag="TIC-501",
                name="Freeze plug maintenance control",
                objective="Hold the freeze-plug segment frozen during normal operation and release it under protective conditions.",
                measured_variable="freeze plug temperature",
                manipulated_variable="dedicated cooler / heater duty",
                actuator_tag="FP-501",
                fail_safe_position="melt-open on loss of power or protective command",
                setpoints=[
                    SetpointSpec(
                        name="freeze_plug_hold_temperature", value=max(defaults.minimum_salt_temp_c - 40.0, 250.0), unit="C", status=status
                    ),
                ],
                basis=_basis(status, "Freeze-plug control loop follows the selected shutdown architecture.", refs),
            )
        )

    trips = [
        TripSpec(
            tag="RPS-101",
            name="High-high fuel salt temperature trip",
            cause_logic="Any voted fuel-salt temperature channel exceeds the generated high-high thermal limit.",
            monitored_signals=["TT-101"],
            setpoints=[SetpointSpec(name="trip_high_fuel_temp", value=defaults.trip_high_temp_c, unit="C", status=status)],
            actuations=[
                ActuationSpec(sequence=1, action="Insert / de-energize control elements", target="CR-101"),
                ActuationSpec(sequence=2, action="Latch reactor trip and block power-raising commands", target="PIC-101"),
                ActuationSpec(
                    sequence=3,
                    action="Open protective drain path if drain-capable architecture is selected",
                    target="D-501",
                    delay_s=defaults.passive_trip_delay_s,
                ),
            ],
            basis=_basis(status, "Thermal limit trip synthesized from FEED trip categories and Step 1 acceptance needs.", refs),
        ),
        TripSpec(
            tag="RPS-102",
            name="Low-low primary flow trip",
            cause_logic="Primary circulation falls below the minimum safe fraction of nominal for a protective duration window.",
            monitored_signals=["FT-101"],
            setpoints=[
                SetpointSpec(
                    name="trip_low_primary_flow", value=defaults.trip_low_primary_flow_frac, unit="fraction of nominal", status=status
                )
            ],
            actuations=[
                ActuationSpec(sequence=1, action="Latch reactor trip", target="R-100"),
                ActuationSpec(sequence=2, action="Command safe heat-removal alignment", target="P-601"),
                ActuationSpec(
                    sequence=3,
                    action="Open drain path if decay heat cannot be maintained",
                    target="D-501",
                    delay_s=defaults.passive_trip_delay_s,
                ),
            ],
            basis=_basis(
                status, "Flow trip matches the Step 2 requirement to simulate control/protection actions and FEED trip categories.", refs
            ),
        ),
        TripSpec(
            tag="RPS-103",
            name="Loss of heat sink / secondary flow trip",
            cause_logic="Secondary heat transport or ultimate heat sink performance is insufficient to remove demanded heat.",
            monitored_signals=["TT-201", "FT-201"],
            setpoints=[
                SetpointSpec(name="secondary_hot_leg_alarm", value=defaults.nominal_secondary_temp_c + 40.0, unit="C", status=status),
                SetpointSpec(name="secondary_flow_low", value=0.75, unit="fraction of nominal", status=status),
            ],
            actuations=[
                ActuationSpec(sequence=1, action="Drive power demand to minimum", target="PIC-101"),
                ActuationSpec(sequence=2, action="Latch trip if condition persists", target="R-100", delay_s=30.0),
                ActuationSpec(
                    sequence=3,
                    action="Transfer to drained or passive cooldown state",
                    target="AHR-801",
                    delay_s=defaults.passive_trip_delay_s,
                ),
            ],
            basis=_basis(
                "generated_estimate",
                "Heat-sink upset trip generated because Step 1 event libraries include LOFC and loss-of-heat-sink events.",
                refs,
            ),
        ),
        TripSpec(
            tag="RPS-104",
            name="Manual trip / loss of power trip",
            cause_logic="Manual E-stop or loss of essential power / control integrity.",
            monitored_signals=["manual_estop", "essential_power_status"],
            actuations=[
                ActuationSpec(sequence=1, action="Insert control elements", target="CR-101"),
                ActuationSpec(
                    sequence=2, action="Hold or open drain path per architecture", target="D-501", delay_s=defaults.passive_trip_delay_s
                ),
                ActuationSpec(sequence=3, action="Align UPS-backed monitoring and safe-state annunciation", target="EL-901"),
            ],
            basis=_basis(
                status, "Generated from FEED PSMS logic and Step 2 requirement to model fail-safe positions and actuation delays.", refs
            ),
        ),
    ]
    if scope.design_variant.fuel_form == "circulating_liquid_fuel":
        trips.append(
            TripSpec(
                tag="RPS-105",
                name="High radiation / off-gas fault trip",
                cause_logic="Area or off-gas radiation monitor exceeds protective threshold or off-gas train loses required function.",
                monitored_signals=["RIT-301", "PT-302"],
                setpoints=[SetpointSpec(name="radiation_trip", unit="design-specific activity / dose rate", status="placeholder")],
                actuations=[
                    ActuationSpec(
                        sequence=1, action="Isolate non-essential pathways across functional containment boundary", target="CN-901"
                    ),
                    ActuationSpec(sequence=2, action="Alarm and transfer to protected gas cleanup lineup", target="OG-301"),
                ],
                basis=_basis(status, "Generated because source-term and off-gas management are explicit design requirements.", refs),
            )
        )

    narrative = (
        "The generated controls architecture separates a normal process control layer from a protective trip layer. "
        "Normal operation uses supervisory power control, primary and secondary circulation control, cover-gas pressure control, "
        "and chemistry / redox control where applicable. Protective logic latches on high-high temperature, low-low primary flow, "
        "loss of heat sink, manual trip, and radiological or off-gas faults. For drain-capable architectures, protective actions align to a safe, drained inventory state after a configurable delay. "
        "All numeric setpoints are explicitly tagged as source-based, generated estimates, or placeholders so the digital engineering baseline can mature without hiding uncertainty."
    )
    return loops, trips, narrative


def _modes(scope: ScopeV1) -> tuple[list[ModeSpec], list[SequenceStep], list[SequenceStep]]:
    states = set(scope.operating_basis.operating_states)
    systems = [
        "reactor",
        "primary_heat_transport",
        "instrumentation_controls",
        "electrical_power",
        "containment_auxiliary",
    ]
    if scope.design_variant.fuel_form == "circulating_liquid_fuel":
        systems.extend(["fuel_handling_feed", "chemistry_redox", "offgas_covergas"])
    if scope.design_variant.drain_system != "none_applicable":
        systems.append("shutdown_drain")
    if scope.design_variant.intermediate_loop == "present":
        systems.append("secondary_or_intermediate")
    if scope.design_variant.power_conversion != "not_yet_defined":
        systems.append("power_conversion")

    modes = [
        ModeSpec(
            name="cold_standby",
            objective="Maintain a monitorable non-operating configuration before salt heat-up or after cooldown.",
            active_systems=["instrumentation_controls", "electrical_power", "containment_auxiliary"],
            entry_conditions=["No active power generation.", "Primary inventory below operating temperature."],
            exit_conditions=["Heat-up permissives satisfied."],
        ),
        ModeSpec(
            name="heat_up",
            objective="Bring salt-bearing volumes above the minimum molten-temperature window and establish circulation readiness.",
            active_systems=["primary_heat_transport", "instrumentation_controls", "electrical_power", "containment_auxiliary"],
            entry_conditions=["Cold standby complete.", "Heating path and purge / cover-gas lineup available."],
            exit_conditions=["Salt-bearing paths above minimum operating temperature."],
        ),
        ModeSpec(
            name="startup_and_critical_approach",
            objective="Establish circulation, align off-gas / chemistry control, and approach criticality under protective supervision.",
            active_systems=systems,
            entry_conditions=["Heat-up complete.", "Protective permissives and trip logic healthy."],
            exit_conditions=["Rated or selected test power achieved."],
        ),
        ModeSpec(
            name="steady_operation",
            objective="Operate at selected load while controlling temperatures, flows, chemistry, and monitored releases.",
            active_systems=systems,
            entry_conditions=["Startup complete."],
            exit_conditions=["Load-follow command, trip, or planned shutdown."],
        ),
        ModeSpec(
            name="safe_shutdown",
            objective="Reach and maintain a safe, coolable end state with protected inventory and functional containment.",
            active_systems=["instrumentation_controls", "electrical_power", "containment_auxiliary", "shutdown_drain", "offgas_covergas"],
            entry_conditions=["Trip or planned shutdown initiated."],
            exit_conditions=["Long-term coolability and stable inventory state confirmed."],
        ),
        ModeSpec(
            name="maintenance",
            objective="Enable repair, surveillance, and configuration control activities under an explicitly bounded plant state.",
            active_systems=["instrumentation_controls", "electrical_power", "containment_auxiliary"],
            entry_conditions=["Plant secured and work controls authorized."],
            exit_conditions=["Maintenance complete and configuration released."],
        ),
    ]
    if "load_follow" in states or scope.operating_basis.load_follow_mode != "none":
        modes.insert(
            4,
            ModeSpec(
                name="load_following",
                objective="Track external demand without violating thermal, hydraulic, or reactivity constraints.",
                active_systems=systems,
                entry_conditions=["Steady operation established.", "Demand interface enabled."],
                exit_conditions=["Return to fixed load or shutdown."],
            ),
        )
    if "drained_state" in states and scope.design_variant.drain_system != "none_applicable":
        modes.append(
            ModeSpec(
                name="drained_inventory_state",
                objective="Hold the primary inventory in a subcritical drain receiver with monitored long-term cooling.",
                active_systems=["shutdown_drain", "containment_auxiliary", "instrumentation_controls", "electrical_power"],
                entry_conditions=["Protective or commanded drain completed."],
                exit_conditions=["Recovery plan and reheating procedure authorized."],
            )
        )

    startup_sequence = [
        SequenceStep(
            step=1,
            action="Verify configuration-controlled baseline, system health, and required monitoring availability.",
            expected_confirmation="All required systems healthy; no blocking trip or interlock present.",
        ),
        SequenceStep(
            step=2,
            action="Establish cover gas, off-gas, and containment alignment.",
            expected_confirmation="Headspace pressure stable; monitored release path available.",
        ),
        SequenceStep(
            step=3,
            action="Heat salt-bearing equipment to the minimum molten-temperature window.",
            expected_confirmation="All required temperatures above minimum operating threshold.",
        ),
        SequenceStep(
            step=4,
            action="Start secondary / intermediate circulation and establish heat sink readiness.",
            expected_confirmation="Secondary flow and sink duty available.",
        ),
        SequenceStep(
            step=5,
            action="Start primary circulation and verify stable thermal-hydraulic response.",
            expected_confirmation="Primary flow, pressure, and temperature within startup bounds.",
        ),
        SequenceStep(
            step=6,
            action="Enable startup nuclear instrumentation and approach criticality using reactivity controls.",
            expected_confirmation="Controlled power rise with required shutdown margin preserved.",
        ),
        SequenceStep(
            step=7,
            action="Transfer to steady power or load-follow supervisory control.",
            expected_confirmation="Target load achieved with stable temperatures, flows, and chemistry.",
        ),
    ]

    shutdown_sequence = [
        SequenceStep(
            step=1,
            action="Reduce demanded power and insert control elements to a shutdown condition.",
            expected_confirmation="Power approaches zero with negative reactivity established.",
        ),
        SequenceStep(
            step=2,
            action="Maintain or increase heat removal while fuel / coolant temperatures decrease through controlled ranges.",
            expected_confirmation="Thermal gradients and flow remain within shutdown bounds.",
        ),
        SequenceStep(
            step=3,
            action="For drain-capable architectures, transfer inventory to the protected drain receiver when required by the shutdown strategy.",
            expected_confirmation="Stable drained or retained shutdown inventory confirmed.",
        ),
        SequenceStep(
            step=4,
            action="Maintain off-gas, containment, and radiation monitoring until inventories are stable.",
            expected_confirmation="No abnormal release path or pressure accumulation.",
        ),
        SequenceStep(
            step=5,
            action="Transition to cold standby or maintenance under configuration control.",
            expected_confirmation="Plant in monitored safe state with documented final alignment.",
        ),
    ]
    return modes, startup_sequence, shutdown_sequence


def _simulation_defaults(scope: ScopeV1) -> SimulationDefaults:
    nominal_temp = _nominal_fuel_temp_c(scope)
    min_temp = _minimum_salt_temp_c(scope, nominal_temp)
    design_temp = _design_max_temp_c(scope, nominal_temp)
    power = _power_mw(scope)
    primary_flow = _nominal_primary_flow(scope)
    secondary_flow = _nominal_secondary_flow(scope)
    secondary_hot = _secondary_hot_temp_c(scope, nominal_temp)
    sink_ref = _sink_reference_temp_c(scope, secondary_hot)
    primary_heat_transfer = power / max(nominal_temp - secondary_hot, 15.0)
    sink_heat_transfer = power / max(secondary_hot - sink_ref, 20.0)
    return SimulationDefaults(
        nominal_power_mwth=power,
        nominal_fuel_temp_c=nominal_temp,
        nominal_secondary_temp_c=secondary_hot,
        minimum_salt_temp_c=min_temp,
        trip_high_temp_c=min(design_temp, nominal_temp + 80.0) if not _is_msrr_like(scope) else 700.0,
        trip_low_primary_flow_frac=0.65,
        trip_high_power_frac=1.12,
        nominal_primary_flow_kg_s=primary_flow,
        nominal_secondary_flow_kg_s=secondary_flow,
        negative_temp_feedback_pcm_per_c=-8.0 if scope.design_variant.neutron_spectrum == "thermal" else -5.0,
        rod_authority_pcm=1800.0 if scope.design_variant.neutron_spectrum == "thermal" else 2400.0,
        fuel_thermal_capacity_mj_per_c=max(power * 8.0, 8.0),
        secondary_thermal_capacity_mj_per_c=max(power * 5.0, 5.0),
        primary_heat_transfer_mw_per_c=primary_heat_transfer,
        sink_heat_transfer_mw_per_c=sink_heat_transfer,
        sink_reference_temp_c=sink_ref,
        drain_time_constant_s=120.0 if scope.design_variant.drain_system == "freeze_plug_and_drain_tank" else 180.0,
        passive_trip_delay_s=45.0 if scope.design_variant.drain_system == "freeze_plug_and_drain_tank" else 90.0,
        ambient_temp_c=35.0,
    )


# --------------------------------------------------------------------------- #
# Topology completion (P6)
#
# The component generators above scale strongly with ``detail_level`` but the interface generators
# barely scale at all. Measured against the default scope before this pass existed:
#
#   detail_level    components  interfaces  orphan components  other defects
#   minimal                 17          10           7 (41 %)  none
#   standard                55          12          44 (80 %)  L-300 -> OG-301 (never generated)
#   detailed                92          17          76 (83 %)  same, plus duplicate tag L-400
#   comprehensive          249          22         227 (91 %)  same, plus duplicate tag L-400
#
# An orphan component is invisible to anything that reasons over the graph, which is why 3D
# interface rendering "skipped" connections, why the P&ID had to match components by tag prefix, and
# why HAZOP node seeding could not be built at all. Rather than hand-write two hundred more
# ``InterfaceSpec`` literals -- which would drift out of step with the component generators again --
# the pass below *derives* the missing connectivity from each component's ``kind`` and ``system_id``.
# It is deterministic: the same components in give the same interfaces out, every run.
# --------------------------------------------------------------------------- #

# Lower rank is a better candidate to be a system's spine: the component everything else in that
# system hangs off. Equipment that holds or moves inventory outranks equipment that observes or
# supports it.
_SPINE_PRIORITY: dict[str, int] = {
    "reactor_vessel": 0,
    "containment": 1,
    "drain_tank": 1,
    "expansion_tank": 1,
    "heat_exchanger": 1,
    "power_block": 1,
    "ultimate_heat_sink": 1,
    "cover_gas_vessel": 1,
    "offgas_holdup": 1,
    "waste_storage": 1,
    "moderator": 2,
    "core_internals": 2,
    "hx_component": 2,
    "primary_pump": 3,
    "secondary_pump": 3,
    "offgas_compressor": 3,
    "cooling_system": 3,
    "service_water_system": 3,
    "ventilation_system": 3,
    "hvac_unit": 3,
    "electrical_distribution": 3,
    "control_room": 3,
    "instrument_air_system": 3,
    "diesel_generator": 3,
    "ups_battery_bank": 3,
    "fire_suppression": 3,
    "fuel_feed": 3,
    "chemistry_skid": 3,
    "sampling_station": 3,
    "decay_heat_remover": 3,
    "shield_cooler": 3,
    "freeze_plug": 4,
    "piping": 5,
    "pipe_segment": 5,
    "isolation_valve": 6,
    "control_valve": 6,
    "drain_valve": 6,
    "hepa_filter": 6,
    "offgas_filter": 6,
    "stack_release": 6,
}
_DEFAULT_SPINE_RANK = 9

# Components that sit *in* a flow path, so completing them as a series chain off the spine is the
# physically meaningful reading. Everything else is completed as a tap on the spine.
_INLINE_KINDS = frozenset(
    {
        "control_valve",
        "cooling_system",
        "drain_valve",
        "hepa_filter",
        "hvac_unit",
        "hx_component",
        "isolation_valve",
        "offgas_compressor",
        "offgas_filter",
        "pipe_segment",
        "piping",
        "primary_pump",
        "pump_impeller",
        "pump_seal",
        "secondary_pump",
        "shield_cooler",
        "stack_release",
    }
)

# Plant-level ordering used to chain otherwise disconnected systems into one graph. Ranked by
# process position so the resulting backbone reads as a flow path rather than an arbitrary tree.
_SYSTEM_FLOW_RANK: dict[str, int] = {
    "reactor_core": 0,
    "moderator_reflector": 1,
    "reactivity_control": 2,
    "primary_circulation": 3,
    "primary_piping_valves": 4,
    "primary_heat_exchangers": 5,
    "intermediate_hx": 6,
    "secondary_circulation": 7,
    "secondary_piping_valves": 8,
    "power_conversion": 9,
    "auxiliary_heat_removal": 10,
    "shield_cooling": 11,
    "service_water": 12,
    "freeze_plug_system": 13,
    "drain_tanks": 14,
    "cover_gas_supply": 15,
    "offgas_covergas": 15,
    "offgas_collection": 16,
    "offgas_treatment": 17,
    "offgas_disposal": 18,
    "redox_control": 19,
    "chemistry_redox": 19,
    "salt_sampling": 20,
    "fuel_addition": 21,
    "radioactive_waste": 22,
    "containment_structure": 23,
    "containment_ventilation": 24,
    "cell_hvac": 25,
    "radiation_monitoring": 26,
    "process_instrumentation": 27,
    "control_system": 28,
    "control_facilities": 29,
    "normal_power": 30,
    "emergency_power": 31,
    "ups_system": 32,
    "instrument_air": 33,
    "fire_protection": 34,
    "reactor_auxiliary": 35,
}
_DEFAULT_SYSTEM_RANK = 50


def _spine_rank(component: ComponentSpec) -> int:
    return _SPINE_PRIORITY.get(component.kind, _DEFAULT_SPINE_RANK)


def _system_rank(system_id: str) -> int:
    return _SYSTEM_FLOW_RANK.get(system_id, _DEFAULT_SYSTEM_RANK)


def _tag_prefix(tag: str) -> str:
    return tag.split("-", 1)[0] if "-" in tag else tag


def _repair_dangling_interfaces(
    components: list[ComponentSpec],
    interfaces: list[InterfaceSpec],
) -> tuple[list[InterfaceSpec], list[str]]:
    """Retarget or drop interfaces whose endpoints name a component that was never generated.

    The concrete case this was written for: ``_expanded_components`` emits ``L-300`` pointing at
    ``OG-301``, but only ``_components`` (the ``minimal`` path) generates ``OG-301`` -- so every
    expanded detail level shipped a reference to a component that does not exist. A substitute is
    preferred over dropping the interface, because the *connection* is real even when the tag is
    wrong: the endpoint moves to the best component in the same tag series, ranked as a spine.
    """
    by_tag = {component.tag: component for component in components}
    kept: list[InterfaceSpec] = []
    notes: list[str] = []

    for original_interface in interfaces:
        interface = original_interface
        replacements: dict[str, str] = {}
        unresolved: list[str] = []
        for role, tag in (("source_tag", interface.source_tag), ("target_tag", interface.target_tag)):
            if tag in by_tag:
                continue
            prefix = _tag_prefix(tag)
            candidates = sorted(
                (component for component in components if _tag_prefix(component.tag) == prefix),
                key=lambda component: (_spine_rank(component), component.tag),
            )
            if candidates:
                replacements[role] = candidates[0].tag
            else:
                unresolved.append(f"{role}={tag}")

        if unresolved:
            notes.append(
                f"Interface {interface.tag} was dropped: {', '.join(unresolved)} names no component and no substitute "
                f"exists in the same tag series."
            )
            continue
        if replacements:
            for role, substitute in sorted(replacements.items()):
                notes.append(
                    f"Interface {interface.tag} {role} retargeted from {getattr(interface, role)} "
                    f"(never generated at this detail level) to {substitute}."
                )
            interface = interface.model_copy(update=replacements)
        if interface.source_tag == interface.target_tag:
            notes.append(f"Interface {interface.tag} was dropped: repairing its endpoints collapsed it to a self-loop.")
            continue
        kept.append(interface)

    return kept, notes


def _deduplicate_interface_tags(interfaces: list[InterfaceSpec]) -> tuple[list[InterfaceSpec], list[str]]:
    """Renumber colliding interface tags so that the tag is a usable key.

    ``_expanded_components`` emits ``L-400`` twice at the ``detailed`` and ``comprehensive`` levels.
    A duplicate key silently makes one of the two interfaces unaddressable for anything that indexes
    by tag, which is every renderer. The first occurrence keeps the tag; later ones move to the next
    free number in the same series.

    The renumbering is recorded on the interface's own :class:`BasisRecord`, not only in the returned
    notes, so that the tag change is traceable from the interface a reader is holding. The basis
    *status* is left alone: a renumbered interface is still exactly as well founded as it was, because
    only its label changed.
    """
    seen: set[str] = set()
    result: list[InterfaceSpec] = []
    notes: list[str] = []
    for interface in interfaces:
        if interface.tag not in seen:
            seen.add(interface.tag)
            result.append(interface)
            continue
        prefix = _tag_prefix(interface.tag)
        suffix = 9500
        while f"{prefix}-{suffix}" in seen:
            suffix += 1
        new_tag = f"{prefix}-{suffix}"
        seen.add(new_tag)
        notes.append(
            f"Interface tag {interface.tag} was emitted twice; the later occurrence ({interface.role}) was renumbered to {new_tag}."
        )
        result.append(
            interface.model_copy(
                update={
                    "tag": new_tag,
                    "basis": interface.basis.model_copy(
                        update={
                            "notes": (
                                f"{interface.basis.notes} Renumbered from {interface.tag} by the topology completion "
                                f"pass because that tag was emitted twice."
                            ).strip()
                        }
                    ),
                }
            )
        )
    return result, notes


def _islands(tags: set[str], interfaces: list[InterfaceSpec]) -> list[list[str]]:
    """Weakly connected islands over ``tags``, largest first, deterministic within a size."""
    adjacency: dict[str, set[str]] = {tag: set() for tag in tags}
    for interface in interfaces:
        if interface.source_tag in adjacency and interface.target_tag in adjacency:
            adjacency[interface.source_tag].add(interface.target_tag)
            adjacency[interface.target_tag].add(interface.source_tag)

    unvisited = set(tags)
    found: list[list[str]] = []
    for start in sorted(tags):
        if start not in unvisited:
            continue
        island: list[str] = []
        queue = [start]
        unvisited.discard(start)
        while queue:
            current = queue.pop()
            island.append(current)
            for neighbour in sorted(adjacency[current]):
                if neighbour in unvisited:
                    unvisited.discard(neighbour)
                    queue.append(neighbour)
        found.append(sorted(island))
    return sorted(found, key=lambda island: (-len(island), island[0]))


_PIPING_KINDS: frozenset[str] = frozenset({"piping", "pipe_segment"})


def _primary_loop_chain(components: list[ComponentSpec], interfaces: list[InterfaceSpec]) -> list[str]:
    """The canonical flow order of the primary salt loop, as component tags.

    The order is ``vessel -> primary pump -> hot leg -> primary HX -> cold leg``, closing from the
    last entry back to the vessel. That is the arrangement the minimal generator already produces
    (``R-100 -> P-401 -> E-401 -> R-100``) and the MSRE arrangement it is modelled on, where the fuel
    pump sits at the core outlet rather than in the cold leg.

    Which piping run is the hot leg and which is the cold leg is read from the interfaces the
    generator *did* emit: a primary pipe the vessel feeds is the hot leg, a primary pipe that feeds
    the vessel is the cold leg. When the generator emitted neither, the two lowest-tagged primary
    pipes are used in tag order, which for this generator's ``P-202``/``P-203`` numbering is the same
    answer. Returns ``[]`` when there is no vessel or no primary heat exchanger to build a loop from.
    """
    in_primary = [component for component in components if component.system_id in PRIMARY_LOOP_SYSTEMS]

    vessels = sorted(component.tag for component in components if component.kind == "reactor_vessel")
    exchangers = sorted(component.tag for component in in_primary if component.kind in {"primary_hx", "heat_exchanger"})
    if not vessels or not exchangers:
        return []
    vessel, exchanger = vessels[0], exchangers[0]

    pumps = sorted(component.tag for component in in_primary if component.kind in {"primary_pump", "pump"})
    pipes = sorted(component.tag for component in in_primary if component.kind in _PIPING_KINDS)

    fed_by_vessel = {interface.target_tag for interface in interfaces if interface.source_tag == vessel}
    feeding_vessel = {interface.source_tag for interface in interfaces if interface.target_tag == vessel}
    hot = [tag for tag in pipes if tag in fed_by_vessel]
    cold = [tag for tag in pipes if tag in feeding_vessel]
    if not hot and not cold and len(pipes) >= 2:
        hot, cold = [pipes[0]], [pipes[1]]
    elif not hot and len(pipes) >= 1:
        hot = [tag for tag in pipes if tag not in cold][:1]

    # A tag may satisfy two roles on a degenerate variant; a repeated node is not a flow order.
    ordered: list[str] = []
    for tag in (vessel, *pumps[:1], *hot[:1], exchanger, *cold[:1]):
        if tag not in ordered:
            ordered.append(tag)
    return ordered


def _close_primary_loop(
    components: list[ComponentSpec],
    interfaces: list[InterfaceSpec],
    basis_status: str,
    next_tag: Callable[[], str],
    refs: list[str] | None = None,
) -> tuple[list[InterfaceSpec], list[str]]:
    """Make the primary salt loop a closed directed cycle in the canonical flow order.

    At every detail level above ``minimal`` the component generator emits the two vessel-side legs
    (``R-100 -> P-202`` "primary hot leg" and ``P-203 -> R-100`` "primary cold leg") but never the two
    heat-exchanger-side legs, so the primary loop is an open path and
    :meth:`~msr_em.topology.PlantTopology.primary_loop_cycle` finds nothing. Without a cycle there is
    no flow order, and without a flow order HAZOP node seeding cannot order the primary loop nodes.

    For each consecutive pair in :func:`_primary_loop_chain` that has no direct interface, this either
    *retargets* an existing short-circuit -- an interface from the same source to a later member of
    the chain, which is what ``R-100 -> P-202`` becomes once a pump is known to sit between them -- or
    adds a new interface. Retargeting is preferred because it preserves the generator's interface tag,
    role and :class:`BasisRecord` instead of stranding it alongside a parallel derived edge.
    """
    chain = _primary_loop_chain(components, interfaces)
    if len(chain) < 3:
        return interfaces, []

    by_tag = {component.tag: component for component in components}
    position = {tag: index for index, tag in enumerate(chain)}
    working = list(interfaces)
    notes: list[str] = []
    retargeted = 0
    added = 0

    for index, source in enumerate(chain):
        target = chain[(index + 1) % len(chain)]
        if any(item.source_tag == source and item.target_tag == target for item in working):
            continue

        short_circuit = next(
            (
                slot
                for slot, item in enumerate(working)
                if item.source_tag == source and item.target_tag in position and position[item.target_tag] > position[target]
            ),
            None,
        )
        if short_circuit is not None:
            stale = working[short_circuit]
            working[short_circuit] = stale.model_copy(
                update={
                    "target_tag": target,
                    "basis": _basis(
                        basis_status,
                        (
                            f"{stale.basis.notes} Retargeted by the primary-loop closure pass from "
                            f"{stale.target_tag} to {target}, which sits between {source} and "
                            f"{stale.target_tag} in the primary flow order."
                        ).strip(),
                        refs,
                    ),
                }
            )
            retargeted += 1
            continue

        carrier = by_tag[source]
        working.append(
            InterfaceSpec(
                tag=next_tag(),
                source_tag=source,
                target_tag=target,
                medium=carrier.fluid or by_tag[target].fluid or "primary salt",
                role="primary salt loop flow path",
                nominal_temperature_c=carrier.design_temperature_c or by_tag[target].design_temperature_c,
                nominal_pressure_bar_g=carrier.design_pressure_bar_g or by_tag[target].design_pressure_bar_g,
                radioactivity_class="radioactive",
                basis=_basis(
                    basis_status,
                    (
                        f"Derived by the primary-loop closure pass: {source} -> {target} is required for the "
                        f"primary salt loop to be a closed cycle in flow order {' -> '.join(chain)}, and the "
                        f"component generator emitted no interface for it."
                    ),
                    refs,
                ),
            )
        )
        added += 1

    if retargeted or added:
        notes.append(
            f"Primary-loop closure derived {added} interface(s) and retargeted {retargeted} to close the primary "
            f"salt loop in flow order {' -> '.join(chain)} -> {chain[0]}. The ordering places the fuel pump at the "
            f"core outlet, following the MSRE arrangement; it is a generated estimate, not a source-based routing."
        )
    return working, notes


def _complete_topology(
    components: list[ComponentSpec],
    interfaces: list[InterfaceSpec],
    basis_status: str,
    refs: list[str] | None = None,
) -> tuple[list[InterfaceSpec], list[str]]:
    """Derive the interfaces the component generators did not emit.

    Three passes, each documented at its own definition:

    1. repair endpoints naming components that were never generated,
    2. renumber duplicate interface tags,
    3. close the primary salt loop into a directed cycle in flow order,
    4. connect every unconnected component -- first within its system, then across systems -- so the
       graph is a single weakly connected whole with no orphans.

    Returns the completed interface list and assumptions describing what was derived, which the
    caller appends to ``PlantDesignPackage.design_assumptions``. A derived connection *is* an
    assumption about the plant, and recording it is the difference between synthesis and invention.
    """
    working, notes = _repair_dangling_interfaces(components, interfaces)
    working, dedupe_notes = _deduplicate_interface_tags(working)
    notes.extend(dedupe_notes)

    used_tags = {interface.tag for interface in working}
    counter = 9001

    def _next_tag() -> str:
        nonlocal counter
        while f"L-{counter}" in used_tags:
            counter += 1
        tag = f"L-{counter}"
        used_tags.add(tag)
        counter += 1
        return tag

    working, loop_notes = _close_primary_loop(components, working, basis_status, _next_tag, refs)
    notes.extend(loop_notes)

    all_tags = {component.tag for component in components}
    by_tag = {component.tag: component for component in components}
    connected: set[str] = set()
    for interface in working:
        connected.add(interface.source_tag)
        connected.add(interface.target_tag)

    def _connect(source: ComponentSpec, target: ComponentSpec, role: str, note: str) -> None:
        # The target's own fluid always wins. Falling back to the *source's* fluid is only defensible
        # when both ends sit in the same system, because then the connection is a tap off a shared
        # spine and the spine's inventory really does reach it. Across a system boundary the fallback
        # asserted a material path that does not exist: the plant-backbone pass connects R-100 to each
        # disconnected system's entry point, so EL-901 (electrical distribution) was emitted with
        # medium="flibe" and every downstream consumer -- HAZOP medium classification, P&ID line
        # styling, radioactivity class -- then asked freeze and composition questions about a
        # switchgear feed. Salt does not flow to an electrical room.
        same_system = source.system_id == target.system_id
        carrier_fluid = target.fluid or (source.fluid if same_system else None)
        working.append(
            InterfaceSpec(
                tag=_next_tag(),
                source_tag=source.tag,
                target_tag=target.tag,
                medium=carrier_fluid or "mechanical / signal connection",
                role=role,
                nominal_temperature_c=target.design_temperature_c or source.design_temperature_c,
                nominal_pressure_bar_g=target.design_pressure_bar_g or source.design_pressure_bar_g,
                radioactivity_class="radioactive" if "fuel" in (carrier_fluid or "").lower() else "clean",
                basis=_basis(basis_status, note, refs),
            )
        )
        connected.add(source.tag)
        connected.add(target.tag)

    # -- pass 3a: connect within each system, off that system's spine ------- #
    systems: dict[str, list[ComponentSpec]] = {}
    for component in components:
        systems.setdefault(component.system_id, []).append(component)

    derived_in_system = 0
    for system_id in sorted(systems):
        members = sorted(systems[system_id], key=lambda component: (_spine_rank(component), component.tag))
        spine = members[0]
        inline = [component for component in members[1:] if component.kind in _INLINE_KINDS]
        taps = [component for component in members[1:] if component.kind not in _INLINE_KINDS]

        previous = spine
        for component in inline:
            if component.tag not in connected:
                _connect(
                    previous,
                    component,
                    role=f"in-line service path within {system_id}",
                    note=(
                        f"Derived by the topology completion pass: {component.tag} ({component.kind}) sits in the "
                        f"{system_id} flow path and the component generator emitted no interface for it."
                    ),
                )
                derived_in_system += 1
            previous = component

        for component in taps:
            if component.tag not in connected:
                _connect(
                    spine,
                    component,
                    role=f"tap / support connection to {spine.tag}",
                    note=(
                        f"Derived by the topology completion pass: {component.tag} ({component.kind}) attaches to the "
                        f"{system_id} spine {spine.tag} and the component generator emitted no interface for it."
                    ),
                )
                derived_in_system += 1

    # -- pass 3b: chain the remaining islands into one connected graph ------ #
    islands = _islands(all_tags, working)
    derived_across_systems = 0
    if len(islands) > 1:
        anchor_island = next(
            (island for island in islands if any(by_tag[tag].kind == "reactor_vessel" for tag in island)),
            islands[0],
        )
        anchor = by_tag[
            min(
                anchor_island,
                key=lambda tag: (_spine_rank(by_tag[tag]), _system_rank(by_tag[tag].system_id), tag),
            )
        ]
        for island in islands:
            if island is anchor_island:
                continue
            entry = by_tag[min(island, key=lambda tag: (_system_rank(by_tag[tag].system_id), _spine_rank(by_tag[tag]), tag))]
            _connect(
                anchor,
                entry,
                role=f"plant backbone connection to {entry.system_id}",
                note=(
                    f"Derived by the topology completion pass: system {entry.system_id} was generated as a "
                    f"disconnected island of {len(island)} component(s); {entry.tag} is its process entry point."
                ),
            )
            derived_across_systems += 1

    if derived_in_system or derived_across_systems:
        notes.append(
            f"Topology completion derived {derived_in_system + derived_across_systems} interface(s) that the component "
            f"generators did not emit ({derived_in_system} within systems, {derived_across_systems} joining disconnected "
            f"systems). Each is a generated estimate of connectivity implied by component kind and system membership, "
            f"not a source-based routing."
        )
    return working, notes


def synthesize_design(scope: ScopeV1, detail_level: str = "minimal") -> PlantDesignPackage:
    """
    Synthesize a complete plant design package from Step 1 scope.

    Args:
        scope: Step 1 scope configuration
        detail_level: Level of component detail to generate
            - "minimal": 18-22 components (original behavior, preserves backward compatibility)
            - "standard": 50-80 components (basic engineering detail)
            - "detailed": 100-150 components (comprehensive engineering detail)
            - "comprehensive": 200-300+ components (full plant design detail)

    Returns:
        Complete plant design package with systems, components, instruments, controls, etc.
    """
    defaults = _simulation_defaults(scope)
    source_based = _is_msrr_like(scope)

    # Route to original or expanded synthesis functions based on detail level
    if detail_level == "minimal":
        # Original functions - preserves backward compatibility
        systems = _systems(scope, source_based)
        components, interfaces, assumptions = _components(scope)
    else:
        # Expanded functions for higher detail levels
        systems = _expanded_systems(scope, source_based, detail_level)
        components, interfaces, assumptions = _expanded_components(scope, detail_level)

    # The component generators above emit components far faster than they emit interfaces: before
    # this pass the comprehensive scope produced 249 components against 22 interfaces, leaving 91 %
    # of components unreachable from the graph and one interface endpoint ('OG-301') naming a
    # component that was never generated. _complete_topology repairs the endpoints and derives the
    # missing connectivity, recording every derived connection as a design assumption.
    interfaces, topology_assumptions = _complete_topology(components, interfaces, "generated_estimate")
    assumptions = [*assumptions, *topology_assumptions]

    # Components at expanded detail levels can activate additional subsystems.
    # Register them before building views and exports so all consumers share the
    # same system inventory, including imported scope combinations.
    declared = {system.system_id for system in systems}
    for system_id in sorted({component.system_id for component in components} - declared):
        systems.append(SystemSpec(
            system_id=system_id,
            name=system_id.replace("_", " ").title(),
            category="process" if "piping" in system_id else "plant support",
            description=f"Equipment and interfaces belonging to {system_id.replace('_', ' ')}.",
            basis=_basis("generated_estimate", "Activated by the synthesized component inventory.", []),
        ))

    instruments = _instruments(scope, defaults)
    control_loops, trips, control_narrative = _controls(scope, defaults)
    modes, startup_sequence, shutdown_sequence = _modes(scope)

    scope_summary = {
        "fuel_form": scope.design_variant.fuel_form,
        "salt_family": scope.design_variant.salt_family,
        "salt_system": scope.design_variant.salt_system,
        "spectrum": scope.design_variant.neutron_spectrum,
        "moderator": scope.design_variant.moderator,
        "primary_configuration": scope.design_variant.primary_configuration,
        "drain_system": scope.design_variant.drain_system,
        "power_conversion": scope.design_variant.power_conversion,
        "target_power_mwth": f"{scope.design_variant.target_power_mwth:g}",
    }

    architecture_summary = (
        f"{scope.design_variant.neutron_spectrum.title()}-spectrum {scope.design_variant.salt_family} MSR, "
        f"{scope.design_variant.primary_configuration.replace('_', ' ')} architecture, "
        f"{scope.design_variant.fuel_form.replace('_', ' ')}, target {scope.design_variant.target_power_mwth:g} MWth."
    )

    package = PlantDesignPackage(
        variant_id=_variant_id(scope),
        architecture_summary=architecture_summary,
        scope_summary=scope_summary,
        systems=systems,
        components=components,
        interfaces=interfaces,
        instruments=instruments,
        control_loops=control_loops,
        trips=trips,
        modes=modes,
        startup_sequence=startup_sequence,
        shutdown_sequence=shutdown_sequence,
        design_assumptions=assumptions,
        control_narrative=control_narrative,
        pfd_svg="",
        pid_svg="",
        simulation_defaults=defaults,
    )
    package.pfd_svg = render_pfd_svg(package)
    package.pid_svg = render_pid_svg(package)
    return package
