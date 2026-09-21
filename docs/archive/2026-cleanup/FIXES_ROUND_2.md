# Critical Fixes Round 2 - Connections & Information Display

## Issues Fixed

### 1. ✅ BIM CAD - Missing Connections in Complex Models
**Problem:** Many piping connections were not appearing, especially in higher detail levels
**Root Cause:** Interface lookup was failing because component positions weren't being found
**Fixes:**
- Updated interface building to track both source and target component systems
- Added source/target tag tracking to each interface
- Ensured all components have positions before building interfaces
- Added validation that both source_pos and dst_pos exist before creating interface

**Changes in `bim_3d.py`:**
```python
# Now tracks system for each interface
interfaces_js.append(f"""{{
    from: [{src_pos[0]}, {src_pos[2]}, {src_pos[1]}],
    to: [{dst_pos[0]}, {dst_pos[2]}, {dst_pos[1]}],
    color: "{color}",
    medium: "{interface.medium}",
    role: "{interface.role}",
    sourceSystem: "{src_system}",
    targetSystem: "{dst_system}",
    sourceTag: "{interface.source_tag}",
    targetTag: "{interface.target_tag}"
}}""")
```

### 2. ✅ BIM CAD - Connections Not Deactivating with Layer Filtering
**Problem:** When hiding a system layer, pipes/connections remained visible
**Root Cause:** Pipes weren't tracked by system and weren't being updated when layers toggled
**Fixes:**
- Added `pipesBySystem` dictionary to group pipes by source/target system
- Created `updatePipeVisibility()` function that shows pipes only if either endpoint's system is visible
- Updated `toggleSystemLayer()` to call `updatePipeVisibility()`
- Updated `togglePipes()` to respect system visibility

**Logic:**
```javascript
// A pipe is visible if:
// 1. showPipes is true (global pipes toggle)
// 2. AND (source system is visible OR target system is visible)
pipe.visible = showPipes && (sourceVisible || targetVisible);
```

**Changes in `bim_3d.py`:**
- Line ~455: Added `pipesBySystem = {}` tracking
- Line ~1077: Group pipes by both source and target systems when adding
- Line ~1214: New `updatePipeVisibility()` function
- Line ~1168: Updated `togglePipes()` to use `updatePipeVisibility()`

### 3. ✅ PFD - Missing Information & Component Details
**Problem:** PFD wasn't showing all expected information and flow data
**Root Cause:**
1. Interface lookups were failing because tag pairs didn't match (looking for E-401→PB-701 but actual path is E-220→IHX-320→PB-701)
2. No visibility into what components were found vs. not found

**Fixes:**
- Created `_find_interface_path()` function that finds interfaces even through intermediate components
- Uses BFS to search up to N hops (default 3, configurable)
- Returns the first interface in the path if connection exists
- Added component count summary at top
- Added main flow component summary showing which tags were found
- Added additional component count in grid section

**New Function:**
```python
def _find_interface_path(interfaces: list[InterfaceSpec], source_tag: str, target_tag: str, max_hops: int = 3) -> InterfaceSpec | None:
    """
    Find an interface between source and target, allowing for intermediate components.
    Returns the first interface in the path if found.
    """
    # Direct connection check
    # BFS through intermediate components up to max_hops
    # Returns interface with flow data if path exists
```

**Changes in `diagram_svg.py`:**
- Line ~788: New `_find_interface_path()` function
- Line ~943: Updated all arrow rendering to use `_find_interface_path()` instead of direct lookups
- Line ~855: Added component/interface count summary
- Line ~969: Added main flow components list
- Line ~1023: Added additional components count

### 4. ✅ P&ID - Missing Information Display
**Problem:** P&ID wasn't showing component and instrumentation counts
**Fix:** Added summary line showing:
- Total components
- Total instruments
- Total control loops
- Total trips

**Changes in `diagram_svg.py`:**
- Line ~1140: Added info summary display

## Testing Checklist

### BIM CAD Tab - Connections
- [ ] Load standard detail level (50-80 components)
- [ ] Verify piping connections appear between all main components
- [ ] Load comprehensive detail level (200+ components)
- [ ] Verify ALL components have connections where expected
- [ ] Toggle off "Primary Circulation" system
- [ ] Verify pipes to/from primary components disappear
- [ ] Toggle off "Power Conversion" system
- [ ] Verify power block connections disappear
- [ ] Toggle "Show All" and "Hide All"
- [ ] Verify all pipes show/hide correctly
- [ ] Use "Toggle Pipes" button
- [ ] Verify all pipes toggle on/off while respecting system visibility

### PFD Tab - Information Display
- [ ] Check top line shows: "Total components: X | Interfaces: Y | Systems: Z"
- [ ] Check component summary line shows found main components with tags
- [ ] Verify reactor → pump → HX arrows have flow data labels (kg/s, °C)
- [ ] Verify secondary loop arrows show
- [ ] Verify drain and off-gas arrows show
- [ ] Check additional components section shows count
- [ ] Verify all arrows have appropriate labels (not just "primary salt")

### P&ID Tab - Information Display
- [ ] Check top summary shows: "Components: X | Instruments: Y | Control loops: Z | Trips: W"
- [ ] Verify instrument circles appear on diagram
- [ ] Verify control loop list appears below
- [ ] Verify protection trip list appears below
- [ ] Check additional components grid appears

### All Detail Levels
Test each detail level:
- [ ] **Minimal** (18-22 components): Basic flow only
- [ ] **Standard** (50-80 components): Full secondary, instruments
- [ ] **Detailed** (100-150 components): Subsystems visible
- [ ] **Comprehensive** (200+ components): All systems, all connections

## Expected Behavior

### BIM CAD - Connections
**Standard level (50-80 components):**
- Should see ~40-60 pipe connections
- All main flow: reactor → pump → HX → secondary → power → sink
- Drain connections from reactor
- Off-gas connections from reactor
- Fuel handling connections (if applicable)

**Comprehensive level (200+ components):**
- Should see 150-250 pipe connections
- Dense piping between all subsystems
- Multiple parallel paths (4 pumps, 4 HX, etc.)
- Instrumentation connections
- Balance-of-plant connections

**Layer Filtering:**
- Hiding "Primary Circulation" → All primary loop pipes disappear
- Hiding "Power Conversion" → Power block and its connections disappear
- Hiding "Reactor Core" → Reactor and connections to/from it disappear
- Pipes only visible if EITHER endpoint system is visible

### PFD - Information Display
Should see:
```
Autonomous MSR Process Flow Diagram
[Architecture summary text]
Total components: 78 | Interfaces: 156 | Systems: 15

Main flow components: Reactor: R-100 | Pri Pump: P-200 | Pri HX: E-220 | Sec Pump: P-600 | Power: PB-701 | Sink: UHS-801 | Drain: D-700 | Offgas: OG-301

[Flow diagram with labeled arrows]

Additional Components (Detail Level)
Showing 68 additional components not in main flow diagram
[5-column grid of additional components]
```

### P&ID - Information Display
Should see:
```
Autonomous MSR Simplified P&ID
Conceptual piping, instruments, controllers, interlocks, and protection actions
Components: 78 | Instruments: 24 | Control loops: 12 | Trips: 8

[Flow diagram with instrument circles]

Control Loops:
[Table of control loops]

Protection Trips and Actuations:
[Table of trips]

Additional Components (Detail Level)
[Grid of additional components]
```

## Files Modified

1. **src/msr_em/bim_3d.py**
   - Added sourceSystem, targetSystem, sourceTag, targetTag to interface data
   - Added pipesBySystem tracking dictionary
   - Added updatePipeVisibility() function
   - Updated toggleSystemLayer() to update pipe visibility
   - Updated togglePipes() to respect system visibility
   - Pipes now tracked by both source and target systems

2. **src/msr_em/diagram_svg.py**
   - Added _find_interface_path() function for robust interface lookup
   - Updated all arrow rendering in PFD to use path finding
   - Added component/interface count display to PFD
   - Added main flow component summary to PFD
   - Added additional component count to PFD
   - Added instrumentation count display to P&ID
   - Fixed _interface_label() to handle None input

## Known Limitations

1. **Pipe routing**: Uses simple bezier curves, not realistic plant piping routing
2. **Interface path finding**: Limited to 3-4 hops, may miss very indirect connections
3. **Performance**: With 200+ components and 250+ pipes, rendering may be slower on some devices
4. **Overlapping pipes**: Multiple pipes between same components may overlap visually

## Next Steps if Issues Persist

If you still see missing information:

1. **Check browser console** for JavaScript errors
2. **Inspect component summary line** in PFD to see which main components were found
3. **Check interface count** - should be roughly 2x component count for well-connected system
4. **Verify component tags** match expected patterns (P-2xx for primary pumps, E-2xx for HX, etc.)
5. **Try minimal detail level** first to verify basic functionality, then increase detail

## Debug Information

The diagrams now display debug/status information:

**PFD shows:**
- Total components, interfaces, systems count
- Which main flow components were successfully found (with their tags)
- How many additional components are in the grid

**P&ID shows:**
- Total components, instruments, control loops, trips count
- All same component and interface information as PFD

Use this information to diagnose any remaining issues with component selection or interface rendering.
