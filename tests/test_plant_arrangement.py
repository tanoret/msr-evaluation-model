"""Regression checks for plant layout and model-detail changes."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from msr_em import synthesize_design
from msr_em.cad import LayoutOptions, PlantAssembly
from msr_em.cad.routing import segment_hits_box
from msr_em.cad.viewer import make_plan_figure
from msr_em.cad_viz import make_system_network


@pytest.mark.parametrize("detail", ["minimal", "standard", "detailed", "comprehensive"])
def test_all_component_systems_are_registered_and_network_renders(default_scope, detail):
    package = synthesize_design(default_scope, detail)
    assert {c.system_id for c in package.components} <= {s.system_id for s in package.systems}
    assert make_system_network(package).data


def test_network_preserves_undeclared_system_in_older_package(default_scope):
    package = synthesize_design(default_scope, "detailed")
    legacy = package.model_copy(update={"systems": [s for s in package.systems if s.system_id != "secondary_piping_valves"]})
    figure = make_system_network(legacy)
    assert any("Secondary Piping Valves" in (trace.text or []) for trace in figure.data)


@pytest.fixture(scope="module")
def arranged(default_scope):
    return PlantAssembly.from_package(synthesize_design(default_scope, "standard"), segments=10, layout=LayoutOptions(ring_pitch_m=6))


def test_reactor_parts_stay_with_host_and_do_not_consume_separate_bays(arranged):
    host = arranged.component("R-100")
    for tag in ("R-101", "R-102", "R-106", "M-110", "CR-120", "CR-123"):
        child = arranged.component(tag)
        assert child.parent_tag == host.tag
        assert child.area_id == host.area_id
        assert np.linalg.norm(child.geometry.bounds.center[:2] - host.geometry.bounds.center[:2]) < host.geometry.bounds.size[0]
    independent = {tag for area in arranged.areas for tag in area.equipment_tags}
    assert "R-100" in independent
    assert "R-101" not in independent


def test_bays_contain_their_equipment_and_follow_heat_flow(arranged):
    areas = {a.area_id: a for a in arranged.areas}
    for area in areas.values():
        for tag in area.equipment_tags:
            bounds = arranged.component(tag).geometry.bounds
            assert np.all(bounds.minimum >= area.bounds.minimum - 1e-8)
            assert np.all(bounds.maximum <= area.bounds.maximum + 1e-8)
    for first, second in [("reactor", "primary"), ("primary", "secondary"), ("secondary", "power"), ("power", "rejection")]:
        assert areas[first].bounds.maximum[0] < areas[second].bounds.minimum[0]
    assert arranged.component("D-700").geometry.bounds.maximum[2] < arranged.component("R-100").geometry.bounds.minimum[2]
    assert arranged.structures and all(s.mesh.is_closed for s in arranged.structures)
    assert make_plan_figure(arranged).layout.yaxis.scaleanchor == "x"


def test_pipe_routes_clear_independent_equipment_and_exclude_signal_links(arranged):
    assert arranged.pipe_runs
    assert not any("no clear" in i.reason for i in arranged.unrouted_interfaces)
    for run in arranged.pipe_runs:
        assert not any(s in run.medium for s in ("mechanical", "signal", "electrical"))
        for placed in arranged.components:
            if placed.tag in (run.source_tag, run.target_tag) or placed.parent_tag or placed.geometry.kind == "containment":
                continue
            assert not any(segment_hits_box(p, q, placed.geometry.bounds, run.bore_m / 2) for p, q in pairwise(run.path)), (
                run.interface_tag,
                placed.tag,
            )
        if run.source_port == "drain":
            assert np.all(np.diff(run.path[:, 2]) <= 1e-8)


@pytest.mark.integration
def test_page_switches_all_detail_levels_and_discards_stale_filters():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file("pages/1_Plant_Designer.py", default_timeout=120).run()
    assert not app.exception
    for detail in ("comprehensive", "detailed", "minimal", "standard"):
        app.radio[0].set_value(detail).run()
        assert not app.exception, [x.message for x in app.exception]
        assert app.selectbox(key="cad_component")
        if detail == "detailed":
            app.multiselect(key="cad_systems").set_value(["secondary_piping_valves"]).run()
            assert not app.exception
        if detail == "minimal":
            assert app.multiselect(key="cad_systems").value == []
    assert app.checkbox(key="cad_buildings").value
