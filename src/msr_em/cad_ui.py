"""Plant Designer CAD workspace backed by the exportable parametric assembly."""

from __future__ import annotations

from dataclasses import asdict
from typing import cast

import streamlit as st

from msr_em.cad import LayoutOptions, PlantAssembly
from msr_em.cad.review import cad_export_files, cad_export_zip, clearance_records, dimension_records, port_records, route_records
from msr_em.cad.viewer import View, make_assembly_figure, make_plan_figure
from msr_em.models import PlantDesignPackage


def _package_json(package: PlantDesignPackage) -> str:
    # Synthesis stamps every page rerun. Geometry depends on the design fields,
    # so that timestamp must not invalidate the mesh and export caches.
    return package.model_dump_json(exclude={"generated_at_utc"})


@st.cache_data(show_spinner="Building CAD assembly", max_entries=8)
def _assembly(package_json: str, segments: int, clearance: float, pitch: float) -> PlantAssembly:
    return PlantAssembly.from_package(
        PlantDesignPackage.model_validate_json(package_json),
        segments=segments,
        layout=LayoutOptions(mode="plant", loop_clearance_m=clearance, ring_pitch_m=pitch),
    )


@st.cache_data(show_spinner="Preparing CAD exports", max_entries=2)
def _exports(package_json: str, segments: int, clearance: float, pitch: float) -> dict[str, bytes]:
    import json

    files = cad_export_files(_assembly(package_json, segments, clearance, pitch))
    files["design_package.json"] = PlantDesignPackage.model_validate_json(package_json).model_dump_json(indent=2).encode()
    files["layout.json"] = json.dumps(
        {
            "segments": segments,
            **asdict(
                LayoutOptions(
                    loop_clearance_m=clearance,
                    ring_pitch_m=pitch,
                )
            ),
        },
        indent=2,
        sort_keys=True,
    ).encode()
    return files


def render_cad_layout(package: PlantDesignPackage) -> None:
    assembly = _assembly(
        _package_json(package),
        st.session_state.get("cad_segments", 24),
        st.session_state.get("cad_clearance", 2.0),
        st.session_state.get("cad_pitch", 6.0),
    )
    st.plotly_chart(make_plan_figure(assembly), use_container_width=True, key="cad_floor_plan")
    st.caption(
        "Plan and CAD use the same equipment coordinates. Drain tanks occupy a lower cell. Dimensions and clearances can be adjusted in CAD."
    )


def render_cad_workspace(package: PlantDesignPackage) -> None:
    st.subheader("Plant arrangement and equipment CAD")
    st.caption("Reactor assembly, heat-transfer bays, lower drain cell, and service areas. All coordinates are in metres.")
    with st.expander("Geometry and layout", expanded=False):
        a, b, c = st.columns(3)
        segments = a.select_slider("Circumferential segments", options=[16, 24, 32, 48, 64], value=24, key="cad_segments")
        clearance = b.number_input(
            "Equipment envelope clearance (m)", min_value=0.5, max_value=20.0, value=2.0, step=0.5, key="cad_clearance"
        )
        pitch = c.number_input("Service corridor width (m)", min_value=4.0, max_value=40.0, value=6.0, step=1.0, key="cad_pitch")
    package_json = _package_json(package)
    assembly = _assembly(package_json, segments, clearance, pitch)
    equipment = [c for c in assembly.components if c.geometry.kind != "containment"]
    stats = st.columns(4)
    stats[0].metric("Equipment", len(equipment))
    stats[1].metric("Routed connections", len(assembly.pipe_runs))
    stats[2].metric("Nozzles", sum(len(c.geometry.ports) for c in equipment))
    stats[3].metric("Triangles", f"{len(assembly.total_mesh().faces):,}")

    controls, viewport = st.columns([1, 3.6])
    with controls:
        all_systems = sorted(assembly.by_system())
        if "cad_systems" in st.session_state:
            st.session_state["cad_systems"] = [s for s in st.session_state["cad_systems"] if s in all_systems]
        filtered_systems = st.multiselect(
            "Filter systems", all_systems, default=[], key="cad_systems", help="Leave empty to display all systems."
        )
        systems = filtered_systems or all_systems
        tags = [c.tag for c in assembly.components if c.system_id in systems]
        if st.session_state.get("cad_component", "Whole assembly") not in ["Whole assembly", *tags]:
            st.session_state["cad_component"] = "Whole assembly"
        selected = st.selectbox("Inspect component", ["Whole assembly", *tags], key="cad_component")
        tag = None if selected == "Whole assembly" else selected
        view = cast(View, st.selectbox("View", ["Isometric", "Plan", "Front", "Side"], key="cad_view"))
        pipes = st.checkbox("Show piping", value=True, key="cad_pipes")
        containment = st.checkbox("Show containment", value=False, key="cad_containment")
        ports = st.checkbox("Show nozzles", value=False, key="cad_ports")
        labels = st.checkbox("Show component tags", value=False, key="cad_labels")
        buildings = st.checkbox("Building cutaway", value=True, key="cad_buildings")
        internals = st.checkbox("Show reactor internals", value=False, key="cad_internals")
        opacity = st.slider("Equipment opacity", 0.2, 1.0, 1.0, 0.1, key="cad_opacity")
        section = st.checkbox("Horizontal section", value=False, key="cad_section")
        elevation = None
        if section:
            bounds = assembly.component(tag).geometry.bounds if tag else assembly.bounding_box
            low, high = float(bounds.minimum[2]), float(bounds.maximum[2])
            elevation = st.slider("Section elevation (m)", low, high, low + 0.5 * (high - low), key=f"cad_section_z_{selected}")
    with viewport:
        figure = make_assembly_figure(
            assembly,
            systems=systems,
            component_tag=tag,
            show_pipes=pipes,
            show_containment=containment,
            show_ports=ports,
            show_labels=labels,
            show_buildings=buildings,
            show_internals=internals,
            opacity=opacity,
            view=view,
            section_elevation_m=elevation,
        )
        st.plotly_chart(
            figure,
            use_container_width=True,
            key="cad_assembly_view",
            config={
                "displaylogo": False,
                "toImageButtonOptions": {"format": "png", "scale": 2, "filename": "msr_cad"},
            },
        )
        st.caption("Drag to rotate. Scroll to zoom. Double-click to reset. Section controls affect the display only.")

    dimensions, nozzles, routes, clearances, downloads = st.tabs(
        [
            "Dimensions",
            "Nozzles",
            "Pipe routes",
            "Envelope clearances",
            "CAD downloads",
        ]
    )
    with dimensions:
        if tag:
            geometry = assembly.component(tag).geometry
            st.markdown(f"**{geometry.tag} · {geometry.name}**")
            st.caption(f"Envelope {geometry.bounds.size[0]:.3f} × {geometry.bounds.size[1]:.3f} × {geometry.bounds.size[2]:.3f} m")
        st.dataframe(dimension_records(assembly, tag), use_container_width=True, hide_index=True)
    with nozzles:
        st.dataframe(port_records(assembly, tag), use_container_width=True, hide_index=True)
    with routes:
        records = route_records(assembly)
        if tag:
            records = [r for r in records if str(r["From"]).startswith(tag + ".") or str(r["To"]).startswith(tag + ".")]
        st.dataframe(records, use_container_width=True, hide_index=True)
        st.caption(f"{assembly.shared_nozzle_count} nozzle assignments are shared by multiple interfaces.")
        if assembly.unrouted_interfaces:
            with st.expander(f"Interfaces without pipe geometry ({len(assembly.unrouted_interfaces)})"):
                st.dataframe([asdict(item) for item in assembly.unrouted_interfaces], hide_index=True)
    with clearances:
        st.caption(
            "Gaps between independent equipment envelopes. Reactor subassemblies and containment are excluded from this equipment-spacing check."
        )
        records = clearance_records(assembly)
        if tag:
            records = [r for r in records if tag in (r["Component A"], r["Component B"])]
        st.dataframe(records[:100], use_container_width=True, hide_index=True)
    with downloads:
        st.caption(
            "Download the complete assembly at the selected mesh resolution. STEP contains faceted solids. STL coordinates are in metres. Filters and display sections do not alter these files."
        )
        export_key = (package_json, segments, clearance, pitch)
        if st.button("Prepare CAD downloads", key="cad_prepare_exports"):
            st.session_state["cad_export_key"] = export_key
        if st.session_state.get("cad_export_key") == export_key:
            files = _exports(*export_key)
            a, b, c = st.columns(3)
            a.download_button("STEP assembly", files["assembly.step"], "msr_assembly.step", "application/step", key="cad_step")
            b.download_button("STL assembly", files["assembly.stl"], "msr_assembly.stl", "model/stl", key="cad_stl")
            c.download_button("CAD package with dimensions", cad_export_zip(files), "msr_cad_package.zip", "application/zip", key="cad_zip")
