"""Build WordprocessingML fragments against the style names defined in the INL/ART template.

Every function here returns a string of XML rather than an ``lxml`` element. The reason is that the
generated body is spliced into a clone of ``report/ART_MSR_M3_FY25.docx``, so the surrounding namespace
declarations already exist on the ``w:document`` root. Emitting strings keeps the builders free of an
element factory and makes the output directly comparable to the template's own markup in a diff.

Style names are not invented here. They are the ``w:styleId`` values already present in the template's
``styles.xml``, listed in :data:`STYLES`. Referring to a style that the template does not define
produces a document that Word opens with the paragraph silently falling back to Normal, which loses the
INL formatting without any error. :func:`validate_styles` exists to make that failure loud instead.

Inline markup
-------------
Chapter prose is authored in a small markup so that it stays readable in the Python source. The
notation is compiled by :func:`inline`:

``$\\beta_{eff}$``
    Inline math, compiled to native OMML by :mod:`msr_em.report.omml`.
``[@Tag]``
    A Word ``CITATION`` field for the source with that bibliography tag. Word renders the author-date
    text and collects the entry into the ``BIBLIOGRAPHY`` field, exactly as in the template.
``**bold**`` and ``*italic*``
    Character emphasis.
```` `literal` ````
    A monospace run, used for module paths, function names, and file names.

The markup is deliberately small. Anything more would need a real parser, and a report generator that
needs a second parser has the wrong division of labour.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from msr_em.report.omml import latex_to_omml

__all__ = [
    "BODY_HALF_POINTS",
    "STYLES",
    "Cell",
    "OoxmlError",
    "StyleReport",
    "acronym",
    "appendix_opening",
    "bibliography_field",
    "bookmarked_text",
    "break_run",
    "caption",
    "citation_field",
    "data_table",
    "equation",
    "figure_caption",
    "frontmatter_heading",
    "heading",
    "inline",
    "list_paragraph",
    "page_break",
    "paragraph",
    "tab_run",
    "table_caption",
    "text_run",
    "title_reference",
    "toc_field",
    "validate_styles",
    "where_list",
]


class OoxmlError(ValueError):
    """Raised when a fragment cannot be built, most often for an unknown style or malformed markup."""


# --------------------------------------------------------------------------- #
# Style names taken from the template
# --------------------------------------------------------------------------- #

#: ``w:styleId`` values defined by ``ART_MSR_M3_FY25.docx``, grouped by what they are for.
#: The template defines many more. Only the ones the generator uses are listed, because an entry here
#: is a claim that the generator emits it and :func:`validate_styles` checks the claim against the
#: real ``styles.xml`` at build time.
STYLES: dict[str, str] = {
    # -- headings
    "title": "Title",
    "h1": "Heading1",
    "h2": "Heading2",
    "h3": "Heading3",
    "h4": "Heading4",
    "frontmatter": "HeadingFrontmatter",
    "contents": "Con-Fig-Tbl",
    "flysheet_advance": "AdvanceforAppendixFlysheet",
    "flysheet_title": "AppendixFlysheetTitles",
    "appendix_title": "AppendixTitle",
    "appendix_h1": "AppA1",
    "appendix_h2": "AppA2",
    "appendix_h3": "AppA3",
    # -- prose
    "body": "BodyText",
    "body_indent": "BodyTextIndent",
    "body_flush": "BodyTextFlush",
    "spacer": "Spacer",
    "blank_page": "Pageintentionallyleftblank",
    "acronym": "Acronyms6pt",
    # -- equations
    "equation": "Equation",
    "where": "Equationwherelist",
    # -- figures and tables
    "figure_graphic": "FigureGraphic",
    "figure_caption": "FigureCaption",
    "table_caption": "TableCaption",
    "table_text": "Table11",
    # -- generated lists
    "toc_figures": "TableofFigures",
    "bibliography": "Bibliography",
}
for _appendix_letter in "ABCDEFGH":
    for _appendix_level in range(1, 5):
        STYLES[f"appendix_{_appendix_letter}_{_appendix_level}"] = f"App{_appendix_letter}{_appendix_level}"

#: Half-point font size of body prose in the template, used for runs that need an explicit size.
BODY_HALF_POINTS = 22


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #


def _run_properties(
    *,
    bold: bool = False,
    italic: bool = False,
    monospace: bool = False,
    subscript: bool = False,
    superscript: bool = False,
) -> str:
    parts: list[str] = []
    if monospace:
        # Consolas is in the template's font table, so no font embedding or substitution is triggered.
        parts.append('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>')
    if bold:
        parts.append("<w:b/>")
    if italic:
        parts.append("<w:i/>")
    if monospace:
        parts.append('<w:sz w:val="20"/><w:szCs w:val="20"/>')
    if subscript:
        parts.append('<w:vertAlign w:val="subscript"/>')
    if superscript:
        parts.append('<w:vertAlign w:val="superscript"/>')
    if not parts:
        return ""
    return f"<w:rPr>{''.join(parts)}</w:rPr>"


def text_run(
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    monospace: bool = False,
    subscript: bool = False,
    superscript: bool = False,
) -> str:
    """One ``w:r``. Empty text yields no run at all, which keeps stray empty runs out of the output."""
    if not text:
        return ""
    properties = _run_properties(bold=bold, italic=italic, monospace=monospace, subscript=subscript, superscript=superscript)
    return f'<w:r>{properties}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def tab_run() -> str:
    return "<w:r><w:tab/></w:r>"


def break_run() -> str:
    return "<w:r><w:br/></w:r>"


def page_break() -> str:
    """A hard page break in its own paragraph, as the template does before each appendix title."""
    return f'<w:p><w:pPr><w:pStyle w:val="{STYLES["spacer"]}"/></w:pPr><w:r><w:br w:type="page"/></w:r></w:p>'


# --------------------------------------------------------------------------- #
# Fields
# --------------------------------------------------------------------------- #


def _field(instruction: str, *, result: str = "", dirty: bool = True) -> str:
    """A complex field.

    ``dirty`` asks Word to recalculate the field when the document opens. The table of contents, the
    list of figures, and the bibliography all depend on final pagination and on the full set of
    citations, neither of which the generator can know. Marking them dirty is what makes a
    several-hundred-page contents listing correct without the generator having to lay out pages.
    """
    dirty_attribute = ' w:dirty="true"' if dirty else ""
    placeholder = f'<w:r><w:t xml:space="preserve">{escape(result)}</w:t></w:r>' if result else ""
    return (
        f'<w:r><w:fldChar w:fldCharType="begin"{dirty_attribute}/></w:r>'
        f'<w:r><w:instrText xml:space="preserve">{escape(instruction)}</w:instrText></w:r>'
        f'<w:r><w:fldChar w:fldCharType="separate"/></w:r>{placeholder}'
        f'<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


def citation_field(tag: str) -> str:
    """A ``CITATION`` field, the same construct the template uses for its 21 references.

    Word resolves the tag against the bibliography store in ``customXml/item1.xml`` and renders the
    author-date text in APA style. Writing the visible text directly instead would produce a reference
    list that has to be maintained by hand and a set of in-text citations that can disagree with it.
    """
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{2,}", tag):
        raise OoxmlError(f"{tag!r} is not a valid bibliography tag")
    return _field(f" CITATION {tag} \\l 1033 ", dirty=False)


def toc_field(*, figures: bool = False) -> str:
    """The contents listing, or the list of figures when ``figures`` is set, in its own paragraph.

    Both instructions are copied from the template so that the same heading levels and caption style
    are collected. ``\\h`` makes the entries hyperlinks and ``\\z`` hides page numbers in web view.
    """
    if figures:
        instruction = ' TOC \\h \\z \\t "Figure Caption" \\c '
        style = "toc_figures"
    else:
        instruction = ' TOC \\h \\z \\t "Heading 1,1,Heading 2,2,Heading 3,3,Heading Frontmatter,1,Appendix Flysheet Titles,1,Title,1" '
        style = "contents"
    placeholder = "Right-click and choose Update Field to build this listing."
    return paragraph(style=style, raw_runs=_field(instruction, result=placeholder))


def bibliography_field() -> str:
    """The reference list in its own paragraph, rendered by Word from the citations used in the text.

    The paragraph wrapper is not cosmetic. A run is not a legal child of ``w:body``, and Word responds to
    one by declaring the document unreadable and offering to repair it, which discards the body.
    """
    return paragraph(style="bibliography", raw_runs=_field(" BIBLIOGRAPHY "))


#: Held outside :func:`title_reference` because a field instruction contains backslashes, and a backslash
#: inside an f-string expression is a syntax error before Python 3.12.
_TITLE_REFERENCE_INSTRUCTION = " REF Title \\h  \\* MERGEFORMAT "


def title_reference() -> str:
    """A ``Title``-styled paragraph whose text is a ``REF Title`` field.

    The template repeats the report title here, immediately before chapter 1, by referencing the cover
    page bookmark rather than retyping it. Reproducing the field keeps the two copies in step.
    """
    return (
        f'<w:p><w:pPr><w:pStyle w:val="{STYLES["title"]}"/><w:keepNext/></w:pPr>'
        + _field(_TITLE_REFERENCE_INSTRUCTION, result="Report title")
        + "</w:p>"
    )


def bookmarked_text(name: str, text: str, *, bookmark_id: int) -> str:
    """Runs wrapped in a named bookmark.

    The template's cover page, title page, and chapter title all read the report title through
    ``REF Title``. Setting the bookmark once is therefore the only way to change the title everywhere
    without editing five places that can drift apart.
    """
    return f'<w:bookmarkStart w:id="{bookmark_id}" w:name={quoteattr(name)}/>{text_run(text)}<w:bookmarkEnd w:id="{bookmark_id}"/>'


# --------------------------------------------------------------------------- #
# Inline markup
# --------------------------------------------------------------------------- #

#: Ordered alternation. ``**`` has to precede ``*`` or bold would tokenise as two empty italics.
_INLINE_PATTERN = re.compile(
    r"""
      \$(?P<math>[^$]+)\$
    | \[@(?P<cite>[A-Za-z][A-Za-z0-9]{2,})\]
    | \*\*(?P<bold>[^*]+)\*\*
    | \*(?P<italic>[^*]+)\*
    | `(?P<code>[^`]+)`
    """,
    re.VERBOSE,
)


def inline(text: str, *, bold: bool = False, italic: bool = False) -> str:
    """Compile the inline markup of one paragraph into a sequence of runs.

    ``bold`` and ``italic`` apply to the plain-text segments. They exist so a table header cell can be
    bold and still contain inline math or a citation. Applying the emphasis by wrapping the compiled
    output instead would require re-parsing it.

    Unmatched markup characters are passed through as literal text. That is the right default for a
    technical report, where ``*`` and ``$`` occur in file globs, shell snippets, and cost figures. The
    one exception is an unterminated ``$``, which is reported, because a dropped closing delimiter would
    silently turn an equation into prose.
    """
    if text.count("$") % 2:
        raise OoxmlError(f"unbalanced '$' in {text!r}; inline math must be closed")
    pieces: list[str] = []
    position = 0
    for match in _INLINE_PATTERN.finditer(text):
        pieces.append(text_run(text[position : match.start()], bold=bold, italic=italic))
        if match.group("math") is not None:
            pieces.append(latex_to_omml(match.group("math"), half_points=BODY_HALF_POINTS))
        elif match.group("cite") is not None:
            pieces.append(citation_field(match.group("cite")))
        elif match.group("bold") is not None:
            pieces.append(text_run(match.group("bold"), bold=True, italic=italic))
        elif match.group("italic") is not None:
            pieces.append(text_run(match.group("italic"), bold=bold, italic=True))
        else:
            pieces.append(text_run(match.group("code"), monospace=True, bold=bold))
        position = match.end()
    pieces.append(text_run(text[position:], bold=bold, italic=italic))
    return "".join(pieces)


# --------------------------------------------------------------------------- #
# Paragraphs
# --------------------------------------------------------------------------- #


def paragraph(
    text: str = "",
    *,
    style: str = "body",
    keep_next: bool = False,
    keep_lines: bool = False,
    raw_runs: str | None = None,
    outline_bookmark: str | None = None,
    bookmark_id: int = 0,
) -> str:
    """One ``w:p`` in a named template style.

    ``keep_next`` is set on any paragraph that must not be separated from what follows it. In this
    report that means every equation lead-in, every figure graphic, and every table caption. Without
    it Word will happily place a caption alone at the foot of a page.
    """
    style_id = _style_id(style)
    properties = [f'<w:pStyle w:val="{style_id}"/>']
    if keep_next:
        properties.append("<w:keepNext/>")
    if keep_lines:
        properties.append("<w:keepLines/>")
    runs = raw_runs if raw_runs is not None else inline(text)
    if outline_bookmark is not None:
        runs = f'<w:bookmarkStart w:id="{bookmark_id}" w:name={quoteattr(outline_bookmark)}/>{runs}<w:bookmarkEnd w:id="{bookmark_id}"/>'
    return f"<w:p><w:pPr>{''.join(properties)}</w:pPr>{runs}</w:p>"


def _style_id(style: str) -> str:
    try:
        return STYLES[style]
    except KeyError:
        raise OoxmlError(f"unknown style key {style!r}; expected one of {sorted(STYLES)}") from None


def heading(level: int, text: str, *, bookmark: str | None = None, bookmark_id: int = 0) -> str:
    """A numbered heading.

    The number itself is supplied by ``numbering.xml`` through the style, not by this function. Typing
    ``2.3.1`` into the text would produce a second, non-matching number as soon as a section moved.
    """
    if level not in (1, 2, 3, 4):
        raise OoxmlError(f"heading level {level} is outside the template's numbered outline (1 to 4)")
    return paragraph(
        text,
        style=f"h{level}",
        keep_next=True,
        keep_lines=True,
        outline_bookmark=bookmark,
        bookmark_id=bookmark_id,
    )


def frontmatter_heading(text: str) -> str:
    """An unnumbered heading, used for Summary, Acknowledgments, Acronyms, and References."""
    return paragraph(text, style="frontmatter", keep_next=True, keep_lines=True)


# --------------------------------------------------------------------------- #
# Equations
# --------------------------------------------------------------------------- #


def equation(latex: str, number: str) -> str:
    """Editable display math with an independent, vertically centred number.

    A borderless row reserves space for the number. True display mode gives
    fractions and operator limits their full size. Automatic line height avoids
    clipping tall fractions, matrices, and multi-line derivations.
    """
    math = latex_to_omml(latex, half_points=24, display=True)
    borders = "".join(f'<w:{side} w:val="nil"/>' for side in ("top", "left", "bottom", "right", "insideH", "insideV"))
    props = (f'<w:pPr><w:pStyle w:val="{STYLES["equation"]}"/><w:keepNext/><w:keepLines/>'
             '<w:spacing w:before="140" w:after="140" w:line="240" w:lineRule="auto"/>'
             '<w:ind w:left="0" w:right="0" w:firstLine="0"/><w:jc w:val="center"/></w:pPr>')
    def cell(width: int, contents: str) -> str:
        return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/><w:vAlign w:val="center"/>'
                '<w:tcMar><w:top w:w="0" w:type="dxa"/><w:left w:w="0" w:type="dxa"/>'
                '<w:bottom w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tcMar>'
                f'</w:tcPr><w:p>{props}{contents}</w:p></w:tc>')
    return ('<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/>'
            '<w:tblLayout w:type="fixed"/><w:tblInd w:w="0" w:type="dxa"/>'
            f'<w:tblBorders>{borders}</w:tblBorders></w:tblPr>'
            '<w:tblGrid><w:gridCol w:w="600"/><w:gridCol w:w="8160"/><w:gridCol w:w="600"/></w:tblGrid>'
            '<w:tr><w:trPr><w:cantSplit/></w:trPr>' + cell(600, "") + cell(8160, math)
            + cell(600, text_run(f"({number})")) + '</w:tr></w:tbl>')


def where_list(definitions: list[tuple[str, str]], *, lead: str = "where") -> str:
    """The symbol glossary that follows an equation in INL reports.

    Each entry renders as ``symbol = definition``. The symbol is compiled as math so that a subscript
    in the glossary matches the subscript in the equation above it. The template's convention is a
    trailing comma on every line and a full stop on the last, which is applied here rather than left to
    the caller, because a missing comma in a list of forty symbols is invisible during review.
    """
    if not definitions:
        raise OoxmlError("a where-list needs at least one definition")
    lines = [paragraph(lead, style="where")]
    last = len(definitions) - 1
    for index, (symbol, meaning) in enumerate(definitions):
        terminator = "." if index == last else ","
        runs = tab_run() + latex_to_omml(symbol, half_points=BODY_HALF_POINTS) + text_run(" = ") + inline(meaning + terminator)
        lines.append(paragraph(style="where", raw_runs=runs))
    return "".join(lines)


# --------------------------------------------------------------------------- #
# Figures and tables
# --------------------------------------------------------------------------- #


def figure_caption(number: str, text: str) -> str:
    """``Figure N. Caption.`` with a non-breaking space, as the template writes it.

    The non-breaking space is what stops Word from leaving ``Figure`` at the end of one line and the
    number at the start of the next. The list of figures is a ``TOC`` field over this style, so the
    caption text is also the entry text.
    """
    body = text if text.rstrip().endswith((".", "?", "!")) else f"{text}."
    runs = text_run(f"Figure\u00a0{number}. ") + inline(body)
    return paragraph(style="figure_caption", raw_runs=runs, keep_lines=True)


def table_caption(number: str, text: str) -> str:
    """``Table N. Caption.`` placed above the table, which is the convention for tables.

    The template defines a separate ``TableCaption`` style whose ``w:next`` is ``Table11``, so it is
    used here rather than reusing the figure caption style. Keeping them distinct also keeps the list of
    figures from collecting table captions, since that listing is a ``TOC`` field over ``FigureCaption``.
    """
    body = text if text.rstrip().endswith((".", "?", "!")) else f"{text}."
    runs = text_run(f"Table\u00a0{number}. ") + inline(body)
    return paragraph(style="table_caption", raw_runs=runs, keep_next=True, keep_lines=True)


def caption(kind: str, number: str, text: str) -> str:
    if kind == "figure":
        return figure_caption(number, text)
    if kind == "table":
        return table_caption(number, text)
    raise OoxmlError(f"caption kind must be 'figure' or 'table', not {kind!r}")


@dataclass(frozen=True, slots=True)
class Cell:
    """One table cell. ``span`` merges columns to the right."""

    text: str
    span: int = 1
    bold: bool = False
    align: str = "left"


_ALIGNMENTS = {"left": "left", "center": "center", "right": "right"}


def _cell_xml(cell: Cell, width_twips: int, *, header: bool) -> str:
    if cell.align not in _ALIGNMENTS:
        raise OoxmlError(f"unknown cell alignment {cell.align!r}")
    span = f'<w:gridSpan w:val="{cell.span}"/>' if cell.span > 1 else ""
    shading = '<w:shd w:val="clear" w:color="auto" w:fill="D9D9D9"/>' if header else ""
    justification = f'<w:jc w:val="{_ALIGNMENTS[cell.align]}"/>' if cell.align != "left" else ""
    runs = inline(cell.text, bold=header or cell.bold)
    # Keep the header with the first row, but let body rows paginate. Chaining
    # every cell to the next paragraph also chains adjacent tables and creates
    # large empty areas in Word and LibreOffice.
    keep_next = '<w:keepNext/>' if header else '<w:keepNext w:val="0"/>'
    content = f'<w:p><w:pPr><w:pStyle w:val="{STYLES["table_text"]}"/>{justification}{keep_next}</w:pPr>{runs}</w:p>'
    return f'<w:tc><w:tcPr><w:tcW w:w="{width_twips}" w:type="dxa"/>{span}{shading}<w:vAlign w:val="center"/></w:tcPr>{content}</w:tc>'


def data_table(
    header: list[Cell],
    rows: list[list[Cell]],
    *,
    column_widths: list[int] | None = None,
    keep_rows_together: bool = False,
) -> str:
    """A bordered grid with a repeating header row.

    ``w:tblHeader`` on the first row is what repeats it when the table breaks across pages. Several
    tables in this report list every module or every defect in the platform and run to several pages, so
    a header that appears only once would make the later pages unreadable.
    """
    if not header:
        raise OoxmlError("a data table needs a header row")
    columns = sum(cell.span for cell in header)
    for index, row in enumerate(rows):
        width = sum(cell.span for cell in row)
        if width != columns:
            raise OoxmlError(f"table row {index} spans {width} columns but the header spans {columns}")
    if column_widths is None:
        # 9360 twips is the template's text width at 1 inch margins on letter paper.
        even = 9360 // columns
        column_widths = [even] * columns
    if len(column_widths) != columns:
        raise OoxmlError(f"{len(column_widths)} widths given for {columns} columns")

    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in column_widths)
    borders = "".join(
        f'<w:{edge} w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    properties = (
        '<w:tblPr><w:tblW w:w="0" w:type="auto"/><w:jc w:val="center"/>'
        f"<w:tblBorders>{borders}</w:tblBorders>"
        '<w:tblLayout w:type="fixed"/>'
        '<w:tblCellMar><w:left w:w="58" w:type="dxa"/><w:right w:w="58" w:type="dxa"/></w:tblCellMar>'
        '<w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="1" w:lastColumn="0"'
        ' w:noHBand="0" w:noVBand="1"/></w:tblPr>'
    )

    def row_xml(cells: list[Cell], *, is_header: bool) -> str:
        offset = 0
        parts: list[str] = []
        for cell in cells:
            width = sum(column_widths[offset : offset + cell.span])
            parts.append(_cell_xml(cell, width, header=is_header))
            offset += cell.span
        row_properties = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>" if is_header else ""
        if keep_rows_together and not is_header:
            row_properties = "<w:trPr><w:cantSplit/></w:trPr>"
        return f"<w:tr>{row_properties}{''.join(parts)}</w:tr>"

    body = row_xml(header, is_header=True) + "".join(row_xml(row, is_header=False) for row in rows)
    return f"<w:tbl>{properties}<w:tblGrid>{grid}</w:tblGrid>{body}</w:tbl>"


# --------------------------------------------------------------------------- #
# Lists
# --------------------------------------------------------------------------- #


def list_paragraph(text: str, *, bullet: str = "\u2022") -> str:
    """A bulleted item.

    The template's own bullet lists are ``BodyText`` paragraphs with the marker typed in. Its
    ``ListBullet`` styles are marked ``semiHidden`` and inherit their marker from ``numbering.xml``,
    which would give generated lists a different indent from the existing ones. The typed marker is
    reproduced here for that reason.
    """
    runs = text_run(f"{bullet}\u2003") + inline(text)
    return paragraph(style="body", raw_runs=runs)


def acronym(abbreviation: str, expansion: str) -> str:
    """One line of the acronym list, which is a hanging-indent paragraph with a tab between fields."""
    runs = text_run(abbreviation) + tab_run() + text_run(expansion)
    return paragraph(style="acronym", raw_runs=runs)


def appendix_opening(letter: str, title: str) -> str:
    """The flysheet page and the title page that open an appendix, as the template builds them.

    Four paragraphs. An empty ``Advance (for Appendix Flysheet)`` paragraph drops 3800 twips so the
    flysheet title sits near the middle of the page. The flysheet title follows, then an explicit page
    break, then the appendix title at the top of the first content page. The template's ``HelpText``
    paragraphs explaining the convention to an author are not reproduced.

    The flysheet title carries the ``Appendix Flysheet Titles`` style, which is one of the styles named
    in the contents field's ``\\t`` switch. That is what puts each appendix in the table of contents, so
    the style is load-bearing rather than cosmetic.

    Line breaks are ``w:br`` runs. A newline inside ``w:t`` is discarded by Word, so writing
    ``"Appendix A\\nTitle"`` would run the two lines together.
    """
    heading_text = inline(title)
    return (
        paragraph(style="flysheet_advance")
        + paragraph(
            style="flysheet_title",
            raw_runs=text_run(f"Appendix {letter}") + break_run() + heading_text,
        )
        + paragraph(style="spacer", raw_runs='<w:r><w:br w:type="page"/></w:r>')
        + paragraph(
            style="appendix_title",
            raw_runs=text_run(f"Appendix {letter}") + break_run() + break_run() + heading_text,
            keep_next=True,
            keep_lines=True,
        )
    )


# --------------------------------------------------------------------------- #
# Style validation
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class StyleReport:
    """Result of comparing :data:`STYLES` against a real ``styles.xml``."""

    present: set[str] = field(default_factory=set)
    missing: set[str] = field(default_factory=set)

    @property
    def ok(self) -> bool:
        return not self.missing


def validate_styles(styles_xml: bytes) -> StyleReport:
    """Check that every style the generator emits is defined by the template.

    A missing style is not an error in Word. The paragraph falls back to Normal and the document opens
    looking plausible but wrong, with no warning anywhere. Checking at build time converts that into a
    failure that names the style.
    """
    defined = set(re.findall(rb'w:styleId="([^"]+)"', styles_xml))
    wanted = {value.encode() for value in STYLES.values()}
    return StyleReport(
        present={value.decode() for value in wanted & defined},
        missing={value.decode() for value in wanted - defined},
    )
