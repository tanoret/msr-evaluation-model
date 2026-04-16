from __future__ import annotations

import sys
from pathlib import Path

import plotly.graph_objects as go

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from msr_scope_v1 import ScopeV1, build_default_scope
from msr_em import build_step3_default_config, build_step4_default_config, build_variant_profile, run_step3_analysis, run_step4_analysis, synthesize_design
from msr_em.cad_viz import make_blueprint_figure, make_cad_figure, make_controls_sankey, make_instrumentation_heatmap, make_system_network
from msr_em.step3_plotly import figures_for_bundle as step3_figures_for_bundle
from msr_em.step4_plotly import figures_for_bundle as step4_figures_for_bundle
from msr_em.variant_profile import activation_matrix


def _default_scope() -> ScopeV1:
    return ScopeV1.model_validate(build_default_scope())


def test_variant_profile_and_activation_matrix() -> None:
    scope = _default_scope()
    profile = build_variant_profile(scope)
    matrix = activation_matrix(scope)
    assert profile.active_systems
    assert "Flowing-fuel".lower() not in profile.title.lower() or scope.design_variant.fuel_form == "circulating_liquid_fuel"
    assert not matrix.empty
    assert set(matrix.columns) == {"step", "module", "status", "driver"}


def test_cad_and_plotly_figures_build() -> None:
    scope = _default_scope()
    package = synthesize_design(scope)
    blueprint = make_blueprint_figure(package, scope)
    cad = make_cad_figure(package, scope)
    network = make_system_network(package)
    controls = make_controls_sankey(package)
    instruments = make_instrumentation_heatmap(package)
    for figure in [blueprint, cad, network, controls, instruments]:
        assert isinstance(figure, go.Figure)
        assert len(figure.data) >= 1


def test_step3_and_step4_plotly_dashboards_build() -> None:
    scope = _default_scope()
    package = synthesize_design(scope)
    step3_bundle = run_step3_analysis(scope, package, build_step3_default_config(scope))
    step4_bundle = run_step4_analysis(scope, package, build_step4_default_config(scope), step3_bundle=step3_bundle)
    step3_figures = step3_figures_for_bundle(step3_bundle)
    step4_figures = step4_figures_for_bundle(step4_bundle)
    assert {"radial_flux", "transient_dashboard", "chemistry_dashboard"}.issubset(step3_figures)
    assert {"thermal_dashboard", "mechanical_dashboard", "energy_dashboard"}.issubset(step4_figures)
    assert all(isinstance(fig, go.Figure) for fig in step3_figures.values())
    assert all(isinstance(fig, go.Figure) for fig in step4_figures.values())
