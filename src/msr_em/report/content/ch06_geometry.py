"""Chapter 6. Plant Topology, Geometry, And Diagrams.

Topology graph, parametric CAD, neutral export, and generated diagrams.
"""

from __future__ import annotations

from msr_em.report.document import Chapter, Paragraph

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter('PLANT TOPOLOGY, GEOMETRY, AND DIAGRAMS')
    out.add(Paragraph('Topology graph, parametric CAD, neutral export, and generated diagrams.'))
    return out
