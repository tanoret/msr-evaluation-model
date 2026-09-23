"""Interactive views of the same triangle meshes used by the CAD exporters.

Clipping changes only the display mesh. Exported solids retain their closed surfaces.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from typing import Literal

import numpy as np
import plotly.graph_objects as go

from .assembly import PlantAssembly
from .primitives import Mesh

PALETTE = ("#287c9e", "#cf7841", "#398c74", "#826bb0", "#bf5974", "#8e8245", "#5675b3", "#599fa3")
View = Literal["Isometric", "Plan", "Front", "Side"]


def section_mesh(mesh: Mesh, elevation_m: float) -> Mesh:
    """Clip triangles at z <= elevation, retaining exact edge-plane intersections.

    The open section exposes vessel walls and internal solids. It is a display surface,
    so it must never be used for volume calculations or solid export.
    """
    vertices: list[list[float]] = []
    faces: list[list[int]] = []
    for triangle in mesh.vertices[mesh.faces]:
        polygon: list[np.ndarray] = []
        for start, end in zip(triangle, np.roll(triangle, -1, axis=0), strict=True):
            inside_start, inside_end = start[2] <= elevation_m, end[2] <= elevation_m
            if inside_start:
                polygon.append(start)
            if inside_start != inside_end:
                fraction = (elevation_m - start[2]) / (end[2] - start[2])
                polygon.append(start + fraction * (end - start))
        if len(polygon) < 3:
            continue
        offset = len(vertices)
        vertices.extend(point.tolist() for point in polygon)
        faces.extend([offset, offset + index, offset + index + 1] for index in range(1, len(polygon) - 1))
    return Mesh(np.asarray(vertices).reshape(-1, 3), np.asarray(faces, dtype=np.int64).reshape(-1, 3))


def system_colors(assembly: PlantAssembly) -> dict[str, str]:
    return {system: PALETTE[index % len(PALETTE)] for index, system in enumerate(sorted({c.system_id for c in assembly.components}))}


def make_assembly_figure(
    assembly: PlantAssembly,
    *,
    systems: Sequence[str] | None = None,
    component_tag: str | None = None,
    show_pipes: bool = True,
    show_containment: bool = False,
    show_ports: bool = False,
    show_labels: bool = False,
    show_buildings: bool = True,
    show_internals: bool = False,
    opacity: float = 1.0,
    view: View = "Isometric",
    section_elevation_m: float | None = None,
) -> go.Figure:
    """Render dimensioned equipment solids and routed pipe meshes in metres."""
    colors = system_colors(assembly)
    visible = [
        placed
        for placed in assembly.components
        if (systems is None or placed.system_id in systems)
        and (component_tag is None or placed.tag == component_tag or (show_internals and placed.parent_tag == component_tag))
        and (show_containment or placed.geometry.kind != "containment" or placed.tag == component_tag)
        and (
            show_internals
            or component_tag is not None
            or placed.parent_tag is None
            or placed.geometry.kind in ("control_rod_drive", "vessel_head")
        )
    ]
    tags = {placed.tag for placed in visible}
    fig = go.Figure()
    legend: set[str] = set()

    def add_mesh(mesh: Mesh, name: str, group: str, color: str, description: str, alpha: float) -> None:
        if section_elevation_m is not None:
            mesh = section_mesh(mesh, section_elevation_m)
        if not len(mesh.faces):
            return
        fig.add_trace(
            go.Mesh3d(
                x=mesh.vertices[:, 0],
                y=mesh.vertices[:, 1],
                z=mesh.vertices[:, 2],
                i=mesh.faces[:, 0],
                j=mesh.faces[:, 1],
                k=mesh.faces[:, 2],
                name=group.replace("_", " "),
                legendgroup=group,
                showlegend=group not in legend and len(colors) <= 12,
                color=color,
                opacity=alpha,
                flatshading=False,
                lighting={"ambient": 0.55, "diffuse": 0.8, "specular": 0.22, "roughness": 0.65},
                lightposition={"x": 100, "y": -100, "z": 180},
                hovertemplate=escape(name) + "<br>" + description + "<extra></extra>",
                meta={"cad_tag": name, "system": group},
            )
        )
        legend.add(group)

    for placed in visible:
        geometry = placed.geometry
        for solid in geometry.solids:
            add_mesh(
                solid.mesh,
                geometry.tag,
                geometry.system_id,
                (
                    "#bb835b"
                    if geometry.kind == "reactor_vessel"
                    else "#407e91"
                    if "pump" in geometry.kind
                    else "#8ea5b1"
                    if "exchanger" in geometry.kind or "hx" in geometry.kind
                    else "#627f94"
                    if "control" in geometry.kind
                    else "#b0bec5"
                ),
                f"{escape(geometry.name)}<br>{escape(solid.role)}<br>{escape(solid.material)}",
                min(opacity, 0.12) if geometry.kind == "containment" else opacity,
            )
        if show_ports and geometry.ports:
            points = np.array([port.position for port in geometry.ports])
            labels = [f"{geometry.tag}.{port.name}" for port in geometry.ports]
            fig.add_trace(
                go.Scatter3d(
                    x=points[:, 0],
                    y=points[:, 1],
                    z=points[:, 2],
                    mode="markers",
                    marker={"size": 4, "color": "#dc4b35", "symbol": "diamond"},
                    text=labels,
                    hovertemplate="%{text}<extra>Nozzle</extra>",
                    showlegend=False,
                )
            )
            for port in geometry.ports:
                tip = port.position + port.direction * max(port.diameter_m, 0.5)
                fig.add_trace(
                    go.Scatter3d(
                        x=[port.position[0], tip[0]],
                        y=[port.position[1], tip[1]],
                        z=[port.position[2], tip[2]],
                        mode="lines",
                        line={"color": "#dc4b35", "width": 4},
                        showlegend=False,
                        hoverinfo="skip",
                    )
                )
        if show_labels:
            bounds = geometry.bounds
            point = (bounds.minimum + bounds.maximum) / 2
            point[2] = bounds.maximum[2] + 0.4
            fig.add_trace(
                go.Scatter3d(
                    x=[point[0]],
                    y=[point[1]],
                    z=[point[2]],
                    mode="text",
                    text=[geometry.tag],
                    textfont={"size": 11, "color": "#243849"},
                    showlegend=False,
                    hoverinfo="skip",
                )
            )
    if show_pipes:
        for run in assembly.pipe_runs:
            if run.source_tag in tags and run.target_tag in tags:
                add_mesh(
                    run.mesh,
                    run.interface_tag,
                    "Piping",
                    "#bc7547" if any(s in run.medium for s in ("flibe", "fuel")) else "#4e9a92" if "secondary" in run.medium else "#879cab",
                    f"{escape(run.source_tag)} → {escape(run.target_tag)}<br>"
                    f"Bore {run.bore_m * 1000:.1f} mm<br>Length {run.centreline_length_m:.2f} m",
                    opacity,
                )
    if visible and component_tag is None and show_buildings:
        area_ids = {p.area_id for p in visible}
        for material, color in (("concrete", "#dde0df"), ("structural steel", "#7d8d97")):
            solids = [
                s.mesh for s in assembly.structures if s.material == material and any(s.role.startswith(area + "_") for area in area_ids)
            ]
            if solids:
                add_mesh(
                    Mesh.concatenate(solids),
                    "Building cutaway",
                    "Building arrangement",
                    color,
                    "Foundation, walls and framing<br>Conceptual arrangement dimensions",
                    1.0,
                )
        for area in assembly.areas:
            if area.area_id not in area_ids:
                continue
            center = area.bounds.center
            fig.add_trace(
                go.Scatter3d(
                    x=[center[0]],
                    y=[area.bounds.minimum[1] - 0.8],
                    z=[area.floor_m + 0.15],
                    mode="text",
                    text=[area.name],
                    textfont={"size": 12, "color": "#33485a"},
                    showlegend=False,
                    hoverinfo="skip",
                )
            )
    cameras = {
        "Isometric": {"eye": {"x": 0.95, "y": -1.3, "z": 1.15}, "up": {"x": 0, "y": 0, "z": 1}},
        "Plan": {"eye": {"x": 0, "y": 0, "z": 2.3}, "up": {"x": 0, "y": 1, "z": 0}},
        "Front": {"eye": {"x": 0, "y": -2.3, "z": 0.05}, "up": {"x": 0, "y": 0, "z": 1}},
        "Side": {"eye": {"x": 2.3, "y": 0, "z": 0.05}, "up": {"x": 0, "y": 0, "z": 1}},
    }
    camera = {**cameras[view], "projection": {"type": "orthographic"}}
    fig.update_layout(
        height=680,
        margin={"l": 0, "r": 0, "t": 10, "b": 0},
        paper_bgcolor="white",
        font={"family": "Arial, sans-serif", "size": 12, "color": "#243849"},
        scene={
            "aspectmode": "data",
            "camera": camera,
            "bgcolor": "#f6f8fb",
            "xaxis": {"title": "East (m)", "nticks": 5, "showbackground": False},
            "yaxis": {"title": "North (m)", "nticks": 5, "showbackground": False},
            "zaxis": {"title": "Elevation (m)", "nticks": 4, "tickfont": {"size": 10}, "showbackground": False},
        },
        legend={"orientation": "h", "y": -0.04, "font": {"size": 11}},
        uirevision=f"{assembly.variant_id}:{view}:{component_tag}:{systems}:{assembly.segments}",
    )
    if not visible:
        fig.add_annotation(text="Select at least one system to display geometry.", showarrow=False)
    return fig


def make_plan_figure(assembly: PlantAssembly) -> go.Figure:
    """Dimensioned plan from the same placement and piping used by CAD exports."""
    from scipy.spatial import ConvexHull

    fig = go.Figure()
    for area in assembly.areas:
        low, high = area.bounds.minimum, area.bounds.maximum
        fig.add_shape(
            type="rect",
            x0=low[0],
            y0=low[1],
            x1=high[0],
            y1=high[1],
            fillcolor="#edf1f1",
            line={"color": "#a5b2b8", "width": 1.5},
            layer="below",
        )
        fig.add_annotation(
            x=(low[0] + high[0]) / 2,
            y=high[1] + 0.8,
            text=f"<b>{area.name}</b><br>Floor {area.floor_m:+.1f} m",
            showarrow=False,
            font={"size": 11, "color": "#33485a"},
            yanchor="bottom",
        )
    for run in assembly.pipe_runs:
        fig.add_trace(
            go.Scatter(
                x=run.path[:, 0],
                y=run.path[:, 1],
                mode="lines",
                line={"color": "#ad7855" if "flibe" in run.medium else "#679891", "width": 1.5},
                hovertemplate=f"{escape(run.interface_tag)}<br>{escape(run.source_tag)} → {escape(run.target_tag)}<extra></extra>",
                showlegend=False,
            )
        )
    for placed in assembly.components:
        if placed.parent_tag or placed.geometry.kind == "containment":
            continue
        geometry = placed.geometry
        points = np.unique(geometry.mesh().vertices[:, :2], axis=0)
        hull = ConvexHull(points).vertices
        outline = points[np.append(hull, hull[0])]
        fig.add_trace(
            go.Scatter(
                x=outline[:, 0],
                y=outline[:, 1],
                fill="toself",
                mode="lines",
                fillcolor="#9cb3bf",
                line={"color": "#3a5d70", "width": 1},
                showlegend=False,
                hovertemplate=f"<b>{escape(placed.tag)}</b><br>{escape(geometry.name)}<extra></extra>",
            )
        )
        center = geometry.bounds.center
        if max(geometry.bounds.size[:2]) > 1 or len(assembly.components) < 30:
            fig.add_annotation(x=center[0], y=center[1], text=placed.tag, showarrow=False, font={"size": 9})
    fig.update_layout(
        height=650,
        template="plotly_white",
        margin={"l": 35, "r": 15, "t": 65, "b": 35},
        xaxis={"title": "East (m)", "zeroline": False},
        yaxis={"title": "North (m)", "scaleanchor": "x", "scaleratio": 1, "zeroline": False},
        showlegend=False,
        title="Equipment arrangement and pipe routes",
    )
    return fig
