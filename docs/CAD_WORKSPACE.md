# CAD workspace

Open **Plant Designer**, select the component detail level, and choose **CAD**.
The viewer displays the `PlantAssembly` meshes used by the STEP and STL exporters.
Geometry is sized from component records and the documented sizing assumptions.

Standard-model previews: [3D arrangement](figures/plant-arrangement-3d.png) and
[dimensioned plan](figures/plant-arrangement-plan.png). These figures use the same assembly as the app.

## Inspect the assembly

- Leave **Filter systems** empty to display all systems. Select systems to narrow the view.
- Choose a tag under **Inspect component** to isolate one component.
- Choose **Isometric**, **Plan**, **Front**, or **Side** for an orthographic view.
- Enable **Show nozzles** to display port locations and their outward directions.
- Enable **Horizontal section** and set its elevation to expose internal surfaces.
- Open **Dimensions**, **Nozzles**, or **Pipe routes** to inspect the numerical records.

Dimensions and nozzle coordinates are in metres unless the dimension name states another unit.
The dimension table includes the source or assumption behind every value.
Display sections are open surfaces. They do not change the source solid or its export.

## Plant arrangement

**Layout** and **CAD** use the same equipment placement and pipe coordinates.
The process row contains the reactor cell, primary heat transport, intermediate heat transport,
power conversion, and heat rejection. Adjacent areas contain salt services, off-gas treatment,
electrical equipment, and auxiliaries. The drain cell sits below the reactor.

Reactor internals, shields, and rod assemblies share the vessel location. Enable **Show reactor
internals**, select a component, or use a section to inspect them. **Building cutaway** shows
foundations, partial walls, columns, and beams. Equipment skids show vessel, frame, and local
panel envelopes. These arrangement proportions are recorded as assumptions in the dimension table.

## Adjust geometry

Expand **Geometry and layout**. The segment count controls circumferential mesh resolution.
**Equipment envelope clearance** sets the gap used to pack independent equipment into each bay.
**Service corridor width** separates the process and service rows. Bays grow with the selected
inventory. Containment surrounds the reactor, primary equipment, and drain cell.

Physical pipe runs join nozzle coordinates using orthogonal routes with sampled bends. Candidate
routes are checked against other independent equipment envelopes with a bore-radius allowance and
an additional 0.08 m margin. Gravity drain runs descend monotonically. Functional and internal
connections retain their interface records without an external pipe. Unavailable physical routes
are listed with their reason. Bend shapes and elevations are arrangement assumptions.

The **Envelope clearances** table shows the nearest equipment pairs first. Nested reactor parts
and containment are excluded. Pipe-to-pipe interference, building penetrations, maintenance access,
and solid intersection checks remain separate from these equipment envelope checks.

## Export geometry

Open **CAD downloads** and select **Prepare CAD downloads**. The app validates STEP entity references
before enabling downloads. Export preparation is cached until the design or geometry controls change.

- **STEP assembly** contains named faceted solids and assembly relationships.
- **STL assembly** contains the complete triangle surface. Its coordinates are in metres.
- **CAD package with dimensions** contains both geometry files, dimension and nozzle tables, pipe
  route lengths, equipment clearances, reactor parent relationships, plant area bounds and floor
  elevations, the design package, layout settings, and an export manifest.

The downloads contain the full assembly, including the building cutaway solids. System filters, component isolation, opacity, and section
controls affect only the viewer. The exported STEP model uses planar facets.

## Rebuild the report

```bash
PYTHONPATH=src python -m msr_em.cli report -o report/out/MSR_EM_Technical_Report_Final.docx
```

Report figures are generated from code and model data. The build writes 300 dpi PNG files and SVG
files under `report/out/figures`. Diagram routes are checked against block interiors. The DOCX keeps
each figure's aspect ratio and stores equations as editable Office Math.
