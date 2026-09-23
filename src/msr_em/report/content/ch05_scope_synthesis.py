"""Chapter 5. Scope definition and design synthesis from the live default case."""

from __future__ import annotations

from functools import lru_cache

from msr_em.report.document import Chapter, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell
from msr_em.synthesis import synthesize_design
from msr_scope_v1 import ScopeV1, build_default_scope

__all__ = ["chapter"]


@lru_cache(maxsize=1)
def _case():
    scope = ScopeV1.model_validate(build_default_scope())
    return scope, synthesize_design(scope)


def chapter() -> Chapter:
    scope, package = _case()
    variant = scope.design_variant
    out = Chapter("SCOPE DEFINITION AND DESIGN SYNTHESIS")
    out.add(
        Paragraph(
            "The first step in an evaluation is a typed statement of the intended design and the question "
            "the analysis must answer. The scope schema collects that statement. It checks combinations "
            "that would otherwise reach the physics models as inconsistent inputs. The synthesis engine "
            "then builds a plant package from the accepted scope."
        ),
        Heading(2, "The scope record"),
        Paragraph(
            "design specification has eleven top-level sections. They cover decision context, plant variant, "
            "model boundary, operating states, figures of merit, safety basis, evidence, and outputs. "
            "Every selection is serialized to JSON or YAML with its schema version. A reviewer can "
            "therefore reproduce the choices that led to a design package."
        ),
        Table(
            caption="Default scope used for the report calculations.",
            header=[Cell("Input"), Cell("Selected value"), Cell("Role in synthesis")],
            rows=[
                [Cell("Fuel form"), Cell(variant.fuel_form), Cell("Selects circulating fuel architecture")],
                [Cell("Salt"), Cell(variant.salt_system), Cell("Selects property correlations")],
                [Cell("Spectrum"), Cell(variant.neutron_spectrum), Cell("Selects kinetics and core assumptions")],
                [Cell("Moderator"), Cell(variant.moderator), Cell("Sets core structure")],
                [Cell("Primary configuration"), Cell(variant.primary_configuration), Cell("Selects loop topology")],
                [Cell("Thermal power"), Cell(f"{variant.target_power_mwth:.0f} MW"), Cell("Sets nominal thermal duty")],
                [Cell("Drain system"), Cell(variant.drain_system), Cell("Adds drain path and tank")],
            ],
            label="ch05_default_scope",
            column_widths=[2150, 3000, 4210],
        ),
        Heading(2, "Consistency rules"),
        Paragraph(
            "The schema validates fields, and cross-field rules check the design as a whole. A fluoride "
            "salt requires a declared lithium isotopic basis. A load-follow objective requires controls. "
            "A licensing context raises the evidence requirement. These checks run before synthesis and "
            "return specific messages for the user to resolve."
        ),
        Heading(2, "Synthesis sequence"),
        Paragraph(
            "The synthesis engine selects a baseline architecture, assigns system and component tags, "
            "builds interfaces, and adds instruments, controls, and trips. A topology completion pass "
            "connects components whose interfaces were not specified by a source rule. Each derived "
            "interface is marked as an estimate. The same package drives diagrams, CAD, simulation, "
            "and export files."
        ),
        Figure(
            caption="Data flow from a validated scope to the synthesized plant and analysis packages.",
            label="ch05_pipeline",
            placeholder="Diagram of the scope, synthesis, topology, CAD, simulation, and report pipeline",
        ),
        Heading(2, "Reference synthesis result"),
        Paragraph(
            f"The default scope produces {len(package.systems)} systems, {len(package.components)} "
            f"components, and {len(package.interfaces)} interfaces. It also produces "
            f"{len(package.instruments)} instruments, {len(package.control_loops)} control loops, "
            f"and {len(package.trips)} protective trips. These counts come from the package built "
            "while this report was generated. Appendix G lists its records."
        ),
        Table(
            caption="Elements produced by the default design synthesis.",
            header=[Cell("Element"), Cell("Count", align="center"), Cell("Output use")],
            rows=[
                [Cell("Systems"), Cell(str(len(package.systems)), align="center"), Cell("Architecture and ownership")],
                [Cell("Components"), Cell(str(len(package.components)), align="center"), Cell("Geometry and equipment list")],
                [Cell("Interfaces"), Cell(str(len(package.interfaces)), align="center"), Cell("Topology and routing")],
                [Cell("Instruments"), Cell(str(len(package.instruments)), align="center"), Cell("Measurements")],
                [Cell("Control loops"), Cell(str(len(package.control_loops)), align="center"), Cell("Normal operation")],
                [Cell("Trips"), Cell(str(len(package.trips)), align="center"), Cell("Protective actions")],
            ],
            label="ch05_package_counts",
            column_widths=[3000, 1200, 5160],
        ),
        Heading(2, "Trace from input to output"),
        Paragraph(
            "The thermal power sets the nominal heat duty. The salt selection chooses a cited "
            "property record. The fuel form and primary configuration choose the flow path. These "
            "decisions feed both the plant model and its drawings. A changed scope therefore creates "
            "a changed design package through one repeatable function call."
        ),
    )
    return out
