"""Chapter 13. Application workflow and a worked transient."""

from __future__ import annotations

from msr_em.report.content.ch09_transients import _worked_run
from msr_em.report.document import Chapter, Figure, Heading, Paragraph, Table
from msr_em.report.ooxml import Cell

__all__ = ["chapter"]


def chapter() -> Chapter:
    config, frame, summary, events = _worked_run()
    out = Chapter("APPLICATION WORKFLOW AND WORKED CASE")
    out.add(
        Paragraph(
            "The application guides a user from scope selection to plant synthesis and analysis. "
            "Each page reads the active scope and the design package. This chapter follows the default "
            "circulating fuel design through the supervisory reactivity insertion case."
        ),
        Heading(2, "Application workflow"),
        Paragraph(
            "The scope builder records design choices. The plant designer creates the systems, "
            "components, interfaces, diagrams, and geometry. The neutronics and thermal pages run "
            "their reduced-order analyses. The simulation lab runs supervisory events. The program "
            "dashboard presents the active variant and the evidence status. Each stage can export its "
            "configuration and results."
        ),
        Heading(2, "CAD inspection and export"),
        Paragraph(
            "The CAD tab in the Plant Designer displays the PlantAssembly geometry. Its equipment "
            "surfaces and pipe runs use the same vertices and faces as the CAD exporters. A reviewer "
            "can isolate a component, filter systems, display nozzle positions, and switch between "
            "isometric, plan, front, and side views. Orthographic projection preserves relative scale."
        ),
        Paragraph(
            "A horizontal section exposes walls and internal surfaces at a selected elevation. "
            "The dimensions table records each value and its sizing basis. The nozzle table lists "
            "coordinates and bores. The route table identifies both endpoint ports and the path length. "
            "An equipment clearance table lists the shortest envelope gaps first."
        ),
        Paragraph(
            "Geometry controls set the circumferential segment count, equipment clearance, and ring "
            "spacing. Each change rebuilds the assembly. The download panel prepares faceted STEP, "
            "binary STL, and a ZIP package containing dimensions, ports, routes, clearances, and a "
            "manifest. STEP entity references are checked before download. All exported coordinates "
            "use metres. Display filters and section cuts do not change exported solids."
        ),
        Heading(2, "Worked case inputs"),
        Paragraph(
            "The default scope declares a 400 MW thermal, graphite-moderated FLiBe plant with a "
            "primary loop and drain system. The scenario applies a positive reactivity step at the "
            "declared event time. The simulator advances plant state and records protection actions."
        ),
        Table(
            caption="Inputs for the worked supervisory transient.",
            header=[Cell("Parameter"), Cell("Value", align="center"), Cell("Meaning")],
            rows=[
                [Cell("Scenario"), Cell(config.scenario, align="center"), Cell("Positive insertion case")],
                [Cell("Horizon"), Cell(f"{config.duration_s:.0f} s", align="center"), Cell("Total simulation time")],
                [Cell("Time step"), Cell(f"{config.dt_s:g} s", align="center"), Cell("Fixed supervisory step")],
                [Cell("Event time"), Cell(f"{config.event_time_s:.0f} s", align="center"), Cell("Step application")],
                [Cell("Reactivity step"), Cell(f"{config.reactivity_step_pcm:.0f} pcm", align="center"), Cell("Requested perturbation")],
            ],
            label="ch13_inputs",
            column_widths=[2900, 2000, 4460],
        ),
        Heading(2, "Computed response"),
        Paragraph(
            f"The run produces {len(frame)} saved states. Peak power is "
            f"{summary.max_power_frac:.3f} times nominal. Peak fuel temperature is "
            f"{summary.max_fuel_temp_c + 273.15:.1f} K. The minimum primary flow fraction is "
            f"{summary.min_primary_flow_frac:.3f}. The final operating mode is {summary.final_mode}."
        ),
        Table(
            caption="Computed outputs of the worked supervisory transient.",
            header=[Cell("Output"), Cell("Value", align="center"), Cell("Source field")],
            rows=[
                [Cell("Peak power fraction"), Cell(f"{summary.max_power_frac:.3f}", align="center"), Cell("max_power_frac")],
                [
                    Cell("Peak fuel temperature"),
                    Cell(f"{summary.max_fuel_temp_c + 273.15:.1f} K", align="center"),
                    Cell("max_fuel_temp_c converted to K"),
                ],
                [
                    Cell("Peak secondary temperature"),
                    Cell(f"{summary.max_secondary_temp_c + 273.15:.1f} K", align="center"),
                    Cell("max_secondary_temp_c converted to K"),
                ],
                [Cell("Minimum primary flow"), Cell(f"{summary.min_primary_flow_frac:.3f}", align="center"), Cell("min_primary_flow_frac")],
                [Cell("Trip latched"), Cell("yes" if summary.trip_latched else "no", align="center"), Cell("trip_latched")],
            ],
            label="ch13_outputs",
            column_widths=[3100, 1900, 4360],
        ),
        Figure(
            caption="Power, fuel temperature, and protection events in the worked transient.",
            label="ch13_transient_figure",
            placeholder="Trajectory plot generated from the supervisory simulation frame",
        ),
        Heading(2, "Event sequence"),
        Paragraph(
            "The event log records the perturbation and the control and protection actions. The "
            "final entry establishes the end state. The exported log can be reviewed alongside its "
            "input configuration and time history."
        ),
        Table(
            caption="Events recorded in the worked transient.",
            header=[Cell("Time s", align="center"), Cell("Event")],
            rows=[[Cell(f"{event['time_s']:.0f}", align="center"), Cell(str(event["event"]))] for event in events],
            label="ch13_events",
            column_widths=[1500, 7860],
        ),
        Heading(2, "Trace through the artifacts"),
        Paragraph(
            "A reviewer can trace this case through the scope file, synthesized design package, "
            "scenario configuration, trajectory table, and event log. The same scope produces the "
            "plant diagrams and CAD assembly. Each artifact describes the same selected plant."
        ),
    )
    return out
