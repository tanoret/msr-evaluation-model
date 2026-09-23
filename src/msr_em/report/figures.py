"""Deterministic figures made from the report's model inputs and result frames."""

from __future__ import annotations

import io
from collections import Counter
from functools import lru_cache
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from contextvars import ContextVar

import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from msr_em.cad.assembly import PlantAssembly
from msr_em.cad.viewer import section_mesh
from msr_em.properties import salt
from msr_em.report.diagrams import DIAGRAMS, Block, Connector, Diagram, draw_diagram
from msr_em.report.document import Figure, Report
from msr_em.status import parse_status_file
from msr_em.step3_engine import THERMAL_BETA, THERMAL_LAMBDA, run_step3_analysis
from msr_em.synthesis import synthesize_design
from msr_scope_v1 import ScopeV1, build_default_scope

_ASSET_PATH: ContextVar[Path | None] = ContextVar("report_figure_asset", default=None)


def _new():
    fig, ax = plt.subplots(figsize=(6.4, 3.6), layout="constrained")
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    return fig, ax


def _save(fig) -> bytes:
    stream = io.BytesIO()
    fig.savefig(stream, format="png", dpi=300, facecolor="white")
    asset = _ASSET_PATH.get()
    if asset is not None:
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.with_suffix(".png").write_bytes(stream.getvalue())
        fig.savefig(asset.with_suffix(".svg"), format="svg", facecolor="white")
    plt.close(fig)
    return stream.getvalue()


def _diagram(diagram: Diagram) -> bytes:
    fig, ax = plt.subplots(figsize=(6.4, diagram.height))
    fig.subplots_adjust(left=0, right=1, bottom=0, top=1)
    draw_diagram(ax, diagram)
    return _save(fig)


@lru_cache(maxsize=1)
def _reference():
    scope = ScopeV1.model_validate(build_default_scope())
    package = synthesize_design(scope)
    return scope, package


@lru_cache(maxsize=1)
def _step3():
    scope, package = _reference()
    return run_step3_analysis(scope, package)


def _beta_transit() -> bytes:
    fig, ax = _new()
    loop = np.linspace(0.01, 20.0, 300)
    core = 1.8
    weighted = np.zeros_like(loop)
    for index, (beta, decay) in enumerate(zip(THERMAL_BETA, THERMAL_LAMBDA, strict=True), 1):
        ratio = 1 - (-np.expm1(-decay * core)) / (decay * core) * (-np.expm1(-decay * loop)) / (-np.expm1(-decay * (core + loop)))
        weighted += beta * ratio
        ax.plot(loop, ratio, lw=1.2, alpha=0.72, label=f"Group {index}")
    weighted /= float(np.sum(THERMAL_BETA))
    ax.plot(loop, weighted, color="#142f4a", lw=2.5, label="Weighted total")
    ax.axvline(1.8, color="#b74d3a", ls="--", lw=1.2, label="Reference loop")
    ax.set(xlabel="External loop transit time (s)", ylabel="Effective fraction / static fraction", ylim=(0, 1.05), xlim=(0, 20))
    ax.grid(alpha=0.2)
    ax.legend(ncol=4, fontsize=9, loc="lower right")
    return _save(fig)


def _density_band() -> bytes:
    from msr_em.report.content.tables import validity_range

    low, high = validity_range("flibe")
    temperatures = np.linspace(low, high, 80)
    values = [salt("flibe", float(t)).density for t in temperatures]
    mean = np.array([x.value for x in values])
    sigma = np.array([x.sigma for x in values])
    fig, ax = _new()
    ax.plot(temperatures, mean, color="#16486d", lw=2.2, label="Correlation")
    ax.fill_between(temperatures, mean - sigma, mean + sigma, color="#9bc6df", alpha=0.65, label="One stated standard deviation")
    ax.set(xlabel="Temperature (K)", ylabel="Density (kg/m3)")
    ax.grid(alpha=0.2)
    ax.legend(fontsize=9)
    return _save(fig)


def _topology() -> bytes:
    _, package = _reference()
    assembly = PlantAssembly.from_package(package)
    order = assembly.primary_loop_order
    names = {c.tag: c.name for c in package.components}
    blocks = tuple(
        Block(
            f"{tag}\n" + ("Reactor" if "reactor" in names[tag].lower() else "Pump" if "pump" in names[tag].lower() else "Heat exchanger"),
            0.95 + index * 2.25,
            1.3,
            width=1.6,
        )
        for index, tag in enumerate(order)
    )
    links = (
        *tuple(Connector(i, i + 1) for i in range(len(order) - 1)),
        Connector(
            len(order) - 1,
            0,
            "N",
            "N",
            via=((blocks[-1].x, 2.35), (blocks[0].x, 2.35)),
            label="Primary salt return",
            label_at=(3.2, 2.35),
            feedback=True,
        ),
    )
    return _diagram(Diagram(blocks, links, height=2.9))


def _mesh_axes(geometry_items, colors, *, elevation=None, size=(6.4, 4.5)):
    fig = plt.figure(figsize=size, layout="constrained")
    ax = fig.add_subplot(111, projection="3d")
    ax.set_proj_type("ortho")
    vertices = []
    triangles = []
    face_colors = []
    for _tag, system, mesh in geometry_items:
        display = section_mesh(mesh, elevation) if elevation is not None else mesh
        if not len(display.faces):
            continue
        vertices.append(display.vertices)
        triangles.append(display.vertices[display.faces])
        face_colors.extend([colors[system]] * len(display.faces))
    ax.add_collection3d(Poly3DCollection(np.concatenate(triangles), facecolors=face_colors, linewidths=0, shade=True, antialiased=True))
    points = np.concatenate(vertices)
    low, high = points.min(axis=0), points.max(axis=0)
    padding = np.maximum((high - low) * 0.05, 0.1)
    ax.set(
        xlim=(low[0] - padding[0], high[0] + padding[0]),
        ylim=(low[1] - padding[1], high[1] + padding[1]),
        zlim=(min(0, low[2]), high[2] + padding[2]),
        xlabel="X (m)",
        ylabel="Y (m)",
        zlabel="Elevation (m)",
    )
    ax.set_box_aspect(np.maximum(high - low, 1))
    ax.view_init(elev=32, azim=-60)
    ax.tick_params(labelsize=8, pad=0)
    return fig, ax


def _assembly(detail="standard") -> bytes:
    from msr_em.report.content.model_results import cad_case

    assembly = cad_case(detail)
    colors = {
        "reactor": "#bb835b",
        "pump": "#407e91",
        "equipment": "#9dabb2",
        "Piping": "#ac764f",
        "concrete": "#dfe3e4",
        "structural steel": "#748996",
    }
    items = []
    for placed in assembly.components:
        geometry = placed.geometry
        if geometry.kind == "containment" or (placed.parent_tag and geometry.kind not in ("vessel_head", "control_rod_drive")):
            continue
        group = "reactor" if geometry.kind == "reactor_vessel" else "pump" if "pump" in geometry.kind else "equipment"
        items.extend((placed.tag, group, solid.mesh) for solid in geometry.solids)
    items.extend((run.interface_tag, "Piping", run.mesh) for run in assembly.pipe_runs)
    items.extend((s.role, s.material, s.mesh) for s in assembly.structures)
    fig, ax = _mesh_axes(items, colors, size=(6.4, 4.6))
    ax.set(xlabel="East (m)", ylabel="North (m)")
    ax.set_title(f"{detail.capitalize()}  |  {len(assembly.components)} components  |  {len(assembly.pipe_runs)} pipes", fontsize=11)
    ax.view_init(elev=36, azim=-63)
    return _save(fig)


def _cad_plan() -> bytes:
    from scipy.spatial import ConvexHull

    from msr_em.report.content.model_results import cad_case

    assembly = cad_case("standard")
    fig, ax = plt.subplots(figsize=(6.4, 4.2), layout="constrained")
    short_names = {
        "reactor": "Reactor",
        "primary": "Primary",
        "secondary": "Intermediate",
        "power": "Power",
        "rejection": "Heat rejection",
        "drain": "Drain cell",
        "fuel": "Salt services",
        "offgas": "Off-gas",
        "electrical": "Electrical",
        "services": "Auxiliaries",
    }
    for area in assembly.areas:
        low, high = area.bounds.minimum, area.bounds.maximum
        ax.add_patch(plt.Rectangle(low[:2], high[0] - low[0], high[1] - low[1], facecolor="#edf1f1", edgecolor="#a5b2b8", linewidth=0.8))
        ax.text((low[0] + high[0]) / 2, high[1] + 0.7, short_names[area.area_id], ha="center", va="bottom", fontsize=7)
    for run in assembly.pipe_runs:
        ax.plot(run.path[:, 0], run.path[:, 1], color="#ad7855", lw=0.7, zorder=3)
    for placed in assembly.components:
        if placed.parent_tag or placed.geometry.kind == "containment":
            continue
        points = np.unique(placed.geometry.mesh().vertices[:, :2], axis=0)
        hull = ConvexHull(points).vertices
        ax.fill(points[hull, 0], points[hull, 1], color="#92b2c0", ec="#416a7e", lw=0.5, zorder=4)
    ax.set(xlabel="East (m)", ylabel="North (m)", aspect="equal")
    ax.margins(0.08)
    ax.grid(alpha=0.15)
    return _save(fig)


def _transport_convergence() -> bytes:
    from msr_em.report.content.model_results import precursor_convergence

    rows = precursor_convergence()
    fig, axes = plt.subplots(1, 2, figsize=(6.4, 3.0), layout="constrained")
    count = [r["cells"] for r in rows]
    axes[0].plot(count, [r["beta_pcm"] for r in rows], "o-", color="#245c82", label="Transport cells")
    axes[0].axhline(rows[0]["reference_beta_pcm"], color="#ac633b", ls="--", label="Analytical plug flow")
    axes[0].set(ylabel="Effective delayed yield (pcm)")
    axes[0].legend(fontsize=8)
    axes[1].loglog(count, [r["maximum_group_error"] for r in rows], "o-", color="#245c82")
    axes[1].set(ylabel="Maximum group retention error")
    for ax in axes:
        ax.set_xscale("log", base=2)
        ax.set_xticks(count, [str(int(c)) for c in count])
        ax.set_xlabel("Cells per region")
        ax.grid(alpha=0.2)
    return _save(fig)


def _natural_comparison() -> bytes:
    from msr_em.report.content.model_results import natural_circulation_results

    rows = natural_circulation_results()
    fig, ax = _new()
    x = [r["delta_t_k"] for r in rows]
    ax.plot(x, [r["flow_kg_s"] for r in rows], "o-", color="#245c82", label="Converged pressure balance")
    ax.plot(x, [r["previous_flow_kg_s"] for r in rows], "s--", color="#ac633b", label="Earlier friction estimate")
    ax.set(xlabel="Driving temperature difference (K)", ylabel="Natural circulation flow (kg/s)")
    ax.grid(alpha=0.2)
    ax.legend(fontsize=9)
    return _save(fig)


def _dynamic_conductance() -> bytes:
    from msr_em.step4_engine import _updated_surface_ua
    from msr_em.step4_models import HeatTransferSurface

    surface = HeatTransferSurface(
        area_m2=20.0,
        area_source="analytical illustration",
        wall_thickness_m=0.01,
        wall_conductivity_w_m_k=10.0,
        hot_side_h_w_m2_k=1000.0,
        cold_side_h_w_m2_k=500.0,
    )
    ratios = np.logspace(-1.5, 2.0, 160)
    fig, ax = _new()
    for cold, label, color in ((1.0, "Hot film changes", "#245c82"), (None, "Both films change", "#ac633b")):
        ax.semilogx(ratios, [_updated_surface_ua(surface, r, r if cold is None else cold) * 1e3 for r in ratios], color=color, label=label)
    ax.axhline(
        surface.area_m2 * surface.wall_conductivity_w_m_k / surface.wall_thickness_m / 1e3,
        ls="--",
        color="#627b68",
        label="Wall conductance",
    )
    ax.set(xlabel="Film coefficient / reference coefficient", ylabel="Conductance (kW/K)")
    ax.grid(alpha=0.2)
    ax.legend(fontsize=9)
    return _save(fig)


def _component_section() -> bytes:
    _, package = _reference()
    assembly = PlantAssembly.from_package(package, segments=64)
    geometry = next(c.geometry for c in assembly.components if c.geometry.kind == "reactor_vessel")
    fig, ax = plt.subplots(figsize=(6.4, 4.8), layout="constrained")
    origin = geometry.origin
    # Intersect the exported triangles with the axial plane x = origin.x.
    for solid in geometry.solids:
        for triangle in solid.mesh.vertices[solid.mesh.faces]:
            points = []
            for first, second in zip(triangle, np.roll(triangle, -1, axis=0), strict=True):
                a, b = first[0] - origin[0], second[0] - origin[0]
                if abs(a) < 1e-9:
                    points.append(first)
                if a * b < 0:
                    points.append(first + a / (a - b) * (second - first))
            if len(points) >= 2:
                unique = np.unique(np.round(points, 10), axis=0)
                if len(unique) == 2:
                    ax.plot(unique[:, 1] - origin[1], unique[:, 2], color="#245c82", lw=0.85)
    diameter = geometry.dimensions["inside_diameter_m"]
    height = geometry.dimensions["overall_height_m"]
    radius = diameter / 2
    ax.annotate("", (-radius, -0.22), (radius, -0.22), arrowprops={"arrowstyle": "<->", "color": "#425466", "lw": 1})
    ax.text(0, -0.33, f"Inside diameter {diameter:.3f} m", ha="center", va="top", fontsize=10)
    ax.annotate("", (1.14, 0), (1.14, height), arrowprops={"arrowstyle": "<->", "color": "#425466", "lw": 1})
    ax.text(1.23, height / 2, f"Overall height {height:.3f} m", rotation=90, va="center", fontsize=10)
    ax.annotate(
        f"Wall {geometry.wall_thickness_m * 1000:.1f} mm",
        xy=(-radius, height * 0.55),
        xytext=(-1.9, height * 0.65),
        fontsize=10,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": "#425466", "lw": 0.9},
    )
    for port in geometry.ports:
        point = port.position - origin
        # Ports lie in this plane for the placed reference vessel.
        ax.scatter(point[1], point[2], color="#b34d32", s=22, zorder=4)
        offset = (-1.85, point[2]) if point[1] <= 0 else (2.0, point[2])
        if port.name in ("vent", "drain"):
            offset = (-1.8, point[2])
        ax.annotate(
            port.name.capitalize(),
            (point[1], point[2]),
            xytext=offset,
            fontsize=10,
            ha="center",
            va="center",
            arrowprops={"arrowstyle": "-", "color": "#b34d32", "lw": 0.8},
        )
    ax.set(xlim=(-2.5, 2.5), ylim=(-0.65, height + 0.2), aspect="equal")
    ax.axis("off")
    ax.set_title(f"{geometry.tag} reactor vessel   |   axial section", fontsize=11)
    return _save(fig)


def _precursors() -> bytes:
    frame = _step3().precursor_history
    fig, ax = _new()
    for name in ("precursor_core", "precursor_upper_plenum", "precursor_pump_leg", "precursor_heat_exchanger", "precursor_downcomer"):
        if name in frame:
            ax.plot(frame.time_s, frame[name], lw=1.1, label=name.removeprefix("precursor_").replace("_", " "))
    ax.set(xlabel="Time (s)", ylabel="Aggregate precursor inventory (model units)")
    ax.grid(alpha=0.2)
    ax.legend(ncol=3, fontsize=9)
    return _save(fig)


def _regimes() -> bytes:
    from msr_em.report.content.ch08_thermal_hydraulics import _steady_ledger

    frame = _steady_ledger().regime_history
    fig, axes = plt.subplots(2, 2, figsize=(6.4, 4.6), layout="constrained")
    for ax, field, title in zip(
        axes.flat, ("primary_re", "primary_pr", "primary_ri", "primary_nu"), ("Reynolds", "Prandtl", "Richardson", "Nusselt"), strict=True
    ):
        ax.plot(frame.time_s, frame[field], color="#245c82", lw=1.6)
        ax.set_title(title, fontsize=9)
        ax.grid(alpha=0.2)
        ax.tick_params(labelsize=9)
    axes[1, 0].set_xlabel("Time (s)")
    axes[1, 1].set_xlabel("Time (s)")
    return _save(fig)


def _reactivity() -> bytes:
    frame = _step3().transient_history
    fig, ax = _new()
    names = (
        "rho_control_pcm",
        "rho_fuel_temp_pcm",
        "rho_moderator_temp_pcm",
        "rho_structure_temp_pcm",
        "rho_density_pcm",
        "rho_void_pcm",
        "rho_external_pcm",
    )
    for name in names:
        ax.plot(frame.time_s, frame[name], lw=1, label=name.removeprefix("rho_").removesuffix("_pcm").replace("_", " "))
    ax.plot(frame.time_s, frame.rho_total_pcm, color="#142f4a", lw=2.2, label="total")
    ax.set(xlabel="Time (s)", ylabel="Reactivity (pcm)")
    ax.grid(alpha=0.2)
    ax.legend(ncol=4, fontsize=9)
    return _save(fig)


def _status() -> bytes:
    root = next(p for p in Path(__file__).resolve().parents if (p / "STATUS.md").exists())
    counts = Counter(row.symbol for row in parse_status_file(root / "STATUS.md"))
    labels = ("Verified", "Partial", "Unvalidated", "Absent")
    values = [counts.get(symbol, 0) for symbol in ("✅", "🟡", "⚪", "❌")]
    fig, ax = _new()
    bars = ax.bar(labels, values, color=("#287a62", "#d6a23c", "#95a7b4", "#b46058"))
    ax.bar_label(bars, padding=3)
    ax.set(ylabel="Capability rows", ylim=(0, max(values) * 1.17 + 1))
    ax.spines[["top", "right"]].set_visible(False)
    return _save(fig)


def _supervisory() -> bytes:
    from msr_em.report.content.ch09_transients import _worked_run

    _, frame, _, events = _worked_run()
    fig, left = _new()
    right = left.twinx()
    left.plot(frame.time_s, frame.power_frac, color="#16486d", lw=2, label="Power fraction")
    right.plot(frame.time_s, frame.fuel_temp_c + 273.15, color="#b85b3a", lw=1.7, label="Fuel temperature")
    for event in events:
        left.axvline(event["time_s"], color="#888888", ls="--", lw=0.8)
    left.set(xlabel="Time (s)", ylabel="Power fraction")
    right.set_ylabel("Fuel temperature (K)")
    left.grid(alpha=0.18)
    left.legend(loc="upper left", fontsize=9)
    right.legend(loc="upper right", fontsize=9)
    return _save(fig)


def _coverage() -> bytes:
    from msr_em.report.content.ch02_msr_concepts import _CONCEPT_MAP

    axes = ("fuel_form", "salt_family", "neutron_spectrum", "moderator", "primary_configuration", "online_processing")
    names = ("Fuel form", "Salt family", "Spectrum", "Moderator", "Primary", "Processing")
    labels = ("ARE", "MSRE", "MSBR", "DMSR", "MSFR", "Chloride burner", "FHR")
    fig, ax = plt.subplots(figsize=(6.4, 4.4), layout="constrained")
    ax.set_xlim(-0.5, len(axes) - 0.5)
    ax.set_ylim(len(_CONCEPT_MAP) - 0.5, -0.5)
    for row, (_, selections, _) in enumerate(_CONCEPT_MAP):
        selected = dict(selections)
        for column, axis in enumerate(axes):
            display = selected.get(axis, "")
            display = display.replace("circulating_liquid_fuel", "circulating").replace("static_salt_fuel", "static salt")
            display = display.replace("graphite_in_core", "graphite").replace("pool_integral", "pool")
            display = display.replace("_", " ").replace(" ", "\n")
            ax.add_patch(
                plt.Rectangle(
                    (column - 0.49, row - 0.49), 0.98, 0.98, facecolor="#edf4f7" if row % 2 == 0 else "#f8fafb", edgecolor="white"
                )
            )
            ax.text(column, row, display, ha="center", va="center", fontsize=9, wrap=True)
    ax.set_xticks(range(len(axes)), names, fontsize=9)
    ax.set_yticks(range(len(labels)), labels, fontsize=9)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    return _save(fig)


def _temporal_convergence() -> bytes:
    from msr_em.report.content.model_results import kinetics_temporal_results

    rows = kinetics_temporal_results()
    fig, ax = _new()
    for key, title, marker in [("backward_euler", "Backward Euler", "o"), ("bdf2", "BDF2", "s")]:
        ax.loglog([r["dt_s"] for r in rows], [r[key + "_error"] for r in rows], marker=marker, label=title, lw=2)
    ax.set(xlabel="Time step (s)", ylabel="Relative final-power error")
    ax.grid(which="both", alpha=0.2)
    ax.legend()
    return _save(fig)


def _colebrook_curves() -> bytes:
    from msr_em.step4_engine import _friction_factor

    fig, ax = _new()
    reynolds = np.logspace(4, 7, 120)
    for roughness in [0.0, 1e-5, 1e-3, 0.01]:
        factors = [_friction_factor(float(re), 1000 * roughness, 1.0) for re in reynolds]
        ax.semilogx(reynolds, factors, label=f"Relative roughness {roughness:g}", lw=1.8)
    ax.set(xlabel="Reynolds number", ylabel="Darcy friction factor")
    ax.grid(which="both", alpha=0.2)
    ax.legend(fontsize=8)
    return _save(fig)


def _relocation_history() -> bytes:
    from msr_em.step4_engine import _relaxation_step

    fig, ax = _new()
    time = np.linspace(0, 100, 301)
    ax.plot(time, 1200 * (-np.expm1(-time / 90)), color="#173953", lw=2, label="Analytical solution")
    for h, marker in [(5.0, "o"), (10.0, "s"), (20.0, "^")]:
        times = np.arange(0, 100 + h / 2, h)
        fractions = [0.0]
        for _ in times[1:]:
            fractions.append(_relaxation_step(fractions[-1], 1.0, h, 90.0))
        ax.plot(times, 1200 * np.array(fractions), marker, ms=5, mfc="none", label=f"Step {h:g} s")
    ax.set(xlabel="Elapsed drain time (s)", ylabel="Transferred mass (kg)")
    ax.grid(alpha=0.2)
    ax.legend()
    return _save(fig)


def build_images(report: Report, *, asset_directory: Path | None = None) -> dict[str, bytes]:
    """Return one real graphic for every numbered figure in the assembled report."""
    images: dict[str, bytes] = {}
    creators = {
        "ch02_scope_coverage": _coverage,
        "ch03_beta_transit": _beta_transit,
        "ch04_uncertainty_band": _density_band,
        "ch06_topology_figure": _topology,
        "ch06_assembly_figure": _assembly,
        "ch06_component_section": _component_section,
        "ch06_cad_minimal": lambda: _assembly("minimal"),
        "ch06_cad_standard": lambda: _assembly("standard"),
        "ch06_cad_detailed": lambda: _assembly("detailed"),
        "ch06_cad_comprehensive": lambda: _assembly("comprehensive"),
        "ch06_plan": _cad_plan,
        "ch07_transport_convergence": _transport_convergence,
        "ch08_natural_comparison": _natural_comparison,
        "ch08_dynamic_conductance": _dynamic_conductance,
        "ch07_precursor_history": _precursors,
        "ch08_regime_dashboard": _regimes,
        "ch09_reactivity": _reactivity,
        "bdf_convergence_figure": _temporal_convergence,
        "colebrook_figure": _colebrook_curves,
        "relocation_figure": _relocation_history,
        "ch13_transient_figure": _supervisory,
    }
    for chapter in report.chapters:
        for block in chapter.blocks:
            if not isinstance(block, Figure):
                continue
            if block.label is None:
                raise ValueError("every embedded figure requires a label")
            token = _ASSET_PATH.set(asset_directory / block.label if asset_directory else None)
            try:
                with plt.rc_context(
                    {
                        "font.family": "DejaVu Sans",
                        "font.size": 10,
                        "axes.labelsize": 10,
                        "xtick.labelsize": 9,
                        "ytick.labelsize": 9,
                        "legend.fontsize": 9,
                        "svg.fonttype": "none",
                        "axes.spines.top": False,
                        "axes.spines.right": False,
                    }
                ):
                    if block.label in creators:
                        images[block.label] = creators[block.label]()
                    elif block.label in DIAGRAMS:
                        images[block.label] = _diagram(DIAGRAMS[block.label])
                    else:
                        raise ValueError(f"no graphics builder for {block.label}")
            finally:
                _ASSET_PATH.reset(token)
    return images
