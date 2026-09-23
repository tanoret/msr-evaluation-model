from __future__ import annotations

import math
from collections import Counter, defaultdict

import pandas as pd
import plotly.graph_objects as go

from msr_scope_v1 import ScopeV1

from .models import PlantDesignPackage

_SYSTEM_COLORS = {
    # Original systems
    "reactor": "#2563eb",
    "primary_heat_transport": "#f97316",
    "secondary_or_intermediate": "#0f766e",
    "shutdown_drain": "#7c3aed",
    "offgas_covergas": "#64748b",
    "chemistry_redox": "#b45309",
    "fuel_handling_feed": "#0891b2",
    "power_conversion": "#111827",
    "containment_auxiliary": "#16a34a",
    "instrumentation_controls": "#db2777",
    "electrical_power": "#475569",
    # Expanded reactor subsystems
    "reactor_core": "#2563eb",
    "moderator_reflector": "#3b82f6",
    "reactivity_control": "#1d4ed8",
    "reactor_auxiliary": "#60a5fa",
    # Expanded primary heat transport subsystems
    "primary_circulation": "#f97316",
    "primary_heat_exchangers": "#ea580c",
    "primary_heating": "#fb923c",
    "primary_pressure_control": "#fdba74",
    "primary_piping_valves": "#fed7aa",
    # Expanded secondary subsystems
    "secondary_circulation": "#0f766e",
    "intermediate_hx": "#14b8a6",
    "secondary_heating_pressure": "#5eead4",
    # Expanded fuel handling subsystems
    "fuel_storage": "#0891b2",
    "fuel_addition": "#06b6d4",
    "fuel_processing": "#22d3ee",
    "waste_salt": "#67e8f9",
    # Expanded chemistry subsystems
    "salt_sampling": "#b45309",
    "redox_control": "#d97706",
    "corrosion_monitoring": "#f59e0b",
    # Expanded off-gas subsystems
    "cover_gas_supply": "#64748b",
    "offgas_collection": "#475569",
    "offgas_treatment": "#334155",
    "offgas_disposal": "#1e293b",
    # Expanded drain subsystems
    "freeze_plug_system": "#7c3aed",
    "drain_tanks": "#8b5cf6",
    "drain_transfer": "#a78bfa",
    # Expanded I&C subsystems
    "nuclear_instrumentation": "#db2777",
    "process_instrumentation": "#ec4899",
    "control_system": "#f472b6",
    "protection_system": "#f9a8d4",
    "radiation_monitoring": "#fbbf24",
    # Expanded electrical subsystems
    "normal_power": "#475569",
    "emergency_power": "#64748b",
    "ups_system": "#94a3b8",
    "grounding_lightning": "#cbd5e1",
    # Expanded containment subsystems
    "containment_structure": "#16a34a",
    "containment_ventilation": "#22c55e",
    "auxiliary_heat_removal": "#4ade80",
    "shield_cooling": "#86efac",
    "cell_hvac": "#bbf7d0",
    # Balance of plant systems
    "service_water": "#0ea5e9",
    "instrument_air": "#38bdf8",
    "fire_protection": "#ef4444",
    "radioactive_waste": "#f59e0b",
    "control_facilities": "#a855f7",
}


def _system_color(system_id: str) -> str:
    return _SYSTEM_COLORS.get(system_id, "#334155")


def _component_positions(package: PlantDesignPackage, scope: ScopeV1) -> dict[str, tuple[float, float, float]]:
    """
    Calculate component positions using zone-based algorithmic layout.

    This replaces hardcoded positions with a scalable layout system that can handle
    50-300+ components by grouping them into spatial zones by system.
    """
    dv = scope.design_variant

    # Define system zones with center coordinates and radii
    # Zones are arranged in a logical plant layout pattern
    system_zones = {
        # Reactor systems at center (0, 0, 0)
        "reactor": {"center": (0, 0, 0), "radius": 5},
        "reactor_core": {"center": (0, 0, 0), "radius": 5},
        "moderator_reflector": {"center": (0, 0, 3), "radius": 3},
        "reactivity_control": {"center": (0, 0, 8), "radius": 2},
        "reactor_auxiliary": {"center": (0, 0, -3), "radius": 3},
        # Primary heat transport to the right
        "primary_heat_transport": {"center": (15, 0, 1), "radius": 8},
        "primary_circulation": {"center": (15, 0, 1), "radius": 6},
        "primary_heat_exchangers": {"center": (22, 0, 1), "radius": 5},
        "primary_heating": {"center": (15, -5, -1), "radius": 4},
        "primary_pressure_control": {"center": (18, 5, 3), "radius": 3},
        "primary_piping_valves": {"center": (12, 3, -1), "radius": 3},
        # Secondary/intermediate systems
        "secondary_or_intermediate": {"center": (15, -12, 1), "radius": 6},
        "secondary_circulation": {"center": (15, -12, 1), "radius": 5},
        "intermediate_hx": {"center": (22, -12, 1), "radius": 4},
        "secondary_heating_pressure": {"center": (18, -16, 2), "radius": 3},
        # Fuel handling systems to the left
        "fuel_handling_feed": {"center": (-15, -5, 0.5), "radius": 6},
        "fuel_storage": {"center": (-15, -5, 0.5), "radius": 4},
        "fuel_addition": {"center": (-15, -10, 0.5), "radius": 3},
        "fuel_processing": {"center": (-15, 0, 0.5), "radius": 3},
        "waste_salt": {"center": (-15, -15, 0.5), "radius": 3},
        # Chemistry and sampling
        "chemistry_redox": {"center": (-12, -10, 0.5), "radius": 5},
        "salt_sampling": {"center": (-12, -8, 0.5), "radius": 3},
        "redox_control": {"center": (-12, -12, 0.5), "radius": 2},
        "corrosion_monitoring": {"center": (-12, -15, 0.5), "radius": 2},
        # Off-gas and cover gas systems
        "offgas_covergas": {"center": (-8, 8, 2), "radius": 6},
        "cover_gas_supply": {"center": (-8, 6, 2), "radius": 3},
        "offgas_collection": {"center": (-8, 9, 2), "radius": 3},
        "offgas_treatment": {"center": (-8, 12, 2), "radius": 3},
        "offgas_disposal": {"center": (-8, 15, 3), "radius": 2},
        # Shutdown and drain systems below reactor
        "shutdown_drain": {"center": (0, -15, -2), "radius": 6},
        "freeze_plug_system": {"center": (0, -12, 0), "radius": 3},
        "drain_tanks": {"center": (0, -15, -2), "radius": 4},
        "drain_transfer": {"center": (0, -18, -1), "radius": 2},
        # Instrumentation and control systems
        "instrumentation_controls": {"center": (25, 15, 2), "radius": 8},
        "nuclear_instrumentation": {"center": (25, 15, 3), "radius": 3},
        "process_instrumentation": {"center": (25, 18, 1), "radius": 4},
        "control_system": {"center": (28, 15, 2), "radius": 3},
        "protection_system": {"center": (28, 18, 3), "radius": 2},
        "radiation_monitoring": {"center": (25, 12, 1), "radius": 3},
        # Electrical power systems
        "electrical_power": {"center": (20, 12, 1), "radius": 5},
        "normal_power": {"center": (20, 12, 1), "radius": 3},
        "emergency_power": {"center": (20, 15, 2), "radius": 2},
        "ups_system": {"center": (20, 9, 1), "radius": 2},
        "grounding_lightning": {"center": (23, 12, 0), "radius": 2},
        # Containment and auxiliary
        "containment_auxiliary": {"center": (8, 10, 1.5), "radius": 6},
        "containment_structure": {"center": (0, 0, 0), "radius": 8},  # Overlaps reactor (containment surrounds)
        "containment_ventilation": {"center": (8, 10, 3), "radius": 3},
        "auxiliary_heat_removal": {"center": (8, 10, 1), "radius": 3},
        "shield_cooling": {"center": (5, 8, 0), "radius": 2},
        "cell_hvac": {"center": (11, 10, 1), "radius": 3},
        # Power conversion at far right
        "power_conversion": {"center": (30, -12, 1.5), "radius": 5},
        # Balance of plant systems
        "service_water": {"center": (30, 5, 0), "radius": 4},
        "instrument_air": {"center": (30, 10, 1), "radius": 3},
        "fire_protection": {"center": (-20, 10, 1), "radius": 4},
        "radioactive_waste": {"center": (-20, -10, 0), "radius": 4},
        "control_facilities": {"center": (35, 15, 2), "radius": 3},
    }

    # Group components by system_id
    by_system = defaultdict(list)
    for comp in package.components:
        by_system[comp.system_id].append(comp)

    # Calculate positions for each component
    positions: dict[str, tuple[float, float, float]] = {}

    for system_id, components in by_system.items():
        zone = system_zones.get(system_id, {"center": (0, 0, 0), "radius": 5})
        center_x, center_y, center_z = zone["center"]
        radius = zone["radius"]

        n = len(components)
        if n == 0:
            continue
        elif n == 1:
            # Single component at zone center
            positions[components[0].tag] = (center_x, center_y, center_z)
        elif n <= 6:
            # Small number: arrange in circle around zone center
            for i, comp in enumerate(components):
                angle = 2 * math.pi * i / n
                x = center_x + radius * 0.6 * math.cos(angle)
                y = center_y + radius * 0.6 * math.sin(angle)
                z = center_z + (i % 3 - 1) * 0.5  # Slight vertical offset for clarity
                positions[comp.tag] = (x, y, z)
        else:
            # Many components: arrange in expanding spiral or grid
            # Use grid layout for better space utilization
            cols = math.ceil(math.sqrt(n))
            rows = math.ceil(n / cols)
            spacing = radius * 2.0 / max(cols, rows)

            for i, comp in enumerate(components):
                row = i // cols
                col = i % cols
                x = center_x + (col - cols / 2 + 0.5) * spacing
                y = center_y + (row - rows / 2 + 0.5) * spacing
                z = center_z + (i % 3 - 1) * 0.3  # Slight vertical variation
                positions[comp.tag] = (x, y, z)

    # Apply configuration-specific adjustments for pool integral designs
    if dv.primary_configuration == "pool_integral":
        # Move primary pumps and HX closer to reactor for pool design
        for tag, pos in positions.items():
            if tag.startswith("P-") and "200" <= tag.split("-")[1] <= "299":
                positions[tag] = (pos[0] * 0.5, pos[1], pos[2])
            if tag.startswith("E-") and "220" <= tag.split("-")[1] <= "299":
                positions[tag] = (pos[0] * 0.6, pos[1], pos[2])

    # Ensure all components have positions (fallback to origin for unknown)
    for comp in package.components:
        if comp.tag not in positions:
            positions[comp.tag] = (0.0, 0.0, 0.0)

    return positions


def _add_cuboid(
    fig: go.Figure,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    color: str,
    name: str,
    opacity: float = 0.55,
    legendgroup: str | None = None,
) -> None:
    cx, cy, cz = center
    sx, sy, sz = size
    x0, x1 = cx - sx / 2, cx + sx / 2
    y0, y1 = cy - sy / 2, cy + sy / 2
    z0, z1 = cz - sz / 2, cz + sz / 2
    x = [x0, x1, x1, x0, x0, x1, x1, x0]
    y = [y0, y0, y1, y1, y0, y0, y1, y1]
    z = [z0, z0, z0, z0, z1, z1, z1, z1]
    i = [0, 0, 0, 1, 1, 2, 4, 4, 5, 2, 6, 3]
    j = [1, 2, 4, 2, 5, 3, 5, 7, 6, 6, 7, 7]
    k = [2, 4, 1, 5, 2, 0, 7, 5, 2, 3, 3, 0]
    trace_args = {
        "x": x,
        "y": y,
        "z": z,
        "i": i,
        "j": j,
        "k": k,
        "color": color,
        "opacity": opacity,
        "name": name,
        "hovertext": name,
        "hoverinfo": "text",
        "showscale": False,
    }
    if legendgroup:
        trace_args["legendgroup"] = legendgroup
    fig.add_trace(go.Mesh3d(**trace_args))


def _add_cylinder(
    fig: go.Figure,
    center: tuple[float, float, float],
    radius: float,
    height: float,
    color: str,
    name: str,
    opacity: float = 0.7,
    resolution: int = 24,
    legendgroup: str | None = None,
) -> None:
    cx, cy, cz = center
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    for layer_z in (cz - height / 2, cz + height / 2):
        for idx in range(resolution):
            theta = 2 * math.pi * idx / resolution
            xs.append(cx + radius * math.cos(theta))
            ys.append(cy + radius * math.sin(theta))
            zs.append(layer_z)
    xs.extend([cx, cx])
    ys.extend([cy, cy])
    zs.extend([cz - height / 2, cz + height / 2])
    bottom_center = 2 * resolution
    top_center = bottom_center + 1
    i: list[int] = []
    j: list[int] = []
    k: list[int] = []
    for idx in range(resolution):
        nxt = (idx + 1) % resolution
        low_a = idx
        low_b = nxt
        high_a = idx + resolution
        high_b = nxt + resolution
        i += [low_a, low_a, bottom_center, top_center]
        j += [low_b, high_a, low_b, high_a]
        k += [high_a, high_b, low_a, high_b]
        i += [bottom_center, top_center]
        j += [nxt, idx + resolution]
        k += [idx, nxt + resolution]
    trace_args = {
        "x": xs,
        "y": ys,
        "z": zs,
        "i": i,
        "j": j,
        "k": k,
        "color": color,
        "opacity": opacity,
        "name": name,
        "hovertext": name,
        "hoverinfo": "text",
        "showscale": False,
    }
    if legendgroup:
        trace_args["legendgroup"] = legendgroup
    fig.add_trace(go.Mesh3d(**trace_args))


def make_cad_figure(package: PlantDesignPackage, scope: ScopeV1) -> go.Figure:
    positions = _component_positions(package, scope)
    fig = go.Figure()

    # Track system assignments for filtering
    systems_present = set()

    for comp in package.components:
        color = _system_color(comp.system_id)
        pos = positions[comp.tag]
        systems_present.add(comp.system_id)

        # Set legendgroup and showlegend for system-based filtering
        legend_group = comp.system_id

        if comp.kind in {"reactor_vessel", "drain_tank", "cover_gas_vessel", "offgas_holdup", "heat_exchanger"}:
            radius = 2.0 if comp.kind == "reactor_vessel" else 1.1
            height = 10.0 if comp.kind == "reactor_vessel" else 5.0
            _add_cylinder(fig, pos, radius=radius, height=height, color=color, name=f"{comp.tag} — {comp.name}", legendgroup=legend_group)
        elif comp.kind in {"pump", "secondary_pump", "primary_pump"}:
            _add_cuboid(fig, pos, (2.6, 2.2, 2.0), color, f"{comp.tag} — {comp.name}", legendgroup=legend_group)
        elif comp.kind in {"power_block", "electrical_distribution", "chemistry_skid", "fuel_feed", "decay_heat_remover"}:
            _add_cuboid(fig, pos, (4.6, 3.0, 3.2), color, f"{comp.tag} — {comp.name}", legendgroup=legend_group)
        elif comp.kind in {"moderator", "control_rod_drive", "freeze_plug"}:
            _add_cylinder(
                fig, pos, radius=0.7, height=4.0, color=color, name=f"{comp.tag} — {comp.name}", opacity=0.55, legendgroup=legend_group
            )
        elif comp.kind == "containment":
            _add_cuboid(fig, pos, (18.0, 18.0, 15.0), color, f"{comp.tag} — {comp.name}", opacity=0.08, legendgroup=legend_group)
        else:
            _add_cuboid(fig, pos, (3.0, 2.4, 2.6), color, f"{comp.tag} — {comp.name}", legendgroup=legend_group)
    for interface in package.interfaces:
        if interface.source_tag not in positions or interface.target_tag not in positions:
            continue
        x0, y0, z0 = positions[interface.source_tag]
        x1, y1, z1 = positions[interface.target_tag]
        fig.add_trace(
            go.Scatter3d(
                x=[x0, x1],
                y=[y0, y1],
                z=[z0, z1],
                mode="lines",
                line={
                    "width": 10,
                    "color": _system_color(next((c.system_id for c in package.components if c.tag == interface.source_tag), "reactor")),
                },
                name=interface.tag,
                hovertemplate=(
                    f"{interface.tag}<br>{interface.source_tag} → {interface.target_tag}<br>{interface.medium}<br>{interface.role}<extra></extra>"
                ),
                showlegend=False,
            )
        )
    labels_x = []
    labels_y = []
    labels_z = []
    labels_text = []
    for comp in package.components:
        x, y, z = positions[comp.tag]
        labels_x.append(x)
        labels_y.append(y)
        labels_z.append(z + 3.3)
        labels_text.append(f"{comp.tag}<br>{comp.name}")
    fig.add_trace(
        go.Scatter3d(
            x=labels_x,
            y=labels_y,
            z=labels_z,
            mode="text",
            text=labels_text,
            textposition="top center",
            showlegend=False,
            hoverinfo="skip",
        )
    )
    # Create system filter buttons
    system_buttons = []
    system_names = {
        "reactor": "Reactor",
        "reactor_core": "Reactor Core",
        "primary_circulation": "Primary Loop",
        "secondary_circulation": "Secondary Loop",
        "primary_heat_exchange": "Heat Exchange",
        "drain_system": "Drain System",
        "offgas_treatment": "Off-gas",
        "fuel_addition": "Fuel Handling",
        "power_conversion": "Power Block",
        "ultimate_heat_sink": "Heat Sink",
        "reactivity_control": "Control Rods",
        "moderator_reflector": "Moderator",
        "radiation_protection": "Shielding",
        "instrumentation_control": "Instrumentation",
        "containment": "Containment",
    }

    # Add "Show All" button
    system_buttons.append(
        {
            "label": "Show All Systems",
            "method": "restyle",
            "args": [{"visible": True}, list(range(len(fig.data)))],
        }
    )

    # Add button for each system
    for system_id in sorted(systems_present):
        visible_traces = [trace.legendgroup == system_id if hasattr(trace, "legendgroup") else False for trace in fig.data]
        system_buttons.append(
            {
                "label": system_names.get(system_id, system_id.replace("_", " ").title()),
                "method": "update",
                "args": [{"visible": visible_traces}],
            }
        )

    fig.update_layout(
        title="Parametric CAD-style plant view (use menu to filter by system)",
        template="plotly_white",
        margin={"l": 0, "r": 0, "t": 90, "b": 0},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0.0},
        updatemenus=[
            {
                "type": "dropdown",
                "direction": "down",
                "x": 0.01,
                "y": 0.99,
                "xanchor": "left",
                "yanchor": "top",
                "buttons": system_buttons,
                "bgcolor": "#f8fafc",
                "bordercolor": "#cbd5e1",
                "font": {"size": 11},
            }
        ],
        scene={
            "xaxis_title": "Plant east-west",
            "yaxis_title": "Plant north-south",
            "zaxis_title": "Elevation",
            "aspectmode": "data",
            "camera": {"eye": {"x": 1.8, "y": 1.55, "z": 0.95}},
            "xaxis": {"showbackground": False},
            "yaxis": {"showbackground": False},
            "zaxis": {"showbackground": False},
        },
    )
    return fig


def make_blueprint_figure(package: PlantDesignPackage, scope: ScopeV1) -> go.Figure:
    positions = _component_positions(package, scope)
    fig = go.Figure()
    for interface in package.interfaces:
        if interface.source_tag not in positions or interface.target_tag not in positions:
            continue
        x0, y0, _ = positions[interface.source_tag]
        x1, y1, _ = positions[interface.target_tag]
        fig.add_trace(
            go.Scatter(
                x=[x0, x1],
                y=[y0, y1],
                mode="lines",
                line={"width": 5, "color": "#94a3b8"},
                hovertemplate=f"{interface.medium}<br>{interface.role}<extra></extra>",
                showlegend=False,
            )
        )
    for comp in package.components:
        x, y, _ = positions[comp.tag]
        fig.add_trace(
            go.Scatter(
                x=[x],
                y=[y],
                mode="markers+text",
                marker={"size": 28, "color": _system_color(comp.system_id), "line": {"width": 1, "color": "#ffffff"}},
                text=[comp.tag],
                textposition="middle center",
                name=comp.system_id.replace("_", " "),
                hovertemplate=f"<b>{comp.tag}</b><br>{comp.name}<br>{comp.zone}<extra></extra>",
                showlegend=False,
            )
        )
    fig.update_layout(
        title="Generated plant blueprint and routing map",
        template="plotly_white",
        xaxis={"visible": False},
        yaxis={"visible": False, "scaleanchor": "x", "scaleratio": 1},
        margin={"l": 10, "r": 10, "t": 45, "b": 10},
    )
    return fig


def make_system_network(package: PlantDesignPackage) -> go.Figure:
    by_system: dict[str, set[str]] = defaultdict(set)
    tag_to_system = {component.tag: component.system_id for component in package.components}
    for interface in package.interfaces:
        src = tag_to_system.get(interface.source_tag)
        dst = tag_to_system.get(interface.target_tag)
        if src and dst and src != dst:
            by_system[src].add(dst)
            by_system[dst].add(src)
    # Older/imported packages may contain component systems absent from their
    # system declarations. Keep those nodes visible instead of dropping edges.
    declared = {system.system_id: system for system in package.systems}
    systems = sorted(set(declared) | set(tag_to_system.values()))
    radius = 1.0
    coords: dict[str, tuple[float, float]] = {}
    for idx, system in enumerate(systems):
        theta = 2 * math.pi * idx / max(1, len(systems))
        coords[system] = (radius * math.cos(theta), radius * math.sin(theta))
    fig = go.Figure()
    for source, targets in by_system.items():
        for target in sorted(targets):
            if source > target:
                continue
            x0, y0 = coords[source]
            x1, y1 = coords[target]
            fig.add_trace(
                go.Scatter(x=[x0, x1], y=[y0, y1], mode="lines", line={"color": "#cbd5e1", "width": 2}, hoverinfo="skip", showlegend=False)
            )
    for system in systems:
        x, y = coords[system]
        record = declared.get(system)
        name = record.name if record else system.replace("_", " ").title()
        description = f"{record.category}<br>{record.description}" if record else "Component system; declaration missing from imported package"
        fig.add_trace(
            go.Scatter(
                x=[x],
                y=[y],
                mode="markers+text",
                text=[name],
                textposition="top center",
                marker={"size": 36, "color": _system_color(system), "line": {"color": "white", "width": 1}},
                hovertemplate=f"<b>{name}</b><br>{description}<extra></extra>",
                showlegend=False,
            )
        )
    fig.update_layout(
        title="System interface network",
        template="plotly_white",
        xaxis={"visible": False},
        yaxis={"visible": False},
        margin={"l": 10, "r": 10, "t": 45, "b": 10},
    )
    return fig


def make_instrumentation_heatmap(package: PlantDesignPackage) -> go.Figure:
    tag_to_system = {component.tag: component.system_id for component in package.components}
    systems = [system.system_id for system in package.systems]
    variables = sorted({instrument.measured_variable for instrument in package.instruments})
    grid = []
    for system_id in systems:
        counts = []
        for variable in variables:
            total = 0
            for instrument in package.instruments:
                if instrument.measured_variable != variable:
                    continue
                if tag_to_system.get(instrument.location_tag) == system_id:
                    total += 1
            counts.append(total)
        grid.append(counts)
    fig = go.Figure(
        data=go.Heatmap(
            z=grid,
            x=[variable.replace("_", " ") for variable in variables],
            y=[system_id.replace("_", " ") for system_id in systems],
            colorscale="Blues",
            hovertemplate="System: %{y}<br>Variable: %{x}<br>Count: %{z}<extra></extra>",
        )
    )
    fig.update_layout(
        title="Instrumentation coverage by system and variable", template="plotly_white", margin={"l": 10, "r": 10, "t": 45, "b": 10}
    )
    return fig


def make_controls_sankey(package: PlantDesignPackage) -> go.Figure:
    labels: list[str] = []
    index: dict[str, int] = {}
    node_colors: list[str] = []
    node_types: dict[str, str] = {}  # Track node type: measured, controller, manipulated

    def _idx(label: str, node_type: str) -> int:
        if label not in index:
            index[label] = len(labels)
            labels.append(label)
            node_types[label] = node_type
            # Color code by node type
            if node_type == "measured":
                node_colors.append("rgba(59, 130, 246, 0.8)")  # Blue for measured variables
            elif node_type == "controller":
                node_colors.append("rgba(168, 85, 247, 0.8)")  # Purple for controllers
            else:  # manipulated
                node_colors.append("rgba(34, 197, 94, 0.8)")  # Green for manipulated variables
        return index[label]

    source: list[int] = []
    target: list[int] = []
    value: list[float] = []
    link_color: list[str] = []

    for loop in package.control_loops:
        # Format labels for better readability
        measured_label = loop.measured_variable.replace("_", " ").title()
        controller_label = f"{loop.tag}\n({loop.name})"
        manipulated_label = loop.manipulated_variable.replace("_", " ").title()

        measured = _idx(measured_label, "measured")
        controller = _idx(controller_label, "controller")
        manipulated = _idx(manipulated_label, "manipulated")

        source += [measured, controller]
        target += [controller, manipulated]
        value += [1.5, 1.5]  # Slightly thicker links
        # Higher opacity for better visibility
        link_color += ["rgba(37,99,235,0.5)", "rgba(15,118,110,0.5)"]

    fig = go.Figure(
        data=[
            go.Sankey(
                node={
                    "label": labels,
                    "pad": 25,  # Increased padding between nodes
                    "thickness": 22,  # Thicker nodes
                    "color": node_colors,
                    "line": {"color": "white", "width": 2},
                },
                link={
                    "source": source,
                    "target": target,
                    "value": value,
                    "color": link_color,
                },
                textfont={"size": 13, "family": "Arial"},  # Larger font for labels
            )
        ]
    )
    fig.update_layout(
        title={
            "text": "Control-loop signal flow",
            "font": {"size": 18, "family": "Arial", "weight": 700},
        },
        template="plotly_white",
        margin={"l": 20, "r": 20, "t": 60, "b": 20},
        height=600,  # Taller figure for better spacing
        font={"size": 12},
    )
    return fig


def make_materials_chart(package: PlantDesignPackage) -> go.Figure:
    counts = Counter(component.material or "unspecified" for component in package.components)
    fig = go.Figure(data=[go.Bar(x=list(counts.keys()), y=list(counts.values()), text=list(counts.values()), textposition="outside")])
    fig.update_layout(
        title="Component material distribution",
        template="plotly_white",
        xaxis_title="Material",
        yaxis_title="Component count",
        margin={"l": 10, "r": 10, "t": 45, "b": 10},
    )
    return fig


def make_interface_flow_chart(package: PlantDesignPackage) -> go.Figure:
    frame = pd.DataFrame([record.model_dump(mode="json") for record in package.interfaces])
    if frame.empty:
        return go.Figure()
    fig = go.Figure(
        data=[
            go.Bar(
                x=frame["tag"],
                y=frame["nominal_flow_kg_s"].fillna(0.0),
                customdata=frame[["medium", "role"]],
                hovertemplate="%{x}<br>Flow: %{y:.1f} kg/s<br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        title="Nominal interface flows",
        template="plotly_white",
        xaxis_title="Interface",
        yaxis_title="kg/s",
        margin={"l": 10, "r": 10, "t": 45, "b": 10},
    )
    return fig


def make_control_simulation_plot(package: PlantDesignPackage) -> go.Figure:
    """
    Create an interactive simulation plot for instruments and controllers.
    Allows users to simulate step responses, setpoint changes, and disturbance rejection.
    """
    import numpy as np

    # Time array for simulation
    t = np.linspace(0, 100, 1000)

    # Create traces for different control loops
    traces = []
    buttons = []

    # Add traces for each control loop
    for idx, loop in enumerate(package.control_loops):
        # Simulate different scenarios for each loop

        # PID controller parameters (typical values for different loop types)
        if "temperature" in loop.name.lower():
            Kp, _Ki, _Kd, tau = 2.0, 0.5, 1.0, 10.0
        elif "pressure" in loop.name.lower():
            Kp, _Ki, _Kd, tau = 3.0, 1.0, 0.5, 5.0
        elif "flow" in loop.name.lower():
            Kp, _Ki, _Kd, tau = 1.5, 0.8, 0.3, 3.0
        elif "level" in loop.name.lower():
            Kp, _Ki, _Kd, tau = 1.0, 0.3, 0.2, 15.0
        else:
            Kp, _Ki, _Kd, tau = 2.0, 0.5, 0.5, 8.0

        # Step response simulation (first-order with PID)
        setpoint = 100.0
        setpoint * (1 - np.exp(-t / tau))

        # PID response (more realistic)
        # Second-order system response to step input
        zeta = 0.7  # Damping ratio
        wn = 2 * np.pi / tau  # Natural frequency
        if zeta < 1:
            wd = wn * np.sqrt(1 - zeta**2)
            pid_response = setpoint * (1 - np.exp(-zeta * wn * t) * (np.cos(wd * t) + (zeta * wn / wd) * np.sin(wd * t)))
        else:
            pid_response = setpoint * (1 - np.exp(-t / tau))

        # Disturbance response (rejection)
        disturbance = 20.0 * np.exp(-((t - 30) ** 2) / 100)
        disturbance_response = pid_response + disturbance * (1 - Kp * np.exp(-(t - 30) / (tau * 2)))

        # Create trace for setpoint
        trace_sp = go.Scatter(
            x=t,
            y=np.full_like(t, setpoint),
            mode="lines",
            name=f"{loop.tag} - Setpoint",
            line={"color": "#94a3b8", "dash": "dash", "width": 2},
            visible=(idx == 0),
            showlegend=True,
        )
        traces.append(trace_sp)

        # Create trace for PID response
        trace_pid = go.Scatter(
            x=t,
            y=pid_response,
            mode="lines",
            name=f"{loop.tag} - PID Response",
            line={"color": "#3b82f6", "width": 3},
            visible=(idx == 0),
            showlegend=True,
            hovertemplate="Time: %{x:.1f}s<br>Value: %{y:.2f}<extra></extra>",
        )
        traces.append(trace_pid)

        # Create trace for disturbance rejection
        trace_dist = go.Scatter(
            x=t,
            y=disturbance_response,
            mode="lines",
            name=f"{loop.tag} - With Disturbance",
            line={"color": "#ef4444", "width": 2, "dash": "dot"},
            visible=(idx == 0),
            showlegend=True,
            hovertemplate="Time: %{x:.1f}s<br>Value: %{y:.2f}<extra></extra>",
        )
        traces.append(trace_dist)

        # Create button for this loop
        visibility = [False] * (len(package.control_loops) * 3)
        visibility[idx * 3] = True
        visibility[idx * 3 + 1] = True
        visibility[idx * 3 + 2] = True

        button = {
            "label": loop.tag + ": " + loop.name[:30],
            "method": "update",
            "args": [{"visible": visibility}, {"title.text": f"Control Loop Simulation: {loop.tag} - {loop.name}"}],
        }
        buttons.append(button)

    # Add traces for instrument responses
    instrument_start_idx = len(traces)
    for idx, instrument in enumerate(package.instruments):
        # Simulate sensor dynamics

        # Sensor time constant based on type
        if "temperature" in instrument.measured_variable.lower():
            tau_sensor = 5.0
        elif "pressure" in instrument.measured_variable.lower():
            tau_sensor = 0.5
        elif "flow" in instrument.measured_variable.lower():
            tau_sensor = 1.0
        elif "level" in instrument.measured_variable.lower():
            tau_sensor = 2.0
        else:
            tau_sensor = 3.0

        # True value (step change)
        true_value = 50.0 + 30.0 * (t > 20)

        # Sensor response (first-order lag)
        sensor_response = np.zeros_like(t)
        sensor_response[0] = 50.0
        dt = t[1] - t[0]
        for i in range(1, len(t)):
            sensor_response[i] = sensor_response[i - 1] + (true_value[i] - sensor_response[i - 1]) * dt / tau_sensor

        # Noisy measurement
        noise = np.random.normal(0, 0.5, len(t))
        noisy_measurement = sensor_response + noise

        # Create traces
        trace_true = go.Scatter(
            x=t,
            y=true_value,
            mode="lines",
            name=f"{instrument.tag} - True Value",
            line={"color": "#10b981", "width": 2, "dash": "dash"},
            visible=False,
            showlegend=True,
        )
        traces.append(trace_true)

        trace_sensor = go.Scatter(
            x=t,
            y=sensor_response,
            mode="lines",
            name=f"{instrument.tag} - Sensor Response",
            line={"color": "#3b82f6", "width": 3},
            visible=False,
            showlegend=True,
            hovertemplate="Time: %{x:.1f}s<br>Value: %{y:.2f}<extra></extra>",
        )
        traces.append(trace_sensor)

        trace_noisy = go.Scatter(
            x=t,
            y=noisy_measurement,
            mode="lines",
            name=f"{instrument.tag} - With Noise",
            line={"color": "#f59e0b", "width": 1, "dash": "dot"},
            visible=False,
            showlegend=True,
            opacity=0.7,
            hovertemplate="Time: %{x:.1f}s<br>Value: %{y:.2f}<extra></extra>",
        )
        traces.append(trace_noisy)

        # Create button for this instrument
        visibility = [False] * len(traces)
        visibility[instrument_start_idx + idx * 3] = True
        visibility[instrument_start_idx + idx * 3 + 1] = True
        visibility[instrument_start_idx + idx * 3 + 2] = True

        var_name = instrument.measured_variable.replace("_", " ").title()
        button = {
            "label": instrument.tag + ": " + var_name[:30],
            "method": "update",
            "args": [{"visible": visibility}, {"title.text": f"Instrument Response: {instrument.tag} - {var_name}"}],
        }
        buttons.append(button)

    # Create figure
    fig = go.Figure(data=traces)

    # Update layout with dropdown menu
    fig.update_layout(
        title={
            "text": f"Control Loop Simulation: {package.control_loops[0].tag} - {package.control_loops[0].name}"
            if package.control_loops
            else "No Control Loops",
            "font": {"size": 18, "family": "Arial", "weight": 700},
        },
        xaxis={
            "title": "Time (seconds)",
            "gridcolor": "#e5e7eb",
            "showgrid": True,
            "zeroline": False,
        },
        yaxis={
            "title": "Process Variable (%)",
            "gridcolor": "#e5e7eb",
            "showgrid": True,
            "zeroline": True,
            "zerolinecolor": "#94a3b8",
        },
        template="plotly_white",
        hovermode="x unified",
        height=550,
        margin={"l": 60, "r": 20, "t": 100, "b": 60},
        font={"size": 12, "family": "Arial"},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1,
            "bgcolor": "rgba(255, 255, 255, 0.8)",
            "bordercolor": "#cbd5e1",
            "borderwidth": 1,
        },
        updatemenus=[
            {
                "buttons": buttons,
                "direction": "down",
                "pad": {"r": 10, "t": 10},
                "showactive": True,
                "x": 0.0,
                "xanchor": "left",
                "y": 1.15,
                "yanchor": "top",
                "bgcolor": "white",
                "bordercolor": "#cbd5e1",
                "borderwidth": 2,
                "font": {"size": 11},
            }
        ],
        annotations=[
            {
                "text": "Select Control Loop or Instrument:",
                "showarrow": False,
                "x": 0.0,
                "y": 1.18,
                "xref": "paper",
                "yref": "paper",
                "align": "left",
                "font": {"size": 13, "weight": 600},
            }
        ],
    )

    return fig
