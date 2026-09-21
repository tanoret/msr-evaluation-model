# Critical Fixes Summary - BIM CAD, PFD & P&ID

## Fixed Issues

### 1. ✅ BIM CAD - Missing Connections
**Problem:** Piping connections between components were not visible
**Root Cause:** Interfaces were trying to look up positions from old hardcoded dictionary
**Fix:** Updated to use algorithmic `_component_positions()` - connections now render properly with all components having valid positions

### 2. ✅ BIM CAD - Wrong Component Shapes & Sizes
**Problem:** All components had hardcoded sizes regardless of power rating or design
**Root Cause:** Sizes were static values that didn't scale with plant parameters
**Fixes Implemented:**
- **Power-based scaling**: Vessels and major equipment now scale with `(power_mwth / 100)^0.333` for realistic volume scaling
- **Flow-based scaling**: Pumps and heat exchangers scale with `(flow_kg_s / 200)^0.5`
- **Component-specific geometries**:
  - Reactor vessel: 2.0 * power_scale radius, 10.0 * power_scale height
  - Heat exchangers: Scale with flow rate
  - Pumps: Scale with flow rate
  - Tanks: Scaled appropriately for power level
  - Valves: Small realistic sizes (0.8 x 1.2 x 0.8)
  - Control rods: Thin cylinders (0.15 radius)
  - Power block: Scales with power
  - Containment: Scales with reactor size

### 3. ✅ BIM CAD - Layer Visibility Controls
**Problem:** No way to show/hide systems to reduce visual clutter
**Fixes Implemented:**
- **System layers panel** (top-right corner)
- **Checkboxes** for each system with color indicators
- **"Show All" / "Hide All"** toggle buttons
- **Real-time visibility** updates for both components and labels
- **System grouping** - all components organized by system_id internally

**New Features:**
- Components grouped into `componentsBySystem` object
- Labels grouped into `labelsBySystem` object
- `systemVisibility` tracks each system's state
- Dynamic layer list generated based on systems present

### 4. ✅ PFD & P&ID - Component Selection Failures
**Problem:** Main process flow components weren't showing in PFD/P&ID diagrams
**Root Cause:** Selection logic was looking for wrong component `kind` values:
  - Searching for "primary_pump" but components have kind="pump"
  - Searching for "primary_hx" but components have kind="heat_exchanger"
  - Component tags changed from hardcoded to generated (e.g., P-200, E-220)

**Fixes Implemented:**
- **New helper functions**:
  - `_select_component_by_tag_prefix(components, "P-2")` - finds components by tag prefix
  - `_select_component_multi(components, kind1, kind2, ...)` - tries multiple kind values

- **Robust selection logic** for PFD:
  ```python
  primary_pump = (_select_component_by_tag_prefix(components, "P-2") or
                  _select_component_multi(components, "primary_pump", "pump"))
  primary_hx = (_select_component_by_tag_prefix(components, "E-2") or
                _select_component_by_tag_prefix(components, "E-4") or
                _select_component_multi(components, "primary_hx", "heat_exchanger"))
  secondary_pump = (_select_component_by_tag_prefix(components, "P-6") or
                    _select_component_multi(components, "secondary_pump", "pump"))
  ```

- **Component tag prefixes**:
  - Primary pumps: P-200+
  - Primary HX: E-220+
  - Secondary pumps: P-600+
  - Drain tanks: D-501, D-700
  - Off-gas: OG-xxx
  - Power block: PB-xxx
  - Heat sink: UHS-xxx
  - Fuel handling: F-xxx

### 5. ✅ Color Mapping Expansion
**Problem:** Many new systems from higher detail levels had no color mapping
**Fix:** Expanded system color dictionaries from 11-23 colors to 70-85+ colors
**Files Updated:**
- `bim_3d.py`: 70+ system colors
- `diagram_svg.py`: 85+ system colors
- `cad_viz.py`: Already had comprehensive colors

## Files Modified

1. **src/msr_em/bim_3d.py** (Major rewrite)
   - Replaced hardcoded positions with `_component_positions(package, scope)`
   - Added power-based and flow-based component scaling
   - Added layer visibility controls UI (CSS + HTML)
   - Added JavaScript for layer management
   - Expanded system colors to 70+

2. **src/msr_em/diagram_svg.py** (Component selection fix)
   - Added `_select_component_by_tag_prefix()` function
   - Added `_select_component_multi()` function
   - Updated `render_pfd_svg()` with robust component selection
   - Updated `render_pid_svg()` with robust component selection
   - Expanded system colors to 85+

## Testing Checklist

- [ ] BIM CAD tab shows all components properly positioned
- [ ] BIM CAD shows connections/piping between components
- [ ] BIM CAD component sizes look realistic and scaled appropriately
- [ ] BIM CAD layers panel appears in top-right corner
- [ ] BIM CAD layer checkboxes toggle component visibility
- [ ] BIM CAD "Show All" / "Hide All" buttons work
- [ ] PFD shows reactor, pumps, heat exchangers, drain, power block
- [ ] PFD shows additional components grid below main diagram
- [ ] P&ID shows main components with instrumentation
- [ ] P&ID shows additional components grid below main diagram
- [ ] All detail levels (standard, detailed, comprehensive) display correctly
- [ ] Component counts match expected values (50-80, 100-150, 200+ respectively)

## Expected Behavior

### BIM CAD Tab
- All components visible in 3D space, properly positioned by system zones
- Connections/piping rendered between components with realistic routing
- Component sizes proportional to power rating and flow rates
- Hover over components to see tag, name, and system
- Use layer panel to show/hide individual systems
- Camera controls: Isometric, Top, Front, Side views
- Toggle Pipes and Labels buttons work

### PFD Tab
- Main flow diagram shows: reactor → pump → HX → secondary → power → sink
- Additional components displayed in grid below (5 per row)
- All components are draggable
- System filtering checkboxes work
- Connection arrows update when components are dragged

### P&ID Tab
- Same as PFD plus instrumentation circles (TT, PT, FT, etc.)
- Control loop list displayed
- Protection trip list displayed
- Draggable components with auto-updating connections

## Known Limitations

1. Component physical dimensions not stored in ComponentSpec model, so sizes are estimated based on:
   - Component kind (reactor, pump, HX, tank, etc.)
   - Power rating (from scope)
   - Flow rates (from component spec when available)

2. Interface/piping routing uses simple bezier curves, not full plant piping design

3. Layer panel shows all systems present, even if they have only 1 component

4. Containment is semi-transparent and may obscure other components when enabled
