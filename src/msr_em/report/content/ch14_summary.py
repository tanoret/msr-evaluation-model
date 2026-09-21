"""Chapter 14. Summary And Path Forward.

What is complete, what is open, and what the next milestone requires.
"""

from __future__ import annotations

from msr_em.report.document import Chapter, Paragraph

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter('SUMMARY AND PATH FORWARD')
    out.add(Paragraph('What is complete, what is open, and what the next milestone requires.'))
    return out
