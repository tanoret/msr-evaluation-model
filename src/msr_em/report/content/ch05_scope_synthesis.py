"""Chapter 5. Scope Definition And Design Synthesis.

The scope schema, the catalogs, the consistency rules, and the synthesis pipeline.
"""

from __future__ import annotations

from msr_em.report.document import Chapter, Paragraph

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter('SCOPE DEFINITION AND DESIGN SYNTHESIS')
    out.add(Paragraph('The scope schema, the catalogs, the consistency rules, and the synthesis pipeline.'))
    return out
