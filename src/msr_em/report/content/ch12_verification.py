"""Chapter 12. Verification And Validation.

Benchmark records, the capability matrix, and the known defect list.
"""

from __future__ import annotations

from msr_em.report.document import Chapter, Paragraph

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter('VERIFICATION AND VALIDATION')
    out.add(Paragraph('Benchmark records, the capability matrix, and the known defect list.'))
    return out
