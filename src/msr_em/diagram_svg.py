from __future__ import annotations

from html import escape

from .models import ComponentSpec, InterfaceSpec, PlantDesignPackage

SVG_HEADER = '<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" id="diagram-svg">'
SVG_FOOTER = "</svg>"


# ============================================================================
# ANSI/ISA 5.1-2024 Standard Symbol Functions
# ============================================================================


def _isa_instrument_balloon(x: float, y: float, tag: str, field_mounted: bool = True) -> str:
    """
    Draw ISA-standard instrument balloon.
    - Circle for field-mounted
    - Circle with horizontal line for control room/DCS mounted
    """
    radius = 25
    parts = []

    # Circle
    parts.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="white" stroke="#1e293b" stroke-width="2"/>')

    # Horizontal line for control room mounted
    if not field_mounted:
        parts.append(f'<line x1="{x - radius}" y1="{y}" x2="{x + radius}" y2="{y}" stroke="#1e293b" stroke-width="2"/>')

    # Tag text
    parts.append(f'<text x="{x}" y="{y + 6}" font-size="14" font-weight="600" text-anchor="middle" fill="#1e293b">{escape(tag)}</text>')

    return "".join(parts)


def _isa_signal_line(x1: float, y1: float, x2: float, y2: float, signal_type: str = "electric") -> str:
    """
    Draw ISA-standard signal line.
    - electric: dashed with crosses
    - pneumatic: dashed
    - data: dashed with S marks
    """
    if signal_type == "electric":
        return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#64748b" stroke-width="1.5" stroke-dasharray="5,3"/>'
    elif signal_type == "pneumatic":
        return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#64748b" stroke-width="1.5" stroke-dasharray="8,4"/>'
    elif signal_type == "data":
        return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#64748b" stroke-width="1.5" stroke-dasharray="10,5,2,5"/>'
    else:
        return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#64748b" stroke-width="1.5" stroke-dasharray="5,3"/>'


def _isa_valve(x: float, y: float, valve_type: str = "globe", size: float = 30, rotation: float = 0) -> str:
    """
    Draw ISA-standard valve symbol.
    - globe: triangle in circle (control valve)
    - gate: rectangle with diagonal
    - check: triangle with vertical line
    - safety: spring symbol
    """
    parts = []
    half = size / 2

    if valve_type == "globe" or valve_type == "control":
        # Globe/control valve: triangle in circle
        parts.append(f'<g transform="translate({x},{y}) rotate({rotation})">')
        parts.append(f'<circle cx="0" cy="0" r="{half}" fill="white" stroke="#1e293b" stroke-width="2"/>')
        parts.append(
            f'<polygon points="0,-{half * 0.6} -{half * 0.5},{half * 0.4} {half * 0.5},{half * 0.4}" fill="white" stroke="#1e293b" stroke-width="2"/>'
        )
        # Actuator stem (for control valve)
        parts.append(f'<line x1="0" y1="-{half}" x2="0" y2="-{half * 1.8}" stroke="#1e293b" stroke-width="2"/>')
        parts.append(
            f'<rect x="-{half * 0.4}" y="-{half * 2.2}" width="{half * 0.8}" height="{half * 0.8}" fill="white" stroke="#1e293b" stroke-width="2"/>'
        )
        parts.append("</g>")
    elif valve_type == "gate":
        # Gate valve: rectangle with diagonal
        parts.append(f'<g transform="translate({x},{y}) rotate({rotation})">')
        parts.append(
            f'<rect x="-{half * 0.6}" y="-{half * 0.8}" width="{half * 1.2}" height="{half * 1.6}" fill="white" stroke="#1e293b" stroke-width="2"/>'
        )
        parts.append(f'<line x1="-{half * 0.6}" y1="-{half * 0.8}" x2="{half * 0.6}" y2="{half * 0.8}" stroke="#1e293b" stroke-width="2"/>')
        parts.append("</g>")
    elif valve_type == "check":
        # Check valve: triangle with vertical line
        parts.append(f'<g transform="translate({x},{y}) rotate({rotation})">')
        parts.append(
            f'<polygon points="0,-{half * 0.7} -{half * 0.6},{half * 0.7} {half * 0.6},{half * 0.7}" fill="white" stroke="#1e293b" stroke-width="2"/>'
        )
        parts.append(
            f'<line x1="{half * 0.8}" y1="-{half * 0.7}" x2="{half * 0.8}" y2="{half * 0.7}" stroke="#1e293b" stroke-width="2.5"/>'
        )
        parts.append("</g>")
    elif valve_type == "safety" or valve_type == "relief":
        # Safety/relief valve: circle with spring
        parts.append(f'<g transform="translate({x},{y}) rotate({rotation})">')
        parts.append(f'<circle cx="0" cy="0" r="{half}" fill="white" stroke="#1e293b" stroke-width="2"/>')
        # Spring symbol
        for i in range(4):
            y_pos = -half * 1.2 - i * half * 0.15
            parts.append(f'<line x1="-{half * 0.3}" y1="{y_pos}" x2="{half * 0.3}" y2="{y_pos}" stroke="#1e293b" stroke-width="1.5"/>')
        parts.append("</g>")

    return "".join(parts)


def _isa_pump(x: float, y: float, size: float = 40) -> str:
    """Draw ISA-standard centrifugal pump symbol."""
    parts = []
    radius = size / 2

    # Pump body circle
    parts.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="white" stroke="#1e293b" stroke-width="2.5"/>')

    # Impeller blades
    for i in range(4):
        i * 90
        x1 = x + radius * 0.3 * (1 if i % 2 == 0 else -1)
        y1 = y + radius * 0.3 * (1 if i < 2 else -1)
        x2 = x + radius * 0.7 * (1 if i % 2 == 0 else -1)
        y2 = y + radius * 0.7 * (1 if i < 2 else -1)
        parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#1e293b" stroke-width="2"/>')

    # Motor box above
    motor_width = size * 0.6
    motor_height = size * 0.4
    parts.append(
        f'<rect x="{x - motor_width / 2}" y="{y - radius - motor_height - 5}" width="{motor_width}" height="{motor_height}" fill="white" stroke="#1e293b" stroke-width="2"/>'
    )
    parts.append(
        f'<text x="{x}" y="{y - radius - motor_height / 2}" font-size="10" font-weight="600" text-anchor="middle" fill="#1e293b">M</text>'
    )

    return "".join(parts)


def _isa_heat_exchanger(x: float, y: float, width: float = 60, height: float = 80) -> str:
    """Draw ISA-standard shell-and-tube heat exchanger symbol."""
    parts = []

    # Outer shell
    parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="white" stroke="#1e293b" stroke-width="2.5" rx="4"/>')

    # Tube bundle (horizontal lines)
    for i in range(5):
        y_pos = y + height * 0.2 + i * height * 0.15
        parts.append(f'<line x1="{x + 5}" y1="{y_pos}" x2="{x + width - 5}" y2="{y_pos}" stroke="#1e293b" stroke-width="1"/>')

    # Nozzles
    nozzle_size = 8
    # Top inlet
    parts.append(
        f'<rect x="{x + width / 2 - nozzle_size / 2}" y="{y - nozzle_size}" width="{nozzle_size}" height="{nozzle_size}" fill="white" stroke="#1e293b" stroke-width="2"/>'
    )
    # Bottom outlet
    parts.append(
        f'<rect x="{x + width / 2 - nozzle_size / 2}" y="{y + height}" width="{nozzle_size}" height="{nozzle_size}" fill="white" stroke="#1e293b" stroke-width="2"/>'
    )
    # Side inlet/outlet
    parts.append(
        f'<rect x="{x - nozzle_size}" y="{y + height * 0.3}" width="{nozzle_size}" height="{nozzle_size}" fill="white" stroke="#1e293b" stroke-width="2"/>'
    )
    parts.append(
        f'<rect x="{x + width}" y="{y + height * 0.7}" width="{nozzle_size}" height="{nozzle_size}" fill="white" stroke="#1e293b" stroke-width="2"/>'
    )

    return "".join(parts)


def _isa_vessel(x: float, y: float, width: float = 60, height: float = 100, has_legs: bool = True) -> str:
    """Draw ISA-standard vertical vessel/tank symbol."""
    parts = []

    # Vessel body
    parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="white" stroke="#1e293b" stroke-width="2.5" rx="8"/>')

    # Elliptical heads
    parts.append(
        f'<ellipse cx="{x + width / 2}" cy="{y}" rx="{width / 2}" ry="{width / 4}" fill="white" stroke="#1e293b" stroke-width="2.5"/>'
    )
    parts.append(
        f'<ellipse cx="{x + width / 2}" cy="{y + height}" rx="{width / 2}" ry="{width / 4}" fill="white" stroke="#1e293b" stroke-width="2.5"/>'
    )

    # Support legs
    if has_legs:
        leg_height = height * 0.15
        parts.append(
            f'<line x1="{x + width * 0.2}" y1="{y + height}" x2="{x + width * 0.15}" y2="{y + height + leg_height}" stroke="#1e293b" stroke-width="3"/>'
        )
        parts.append(
            f'<line x1="{x + width * 0.8}" y1="{y + height}" x2="{x + width * 0.85}" y2="{y + height + leg_height}" stroke="#1e293b" stroke-width="3"/>'
        )

    return "".join(parts)


# Comprehensive system color mapping for all detail levels
_SYSTEM_COLORS = {
    # Reactor systems
    "reactor": "#3b82f6",
    "reactor_core": "#2563eb",
    "moderator_reflector": "#1d4ed8",
    "reactivity_control": "#1e40af",
    "control_rods": "#1e3a8a",
    "reactor_auxiliary": "#1e3a8a",
    # Primary heat transport
    "primary_circulation": "#0ea5e9",
    "primary_heat_exchange": "#22c55e",
    "primary_heat_transport": "#0ea5e9",
    "primary_heat_exchangers": "#06b6d4",
    "primary_heating": "#0891b2",
    "primary_pressure_control": "#0e7490",
    "primary_piping_valves": "#155e75",
    # Secondary/intermediate
    "secondary_circulation": "#eab308",
    "secondary_or_intermediate": "#facc15",
    "intermediate_hx": "#fde047",
    "secondary_heating_pressure": "#ca8a04",
    # Shutdown and drain
    "drain_system": "#a855f7",
    "shutdown_drain": "#a855f7",
    "freeze_plug_system": "#c084fc",
    "drain_tanks": "#e9d5ff",
    "drain_transfer": "#9333ea",
    # Off-gas and cover gas
    "offgas_treatment": "#84cc16",
    "cover_gas": "#10b981",
    "offgas_covergas": "#84cc16",
    "cover_gas_supply": "#22c55e",
    "offgas_collection": "#4ade80",
    "offgas_disposal": "#86efac",
    # Chemistry and fuel handling
    "fuel_addition": "#f59e0b",
    "fuel_handling": "#fb923c",
    "fuel_handling_feed": "#fb923c",
    "fuel_storage": "#fdba74",
    "fuel_processing": "#fed7aa",
    "waste_salt": "#ffedd5",
    "chemistry_redox": "#f59e0b",
    "salt_sampling": "#fbbf24",
    "redox_control": "#fcd34d",
    "corrosion_monitoring": "#fde68a",
    # Power conversion and heat sink
    "power_conversion": "#f97316",
    "ultimate_heat_sink": "#ef4444",
    "decay_heat_removal": "#ec4899",
    # Containment and auxiliary
    "containment": "#16a34a",
    "containment_auxiliary": "#16a34a",
    "containment_structure": "#22c55e",
    "containment_ventilation": "#4ade80",
    "auxiliary_heat_removal": "#15803d",
    "shield_cooling": "#166534",
    "cell_hvac": "#86efac",
    # Instrumentation and control
    "instrumentation_control": "#6366f1",
    "instrumentation_controls": "#6366f1",
    "nuclear_instrumentation": "#818cf8",
    "process_instrumentation": "#a5b4fc",
    "control_system": "#4f46e5",
    "protection_system": "#4338ca",
    "radiation_monitoring": "#c7d2fe",
    "radiation_protection": "#f43f5e",
    # Electrical systems
    "electrical_systems": "#8b5cf6",
    "electrical_power": "#8b5cf6",
    "normal_power": "#a78bfa",
    "emergency_power": "#c4b5fd",
    "ups_system": "#7c3aed",
    "grounding_lightning": "#6d28d9",
    # Balance of plant
    "service_water": "#0ea5e9",
    "instrument_air": "#38bdf8",
    "fire_protection": "#dc2626",
    "radioactive_waste": "#fcd34d",
    "control_facilities": "#a855f7",
}


def _system_color(system_id: str) -> str:
    """Get color for a system, with fallback to default."""
    return _SYSTEM_COLORS.get(system_id, "#64748b")


# HTML wrapper for interactive diagrams with system filtering
INTERACTIVE_HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ margin: 0; padding: 20px; background: #f8fafc; font-family: Arial, sans-serif; }}
        #diagram-container {{
            max-width: 100%;
            overflow: auto;
            background: white;
            border-radius: 12px;
            box-shadow: 0 4px 16px rgba(0,0,0,0.1);
        }}
        .draggable {{ cursor: move; }}
        .draggable:hover {{ opacity: 0.9; }}
        #instructions {{
            background: #dbeafe;
            border: 2px solid #3b82f6;
            border-radius: 8px;
            padding: 12px 16px;
            margin-bottom: 16px;
            font-size: 14px;
            color: #1e40af;
        }}
        #filter-controls {{
            background: #f1f5f9;
            border: 2px solid #94a3b8;
            border-radius: 8px;
            padding: 12px 16px;
            margin-bottom: 16px;
        }}
        #filter-controls label {{
            display: inline-block;
            margin-right: 15px;
            font-size: 13px;
            color: #334155;
        }}
        #filter-controls input[type="checkbox"] {{
            margin-right: 5px;
        }}
        .filter-section {{
            margin-bottom: 8px;
        }}
        .filter-section-title {{
            font-weight: 700;
            color: #0f172a;
            margin-bottom: 6px;
        }}
    </style>
</head>
<body>
    <div id="instructions">
        <strong>Interactive Diagram:</strong> Click and drag any component box to reposition it. Arrows will automatically update to maintain connections.
    </div>
    <div id="filter-controls">
        <div class="filter-section-title">Filter by System:</div>
        <div id="system-filters"></div>
        <div style="margin-top: 8px;">
            <button onclick="selectAllSystems()" style="margin-right: 8px; padding: 4px 12px; border-radius: 4px; border: 1px solid #cbd5e1; background: white; cursor: pointer;">Select All</button>
            <button onclick="deselectAllSystems()" style="padding: 4px 12px; border-radius: 4px; border: 1px solid #cbd5e1; background: white; cursor: pointer;">Deselect All</button>
        </div>
    </div>
    <div id="diagram-container">
        {svg_content}
    </div>
    <script>
        (function() {{
            const svg = document.getElementById('diagram-svg');
            const components = [];
            const arrows = [];
            let selectedElement = null;
            let offset = null;

            // Find all component rectangles (first rect in each group)
            const allRects = svg.querySelectorAll('rect[rx="14"]');
            allRects.forEach((rect, index) => {{
                const x = parseFloat(rect.getAttribute('x'));
                const y = parseFloat(rect.getAttribute('y'));
                const width = parseFloat(rect.getAttribute('width'));
                const height = parseFloat(rect.getAttribute('height'));

                // Find associated text elements
                const allTexts = svg.querySelectorAll('text');
                const associatedTexts = [];
                allTexts.forEach(text => {{
                    const tx = parseFloat(text.getAttribute('x'));
                    const ty = parseFloat(text.getAttribute('y'));
                    if (tx >= x && tx <= x + width && ty >= y && ty <= y + height) {{
                        associatedTexts.push(text);
                    }}
                }});

                // Create draggable group
                const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
                group.classList.add('draggable');
                group.dataset.index = index;
                group.dataset.originalX = x;
                group.dataset.originalY = y;
                group.dataset.width = width;
                group.dataset.height = height;

                // Move rect and texts into group
                rect.parentNode.insertBefore(group, rect);
                group.appendChild(rect);
                associatedTexts.forEach(text => {{
                    if (text.parentNode) {{
                        group.appendChild(text);
                    }}
                }});

                components.push({{
                    group: group,
                    rect: rect,
                    texts: associatedTexts,
                    centerX: x + width / 2,
                    centerY: y + height / 2,
                    width: width,
                    height: height
                }});
            }});

            // Find all arrows (lines and paths)
            svg.querySelectorAll('line[marker-end], path[marker-end]').forEach(arrow => {{
                const isPath = arrow.tagName === 'path';
                let startX, startY, endX, endY;

                if (isPath) {{
                    const d = arrow.getAttribute('d');
                    const matches = d.match(/M ([\\d.]+) ([\\d.]+).*?([\\d.]+) ([\\d.]+)$/);
                    if (matches) {{
                        startX = parseFloat(matches[1]);
                        startY = parseFloat(matches[2]);
                        endX = parseFloat(matches[3]);
                        endY = parseFloat(matches[4]);
                    }}
                }} else {{
                    startX = parseFloat(arrow.getAttribute('x1'));
                    startY = parseFloat(arrow.getAttribute('y1'));
                    endX = parseFloat(arrow.getAttribute('x2'));
                    endY = parseFloat(arrow.getAttribute('y2'));
                }}

                if (startX !== undefined) {{
                    arrows.push({{
                        element: arrow,
                        isPath: isPath,
                        originalStartX: startX,
                        originalStartY: startY,
                        originalEndX: endX,
                        originalEndY: endY,
                        startComponent: null,
                        endComponent: null
                    }});
                }}
            }});

            // Link arrows to components
            arrows.forEach(arrow => {{
                let minStartDist = Infinity;
                let minEndDist = Infinity;

                components.forEach(comp => {{
                    const startDist = Math.sqrt(
                        Math.pow(arrow.originalStartX - comp.centerX, 2) +
                        Math.pow(arrow.originalStartY - comp.centerY, 2)
                    );
                    const endDist = Math.sqrt(
                        Math.pow(arrow.originalEndX - comp.centerX, 2) +
                        Math.pow(arrow.originalEndY - comp.centerY, 2)
                    );

                    if (startDist < minStartDist && startDist < comp.width) {{
                        minStartDist = startDist;
                        arrow.startComponent = comp;
                        arrow.startOffsetX = arrow.originalStartX - comp.centerX;
                        arrow.startOffsetY = arrow.originalStartY - comp.centerY;
                    }}

                    if (endDist < minEndDist && endDist < comp.width) {{
                        minEndDist = endDist;
                        arrow.endComponent = comp;
                        arrow.endOffsetX = arrow.originalEndX - comp.centerX;
                        arrow.endOffsetY = arrow.originalEndY - comp.centerY;
                    }}
                }});
            }});

            // Find arrow labels (text elements with background rects near arrows)
            const arrowLabels = [];
            svg.querySelectorAll('rect[opacity]').forEach(labelBg => {{
                const nextSibling = labelBg.nextElementSibling;
                if (nextSibling && nextSibling.tagName === 'text') {{
                    arrowLabels.push({{
                        bg: labelBg,
                        text: nextSibling,
                        originalBgX: parseFloat(labelBg.getAttribute('x')),
                        originalBgY: parseFloat(labelBg.getAttribute('y')),
                        originalTextX: parseFloat(nextSibling.getAttribute('x')),
                        originalTextY: parseFloat(nextSibling.getAttribute('y'))
                    }});
                }}
            }});

            // Drag handlers
            function startDrag(evt) {{
                if (evt.target.classList.contains('draggable') || evt.target.closest('.draggable')) {{
                    selectedElement = evt.target.closest('.draggable');
                    const svgRect = svg.getBoundingClientRect();
                    const pt = svg.createSVGPoint();
                    pt.x = evt.clientX;
                    pt.y = evt.clientY;
                    const svgP = pt.matrixTransform(svg.getScreenCTM().inverse());

                    const transform = selectedElement.getAttribute('transform') || '';
                    const match = transform.match(/translate\\(([\\d.-]+),\\s*([\\d.-]+)\\)/);
                    const currentX = match ? parseFloat(match[1]) : 0;
                    const currentY = match ? parseFloat(match[2]) : 0;

                    offset = {{
                        x: svgP.x - currentX,
                        y: svgP.y - currentY
                    }};
                }}
            }}

            function drag(evt) {{
                if (selectedElement && offset) {{
                    evt.preventDefault();
                    const pt = svg.createSVGPoint();
                    pt.x = evt.clientX;
                    pt.y = evt.clientY;
                    const svgP = pt.matrixTransform(svg.getScreenCTM().inverse());

                    const newX = svgP.x - offset.x;
                    const newY = svgP.y - offset.y;

                    selectedElement.setAttribute('transform', `translate(${{newX}}, ${{newY}})`);

                    // Update component center
                    const index = parseInt(selectedElement.dataset.index);
                    const comp = components[index];
                    const origX = parseFloat(selectedElement.dataset.originalX);
                    const origY = parseFloat(selectedElement.dataset.originalY);
                    const width = parseFloat(selectedElement.dataset.width);
                    const height = parseFloat(selectedElement.dataset.height);
                    comp.centerX = origX + width / 2 + newX;
                    comp.centerY = origY + height / 2 + newY;

                    // Update connected arrows
                    updateArrows();
                }}
            }}

            function endDrag(evt) {{
                selectedElement = null;
                offset = null;
            }}

            function updateArrows() {{
                arrows.forEach(arrow => {{
                    let newStartX = arrow.originalStartX;
                    let newStartY = arrow.originalStartY;
                    let newEndX = arrow.originalEndX;
                    let newEndY = arrow.originalEndY;

                    if (arrow.startComponent) {{
                        newStartX = arrow.startComponent.centerX + arrow.startOffsetX;
                        newStartY = arrow.startComponent.centerY + arrow.startOffsetY;
                    }}

                    if (arrow.endComponent) {{
                        newEndX = arrow.endComponent.centerX + arrow.endOffsetX;
                        newEndY = arrow.endComponent.centerY + arrow.endOffsetY;
                    }}

                    if (arrow.isPath) {{
                        // Update path - handle both straight and curved paths
                        const d = arrow.element.getAttribute('d');
                        if (d.includes('Q')) {{
                            // Bezier curve - update control point
                            const midX = (newStartX + newEndX) / 2;
                            const midY = (newStartY + newEndY) / 2;
                            const newD = `M ${{newStartX}} ${{newStartY}} Q ${{midX}} ${{midY}} ${{newEndX}} ${{newEndY}}`;
                            arrow.element.setAttribute('d', newD);
                        }} else {{
                            // Straight path
                            const newD = `M ${{newStartX}} ${{newStartY}} L ${{newEndX}} ${{newEndY}}`;
                            arrow.element.setAttribute('d', newD);
                        }}
                    }} else {{
                        arrow.element.setAttribute('x1', newStartX);
                        arrow.element.setAttribute('y1', newStartY);
                        arrow.element.setAttribute('x2', newEndX);
                        arrow.element.setAttribute('y2', newEndY);
                    }}

                    // Update label position if exists
                    const labelMidX = (newStartX + newEndX) / 2;
                    const labelMidY = (newStartY + newEndY) / 2;
                    arrowLabels.forEach(label => {{
                        const origLabelMidX = label.originalTextX;
                        const origLabelMidY = label.originalTextY;
                        const origArrowMidX = (arrow.originalStartX + arrow.originalEndX) / 2;
                        const origArrowMidY = (arrow.originalStartY + arrow.originalEndY) / 2;

                        if (Math.abs(origLabelMidX - origArrowMidX) < 50 && Math.abs(origLabelMidY - origArrowMidY) < 50) {{
                            const deltaX = labelMidX - origArrowMidX;
                            const deltaY = labelMidY - origArrowMidY;
                            label.text.setAttribute('x', label.originalTextX + deltaX);
                            label.text.setAttribute('y', label.originalTextY + deltaY);
                            label.bg.setAttribute('x', label.originalBgX + deltaX);
                            label.bg.setAttribute('y', label.originalBgY + deltaY);
                        }}
                    }});
                }});
            }}

            // Event listeners
            svg.addEventListener('mousedown', startDrag);
            svg.addEventListener('mousemove', drag);
            svg.addEventListener('mouseup', endDrag);
            svg.addEventListener('mouseleave', endDrag);
        }})();

        // System filtering functionality
        (function() {{
            // Extract unique systems from component groups
            const systems = new Set();
            const componentsBySystem = {{}};

            // Parse system from component tags in SVG
            const draggableGroups = document.querySelectorAll('.draggable');
            draggableGroups.forEach(group => {{
                const texts = group.querySelectorAll('text');
                if (texts.length > 0) {{
                    // Extract tag from first text (e.g., "R-100", "P-200")
                    const tag = texts[0].textContent.split('\\n')[0].trim();
                    // Infer system from tag prefix
                    let system = 'unknown';
                    if (tag.startsWith('R-')) system = 'reactor';
                    else if (tag.startsWith('P-2')) system = 'primary_circulation';
                    else if (tag.startsWith('P-6')) system = 'secondary_circulation';
                    else if (tag.startsWith('E-')) system = 'primary_heat_exchange';
                    else if (tag.startsWith('D-')) system = 'drain_system';
                    else if (tag.startsWith('OG-') || tag.startsWith('V-3')) system = 'offgas_treatment';
                    else if (tag.startsWith('F-')) system = 'fuel_addition';
                    else if (tag.startsWith('PB-')) system = 'power_conversion';
                    else if (tag.startsWith('UHS-')) system = 'ultimate_heat_sink';
                    else if (tag.startsWith('C-')) system = 'reactivity_control';
                    else if (tag.startsWith('M-')) system = 'moderator_reflector';
                    else if (tag.startsWith('S-')) system = 'radiation_protection';
                    else if (tag.startsWith('I-')) system = 'instrumentation_control';

                    systems.add(system);
                    group.dataset.system = system;

                    if (!componentsBySystem[system]) {{
                        componentsBySystem[system] = [];
                    }}
                    componentsBySystem[system].push(group);
                }}
            }});

            // Create filter checkboxes
            const filterContainer = document.getElementById('system-filters');
            const systemNames = {{
                'reactor': 'Reactor Core',
                'primary_circulation': 'Primary Circulation',
                'secondary_circulation': 'Secondary Circulation',
                'primary_heat_exchange': 'Heat Exchange',
                'drain_system': 'Drain System',
                'offgas_treatment': 'Off-gas Treatment',
                'fuel_addition': 'Fuel Handling',
                'power_conversion': 'Power Conversion',
                'ultimate_heat_sink': 'Heat Sink',
                'reactivity_control': 'Control Systems',
                'moderator_reflector': 'Moderator/Reflector',
                'radiation_protection': 'Shielding',
                'instrumentation_control': 'Instrumentation',
                'unknown': 'Other'
            }};

            const sortedSystems = Array.from(systems).sort();
            sortedSystems.forEach(system => {{
                const label = document.createElement('label');
                label.style.display = 'inline-block';
                label.style.marginRight = '15px';
                label.style.marginBottom = '6px';

                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox';
                checkbox.id = `filter-${{system}}`;
                checkbox.checked = true;
                checkbox.onchange = updateVisibility;

                const text = document.createTextNode(systemNames[system] || system);

                label.appendChild(checkbox);
                label.appendChild(text);
                filterContainer.appendChild(label);
            }});

            // Filter control functions
            window.selectAllSystems = function() {{
                sortedSystems.forEach(system => {{
                    const checkbox = document.getElementById(`filter-${{system}}`);
                    if (checkbox) checkbox.checked = true;
                }});
                updateVisibility();
            }};

            window.deselectAllSystems = function() {{
                sortedSystems.forEach(system => {{
                    const checkbox = document.getElementById(`filter-${{system}}`);
                    if (checkbox) checkbox.checked = false;
                }});
                updateVisibility();
            }};

            function updateVisibility() {{
                // Get selected systems
                const selectedSystems = new Set();
                sortedSystems.forEach(system => {{
                    const checkbox = document.getElementById(`filter-${{system}}`);
                    if (checkbox && checkbox.checked) {{
                        selectedSystems.add(system);
                    }}
                }});

                // Show/hide components based on selected systems
                draggableGroups.forEach(group => {{
                    const system = group.dataset.system;
                    if (selectedSystems.has(system)) {{
                        group.style.display = '';
                        group.style.opacity = '1';
                    }} else {{
                        group.style.display = 'none';
                        group.style.opacity = '0';
                    }}
                }});

                // Also filter arrows - hide arrows where either endpoint is hidden
                const svg = document.getElementById('diagram-svg');
                const arrows = svg.querySelectorAll('line[marker-end], path[marker-end]');
                arrows.forEach(arrow => {{
                    // For now, keep all arrows visible if at least one endpoint is visible
                    // A more sophisticated approach would check both endpoints
                    arrow.style.display = '';
                }});
            }}
        }})();
    </script>
</body>
</html>
"""


def _truncate_text(text: str, max_length: int = 35) -> str:
    """Truncate text with ellipsis if too long."""
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."


def _wrap_text(text: str, max_chars_per_line: int = 30) -> list[str]:
    """
    Wrap text into multiple lines based on character limit.
    Uses smart word breaking and handles long words gracefully.
    """
    if not text:
        return []

    words = text.split()
    lines = []
    current_line = []
    current_length = 0

    for word in words:
        word_length = len(word)
        # Account for spaces between words
        space_needed = 1 if current_line else 0

        if current_length + word_length + space_needed > max_chars_per_line:
            if current_line:
                # Save current line and start new one
                lines.append(" ".join(current_line))
                current_line = [word]
                current_length = word_length
            else:
                # Single word is too long, break it up
                if word_length > max_chars_per_line:
                    lines.append(word[: max_chars_per_line - 1] + "-")
                    # Continue with remainder
                    remainder = word[max_chars_per_line - 1 :]
                    if len(remainder) > max_chars_per_line:
                        lines.append(remainder[: max_chars_per_line - 3] + "...")
                    else:
                        current_line = [remainder]
                        current_length = len(remainder)
                else:
                    current_line = [word]
                    current_length = word_length
        else:
            current_line.append(word)
            current_length += word_length

    if current_line:
        lines.append(" ".join(current_line))

    return lines


def _rect(x: float, y: float, w: float, h: float, label: str, sublabel: str = "", fill: str = "#f8fafc") -> str:
    """
    Draw a rectangle with text that handles overflow properly.
    Uses smart text wrapping and proper spacing to prevent overflow.
    """
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" ry="14" fill="{fill}" stroke="#334155" stroke-width="2.5"/>',
    ]

    # Calculate max characters based on box width (more conservative: 7px per char)
    max_chars = max(10, int(w / 7))
    wrapped_label = _truncate_text(label, max_chars)

    # Main label with better positioning
    parts.append(
        f'<text x="{x + w / 2}" y="{y + 24}" font-size="16" text-anchor="middle" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">{escape(wrapped_label)}</text>'
    )

    if sublabel:
        sublabel_lines = []
        for line in sublabel.split("\n"):
            if line.strip():  # Skip empty lines
                # Wrap each sublabel line if needed
                wrapped_lines = _wrap_text(line.strip(), max_chars)
                sublabel_lines.extend(wrapped_lines[:3])  # Allow up to 3 lines per section

        # Calculate available space for sublabels
        available_height = h - 45  # Space after main label
        line_height = 16
        max_sublabel_lines = max(2, int(available_height / line_height))
        sublabel_lines = sublabel_lines[:max_sublabel_lines]

        # Render sublabel lines with proper spacing
        for idx, line in enumerate(sublabel_lines, start=1):
            y_pos = y + 24 + idx * line_height
            parts.append(
                f'<text x="{x + w / 2}" y="{y_pos}" font-size="13" text-anchor="middle" font-family="Arial, sans-serif" fill="#475569">{escape(line)}</text>'
            )

    return "".join(parts)


def _circle(x: float, y: float, r: float, label: str, fill: str = "#ffffff") -> str:
    """Draw a circle with centered text label."""
    return (
        f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="#334155" stroke-width="2.5"/>'
        f'<text x="{x}" y="{y + 5}" font-size="12" text-anchor="middle" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">{escape(label)}</text>'
    )


def _arrow(
    x1: float, y1: float, x2: float, y2: float, label: str = "", color: str = "#1d4ed8", curved: bool = False, curve_offset: float = 0
) -> str:
    """
    Draw an arrow with optional label and curvature.
    Uses bezier curves for better routing and label backgrounds for readability.

    Args:
        x1, y1: Start coordinates
        x2, y2: End coordinates
        label: Optional text label
        color: Arrow color
        curved: If True, use bezier curve instead of straight line
        curve_offset: Offset for curve control point (positive = curve up/right)
    """
    import math

    if curved and curve_offset != 0:
        # Calculate control point for bezier curve
        mid_x = (x1 + x2) / 2
        mid_y = (y1 + y2) / 2

        # Perpendicular offset
        dx = x2 - x1
        dy = y2 - y1
        length = math.sqrt(dx * dx + dy * dy)
        if length > 0:
            norm_dx = -dy / length
            norm_dy = dx / length
            ctrl_x = mid_x + norm_dx * curve_offset
            ctrl_y = mid_y + norm_dy * curve_offset
        else:
            ctrl_x = mid_x
            ctrl_y = mid_y

        path = f'<path d="M {x1} {y1} Q {ctrl_x} {ctrl_y} {x2} {y2}" stroke="{color}" stroke-width="3.5" fill="none" marker-end="url(#arrowhead-{color.replace("#", "")})" />'
        label_x = ctrl_x
        label_y = ctrl_y - 10
    else:
        # Straight line
        path = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="3.5" marker-end="url(#arrowhead-{color.replace("#", "")})" />'
        label_x = (x1 + x2) / 2
        label_y = (y1 + y2) / 2 - 10

    if not label:
        return path

    # Add background box for label readability
    label_text = _truncate_text(label, 35)
    # Estimate text width (rough: 6.5px per char)
    text_width = len(label_text) * 6.5
    padding = 8

    background = f'<rect x="{label_x - text_width / 2 - padding}" y="{label_y - 14}" width="{text_width + 2 * padding}" height="22" rx="4" ry="4" fill="rgba(255, 255, 255, 0.95)" stroke="{color}" stroke-width="1.5" opacity="0.95"/>'

    text = f'<text x="{label_x}" y="{label_y}" font-size="12" text-anchor="middle" font-family="Arial, sans-serif" font-weight="600" fill="{color}">{escape(label_text)}</text>'

    return path + background + text


def _select_component(components: list[ComponentSpec], kind: str) -> ComponentSpec | None:
    """Select a component by kind, with support for multiple possible kind names."""
    for component in components:
        if component.kind == kind:
            return component
    return None


def _select_component_by_tag_prefix(components: list[ComponentSpec], prefix: str) -> ComponentSpec | None:
    """Select a component by tag prefix (e.g., 'P-2' for primary pumps, 'E-' for HX)."""
    for component in components:
        if component.tag.startswith(prefix):
            return component
    return None


def _select_component_multi(components: list[ComponentSpec], *kinds) -> ComponentSpec | None:
    """Select a component by multiple possible kind values."""
    for kind in kinds:
        comp = _select_component(components, kind)
        if comp:
            return comp
    return None


def _interface_label(interface: InterfaceSpec | None) -> str:
    """Create a concise interface label, truncated if needed."""
    if interface is None:
        return ""
    bits = [interface.medium]
    if interface.nominal_flow_kg_s is not None:
        bits.append(f"{interface.nominal_flow_kg_s:.1f} kg/s")
    if interface.nominal_temperature_c is not None:
        bits.append(f"{interface.nominal_temperature_c:.0f}°C")
    label = " | ".join(bits)
    # Truncate if too long for arrow labels
    return _truncate_text(label, 45)


def _find_interface_path(interfaces: list[InterfaceSpec], source_tag: str, target_tag: str, max_hops: int = 3) -> InterfaceSpec | None:
    """
    Find an interface between source and target, allowing for intermediate components.
    Returns the first interface in the path if found.
    """
    # Direct connection
    for intf in interfaces:
        if intf.source_tag == source_tag and intf.target_tag == target_tag:
            return intf
        if intf.source_tag == target_tag and intf.target_tag == source_tag:
            return intf

    # Try to find path through intermediate components (BFS)
    if max_hops > 1:
        visited = {source_tag}
        queue = [(source_tag, None, 0)]  # (current_tag, first_interface, hop_count)

        while queue:
            current, first_intf, hops = queue.pop(0)

            if hops >= max_hops:
                continue

            for intf in interfaces:
                next_tag = None
                if intf.source_tag == current and intf.target_tag not in visited:
                    next_tag = intf.target_tag
                elif intf.target_tag == current and intf.source_tag not in visited:
                    next_tag = intf.source_tag

                if next_tag:
                    # Track the first interface in the path
                    new_first = first_intf if first_intf else intf

                    if next_tag == target_tag:
                        return new_first

                    visited.add(next_tag)
                    queue.append((next_tag, new_first, hops + 1))

    return None


def _select_components_by_system(components: list[ComponentSpec], system_id: str) -> list[ComponentSpec]:
    """Select all components from a specific system."""
    return [comp for comp in components if comp.system_id == system_id]


def _select_components_by_kind(components: list[ComponentSpec], kind: str) -> list[ComponentSpec]:
    """Select all components of a specific kind."""
    return [comp for comp in components if comp.kind == kind]


def render_pfd_svg(package: PlantDesignPackage) -> str:
    """
    Render a professional Process Flow Diagram with improved layout,
    better text handling, and cleaner arrow routing.
    Now supports all components with dynamic layout and system filtering.
    Updated to show all auxiliary systems in main diagram.
    """
    components = package.components

    # Use robust component selection by tag prefix and kind
    reactor = _select_component(components, "reactor_vessel") or components[0]
    primary_pump = _select_component_by_tag_prefix(components, "P-2") or _select_component_multi(components, "primary_pump", "pump")
    primary_hx = (
        _select_component_by_tag_prefix(components, "E-2")
        or _select_component_by_tag_prefix(components, "E-4")
        or _select_component_multi(components, "primary_hx", "heat_exchanger")
    )
    drain = _select_component_by_tag_prefix(components, "D-") or _select_component(components, "drain_tank")

    # Off-gas system chain
    offgas_holdup = _select_component_by_tag_prefix(components, "OG-301") or _select_component(components, "offgas_holdup")
    offgas_compressor = _select_component_by_tag_prefix(components, "OG-302")
    offgas_filter = _select_component_by_tag_prefix(components, "OG-303")
    offgas_stack = _select_component_by_tag_prefix(components, "OG-304")

    # Cover gas
    cover_gas = _select_component_by_tag_prefix(components, "V-") or _select_component(components, "cover_gas_vessel")

    secondary_pump = _select_component_by_tag_prefix(components, "P-6") or _select_component_multi(components, "secondary_pump", "pump")
    power_block = _select_component_by_tag_prefix(components, "PB-") or _select_component(components, "power_block")
    sink = _select_component_by_tag_prefix(components, "UHS-") or _select_component(components, "ultimate_heat_sink")

    # Auxiliary heat removal
    aux_heat_removal = _select_component_by_tag_prefix(components, "AHR-") or _select_component(components, "decay_heat_remover")

    # Chemistry systems
    chemistry_sampling = _select_component_by_tag_prefix(components, "CS-")
    redox_control = _select_component_by_tag_prefix(components, "RC-")

    fuel_handling = _select_component_by_tag_prefix(components, "F-") or _select_component_multi(
        components, "fuel_feed", "fuel_storage", "fuel_addition"
    )

    # Track which components we've already rendered in the main diagram
    rendered_tags = {reactor.tag}
    if primary_pump:
        rendered_tags.add(primary_pump.tag)
    if primary_hx:
        rendered_tags.add(primary_hx.tag)
    if drain:
        rendered_tags.add(drain.tag)
    if offgas_holdup:
        rendered_tags.add(offgas_holdup.tag)
    if offgas_compressor:
        rendered_tags.add(offgas_compressor.tag)
    if offgas_filter:
        rendered_tags.add(offgas_filter.tag)
    if offgas_stack:
        rendered_tags.add(offgas_stack.tag)
    if cover_gas:
        rendered_tags.add(cover_gas.tag)
    if secondary_pump:
        rendered_tags.add(secondary_pump.tag)
    if power_block:
        rendered_tags.add(power_block.tag)
    if sink:
        rendered_tags.add(sink.tag)
    if aux_heat_removal:
        rendered_tags.add(aux_heat_removal.tag)
    if chemistry_sampling:
        rendered_tags.add(chemistry_sampling.tag)
    if redox_control:
        rendered_tags.add(redox_control.tag)
    if fuel_handling:
        rendered_tags.add(fuel_handling.tag)

    # Get all additional components not in main diagram
    additional_components = [comp for comp in components if comp.tag not in rendered_tags]

    {(it.source_tag, it.target_tag): it for it in package.interfaces}

    # Larger canvas to accommodate all components
    base_height = 820
    additional_rows = (len(additional_components) + 4) // 5  # 5 components per row
    height = base_height + (additional_rows * 140) if additional_components else base_height
    width = 1400
    parts = [SVG_HEADER.format(w=width, h=height)]

    # Define custom arrowhead markers for each color
    parts.append("""<defs>
        <marker id='arrowhead-1d4ed8' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#1d4ed8' />
        </marker>
        <marker id='arrowhead-7c3aed' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#7c3aed' />
        </marker>
        <marker id='arrowhead-0f766e' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#0f766e' />
        </marker>
        <marker id='arrowhead-ca8a04' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#ca8a04' />
        </marker>
    </defs>""")

    # Background and title
    bg_height = height - 30
    parts.append(
        f'<rect x="15" y="15" width="1370" height="{bg_height}" rx="24" ry="24" fill="#ffffff" stroke="#cbd5e1" stroke-width="3"/>'
    )
    parts.append(
        '<text x="50" y="55" font-size="28" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">MSR Process Flow Diagram - All Systems</text>'
    )
    summary_text = _truncate_text(package.architecture_summary, 130)
    parts.append(f'<text x="50" y="82" font-size="14" font-family="Arial, sans-serif" fill="#475569">{escape(summary_text)}</text>')

    # Add component count info
    parts.append(
        f'<text x="50" y="105" font-size="12" font-family="Arial, sans-serif" fill="#64748b">Total components: {len(components)} | Interfaces: {len(package.interfaces)} | Systems: {len(package.systems)}</text>'
    )

    # ========================================================================
    # PRIMARY FLOW COMPONENTS
    # ========================================================================

    if fuel_handling:
        parts.append(_rect(70, 260, 165, 95, fuel_handling.tag, f"{fuel_handling.name}\nFuel / feed", fill="#e0f2fe"))

    parts.append(_rect(300, 245, 195, 125, reactor.tag, f"{reactor.name}\n{reactor.zone}", fill="#dbeafe"))

    if primary_pump:
        parts.append(_rect(560, 265, 155, 90, primary_pump.tag, f"{primary_pump.name}\nPrimary circ.", fill="#eff6ff"))

    if primary_hx:
        parts.append(_rect(780, 245, 195, 125, primary_hx.tag, f"{primary_hx.name}\nPrimary HX", fill="#dcfce7"))

    # ========================================================================
    # SECONDARY / POWER CONVERSION
    # ========================================================================

    if secondary_pump:
        parts.append(_rect(780, 440, 195, 95, secondary_pump.tag, f"{secondary_pump.name}\nSecondary circ.", fill="#fef9c3"))

    if power_block:
        parts.append(_rect(1050, 235, 175, 100, power_block.tag, f"{power_block.name}\nPower conv.", fill="#fef3c7"))

    if sink:
        parts.append(_rect(1050, 430, 175, 100, sink.tag, f"{sink.name}\nHeat sink", fill="#fee2e2"))

    # ========================================================================
    # AUXILIARY SYSTEMS - NOW IN MAIN DIAGRAM
    # ========================================================================

    # Drain system
    if drain:
        parts.append(_rect(300, 540, 195, 100, drain.tag, f"{drain.name}\nDrain tank", fill="#fae8ff"))

    # Cover gas system
    if cover_gas:
        parts.append(_rect(120, 130, 145, 85, cover_gas.tag, f"{cover_gas.name}\nCover gas", fill="#d1fae5"))

    # Off-gas system chain
    if offgas_holdup:
        parts.append(_rect(540, 90, 140, 85, offgas_holdup.tag, f"{offgas_holdup.name}\nOff-gas holdup", fill="#f5f3ff"))

    if offgas_compressor:
        parts.append(_rect(730, 90, 140, 85, offgas_compressor.tag, f"{offgas_compressor.name}\nCompressor", fill="#ede9fe"))

    if offgas_filter:
        parts.append(_rect(920, 90, 140, 85, offgas_filter.tag, f"{offgas_filter.name}\nFilter", fill="#e0e7ff"))

    if offgas_stack:
        parts.append(_rect(1110, 90, 115, 85, offgas_stack.tag, f"{offgas_stack.name}\nStack", fill="#dbeafe"))

    # Auxiliary heat removal system
    if aux_heat_removal:
        parts.append(_rect(1050, 340, 175, 75, aux_heat_removal.tag, f"{aux_heat_removal.name}\nAux heat removal", fill="#fed7aa"))

    # Chemistry systems
    if chemistry_sampling:
        parts.append(_rect(70, 380, 145, 75, chemistry_sampling.tag, f"{chemistry_sampling.name}\nSampling", fill="#fef3c7"))

    if redox_control:
        parts.append(_rect(70, 470, 145, 75, redox_control.tag, f"{redox_control.name}\nRedox control", fill="#fde68a"))

    # ========================================================================
    # PROCESS FLOW ARROWS - ALL CONNECTIONS
    # ========================================================================

    # Primary loop flow
    if fuel_handling:
        ref = _find_interface_path(package.interfaces, fuel_handling.tag, reactor.tag)
        parts.append(_arrow(235, 310, 300, 310, _interface_label(ref) if ref else "Fuel | makeup", "#1d4ed8"))

    if primary_pump:
        ref = _find_interface_path(package.interfaces, reactor.tag, primary_pump.tag)
        parts.append(_arrow(495, 310, 560, 310, _interface_label(ref) if ref else "FLiBe | 650°C", "#1d4ed8"))

    if primary_hx and primary_pump:
        ref = _find_interface_path(package.interfaces, primary_pump.tag, primary_hx.tag)
        parts.append(_arrow(715, 310, 780, 310, _interface_label(ref) if ref else "FLiBe hot | 650°C", "#1d4ed8"))

        # Return path with curve to avoid overlap
        ref_back = _find_interface_path(package.interfaces, primary_hx.tag, reactor.tag)
        parts.append(
            _arrow(
                780,
                380,
                495,
                380,
                _interface_label(ref_back) if ref_back else "FLiBe cool | 550°C",
                "#1d4ed8",
                curved=True,
                curve_offset=-25,
            )
        )

    # Secondary loop flow
    if secondary_pump and primary_hx:
        ref = _find_interface_path(package.interfaces, secondary_pump.tag, primary_hx.tag)
        parts.append(_arrow(878, 440, 878, 370, _interface_label(ref) if ref else "Sec salt | 540°C", "#ca8a04"))

    if power_block and primary_hx:
        ref = _find_interface_path(package.interfaces, primary_hx.tag, power_block.tag, max_hops=4)
        parts.append(_arrow(975, 295, 1050, 295, _interface_label(ref) if ref else "Hot sec | 640°C", "#ca8a04"))

    if sink and secondary_pump:
        ref = _find_interface_path(package.interfaces, secondary_pump.tag, sink.tag, max_hops=4)
        parts.append(_arrow(975, 487, 1050, 487, _interface_label(ref) if ref else "Heat rejection", "#ef4444"))

    # Power block to heat sink
    if power_block and sink:
        ref = _find_interface_path(package.interfaces, power_block.tag, sink.tag, max_hops=4)
        parts.append(_arrow(1138, 335, 1138, 430, _interface_label(ref) if ref else "Waste heat | water", "#94a3b8"))

    # Drain system connection
    if drain:
        ref = _find_interface_path(package.interfaces, reactor.tag, drain.tag)
        parts.append(_arrow(398, 370, 398, 540, _interface_label(ref) if ref else "Drain | passive", "#7c3aed"))

    # Cover gas connection
    if cover_gas:
        ref = _find_interface_path(package.interfaces, cover_gas.tag, reactor.tag)
        parts.append(_arrow(265, 165, 320, 260, _interface_label(ref) if ref else "He/Ar | 1 bar", "#10b981"))

    # Off-gas system chain
    if offgas_holdup:
        ref = _find_interface_path(package.interfaces, reactor.tag, offgas_holdup.tag)
        parts.append(
            _arrow(398, 245, 580, 150, _interface_label(ref) if ref else "Off-gas | Xe/Kr", "#84cc16", curved=True, curve_offset=15)
        )

    if offgas_compressor and offgas_holdup:
        ref = _find_interface_path(package.interfaces, offgas_holdup.tag, offgas_compressor.tag)
        parts.append(_arrow(680, 132, 730, 132, _interface_label(ref) if ref else "Off-gas | 0.1 kg/s", "#84cc16"))

    if offgas_filter and offgas_compressor:
        ref = _find_interface_path(package.interfaces, offgas_compressor.tag, offgas_filter.tag)
        parts.append(_arrow(870, 132, 920, 132, _interface_label(ref) if ref else "Off-gas | filtered", "#84cc16"))

    if offgas_stack and offgas_filter:
        ref = _find_interface_path(package.interfaces, offgas_filter.tag, offgas_stack.tag)
        parts.append(_arrow(1060, 132, 1110, 132, _interface_label(ref) if ref else "To atmosphere", "#84cc16"))

    # Auxiliary heat removal connections
    if aux_heat_removal:
        ref = _find_interface_path(package.interfaces, reactor.tag, aux_heat_removal.tag, max_hops=4)
        parts.append(
            _arrow(495, 320, 1050, 378, _interface_label(ref) if ref else "Passive DHR | salt", "#f97316", curved=True, curve_offset=30)
        )

    if aux_heat_removal and sink:
        ref = _find_interface_path(package.interfaces, aux_heat_removal.tag, sink.tag, max_hops=4)
        parts.append(_arrow(1138, 415, 1138, 430, _interface_label(ref) if ref else "Heat removal", "#ef4444"))

    # Chemistry system connections
    if chemistry_sampling:
        ref = _find_interface_path(package.interfaces, chemistry_sampling.tag, reactor.tag, max_hops=4)
        parts.append(_arrow(215, 417, 300, 350, _interface_label(ref) if ref else "Sample line", "#f59e0b", curved=True, curve_offset=-10))

    if redox_control:
        ref = _find_interface_path(package.interfaces, redox_control.tag, reactor.tag, max_hops=4)
        parts.append(_arrow(215, 507, 300, 380, _interface_label(ref) if ref else "H₂ | redox", "#fbbf24", curved=True, curve_offset=-15))

    # Add component selection summary for debugging
    selection_summary = []
    if reactor:
        selection_summary.append(f"Reactor: {reactor.tag}")
    if primary_pump:
        selection_summary.append(f"Pri Pump: {primary_pump.tag}")
    if primary_hx:
        selection_summary.append(f"Pri HX: {primary_hx.tag}")
    if secondary_pump:
        selection_summary.append(f"Sec Pump: {secondary_pump.tag}")
    if power_block:
        selection_summary.append(f"Power: {power_block.tag}")
    if sink:
        selection_summary.append(f"Sink: {sink.tag}")
    if drain:
        selection_summary.append(f"Drain: {drain.tag}")
    if cover_gas:
        selection_summary.append(f"Cover Gas: {cover_gas.tag}")
    if offgas_holdup:
        selection_summary.append(f"Off-gas: {offgas_holdup.tag}")
    if offgas_compressor:
        selection_summary.append(f"OG Comp: {offgas_compressor.tag}")
    if offgas_filter:
        selection_summary.append(f"OG Filter: {offgas_filter.tag}")
    if offgas_stack:
        selection_summary.append(f"Stack: {offgas_stack.tag}")
    if aux_heat_removal:
        selection_summary.append(f"AHR: {aux_heat_removal.tag}")
    if chemistry_sampling:
        selection_summary.append(f"Chem: {chemistry_sampling.tag}")
    if redox_control:
        selection_summary.append(f"Redox: {redox_control.tag}")

    summary_line = " | ".join(selection_summary) if selection_summary else "No main components found"
    parts.append(
        f'<text x="50" y="690" font-size="10" font-family="Arial, sans-serif" fill="#94a3b8">Main diagram components: {escape(summary_line)}</text>'
    )

    # Render additional components in a grid layout below main diagram
    if additional_components:
        parts.append(
            '<text x="50" y="720" font-size="20" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">Additional Components (Detail Level)</text>'
        )
        parts.append(
            f'<text x="50" y="742" font-size="12" font-family="Arial, sans-serif" fill="#64748b">Showing {len(additional_components)} additional components not in main flow diagram</text>'
        )

        # Group components by system for organized display
        by_system = {}
        for comp in additional_components:
            if comp.system_id not in by_system:
                by_system[comp.system_id] = []
            by_system[comp.system_id].append(comp)

        # Render in grid: 5 components per row
        grid_start_y = 750
        grid_x = 70
        grid_y = grid_start_y
        col = 0
        max_cols = 5
        comp_width = 240
        comp_height = 110
        spacing_x = 20
        spacing_y = 20

        for system_id in sorted(by_system.keys()):
            for comp in by_system[system_id]:
                # Get system color
                fill_color = _system_color(comp.system_id)
                # Make it lighter for better visibility
                if fill_color.startswith("#"):
                    fill_color = fill_color + "40"  # Add transparency

                # Truncate component name
                comp_name = _truncate_text(comp.name, 30)
                sublabel = f"{comp.tag}\n{comp.system_id.replace('_', ' ')}"

                parts.append(_rect(grid_x, grid_y, comp_width, comp_height, comp_name, sublabel, fill=fill_color))

                col += 1
                if col >= max_cols:
                    col = 0
                    grid_y += comp_height + spacing_y
                    grid_x = 70
                else:
                    grid_x += comp_width + spacing_x

    # Improved legend (moved down if there are additional components)
    legend_y = base_height - 130 + (additional_rows * 140) if additional_components else 690
    parts.append(f'<rect x="70" y="{legend_y}" width="1240" height="90" rx="16" ry="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>')
    parts.append(
        f'<text x="95" y="{legend_y + 30}" font-size="15" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">Legend</text>'
    )

    # Legend items with color indicators
    legend_items = [
        ("#dbeafe", "Reactor / Primary"),
        ("#dcfce7", "Heat Transfer"),
        ("#fef9c3", "Secondary Loop"),
        ("#fef3c7", "Power Block"),
        ("#fee2e2", "Heat Sink"),
        ("#fae8ff", "Drain System"),
        ("#f5f3ff", "Off-gas System"),
    ]

    x_offset = 95
    for color, text in legend_items:
        parts.append(
            f'<rect x="{x_offset}" y="{legend_y + 45}" width="22" height="22" rx="4" ry="4" fill="{color}" stroke="#94a3b8" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{x_offset + 32}" y="{legend_y + 61}" font-size="13" font-family="Arial, sans-serif" fill="#334155">{text}</text>'
        )
        x_offset += 165

    parts.append(SVG_FOOTER)
    svg_content = "".join(parts)
    return INTERACTIVE_HTML_TEMPLATE.format(svg_content=svg_content)


def render_pid_svg(package: PlantDesignPackage) -> str:
    """
    Render a professional P&ID with improved instrumentation layout,
    better text handling, and cleaner signal routing.
    Now supports all components with dynamic layout and system filtering.
    """
    components = package.components
    instruments = package.instruments
    loops = package.control_loops
    trips = package.trips

    # Use robust component selection by tag prefix and kind
    reactor = _select_component(components, "reactor_vessel") or components[0]
    primary_pump = _select_component_by_tag_prefix(components, "P-2") or _select_component_multi(components, "primary_pump", "pump")
    primary_hx = (
        _select_component_by_tag_prefix(components, "E-2")
        or _select_component_by_tag_prefix(components, "E-4")
        or _select_component_multi(components, "primary_hx", "heat_exchanger")
    )
    drain = _select_component_by_tag_prefix(components, "D-") or _select_component(components, "drain_tank")
    offgas_holdup = _select_component_by_tag_prefix(components, "OG-301") or _select_component(components, "offgas_holdup")
    offgas_compressor = _select_component_by_tag_prefix(components, "OG-302")
    offgas_filter = _select_component_by_tag_prefix(components, "OG-303")
    offgas_stack = _select_component_by_tag_prefix(components, "OG-304")
    cover_gas = _select_component_by_tag_prefix(components, "V-") or _select_component(components, "cover_gas_vessel")
    secondary_pump = _select_component_by_tag_prefix(components, "P-6") or _select_component_multi(components, "secondary_pump", "pump")
    power_block = _select_component_by_tag_prefix(components, "PB-") or _select_component(components, "power_block")
    heat_sink = _select_component_by_tag_prefix(components, "UHS-") or _select_component(components, "ultimate_heat_sink")
    aux_heat_removal = _select_component_by_tag_prefix(components, "AHR-") or _select_component(components, "decay_heat_remover")
    chemistry_sampling = _select_component_by_tag_prefix(components, "CS-")
    redox_control = _select_component_by_tag_prefix(components, "RC-")

    # Track which components we've already rendered in the main diagram
    rendered_tags = {reactor.tag}
    if primary_pump:
        rendered_tags.add(primary_pump.tag)
    if primary_hx:
        rendered_tags.add(primary_hx.tag)
    if drain:
        rendered_tags.add(drain.tag)
    if offgas_holdup:
        rendered_tags.add(offgas_holdup.tag)
    if offgas_compressor:
        rendered_tags.add(offgas_compressor.tag)
    if offgas_filter:
        rendered_tags.add(offgas_filter.tag)
    if offgas_stack:
        rendered_tags.add(offgas_stack.tag)
    if cover_gas:
        rendered_tags.add(cover_gas.tag)
    if secondary_pump:
        rendered_tags.add(secondary_pump.tag)
    if power_block:
        rendered_tags.add(power_block.tag)
    if heat_sink:
        rendered_tags.add(heat_sink.tag)
    if aux_heat_removal:
        rendered_tags.add(aux_heat_removal.tag)
    if chemistry_sampling:
        rendered_tags.add(chemistry_sampling.tag)
    if redox_control:
        rendered_tags.add(redox_control.tag)

    # Get all additional components not in main diagram
    additional_components = [comp for comp in components if comp.tag not in rendered_tags]

    # Larger canvas to accommodate all components
    base_height = 980
    additional_rows = (len(additional_components) + 4) // 5  # 5 components per row
    height = base_height + (additional_rows * 140) if additional_components else base_height
    width = 1550
    parts = [SVG_HEADER.format(w=width, h=height)]

    # Define arrowhead markers
    parts.append("""<defs>
        <marker id='arrowhead-1d4ed8' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#1d4ed8' />
        </marker>
        <marker id='arrowhead-7c3aed' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#7c3aed' />
        </marker>
        <marker id='arrowhead-0f766e' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#0f766e' />
        </marker>
        <marker id='arrowhead-ca8a04' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#ca8a04' />
        </marker>
        <marker id='arrowhead-64748b' markerWidth='12' markerHeight='8' refX='11' refY='4' orient='auto'>
            <polygon points='0 0, 12 4, 0 8' fill='#64748b' />
        </marker>
    </defs>""")

    # Background and title
    bg_height = height - 30
    parts.append(
        f'<rect x="15" y="15" width="1520" height="{bg_height}" rx="24" ry="24" fill="#ffffff" stroke="#cbd5e1" stroke-width="3"/>'
    )
    parts.append(
        '<text x="50" y="55" font-size="28" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">MSR P&ID - ANSI/ISA 5.1-2024</text>'
    )
    parts.append(
        '<text x="50" y="82" font-size="14" font-family="Arial, sans-serif" fill="#475569">Piping & Instrumentation Diagram with control loops and protection systems</text>'
    )

    # Add component and instrumentation count info
    parts.append(
        f'<text x="50" y="105" font-size="12" font-family="Arial, sans-serif" fill="#64748b">Components: {len(components)} | Instruments: {len(instruments)} | Control loops: {len(loops)} | Trips: {len(trips)}</text>'
    )

    # ========================================================================
    # PRIMARY LOOP - DRAGGABLE COMPONENTS WITH ISA SYMBOLS
    # ========================================================================

    # Reactor vessel (draggable rect + ISA symbol overlay)
    reactor_x, reactor_y = 280, 250
    parts.append(_rect(reactor_x, reactor_y, 120, 150, reactor.tag, "Reactor Vessel", fill="#dbeafe"))
    # ISA vessel symbol overlay
    parts.append(_isa_vessel(reactor_x + 30, reactor_y + 20, 60, 100, has_legs=False))

    # Primary pump (draggable rect + ISA symbol overlay)
    if primary_pump:
        pump_x, pump_y = 520, 310
        parts.append(_rect(pump_x, pump_y, 100, 100, primary_pump.tag, "Primary Pump", fill="#eff6ff"))
        # ISA pump symbol overlay
        parts.append(_isa_pump(pump_x + 50, pump_y + 50, size=35))

    # Primary heat exchanger (draggable rect + ISA symbol overlay)
    if primary_hx:
        hx_x, hx_y = 720, 240
        parts.append(_rect(hx_x, hx_y, 120, 150, primary_hx.tag, "Primary HX", fill="#dcfce7"))
        # ISA heat exchanger symbol overlay
        parts.append(_isa_heat_exchanger(hx_x + 25, hx_y + 30, width=70, height=90))

    # ========================================================================
    # AUXILIARY SYSTEMS - DRAGGABLE COMPONENTS WITH ISA SYMBOLS
    # ========================================================================

    # Cover gas vessel (draggable rect + sphere symbol)
    if cover_gas:
        cg_x, cg_y = 140, 130
        parts.append(_rect(cg_x, cg_y, 90, 80, cover_gas.tag, "Cover Gas", fill="#d1fae5"))
        # Sphere symbol overlay
        parts.append(f'<circle cx="{cg_x + 45}" cy="{cg_y + 40}" r="25" fill="none" stroke="#1e293b" stroke-width="2"/>')

    # Off-gas system chain (draggable rects + ISA symbols)
    if offgas_holdup:
        og1_x, og1_y = 480, 130
        parts.append(_rect(og1_x, og1_y, 95, 80, offgas_holdup.tag, "Off-gas\nHoldup", fill="#f5f3ff"))
        parts.append(f'<circle cx="{og1_x + 47}" cy="{og1_y + 40}" r="22" fill="none" stroke="#1e293b" stroke-width="2"/>')

    if offgas_compressor:
        og2_x, og2_y = 620, 130
        parts.append(_rect(og2_x, og2_y, 95, 80, offgas_compressor.tag, "Compressor", fill="#ede9fe"))
        # Compressor symbol (circle with diagonal lines)
        parts.append(f'<circle cx="{og2_x + 47}" cy="{og2_y + 40}" r="20" fill="none" stroke="#1e293b" stroke-width="2"/>')
        parts.append(f'<line x1="{og2_x + 32}" y1="{og2_y + 25}" x2="{og2_x + 62}" y2="{og2_y + 55}" stroke="#1e293b" stroke-width="2"/>')
        parts.append(f'<line x1="{og2_x + 32}" y1="{og2_y + 55}" x2="{og2_x + 62}" y2="{og2_y + 25}" stroke="#1e293b" stroke-width="2"/>')

    if offgas_filter:
        og3_x, og3_y = 760, 130
        parts.append(_rect(og3_x, og3_y, 95, 80, offgas_filter.tag, "Filter", fill="#e0e7ff"))
        # Filter symbol (triangle)
        parts.append(
            f'<polygon points="{og3_x + 47},{og3_y + 20} {og3_x + 27},{og3_y + 60} {og3_x + 67},{og3_y + 60}" fill="none" stroke="#1e293b" stroke-width="2"/>'
        )

    if offgas_stack:
        og4_x, og4_y = 900, 130
        parts.append(_rect(og4_x, og4_y, 80, 80, offgas_stack.tag, "Stack", fill="#dbeafe"))
        # Stack symbol (tall rectangle)
        parts.append(f'<rect x="{og4_x + 30}" y="{og4_y + 15}" width="20" height="50" fill="none" stroke="#1e293b" stroke-width="2"/>')

    # Drain tank (draggable rect + ISA vessel symbol)
    if drain:
        drain_x, drain_y = 280, 540
        parts.append(_rect(drain_x, drain_y, 100, 110, drain.tag, "Drain Tank", fill="#fae8ff"))
        # ISA vessel symbol overlay
        parts.append(_isa_vessel(drain_x + 20, drain_y + 20, 60, 70, has_legs=False))

    # Auxiliary heat removal (draggable rect + cooler symbol)
    if aux_heat_removal:
        ahr_x, ahr_y = 1050, 450
        parts.append(_rect(ahr_x, ahr_y, 120, 90, aux_heat_removal.tag, "Aux Heat\nRemoval", fill="#fed7aa"))
        # Cooler fins symbol
        for i in range(5):
            x_pos = ahr_x + 25 + i * 18
            parts.append(f'<line x1="{x_pos}" y1="{ahr_y + 20}" x2="{x_pos}" y2="{ahr_y + 70}" stroke="#1e293b" stroke-width="1.5"/>')

    # Heat sink (draggable rect + cooling tower symbol)
    if heat_sink:
        sink_x, sink_y = 1210, 450
        parts.append(_rect(sink_x, sink_y, 120, 90, heat_sink.tag, "Heat Sink", fill="#fee2e2"))
        # Cooling tower symbol
        parts.append(
            f'<path d="M {sink_x + 35},{sink_y + 70} L {sink_x + 35},{sink_y + 30} L {sink_x + 60},{sink_y + 25} L {sink_x + 85},{sink_y + 30} L {sink_x + 85},{sink_y + 70}" stroke="#1e293b" stroke-width="1.5" fill="none"/>'
        )

    # Chemistry sampling (draggable rect)
    if chemistry_sampling:
        cs_x, cs_y = 100, 360
        parts.append(_rect(cs_x, cs_y, 110, 70, chemistry_sampling.tag, "Chemistry\nSampling", fill="#fef3c7"))

    # Redox control (draggable rect)
    if redox_control:
        rc_x, rc_y = 100, 450
        parts.append(_rect(rc_x, rc_y, 110, 70, redox_control.tag, "Redox\nControl", fill="#fde68a"))

    # Secondary loop pump (draggable rect + ISA symbol)
    if secondary_pump:
        sec_pump_x, sec_pump_y = 840, 460
        parts.append(_rect(sec_pump_x, sec_pump_y, 100, 100, secondary_pump.tag, "Secondary\nPump", fill="#fef9c3"))
        # ISA pump symbol overlay
        parts.append(_isa_pump(sec_pump_x + 50, sec_pump_y + 50, size=35))

    # Power block (draggable rect)
    if power_block:
        pb_x, pb_y = 1050, 260
        parts.append(_rect(pb_x, pb_y, 120, 110, power_block.tag, "Power Block", fill="#fef3c7"))

    # ========================================================================
    # PROCESS LINES - ALL CONNECTIONS (updated for new component positions)
    # ========================================================================

    # Primary loop connections
    parts.append(_arrow(400, 325, 520, 360, "FLiBe 650°C", "#1d4ed8"))  # Reactor to pump

    if primary_hx and primary_pump:
        parts.append(_arrow(620, 360, 720, 315, "FLiBe hot 650°C", "#1d4ed8"))  # Pump to HX
        # Return path with curve
        parts.append(_arrow(720, 370, 400, 370, "FLiBe cool 550°C", "#1d4ed8", curved=True, curve_offset=-20))  # HX to reactor

    # Drain connection
    if drain:
        parts.append(_arrow(340, 400, 330, 540, "Drain", "#7c3aed"))  # Reactor to drain
        # Freeze plug valve symbol at midpoint
        parts.append(_isa_valve(335, 470, valve_type="safety", size=18))

    # Cover gas connection
    if cover_gas:
        parts.append(_arrow(230, 170, 295, 250, "He/Ar supply", "#10b981"))  # Cover gas to reactor

    # Off-gas system chain
    if offgas_holdup:
        parts.append(_arrow(365, 260, 510, 170, "Off-gas", "#84cc16"))  # Reactor to holdup

    if offgas_compressor and offgas_holdup:
        parts.append(_arrow(575, 170, 620, 170, "Off-gas flow", "#84cc16"))  # Holdup to compressor

    if offgas_filter and offgas_compressor:
        parts.append(_arrow(715, 170, 760, 170, "Compressed", "#84cc16"))  # Compressor to filter

    if offgas_stack and offgas_filter:
        parts.append(_arrow(855, 170, 900, 170, "To stack", "#84cc16"))  # Filter to stack

    # Auxiliary heat removal connections
    if aux_heat_removal:
        parts.append(_arrow(400, 310, 1050, 495, "Passive DHR", "#ef4444", curved=True, curve_offset=20))  # Reactor to AHR

    if aux_heat_removal and heat_sink:
        parts.append(_arrow(1170, 495, 1210, 495, "Heat rejection", "#ef4444"))  # AHR to heat sink

    # Chemistry connections
    if chemistry_sampling:
        parts.append(_isa_signal_line(210, 395, 280, 360, "electric"))  # Sampling line from reactor
        parts.append('<text x="235" y="375" font-size="9" fill="#f59e0b">Sample</text>')

    if redox_control:
        parts.append(_arrow(210, 485, 280, 380, "H₂ injection", "#b45309"))  # Redox control to reactor

    # Secondary loop connections
    if secondary_pump and primary_hx:
        parts.append(_arrow(800, 320, 870, 460, "Sec salt cool", "#eab308", curved=True, curve_offset=15))  # HX to secondary pump

    if secondary_pump and power_block:
        parts.append(_arrow(940, 510, 1080, 315, "Hot sec 640°C", "#ca8a04", curved=True, curve_offset=20))  # Secondary to power block

    # Heat sink connections
    if power_block and heat_sink:
        parts.append(_arrow(1170, 315, 1240, 450, "Waste heat", "#94a3b8", curved=True, curve_offset=15))  # Power block to heat sink

    # ========================================================================
    # INSTRUMENTATION - ISA BALLOONS (updated for new positions)
    # ========================================================================

    # Primary loop temperature transmitters
    parts.append(_isa_instrument_balloon(250, 300, "TT-201", field_mounted=False))
    parts.append(_isa_signal_line(250, 325, 280, 315, "electric"))

    parts.append(_isa_instrument_balloon(800, 220, "TT-202", field_mounted=False))
    parts.append(_isa_signal_line(800, 245, 780, 260, "electric"))

    # Primary flow transmitter
    parts.append(_isa_instrument_balloon(570, 330, "FT-401", field_mounted=False))
    parts.append(_isa_signal_line(570, 355, 570, 360, "electric"))

    # Primary pressure transmitter
    parts.append(_isa_instrument_balloon(460, 340, "PT-301", field_mounted=False))
    parts.append(_isa_signal_line(460, 365, 480, 360, "electric"))

    # Reactor neutron flux and level
    parts.append(_isa_instrument_balloon(370, 220, "NT-101", field_mounted=False))
    parts.append(_isa_signal_line(370, 245, 355, 260, "electric"))

    parts.append(_isa_instrument_balloon(250, 430, "LT-501", field_mounted=False))
    parts.append(_isa_signal_line(250, 455, 280, 390, "electric"))

    # Off-gas pressure and radiation
    parts.append(_isa_instrument_balloon(530, 100, "PT-302", field_mounted=False))
    parts.append(_isa_signal_line(530, 125, 527, 130, "electric"))

    parts.append(_isa_instrument_balloon(670, 100, "RT-801", field_mounted=False))
    parts.append(_isa_signal_line(670, 125, 667, 130, "electric"))

    # Secondary loop instrumentation
    if secondary_pump:
        parts.append(_isa_instrument_balloon(970, 490, "TT-203", field_mounted=False))
        parts.append(_isa_signal_line(970, 515, 940, 510, "electric"))

        parts.append(_isa_instrument_balloon(980, 420, "FT-402", field_mounted=False))
        parts.append(_isa_signal_line(980, 445, 940, 460, "electric"))

    # Drain tank level
    if drain:
        parts.append(_isa_instrument_balloon(250, 590, "LT-502", field_mounted=False))
        parts.append(_isa_signal_line(250, 615, 280, 600, "electric"))

    # Heat sink temperature
    if heat_sink:
        parts.append(_isa_instrument_balloon(1350, 495, "TT-204", field_mounted=False))
        parts.append(_isa_signal_line(1350, 520, 1330, 505, "electric"))

    # ========================================================================
    # CONTROL VALVES - ISA SYMBOLS (updated for new positions)
    # ========================================================================

    # Primary flow control valve
    parts.append(_isa_valve(570, 360, valve_type="control", size=18))
    parts.append('<text x="570" y="395" font-size="8" text-anchor="middle" fill="#475569">FCV-401</text>')

    # Cover gas pressure control valve
    if cover_gas:
        parts.append(_isa_valve(265, 215, valve_type="control", size=16))
        parts.append('<text x="265" y="245" font-size="8" text-anchor="middle" fill="#475569">PCV-301</text>')

    # Off-gas isolation valve
    if offgas_holdup and offgas_compressor:
        parts.append(_isa_valve(595, 170, valve_type="gate", size=14))
        parts.append('<text x="595" y="200" font-size="7" text-anchor="middle" fill="#475569">V-301</text>')

    # Freeze plug valve (already added in drain connection section)

    # Secondary flow control
    if secondary_pump and power_block:
        parts.append(_isa_valve(1010, 390, valve_type="control", size=16))
        parts.append('<text x="1010" y="420" font-size="8" text-anchor="middle" fill="#475569">FCV-402</text>')

    # Controllers section with better spacing
    parts.append(
        '<text x="1210" y="485" font-size="15" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">Control Loops</text>'
    )
    loop_x = 1190
    base_y = 500
    for idx, loop in enumerate(loops[:4]):
        y = base_y + idx * 62
        loop_name = _truncate_text(loop.name, 25)
        parts.append(_rect(loop_x, y, 280, 48, loop.tag, loop_name, fill="#f0f9ff"))

    # Trips section
    parts.append(
        '<text x="1210" y="755" font-size="15" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">Protection Trips</text>'
    )
    trip_x = 1190
    trip_base_y = 770
    for idx, trip in enumerate(trips[:3]):
        y = trip_base_y + idx * 62
        trip_name = _truncate_text(trip.name, 25)
        parts.append(_rect(trip_x, y, 280, 48, trip.tag, trip_name, fill="#fef2f2"))

    # Render additional components in a grid layout below main diagram
    if additional_components:
        add_comp_start_y = base_height - 140
        parts.append(
            f'<text x="50" y="{add_comp_start_y}" font-size="20" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">Additional Components (Detail Level)</text>'
        )

        # Group components by system for organized display
        by_system = {}
        for comp in additional_components:
            if comp.system_id not in by_system:
                by_system[comp.system_id] = []
            by_system[comp.system_id].append(comp)

        # Render in grid: 5 components per row
        grid_start_y = add_comp_start_y + 30
        grid_x = 80
        grid_y = grid_start_y
        col = 0
        max_cols = 5
        comp_width = 280
        comp_height = 110
        spacing_x = 20
        spacing_y = 20

        for system_id in sorted(by_system.keys()):
            for comp in by_system[system_id]:
                # Get system color
                fill_color = _system_color(comp.system_id)
                # Make it lighter for better visibility
                if fill_color.startswith("#"):
                    fill_color = fill_color + "40"  # Add transparency

                # Truncate component name
                comp_name = _truncate_text(comp.name, 30)
                sublabel = f"{comp.tag}\n{comp.system_id.replace('_', ' ')}"

                parts.append(_rect(grid_x, grid_y, comp_width, comp_height, comp_name, sublabel, fill=fill_color))

                col += 1
                if col >= max_cols:
                    col = 0
                    grid_y += comp_height + spacing_y
                    grid_x = 80
                else:
                    grid_x += comp_width + spacing_x

    # Summary panel (moved down if there are additional components)
    summary_y = base_height - 130 + (additional_rows * 140) if additional_components else 850
    parts.append(
        f'<rect x="80" y="{summary_y}" width="1070" height="95" rx="16" ry="16" fill="#f8fafc" stroke="#cbd5e1" stroke-width="2"/>'
    )
    parts.append(
        f'<text x="105" y="{summary_y + 30}" font-size="15" font-family="Arial, sans-serif" font-weight="700" fill="#0f172a">Generated Protection and Control Basis</text>'
    )

    if trips:
        trip_names = [_truncate_text(trip.name, 40) for trip in trips[:3]]
        trip_text = "; ".join(trip_names)
        wrapped_trips = _wrap_text(trip_text, 110)
        for idx, line in enumerate(wrapped_trips[:2]):
            parts.append(
                f'<text x="105" y="{summary_y + 55 + idx * 18}" font-size="13" font-family="Arial, sans-serif" fill="#475569">Trips: {escape(line)}</text>'
            )

    if loops:
        loop_names = [_truncate_text(loop.name, 40) for loop in loops[:4]]
        loop_text = "; ".join(loop_names)
        parts.append(
            f'<text x="105" y="{summary_y + 80}" font-size="13" font-family="Arial, sans-serif" fill="#475569">Loops: {escape(_truncate_text(loop_text, 110))}</text>'
        )

    parts.append(SVG_FOOTER)
    svg_content = "".join(parts)
    return INTERACTIVE_HTML_TEMPLATE.format(svg_content=svg_content)
