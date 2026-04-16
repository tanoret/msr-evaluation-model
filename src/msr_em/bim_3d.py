"""Professional 3D BIM renderer using Three.js for production-ready visualization."""

from __future__ import annotations

from msr_scope_v1 import ScopeV1

from .models import PlantDesignPackage
from .cad_viz import _component_positions


def render_bim_html(package: PlantDesignPackage, scope: ScopeV1) -> str:
    """
    Generate a professional 3D BIM visualization using Three.js.

    This creates a production-ready, interactive 3D Building Information Model
    with professional materials, lighting, shadows, and camera controls.
    """

    # Use algorithmic component positioning that scales with detail level
    positions = _component_positions(package, scope)

    # Comprehensive system color mapping for all detail levels
    system_colors = {
        # Reactor systems
        "reactor": "#2563eb",
        "reactor_core": "#2563eb",
        "moderator_reflector": "#3b82f6",
        "reactivity_control": "#60a5fa",
        "reactor_auxiliary": "#1e40af",

        # Primary heat transport
        "primary_heat_transport": "#f97316",
        "primary_circulation": "#f97316",
        "primary_heat_exchangers": "#fb923c",
        "primary_heating": "#ea580c",
        "primary_pressure_control": "#c2410c",
        "primary_piping_valves": "#9a3412",

        # Secondary/intermediate systems
        "secondary_or_intermediate": "#0f766e",
        "secondary_circulation": "#0f766e",
        "intermediate_hx": "#14b8a6",
        "secondary_heating_pressure": "#0d9488",

        # Shutdown and drain
        "shutdown_drain": "#7c3aed",
        "freeze_plug_system": "#8b5cf6",
        "drain_tanks": "#a78bfa",
        "drain_transfer": "#6d28d9",

        # Off-gas and cover gas
        "offgas_covergas": "#64748b",
        "cover_gas_supply": "#475569",
        "offgas_collection": "#64748b",
        "offgas_treatment": "#94a3b8",
        "offgas_disposal": "#cbd5e1",

        # Chemistry and sampling
        "chemistry_redox": "#b45309",
        "salt_sampling": "#d97706",
        "redox_control": "#f59e0b",
        "corrosion_monitoring": "#fbbf24",

        # Fuel handling
        "fuel_handling_feed": "#0891b2",
        "fuel_storage": "#06b6d4",
        "fuel_addition": "#22d3ee",
        "fuel_processing": "#0e7490",
        "waste_salt": "#155e75",

        # Power conversion
        "power_conversion": "#111827",

        # Containment and auxiliary
        "containment_auxiliary": "#16a34a",
        "containment_structure": "#22c55e",
        "containment_ventilation": "#4ade80",
        "auxiliary_heat_removal": "#15803d",
        "shield_cooling": "#166534",
        "cell_hvac": "#86efac",

        # Instrumentation and control
        "instrumentation_controls": "#db2777",
        "nuclear_instrumentation": "#ec4899",
        "process_instrumentation": "#f472b6",
        "control_system": "#be185d",
        "protection_system": "#9f1239",
        "radiation_monitoring": "#f9a8d4",

        # Electrical power
        "electrical_power": "#475569",
        "normal_power": "#64748b",
        "emergency_power": "#94a3b8",
        "ups_system": "#334155",
        "grounding_lightning": "#1e293b",

        # Balance of plant
        "service_water": "#0ea5e9",
        "instrument_air": "#38bdf8",
        "fire_protection": "#dc2626",
        "radioactive_waste": "#fcd34d",
        "control_facilities": "#a855f7",
    }

    # Calculate power-based scaling factor for vessels and equipment
    power_mwth = scope.design_variant.target_power_mwth
    power_scale = (power_mwth / 100.0) ** 0.333  # Cube root scaling for volume

    # Build component data for JavaScript with intelligent sizing
    components_js = []
    for comp in package.components:
        pos = positions.get(comp.tag, (0.0, 0.0, 0.0))
        color = system_colors.get(comp.system_id, "#334155")

        # Determine geometry and size based on component type with realistic scaling
        if comp.kind == "reactor_vessel":
            geometry_type = "reactor"
            radius = 2.0 * power_scale
            height = 10.0 * power_scale
            size_params = f"radius: {radius}, height: {height}"
        elif comp.kind in {"drain_tank", "storage_tank", "buffer_tank"}:
            geometry_type = "tank"
            radius = 1.1 * power_scale * 0.7
            height = 5.0 * power_scale * 0.8
            size_params = f"radius: {radius}, height: {height}"
        elif comp.kind in {"cover_gas_vessel", "offgas_holdup"}:
            geometry_type = "sphere"
            radius = 1.2 * power_scale * 0.6
            size_params = f"radius: {radius}"
        elif comp.kind == "heat_exchanger":
            geometry_type = "heatexchanger"
            # Scale based on flow if available
            flow_scale = 1.0
            if comp.nominal_flow_kg_s:
                flow_scale = (comp.nominal_flow_kg_s / 200.0) ** 0.5
            radius = 1.2 * flow_scale
            height = 6.0 * flow_scale
            size_params = f"radius: {radius}, height: {height}"
        elif comp.kind in {"pump", "secondary_pump", "primary_pump", "pump_motor"}:
            geometry_type = "pump"
            # Scale pumps based on flow
            flow_scale = 1.0
            if comp.nominal_flow_kg_s:
                flow_scale = (comp.nominal_flow_kg_s / 200.0) ** 0.5
            width = 2.6 * flow_scale
            height = 2.0 * flow_scale
            depth = 2.2 * flow_scale
            size_params = f"width: {width}, height: {height}, depth: {depth}"
        elif comp.kind == "power_block":
            geometry_type = "building"
            size_params = f"width: {4.6 * power_scale}, height: {3.2 * power_scale}, depth: {3.0 * power_scale}"
        elif comp.kind in {"electrical_distribution", "electrical_panel", "transformer"}:
            geometry_type = "cabinet"
            size_params = f"width: {2.0}, height: {2.5}, depth: {1.0}"
        elif comp.kind in {"chemistry_skid", "sampling_station", "fuel_feed"}:
            geometry_type = "skid"
            size_params = f"width: {3.5 * power_scale * 0.7}, height: {2.8 * power_scale * 0.7}, depth: {2.5 * power_scale * 0.7}"
        elif comp.kind in {"decay_heat_remover", "ultimate_heat_sink"}:
            geometry_type = "cooler"
            size_params = f"width: {3.0 * power_scale * 0.6}, height: {4.0 * power_scale * 0.6}, depth: {3.0 * power_scale * 0.6}"
        elif comp.kind in {"moderator", "reflector"}:
            geometry_type = "cylinder"
            size_params = f"radius: {1.5 * power_scale}, height: {8.0 * power_scale}"
        elif comp.kind in {"control_rod_drive", "control_rod"}:
            geometry_type = "rod"
            size_params = "radius: 0.15, height: 4.0"
        elif comp.kind == "freeze_plug":
            geometry_type = "plug"
            size_params = "radius: 0.4, height: 0.8"
        elif comp.kind == "containment":
            geometry_type = "containment"
            # Containment scales with reactor
            size_params = f"width: {18.0 * power_scale}, height: {15.0 * power_scale}, depth: {18.0 * power_scale}"
        elif comp.kind in {"valve", "isolation_valve", "control_valve"}:
            geometry_type = "valve"
            size_params = "radius: 0.4, height: 0.8"
        elif comp.kind == "check_valve":
            geometry_type = "checkvalve"
            size_params = "radius: 0.4, height: 0.8"
        elif comp.kind in {"temperature_transmitter", "pressure_transmitter", "flow_transmitter", "level_transmitter"}:
            geometry_type = "instrument"
            size_params = "width: 0.3, height: 0.4, depth: 0.2"
        elif comp.kind in {"piping", "pipe_segment"}:
            geometry_type = "pipe"
            size_params = "radius: 0.3, height: 3.0"
        elif comp.kind in {"hvac_unit", "hepa_filter", "ventilation_system"}:
            geometry_type = "duct"
            size_params = "width: 2.0, height: 1.5, depth: 1.5"
        elif comp.kind in {"controller", "control_room"}:
            geometry_type = "console"
            size_params = "width: 3.0, height: 2.0, depth: 1.0"
        else:
            # Default equipment box
            geometry_type = "box"
            size_params = "width: 2.0, height: 1.8, depth: 1.6"

        opacity = "0.15" if comp.kind == "containment" else "1.0"

        components_js.append(f"""{{
            tag: "{comp.tag}",
            name: "{comp.name}",
            system: "{comp.system_id}",
            kind: "{comp.kind}",
            position: [{pos[0]}, {pos[2]}, {pos[1]}],
            color: "{color}",
            geometryType: "{geometry_type}",
            {size_params},
            opacity: {opacity}
        }}""")

    # Build interface connections with system tracking
    # Create component lookup for faster access
    comp_by_tag = {c.tag: c for c in package.components}

    interfaces_js = []
    skipped_interfaces = []

    for interface in package.interfaces:
        src_pos = positions.get(interface.source_tag)
        dst_pos = positions.get(interface.target_tag)

        if not src_pos:
            skipped_interfaces.append(f"No position for source {interface.source_tag}")
            continue
        if not dst_pos:
            skipped_interfaces.append(f"No position for target {interface.target_tag}")
            continue

        # Get components
        src_comp = comp_by_tag.get(interface.source_tag)
        dst_comp = comp_by_tag.get(interface.target_tag)

        if not src_comp:
            skipped_interfaces.append(f"No component found for source {interface.source_tag}")
            continue
        if not dst_comp:
            skipped_interfaces.append(f"No component found for target {interface.target_tag}")
            continue

        src_system = src_comp.system_id
        dst_system = dst_comp.system_id
        color = system_colors.get(src_system, "#334155")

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

    components_data = ",\n        ".join(components_js)
    interfaces_data = ",\n        ".join(interfaces_js)

    # Add debug info as JavaScript comment
    debug_info = f"""
    // DEBUG INFO:
    // Total components in package: {len(package.components)}
    // Total interfaces in package: {len(package.interfaces)}
    // Components with positions: {len(positions)}
    // Interfaces successfully built: {len(interfaces_js)}
    // Skipped interfaces: {len(skipped_interfaces)}
    """
    if skipped_interfaces[:5]:  # Show first 5 skipped
        debug_info += f"// First skipped reasons: {'; '.join(skipped_interfaces[:5])}\n"

    html = f'''
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{
            margin: 0;
            overflow: hidden;
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        }}
        #container {{
            width: 100vw;
            height: 100vh;
            position: relative;
        }}
        #info {{
            position: absolute;
            top: 20px;
            left: 20px;
            background: rgba(255, 255, 255, 0.95);
            padding: 20px 24px;
            border-radius: 12px;
            box-shadow: 0 8px 32px rgba(0,0,0,0.2);
            z-index: 100;
            max-width: 400px;
            backdrop-filter: blur(10px);
        }}
        #info h2 {{
            margin: 0 0 12px 0;
            font-size: 20px;
            font-weight: 700;
            color: #0f172a;
        }}
        #info p {{
            margin: 0;
            font-size: 13px;
            color: #475569;
            line-height: 1.6;
        }}
        #controls {{
            position: absolute;
            bottom: 20px;
            left: 20px;
            background: rgba(255, 255, 255, 0.95);
            padding: 16px 20px;
            border-radius: 12px;
            box-shadow: 0 8px 32px rgba(0,0,0,0.2);
            z-index: 100;
            backdrop-filter: blur(10px);
        }}
        #controls h3 {{
            margin: 0 0 12px 0;
            font-size: 14px;
            font-weight: 700;
            color: #0f172a;
        }}
        .control-row {{
            display: flex;
            gap: 12px;
            margin-bottom: 8px;
        }}
        .control-btn {{
            background: #3b82f6;
            color: white;
            border: none;
            padding: 8px 16px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 600;
            transition: all 0.2s;
        }}
        .control-btn:hover {{
            background: #2563eb;
            transform: translateY(-1px);
            box-shadow: 0 4px 12px rgba(59, 130, 246, 0.4);
        }}
        .control-btn:active {{
            transform: translateY(0);
        }}
        #layers {{
            position: absolute;
            top: 20px;
            right: 20px;
            background: rgba(255, 255, 255, 0.95);
            padding: 16px 20px;
            border-radius: 12px;
            box-shadow: 0 8px 32px rgba(0,0,0,0.2);
            z-index: 100;
            backdrop-filter: blur(10px);
            max-height: 80vh;
            overflow-y: auto;
            min-width: 250px;
        }}
        #layers h3 {{
            margin: 0 0 12px 0;
            font-size: 14px;
            font-weight: 700;
            color: #0f172a;
        }}
        .layer-item {{
            display: flex;
            align-items: center;
            gap: 8px;
            margin-bottom: 6px;
            padding: 4px 0;
        }}
        .layer-item input[type="checkbox"] {{
            width: 16px;
            height: 16px;
            cursor: pointer;
        }}
        .layer-item label {{
            font-size: 12px;
            color: #334155;
            cursor: pointer;
            user-select: none;
            flex: 1;
        }}
        .layer-color {{
            width: 20px;
            height: 20px;
            border-radius: 4px;
            border: 2px solid #cbd5e1;
        }}
        .layers-toggle {{
            background: #10b981;
            color: white;
            border: none;
            padding: 6px 12px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 11px;
            font-weight: 600;
            margin-bottom: 8px;
            width: 100%;
        }}
        .layers-toggle:hover {{
            background: #059669;
        }}
        #tooltip {{
            position: absolute;
            background: rgba(15, 23, 42, 0.95);
            color: white;
            padding: 12px 16px;
            border-radius: 8px;
            font-size: 13px;
            pointer-events: none;
            display: none;
            z-index: 1000;
            box-shadow: 0 4px 24px rgba(0,0,0,0.3);
            backdrop-filter: blur(10px);
        }}
        #tooltip .tag {{
            font-weight: 700;
            color: #60a5fa;
            margin-bottom: 4px;
        }}
        #loading {{
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: rgba(255, 255, 255, 0.95);
            padding: 32px 48px;
            border-radius: 16px;
            box-shadow: 0 8px 32px rgba(0,0,0,0.2);
            text-align: center;
            z-index: 200;
        }}
        #loading h3 {{
            margin: 0;
            font-size: 18px;
            font-weight: 700;
            color: #0f172a;
        }}
        .spinner {{
            width: 40px;
            height: 40px;
            margin: 16px auto 0;
            border: 4px solid #e2e8f0;
            border-top-color: #3b82f6;
            border-radius: 50%;
            animation: spin 1s linear infinite;
        }}
        @keyframes spin {{
            to {{ transform: rotate(360deg); }}
        }}
    </style>
</head>
<body>
    <div id="container"></div>
    <div id="loading">
        <h3>Loading 3D BIM Model</h3>
        <div class="spinner"></div>
    </div>
    <div id="info">
        <h2>3D BIM View</h2>
        <p>Interactive Building Information Model with realistic materials, lighting, and shadows. Drag to rotate, scroll to zoom, right-click to pan.</p>
    </div>
    <div id="controls">
        <h3>Camera Views</h3>
        <div class="control-row">
            <button class="control-btn" onclick="setView('iso')">Isometric</button>
            <button class="control-btn" onclick="setView('top')">Top</button>
            <button class="control-btn" onclick="setView('front')">Front</button>
            <button class="control-btn" onclick="setView('side')">Side</button>
        </div>
        <div class="control-row">
            <button class="control-btn" onclick="togglePipes()">Toggle Pipes</button>
            <button class="control-btn" onclick="toggleLabels()">Toggle Labels</button>
        </div>
        <div class="control-row">
            <button class="control-btn" style="background: #ef4444;" onclick="highlightPipes()">Debug: Highlight Pipes</button>
        </div>
    </div>
    <div id="layers">
        <h3>System Layers</h3>
        <button class="layers-toggle" onclick="toggleAllLayers(true)">Show All</button>
        <button class="layers-toggle" onclick="toggleAllLayers(false)">Hide All</button>
        <div id="layers-list"></div>
    </div>
    <div id="tooltip"></div>

    <script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
    <script>
        {debug_info}
        const components = [
            {components_data}
        ];

        const interfaces = [
            {interfaces_data}
        ];

        // Debug logging
        console.log('BIM 3D Viewer Debug Info:');
        console.log('Components loaded:', components.length);
        console.log('Interfaces loaded:', interfaces.length);
        console.log('First 3 components:', components.slice(0, 3));
        console.log('First 3 interfaces:', interfaces.slice(0, 3));

        let scene, camera, renderer, controls;
        let componentMeshes = [];
        let pipeMeshes = [];
        let labelSprites = [];
        let componentsBySystem = {{}};  // Group components by system for layer filtering
        let labelsBySystem = {{}};
        let pipesBySystem = {{}};  // Group pipes by system for layer filtering
        let showPipes = true;
        let showLabels = true;
        let systemVisibility = {{}};  // Track which systems are visible
        const raycaster = new THREE.Raycaster();
        const mouse = new THREE.Vector2();
        const tooltip = document.getElementById('tooltip');

        // System name mapping for display
        const systemNames = {{
            'reactor': 'Reactor',
            'reactor_core': 'Reactor Core',
            'moderator_reflector': 'Moderator',
            'reactivity_control': 'Control Rods',
            'primary_heat_transport': 'Primary Loop',
            'primary_circulation': 'Primary Circulation',
            'primary_heat_exchangers': 'Primary HX',
            'secondary_or_intermediate': 'Secondary Loop',
            'secondary_circulation': 'Secondary Circulation',
            'shutdown_drain': 'Drain System',
            'drain_tanks': 'Drain Tanks',
            'offgas_covergas': 'Off-gas',
            'offgas_treatment': 'Off-gas Treatment',
            'chemistry_redox': 'Chemistry',
            'fuel_handling_feed': 'Fuel Handling',
            'power_conversion': 'Power Block',
            'containment_auxiliary': 'Containment',
            'instrumentation_controls': 'I&C',
            'electrical_power': 'Electrical',
            'service_water': 'Service Water',
            'instrument_air': 'Instrument Air',
            'fire_protection': 'Fire Protection'
        }};

        function init() {{
            // Scene setup
            scene = new THREE.Scene();
            scene.background = new THREE.Color(0xf8fafc);
            scene.fog = new THREE.Fog(0xf8fafc, 40, 100);

            // Camera
            camera = new THREE.PerspectiveCamera(50, window.innerWidth / window.innerHeight, 0.1, 1000);
            camera.position.set(35, 25, 35);

            // Renderer with antialiasing and shadows
            renderer = new THREE.WebGLRenderer({{ antialias: true, alpha: true }});
            renderer.setSize(window.innerWidth, window.innerHeight);
            renderer.setPixelRatio(window.devicePixelRatio);
            renderer.shadowMap.enabled = true;
            renderer.shadowMap.type = THREE.PCFSoftShadowMap;
            renderer.outputEncoding = THREE.sRGBEncoding;
            renderer.toneMapping = THREE.ACESFilmicToneMapping;
            renderer.toneMappingExposure = 1.2;
            document.getElementById('container').appendChild(renderer.domElement);

            // Orbit controls
            controls = new THREE.OrbitControls(camera, renderer.domElement);
            controls.enableDamping = true;
            controls.dampingFactor = 0.05;
            controls.screenSpacePanning = false;
            controls.minDistance = 10;
            controls.maxDistance = 100;
            controls.maxPolarAngle = Math.PI / 2;

            // Professional lighting setup
            const ambientLight = new THREE.AmbientLight(0xffffff, 0.4);
            scene.add(ambientLight);

            const sunLight = new THREE.DirectionalLight(0xffffff, 0.8);
            sunLight.position.set(50, 80, 50);
            sunLight.castShadow = true;
            sunLight.shadow.mapSize.width = 2048;
            sunLight.shadow.mapSize.height = 2048;
            sunLight.shadow.camera.near = 0.5;
            sunLight.shadow.camera.far = 200;
            sunLight.shadow.camera.left = -50;
            sunLight.shadow.camera.right = 50;
            sunLight.shadow.camera.top = 50;
            sunLight.shadow.camera.bottom = -50;
            scene.add(sunLight);

            const fillLight = new THREE.DirectionalLight(0x88ccff, 0.3);
            fillLight.position.set(-50, 30, -50);
            scene.add(fillLight);

            const rimLight = new THREE.DirectionalLight(0xffffff, 0.2);
            rimLight.position.set(0, 20, -50);
            scene.add(rimLight);

            // Ground plane with grid
            const groundGeometry = new THREE.PlaneGeometry(100, 100);
            const groundMaterial = new THREE.MeshStandardMaterial({{
                color: 0xe2e8f0,
                roughness: 0.8,
                metalness: 0.2
            }});
            const ground = new THREE.Mesh(groundGeometry, groundMaterial);
            ground.rotation.x = -Math.PI / 2;
            ground.position.y = -8;
            ground.receiveShadow = true;
            scene.add(ground);

            const gridHelper = new THREE.GridHelper(100, 50, 0x94a3b8, 0xcbd5e1);
            gridHelper.position.y = -7.9;
            scene.add(gridHelper);

            // Function to create realistic reactor vessel with internals
            function createReactorVessel(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.3,
                    metalness: 0.8,
                    envMapIntensity: 1.0
                }});

                // Main vessel body
                const bodyGeom = new THREE.CylinderGeometry(comp.radius, comp.radius, comp.height, 32);
                const body = new THREE.Mesh(bodyGeom, material);
                body.castShadow = true;
                body.receiveShadow = true;
                group.add(body);

                // Top head (ellipsoidal)
                const topHeadGeom = new THREE.SphereGeometry(comp.radius, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2);
                const topHead = new THREE.Mesh(topHeadGeom, material);
                topHead.position.y = comp.height / 2;
                topHead.castShadow = true;
                group.add(topHead);

                // Bottom head
                const bottomHeadGeom = new THREE.SphereGeometry(comp.radius, 32, 16, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2);
                const bottomHead = new THREE.Mesh(bottomHeadGeom, material);
                bottomHead.position.y = -comp.height / 2;
                bottomHead.castShadow = true;
                group.add(bottomHead);

                // Internal core structure
                const coreGeom = new THREE.CylinderGeometry(comp.radius * 0.6, comp.radius * 0.6, comp.height * 0.7, 24);
                const coreMaterial = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color('#fbbf24'),
                    roughness: 0.5,
                    metalness: 0.5,
                    transparent: true,
                    opacity: 0.7
                }});
                const core = new THREE.Mesh(coreGeom, coreMaterial);
                core.castShadow = true;
                group.add(core);

                // Support skirt
                const skirtGeom = new THREE.CylinderGeometry(comp.radius * 1.1, comp.radius * 1.2, 1.5, 32);
                const skirt = new THREE.Mesh(skirtGeom, material);
                skirt.position.y = -comp.height / 2 - 1.2;
                skirt.castShadow = true;
                group.add(skirt);

                // Nozzles
                const nozzleGeom = new THREE.CylinderGeometry(0.3, 0.3, 1.5, 16);
                for (let i = 0; i < 4; i++) {{
                    const nozzle = new THREE.Mesh(nozzleGeom, material);
                    const angle = (i / 4) * Math.PI * 2;
                    nozzle.position.x = Math.cos(angle) * comp.radius;
                    nozzle.position.z = Math.sin(angle) * comp.radius;
                    nozzle.position.y = comp.height * 0.3;
                    nozzle.rotation.z = Math.PI / 2;
                    nozzle.castShadow = true;
                    group.add(nozzle);
                }}

                return group;
            }}

            // Function to create realistic pump
            function createPump(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.4,
                    metalness: 0.7
                }});

                // Pump casing (volute)
                const casingGeom = new THREE.CylinderGeometry(1.2, 1.2, 1.5, 32);
                const casing = new THREE.Mesh(casingGeom, material);
                casing.rotation.z = Math.PI / 2;
                casing.castShadow = true;
                group.add(casing);

                // Motor housing
                const motorGeom = new THREE.CylinderGeometry(0.8, 0.8, 2.5, 24);
                const motor = new THREE.Mesh(motorGeom, material);
                motor.position.x = 1.5;
                motor.rotation.z = Math.PI / 2;
                motor.castShadow = true;
                group.add(motor);

                // Suction nozzle
                const suctionGeom = new THREE.CylinderGeometry(0.4, 0.4, 1.2, 16);
                const suction = new THREE.Mesh(suctionGeom, material);
                suction.position.y = -1.0;
                suction.castShadow = true;
                group.add(suction);

                // Discharge nozzle
                const discharge = new THREE.Mesh(suctionGeom, material);
                discharge.position.x = -1.2;
                discharge.rotation.z = Math.PI / 2;
                discharge.castShadow = true;
                group.add(discharge);

                // Base plate
                const baseGeom = new THREE.BoxGeometry(3.0, 0.3, 2.5);
                const base = new THREE.Mesh(baseGeom, material);
                base.position.y = -1.5;
                base.castShadow = true;
                group.add(base);

                return group;
            }}

            // Function to create realistic heat exchanger
            function createHeatExchanger(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.3,
                    metalness: 0.8
                }});

                // Shell
                const shellGeom = new THREE.CylinderGeometry(comp.radius, comp.radius, comp.height, 32);
                const shell = new THREE.Mesh(shellGeom, material);
                shell.castShadow = true;
                group.add(shell);

                // Tube bundle (visible through transparency)
                const tubesMaterial = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color('#94a3b8'),
                    roughness: 0.2,
                    metalness: 0.9
                }});
                const numTubes = 12;
                const tubeRadius = 0.08;
                const bundleRadius = comp.radius * 0.7;
                for (let i = 0; i < numTubes; i++) {{
                    const angle = (i / numTubes) * Math.PI * 2;
                    const tubeGeom = new THREE.CylinderGeometry(tubeRadius, tubeRadius, comp.height * 0.95, 12);
                    const tube = new THREE.Mesh(tubeGeom, tubesMaterial);
                    tube.position.x = Math.cos(angle) * bundleRadius;
                    tube.position.z = Math.sin(angle) * bundleRadius;
                    tube.castShadow = true;
                    group.add(tube);
                }}

                // Heads
                const headGeom = new THREE.CylinderGeometry(comp.radius * 1.1, comp.radius * 1.1, 0.4, 32);
                const topHead = new THREE.Mesh(headGeom, material);
                topHead.position.y = comp.height / 2 + 0.2;
                topHead.castShadow = true;
                group.add(topHead);

                const bottomHead = new THREE.Mesh(headGeom, material);
                bottomHead.position.y = -comp.height / 2 - 0.2;
                bottomHead.castShadow = true;
                group.add(bottomHead);

                // Inlet/outlet nozzles
                const nozzleGeom = new THREE.CylinderGeometry(0.35, 0.35, 1.2, 16);
                const inlet1 = new THREE.Mesh(nozzleGeom, material);
                inlet1.position.set(comp.radius, comp.height * 0.35, 0);
                inlet1.rotation.z = Math.PI / 2;
                inlet1.castShadow = true;
                group.add(inlet1);

                const outlet1 = new THREE.Mesh(nozzleGeom, material);
                outlet1.position.set(-comp.radius, comp.height * 0.35, 0);
                outlet1.rotation.z = Math.PI / 2;
                outlet1.castShadow = true;
                group.add(outlet1);

                const inlet2 = new THREE.Mesh(nozzleGeom, material);
                inlet2.position.set(comp.radius, -comp.height * 0.35, 0);
                inlet2.rotation.z = Math.PI / 2;
                inlet2.castShadow = true;
                group.add(inlet2);

                const outlet2 = new THREE.Mesh(nozzleGeom, material);
                outlet2.position.set(-comp.radius, -comp.height * 0.35, 0);
                outlet2.rotation.z = Math.PI / 2;
                outlet2.castShadow = true;
                group.add(outlet2);

                return group;
            }}

            // Function to create equipment box with details
            function createEquipmentBox(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.5,
                    metalness: 0.6
                }});

                // Main body
                const bodyGeom = new THREE.BoxGeometry(comp.width, comp.height, comp.depth);
                const body = new THREE.Mesh(bodyGeom, material);
                body.castShadow = true;
                group.add(body);

                // Panel lines
                const panelMaterial = new THREE.LineBasicMaterial({{ color: 0x1e293b, linewidth: 2 }});
                const panelGeom = new THREE.BoxGeometry(comp.width * 0.9, comp.height * 0.9, comp.depth * 0.9);
                const panelEdges = new THREE.EdgesGeometry(panelGeom);
                const panelLines = new THREE.LineSegments(panelEdges, panelMaterial);
                group.add(panelLines);

                // Access door
                const doorGeom = new THREE.BoxGeometry(comp.width * 0.3, comp.height * 0.5, 0.1);
                const doorMaterial = new THREE.MeshStandardMaterial({{
                    color: new THREE.Color('#475569'),
                    roughness: 0.3,
                    metalness: 0.8
                }});
                const door = new THREE.Mesh(doorGeom, doorMaterial);
                door.position.z = comp.depth / 2 + 0.05;
                door.castShadow = true;
                group.add(door);

                return group;
            }}

            // Function to create tank
            function createTank(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.4,
                    metalness: 0.7
                }});

                // Tank body
                const bodyGeom = new THREE.CylinderGeometry(comp.radius, comp.radius, comp.height, 32);
                const body = new THREE.Mesh(bodyGeom, material);
                body.castShadow = true;
                group.add(body);

                // Dished head
                const headGeom = new THREE.SphereGeometry(comp.radius, 32, 16, 0, Math.PI * 2, 0, Math.PI / 2);
                const head = new THREE.Mesh(headGeom, material);
                head.position.y = comp.height / 2;
                head.castShadow = true;
                group.add(head);

                // Legs
                const legGeom = new THREE.CylinderGeometry(0.15, 0.15, 2.0, 12);
                for (let i = 0; i < 4; i++) {{
                    const angle = (i / 4) * Math.PI * 2 + Math.PI / 4;
                    const leg = new THREE.Mesh(legGeom, material);
                    leg.position.x = Math.cos(angle) * comp.radius * 0.8;
                    leg.position.z = Math.sin(angle) * comp.radius * 0.8;
                    leg.position.y = -comp.height / 2 - 1.0;
                    leg.castShadow = true;
                    group.add(leg);
                }}

                // Nozzles
                const nozzleGeom = new THREE.CylinderGeometry(0.25, 0.25, 0.8, 16);
                const topNozzle = new THREE.Mesh(nozzleGeom, material);
                topNozzle.position.y = comp.height / 2 + comp.radius / 2;
                topNozzle.castShadow = true;
                group.add(topNozzle);

                const sideNozzle = new THREE.Mesh(nozzleGeom, material);
                sideNozzle.position.x = comp.radius;
                sideNozzle.position.y = -comp.height * 0.3;
                sideNozzle.rotation.z = Math.PI / 2;
                sideNozzle.castShadow = true;
                group.add(sideNozzle);

                return group;
            }}

            // Helper functions for specialized geometries
            function createSphere(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.3,
                    metalness: 0.8
                }});

                const sphere = new THREE.Mesh(
                    new THREE.SphereGeometry(comp.radius, 32, 32),
                    material
                );
                sphere.castShadow = true;
                sphere.receiveShadow = true;
                group.add(sphere);

                // Add support legs
                const legMaterial = new THREE.MeshStandardMaterial({{ color: 0x444444, metalness: 0.9 }});
                for (let i = 0; i < 4; i++) {{
                    const angle = (i / 4) * Math.PI * 2;
                    const legGeom = new THREE.CylinderGeometry(0.1, 0.1, comp.radius * 1.2, 8);
                    const leg = new THREE.Mesh(legGeom, legMaterial);
                    leg.position.x = Math.cos(angle) * comp.radius * 0.7;
                    leg.position.z = Math.sin(angle) * comp.radius * 0.7;
                    leg.position.y = -comp.radius * 0.6;
                    leg.castShadow = true;
                    group.add(leg);
                }}

                return group;
            }}

            function createValve(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.2,
                    metalness: 0.9
                }});

                // Valve body
                const body = new THREE.Mesh(
                    new THREE.SphereGeometry(comp.radius, 16, 16),
                    material
                );
                body.scale.y = 0.6;
                body.castShadow = true;
                group.add(body);

                // Stem
                const stem = new THREE.Mesh(
                    new THREE.CylinderGeometry(comp.radius * 0.2, comp.radius * 0.2, comp.height, 8),
                    material
                );
                stem.position.y = comp.height / 2;
                stem.castShadow = true;
                group.add(stem);

                // Handwheel
                const wheel = new THREE.Mesh(
                    new THREE.TorusGeometry(comp.radius * 0.8, comp.radius * 0.1, 8, 16),
                    material
                );
                wheel.position.y = comp.height;
                wheel.rotation.x = Math.PI / 2;
                wheel.castShadow = true;
                group.add(wheel);

                return group;
            }}

            function createInstrument(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.4,
                    metalness: 0.6
                }});

                // Instrument box
                const box = new THREE.Mesh(
                    new THREE.BoxGeometry(comp.width, comp.height, comp.depth),
                    material
                );
                box.castShadow = true;
                group.add(box);

                // Display panel (lighter color)
                const panelMaterial = new THREE.MeshStandardMaterial({{
                    color: 0xcccccc,
                    emissive: 0x333333,
                    emissiveIntensity: 0.2
                }});
                const panel = new THREE.Mesh(
                    new THREE.BoxGeometry(comp.width * 0.8, comp.height * 0.6, comp.depth * 0.1),
                    panelMaterial
                );
                panel.position.z = comp.depth / 2;
                panel.castShadow = true;
                group.add(panel);

                return group;
            }}

            function createCabinet(comp, color) {{
                const group = new THREE.Group();
                const material = new THREE.MeshStandardMaterial({{
                    color: color,
                    roughness: 0.5,
                    metalness: 0.7
                }});

                // Cabinet body
                const body = new THREE.Mesh(
                    new THREE.BoxGeometry(comp.width, comp.height, comp.depth),
                    material
                );
                body.castShadow = true;
                body.receiveShadow = true;
                group.add(body);

                // Add panel lines
                const lineMaterial = new THREE.MeshStandardMaterial({{ color: 0x222222 }});
                for (let i = 0; i < 3; i++) {{
                    const line = new THREE.Mesh(
                        new THREE.BoxGeometry(comp.width * 0.05, comp.height * 0.9, comp.depth * 0.02),
                        lineMaterial
                    );
                    line.position.x = (i - 1) * comp.width * 0.3;
                    line.position.z = comp.depth / 2;
                    group.add(line);
                }}

                return group;
            }}

            // Add components with realistic geometries
            components.forEach(comp => {{
                let componentGroup;
                const color = new THREE.Color(comp.color);

                // Use geometryType to determine rendering
                switch(comp.geometryType) {{
                    case 'reactor':
                        componentGroup = createReactorVessel(comp, color);
                        break;
                    case 'pump':
                        componentGroup = createPump(comp, color);
                        break;
                    case 'heatexchanger':
                        componentGroup = createHeatExchanger(comp, color);
                        break;
                    case 'tank':
                        componentGroup = createTank(comp, color);
                        break;
                    case 'sphere':
                        componentGroup = createSphere(comp, color);
                        break;
                    case 'valve':
                    case 'checkvalve':
                    case 'plug':
                        componentGroup = createValve(comp, color);
                        break;
                    case 'instrument':
                        componentGroup = createInstrument(comp, color);
                        break;
                    case 'cabinet':
                        componentGroup = createCabinet(comp, color);
                        break;
                    case 'building':
                    case 'skid':
                    case 'cooler':
                    case 'box':
                        componentGroup = createEquipmentBox(comp, color);
                        break;
                    case 'containment':
                        // Transparent containment building
                        const geometry = new THREE.BoxGeometry(comp.width, comp.height, comp.depth);
                        const material = new THREE.MeshStandardMaterial({{
                            color: color,
                            roughness: 0.4,
                            metalness: 0.6,
                            transparent: true,
                            opacity: 0.15
                        }});
                        componentGroup = new THREE.Group();
                        const mesh = new THREE.Mesh(geometry, material);
                        mesh.castShadow = true;
                        mesh.receiveShadow = true;
                        componentGroup.add(mesh);
                        break;
                    case 'cylinder':
                    case 'rod':
                    case 'pipe':
                        const cylMaterial = new THREE.MeshStandardMaterial({{
                            color: color,
                            roughness: 0.3,
                            metalness: 0.8
                        }});
                        componentGroup = new THREE.Group();
                        const cyl = new THREE.Mesh(
                            new THREE.CylinderGeometry(comp.radius, comp.radius, comp.height, 16),
                            cylMaterial
                        );
                        cyl.castShadow = true;
                        cyl.receiveShadow = true;
                        componentGroup.add(cyl);
                        break;
                    default:
                        // Default: equipment box
                        componentGroup = createEquipmentBox(comp, color);
                }}

                componentGroup.position.set(comp.position[0], comp.position[1], comp.position[2]);
                componentGroup.userData = comp;
                scene.add(componentGroup);
                componentMeshes.push(componentGroup);

                // Group by system for layer filtering
                if (!componentsBySystem[comp.system]) {{
                    componentsBySystem[comp.system] = [];
                    labelsBySystem[comp.system] = [];
                    systemVisibility[comp.system] = true;
                }}
                componentsBySystem[comp.system].push(componentGroup);

                // Add text label
                if (comp.kind !== 'containment') {{
                    const canvas = document.createElement('canvas');
                    const context = canvas.getContext('2d');
                    canvas.width = 512;
                    canvas.height = 256;
                    context.fillStyle = 'rgba(255, 255, 255, 0.95)';
                    context.fillRect(0, 0, canvas.width, canvas.height);
                    context.strokeStyle = '#334155';
                    context.lineWidth = 4;
                    context.strokeRect(0, 0, canvas.width, canvas.height);
                    context.font = 'bold 48px Arial';
                    context.fillStyle = '#0f172a';
                    context.textAlign = 'center';
                    context.fillText(comp.tag, canvas.width / 2, 80);
                    context.font = '32px Arial';
                    context.fillStyle = '#475569';
                    const maxWidth = canvas.width - 40;
                    const words = comp.name.split(' ');
                    let line = '';
                    let y = 140;
                    for (let word of words) {{
                        const testLine = line + word + ' ';
                        const metrics = context.measureText(testLine);
                        if (metrics.width > maxWidth && line !== '') {{
                            context.fillText(line, canvas.width / 2, y);
                            line = word + ' ';
                            y += 40;
                        }} else {{
                            line = testLine;
                        }}
                    }}
                    context.fillText(line, canvas.width / 2, y);

                    const texture = new THREE.CanvasTexture(canvas);
                    const spriteMaterial = new THREE.SpriteMaterial({{ map: texture }});
                    const sprite = new THREE.Sprite(spriteMaterial);
                    sprite.position.set(comp.position[0], comp.position[1] + (comp.height || 4) / 2 + 3, comp.position[2]);
                    sprite.scale.set(6, 3, 1);
                    scene.add(sprite);
                    labelSprites.push(sprite);
                    labelsBySystem[comp.system].push(sprite);
                }}
            }});

            // Initialize layer controls UI
            initLayerControls();

            // Function to create realistic piping with flanges and supports
            function createPipeline(from, to, color, medium) {{
                const group = new THREE.Group();
                const pipeColor = new THREE.Color(color);
                const pipeMaterial = new THREE.MeshStandardMaterial({{
                    color: pipeColor,
                    roughness: 0.3,
                    metalness: 0.8
                }});

                // Determine pipe diameter based on medium - made larger for visibility
                let pipeRadius = 0.4;  // Increased from 0.25
                if (medium && medium.includes('primary')) pipeRadius = 0.6;  // Increased from 0.35
                if (medium && medium.includes('secondary')) pipeRadius = 0.5;  // Increased from 0.30

                // Create intermediate points for more realistic routing
                const fromVec = new THREE.Vector3(from[0], from[1], from[2]);
                const toVec = new THREE.Vector3(to[0], to[1], to[2]);
                const dist = fromVec.distanceTo(toVec);

                // Add intermediate points for elbow routing
                const points = [];
                points.push(fromVec);

                // Add bend points for more realistic routing
                if (Math.abs(fromVec.y - toVec.y) > 2) {{
                    // Vertical section first
                    const mid1 = new THREE.Vector3(fromVec.x, fromVec.y + (toVec.y - fromVec.y) * 0.4, fromVec.z);
                    points.push(mid1);
                    // Then horizontal
                    const mid2 = new THREE.Vector3(toVec.x, fromVec.y + (toVec.y - fromVec.y) * 0.4, toVec.z);
                    points.push(mid2);
                }} else {{
                    // Simple midpoint
                    const mid = new THREE.Vector3(
                        (fromVec.x + toVec.x) / 2,
                        (fromVec.y + toVec.y) / 2,
                        (fromVec.z + toVec.z) / 2
                    );
                    points.push(mid);
                }}

                points.push(toVec);

                // Create pipe sections
                for (let i = 0; i < points.length - 1; i++) {{
                    const start = points[i];
                    const end = points[i + 1];
                    const segmentDist = start.distanceTo(end);

                    if (segmentDist < 0.1) continue; // Skip very short segments

                    // Main pipe section
                    const pipeGeom = new THREE.CylinderGeometry(pipeRadius, pipeRadius, segmentDist, 24);
                    const pipe = new THREE.Mesh(pipeGeom, pipeMaterial);

                    // Position and orient pipe
                    pipe.position.copy(start.clone().lerp(end, 0.5));
                    const direction = new THREE.Vector3().subVectors(end, start).normalize();
                    const quaternion = new THREE.Quaternion();
                    quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction);
                    pipe.setRotationFromQuaternion(quaternion);

                    pipe.castShadow = true;
                    pipe.receiveShadow = true;
                    group.add(pipe);

                    // Add flanges at segment ends
                    const flangeGeom = new THREE.CylinderGeometry(pipeRadius * 1.4, pipeRadius * 1.4, 0.15, 24);
                    const flange1 = new THREE.Mesh(flangeGeom, pipeMaterial);
                    flange1.position.copy(start);
                    flange1.setRotationFromQuaternion(quaternion);
                    flange1.castShadow = true;
                    group.add(flange1);

                    // Add pipe support every few meters
                    if (segmentDist > 3 && i === 0) {{
                        const supportGeom = new THREE.BoxGeometry(pipeRadius * 3, 0.2, pipeRadius * 2);
                        const supportMaterial = new THREE.MeshStandardMaterial({{
                            color: 0x475569,
                            roughness: 0.6,
                            metalness: 0.7
                        }});
                        const support = new THREE.Mesh(supportGeom, supportMaterial);
                        support.position.copy(start.clone().lerp(end, 0.5));
                        support.castShadow = true;
                        group.add(support);
                    }}
                }}

                // Final flange at end
                const endFlangeGeom = new THREE.CylinderGeometry(pipeRadius * 1.4, pipeRadius * 1.4, 0.15, 24);
                const endFlange = new THREE.Mesh(endFlangeGeom, pipeMaterial);
                endFlange.position.copy(toVec);
                endFlange.castShadow = true;
                group.add(endFlange);

                // Add insulation (for hot pipes)
                if (medium && (medium.includes('hot') || medium.includes('primary'))) {{
                    const insulationMaterial = new THREE.MeshStandardMaterial({{
                        color: new THREE.Color('#94a3b8'),
                        roughness: 0.9,
                        metalness: 0.1,
                        transparent: true,
                        opacity: 0.6
                    }});

                    for (let i = 0; i < points.length - 1; i++) {{
                        const start = points[i];
                        const end = points[i + 1];
                        const segmentDist = start.distanceTo(end);
                        if (segmentDist < 0.1) continue;

                        const insulGeom = new THREE.CylinderGeometry(
                            pipeRadius * 1.25, pipeRadius * 1.25, segmentDist, 16
                        );
                        const insulation = new THREE.Mesh(insulGeom, insulationMaterial);
                        insulation.position.copy(start.clone().lerp(end, 0.5));
                        const direction = new THREE.Vector3().subVectors(end, start).normalize();
                        const quaternion = new THREE.Quaternion();
                        quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction);
                        insulation.setRotationFromQuaternion(quaternion);
                        group.add(insulation);
                    }}
                }}

                return group;
            }}

            // Add piping/interfaces with realistic routing
            console.log('Creating pipes from', interfaces.length, 'interfaces...');
            let pipesCreated = 0;
            interfaces.forEach((intf, index) => {{
                try {{
                    const pipelineGroup = createPipeline(intf.from, intf.to, intf.color, intf.medium + ' ' + intf.role);
                    pipelineGroup.userData = intf;
                    pipelineGroup.visible = true;  // Ensure pipes start visible
                    scene.add(pipelineGroup);
                    pipeMeshes.push(pipelineGroup);
                    pipesCreated++;

                    // Group pipes by both source and target systems for layer filtering
                    // A pipe should be visible if EITHER endpoint's system is visible
                    if (!pipesBySystem[intf.sourceSystem]) {{
                        pipesBySystem[intf.sourceSystem] = [];
                    }}
                    if (!pipesBySystem[intf.targetSystem]) {{
                        pipesBySystem[intf.targetSystem] = [];
                    }}
                    pipesBySystem[intf.sourceSystem].push(pipelineGroup);
                    if (intf.sourceSystem !== intf.targetSystem) {{
                        pipesBySystem[intf.targetSystem].push(pipelineGroup);
                    }}
                }} catch (err) {{
                    console.error('Error creating pipe', index, ':', err, 'Interface:', intf);
                }}
            }});
            console.log('Successfully created', pipesCreated, 'pipes out of', interfaces.length, 'interfaces');

            // Mouse events
            window.addEventListener('mousemove', onMouseMove);
            window.addEventListener('resize', onWindowResize);

            // Hide loading screen
            setTimeout(() => {{
                document.getElementById('loading').style.display = 'none';
            }}, 500);

            animate();
        }}

        function onMouseMove(event) {{
            mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
            mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;

            raycaster.setFromCamera(mouse, camera);
            const intersects = raycaster.intersectObjects(componentMeshes, true);

            if (intersects.length > 0) {{
                // Find the parent group with userData
                let object = intersects[0].object;
                while (object && !object.userData.tag) {{
                    object = object.parent;
                }}

                if (object && object.userData && object.userData.tag) {{
                    const comp = object.userData;
                    tooltip.innerHTML = `
                        <div class="tag">${{comp.tag}}</div>
                        <div>${{comp.name}}</div>
                        <div style="font-size: 11px; color: #94a3b8; margin-top: 4px;">${{comp.system.replace(/_/g, ' ')}}</div>
                    `;
                    tooltip.style.display = 'block';
                    tooltip.style.left = event.clientX + 15 + 'px';
                    tooltip.style.top = event.clientY + 15 + 'px';
                }} else {{
                    tooltip.style.display = 'none';
                }}
            }} else {{
                tooltip.style.display = 'none';
            }}
        }}

        function onWindowResize() {{
            camera.aspect = window.innerWidth / window.innerHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        }}

        function animate() {{
            requestAnimationFrame(animate);
            controls.update();
            renderer.render(scene, camera);
        }}

        function setView(view) {{
            const distance = 35;
            switch(view) {{
                case 'iso':
                    camera.position.set(distance, distance * 0.7, distance);
                    break;
                case 'top':
                    camera.position.set(0, distance * 1.5, 0);
                    break;
                case 'front':
                    camera.position.set(0, distance * 0.3, distance * 1.2);
                    break;
                case 'side':
                    camera.position.set(distance * 1.2, distance * 0.3, 0);
                    break;
            }}
            controls.target.set(0, 0, 0);
            controls.update();
        }}

        function togglePipes() {{
            showPipes = !showPipes;
            updatePipeVisibility();
        }}

        function toggleLabels() {{
            showLabels = !showLabels;
            labelSprites.forEach(sprite => {{
                sprite.visible = showLabels;
            }});
        }}

        function initLayerControls() {{
            const layersList = document.getElementById('layers-list');
            const systems = Object.keys(componentsBySystem).sort();

            systems.forEach(systemId => {{
                const comp = components.find(c => c.system === systemId);
                if (!comp) return;

                const layerItem = document.createElement('div');
                layerItem.className = 'layer-item';

                const checkbox = document.createElement('input');
                checkbox.type = 'checkbox';
                checkbox.id = `layer-${{systemId}}`;
                checkbox.checked = true;
                checkbox.onchange = () => toggleSystemLayer(systemId, checkbox.checked);

                const colorBox = document.createElement('div');
                colorBox.className = 'layer-color';
                colorBox.style.backgroundColor = comp.color;

                const label = document.createElement('label');
                label.htmlFor = `layer-${{systemId}}`;
                label.textContent = systemNames[systemId] || systemId.replace(/_/g, ' ');

                layerItem.appendChild(checkbox);
                layerItem.appendChild(colorBox);
                layerItem.appendChild(label);
                layersList.appendChild(layerItem);
            }});
        }}

        function toggleSystemLayer(systemId, visible) {{
            systemVisibility[systemId] = visible;

            // Toggle component meshes
            if (componentsBySystem[systemId]) {{
                componentsBySystem[systemId].forEach(mesh => {{
                    mesh.visible = visible;
                }});
            }}

            // Toggle labels
            if (labelsBySystem[systemId] && showLabels) {{
                labelsBySystem[systemId].forEach(sprite => {{
                    sprite.visible = visible;
                }});
            }}

            // Update pipe visibility
            // A pipe is visible if showPipes is true AND (source system OR target system is visible)
            updatePipeVisibility();
        }}

        function updatePipeVisibility() {{
            if (!showPipes) {{
                pipeMeshes.forEach(pipe => pipe.visible = false);
                return;
            }}

            // Check each pipe and show if either endpoint system is visible
            pipeMeshes.forEach(pipe => {{
                const intf = pipe.userData;
                const sourceVisible = systemVisibility[intf.sourceSystem];
                const targetVisible = systemVisibility[intf.targetSystem];
                pipe.visible = sourceVisible || targetVisible;
            }});
        }}

        function toggleAllLayers(visible) {{
            Object.keys(componentsBySystem).forEach(systemId => {{
                const checkbox = document.getElementById(`layer-${{systemId}}`);
                if (checkbox) {{
                    checkbox.checked = visible;
                    toggleSystemLayer(systemId, visible);
                }}
            }});
        }}

        function highlightPipes() {{
            console.log('Highlighting', pipeMeshes.length, 'pipes for debugging...');
            let pipeCount = 0;
            pipeMeshes.forEach(pipe => {{
                pipe.visible = true;
                pipe.children.forEach(child => {{
                    if (child.material) {{
                        child.material.color.set(0xff0000);  // Bright red
                        child.material.emissive = new THREE.Color(0xff0000);
                        child.material.emissiveIntensity = 0.3;
                    }}
                    if (child.geometry && child.geometry.type === 'CylinderGeometry') {{
                        child.scale.set(3, 1, 3);  // Make pipes 3x thicker
                        pipeCount++;
                    }}
                }});
            }});
            console.log('Highlighted', pipeCount, 'pipe segments');
            alert(`Debug mode: Made ${{pipeMeshes.length}} pipes bright red and 3x thicker. Check if you can see them now.`);
        }}

        init();
    </script>
</body>
</html>
'''

    return html
