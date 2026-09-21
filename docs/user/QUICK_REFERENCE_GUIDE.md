# MSR EM Platform - Quick Reference Guide

## 🚀 Getting Started in 5 Minutes

### 1. Launch the Application
```bash
streamlit run app.py
```

### 2. Complete the Scope Builder (Step 1)
Navigate through the 7-step wizard:
- **Mission** → Set objectives
- **Design** → Configure reactor
- **Model Boundary** → Define scope
- **Metrics** → Select outputs
- **Safety Basis** → Set limits
- **Evidence** → Configure validation
- **Review** → Export scope

### 3. Explore Generated Design (Step 2)
Visit "Plant Designer" page to see:
- Autonomous P&ID and PFD diagrams
- 3D parametric layout
- Generated control loops
- System interfaces

### 4. Run Quick Simulations
Use "Simulation Lab" for fast transient analysis:
- Select scenario
- Set duration (e.g., 1800s)
- Click "Run"

### 5. Advanced Analysis
- **Step 3**: Detailed neutronics with OpenMC export
- **Step 4**: Thermal-hydraulics and mechanics

---

## 📖 Help System Quick Access

### Where to Find Help:

| Location | Access Method | Content |
|----------|--------------|---------|
| **Sidebar Help** | Click expander in sidebar | Comprehensive topics dropdown |
| **Page Help** | Expander at top of each page | Page-specific guidance |
| **Help Boxes** | Blue boxes throughout pages | Context-sensitive tips |
| **Field Tooltips** | Hover over input labels | Parameter descriptions |

### Help Topics Available:
✓ Getting Started
✓ Scope Builder
✓ Plant Designer
✓ Simulation Lab
✓ Neutronics
✓ Thermal-Hydraulics
✓ Understanding Results
✓ Export Formats
✓ Troubleshooting
✓ Best Practices

---

## 🎨 Understanding the Interface

### Color Coding:
- **Blue** → Primary actions, accents
- **Cyan** → Information, help
- **Green** → Success, ready states
- **Orange** → Warnings
- **Red** → Errors, critical items

### UI Elements:
- **KPI Cards** → Key metrics with hover effects
- **Hero Sections** → Page headers with status badges
- **Pills** → Tags showing active features
- **Help Boxes** → Informative callouts (blue background)

---

## ⚙️ Configuration Quick Tips

### Step 1 - Scope Builder

#### Mission:
- **Decision context**: `licensing` for regulatory, `research` for studies
- **Lifecycle phase**: Drives design maturity assumptions
- **Primary objectives**: Activates downstream modules

#### Design:
- **Fuel form**: `flowing_liquid_fuel` enables MSR-specific physics
- **Neutron spectrum**: `thermal` requires moderator, `fast` does not
- **Power class**: Use `custom` to enter specific MWth

#### Model Boundary:
- **Spatial fidelity**: `lumped` (fast), `1d` (balanced), `3d` (detailed)
- **Coupling level**: `loose` (iterative), `tight` (simultaneous)

### Step 3 - Neutronics

#### Engine Selection:
```
surrogate → Fast (seconds), reduced accuracy
openmc_if_available → Upgrades if installed
openmc_required → Full Monte Carlo (slow, accurate)
```

#### Key Parameters:
- **Particles/batch**: 10,000 (exploratory), 50,000 (engineering)
- **Delayed groups**: 6 (standard), 8 (high fidelity)
- **Depletion steps**: 10-20 for burnup studies

### Step 4 - Thermal-Hydraulics

#### Configuration:
- Enable **natural circulation** for passive safety analysis
- Use **phase-change mode** for freeze-plug scenarios
- **Mechanical screening** provides stress estimates only

---

## 📊 Understanding Results

### Key Metrics Explained:

| Metric | Meaning | Typical Value |
|--------|---------|---------------|
| **k-eff** | Criticality | 1.0 = critical |
| **beta-eff** | Delayed neutron fraction | ~300 pcm |
| **Peak temps** | Maximum transient temperature | < acceptance limit |
| **Min flow** | Minimum cooling flow | > 0 for forced, can be 0 for natural |

### Validation Status:
- ✅ **Green** → Valid, ready to proceed
- ⚠️ **Orange** → Warnings, review recommended
- ❌ **Red** → Errors, must fix

---

## 💾 Export Formats

### Available Formats:

| Format | Use Case | Location |
|--------|----------|----------|
| **JSON** | Machine-readable, API integration | Sidebar, Review tab |
| **YAML** | Human-readable config | Sidebar, Review tab |
| **CSV** | Time-series data, Excel | Results tabs |
| **ZIP** | Complete analysis bundle | Download buttons |
| **SVG** | Vector diagrams (scalable) | P&ID, PFD tabs |
| **PNG** | Plot images | Click download on plots |

### High-Quality Plot Export:
1. Hover over any plot
2. Click camera icon
3. Saves as PNG (1800x1200, 2x resolution)

---

## 🔧 Troubleshooting

### Common Issues:

#### "Schema validation failed"
→ Complete all required fields in Step 1

#### "OpenMC not found"
→ Use `surrogate` engine or install OpenMC

#### Results look unexpected
→ Check help box on that page for parameter guidance

#### Plot won't export
→ Hover over plot, use camera icon (not screenshot)

---

## 🎯 Workflow Best Practices

### Recommended Analysis Flow:

```
1. Start Simple
   ├─ Use default values
   ├─ Select exploratory mode
   └─ Run quick simulation

2. Iterate Scope
   ├─ Review initial results
   ├─ Refine Step 1 selections
   └─ Check activation matrix

3. Run Detailed Physics
   ├─ Step 3 (neutronics)
   ├─ Step 4 (thermal-hydraulics)
   └─ Compare results

4. Export & Document
   ├─ Save scope file
   ├─ Download ZIP bundles
   └─ Export plots for reports
```

### Parameter Selection Tips:

✓ **Match fidelity to purpose**: Low for scoping, high for licensing
✓ **Start conservative**: Use conservative analysis posture initially
✓ **Run multiple scenarios**: Bracket uncertainties
✓ **Document assumptions**: Use notes fields
✓ **Save frequently**: Export scope files regularly

---

## 📈 Graph Quality Tips

### Professional Plots:
- All plots use consistent professional styling
- High-resolution export built-in (2x scale)
- Colorblind-friendly palette
- Publication-ready formatting

### Customization:
- Use camera icon for PNG export
- Right-click plots for additional options
- Zoom/pan with mouse interactions
- Double-click to reset view

---

## 🎓 Learning Path

### For New Users:
1. Read "Getting Started" in help sidebar
2. Complete one full workflow with defaults
3. Review "Understanding Results"
4. Explore "Best Practices"

### For Advanced Users:
1. Review "Best Practices" for optimization tips
2. Explore advanced configuration options
3. Use engineering mode for production runs
4. Integrate exports with external tools

---

## 🆘 Getting Additional Help

### Built-In Resources:
1. **Sidebar Help**: Comprehensive topic-based help
2. **Page Help**: Click expander at top of each page
3. **Help Boxes**: Look for blue info boxes
4. **Field Tooltips**: Hover over any input label

### Help Topics to Start With:
- **First time**: "Getting Started"
- **Configuration questions**: Specific page help
- **Result interpretation**: "Understanding Results"
- **Problems**: "Troubleshooting"
- **Optimization**: "Best Practices"

---

## 📱 Interface Shortcuts

### Navigation:
- **Sidebar radio** → Switch wizard steps (Step 1)
- **Page menu** → Jump to different pages
- **Tabs** → Organize results within pages

### Actions:
- **Primary buttons** (blue) → Main actions (Run, Export)
- **Secondary buttons** → Support actions (Clear, Reset)
- **Download buttons** → Export artifacts

### Information:
- **Expanders** → Detailed information (click to expand)
- **Captions** → Brief explanations (gray text)
- **Help boxes** → Important context (blue background)

---

## 🎉 Quick Wins

### Get Results Fast:
1. Use **profile presets** for acceptance criteria (Step 1)
2. Select **surrogate engine** for fast neutronics (Step 3)
3. Use **exploratory mode** for quick initial runs
4. Start with **recommended transients** from variant profile

### Professional Output:
1. Use **high-res plot export** (camera icon)
2. Download **ZIP bundles** for complete packages
3. Export **YAML** for readable documentation
4. Save **CSV** for custom post-processing

---

## 📝 Checklist for Complete Analysis

### Pre-Analysis:
- [ ] Scope validated (green status)
- [ ] Metrics selected and configured
- [ ] Acceptance criteria set
- [ ] Design synthesis reviewed

### Analysis:
- [ ] Quick simulation run (Simulation Lab)
- [ ] Neutronics complete (Step 3)
- [ ] Thermal-hydraulics complete (Step 4)
- [ ] Results reviewed for all scenarios

### Post-Analysis:
- [ ] Scope file exported
- [ ] Analysis bundles downloaded
- [ ] Plots exported (high-res PNG)
- [ ] CSV data saved
- [ ] Assumptions documented

---

## 🌟 Pro Tips

1. **Use help proactively**: Don't wait until stuck
2. **Save scope files**: Easy to reload and iterate
3. **Read help boxes**: They highlight common mistakes
4. **Start with defaults**: Override only what's needed
5. **Export early, export often**: Don't lose work
6. **Use descriptive names**: for exported files
7. **Check activation matrix**: Verify features enabled
8. **Review warnings**: They prevent issues downstream

---

**Remember**: Help is always available! Use the sidebar help dropdown or page-specific help expanders anytime you need guidance.

**Happy Analyzing! ⚛️**
