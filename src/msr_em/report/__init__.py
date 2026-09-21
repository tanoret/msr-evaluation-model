"""Generation of the formal milestone report as a Word document.

The deliverable is a single ``.docx`` that matches the INL/ART formatting of
``report/ART_MSR_M3_FY25.docx``: native OMML equations, the template's own paragraph styles, numbered
headings, numbered figures and tables, and an author-date bibliography.

The package is split so that each concern is testable on its own:

``omml``
    A LaTeX-subset to Office MathML compiler. Equations are authored as LaTeX strings and compiled,
    because raw ``m:``-namespaced XML is neither reviewable nor testable at the scale this report needs.
``ooxml``
    Low-level paragraph, run, and table XML construction against the template's style names, plus the
    package writer that clones the template so ``styles.xml``, ``numbering.xml``, headers, and footers
    survive byte-for-byte instead of being approximated.
``document``
    The document model: a list of blocks with automatic equation, figure, and table numbering and
    resolved cross-references.
``bibliography``
    The reference list and in-text citation formatter.
``content``
    The report's actual prose, assembled chapter by chapter.

Every number that appears in the report and also exists in the codebase is pulled from the codebase at
build time rather than typed into the prose. A report whose numbers are copied by hand starts drifting
from the software on the day it is written; one that imports them cannot.
"""

from __future__ import annotations

from msr_em.report.omml import OmmlError, latex_to_omml

__all__ = ["OmmlError", "latex_to_omml"]
