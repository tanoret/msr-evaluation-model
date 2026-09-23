"""Chapter 14. Summary of the implemented methods and next development steps."""

from __future__ import annotations

from msr_em.report.content.ch05_scope_synthesis import _case as scope_case
from msr_em.report.content.model_results import cad_case, natural_circulation_results, precursor_convergence
from msr_em.report.document import Chapter, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell

__all__ = ["chapter"]


def chapter() -> Chapter:
    _, package = scope_case()
    assembly = cad_case("minimal")
    out = Chapter("SUMMARY OF METHODS AND RESULTS")
    out.add(
        Paragraph(
            "The platform turns a validated MSR scope into a connected plant package and uses that "
            "package in geometry, dynamics, and hazard analysis. This report has described the "
            "equations, inputs, numerical checks, and computed reference case. The common scope and "
            "component tags make the outputs traceable across disciplines."
        ),
        Heading(2, "Results from the reference design"),
        Paragraph(
            f"The default synthesis produces {len(package.components)} components in "
            f"{len(package.systems)} systems. The CAD assembly places all "
            f"{len(assembly.components)} modeled components and routes "
            f"{len(assembly.pipe_runs)} interfaces. The worked supervisory transient reaches "
            "a recorded protective end state. Chapters 5, 6, and 13 give the underlying inputs and "
            "tables for these results."
        ),
        Heading(2, "Implemented methods"),
        Table(
            caption="Methods documented in the report and their main output.",
            header=[Cell("Area"), Cell("Method"), Cell("Output")],
            rows=[
                [Cell("Scope"), Cell("Typed schema and consistency rules"), Cell("Validated design record")],
                [Cell("Plant design"), Cell("Rule-based synthesis and graph checks"), Cell("Tagged plant package")],
                [Cell("CAD"), Cell("Parametric faceted solids and port routing"), Cell("Assembly, STEP, and STL")],
                [Cell("Neutronics"), Cell("Point kinetics with conservative transport cells"), Cell("Power and precursor histories")],
                [
                    Cell("Thermal hydraulics"),
                    Cell("State-dependent films and converged hydraulic balance"),
                    Cell("Flow and temperature histories"),
                ],
                [Cell("Safety review"), Cell("Guideword matrix and event registry"), Cell("Deviation and event records")],
                [Cell("Evidence"), Cell("Analytical references and refinement studies"), Cell("Quantitative verification results")],
            ],
            label="ch14_methods",
            column_widths=[2100, 3950, 3310],
        ),
        Heading(2, "Model refinement results"),
        Paragraph(
            "The precursor calculation now supports refinement within each physical region. Group "
            "condensation preserves total yield and equilibrium inventory. In the analytical plug-flow "
            f"case, refinement from one to sixteen cells reduces maximum group retention error by "
            f"a factor of {precursor_convergence()[0]['maximum_group_error'] / precursor_convergence()[-1]['maximum_group_error']:.1f}. "
            "The transient starts from the unadvanced equilibrium state and reaches the exact requested end time."
        ),
        Paragraph(
            "Natural circulation is solved from buoyancy and total resistance at the unknown Reynolds "
            "number. Across the reference temperature-difference sweep, the maximum relative pressure "
            f"residual is {max(r['relative_pressure_residual'] for r in natural_circulation_results()):.2e}. "
            "Heat-transfer conductance now updates the fluid films while preserving wall resistance. "
            "The exported histories record conductances, film ratios, and local and distributed pressure losses."
        ),
        Heading(2, "Temporal and hydraulic refinement"),
        Paragraph(
            "The coupled kinetics stage now uses BDF2 with exact block elimination. In the constant-coefficient four-cell verification case, the relative final-power error at a 0.0125 s step is 2.6064e-8. The corresponding backward Euler error is 1.7750e-5. The improvement is about a factor of 681 under the same spatial operator and physical inputs."
        ),
        Paragraph(
            "The turbulent hydraulic factor solves the implicit Colebrook equation. The maximum residual over the specified verification grid is below 2e-13. Exact scalar relaxation and incremental drain accounting recover the analytical transferred mass and uncapped energy across time steps from 0.1 to 20 s in the manufactured relocation case."
        ),
        Heading(2, "Reproducible scientific basis"),
        Paragraph(
            "The report states the governing assumptions, equations, material sources, physical inputs, and numerical controls for the computed cases. The verification appendices define independent references and report the resulting errors. The geometry chapter presents the parametric construction process and generated plant assemblies at four levels of detail."
        ),
    )
    return out
