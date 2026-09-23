"""The document model: chapters of blocks, with numbering and cross-references resolved on render.

Why a model rather than string concatenation
-------------------------------------------
The report has several hundred numbered equations, and the prose refers to them by number. If the
numbers are typed into both the equation and the sentence that references it, then inserting one
equation in chapter 4 silently invalidates every later reference. Nothing would fail, and the error is
close to undetectable by reading, because every individual sentence still looks correct.

So numbers are never written by an author. An equation is declared with a label, the model assigns
``chapter.counter``, and a reference is written as ``{eq:label}`` and resolved at render time. An
unresolved label raises. That converts a broken cross-reference from something a reviewer has to catch
into something the build catches.

Numbering follows the template's convention of numbering within the chapter, so the third equation of
chapter 2 is ``(2-3)`` and the second figure of chapter 4 is ``4-2``. Appendices use their letter.

Rendering order
---------------
Two passes. The first walks every block and assigns numbers, building the label table. The second emits
XML with references substituted. One pass is not enough because forward references are normal in a
technical report, where a chapter introduction routinely points at a figure later in the chapter.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace

from msr_em.report import ooxml
from msr_em.report.ooxml import Cell

__all__ = [
    "Appendix",
    "Block",
    "Chapter",
    "DocumentError",
    "Equation",
    "Figure",
    "Heading",
    "Paragraph",
    "Report",
    "Table",
    "WhereList",
    "acronyms",
    "bullets",
]


class DocumentError(ValueError):
    """Raised for a duplicate label, an unresolved reference, or a malformed block."""


# --------------------------------------------------------------------------- #
# Blocks
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class Block:
    """Base class. ``assign`` claims numbers, ``render`` emits XML."""

    def assign(self, counters: _Counters, labels: dict[str, str]) -> None:
        return None

    def render(self, labels: dict[str, str]) -> str:  # pragma: no cover - abstract
        raise NotImplementedError


@dataclass(slots=True)
class Heading(Block):
    level: int
    text: str

    def render(self, labels: dict[str, str]) -> str:
        return ooxml.heading(self.level, _resolve(self.text, labels))


@dataclass(slots=True)
class Paragraph(Block):
    text: str
    style: str = "body"

    def render(self, labels: dict[str, str]) -> str:
        return ooxml.paragraph(_resolve(self.text, labels), style=self.style)


@dataclass(slots=True)
class Equation(Block):
    """A numbered display equation, optionally followed by its symbol glossary."""

    latex: str
    label: str | None = None
    where: list[tuple[str, str]] = field(default_factory=list)
    #: Filled during the numbering pass.
    number: str = ""

    def assign(self, counters: _Counters, labels: dict[str, str]) -> None:
        self.number = counters.next_equation()
        if self.label:
            _claim(labels, f"eq:{self.label}", self.number)

    def render(self, labels: dict[str, str]) -> str:
        out = ooxml.equation(self.latex, self.number)
        if self.where:
            resolved = [(symbol, _resolve(meaning, labels)) for symbol, meaning in self.where]
            out += ooxml.where_list(resolved)
        return out


@dataclass(slots=True)
class WhereList(Block):
    """A symbol glossary that follows a group of equations rather than a single one."""

    definitions: list[tuple[str, str]]
    lead: str = "where"

    def render(self, labels: dict[str, str]) -> str:
        resolved = [(symbol, _resolve(meaning, labels)) for symbol, meaning in self.definitions]
        return ooxml.where_list(resolved, lead=self.lead)


@dataclass(slots=True)
class Figure(Block):
    """A caption with no graphic attached.

    The platform's figures are Plotly and Matplotlib renderings produced by the Streamlit application,
    and embedding them would mean running the application during the report build. The caption and
    number are generated so the list of figures and every cross-reference are correct, and the graphic
    is placed by the author afterwards. ``placeholder`` makes the gap visible on the page rather than
    leaving a caption under blank space.
    """

    caption: str
    label: str | None = None
    placeholder: str = ""
    number: str = ""

    def assign(self, counters: _Counters, labels: dict[str, str]) -> None:
        self.number = counters.next_figure()
        if self.label:
            _claim(labels, f"fig:{self.label}", self.number)

    def render(self, labels: dict[str, str]) -> str:
        graphic = ""
        if self.placeholder:
            graphic = ooxml.paragraph(f"[{self.placeholder}]", style="figure_graphic", keep_next=True, keep_lines=True)
        return graphic + ooxml.figure_caption(self.number, _resolve(self.caption, labels))


@dataclass(slots=True)
class Table(Block):
    caption: str
    header: list[Cell]
    rows: list[list[Cell]]
    label: str | None = None
    column_widths: list[int] | None = None
    number: str = ""
    keep_rows_together: bool = False

    def assign(self, counters: _Counters, labels: dict[str, str]) -> None:
        self.number = counters.next_table()
        if self.label:
            _claim(labels, f"tab:{self.label}", self.number)

    def render(self, labels: dict[str, str]) -> str:
        return ooxml.table_caption(self.number, _resolve(self.caption, labels)) + ooxml.data_table(
            [replace(cell, text=_resolve(cell.text, labels)) for cell in self.header],
            [[replace(cell, text=_resolve(cell.text, labels)) for cell in row] for row in self.rows],
            column_widths=self.column_widths,
            keep_rows_together=self.keep_rows_together,
        )


@dataclass(slots=True)
class Raw(Block):
    """Pre-built XML, for the few constructs that are not worth modelling."""

    xml: str

    def render(self, labels: dict[str, str]) -> str:
        return _resolve(self.xml, labels)


def bullets(items: Iterable[str]) -> list[Block]:
    return [Raw(ooxml.list_paragraph(item)) for item in items]


def acronyms(entries: Iterable[tuple[str, str]]) -> list[Block]:
    return [Raw(ooxml.acronym(abbreviation, expansion)) for abbreviation, expansion in entries]


# --------------------------------------------------------------------------- #
# Numbering
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Counters:
    """Per-chapter counters. Reset by :class:`Report` at each chapter boundary."""

    prefix: str = "1"
    equation: int = 0
    figure: int = 0
    table: int = 0

    def next_equation(self) -> str:
        self.equation += 1
        return f"{self.prefix}-{self.equation}"

    def next_figure(self) -> str:
        self.figure += 1
        return f"{self.prefix}-{self.figure}"

    def next_table(self) -> str:
        self.table += 1
        return f"{self.prefix}-{self.table}"


_REFERENCE_PATTERN = re.compile(r"\{(eq|fig|tab):([A-Za-z0-9_.-]+)\}")


def _claim(labels: dict[str, str], key: str, number: str) -> None:
    if key in labels:
        raise DocumentError(
            f"label {key!r} is used twice, for {labels[key]} and {number}. "
            "Cross-references resolve by label, so one of the two would be unreachable."
        )
    labels[key] = number


def _resolve(text: str, labels: dict[str, str]) -> str:
    """Substitute ``{eq:label}`` style references with the assigned numbers."""

    def substitute(match: re.Match[str]) -> str:
        key = f"{match.group(1)}:{match.group(2)}"
        try:
            return labels[key]
        except KeyError:
            known = ", ".join(sorted(k for k in labels if k.startswith(match.group(1) + ":"))) or "none"
            raise DocumentError(f"reference {{{key}}} does not match any label. Defined {match.group(1)} labels: {known}") from None

    return _REFERENCE_PATTERN.sub(substitute, text)


# --------------------------------------------------------------------------- #
# Chapters and the report
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class Chapter:
    """A numbered top-level chapter. The number comes from the style's numbering definition."""

    title: str
    blocks: list[Block] = field(default_factory=list)

    def add(self, *blocks: Block) -> Chapter:
        self.blocks.extend(blocks)
        return self


@dataclass(slots=True)
class Appendix:
    """A lettered appendix. Numbering uses the letter, so the second table of Appendix B is ``B-2``."""

    letter: str
    title: str
    blocks: list[Block] = field(default_factory=list)

    def add(self, *blocks: Block) -> Appendix:
        self.blocks.extend(blocks)
        return self


@dataclass(slots=True)
class Report:
    """The whole document below the front matter.

    ``front_matter`` holds the Summary, Acknowledgments, and Acronyms blocks, which sit before the first
    numbered chapter and are not counted in the chapter numbering.
    """

    title: str
    front_matter: list[Block] = field(default_factory=list)
    chapters: list[Chapter] = field(default_factory=list)
    appendices: list[Appendix] = field(default_factory=list)

    def render(self) -> str:
        """The whole document body as one string, front matter through the last appendix."""
        body, appendices = self.render_parts()
        return body + "".join(appendices)

    def render_parts(self) -> tuple[str, list[str]]:
        """The front matter and chapters, then one string per appendix.

        The appendices are returned separately because each one occupies its own Word section with its own
        footer, and the section breaks that separate them come from the template rather than from this
        model. See :meth:`msr_em.report.package.TemplateLayout.assemble`.
        """
        labels: dict[str, str] = {}
        plan = list(self._sections())
        for prefix, blocks in plan:
            counters = _Counters(prefix=prefix)
            for block in blocks:
                block.assign(counters, labels)

        def render_section(index: int, blocks: Sequence[Block]) -> str:
            if index <= len(self.chapters):
                return self._section_opening(index) + "".join(block.render(labels) for block in blocks)
            letter = self.appendices[index - len(self.chapters) - 1].letter
            content = []
            for block in blocks:
                if isinstance(block, Heading):
                    if block.level not in (2, 3, 4):
                        raise DocumentError(f"appendix heading level {block.level} is unsupported")
                    content.append(ooxml.paragraph(_resolve(block.text, labels), style=f"appendix_{letter}_{block.level - 1}", keep_next=True, keep_lines=True))
                else:
                    content.append(block.render(labels))
            return self._section_opening(index) + "".join(content)

        rendered = [render_section(index, blocks) for index, (_, blocks) in enumerate(plan)]
        split = len(plan) - len(self.appendices)
        return "".join(rendered[:split]), rendered[split:]

    def appendix_letters(self) -> list[str]:
        return [appendix.letter for appendix in self.appendices]

    def _sections(self) -> Iterable[tuple[str, Sequence[Block]]]:
        """Numbering domains in document order. Front matter shares chapter 1's prefix unused."""
        yield "0", self.front_matter
        for index, chapter in enumerate(self.chapters, start=1):
            yield str(index), chapter.blocks
        for appendix in self.appendices:
            yield appendix.letter, appendix.blocks

    def _section_opening(self, index: int) -> str:
        """The heading or flysheet that introduces the section at ``index`` in :meth:`_sections`.

        The front matter opens with a ``Title``-styled paragraph holding a ``REF Title`` field, which is
        what the template does at this position. The bookmark itself lives on the cover page and is set
        by :meth:`msr_em.report.package.TemplateLayout.with_front_matter`. Emitting a second bookmark of
        the same name here would give the document two, and Word resolves ``REF`` against the first.

        Appendices need no page break of their own. Each one starts a new Word section, and the section
        break that precedes it already forces the page.
        """
        if index == 0:
            return ooxml.title_reference()
        chapter_count = len(self.chapters)
        if index <= chapter_count:
            return ooxml.heading(1, self.chapters[index - 1].title)
        appendix = self.appendices[index - chapter_count - 1]
        return ooxml.appendix_opening(appendix.letter, appendix.title)

    def statistics(self) -> dict[str, int]:
        """Counts used by the build log and by the tests that assert the report is not a stub."""
        counts = {"chapters": len(self.chapters), "appendices": len(self.appendices)}
        blocks = [block for _, section in self._sections() for block in section]
        counts["equations"] = sum(isinstance(block, Equation) for block in blocks)
        counts["figures"] = sum(isinstance(block, Figure) for block in blocks)
        counts["tables"] = sum(isinstance(block, Table) for block in blocks)
        counts["headings"] = sum(isinstance(block, Heading) for block in blocks)
        counts["paragraphs"] = sum(isinstance(block, Paragraph) for block in blocks)
        counts["words"] = sum(len(block.text.split()) for block in blocks if isinstance(block, Paragraph | Heading))
        return counts
