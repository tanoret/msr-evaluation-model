"""Write the report by cloning the template package and replacing only what changes.

Why cloning and not building a document from scratch
---------------------------------------------------
``ART_MSR_M3_FY25.docx`` carries 240 paragraph styles, a numbering definition that drives the numbered
heading outline, six headers, eight footers, a theme, a font table, and a bibliography store. Recreating
those would mean reproducing roughly 240 kB of hand-tuned formatting, and any difference would show up
as a document that is visibly not an INL report. Cloning the package means the formatting is not
reproduced at all. It is inherited.

What is replaced
----------------
``word/document.xml``
    The body content. The front matter is kept from the template because it holds the cover page, the
    disclaimer, the title page, the revision log, and the section breaks that establish roman numbering
    for the front matter and arabic numbering for the body. Chapters and appendices are replaced.
``word/footer9.xml`` and upward
    One footer per appendix. The template's appendix footers carry the literal text ``Appendix A`` and
    ``Appendix B``, so it supports exactly two. Generating a footer per appendix lifts that limit. The
    template's own two become unreferenced, which is the state ``header6.xml`` and ``footer6.xml`` are
    already in.
``customXml/item1.xml``
    The bibliography store that Word's ``CITATION`` and ``BIBLIOGRAPHY`` fields read.
``docProps/core.xml``
    Title, author, and dates.
``docProps/app.xml``
    Page and word counts are removed rather than guessed. Word recomputes them on save, and a stale
    count in the properties pane is worse than an absent one.

What is deliberately kept
-------------------------
The 20 images in ``word/media`` are left in place even though the generated body does not reference all
of them. An unreferenced part is valid in an OOXML package, and removing images means editing
``word/_rels/document.xml.rels`` and ``[Content_Types].xml`` in step, which risks breaking the
relationship ids that the kept front matter still uses.
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
import struct
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from msr_em.report import ooxml
from msr_em.report.ooxml import validate_styles

__all__ = [
    "AppendixFooters",
    "DocumentProperties",
    "PackageError",
    "TemplateLayout",
    "appendix_footers",
    "read_layout",
    "write_report",
]

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

#: Parts the writer replaces. Anything not listed is copied byte for byte.
_DOCUMENT = "word/document.xml"
_BIBLIOGRAPHY = "customXml/item1.xml"
_CORE_PROPERTIES = "docProps/core.xml"
_APP_PROPERTIES = "docProps/app.xml"
_STYLES = "word/styles.xml"
_CONTENT_TYPES = "[Content_Types].xml"
_DOCUMENT_RELS = "word/_rels/document.xml.rels"
#: The template's Appendix A footer, cloned once per generated appendix.
_APPENDIX_FOOTER = "word/footer7.xml"

_RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_FOOTER_RELATIONSHIP = f"{_RELATIONSHIPS_NS}/footer"
_FOOTER_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"
_IMAGE_RELATIONSHIP = f"{_RELATIONSHIPS_NS}/image"


class PackageError(RuntimeError):
    """Raised when the template does not have the structure the writer relies on."""


# --------------------------------------------------------------------------- #
# Template layout
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class TemplateLayout:
    """The pieces of the template's ``document.xml`` the writer keeps, and where generated content goes.

    ``document.xml`` is split at boundaries in the raw text rather than parsed into a tree. A round trip
    through ``ElementTree`` would rewrite every namespace prefix in the file and turn a small diff into a
    total rewrite. It would also drop the ``w:rsid`` revision-save ids, so a reviewer diffing the
    generated file against the template would see every line change rather than only the content.

    Why the section breaks are kept verbatim
    ----------------------------------------
    An inline ``sectPr`` describes the section that *ends* at that paragraph, and the template uses four
    sections below the front matter: the body, a blank separator page, and one per appendix. Only the
    body's carries ``<w:pgNumType w:start="1"/>`` with the body header and footer, so it is the element
    that restarts page numbering in arabic at chapter 1. Dropping it leaves the body numbered in roman
    numerals continuing from the front matter, with the front matter's header, and Word reports nothing.
    Reproducing it by hand would mean reproducing the page size, margins, footnote numbering, and the two
    relationship ids as well.
    """

    #: ``<w:document>`` through the last front-matter section break, plus any bookmark ends it is owed.
    prologue: str
    #: The bare ``<w:sectPr>`` that closes the chapters: arabic numbering from 1, body header and footer.
    body_section: str
    #: The blank separator page between the body and the appendices, including the break that closes it.
    blank_page: str
    #: The bare ``<w:sectPr>`` that closes one appendix. Its footer reference is rebound per appendix.
    appendix_section: str
    #: The bare final ``<w:sectPr>``, which closes whichever section is last.
    final_section: str
    #: ``</w:body></w:document>``.
    tail: str
    #: Raw ``styles.xml``, used to check that every style the generator emits is defined.
    styles: bytes
    #: The template's Appendix A footer, cloned once per generated appendix.
    appendix_footer: bytes

    def assemble(self, body: str, appendices: Sequence[str] = (), footer_ids: Sequence[str] = ()) -> str:
        """Splice generated content between the kept front matter and the kept section breaks.

        ``footer_ids`` are relationship ids, one per appendix, produced by :func:`appendix_footers`. Each
        appendix is closed by its own section break carrying its own footer, because the footer prints the
        appendix letter as literal text.

        The last section of a document is closed by a body-level ``sectPr`` rather than by a paragraph, so
        the last appendix, or the body when there are none, is closed by :attr:`final_section`.
        """
        if len(footer_ids) != len(appendices):
            raise PackageError(
                f"{len(footer_ids)} appendix footers for {len(appendices)} appendices; "
                "each appendix needs its own footer so its pages are labelled correctly"
            )
        if not appendices:
            # A single body section, closed by the final sectPr, which must therefore be the body's own.
            return self.prologue + body + self.body_section + self.tail
        parts = [self.prologue, body, _section_paragraph(self.body_section), self.blank_page]
        for appendix, identifier in zip(appendices[:-1], footer_ids[:-1], strict=True):
            parts.append(appendix)
            parts.append(_section_paragraph(_with_footer(self.appendix_section, identifier)))
        parts.append(appendices[-1])
        parts.append(_with_footer(self.final_section, footer_ids[-1]))
        parts.append(self.tail)
        return "".join(parts)

    def with_front_matter(self, fields: dict[str, str]) -> TemplateLayout:
        """Return a copy whose named front-matter bookmarks carry ``fields``.

        The cover page, the title page, and the chapter title all read the report title, the report
        number, and the date through ``REF`` fields pointing at these bookmarks. Setting the bookmark is
        therefore the only edit needed, and it is the only edit that cannot leave two pages disagreeing
        about what the report is called.
        """
        prologue = self.prologue
        for name, value in fields.items():
            prologue = _substitute_bookmark(prologue, name, value)
        # REF fields retain a cached display value until Word updates them. Replace
        # those values as well so the file is correct in viewers that never update.
        def refresh_cached_text(match: re.Match[str]) -> str:
            paragraph = match.group(0)
            style = _style_of(paragraph)
            field = None
            if style == "TP-title":
                field = "Title"
            elif style == "TP-date":
                field = "Date"
            elif style in {"TP-jobnumber", "SignaturePage-jobnumber"}:
                if "REF Revision" in paragraph or "Revision X" in paragraph:
                    return ""
                field = "Job_number"
            elif style == "CP-jobnumber" and "Revision" in "".join(re.findall(r'<w:t[^>]*>(.*?)</w:t>', paragraph, re.DOTALL)):
                return ""
            if field is None or field not in fields:
                return paragraph
            value = escape(fields[field])
            first = True

            def replace_text(text_match: re.Match[str]) -> str:
                nonlocal first
                replacement = value if first else ""
                first = False
                return text_match.group(1) + replacement + text_match.group(3)

            paragraph = re.sub(r'(<w:t(?:\s+[^>]*)?>)(.*?)(</w:t>)', replace_text, paragraph, flags=re.DOTALL)
            return paragraph.replace("<w:noBreakHyphen/>", "")

        prologue = re.sub(r'<w:p\b.*?</w:p>', refresh_cached_text, prologue, flags=re.DOTALL)
        # The template stores a second author on the next paragraph inside the same bookmark.
        # Remove that inherited author while preserving the affiliation and bookmark end.
        if "Author" in fields:
            prologue = re.sub(
                r'<w:p\b[^>]*><w:pPr><w:pStyle w:val="CP-authors"/></w:pPr><w:r><w:t>Mauricio Tano</w:t></w:r></w:p>',
                "",
                prologue,
                count=1,
            )
            title_author = re.search(r'<w:p\b(?:(?!</w:p>).)*REF Author(?:(?!</w:p>).)*</w:p>', prologue, re.DOTALL)
            if title_author:
                updated = title_author.group(0)
                updated = updated.replace('<w:t>Samuel Walker</w:t>', f'<w:t>{escape(fields["Author"])}</w:t>')
                updated = updated.replace('<w:t>,</w:t>', '')
                updated = updated.replace('<w:t xml:space="preserve"> and</w:t>', '')
                prologue = prologue[: title_author.start()] + updated + prologue[title_author.end() :]
            prologue = re.sub(
                r'<w:p\b[^>]*><w:pPr><w:pStyle w:val="TP-authors"/></w:pPr><w:r><w:t>Mauricio Tano</w:t></w:r></w:p>',
                "",
                prologue,
                count=1,
            )
        prologue = prologue.replace('<w:t>Michelle T. Sharp</w:t>', '<w:t></w:t>')
        prologue = prologue.replace('<w:t>Kip. L Kleimenhagen</w:t>', '<w:t></w:t>')
        prologue = prologue.replace('<w:t xml:space="preserve">Kip. L </w:t>', '<w:t></w:t>')
        prologue = prologue.replace('<w:t>Kleimenhagen</w:t>', '<w:t></w:t>')
        if "Job_number" in fields:
            prologue = re.sub(r'(<w:bookmarkEnd w:id="5"/>)(<w:r><w:t>]</w:t></w:r>)', r'\1', prologue, count=1)
        return replace(self, prologue=prologue)

    def with_generated_front_matter(self, generated: str) -> TemplateLayout:
        """Replace the prior report's summary, contents, figures, and acronyms."""
        opening = self.prologue.index("<w:body>") + len("<w:body>")
        head, blocks = self.prologue[:opening], _split_blocks(self.prologue[opening:])
        start = next(
            (index for index, block in enumerate(blocks) if _style_of(block) == "HeadingFrontmatter" and ">Summary<" in block),
            None,
        )
        if start is None:
            raise PackageError("the template front matter has no Summary heading")
        end = max(index for index, block in enumerate(blocks) if "<w:sectPr" in block)
        if end <= start:
            raise PackageError("the front matter has no closing section break")
        prologue = head + "".join(blocks[:start]) + generated + "".join(blocks[end:])
        opened = set(re.findall(r'<w:bookmarkStart w:id="(\d+)"', prologue))
        closed = set(re.findall(r'<w:bookmarkEnd w:id="(\d+)"', prologue))
        for identifier in closed - opened:
            prologue = prologue.replace(f'<w:bookmarkEnd w:id="{identifier}"/>', "")
        for identifier in sorted(opened - closed, key=int):
            prologue += f'<w:bookmarkEnd w:id="{identifier}"/>'
        return replace(self, prologue=prologue)


def read_layout(template: Path) -> TemplateLayout:
    """Split the template into the parts kept and the region replaced.

    Every boundary is found by content rather than by index. The body starts at the first ``Title``
    paragraph. The body's section break is the one declaring ``<w:pgNumType w:start="1"/>``, which is the
    only section in the document that restarts arabic numbering. The blank separator page runs from there
    to the next section break. An appendix section break is one that binds a default footer. Hard-coded
    indices would be shorter, but they silently select the wrong paragraph the first time anyone edits
    the front matter, and the failure would be a report with its cover page in the middle.

    The template's own Appendix A and Appendix B are discarded, along with the ``HelpText`` paragraphs
    that explain to an author how to fill them in. Shipping those would put laboratory boilerplate in
    the report.
    """
    if not template.is_file():
        raise PackageError(f"template not found: {template}")
    with zipfile.ZipFile(template) as archive:
        names = set(archive.namelist())
        for required in (_DOCUMENT, _STYLES, _BIBLIOGRAPHY, _APPENDIX_FOOTER):
            if required not in names:
                raise PackageError(f"{template.name} has no {required}; it is not the expected template")
        document = archive.read(_DOCUMENT).decode("utf-8")
        styles = archive.read(_STYLES)
        appendix_footer = archive.read(_APPENDIX_FOOTER)

    body_open = document.index("<w:body>") + len("<w:body>")
    body_close = document.rindex("</w:body>")
    head, body, tail = document[:body_open], document[body_open:body_close], document[body_close:]

    blocks = _split_blocks(body)
    start = _index_of_body_start(blocks)
    body_index = _index_of_body_section(blocks, start)
    separator = _index_of_next_section(blocks, body_index)
    appendix_index = _index_of_appendix_section(blocks, separator)

    prologue = head + "".join(blocks[:start])
    return TemplateLayout(
        prologue=prologue + _unclosed_bookmark_ends(prologue),
        body_section=_section_of(blocks[body_index]),
        # The separator paragraphs sit between the two breaks, and the break that closes them is stripped
        # of its own section properties so the caller supplies the ordering.
        blank_page="".join(blocks[body_index + 1 : separator]) + _section_paragraph(_section_of(blocks[separator])),
        appendix_section=_section_of(blocks[appendix_index]),
        final_section=_section_of(blocks[_index_of_final_section(blocks)]),
        tail=tail,
        styles=styles,
        appendix_footer=appendix_footer,
    )


_SECTION_PATTERN = re.compile(r"<w:sectPr\b.*?</w:sectPr>", re.DOTALL)


def _section_of(block: str) -> str:
    """The bare ``<w:sectPr>`` element inside ``block``.

    Taking the element rather than the whole paragraph discards the runs that happen to share it. In the
    template the body's section break lives on the last paragraph of the bibliography, so keeping the
    paragraph would carry a stale reference entry into the generated report.
    """
    match = _SECTION_PATTERN.search(block)
    if match is None:
        raise PackageError("expected a sectPr in this block; the template structure has changed")
    return match.group(0)


def _section_paragraph(section: str) -> str:
    """An otherwise empty paragraph carrying ``section``, which is how a section break is written."""
    return f"<w:p><w:pPr>{section}</w:pPr></w:p>"


_FOOTER_REFERENCE_PATTERN = re.compile(r'<w:footerReference w:type="default" r:id="rId\d+"\s*/>')


def _with_footer(section: str, relationship_id: str) -> str:
    """Point ``section`` at ``relationship_id`` for its default footer.

    The footer carries the appendix letter as literal text, so a section bound to the wrong footer prints
    the wrong letter on every one of its pages. Rewriting the id is the whole binding.
    """
    replacement = f'<w:footerReference w:type="default" r:id="{relationship_id}"/>'
    updated, count = _FOOTER_REFERENCE_PATTERN.subn(replacement, section, count=1)
    if count != 1:
        raise PackageError(
            "the kept appendix section break has no default footer reference to rebind; "
            "the template's appendix sections are expected to bind one each"
        )
    return updated


def _unclosed_bookmark_ends(prologue: str) -> str:
    """``bookmarkEnd`` markers for bookmarks the kept front matter opens and does not close.

    The template opens ``_Hlk169098637`` in the front matter and closes it near the end of Appendix B,
    which the writer discards. An unclosed bookmark makes Word repair the document on open, and a repair
    silently drops content.
    """
    opened = dict(re.findall(r'<w:bookmarkStart w:id="(\d+)" w:name="([^"]*)"', prologue))
    closed = set(re.findall(r'<w:bookmarkEnd w:id="(\d+)"\s*/>', prologue))
    return "".join(f'<w:bookmarkEnd w:id="{identifier}"/>' for identifier in opened if identifier not in closed)


_BLOCK_PATTERN = re.compile(
    r"<w:p\b[^>]*/>|<w:p\b.*?</w:p>|<w:tbl\b.*?</w:tbl>|<w:sdt\b.*?</w:sdt>"
    r"|<w:bookmarkStart\b[^>]*/>|<w:bookmarkEnd\b[^>]*/>|<w:sectPr\b.*?</w:sectPr>",
    re.DOTALL,
)


def _split_blocks(body: str) -> list[str]:
    """Split the body into top-level blocks, keeping every character.

    Nested ``w:p`` inside a ``w:tbl`` is not a problem here because the table alternative appears before
    any paragraph inside it can be matched, and the regex is non-greedy up to the matching close tag of
    the outer element. Text between blocks is preserved so the reassembled document is byte-identical
    when the replaced region is empty, which :mod:`tests.test_report_package` asserts.
    """
    blocks: list[str] = []
    position = 0
    for match in _BLOCK_PATTERN.finditer(body):
        if match.start() < position:
            continue  # inside a block already taken, for instance a paragraph within a table
        if match.start() > position:
            blocks.append(body[position : match.start()])
        blocks.append(match.group(0))
        position = match.end()
    if position < len(body):
        blocks.append(body[position:])
    return blocks


def _style_of(block: str) -> str | None:
    match = re.search(r'<w:pStyle w:val="([^"]+)"', block)
    return match.group(1) if match else None


_MARKER_PATTERN = re.compile(r"<w:bookmark(?:Start|End)\b[^>]*/>")


def _substitute_bookmark(xml: str, name: str, text: str) -> str:
    """Replace the runs inside the named bookmark with a single run carrying ``text``.

    The region ends at the matching ``bookmarkEnd`` or at the end of the paragraph, whichever comes
    first. Both cases occur in the template. The ``Title`` bookmark closes inside its paragraph, while
    ``Author`` has its ``bookmarkEnd`` several paragraphs later, and replacing everything up to that
    point would delete the sponsor block. Any bookmark markers inside the region are preserved, because
    the template's ``_Ref`` and ``_Toc`` targets sit there and other fields point at them.
    """
    start = re.search(rf'<w:bookmarkStart[^>]*w:name="{re.escape(name)}"\s*/>', xml)
    if start is None:
        raise PackageError(f"the template has no bookmark named {name!r}")
    identifier = re.search(r'w:id="(\d+)"', start.group(0))
    if identifier is None:
        raise PackageError(f"bookmark {name!r} has no w:id; cannot find where it ends")
    closing = xml.find(f'<w:bookmarkEnd w:id="{identifier.group(1)}"/>', start.end())
    paragraph_end = xml.find("</w:p>", start.end())
    if paragraph_end == -1:
        raise PackageError(f"bookmark {name!r} is not inside a paragraph")
    stop = paragraph_end if closing == -1 else min(closing, paragraph_end)

    region = xml[start.end() : stop]
    kept = "".join(_MARKER_PATTERN.findall(region))
    replacement = kept + f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
    return xml[: start.end()] + replacement + xml[stop:]


def _index_of_body_start(blocks: list[str]) -> int:
    """The first ``Title`` paragraph, which is where chapter 1 begins in the template."""
    for index, block in enumerate(blocks):
        if block.startswith("<w:p") and _style_of(block) == "Title":
            return index
    raise PackageError("no paragraph in the Title style; cannot locate the start of the report body")


def _index_of_body_section(blocks: list[str], after: int) -> int:
    """The section break that restarts arabic page numbering, which is the one closing the body.

    ``<w:pgNumType w:start="1"/>`` is the marker. The cover and title pages carry it too, which is why
    the search starts at ``after``, the first ``Title`` paragraph. Past that point the front matter is
    numbered in lower roman, so the next section to restart at 1 is the body's.

    In the template this break sits on the last paragraph of the bibliography content control, several
    hundred paragraphs from anything that looks like a boundary, which is why it is found by what it does
    rather than by where it is. It is the only break that binds the body header and footer, so losing it
    numbers the whole report in roman numerals and Word reports nothing.
    """
    for index in range(after, len(blocks)):
        if '<w:pgNumType w:start="1"/>' in blocks[index]:
            return index
    raise PackageError(
        'no section break declaring <w:pgNumType w:start="1"/>; the writer cannot find the break that '
        "restarts page numbering in arabic at chapter 1"
    )


def _index_of_next_section(blocks: list[str], after: int) -> int:
    for index in range(after + 1, len(blocks)):
        if "<w:sectPr" in blocks[index]:
            return index
    raise PackageError("no section break after the body; cannot locate the blank separator page")


def _index_of_appendix_section(blocks: list[str], after: int) -> int:
    """The first section break past ``after`` that binds a default footer, which closes one appendix.

    A footer binding is the marker because it is what distinguishes an appendix section from the others.
    The appendix footer prints the appendix letter, so every appendix has one and nothing else does.
    """
    for index in range(after + 1, len(blocks)):
        if "<w:sectPr" in blocks[index] and _FOOTER_REFERENCE_PATTERN.search(blocks[index]):
            return index
    raise PackageError("no appendix section break binding a footer; cannot separate appendix sections")


def _index_of_final_section(blocks: list[str]) -> int:
    """The body-level ``sectPr`` that closes the document."""
    for index in reversed(range(len(blocks))):
        if blocks[index].startswith("<w:sectPr"):
            return index
    raise PackageError("no body-level sectPr; the template does not have a final section")


# --------------------------------------------------------------------------- #
# Appendix footers
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class AppendixFooters:
    """Generated footer parts, one per appendix, with the package edits that register them."""

    #: Relationship id per appendix, in appendix order.
    relationship_ids: tuple[str, ...]
    #: New part name to part bytes.
    parts: dict[str, bytes]
    #: ``<Relationship .../>`` elements to add to ``word/_rels/document.xml.rels``.
    relationships: str
    #: ``<Override .../>`` elements to add to ``[Content_Types].xml``.
    overrides: str


#: The literal appendix name in the cloned footer, which is what makes it appendix-specific.
_FOOTER_LABEL_PATTERN = re.compile(r"<w:t>Appendix [A-Z]</w:t>")


def appendix_footers(letters: Sequence[str], template_footer: bytes, *, first_index: int, first_relationship: int) -> AppendixFooters:
    """Clone ``template_footer`` once per appendix letter.

    The template's appendix footers print the appendix letter as literal text, so there is one footer per
    appendix and the template supplies two. Cloning makes the count follow the report rather than the
    template. ``first_index`` and ``first_relationship`` are the next free footer number and the next
    free ``rId``, both read from the template so no existing part or id is overwritten.
    """
    if not letters:
        return AppendixFooters(relationship_ids=(), parts={}, relationships="", overrides="")
    if not _FOOTER_LABEL_PATTERN.search(template_footer.decode("utf-8")):
        raise PackageError(f"{_APPENDIX_FOOTER} has no 'Appendix X' text run to relabel; the per-appendix footer cannot be generated")

    identifiers: list[str] = []
    parts: dict[str, bytes] = {}
    relationships: list[str] = []
    overrides: list[str] = []
    for offset, letter in enumerate(letters):
        part = f"word/footer{first_index + offset}.xml"
        identifier = f"rId{first_relationship + offset}"
        text = template_footer.decode("utf-8")
        parts[part] = _FOOTER_LABEL_PATTERN.sub(f"<w:t>Appendix {escape(letter)}</w:t>", text, count=1).encode("utf-8")
        relationships.append(f'<Relationship Id="{identifier}" Type="{_FOOTER_RELATIONSHIP}" Target="{part.removeprefix("word/")}"/>')
        overrides.append(f'<Override PartName="/{part}" ContentType="{_FOOTER_CONTENT_TYPE}"/>')
        identifiers.append(identifier)
    return AppendixFooters(
        relationship_ids=tuple(identifiers),
        parts=parts,
        relationships="".join(relationships),
        overrides="".join(overrides),
    )


def _next_free_slots(archive: zipfile.ZipFile) -> tuple[int, int]:
    """The next unused footer number and the next unused ``rId`` in the template.

    Reusing either would silently rebind an existing part. Word does not report the collision; the
    affected section simply shows the wrong footer.
    """
    footers = [int(match.group(1)) for name in archive.namelist() if (match := re.fullmatch(r"word/footer(\d+)\.xml", name))]
    rels = archive.read(_DOCUMENT_RELS).decode("utf-8")
    identifiers = [int(value) for value in re.findall(r'Id="rId(\d+)"', rels)]
    return max(footers, default=0) + 1, max(identifiers, default=0) + 1


def _add_relationships(rels_xml: bytes, additions: str) -> bytes:
    text = rels_xml.decode("utf-8")
    if "</Relationships>" not in text:
        raise PackageError(f"{_DOCUMENT_RELS} has no </Relationships> to insert before")
    return text.replace("</Relationships>", additions + "</Relationships>", 1).encode("utf-8")


def _add_content_types(content_types_xml: bytes, additions: str) -> bytes:
    text = content_types_xml.decode("utf-8")
    if "</Types>" not in text:
        raise PackageError(f"{_CONTENT_TYPES} has no </Types> to insert before")
    return text.replace("</Types>", additions + "</Types>", 1).encode("utf-8")


def _request_field_update(settings_xml: bytes) -> bytes:
    """Ask Word to refresh TOC, figure list, references, and cached REF fields."""
    text = settings_xml.decode("utf-8")
    if "</w:settings>" not in text:
        raise PackageError("word/settings.xml has no settings root closing tag")
    text = re.sub(r'<w:updateFields\b[^>]*/>', "", text)
    return text.replace("</w:settings>", '<w:updateFields w:val="true"/></w:settings>', 1).encode("utf-8")


def _cache_bibliography(document: str, bibliography_xml: bytes) -> str:
    """Populate readable field results before Word first opens the document.

    Citation and bibliography field instructions remain editable. Their cached
    results make the report complete in viewers that do not update Word fields.
    """
    namespace = "{http://schemas.openxmlformats.org/officeDocument/2006/bibliography}"
    sources = {source.findtext(namespace + "Tag"): source
               for source in ElementTree.fromstring(bibliography_xml).findall(namespace + "Source")}
    tags = list(dict.fromkeys(re.findall(r" CITATION ([A-Za-z][A-Za-z0-9]+) ", document)))
    entries: list[tuple[str, str]] = []
    for tag in tags:
        source = sources.get(tag)
        if source is None:
            raise PackageError(f"citation {tag} has no bibliography source")
        def value(name: str) -> str:
            return source.findtext(namespace + name, "")
        people = source.findall(f".//{namespace}Person")
        last_names = [person.findtext(namespace + "Last", "") for person in people]
        corporate = source.findtext(f".//{namespace}Corporate", "")
        title = value("Title")
        author = (last_names[0] if len(last_names) == 1 else
                  " & ".join(last_names) if len(last_names) == 2 else
                  last_names[0] + " et al.") if last_names else corporate or value("Institution") or title
        year = value("Year") or "n.d."
        original = ooxml.citation_field(tag)
        cached = ooxml._field(f" CITATION {tag} \\l 1033 ", result=f"({author}, {year})", dirty=False)
        document = document.replace(original, cached)
        authors = []
        for person in people:
            first = person.findtext(namespace + "First", "")
            middle = person.findtext(namespace + "Middle", "")
            initials = " ".join(part[0] + "." for part in (first + " " + middle).split() if part)
            authors.append(person.findtext(namespace + "Last", "") + (", " + initials if initials else ""))
        byline = ", ".join(authors) or corporate or value("Institution")
        publication = ", ".join(filter(None, (value("JournalName"), value("Volume"), value("Issue"), value("Pages"))))
        details = ". ".join(filter(None, (publication, value("Publisher"), value("StandardNumber"), value("URL"))))
        entry = f"{byline + '. ' if byline else ''}({year}). {title}." + (f" {details}." if details else "")
        entries.append((author.casefold() + year + title, entry))
    if entries:
        paragraphs = [ooxml.paragraph(entry, style="bibliography") for _, entry in sorted(entries)]
        # One complex bibliography field spans all of its cached result paragraphs.
        start = '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> BIBLIOGRAPHY </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        first_close = paragraphs[0].index('</w:pPr>') + len('</w:pPr>')
        paragraphs[0] = paragraphs[0][:first_close] + start + paragraphs[0][first_close:]
        paragraphs[-1] = paragraphs[-1].replace('</w:p>', '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
        document = document.replace(ooxml.bibliography_field(), ''.join(paragraphs))
    return document


def _figure_drawing(relationship_id: str, image_index: int, description: str, pixel_size: tuple[int, int]) -> str:
    """Inline DrawingML picture sized to the template's text column."""
    width = 5_852_160  # 6.4 inches, inside the 6.5-inch body width.
    height = round(width * pixel_size[1] / pixel_size[0])
    return (
        '<w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{width}" cy="{height}"/>'
        f'<wp:docPr id="{100000 + image_index}" name="Report figure {image_index}" descr="{escape(description)}"/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:nvPicPr><pic:cNvPr id="0" name="Figure"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{relationship_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
        '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
    )


def _embed_figure(body: str, placeholder: str, relationship_id: str, image_index: int, label: str, pixel_size: tuple[int, int]) -> str:
    old = ooxml.paragraph(f"[{placeholder}]", style="figure_graphic", keep_next=True, keep_lines=True)
    if body.count(old) != 1:
        raise PackageError(f"figure placeholder for {label} occurs {body.count(old)} times")
    new = old.replace(ooxml.inline(f"[{placeholder}]"), _figure_drawing(relationship_id, image_index, label, pixel_size))
    return body.replace(old, new, 1)


# --------------------------------------------------------------------------- #
# Document properties
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class DocumentProperties:
    title: str
    author: str
    subject: str
    keywords: str
    identifier: str
    created: dt.date

    def core_xml(self) -> bytes:
        stamp = f"{self.created.isoformat()}T00:00:00Z"
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            "<cp:coreProperties"
            ' xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
            ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
            ' xmlns:dcterms="http://purl.org/dc/terms/"'
            ' xmlns:dcmitype="http://purl.org/dc/dcmitype/"'
            ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f"<dc:title>{escape(self.title)}</dc:title>"
            f"<dc:subject>{escape(self.subject)}</dc:subject>"
            f"<dc:creator>{escape(self.author)}</dc:creator>"
            f"<cp:keywords>{escape(self.keywords)}</cp:keywords>"
            f"<cp:lastModifiedBy>{escape(self.author)}</cp:lastModifiedBy>"
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{stamp}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{stamp}</dcterms:modified>'
            f"<cp:category>{escape(self.identifier)}</cp:category>"
            "</cp:coreProperties>"
        ).encode()


_STALE_COUNT_PATTERN = re.compile(r"<(Pages|Words|Characters|Lines|Paragraphs|CharactersWithSpaces)>[^<]*</\1>")


def _refresh_app_properties(app_xml: bytes) -> bytes:
    """Zero the cached statistics the template inherited from the FY25 report.

    Leaving them would advertise a 42-page, 8,937-word document in the properties pane of a file that is
    several hundred pages long. Word recalculates all six on the next save.
    """
    text = app_xml.decode("utf-8")
    text = _STALE_COUNT_PATTERN.sub(lambda match: f"<{match.group(1)}>0</{match.group(1)}>", text)
    # The cached heading list belongs to the old outline and would populate the navigation pane wrongly.
    text = re.sub(r"<TitlesOfParts>.*?</TitlesOfParts>", "", text, flags=re.DOTALL)
    text = re.sub(r"<HeadingPairs>.*?</HeadingPairs>", "", text, flags=re.DOTALL)
    return text.encode("utf-8")


# --------------------------------------------------------------------------- #
# Writer
# --------------------------------------------------------------------------- #


def write_report(
    *,
    template: Path,
    destination: Path,
    body: str,
    bibliography_xml: bytes,
    properties: DocumentProperties,
    appendices: Sequence[str] = (),
    appendix_letters: Sequence[str] = (),
    front_matter: dict[str, str] | None = None,
    generated_front_matter: str | None = None,
    figures: Sequence[tuple[str, str, bytes]] = (),
) -> Path:
    """Clone ``template`` into ``destination`` with ``body`` as the chapters and ``appendices`` after it.

    ``appendices`` and ``appendix_letters`` are parallel sequences. The letters are needed separately
    because each appendix gets its own footer part carrying its letter as literal text, and that text
    cannot be recovered from the rendered XML.

    ``front_matter`` sets the named cover-page bookmarks, for instance ``{"Title": ..., "Date": ...}``.

    The write goes to a temporary file in the destination directory and is moved into place at the end.
    A build that fails halfway therefore leaves the previous good report intact rather than a truncated
    archive that Word reports as corrupt.
    """
    if len(appendices) != len(appendix_letters):
        raise PackageError(f"{len(appendices)} appendix bodies and {len(appendix_letters)} letters; they must correspond")
    layout = read_layout(template)
    if front_matter:
        layout = layout.with_front_matter(front_matter)
    if generated_front_matter is not None:
        layout = layout.with_generated_front_matter(generated_front_matter)
    report = validate_styles(layout.styles)
    if not report.ok:
        raise PackageError(
            f"the generator emits styles the template does not define: {sorted(report.missing)}. "
            "Word would silently fall back to Normal and lose the INL formatting."
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.with_suffix(".partial")
    with zipfile.ZipFile(template) as source, zipfile.ZipFile(staging, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        footer_index, relationship_index = _next_free_slots(source)
        footers = appendix_footers(
            appendix_letters,
            layout.appendix_footer,
            first_index=footer_index,
            first_relationship=relationship_index,
        )
        figure_relationships: list[str] = []
        figure_parts: dict[str, bytes] = {}
        for image_index, (label, placeholder, png) in enumerate(figures, 1):
            if not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise PackageError(f"figure {label} is not a PNG")
            relationship_id = f"rId{relationship_index + len(footers.relationship_ids) + image_index - 1}"
            part = f"word/media/report_figure_{image_index}.png"
            figure_parts[part] = png
            figure_relationships.append(
                f'<Relationship Id="{relationship_id}" Type="{_IMAGE_RELATIONSHIP}" Target="media/report_figure_{image_index}.png"/>'
            )
            pixel_size = struct.unpack(">II", png[16:24])
            body = _embed_figure(body, placeholder, relationship_id, image_index, label, pixel_size)
        relationships = footers.relationships + "".join(figure_relationships)
        document = layout.assemble(body, appendices, footers.relationship_ids)
        document = _cache_bibliography(document, bibliography_xml)
        _reject_unbalanced_tags(document)
        _reject_invalid_body_children(document)
        _reject_unbalanced_bookmarks(document)

        replacements = {
            _DOCUMENT: document.encode("utf-8"),
            _BIBLIOGRAPHY: bibliography_xml,
            _CORE_PROPERTIES: properties.core_xml(),
        }
        for item in source.infolist():
            if item.filename in replacements:
                output.writestr(item.filename, replacements[item.filename])
            elif item.filename == _APP_PROPERTIES:
                output.writestr(item.filename, _refresh_app_properties(source.read(item)))
            elif item.filename == "word/settings.xml":
                output.writestr(item.filename, _request_field_update(source.read(item)))
            elif item.filename == _DOCUMENT_RELS and relationships:
                output.writestr(item.filename, _add_relationships(source.read(item), relationships))
            elif item.filename == _CONTENT_TYPES and footers.overrides:
                output.writestr(item.filename, _add_content_types(source.read(item), footers.overrides))
            else:
                # Copy through without recompressing; the 5 MB of images dominate the archive.
                output.writestr(item, source.read(item))
        for name, payload in footers.parts.items():
            output.writestr(name, payload)
        for name, payload in figure_parts.items():
            output.writestr(name, payload)
    shutil.move(str(staging), str(destination))
    return destination


_TAG_PATTERN = re.compile(r"<(/?)(w:[A-Za-z]+|m:[A-Za-z]+)(\s[^>]*?)?(/?)>")


def _reject_unbalanced_tags(document: str) -> None:
    """Fail on mismatched ``w:`` or ``m:`` elements before the archive is written.

    Word does not report a parse error for a malformed ``document.xml``. It reports the file as corrupt
    and offers to recover it, which discards the body. Catching the imbalance here names the element,
    which is the difference between a five-minute fix and reading 500 kB of XML by hand.
    """
    stack: list[str] = []
    for match in _TAG_PATTERN.finditer(document):
        closing, name, _, self_closing = match.groups()
        if self_closing:
            continue
        if not closing:
            stack.append(name)
            continue
        if not stack:
            raise PackageError(f"closing </{name}> with nothing open")
        opened = stack.pop()
        if opened != name:
            raise PackageError(f"</{name}> closes <{opened}>; the generated body is not well formed")
    if stack:
        raise PackageError(f"unclosed elements at end of document: {stack[-5:]}")


#: Elements that may appear as direct children of ``w:body``. Anything else makes Word repair the file.
_BODY_CHILDREN = frozenset(
    {
        "p",
        "tbl",
        "sdt",
        "sectPr",
        "bookmarkStart",
        "bookmarkEnd",
        "commentRangeStart",
        "commentRangeEnd",
        "proofErr",
        "permStart",
        "permEnd",
        "customXmlInsRangeStart",
        "customXmlInsRangeEnd",
        "ins",
        "del",
        "moveFrom",
        "moveTo",
        "altChunk",
    }
)


def _reject_invalid_body_children(document: str) -> None:
    """Parse the document and reject any element that is not legal directly inside ``w:body``.

    The mistake this catches is emitting runs where a paragraph is required, which is easy to do because
    a field and a paragraph both look like content. Word's response is to declare the document unreadable
    and offer to repair it, and the repair discards the body without saying what it dropped.

    Parsing here also checks well formedness against a real XML parser rather than the tag counter in
    :func:`_reject_unbalanced_tags`, which only matches ``w:`` and ``m:`` elements.
    """
    try:
        root = ElementTree.fromstring(document)
    except ElementTree.ParseError as error:
        raise PackageError(f"the generated document.xml is not well-formed XML: {error}") from error
    body = root.find(f"{_W}body")
    if body is None:
        raise PackageError("the generated document.xml has no w:body")
    offenders = sorted(
        {child.tag.removeprefix(_W) for child in body if not child.tag.startswith(_W) or child.tag.removeprefix(_W) not in _BODY_CHILDREN}
    )
    if offenders:
        raise PackageError(
            f"these elements are not legal directly inside w:body: {offenders}. "
            "Content that is not a paragraph or a table has to be wrapped in one."
        )


def _reject_unbalanced_bookmarks(document: str) -> None:
    """Fail on a bookmark that is opened and not closed, or closed and not opened.

    The splice discards the region where several of the template's bookmarks end, so the writer supplies
    the missing ends itself. If that accounting is wrong, Word declares the document unreadable and
    offers to repair it, and the repair drops content without saying which.
    """
    opened = set(re.findall(r'<w:bookmarkStart w:id="(\d+)"', document))
    closed = set(re.findall(r'<w:bookmarkEnd w:id="(\d+)"', document))
    if dangling := sorted(opened - closed, key=int):
        raise PackageError(f"bookmark ids opened and never closed: {dangling}")
    if orphaned := sorted(closed - opened, key=int):
        raise PackageError(f"bookmark ids closed and never opened: {orphaned}")
