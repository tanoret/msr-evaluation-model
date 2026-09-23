"""Geometry, export, and application checks for the CAD workspace."""

from __future__ import annotations

import io
import json
import zipfile

import numpy as np
import pytest

from msr_em.cad import LayoutOptions, PlantAssembly, box, validate_step_text
from msr_em.cad.review import cad_export_files, cad_export_zip, clearance_records
from msr_em.cad.viewer import make_assembly_figure, section_mesh


@pytest.fixture(scope="module")
def cad_assembly(default_package):
    return PlantAssembly.from_package(default_package, segments=12)


def test_section_retains_exact_plane_intersections_and_surface_area():
    mesh = box(1, 1, 1)
    source = mesh.vertices.copy()
    # The unit box extends from z=-0.5 to z=0.5. An open half-height section has
    # bottom area 1 plus four side areas of 0.5, with no artificial top cap.
    section = section_mesh(mesh, 0.0)
    triangles = section.vertices[section.faces]
    area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1).sum() / 2
    assert area == pytest.approx(3.0)
    assert section.vertices[:, 2].max() == pytest.approx(0.0)
    np.testing.assert_array_equal(mesh.vertices, source)
    assert mesh.is_closed


def test_viewer_displays_export_mesh_coordinates_and_filters(cad_assembly):
    placed = cad_assembly.components[0]
    figure = make_assembly_figure(cad_assembly, component_tag=placed.tag, show_pipes=False)
    assert len(figure.data) == len(placed.geometry.solids)
    for trace, solid in zip(figure.data, placed.geometry.solids, strict=True):
        np.testing.assert_array_equal(np.column_stack((trace.x, trace.y, trace.z)), solid.mesh.vertices)
        np.testing.assert_array_equal(np.column_stack((trace.i, trace.j, trace.k)), solid.mesh.faces)
    assert len(make_assembly_figure(cad_assembly, systems=[]).data) == 0


@pytest.mark.parametrize("gap", [2.0, 8.0])
def test_placed_equipment_respects_requested_clearance(default_package, gap):
    assembly = PlantAssembly.from_package(default_package, segments=8, layout=LayoutOptions(loop_clearance_m=gap))
    assert min(row["Envelope gap (m)"] for row in clearance_records(assembly)) >= gap - 1e-9
    containment = next(c.geometry for c in assembly.components if c.geometry.kind == "containment")
    radius = containment.dimensions["inside_radius_m"]
    for placed in assembly.components:
        if placed.geometry.kind != "containment" and placed.area_id in ("reactor", "primary", "drain"):
            assert np.linalg.norm(placed.geometry.mesh().vertices[:, :2] - containment.origin[:2], axis=1).max() < radius


def test_cad_downloads_are_complete_valid_and_reproducible(cad_assembly):
    files = cad_export_files(cad_assembly)
    assert validate_step_text(files["assembly.step"].decode()).is_valid
    manifest = json.loads(files["manifest.json"])
    assert manifest["units"] == "metre"
    assert manifest["components"] == len(cad_assembly.components)
    assert manifest["pipe_runs"] == len(cad_assembly.pipe_runs)
    archive = cad_export_zip(files)
    assert archive == cad_export_zip(files)
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        assert set(bundle.namelist()) == set(files)
        assert bundle.read("assembly.stl") == files["assembly.stl"]


@pytest.mark.integration
def test_plant_designer_exposes_cad_controls_and_downloads():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file("pages/1_Plant_Designer.py", default_timeout=90).run()
    assert not app.exception
    assert app.selectbox(key="cad_component").value == "Whole assembly"
    # Exercise the actual page, including reruns after scope/detail changes.
    app.radio[0].set_value("minimal").run()
    app.selectbox(key="cad_component").set_value("R-100").run()
    app.checkbox(key="cad_section").check().run()
    assert not app.exception
    assert any(item.label == "Section elevation (m)" for item in app.slider)
    app.button(key="cad_prepare_exports").click().run()
    assert not app.exception
    assert {button.label for button in app.get("download_button")} >= {
        "STEP assembly",
        "STL assembly",
        "CAD package with dimensions",
    }
