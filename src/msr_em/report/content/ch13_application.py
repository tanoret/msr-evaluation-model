"""Chapter 13. The Application.

The Streamlit application, its pages, its export paths, and the assistant.
"""

from __future__ import annotations

from msr_em.report.document import Chapter, Paragraph

__all__ = ["chapter"]


def chapter() -> Chapter:
    out = Chapter('THE APPLICATION')
    out.add(Paragraph('The Streamlit application, its pages, its export paths, and the assistant.'))
    return out
