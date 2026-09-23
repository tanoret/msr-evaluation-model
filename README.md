# MSR Evaluation Model Platform

> **⚠️ DEMONSTRATION AND EDUCATIONAL PURPOSES ONLY**
>
> This platform is provided for **demonstration, educational, and research purposes only**.
> It is **NOT qualified for licensing, safety analysis, or production nuclear design work**.
> All results should be independently verified using qualified codes and methods before
> use in any engineering or regulatory context.

A Streamlit application and typed Python backend for molten-salt reactor digital engineering.

The project now includes:
- **Program dashboard** — variant-aware executive overview with activation status
- **Step 1** — scope and decision-framework definition
- **Step 2** — autonomous plant baseline synthesis, conceptual PFD/P&ID generation, controls/protection logic, and reduced-order plant transients
- **Step 3** — flowing-fuel neutronics and kinetics, depletion, precursor transport, off-gas and precipitation chemistry, and OpenMC starter-deck generation
- **Step 4** — lumped-parameter thermal-hydraulics, conjugate heat transfer, natural circulation, phase change, drain transients, and thermal-mechanical screening

## What the platform does

### Step 1 — Scope builder
- Typed `scope_v1` schema using Pydantic
- Catalog-driven selections for MSR architecture, model boundary, safety basis, figures of merit, evidence basis, and outputs
- Cross-field validation rules for MSR-specific consistency checks
- JSON and YAML import/export

### Step 2 — Autonomous plant designer
- Generates a **controlled baseline** from the active Step 1 scope
- Synthesizes:
  - systems and subsystems
  - major components
  - interfaces
  - critical instrumentation
  - control loops and protective trips
  - operating modes, startup sequence, and shutdown sequence
- Produces conceptual **SVG PFD** and **SVG P&ID** artifacts
- Adds an interactive **parametric CAD workspace** with solid geometry, sections, nozzle inspection, layout controls, and STEP/STL downloads driven by the Step 1 scope. See [CAD workspace](docs/CAD_WORKSPACE.md).
- Adds interface, instrumentation, materials, and control-network visual analytics
- Exports a full design bundle with JSON, YAML, Markdown, CSV, and SVG outputs

### Step 2 — Simulation lab
- Runs reduced-order dynamic scenarios using the generated control and protection basis
- Scenarios include:
  - load-follow step
  - primary pump coastdown
  - loss of heat sink
  - reactivity insertion
  - manual trip
  - drain-down demonstration
  - off-gas failure
- Exports simulation results and event logs as CSV
- Adds interactive response dashboards with event overlays and operator-state traces

### Step 2 — Optional AI copilot
- Local deterministic engineering review works without external services
- Optional provider-backed review can use:
  - OpenAI API key
  - Anthropic API key
- Intended for critique and review assistance, not as the source of truth for the generated baseline

### Step 3 — Neutronics & kinetics with flowing fuel
- Builds a **Step 3 analysis basis** directly from the active Step 1 scope and Step 2 plant package
- Runs a reduced-order neutronics stack with:
  - temperature, moderator, structure, density, and void feedbacks
  - circulating delayed-neutron precursor advection by region
  - branch-state flux reconstruction and state-point estimates
  - depletion with online processing proxies
  - off-gas stripping and holdup response
  - precipitation and pseudo-Gibbs equilibrium chemistry models
  - transient kinetics for the Step 1 event library filtered to the active scope
- Produces interactive Plotly dashboards and descriptive plots for:
  - radial and axial flux maps
  - depletion histories and k-eff trends
  - power, temperatures, and reactivity components
  - precursor inventories by region and group
  - chemistry, off-gas, poison, redox, and trip progression
- Exports:
  - Step 3 metadata in JSON and YAML
  - transient, depletion, precursor, and chemistry CSV tables
  - flux arrays as CSV and NPY
  - an OpenMC starter deck and manifest


### Step 4 - Thermal-hydraulics and heat transfer
- Builds a **Step 4 thermal-hydraulic basis** from the Step 1 scope and Step 2 plant package, with optional coupling to the Step 3 state point
- Runs a reduced-order salt and structure network with:
  - forced-to-natural circulation transition logic
  - low-Prandtl regime indicators and heat-transfer scaling
  - conjugate heat transfer to graphite, vessel, and heat-exchanger metal
  - balance-of-plant heat rejection to the ultimate heat sink
  - freeze-plug melting, line plugging, restart heatup, and drain-tank cooldown
  - thermal-mechanical screening for vessel, heat exchanger, and graphite
- Produces interactive Plotly dashboards and descriptive plots for:
  - loop temperatures and hot/cold legs
  - flow, pressure-drop, buoyancy-head, and regime trajectories
  - phase change and drain progression
  - stress and usage-ratio trends
  - energy balances and closure residuals
- Exports:
  - Step 4 metadata in JSON and YAML
  - thermal, regime, mechanics, and energy CSV tables

## Project structure

```text
msr_em_platform_v5/
├── app.py
├── pages/
│   ├── 1_Program_Dashboard.py
│   ├── 2_Plant_Designer.py
│   ├── 3_Simulation_Lab.py
│   ├── 4_AI_Copilot.py
│   ├── 5_Neutronics_Kinetics.py
│   └── 6_Thermal_Hydraulics.py
├── requirements.txt
├── README.md
├── demo_scope.yaml
├── src/
│   ├── msr_scope_v1/
│   │   ├── __init__.py
│   │   ├── catalogs.py
│   │   ├── defaults.py
│   │   ├── models.py
│   │   ├── rules.py
│   │   └── serialization.py
│   └── msr_em/
│       ├── __init__.py
│       ├── ai.py
│       ├── cad_viz.py
│       ├── diagram_svg.py
│       ├── exports.py
│       ├── models.py
│       ├── page_helpers.py
│       ├── simulation.py
│       ├── step3_engine.py
│       ├── step3_exports.py
│       ├── step3_models.py
│       ├── step3_openmc.py
│       ├── step3_plotly.py
│       ├── step3_plotting.py
│       ├── step4_engine.py
│       ├── step4_exports.py
│       ├── step4_models.py
│       ├── step4_plotly.py
│       ├── step4_plotting.py
│       ├── ui_theme.py
│       ├── variant_profile.py
│       └── synthesis.py
└── tests/
    ├── test_scope_models.py
    ├── test_design_synthesis.py
    ├── test_simulation_and_exports.py
    ├── test_step3_analysis.py
    ├── test_step4_analysis.py
    └── test_variant_and_plotly.py
```

## Install

### Standard Installation (Surrogate Neutronics)

```bash
pip install -r requirements.txt
```

This installs all core dependencies. Step 3 will use a **surrogate neutronics model** since OpenMC is not available via pip.

### Full Installation with OpenMC (Local Development)

For real Monte Carlo neutronics simulations, install OpenMC via conda:

```bash
# Create conda environment with OpenMC
conda create -n msr-platform python=3.11
conda activate msr-platform
conda install -c conda-forge openmc

# Install other dependencies
pip install -r requirements.txt
```

**Important:** OpenMC is NOT available on PyPI. It must be installed via conda or built from source.

The application automatically detects OpenMC availability and switches between modes.

## Run locally

```bash
streamlit run app.py
```

Then use the multipage navigation to move from Step 1 to the Step 2 and Step 3 pages.

## Optional provider keys

You can provide keys with environment variables or Streamlit secrets.

Example environment variables:

```bash
export OPENAI_API_KEY="..."
export ANTHROPIC_API_KEY="..."
```

Example secrets file:

```toml
OPENAI_API_KEY = "..."
ANTHROPIC_API_KEY = "..."
```

## Run tests

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

## Design intent and limitations

- The generated PFDs and P&IDs are **conceptual digital-engineering artifacts**, not final construction drawings.
- The Step 2 plant simulation and the Step 3 kinetics stack are **reduced-order engineering models** intended for exploration, architecture studies, control logic evaluation, and structured trade studies.
- The Step 3 page supports **two neutronics modes**:
  - **OpenMC mode** (when `openmc` is installed): Full Monte Carlo particle transport with real statistical uncertainties
  - **Surrogate mode** (fallback): Deterministic branch-library model for scoping studies
  - The app automatically detects which mode is available and displays appropriate warnings
  - OpenMC starter decks are always generated for offline analysis, regardless of mode
- The Step 4 page uses a **reduced-order lumped-parameter network** rather than CFD or qualified structural finite elements; its thermal and mechanical results are intended for architecture studies, control logic shaping, and scenario screening.
- Placeholder and generated-estimate setpoints are explicitly labeled in the plant package so they can be matured under configuration control.
- The platform is intended to accelerate structured design work from Step 1 selections, not to replace detailed code-qualified nuclear analysis workflows.

## Deployment Options

This application supports multiple deployment strategies:

### Streamlit Cloud (Recommended for demos)
- Deploy using `requirements.txt` (OpenMC stays commented out)
- Automatically uses surrogate neutronics model
- Free hosting, zero configuration
- Users see clear warnings about surrogate mode
- Best for: Demonstrations, education, quick evaluations

### Docker with OpenMC (Recommended for production)
- Use the included `Dockerfile` with conda-installed OpenMC
- Deploy to any container platform (Cloud Run, AWS ECS, Azure, etc.)
- Full Monte Carlo capabilities
- Best for: Research, production analysis, high-fidelity simulations

### Local Development
- Use conda to install OpenMC locally
- Run with `streamlit run app.py`
- Full feature access
- Best for: Development, testing, custom analysis

**See [DEPLOYMENT.md](DEPLOYMENT.md) for comprehensive deployment instructions.**
