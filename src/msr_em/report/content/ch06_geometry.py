"""Chapter 6. Reproducible CAD technology, construction methods, and detail levels."""

from __future__ import annotations

from msr_em.cad.review import clearance_records
from msr_em.report.content import tables
from msr_em.report.content.model_results import cad_case
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell

DETAILS = ("minimal", "standard", "detailed", "comprehensive")


def chapter() -> Chapter:
    out = Chapter("PLANT TOPOLOGY GEOMETRY AND CAD GENERATION")
    out.add(
        Paragraph(
            "The CAD model is generated from the same tagged component and interface records used by the plant designer. "
            "The process has four stages: size equipment, build local solids, place assemblies, and route physical connections. "
            "The resulting coordinates feed the interactive view, the plan, and the neutral geometry exports. "
            "This chapter describes the implementation and compares all four inventory detail levels."
        ),
        Heading(2, "Software and data pipeline"),
        Paragraph(
            "ScopeV1 and PlantDesignPackage are Pydantic data models. The scope selects the fuel form, salt, power, plant architecture, "
            "and active systems. The synthesis module creates ComponentSpec and InterfaceSpec records. Each component has a persistent "
            "tag. Each interface identifies its source, target, and medium. Additional systems activated at higher detail levels are "
            "registered before diagrams and exports are built. The system network also accepts older packages with incomplete declarations."
        ),
        Table(
            caption="Technology used by the CAD generation pipeline.",
            header=[Cell("Layer"), Cell("Technology"), Cell("Role")],
            rows=[
                [Cell("Input records"), Cell("Python and Pydantic"), Cell("Validated scope, equipment, interfaces, and persistent tags")],
                [Cell("Process graph"), Cell("NetworkX topology helpers"), Cell("Connectivity, loop order, and endpoint checks")],
                [
                    Cell("Geometry"),
                    Cell("NumPy triangle arrays"),
                    Cell("Vertices, face winding, transformations, bounds, signed volume, and closed surfaces"),
                ],
                [Cell("Plan geometry"), Cell("SciPy ConvexHull"), Cell("Equipment footprints from the placed surface vertices")],
                [
                    Cell("Application view"),
                    Cell("Plotly Mesh3d in Streamlit"),
                    Cell("Interactive rendering of explicit triangle indices, filters, ports, and sections"),
                ],
                [
                    Cell("Report figures"),
                    Cell("Matplotlib"),
                    Cell("Deterministic orthographic views of the same meshes, exported at 300 dpi and as SVG"),
                ],
                [
                    Cell("Neutral files"),
                    Cell("Repository STEP and STL writers"),
                    Cell("Named faceted solids, reference validation, binary surfaces, and dimension tables"),
                ],
            ],
            label="ch06_technology",
            column_widths=[1800, 2400, 5160],
        ),
        Paragraph(
            "Plotly receives explicit vertices and triangular face indices. It does not reconstruct a surface from an unordered point cloud. "
            "The renderer therefore displays the same connectivity that the exporters receive. The camera, opacity, system filters, "
            "and section plane change the view while the source geometry remains available for export. [@PlotlyMesh26]"
        ),
        Figure(
            caption="CAD generation pipeline. A single placed assembly supplies the application view, report figures, and neutral files.",
            label="ch06_cad_pipeline",
            placeholder="CAD generation pipeline from validated records to verified exports",
        ),
        Heading(2, "Topology and physical connections"),
        Paragraph(
            "The topology checker verifies component tags and interface endpoints. It identifies the primary salt loop and its flow order. "
            "A physical pipe is created for a fluid connection between independent equipment. Mechanical, signal, electrical, radiation, "
            "and internal assembly links retain their interface records. They are listed separately from external pipes."
        ),
        tables.topology_graph_attributes(label="ch06_topology"),
        tables.primary_loop_membership(label="ch06_primary_loop"),
        Figure(
            caption="Primary salt flow order in the reference plant. Tags connect the graph to the CAD and analysis records.",
            label="ch06_topology_figure",
            placeholder="Primary flow graph generated from the reference package",
        ),
        Heading(2, "Equipment sizing"),
        Paragraph(
            "The parametric sizing procedure derives nozzle flow area from mass flow, fluid density, and a specified bulk velocity. "
            "Known salts use the property registry at the component temperature. The registry applies its stated validity bounds. "
            "Unrecognized fluids use a declared fallback density. Dimensions retain a text record of their inputs and assumptions."
        ),
        Equation(
            r"A_f = \frac{\dot m}{\rho v},\qquad D = \sqrt{\frac{4A_f}{\pi}}",
            label="ch06_bore",
            where=[
                (r"\dot m", "nominal mass flow in kg/s"),
                (r"\rho", "fluid density in kg/m3"),
                ("v", "specified bulk velocity in m/s"),
                ("D", "nozzle bore in m"),
            ],
        ),
        Paragraph(
            "Vessel volume follows the flow and the selected residence time. The diameter follows from a cylindrical barrel and two "
            "semiellipsoidal heads. Aspect ratio and head-depth ratio are configurable assumptions. This construction makes a change "
            "in flow propagate to the vessel envelope, its nozzle positions, and the space needed in the layout."
        ),
        Equation(
            r"V = \frac{\dot m\tau}{\rho},\qquad D_v = \left[\frac{V}{\pi(a/4+b/3)}\right]^{1/3}",
            label="ch06_vessel_size",
            where=[
                ("V", "specified internal volume in m3"),
                (r"\tau", "residence time in s"),
                ("a", "barrel length divided by vessel diameter"),
                ("b", "head depth divided by vessel diameter"),
            ],
        ),
        Equation(
            r"t = \max\left(t_{\min},\frac{P_R}{S E-0.6P}+c\right)",
            label="ch06_wall",
            where=[
                ("t", "shell thickness in m"),
                ("P", "design gauge pressure in Pa"),
                ("R", "internal radius in m"),
                ("S", "assumed allowable stress in Pa"),
                ("E", "joint efficiency"),
                ("c", "corrosion allowance in m"),
            ],
        ),
        Paragraph(
            "The pressure expression supplies a geometric shell thickness. The allowable stress, joint efficiency, corrosion allowance, "
            "and fabrication minimum are recorded inputs. A nonpositive denominator stops geometry construction. The model does not "
            "infer material qualification from the appearance of the shell."
        ),
        tables.sizing_assumptions(label="ch06_assumptions"),
        Heading(2, "Solid construction and assembly hierarchy"),
        tables.cad_primitives(label="ch06_primitives"),
        Paragraph(
            "Revolved primitives produce circular rings of vertices and connect adjacent rings with triangles. End faces close each "
            "solid. Inner surfaces use reversed winding to represent cavities. Vessel heads and barrels are assembled as separate "
            "named surfaces. Pumps combine volute, transition, and motor envelopes. Heat exchangers include a shell and bundle envelope. "
            "Process skids include a base, vessel envelopes, supports, and a local panel. Valve and instrument shapes include bodies and nozzle stubs."
        ),
        Paragraph(
            "Reactor internals, moderator, reflector, shields, vessel head, control rods, and drives are attached to a host vessel. "
            "Their proportions follow the host geometry and carry an assumed-layout basis. The parent tag is stored in the assembly "
            "hierarchy. Internals can be displayed or isolated in the application. They do not occupy separate equipment bays."
        ),
        Figure(
            caption="Axial section of the reactor vessel. Contours come from triangle-plane intersections. The annotations give the bore, height, wall thickness, and port positions.",
            label="ch06_component_section",
            placeholder="Axial section through the reference reactor vessel mesh",
        ),
        Heading(2, "Plant areas and elevations"),
        Paragraph(
            "The default arrangement groups equipment into process and service areas. The process row follows reactor, primary heat "
            "transport, intermediate heat transport, power conversion, and heat rejection. The service row contains drain equipment, "
            "fuel and salt services, off-gas treatment, electrical equipment, and auxiliaries. Equipment footprints and the selected "
            "clearance determine each bay size. The service corridor separates the rows."
        ),
        Paragraph(
            "Drain equipment is placed on a lower floor. Reactor and primary equipment stay at grade. Containment is sized around "
            "the reactor, primary, and drain areas. Building cutaways contain foundations, rear walls, columns, and beams. These "
            "solids provide spatial context and are included in the export. Area bounds and floor elevations are written to a separate table."
        ),
        Figure(
            caption="Standard plant arrangement. This plan uses the placed equipment footprints and pipe paths. The drain cell floor is below the reactor floor.",
            label="ch06_plan",
            placeholder="Plan view of the standard CAD assembly",
        ),
        Heading(2, "Pipe routing and geometric checks"),
        Paragraph(
            "The nozzle allocator selects an outlet and an inlet for each physical interface. An external drain connection uses the "
            "source drain port when available. The first and last route points match the selected nozzle coordinates. Straight stubs "
            "follow the outward port directions. Candidate routes use orthogonal segments, corridor detours, and elevated pipe tiers."
        ),
        Paragraph(
            "Every candidate is checked against independent equipment envelopes. Each envelope is expanded by half the pipe bore "
            "and a 0.08 m allowance. Segment-box intersection rejects a blocked route. The shortest accepted route is selected. "
            "Corners are replaced by sampled quadratic bends and checked again. A gravity drain path must descend monotonically. "
            "An unavailable route remains an explicit result with a reason."
        ),
        Paragraph(
            "Equipment clearance is the shortest distance between axis-aligned envelopes. The check excludes nested parts and "
            "containment. Full solid intersections, pipe-to-pipe clearance, and building penetrations require separate geometric "
            "checks. The reported results below identify the checks that were actually performed."
        ),
        Heading(2, "Inventory complexity and generated results"),
        Paragraph(
            "Inventory detail and mesh resolution are separate inputs. Inventory detail activates more equipment and systems. "
            "Circumferential resolution changes the number of surface facets while preserving nominal dimensions. All four "
            "views below use 24 circumferential segments and the same default scope. Their extents change because each inventory "
            "requires a different arrangement."
        ),
        _comparison_table(),
    )
    descriptions = {
        "minimal": "major equipment and principal process connections",
        "standard": "reactor subassemblies and the main plant support equipment",
        "detailed": "additional valves, instruments, and support equipment",
        "comprehensive": "the expanded equipment inventory and its larger service areas",
    }
    for detail in DETAILS:
        case = cad_case(detail)
        out.add(
            Heading(3, detail.capitalize() + " model"),
            Paragraph(
                f"The {detail} model contains {len(case.components)} tagged components, {len(case.areas)} areas, "
                f"and {len(case.pipe_runs)} routed physical connections. It represents {descriptions[detail]}. "
                "The view hides containment and most nested reactor parts to expose the equipment arrangement."
            ),
            Figure(
                caption=f"{detail.capitalize()} CAD model generated from the default scope. Equipment, pipes, and building cutaways are drawn from the export meshes. Axes are in metres.",
                label=f"ch06_cad_{detail}",
                placeholder=f"Generated {detail} CAD assembly with building cutaways",
            ),
        )
    out.add(
        Heading(2, "Mesh refinement and export"),
        Paragraph(
            "Surface resolution is controlled by the segment count. For a circular cross section, the polygon area approaches "
            "the exact area as the count increases. Cylinder volume provides an analytical refinement check. Face winding, closed "
            "edges, bounds, and signed volume are checked independently of image rendering."
        ),
        Equation(
            r"\frac{V_N}{V}=\frac{N\sin(2\pi/N)}{2\pi}",
            label="ch06_mesh_error",
            where=[("N", "circumferential segment count"), (r"V_N", "volume of the polygonal cylinder"), ("V", "exact cylinder volume")],
        ),
        tables.tessellation_scaling(label="ch06_tessellation"),
        Paragraph(
            "The STEP writer creates named faceted solids and assembly product relationships in an ISO 10303-21 exchange file. "
            "Entity references are validated before download. STL contains the triangulated surfaces in metres. The CAD archive "
            "adds dimensions and their basis, nozzle coordinates, route lengths, equipment clearances, parent relationships, "
            "area boundaries, layout settings, and a generation manifest. Display filters and section planes do not alter these files."
        ),
        Heading(2, "Reproduction in the application"),
        Paragraph(
            "Open Plant Designer and select a detail level. Layout shows the dimensioned plan. CAD shows the same assembly in an "
            "interactive orthographic view. Geometry and layout controls set mesh resolution, equipment clearance, and corridor "
            "width. System filters, component isolation, reactor internals, nozzles, and section controls support inspection. "
            "Prepare CAD downloads validates and packages the complete assembly."
        ),
    )
    return out


def _comparison_table() -> Table:
    rows = []
    for detail in DETAILS:
        case = cad_case(detail)
        functional = sum("functional or internal" in item.reason for item in case.unrouted_interfaces)
        failed = len(case.unrouted_interfaces) - functional
        clearance = min((float(r["Envelope gap (m)"]) for r in clearance_records(case)), default=0.0)
        rows.append(
            [
                Cell(detail.capitalize()),
                Cell(str(len(case.components))),
                Cell(str(len(case.pipe_runs))),
                Cell(str(functional)),
                Cell(str(failed)),
                Cell(f"{clearance:.2f}"),
                Cell(f"{len(case.total_mesh().faces):,}"),
            ]
        )
    return Table(
        caption="CAD inventory and route results generated at report build time. Functional links include internal and non-pipe interfaces. Clearance is in metres.",
        header=[
            Cell("Detail"),
            Cell("Components"),
            Cell("Pipes"),
            Cell("Functional links"),
            Cell("Failed routes"),
            Cell("Minimum gap"),
            Cell("Triangles"),
        ],
        rows=rows,
        label="ch06_complexity",
        column_widths=[1600, 1200, 800, 1400, 1300, 1300, 1760],
    )
