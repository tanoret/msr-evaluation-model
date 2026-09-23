"""Tests for :mod:`msr_em.cad`: parametric solids, plant layout, and CAD export.

These assert the properties that distinguish a model from a picture, because the module this package
replaces (:mod:`msr_em.cad_viz`) passes no such test:

* tessellation is a *parameter* and refining it converges on the analytic volume;
* meshes are closed with the expected Euler characteristic, so they are solids and not shells;
* a vessel with a wall has the volume of a wall, not of its envelope;
* every dimension carries a provenance string, and assumptions are labelled as such;
* pipe runs start and end exactly on the nozzle positions they claim to connect;
* the STEP file's entity graph is referentially closed and its envelope is well formed;
* a binary STL survives a write/read round trip with its geometry intact.
"""

from __future__ import annotations

import itertools
import math
import re
import struct
from pathlib import Path

import numpy as np
import pytest

from msr_em.cad import (
    BINARY_HEADER_BYTES,
    BINARY_TRIANGLE_BYTES,
    DEFAULT_SEGMENTS,
    SCHEMA_NAME,
    STEP_CITATION,
    BoundingBox,
    ComponentGeometryBuilder,
    Mesh,
    MeshValidationError,
    PlantAssembly,
    SizingAssumptions,
    StepValidationError,
    StlFormatError,
    annular_cylinder,
    ascii_stl_text,
    assembly_dimension_report,
    assembly_step_text,
    binary_stl_bytes,
    bounds_of_binary_stl,
    box,
    build_component_geometry,
    cone,
    cylinder,
    elliptical_head,
    frustum,
    mesh_step_text,
    normal_winding_disagreements,
    pipe_along_path,
    read_binary_stl,
    sphere,
    torus,
    validate_step_text,
    write_ascii_stl,
    write_assembly_step,
    write_assembly_stl,
    write_binary_stl,
)
from msr_em.models import PlantDesignPackage
from msr_em.properties.citations import CITATIONS

#: Coarse enough that the whole 17-component plant builds in well under a second, fine enough that the
#: layout and routing behaviour under test is the same as at production tessellation.
TEST_SEGMENTS = 10


@pytest.fixture(scope="module")
def assembly(default_package: PlantDesignPackage) -> PlantAssembly:
    """One assembly shared across the layout and export tests; building it is pure and deterministic."""
    return PlantAssembly.from_package(default_package, segments=TEST_SEGMENTS)


# --------------------------------------------------------------------------------------------- #
# primitives: tessellation is a parameter, and the solids are solids
# --------------------------------------------------------------------------------------------- #


def test_cylinder_volume_converges_under_refinement() -> None:
    """Refining ``segments`` must reduce the volume error, quadratically.

    This is the test ``cad_viz`` cannot pass: its 24 segments are a literal, so there is no refinement
    to converge. An inscribed n-gon prism has volume ``(n/2) sin(2pi/n) r^2 h``, which approaches
    ``pi r^2 h`` from below with error O(n^-2), so each doubling should cut the error by about four.
    """
    radius, height = 1.3, 2.7
    exact = math.pi * radius**2 * height
    errors: list[float] = []
    for segments in (8, 16, 32, 64, 128):
        volume = cylinder(radius=radius, height=height, segments=segments).volume()
        assert volume < exact, "an inscribed prism cannot exceed the analytic cylinder"
        errors.append(exact - volume)

    assert errors == sorted(errors, reverse=True), f"error did not decrease monotonically: {errors}"
    for coarse, fine in itertools.pairwise(errors):
        assert 3.5 < coarse / fine < 4.5, f"expected second-order convergence, got ratio {coarse / fine:.3f}"
    assert errors[-1] / exact < 1.0e-3


def test_primitive_volumes_match_closed_form() -> None:
    """Every generator's volume must agree with its analytic value to within tessellation error."""
    fine = 256
    cases = [
        (cylinder(radius=2.0, height=3.0, segments=fine), math.pi * 4.0 * 3.0),
        (annular_cylinder(r_inner=1.0, r_outer=2.0, height=3.0, segments=fine), math.pi * (4.0 - 1.0) * 3.0),
        (sphere(radius=1.5, segments=fine), 4.0 / 3.0 * math.pi * 1.5**3),
        (cone(radius=2.0, height=4.0, segments=fine), math.pi * 4.0 * 4.0 / 3.0),
        (frustum(r_bottom=2.0, r_top=1.0, height=3.0, segments=fine), math.pi * 3.0 / 3.0 * (4.0 + 2.0 + 1.0)),
        (torus(major_radius=3.0, minor_radius=0.5, segments_major=256, segments_minor=128), 2.0 * math.pi**2 * 3.0 * 0.25),
        (elliptical_head(radius=1.5, height=0.75, segments=fine), 2.0 / 3.0 * math.pi * 1.5**2 * 0.75),
    ]
    for mesh, exact in cases:
        assert mesh.volume() == pytest.approx(exact, rel=2.0e-3), f"volume {mesh.volume()} vs analytic {exact}"

    # A box is exactly representable by triangles, so this one is not an approximation.
    assert box(length=2.0, width=3.0, height=4.0).volume() == pytest.approx(24.0, rel=1.0e-12)


def test_primitives_are_watertight_with_expected_topology() -> None:
    """Closed, manifold, and the right genus.

    ``is_closed`` (every undirected edge used by exactly two faces) is the watertightness criterion;
    the Euler characteristic pins the topology, so a primitive that is closed but accidentally
    double-shelled or torn into a tube is still caught. An annular cylinder and a torus are genus 1,
    hence ``chi == 0``; everything else here is genus 0, hence ``chi == 2``.
    """
    genus_zero = {
        "cylinder": cylinder(radius=1.0, height=2.0, segments=17),
        "box": box(length=1.0, width=2.0, height=3.0),
        "sphere": sphere(radius=1.0, segments=13),
        "cone": cone(radius=1.0, height=2.0, segments=11),
        "frustum": frustum(r_bottom=2.0, r_top=0.7, height=1.0, segments=9),
        "elliptical_head": elliptical_head(radius=1.0, height=0.3, segments=12),
        "pipe": pipe_along_path(np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 0.0, 3.0]]), radius=0.2, segments=8),
    }
    for name, mesh in genus_zero.items():
        mesh.validate()
        assert mesh.is_closed, f"{name} is not watertight: {mesh.problems()}"
        assert mesh.boundary_edge_count == 0, f"{name} has open edges"
        assert mesh.non_manifold_edge_count == 0, f"{name} has non-manifold edges"
        assert mesh.euler_characteristic == 2, f"{name} has chi={mesh.euler_characteristic}, expected 2"
        assert mesh.shell_count() == 1, f"{name} is not a single shell"

    for name, mesh in {
        "annulus": annular_cylinder(r_inner=0.5, r_outer=1.0, height=2.0, segments=15),
        "torus": torus(major_radius=2.0, minor_radius=0.4, segments_major=16, segments_minor=10),
    }.items():
        mesh.validate()
        assert mesh.is_closed, f"{name} is not watertight: {mesh.problems()}"
        assert mesh.euler_characteristic == 0, f"{name} has chi={mesh.euler_characteristic}, expected 0 for genus 1"


def test_mesh_rejects_bad_input_and_flags_degeneracy() -> None:
    """A mesh that cannot be a solid must say so at construction or on ``validate``."""
    triangle = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])

    with pytest.raises(MeshValidationError):
        Mesh(vertices=triangle, faces=np.array([[0, 1, 3]])).validate()  # index out of range

    with pytest.raises(MeshValidationError):
        Mesh(vertices=triangle, faces=np.array([[0, 1, 1]])).validate()  # repeated corner

    collinear = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
    with pytest.raises(MeshValidationError):
        Mesh(vertices=collinear, faces=np.array([[0, 1, 2]])).validate()  # zero area

    open_sheet = Mesh(vertices=triangle, faces=np.array([[0, 1, 2]]))
    assert not open_sheet.is_closed
    assert open_sheet.boundary_edge_count == 3

    with pytest.raises(ValueError, match="segments"):
        cylinder(radius=1.0, height=1.0, segments=2)
    with pytest.raises(ValueError):
        cylinder(radius=0.0, height=1.0, segments=8)


def test_mesh_transforms_preserve_volume_and_orientation() -> None:
    """Rigid motions must not change volume; flipping must negate it exactly.

    Orientation is the invariant that makes ``volume()`` meaningful: a mesh whose winding has been
    inverted reports a negative volume, which is precisely how the shell construction in
    :mod:`msr_em.cad.geometry` subtracts an inner surface from an outer one.
    """
    mesh = cylinder(radius=1.0, height=2.0, segments=24)
    reference = mesh.volume()

    moved = mesh.translate(np.array([10.0, -4.0, 2.5]))
    assert moved.volume() == pytest.approx(reference, rel=1.0e-12)
    assert moved.bounds.center == pytest.approx(np.array([10.0, -4.0, 2.5]))

    spun = mesh.rotate(np.array([1.0, 1.0, 0.0]), 0.7)
    assert spun.volume() == pytest.approx(reference, rel=1.0e-12)
    assert spun.is_closed

    assert mesh.flipped().volume() == pytest.approx(-reference, rel=1.0e-12)
    assert mesh.scale(2.0).volume() == pytest.approx(reference * 8.0, rel=1.0e-12)


def test_merged_meshes_keep_closure_and_sum_volumes() -> None:
    """Concatenation must preserve watertightness and add volumes, and chi must scale with shell count."""
    left = cylinder(radius=1.0, height=1.0, segments=16).translate(np.array([-3.0, 0.0, 0.0]))
    right = sphere(radius=0.8, segments=16).translate(np.array([3.0, 0.0, 0.0]))
    merged = left.merge(right)

    assert merged.is_closed
    assert merged.shell_count() == 2
    assert merged.euler_characteristic == 4, "two disjoint genus-0 shells give chi = 2 + 2"
    assert merged.volume() == pytest.approx(left.volume() + right.volume(), rel=1.0e-12)
    assert merged.face_count == left.face_count + right.face_count
    assert merged.bounds.minimum[0] == pytest.approx(-4.0)
    assert merged.bounds.maximum[0] == pytest.approx(3.8)


def test_pipe_along_path_follows_its_centreline() -> None:
    """A swept pipe must have the length, volume and endpoints of the path it was given.

    The vertical second leg is the case that breaks a fixed-up-vector frame: the sweep uses parallel
    transport specifically so a riser does not produce a collapsed or twisted section.
    """
    radius = 0.25
    area = math.pi * radius**2

    straight = pipe_along_path(np.array([[0.0, 0.0, 0.0], [7.0, 0.0, 0.0]]), radius=radius, segments=256)
    assert straight.is_closed
    # 1e-3 rather than machine precision because the section is an inscribed 256-gon, not a circle.
    assert straight.volume() == pytest.approx(7.0 * area, rel=1.0e-3), "a straight sweep is length times section area"

    bent = pipe_along_path(np.array([[0.0, 0.0, 0.0], [4.0, 0.0, 0.0], [4.0, 0.0, 3.0]]), radius=radius, segments=64)
    assert bent.is_closed
    assert bent.euler_characteristic == 2
    # The joint is mitred by placing a *circular* section in the bisecting plane, which pinches a
    # 90-degree elbow rather than filling it, so the swept volume is strictly below length times area.
    # Asserting the deficit is bounded rather than asserting equality is the honest test: the geometry
    # really is short of material at sharp corners, and pretending otherwise would hide it.
    assert bent.volume() < 7.0 * area
    assert bent.volume() > 5.5 * area, f"corner deficit is larger than expected: {bent.volume() / area:.3f} effective metres"

    # What must be exact is where the pipe starts and ends, because that is what makes it a connection.
    assert bent.vertices[-2] == pytest.approx(np.array([0.0, 0.0, 0.0]), abs=1.0e-12)
    assert bent.vertices[-1] == pytest.approx(np.array([4.0, 0.0, 3.0]), abs=1.0e-12)
    assert bent.bounds.maximum[2] == pytest.approx(3.0, abs=1.0e-9)

    with pytest.raises(ValueError):
        pipe_along_path(np.array([[0.0, 0.0, 0.0]]), radius=0.1, segments=8)


def test_bounding_box_union_and_emptiness() -> None:
    """``BoundingBox`` must have a representable empty state that unions as an identity."""
    empty = BoundingBox()
    assert empty.is_empty
    assert empty.volume == 0.0

    first = BoundingBox.of_points(np.array([[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]]))
    assert first.size == pytest.approx(np.array([1.0, 2.0, 3.0]))
    assert first.volume == pytest.approx(6.0)
    assert empty.merge(first).minimum == pytest.approx(first.minimum)

    second = BoundingBox.of_points(np.array([[-1.0, 0.0, 5.0]]))
    combined = BoundingBox.union([empty, first, second])
    assert combined.minimum == pytest.approx(np.array([-1.0, 0.0, 0.0]))
    assert combined.maximum == pytest.approx(np.array([1.0, 2.0, 5.0]))


# --------------------------------------------------------------------------------------------- #
# geometry: dimensions come from the design, and say so
# --------------------------------------------------------------------------------------------- #


def test_wall_thickness_makes_a_shell_not_a_slug(default_package: PlantDesignPackage) -> None:
    """A vessel's material volume must be a small fraction of the envelope it occupies.

    ``cad_viz`` draws a reactor vessel as a solid cylinder, which over-reports its steel mass by
    roughly the ratio of diameter to wall thickness -- two orders of magnitude here. The shell is built
    by merging an inverted inner surface inside the outer one, so ``material_volume_m3`` is exactly
    ``V_outer - V_inner`` and the result is still watertight.
    """
    vessel = next(spec for spec in default_package.components if spec.kind == "reactor_vessel")
    geometry = build_component_geometry(vessel, segments=48)

    assert geometry.wall_thickness_m > 0.0
    material = geometry.material_volume_m3()
    envelope = geometry.envelope_volume_m3()
    assert 0.0 < material < envelope, "a shell cannot hold more material than its envelope"
    assert material / envelope < 0.1, f"material fraction {material / envelope:.3f} looks like a solid slug, not a shell"
    assert geometry.mesh().is_closed, f"vessel shell is not watertight: {geometry.mesh().problems()}"

    thick = ComponentGeometryBuilder(
        segments=48,
        assumptions=SizingAssumptions(minimum_wall_thickness_m=0.05),
    ).build(vessel)
    assert thick.wall_thickness_m > geometry.wall_thickness_m
    assert thick.material_volume_m3() > material, "a thicker wall must contain more material"


def test_dimensions_are_derived_from_the_component_spec(default_package: PlantDesignPackage) -> None:
    """Bore and internal volume must follow the spec's flow rate, not a hardcoded constant.

    Continuity gives ``d = sqrt(4 m_dot / (pi rho v))``, so doubling ``nominal_flow_kg_s`` at fixed
    velocity must scale the bore by ``sqrt(2)`` and the residence volume linearly. That is the
    property ``radius = 2.0 if kind == "reactor_vessel" else 1.1`` violates.
    """
    vessel = next(spec for spec in default_package.components if spec.kind == "reactor_vessel")
    assert vessel.nominal_flow_kg_s is not None

    base = build_component_geometry(vessel, segments=12)
    doubled = build_component_geometry(vessel.model_copy(update={"nominal_flow_kg_s": vessel.nominal_flow_kg_s * 2.0}), segments=12)

    assert doubled.dimensions["nozzle_bore_m"] == pytest.approx(base.dimensions["nozzle_bore_m"] * math.sqrt(2.0), rel=1.0e-9)
    assert doubled.dimensions["internal_volume_m3"] == pytest.approx(base.dimensions["internal_volume_m3"] * 2.0, rel=1.0e-9)
    assert "nominal_flow_kg_s" in base.dimension_basis["nozzle_bore_m"]

    # Pressure drives wall thickness through the thin-wall hoop-stress relation.
    assert vessel.design_pressure_bar_g is not None
    high = build_component_geometry(vessel.model_copy(update={"design_pressure_bar_g": 200.0}), segments=12)
    assert high.wall_thickness_m > base.wall_thickness_m
    assert "design_pressure_bar_g" in high.dimension_basis["wall_thickness_m"]


def test_every_dimension_has_a_basis_and_assumptions_are_labelled(default_package: PlantDesignPackage) -> None:
    """No dimension may exist without provenance, and a guess must be visibly a guess.

    The repository rule is that a number nobody can trace is worse than an admitted gap, so the
    ``assumed_`` prefix mirrors the ``method: legacy_value_pending_...`` convention in
    ``properties/data/salts.yaml``. This test enforces both halves: total coverage, and honest labelling.
    """
    total = 0
    assumed = 0
    for spec in default_package.components:
        geometry = build_component_geometry(spec, segments=8)
        geometry.check_basis_complete()  # raises if any dimension lacks a basis
        assert set(geometry.dimension_basis) >= set(geometry.dimensions)
        for key, basis in geometry.dimension_basis.items():
            assert basis, f"{geometry.tag}.{key} has an empty basis string"
            is_assumed = key in geometry.assumed_dimensions
            assert is_assumed == basis.startswith("assumed_"), f"{geometry.tag}.{key} basis {basis!r} disagrees with its classification"
        total += len(geometry.dimensions)
        assumed += len(geometry.assumed_dimensions)

    assert total > 0
    assert assumed > 0, "claiming zero assumptions across a whole plant would not be credible"
    assert assumed < total, "at least some dimensions must come from the design"


def test_geometry_builds_for_every_component_kind(default_package: PlantDesignPackage) -> None:
    """Every kind the synthesiser emits must produce a valid, watertight, non-trivial solid."""
    kinds = {spec.kind for spec in default_package.components}
    assert len(kinds) >= 10, "the default package should exercise a wide range of component kinds"

    for spec in default_package.components:
        geometry = build_component_geometry(spec, segments=10)
        assert geometry.solids, f"{spec.tag} produced no solids"
        mesh = geometry.mesh()
        mesh.validate()
        assert mesh.is_closed, f"{spec.tag} ({spec.kind}) is not watertight: {mesh.problems()}"
        assert mesh.volume() > 0.0, f"{spec.tag} has non-positive volume, so its winding is inverted"
        assert geometry.bounds.diagonal > 0.1, f"{spec.tag} is implausibly small"
        assert geometry.bounds.minimum[2] >= -1.0e-9, f"{spec.tag} extends below grade in its local frame"


def test_ports_are_on_the_body_and_point_outward(default_package: PlantDesignPackage) -> None:
    """Nozzles must sit on the component's envelope with unit outward directions and a real bore."""
    for spec in default_package.components:
        geometry = build_component_geometry(spec, segments=10)
        assert geometry.ports, f"{spec.tag} has no ports, so nothing can be connected to it"
        bounds = geometry.bounds
        for port in geometry.ports:
            assert np.linalg.norm(port.direction) == pytest.approx(1.0, rel=1.0e-9), (
                f"{spec.tag}.{port.name} direction is not a unit vector"
            )
            assert port.diameter_m > 0.0
            assert port.radius_m == pytest.approx(port.diameter_m / 2.0)
            slack = max(port.diameter_m, 0.1)
            assert np.all(port.position >= bounds.minimum - slack), f"{spec.tag}.{port.name} is outside the envelope"
            assert np.all(port.position <= bounds.maximum + slack), f"{spec.tag}.{port.name} is outside the envelope"
        names = [port.name for port in geometry.ports]
        assert len(names) == len(set(names)), f"{spec.tag} has duplicate port names"
        assert geometry.port(names[0]) is geometry.ports[0]
        with pytest.raises(KeyError):
            geometry.port("no_such_nozzle")


def test_placing_a_geometry_moves_solids_and_ports_together(default_package: PlantDesignPackage) -> None:
    """A placed component's ports must follow its solids exactly, or the pipe will not land on the nozzle."""
    spec = next(item for item in default_package.components if item.kind == "primary_pump")
    geometry = build_component_geometry(spec, segments=12)
    offset = np.array([12.0, -5.0, 0.0])
    placed = geometry.placed(offset, yaw_rad=math.pi / 3.0)

    assert placed.mesh().volume() == pytest.approx(geometry.mesh().volume(), rel=1.0e-9)
    assert placed.bounds.center[:2] == pytest.approx(geometry.bounds.center[:2] + offset[:2], abs=1.0e-6)
    assert placed.bounds.minimum[2] == pytest.approx(geometry.bounds.minimum[2], abs=1.0e-9), "yaw must not change elevation"

    for original, moved in zip(geometry.ports, placed.ports, strict=True):
        assert moved.name == original.name
        # Yaw is a rotation about z, so the radial distance from the component axis is preserved.
        assert np.linalg.norm(moved.position[:2] - offset[:2]) == pytest.approx(np.linalg.norm(original.position[:2]), abs=1.0e-9)
        assert moved.position[2] == pytest.approx(original.position[2], abs=1.0e-9)
        assert np.linalg.norm(moved.direction) == pytest.approx(1.0, rel=1.0e-9)


# --------------------------------------------------------------------------------------------- #
# assembly: the loop is in flow order and the pipe actually connects
# --------------------------------------------------------------------------------------------- #


def test_assembly_builds_from_the_default_package(assembly: PlantAssembly, default_package: PlantDesignPackage) -> None:
    """Every component in the package must appear exactly once in the assembly, placed and valid."""
    assert assembly.variant_id == default_package.variant_id
    assert assembly.component_count == len(default_package.components)
    assert len(assembly) == assembly.component_count
    assert assembly.segments == TEST_SEGMENTS

    tags = [placed.tag for placed in assembly]
    assert sorted(tags) == sorted(spec.tag for spec in default_package.components)
    assert len(tags) == len(set(tags))

    for spec in default_package.components:
        placed = assembly.component(spec.tag)
        assert placed.geometry.kind == spec.kind
        assert placed.geometry.system_id == spec.system_id
    with pytest.raises(KeyError):
        assembly.component("NOT-A-TAG")

    total = assembly.total_mesh()
    assert total.is_closed, f"the fused plant mesh is not watertight: {total.problems()}"
    assert total.volume() > 0.0
    assert assembly.total_material_volume_m3() > 0.0
    assert assembly.bounding_box.diagonal > 10.0, "a whole plant should span tens of metres"
    drain = next(p.geometry for p in assembly if p.geometry.kind == "drain_tank")
    reactor = next(p.geometry for p in assembly if p.geometry.kind == "reactor_vessel")
    assert drain.bounds.maximum[2] < reactor.bounds.minimum[2], "the drain tank cell must be below the reactor"

    by_system = assembly.by_system()
    assert set(by_system) == {spec.system_id for spec in default_package.components}
    assert sum(len(group) for group in by_system.values()) == assembly.component_count


def test_primary_loop_is_laid_out_in_flow_order(assembly: PlantAssembly, default_package: PlantDesignPackage) -> None:
    """Primary-loop ordering and physical connections follow the process topology."""
    from msr_em.topology import TopologyBuilder

    expected = [spec.tag for spec in TopologyBuilder(default_package).build().primary_loop_flow_order()]
    assert expected, "the default package should have a recoverable primary loop"
    assert list(assembly.primary_loop_order) == expected

    on_loop = [placed for placed in assembly if placed.on_primary_loop]
    assert [placed.tag for placed in on_loop] == expected
    assert [placed.flow_index for placed in on_loop] == list(range(len(expected)))

    # Every consecutive process pair must have a physical routed connection.
    pairs = {(run.source_tag, run.target_tag) for run in assembly.pipe_runs}
    assert all((tag, expected[(i + 1) % len(expected)]) in pairs for i, tag in enumerate(expected))

    for placed in assembly:
        if not placed.on_primary_loop:
            assert placed.flow_index is None


def test_pipe_runs_connect_the_ports_they_claim(assembly: PlantAssembly, default_package: PlantDesignPackage) -> None:
    """Each routed run must begin exactly on its source nozzle and end exactly on its target nozzle.

    This is the test a centroid-to-centroid ``Scatter3d`` line cannot pass. ``abs=0.0`` is deliberate:
    the router writes the port positions into the polyline endpoints verbatim, so any discrepancy at all
    means the geometry and the connectivity have diverged.
    """
    routed = {run.interface_tag for run in assembly.pipe_runs}
    unrouted = {item.interface_tag for item in assembly.unrouted_interfaces}
    assert routed | unrouted == {interface.tag for interface in default_package.interfaces}
    assert not (routed & unrouted)
    assert assembly.pipe_run_count == len(routed)

    for run in assembly.pipe_runs:
        source = assembly.component(run.source_tag).geometry.port(run.source_port)
        target = assembly.component(run.target_tag).geometry.port(run.target_port)
        assert run.path[0] == pytest.approx(source.position, abs=0.0), f"{run.interface_tag} does not start on {run.source_tag}"
        assert run.path[-1] == pytest.approx(target.position, abs=0.0), f"{run.interface_tag} does not end on {run.target_tag}"
        assert run.start == pytest.approx(source.position, abs=0.0)
        assert run.end == pytest.approx(target.position, abs=0.0)

        assert run.bore_m > 0.0
        assert run.bore_m <= min(source.diameter_m, target.diameter_m) + 1.0e-12
        assert run.centreline_length_m > 0.0
        assert run.mesh.is_closed, f"{run.interface_tag} pipe solid is not watertight"
        assert assembly.pipe_run(run.interface_tag) is run

    for item in assembly.unrouted_interfaces:
        assert item.reason, "an unrouted interface must say why it could not be routed"


def test_layout_reacts_to_clearance_and_tessellation(default_package: PlantDesignPackage) -> None:
    """Clearances must change the layout and ``segments`` must change the mesh, not the structure.

    Two independent knobs, checked to be independent: spacing affects positions only, tessellation
    affects face counts only. If ``segments`` were hardcoded the second half of this test would be
    impossible to write.
    """
    from msr_em.cad import LayoutOptions

    coarse = PlantAssembly.from_package(default_package, segments=6)
    fine = PlantAssembly.from_package(default_package, segments=24)
    assert fine.total_mesh().face_count > coarse.total_mesh().face_count * 2
    assert fine.component_count == coarse.component_count
    assert list(fine.primary_loop_order) == list(coarse.primary_loop_order)
    assert fine.total_mesh().is_closed and coarse.total_mesh().is_closed

    spread = PlantAssembly.from_package(
        default_package,
        segments=6,
        layout=LayoutOptions(loop_clearance_m=20.0, minimum_loop_radius_m=30.0, ring_pitch_m=30.0),
    )
    assert spread.bounding_box.diagonal > coarse.bounding_box.diagonal
    assert spread.component_count == coarse.component_count


def test_component_envelope_clearances_are_reproducible(assembly: PlantAssembly) -> None:
    """The CAD review lists every equipment pair in a stable order."""
    from msr_em.cad.primitives import BoundingBox

    left = BoundingBox(np.array([0.0, 0.0, 0.0]), np.array([1.0, 1.0, 1.0]))
    right = BoundingBox(np.array([4.0, 5.0, 0.0]), np.array([5.0, 6.0, 1.0]))
    touching = BoundingBox(np.array([1.0, 0.0, 0.0]), np.array([2.0, 1.0, 1.0]))
    assert left.clearance_to(right) == pytest.approx(5.0)
    assert not left.intersects(right)
    assert left.clearance_to(touching) == 0.0
    assert left.intersects(touching)
    with pytest.raises(ValueError):
        left.clearance_to(BoundingBox())

    rows = assembly.component_envelope_clearances()
    independent = sum(p.parent_tag is None for p in assembly)
    assert len(rows) == independent * (independent - 1) // 2
    assert rows == tuple(sorted(rows, key=lambda row: (row[2], row[0], row[1])))
    assert all(gap >= 0.0 for _, _, gap in rows)


def test_sizing_assumptions_are_validated_and_effective(default_package: PlantDesignPackage) -> None:
    """The assumption record must reject impossible values and must actually drive the geometry."""
    with pytest.raises(ValueError):
        SizingAssumptions(salt_velocity_m_s=0.0)
    with pytest.raises(ValueError):
        SizingAssumptions(vessel_aspect_ratio=-1.0)
    with pytest.raises(ValueError):
        SizingAssumptions(allowable_stress_mpa=0.0)

    vessel = next(spec for spec in default_package.components if spec.kind == "reactor_vessel")
    slow = ComponentGeometryBuilder(segments=10, assumptions=SizingAssumptions(salt_velocity_m_s=1.0)).build(vessel)
    fast = ComponentGeometryBuilder(segments=10, assumptions=SizingAssumptions(salt_velocity_m_s=9.0)).build(vessel)
    # Continuity again: three times the velocity is a bore smaller by sqrt(3).
    assert slow.dimensions["nozzle_bore_m"] == pytest.approx(fast.dimensions["nozzle_bore_m"] * 3.0, rel=1.0e-9)

    long_hold = ComponentGeometryBuilder(segments=10, assumptions=SizingAssumptions(vessel_residence_time_s=8.0)).build(vessel)
    base = ComponentGeometryBuilder(segments=10, assumptions=SizingAssumptions(vessel_residence_time_s=4.0)).build(vessel)
    assert long_hold.dimensions["internal_volume_m3"] == pytest.approx(base.dimensions["internal_volume_m3"] * 2.0, rel=1.0e-9)
    assert DEFAULT_SEGMENTS >= 3


# --------------------------------------------------------------------------------------------- #
# STL export
# --------------------------------------------------------------------------------------------- #


def test_binary_stl_round_trips(tmp_path: Path) -> None:
    """Write a binary STL, read it back, and get the same triangles, bounds and volume.

    The read is a real parse of the bytes on disk, not a re-query of the writer, so this checks the
    encoding rather than the writer's self-consistency. Welding on import is what restores
    watertightness: STL stores every triangle's vertices independently, so an unwelded re-import of a
    closed solid has three times the vertices and no shared edges at all.
    """
    mesh = cylinder(radius=1.25, height=3.5, segments=40).translate(np.array([5.0, -2.0, 1.0]))
    target = tmp_path / "nested" / "cyl.stl"
    result = write_binary_stl(mesh, target, comment="round trip")

    assert result.is_binary
    assert result.triangle_count == mesh.face_count
    assert result.byte_count == result.expected_binary_byte_count
    assert result.byte_count == BINARY_HEADER_BYTES + 4 + BINARY_TRIANGLE_BYTES * mesh.face_count
    assert result.dropped_degenerate_faces == 0
    assert target.is_file()

    restored = read_binary_stl(target)
    assert restored.face_count == mesh.face_count
    assert restored.vertex_count == mesh.vertex_count, "welding on import must recover the shared vertices"
    assert restored.is_closed, "a watertight solid must survive the round trip once welded"
    assert restored.euler_characteristic == mesh.euler_characteristic
    assert restored.volume() == pytest.approx(mesh.volume(), rel=1.0e-6)
    assert restored.bounds.minimum == pytest.approx(mesh.bounds.minimum, abs=1.0e-5)
    assert restored.bounds.maximum == pytest.approx(mesh.bounds.maximum, abs=1.0e-5)
    assert bounds_of_binary_stl(target).size == pytest.approx(mesh.bounds.size, abs=1.0e-5)

    unwelded = read_binary_stl(target, weld=False)
    assert unwelded.vertex_count == 3 * mesh.face_count
    assert not unwelded.is_closed


def test_binary_stl_byte_layout_matches_the_specification() -> None:
    """Parse the header and the first facet by hand and check every field against the format.

    Byte-level assertions rather than a library round trip, because the failure this guards against is
    a writer that is internally consistent and externally unreadable: a native-endian dtype on a
    big-endian host, or a header that begins ``solid`` and makes readers sniff the file as ASCII.
    """
    mesh = box(length=2.0, width=2.0, height=2.0)
    payload, dropped = binary_stl_bytes(mesh, comment="layout check")
    assert dropped == 0

    header = payload[:BINARY_HEADER_BYTES]
    assert len(header) == BINARY_HEADER_BYTES
    assert not header[:5].lower().startswith(b"solid"), "a binary header starting with 'solid' is read as ASCII"
    assert b"units=metre" in header, "STL cannot declare its unit, so the header must"

    (count,) = struct.unpack_from("<I", payload, BINARY_HEADER_BYTES)
    assert count == mesh.face_count
    assert len(payload) == BINARY_HEADER_BYTES + 4 + BINARY_TRIANGLE_BYTES * count

    offset = BINARY_HEADER_BYTES + 4
    fields = struct.unpack_from("<12fH", payload, offset)
    normal = np.array(fields[0:3])
    corners = np.array(fields[3:12]).reshape(3, 3)
    assert fields[12] == 0, "the attribute byte count must be zero"
    assert np.linalg.norm(normal) == pytest.approx(1.0, rel=1.0e-6)

    winding = np.cross(corners[1] - corners[0], corners[2] - corners[0])
    winding /= np.linalg.norm(winding)
    assert float(np.dot(normal, winding)) == pytest.approx(1.0, abs=1.0e-5), "stored normal must agree with vertex winding"
    for corner in corners:
        assert np.all(np.abs(corner) <= 1.0 + 1.0e-6), "box corners must lie on the +/-1 m envelope"


def test_stl_normals_agree_with_winding_and_ascii_matches_binary(tmp_path: Path) -> None:
    """Stored normals must never contradict the winding, and the two encodings must agree in content."""
    mesh = sphere(radius=0.9, segments=20)
    binary_path = tmp_path / "sph.stl"
    write_binary_stl(mesh, binary_path)
    assert normal_winding_disagreements(binary_path) == 0

    ascii_path = tmp_path / "sph_ascii.stl"
    ascii_result = write_ascii_stl(mesh, ascii_path, name="sphere")
    text = ascii_path.read_text(encoding="utf-8")

    assert text.startswith("solid sphere")
    assert text.rstrip().endswith("endsolid sphere")
    assert "units=metre" in text
    assert text.count("facet normal") == mesh.face_count
    assert text.count("outer loop") == mesh.face_count
    assert text.count("vertex ") == 3 * mesh.face_count
    assert ascii_result.triangle_count == mesh.face_count
    assert not ascii_result.is_binary
    assert ascii_result.byte_count > binary_path.stat().st_size, "ASCII STL is always the larger encoding"

    standalone, _ = ascii_stl_text(mesh, name="sphere")
    assert standalone == text


def test_stl_reader_rejects_malformed_input(tmp_path: Path) -> None:
    """A truncated, mis-counted or ASCII file must raise rather than yield a partial mesh."""
    good = tmp_path / "good.stl"
    write_binary_stl(cylinder(radius=1.0, height=1.0, segments=8), good)
    payload = good.read_bytes()

    short = tmp_path / "short.stl"
    short.write_bytes(payload[:40])
    with pytest.raises(StlFormatError, match="preamble"):
        read_binary_stl(short)

    truncated = tmp_path / "truncated.stl"
    truncated.write_bytes(payload[:-20])
    with pytest.raises(StlFormatError, match="declares"):
        read_binary_stl(truncated)

    ascii_path = tmp_path / "ascii.stl"
    write_ascii_stl(cylinder(radius=1.0, height=1.0, segments=8), ascii_path)
    with pytest.raises(StlFormatError, match="ASCII"):
        read_binary_stl(ascii_path)


def test_assembly_stl_export_fuses_the_plant(assembly: PlantAssembly, tmp_path: Path) -> None:
    """The whole plant exports as one STL solid; the fusion is real and is the reason STEP exists."""
    target = tmp_path / "plant.stl"
    result = write_assembly_stl(assembly, target)

    assert result.triangle_count == assembly.total_mesh().face_count
    assert result.byte_count == result.expected_binary_byte_count
    assert normal_winding_disagreements(target) == 0

    assert assembly.total_mesh().is_closed, "the unwelded fused mesh keeps each shell's vertices distinct"

    restored = read_binary_stl(target)
    assert restored.bounds.size == pytest.approx(assembly.bounding_box.size, abs=1.0e-3)
    # No component or interface tag survives; that information is simply not expressible in STL.
    assert assembly.variant_id not in target.read_bytes()[BINARY_HEADER_BYTES:].decode("latin-1")

    # The re-imported plant has no holes but is not manifold, and the reason is worth naming rather
    # than papering over: several interfaces share a nozzle, so two pipe runs have their end-cap centre
    # vertex at exactly the same point. Welding on import fuses those vertices, and edges radiating from
    # them are then used by four faces instead of two. Every individual shell is still watertight; it is
    # the *fusion* that is non-manifold, which is one more reason STL is not the real deliverable here.
    assert restored.boundary_edge_count == 0, "no holes: the fused surface is still closed"
    if assembly.shared_nozzle_count > 0:
        assert restored.non_manifold_edge_count > 0
        assert not restored.is_closed

    ascii_result = write_assembly_stl(assembly, tmp_path / "plant_ascii.stl", ascii_encoding=True)
    assert not ascii_result.is_binary
    assert ascii_result.triangle_count == result.triangle_count


# --------------------------------------------------------------------------------------------- #
# STEP export
# --------------------------------------------------------------------------------------------- #


def test_step_file_envelope_is_well_formed() -> None:
    """The emitted file must be a valid ISO 10303-21 exchange structure declaring the AP242 schema."""
    text = mesh_step_text(cylinder(radius=1.0, height=2.0, segments=12), name="TEST_CYL", description="a test cylinder")
    lines = [line for line in text.splitlines() if line.strip()]

    assert lines[0] == "ISO-10303-21;"
    assert lines[1] == "HEADER;"
    assert lines[-1] == "END-ISO-10303-21;"
    assert lines[-2] == "ENDSEC;"
    assert text.count("ENDSEC;") == 2, "one ENDSEC for HEADER and one for DATA"
    assert "\nDATA;\n" in text

    assert "FILE_DESCRIPTION(" in text
    assert "FILE_NAME(" in text
    assert f"FILE_SCHEMA(('{SCHEMA_NAME}'))" in text
    assert "faceted planar B-rep" in text, "the file must admit that its surfaces are facets"
    assert str(CITATIONS[STEP_CITATION]) in text, "the header must cite the standard it claims to implement"
    assert ".METRE." in text, "the length unit must be declared, since STL's inability to do so is the point"

    header = text[: text.index("DATA;")]
    assert "+00:00" in header, "the timestamp must carry an explicit UTC offset"


def test_step_file_is_referentially_closed() -> None:
    """Every ``#n`` referenced must be defined, and no id may be defined twice.

    This is the property that makes the file loadable at all: a single dangling reference makes a
    conforming reader reject the whole DATA section. The entity ids come from one monotonic counter and
    a reference can only be obtained by first appending the entity, so closure is structural -- but it
    is asserted here by re-parsing the text rather than trusting that argument.
    """
    text = mesh_step_text(sphere(radius=1.0, segments=10), name="TEST_SPHERE")
    report = validate_step_text(text)

    assert report.is_valid, report.failure_summary()
    assert report.dangling_references == ()
    assert report.duplicate_ids == ()
    assert report.missing_keywords == ()
    assert report.entity_count > 100
    assert report.reference_count > 0
    # Only genuine roots may go unreferenced: the protocol definition and the shape definition link.
    assert len(report.unreferenced_ids) <= 2, f"unexpected orphan entities: {report.unreferenced_ids}"

    ids = sorted(int(match) for match in re.findall(r"^#(\d+) = ", text, flags=re.MULTILINE))
    assert ids == list(range(1, len(ids) + 1)), "entity ids must be a gapless run from 1"


def test_step_validator_detects_corruption() -> None:
    """The validator must fail files that are actually broken, or it proves nothing about good ones."""
    text = mesh_step_text(box(length=1.0, width=1.0, height=1.0), name="TEST_BOX")
    assert validate_step_text(text).is_valid

    dangling = text.replace("DATA;\n", "DATA;\n#999999 = CARTESIAN_POINT('',(0.,0.,0.));\n#1000000 = PLANE('',#888888);\n")
    report = validate_step_text(dangling)
    assert not report.is_valid
    assert 888888 in report.dangling_references
    assert "dangling" in report.failure_summary()

    first = re.search(r"^#(\d+) = (.+);$", text, flags=re.MULTILINE)
    assert first is not None
    duplicated = text.replace("DATA;\n", f"DATA;\n#{first.group(1)} = {first.group(2)};\n")
    assert not validate_step_text(duplicated).is_valid
    assert int(first.group(1)) in validate_step_text(duplicated).duplicate_ids

    assert not validate_step_text(text.replace("END-ISO-10303-21;", "")).is_valid
    assert not validate_step_text(text.replace("FILE_SCHEMA(", "FILE_SKEEMA(")).is_valid
    assert "missing envelope keywords" in validate_step_text(text.replace("HEADER;", "")).failure_summary()


def test_step_quoting_survives_hostile_component_text() -> None:
    """Apostrophes and semicolons in user-authored text must not break the file.

    Component names and descriptions come from the scope, which a user writes. A bare apostrophe would
    terminate a STEP string literal early and a semicolon would split an instance, either of which makes
    the file unparseable in a way that looks like a geometry bug.
    """
    text = mesh_step_text(box(length=1.0, width=1.0, height=1.0), name="it's a box; really", description="o'clock; #42 & ###")
    report = validate_step_text(text)

    assert report.is_valid, report.failure_summary()
    assert report.dangling_references == (), "a '#' inside a quoted string must not be read as a reference"
    assert "'it''s a box; really'" in text, "apostrophes must be doubled, per ISO 10303-21"


def test_assembly_step_export_preserves_component_structure(assembly: PlantAssembly, tmp_path: Path) -> None:
    """The STEP file must carry one product per named solid under one assembly product, tags intact.

    This is the capability STL does not have and the reason this module is the important half of the
    export story: a reader gets the reactor vessel as a named product, not as an anonymous subset of a
    fused triangle soup.
    """
    target = tmp_path / "out" / "plant.stp"
    result = write_assembly_step(assembly, target)

    assert target.is_file()
    assert result.validation.is_valid, result.validation.failure_summary()
    assert result.solid_count == len(assembly.iter_solids())
    assert result.triangle_count == sum(int(mesh.face_count) for _, _, mesh in assembly.iter_solids())
    assert result.entity_count > result.triangle_count, "each facet needs several entities"

    text = target.read_text(encoding="utf-8")
    assert validate_step_text(text).is_valid
    assert text.count("MANIFOLD_SOLID_BREP(") == result.solid_count
    assert text.count("CLOSED_SHELL(") == result.solid_count
    assert text.count("ADVANCED_FACE(") == result.triangle_count
    assert text.count("POLY_LOOP(") == result.triangle_count
    # One PRODUCT per solid plus one for the top-level assembly, linked by one occurrence per solid.
    assert text.count("\nPRODUCT(") + text.count(" PRODUCT(") == result.solid_count + 1
    assert text.count("NEXT_ASSEMBLY_USAGE_OCCURRENCE(") == result.solid_count
    assert text.count("CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(") == result.solid_count

    for tag in ("R-100", "P-401", "E-401"):
        assert f"'{tag}_" in text, f"component tag {tag} did not survive into the STEP file"

    # The text helper and the written file must agree on counts; only the write timestamp differs.
    standalone, entity_count, solid_count = assembly_step_text(assembly)
    assert entity_count == result.entity_count
    assert solid_count == result.solid_count
    assert validate_step_text(standalone).is_valid


def test_step_export_refuses_geometry_it_cannot_represent(assembly: PlantAssembly, tmp_path: Path) -> None:
    """A solid with no usable faces must raise, not silently produce an empty CLOSED_SHELL."""
    collinear = Mesh(vertices=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]]), faces=np.array([[0, 1, 2]]))
    with pytest.raises(StepValidationError, match="non-degenerate"):
        mesh_step_text(collinear, name="DEGENERATE")

    nan_mesh = Mesh(vertices=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, float("nan"), 0.0]]), faces=np.array([[0, 1, 2]]))
    with pytest.raises(StepValidationError):
        mesh_step_text(nan_mesh, name="NOT_FINITE")


def test_dimension_report_accompanies_the_geometry(assembly: PlantAssembly) -> None:
    """The provenance the B-rep cannot carry must be emitted as text alongside it.

    A facet has no memory of why its coordinate is what it is. The report is where "this diameter came
    from the flow rate and the FLiBe density" lives, and where the assumption count is stated plainly
    instead of being left for a reader to discover.
    """
    report = assembly_dimension_report(assembly)

    assert assembly.variant_id in report
    assert str(CITATIONS[STEP_CITATION]) in report
    assert "faceted planar B-rep" in report
    assert f"{assembly.assumed_dimension_count()} of {assembly.dimension_count()} dimensions are assumptions" in report
    assert report.count("assumed_") >= assembly.assumed_dimension_count()

    for placed in assembly:
        assert placed.tag in report
        for key in placed.geometry.dimensions:
            assert key in report
    assert "[primary loop]" in report
    assert any("derived_from_nominal_flow_kg_s" in line for line in report.splitlines())
