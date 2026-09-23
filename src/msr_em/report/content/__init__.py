"""The milestone report itself: the chapters, the appendices, and the build that writes the .docx.

Why the report is code
----------------------
The report describes a platform that is still being developed, and most of what it has to state is a
number that the platform computes. A salt density, a delayed neutron fraction, the number of HAZOP
nodes, the list of scenarios in the registry. Typed into prose, each of those is a copy that begins
drifting from the source the moment either one changes, and nothing detects the drift. Written as a
call into the platform, the number in the report is the number the platform uses, and a change to the
code changes the report on the next build.

So chapters that state design data build their tables from the live objects. See
:mod:`msr_em.report.content.tables`. Chapters that discuss the literature are prose, because a paper's
conclusion is not something the code knows.

Structure
---------
One module per chapter, each exposing ``chapter()``. This module assembles them in order. A chapter is
therefore editable without touching anything else, and the assembly is one list that shows the document
outline at a glance.

Checks run before the document is written
-----------------------------------------
Three, all of them for failures that Word does not report:

* Every ``[@tag]`` citation names a source that exists. An unknown tag renders as nothing at all, which
  removes the citation from the page and the entry from the reference list, and leaves the sentence
  looking complete.
* Every ``{eq:...}``, ``{fig:...}``, and ``{tab:...}`` reference resolves. This is enforced by
  :mod:`msr_em.report.document` and raises during rendering.
* Every style the generator names is defined in the template, enforced by
  :mod:`msr_em.report.package`. An undefined style falls back to Normal and loses the INL formatting
  without a warning.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from pathlib import Path

from msr_em.report import bibliography, package
from msr_em.report.content import frontmatter
from msr_em.report.document import Appendix, Chapter, Figure, Report

__all__ = ["ReportError", "build_report", "default_template", "write"]


class ReportError(RuntimeError):
    """Raised when the report cannot be assembled, most often for an unknown citation tag."""


#: The report's identifier and cover-page fields. The identifier is the one the milestone is filed
#: under; the placeholder form is deliberate and is replaced when the number is issued.
TITLE = "A Multiphysics Engineering and Modeling Platform for Molten Salt Reactor Design and Safety Analysis"
IDENTIFIER = "Draft technical report"
AUTHORS = "Mauricio E. Tano"
MONTH = "September 2026"


def default_template() -> Path:
    """The template shipped in the repository, located relative to this file."""
    here = Path(__file__).resolve()
    for candidate in here.parents:
        target = candidate / "report" / "ART_MSR_M3_FY25.docx"
        if target.is_file():
            return target
    raise ReportError("report/ART_MSR_M3_FY25.docx is not in the checkout; pass --template explicitly")


def _chapter_builders() -> list[Callable[[], Chapter]]:
    """The chapters in document order.

    Imported inside the function so that a syntax error in one chapter is reported when the report is
    built rather than when anything in the package is imported. The Streamlit application imports
    :mod:`msr_em.report` for its export buttons and should not fail to start over a half-written chapter.
    """
    from msr_em.report.content import (
        ch01_introduction,
        ch02_msr_concepts,
        ch03_modeling_literature,
        ch04_framework,
        ch05_scope_synthesis,
        ch06_geometry,
        ch07_neutronics,
        ch08_thermal_hydraulics,
        ch09_transients,
        ch10_sensitivity,
        ch11_hazop,
        ch12_verification,
        ch13_application,
        ch14_summary,
    )

    return [
        ch01_introduction.chapter,
        ch02_msr_concepts.chapter,
        ch03_modeling_literature.chapter,
        ch04_framework.chapter,
        ch05_scope_synthesis.chapter,
        ch06_geometry.chapter,
        ch07_neutronics.chapter,
        ch08_thermal_hydraulics.chapter,
        ch09_transients.chapter,
        ch10_sensitivity.chapter,
        ch11_hazop.chapter,
        ch12_verification.chapter,
        ch13_application.chapter,
        ch14_summary.chapter,
    ]


def _appendix_builders() -> list[Callable[[], Appendix]]:
    from msr_em.report.content import appendices

    return appendices.BUILDERS


def build_report() -> Report:
    """Assemble the whole report. Cross-references are resolved when it is rendered, not here."""
    report = Report(title=TITLE)
    report.front_matter.extend(frontmatter.blocks())
    for build in _chapter_builders():
        report.chapters.append(build())
    report.chapters.append(frontmatter.references_chapter())
    for build in _appendix_builders():
        report.appendices.append(build())
    from msr_em.report.content.terminology import apply_scientific_labels

    apply_scientific_labels(report)
    return report


_CITATION_PATTERN = re.compile(r"\[@([A-Za-z][A-Za-z0-9]{2,})\]")


def unknown_citations(report: Report, template: Path) -> dict[str, list[str]]:
    """Citation tags used in the prose that no source defines, mapped to the text that used them.

    The offending sentence is carried along because a bare tag is not enough to find it in a document of
    this length.
    """
    known = bibliography.known_tags(template)
    found: dict[str, list[str]] = {}
    for text in _every_string(report):
        for tag in _CITATION_PATTERN.findall(text):
            if tag not in known:
                found.setdefault(tag, []).append(text[:120])
    return found


def _every_string(report: Report) -> list[str]:
    """All author-written text in the report, for the citation sweep.

    ``Raw`` blocks are skipped. Their XML has already been compiled, so a citation in one is a field
    rather than a ``[@tag]`` and cannot be checked by pattern.
    """
    texts: list[str] = []
    sections = [report.front_matter, *(chapter.blocks for chapter in report.chapters)]
    sections.extend(appendix.blocks for appendix in report.appendices)
    for blocks in sections:
        for block in blocks:
            texts.extend(_strings_of(block))
    return texts


def _strings_of(block: object) -> list[str]:
    found: list[str] = []
    for attribute in ("text", "caption", "title"):
        value = getattr(block, attribute, None)
        if isinstance(value, str):
            found.append(value)
    for attribute in ("where", "definitions"):
        for pair in getattr(block, attribute, ()) or ():
            found.append(pair[1])
    for row in [getattr(block, "header", None) or (), *(getattr(block, "rows", None) or ())]:
        for cell in row:
            found.append(getattr(cell, "text", ""))
    return found


def write(
    destination: Path,
    *,
    template: Path | None = None,
    created: dt.date | None = None,
) -> tuple[Path, dict[str, int]]:
    """Build the report and write it to ``destination``. Returns the path and the block statistics."""
    template = template or default_template()
    report = build_report()

    missing = unknown_citations(report, template)
    if missing:
        detail = "; ".join(f"{tag} in {contexts[0]!r}" for tag, contexts in sorted(missing.items()))
        raise ReportError(
            f"{len(missing)} citation tag(s) name no source: {detail}. Word renders an unresolvable "
            "CITATION field as nothing, so the citation and its reference entry would both vanish."
        )

    body, appendix_bodies = report.render_parts()
    from msr_em.report import ooxml

    generated_front_matter = "".join(block.render({}) for block in report.front_matter)
    title_reference = ooxml.title_reference()
    if not body.startswith(title_reference + generated_front_matter):
        raise ReportError("rendered report does not start with its front matter")
    body = title_reference + body[len(title_reference + generated_front_matter) :]
    from msr_em.report.figures import build_images

    images = build_images(report, asset_directory=destination.parent / "figures")
    figure_assets = [
        (block.label, block.placeholder, images[block.label])
        for chapter in report.chapters
        for block in chapter.blocks
        if isinstance(block, Figure) and block.label is not None
    ]
    written = package.write_report(
        template=template,
        destination=destination,
        body=body,
        bibliography_xml=bibliography.bibliography_xml(template),
        properties=package.DocumentProperties(
            title=TITLE,
            author=AUTHORS,
            subject="Molten salt reactor multiphysics engineering and modeling platform",
            keywords="molten salt reactor; multiphysics; design synthesis; HAZOP; verification",
            identifier=IDENTIFIER,
            created=created or dt.date.today(),
        ),
        appendices=appendix_bodies,
        appendix_letters=report.appendix_letters(),
        figures=figure_assets,
        front_matter={
            "Title": TITLE,
            "Job_number": IDENTIFIER,
            "Date": MONTH,
            "Author": AUTHORS,
        },
        generated_front_matter=generated_front_matter,
    )
    return written, report.statistics()
