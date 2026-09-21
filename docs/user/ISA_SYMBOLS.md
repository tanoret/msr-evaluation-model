# ANSI/ISA 5.1-2024 Symbol Reference for Implementation

## Key Standards from ANSI/ISA 5.1-2024

### Instrument Identification Letters (First Letter - Measured Variable)
- **T** - Temperature
- **P** - Pressure
- **F** - Flow
- **L** - Level
- **N** - Neutron flux (radiation)
- **R** - Radiation
- **C** - Conductivity, redox potential

### Instrument Identification Letters (Subsequent Letters - Function)
- **I** - Indicate
- **C** - Control
- **R** - Record
- **T** - Transmit
- **S** - Switch
- **A** - Alarm
- **E** - Element (sensor)
- **Y** - Compute, convert
- **V** - Valve

### Common Combinations
- **TT** - Temperature Transmitter
- **PT** - Pressure Transmitter
- **FT** - Flow Transmitter
- **LT** - Level Transmitter
- **TIC** - Temperature Indicator Controller
- **PIC** - Pressure Indicator Controller
- **FIC** - Flow Indicator Controller
- **FCV** - Flow Control Valve
- **PSV** - Pressure Safety Valve
- **TSH** - Temperature Switch High
- **FSL** - Flow Switch Low

### Balloon Symbols
- **Circle**: Field-mounted instrument
- **Circle with horizontal line**: Control room mounted/DCS
- **Diamond**: Computed or software function
- **Square**: Auxiliary device (e.g., orifice plate)
- **Hexagon**: Computer/PLC function

### Line Types
- **Solid line**: Process piping
- **Dashed line**: Instrument signal/tubing
- **Electromagnetic/Optical**: Dashed with "//" marks
- **Pneumatic**: Dashed line
- **Electric**: Dashed with crosses
- **Hydraulic**: Dashed with dots
- **Software/Data link**: Dashed with "S" marks

### Valve Symbols (ISA Standard)
- **Gate Valve**: Rectangle with diagonal line
- **Globe Valve**: Triangle in circle
- **Check Valve**: Triangle with vertical line
- **Control Valve**: Triangle in circle with actuator line
- **Safety/Relief Valve**: Circle with spring symbol above
- **Ball Valve**: Circle with solid ball
- **Butterfly Valve**: Vertical line with disc

### Equipment Symbols
- **Vessel/Tank**: Vertical cylinder (circle in elevation)
- **Pump**: Circle with impeller symbol
- **Compressor**: Circle with diagonal lines
- **Heat Exchanger**: Rectangles with flow lines
- **Filter**: Triangle with mesh symbol
- **Reactor**: Circle with internal details

## Implementation Priorities

1. **Instrument balloons**: Circle for field, circle-with-line for control room
2. **Signal lines**: Dashed for instruments, solid for process
3. **Valve symbols**: Proper ISA shapes (not boxes)
4. **Equipment**: Standard shapes following ISA conventions
5. **Tagging**: ISA format (e.g., TT-101, FCV-201)
