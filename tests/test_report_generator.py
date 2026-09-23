"""Tests for the .docx generator: fragments, the document model, and the assembled package.

What these tests are defending against
--------------------------------------
Word does not report a structural error in ``document.xml``. It reports the file as corrupt and offers
to repair it, and the repair discards the body without saying what it dropped. A malformed fragment
therefore produces no diagnostic at all, only a lost report. Every assertion here that looks pedantic
is standing in for a failure that is otherwise silent.

Three defects found during development are pinned by name below, because each one produced a document
that opened without complaint and was still wrong:

* ``bibliography_field`` returned bare runs. A ``w:r`` is not a legal child of ``w:body``.
* The section break that restarts arabic page numbering lives inside the bibliography content control,
  several hundred paragraphs from anything resembling a boundary. Dropping it numbered the whole body
  in roman numerals and bound the front matter's header to it.
* The template's appendix footers carry the letter as literal text, so it defines exactly two. A third
  appendix silently reused Appendix B's footer.

The end-to-end test builds a real archive from the real template. It is slower than the unit tests and
is the only one that can catch an error in how the parts fit together.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from msr_em.report import bibliography, ooxml, package
from msr_em.report.document import (
    Appendix,
    Chapter,
    DocumentError,
    Equation,
    Figure,
    Heading,
    Paragraph,
    Raw,
    Report,
    Table,
    acronyms,
    bullets,
)
from msr_em.report.ooxml import Cell

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

TEMPLATE = Path(__file__).resolve().parents[1] / "report" / "ART_MSR_M3_FY25.docx"

requires_template = pytest.mark.skipif(not TEMPLATE.exists(), reason=f"{TEMPLATE} is not in the checkout")


def parse(fragment: str) -> ElementTree.Element:
    """Parse a fragment by wrapping it in a root that declares the namespaces it uses."""
    namespaces = (
        'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    )
    return ElementTree.fromstring(f"<root {namespaces}>{fragment}</root>")


def text_of(element: ElementTree.Element) -> str:
    return "".join(node.text or "" for node in element.iter(f"{W}t"))


# --------------------------------------------------------------------------- #
# Fragments
# --------------------------------------------------------------------------- #


class TestFragmentsAreWellFormed:
    """Every builder has to produce parseable XML, because the package writer concatenates strings."""

    def test_paragraph_carries_the_requested_style(self) -> None:
        root = parse(ooxml.paragraph("Hello.", style="body"))
        style = root.find(f"{W}p/{W}pPr/{W}pStyle")
        assert style is not None
        assert style.get(f"{W}val") == ooxml.STYLES["body"]

    def test_an_unknown_style_key_raises_rather_than_falling_back(self) -> None:
        """Word substitutes Normal for an undefined style and says nothing, so this must fail loudly."""
        with pytest.raises(ooxml.OoxmlError, match="unknown style key"):
            ooxml.paragraph("Hello.", style="no_such_style")

    def test_special_characters_are_escaped(self) -> None:
        root = parse(ooxml.paragraph("a < b & c > d"))
        assert text_of(root) == "a < b & c > d"

    def test_empty_text_produces_no_run_at_all(self) -> None:
        """An empty ``w:t`` is how a dropped argument manifests; Word draws a placeholder box."""
        assert ooxml.text_run("") == ""

    def test_inline_markup_becomes_bold_and_italic_runs(self) -> None:
        root = parse(f"<w:p>{ooxml.inline('plain **bold** and *italic*')}</w:p>")
        runs = root.findall(f".//{W}r")
        styled = {text_of(run): run.find(f"{W}rPr") is not None for run in runs}
        assert styled["bold"] is True
        assert styled["italic"] is True
        assert styled["plain "] is False

    def test_display_equation_has_full_size_math_and_separate_number(self) -> None:
        fragment = ooxml.equation(r"x = 1", "2-3")
        root = parse(fragment)
        assert root.find(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath") is not None
        assert root.find(".//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMathPara") is not None
        assert len(root.findall(f".//{W}tc")) == 3
        assert root.find(f".//{W}sz").get(f"{W}val") == "24"
        assert root.find(f".//{W}cantSplit") is not None
        assert text_of(root).endswith("(2-3)")

    def test_where_list_commas_every_line_and_stops_the_last(self) -> None:
        """A missing comma in a glossary of forty symbols is invisible in review, so it is generated."""
        fragment = ooxml.where_list([(r"P", "power in W"), (r"\rho", "reactivity in dk/k")])
        text = text_of(parse(fragment))
        assert "power in W," in text
        assert text.endswith("reactivity in dk/k.")

    def test_an_empty_where_list_raises(self) -> None:
        with pytest.raises(ooxml.OoxmlError, match="at least one definition"):
            ooxml.where_list([])

    def test_table_header_cells_are_shaded_and_bold(self) -> None:
        fragment = ooxml.data_table([Cell("Parameter"), Cell("Value")], [[Cell("Power"), Cell("300")]])
        root = parse(fragment)
        rows = root.findall(f".//{W}tr")
        assert len(rows) == 2
        assert root.find(f".//{W}shd") is not None

    def test_table_column_widths_must_match_the_header(self) -> None:
        with pytest.raises(ooxml.OoxmlError):
            ooxml.data_table([Cell("a"), Cell("b")], [], column_widths=[100])

    @pytest.mark.parametrize("keep_together", [False, True])
    def test_table_data_rows_can_be_kept_on_one_page(self, keep_together: bool) -> None:
        root = parse(ooxml.data_table(
            [Cell("Quantity")], [[Cell("Reference value")]], keep_rows_together=keep_together,
        ))
        rows = root.findall(f".//{W}tr")
        assert rows[0].find(f"{W}trPr/{W}tblHeader") is not None
        assert (rows[1].find(f"{W}trPr/{W}cantSplit") is not None) is keep_together

    @pytest.mark.parametrize(
        "fragment",
        [
            ooxml.toc_field(),
            ooxml.toc_field(figures=True),
            ooxml.bibliography_field(),
            ooxml.title_reference(),
            ooxml.frontmatter_heading("SUMMARY"),
            ooxml.acronym("MSR", "molten salt reactor"),
            ooxml.list_paragraph("An item."),
            ooxml.figure_caption("1-1", "A caption."),
            ooxml.table_caption("1-1", "A caption."),
            ooxml.appendix_opening("A", "Generator verification"),
        ],
        ids=[
            "contents",
            "figures",
            "bibliography",
            "title_reference",
            "frontmatter_heading",
            "acronym",
            "list_paragraph",
            "figure_caption",
            "table_caption",
            "appendix_opening",
        ],
    )
    def test_every_field_and_standalone_builder_emits_only_paragraphs(self, fragment: str) -> None:
        """A run directly inside ``w:body`` makes Word declare the document unreadable.

        This is the bug that shipped in ``bibliography_field`` and ``toc_field``: a field is a sequence
        of runs, and returning them unwrapped looks like content but is not a legal body child.
        """
        root = parse(fragment)
        assert list(root), "the builder produced nothing"
        for child in root:
            assert child.tag in {f"{W}p", f"{W}tbl"}, f"{child.tag} is not legal directly inside w:body"

    def test_title_reference_uses_a_ref_field_rather_than_the_literal_title(self) -> None:
        """Five places in the template show the title. Only a bookmark keeps them from drifting apart."""
        fragment = ooxml.title_reference()
        assert "REF Title" in fragment
        assert f'w:val="{ooxml.STYLES["title"]}"' in fragment

    def test_appendix_opening_reproduces_the_flysheet_then_the_title_page(self) -> None:
        """The flysheet title style is named in the contents field, so it is what lists the appendix."""
        root = parse(ooxml.appendix_opening("B", "Symbol reference"))
        styles = [child.find(f"{W}pPr/{W}pStyle").get(f"{W}val") for child in root]  # type: ignore[union-attr]
        assert styles == [
            ooxml.STYLES["flysheet_advance"],
            ooxml.STYLES["flysheet_title"],
            ooxml.STYLES["spacer"],
            ooxml.STYLES["appendix_title"],
        ]
        assert root.find(f'.//{W}br[@{W}type="page"]') is not None
        assert text_of(root).count("Appendix B") == 2

    @requires_template
    def test_every_style_the_generator_names_exists_in_the_template(self) -> None:
        """An entry in ``STYLES`` is a claim, and this is the check of the claim against ``styles.xml``."""
        with zipfile.ZipFile(TEMPLATE) as archive:
            report = ooxml.validate_styles(archive.read("word/styles.xml"))
        assert report.ok, f"undefined styles: {sorted(report.missing)}"


# --------------------------------------------------------------------------- #
# The document model
# --------------------------------------------------------------------------- #


class TestNumberingAndCrossReferences:
    """Numbers are never typed by an author, so inserting an equation cannot invalidate a reference."""

    def test_numbering_restarts_in_each_chapter(self) -> None:
        report = Report(title="T")
        first = Chapter("One").add(Equation("x", label="a"), Equation("y", label="b"))
        second = Chapter("Two").add(Equation("z", label="c"))
        report.chapters.extend([first, second])
        report.render()
        assert [block.number for block in first.blocks] == ["1-1", "1-2"]  # type: ignore[union-attr]
        assert [block.number for block in second.blocks] == ["2-1"]  # type: ignore[union-attr]

    def test_equations_figures_and_tables_count_independently(self) -> None:
        chapter = Chapter("One").add(
            Equation("x"),
            Figure("A figure"),
            Table("A table", header=[Cell("h")], rows=[[Cell("v")]]),
            Equation("y"),
        )
        report = Report(title="T", chapters=[chapter])
        report.render()
        numbers = [getattr(block, "number", None) for block in chapter.blocks]
        assert numbers == ["1-1", "1-1", "1-1", "1-2"]

    def test_appendices_number_by_letter(self) -> None:
        appendix = Appendix("B", "Symbols").add(Equation("x", label="only"))
        report = Report(title="T", chapters=[Chapter("One")], appendices=[appendix])
        report.render()
        assert appendix.blocks[0].number == "B-1"  # type: ignore[union-attr]

    def test_a_forward_reference_resolves(self) -> None:
        """A chapter introduction pointing at a later figure is normal, so one pass is not enough."""
        chapter = Chapter("One").add(
            Paragraph("See Figure {fig:later}."),
            Figure("The later figure", label="later"),
        )
        rendered = Report(title="T", chapters=[chapter]).render()
        assert "See Figure 1-1." in text_of(parse(rendered))

    def test_all_three_reference_kinds_resolve(self) -> None:
        chapter = Chapter("One").add(
            Equation("x", label="e"),
            Figure("f", label="f"),
            Table("t", header=[Cell("h")], rows=[[Cell("v")]], label="t"),
            Paragraph("Equation ({eq:e}), Figure {fig:f}, Table {tab:t}."),
        )
        rendered = Report(title="T", chapters=[chapter]).render()
        assert "Equation (1-1), Figure 1-1, Table 1-1." in text_of(parse(rendered))

    def test_an_unresolved_reference_raises_and_names_the_known_labels(self) -> None:
        """Left unchecked this renders as literal ``{eq:typo}`` in a several-hundred-page document."""
        chapter = Chapter("One").add(Equation("x", label="kinetics"), Paragraph("See {eq:typo}."))
        with pytest.raises(DocumentError, match="kinetics"):
            Report(title="T", chapters=[chapter]).render()

    def test_a_duplicate_label_raises(self) -> None:
        """Two equations sharing a label makes one of them permanently unreachable by reference."""
        chapter = Chapter("One").add(Equation("x", label="same"), Equation("y", label="same"))
        with pytest.raises(DocumentError, match="used twice"):
            Report(title="T", chapters=[chapter]).render()

    def test_references_resolve_inside_a_where_list_and_a_caption(self) -> None:
        chapter = Chapter("One").add(
            Figure("The figure", label="f"),
            Equation("x", label="e", where=[("P", "power, plotted in Figure {fig:f}")]),
            Table("Compared against Figure {fig:f}", header=[Cell("h")], rows=[[Cell("v")]]),
        )
        text = text_of(parse(Report(title="T", chapters=[chapter]).render()))
        assert "power, plotted in Figure 1-1" in text
        assert "Compared against Figure 1-1" in text


class TestRenderParts:
    def test_appendices_come_back_separately_from_the_body(self) -> None:
        """Each appendix is its own Word section, and the breaks between them come from the template."""
        report = Report(
            title="T",
            chapters=[Chapter("One").add(Paragraph("Body."))],
            appendices=[Appendix("A", "First"), Appendix("B", "Second")],
        )
        body, appendix_bodies = report.render_parts()
        assert len(appendix_bodies) == 2
        assert "Body." in body
        assert "Appendix A" not in body
        assert "Appendix A" in appendix_bodies[0]
        assert report.appendix_letters() == ["A", "B"]

    def test_render_is_the_concatenation_of_the_parts(self) -> None:
        report = Report(title="T", chapters=[Chapter("One")], appendices=[Appendix("A", "First")])
        body, appendix_bodies = report.render_parts()
        assert Report(
            title="T", chapters=[Chapter("One")], appendices=[Appendix("A", "First")]
        ).render() == body + "".join(appendix_bodies)

    def test_the_front_matter_opens_with_the_title_reference_field(self) -> None:
        report = Report(title="T", front_matter=[Paragraph("Summary text.")])
        assert "REF Title" in report.render()

    def test_only_one_title_bookmark_is_emitted(self) -> None:
        """Word resolves ``REF`` against the first bookmark of a name, so a second one is a silent bug."""
        report = Report(title="T", front_matter=[Paragraph("Summary.")], chapters=[Chapter("One")])
        assert report.render().count('w:name="Title"') == 0

    def test_statistics_count_the_blocks(self) -> None:
        report = Report(
            title="T",
            front_matter=[*acronyms([("MSR", "molten salt reactor")])],
            chapters=[Chapter("One").add(Paragraph("Two words here."), Equation("x"), *bullets(["a"]))],
            appendices=[Appendix("A", "First").add(Figure("f"))],
        )
        stats = report.statistics()
        assert stats["chapters"] == 1
        assert stats["appendices"] == 1
        assert stats["equations"] == 1
        assert stats["figures"] == 1
        assert stats["words"] == 3


# --------------------------------------------------------------------------- #
# The template split
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def layout() -> package.TemplateLayout:
    return package.read_layout(TEMPLATE)


@requires_template
class TestTemplateLayout:
    def test_the_body_section_restarts_arabic_page_numbering(self, layout: package.TemplateLayout) -> None:
        """The defect this pins: this break is inside the bibliography content control.

        It is the only section in the template that restarts numbering, which is what makes it the
        body's. Dropping it numbered the entire body in roman numerals continuing from the front
        matter and bound the front matter's header to it, and Word reported nothing.
        """
        assert layout.body_section.startswith("<w:sectPr")
        assert '<w:pgNumType w:start="1"/>' in layout.body_section
        assert f"{W}headerReference" or "headerReference" in layout.body_section
        assert "headerReference" in layout.body_section
        assert "footerReference" in layout.body_section

    def test_the_section_fields_are_bare_section_properties(self, layout: package.TemplateLayout) -> None:
        """Extracting the element, not the paragraph, drops the stale reference runs sharing it."""
        for section in (layout.body_section, layout.appendix_section, layout.final_section):
            assert section.startswith("<w:sectPr")
            assert section.endswith("</w:sectPr>")
            assert "<w:t" not in section

    def test_the_blank_separator_page_is_kept(self, layout: package.TemplateLayout) -> None:
        assert "Page intentionally left blank" in layout.blank_page

    def test_the_prologue_stops_before_the_first_chapter(self, layout: package.TemplateLayout) -> None:
        assert layout.prologue.startswith("<?xml") or layout.prologue.startswith("<w:document")
        assert "</w:body>" not in layout.prologue

    def test_the_tail_closes_the_body_and_the_document(self, layout: package.TemplateLayout) -> None:
        assert layout.tail.replace("\n", "").endswith("</w:document>")
        assert "</w:body>" in layout.tail

    def test_the_templates_author_boilerplate_is_not_carried_through(self, layout: package.TemplateLayout) -> None:
        """``HelpText`` paragraphs explain the appendix lettering convention to a human author."""
        assembled = layout.assemble("<w:p/>")
        assert 'w:val="HelpText"' not in assembled
        assert "alphabetical order" not in assembled

    def test_assemble_without_appendices_still_closes_with_the_body_section(
        self, layout: package.TemplateLayout
    ) -> None:
        """With no appendix the body's own break becomes the document's final ``sectPr``."""
        assembled = layout.assemble("<w:p/>")
        assert assembled.count("<w:sectPr") == layout.prologue.count("<w:sectPr") + 1
        assert '<w:pgNumType w:start="1"/>' in assembled

    def test_assemble_rejects_mismatched_footer_counts(self, layout: package.TemplateLayout) -> None:
        with pytest.raises(package.PackageError):
            layout.assemble("<w:p/>", ["<w:p/>", "<w:p/>"], ["rId99"])

    def test_with_front_matter_sets_the_cover_page_bookmarks(self, layout: package.TemplateLayout) -> None:
        updated = layout.with_front_matter({"Title": "A Very Specific Title"})
        assert "A Very Specific Title" in updated.prologue
        assert "A Very Specific Title" not in layout.prologue, "the layout must be immutable"


@requires_template
class TestAppendixFooters:
    """The template's footers name Appendix A and Appendix B as literal text, so it defines two."""

    def test_one_footer_is_generated_per_appendix_with_its_letter(self, layout: package.TemplateLayout) -> None:
        footers = package.appendix_footers(
            ["A", "B", "C", "D"], layout.appendix_footer, first_index=9, first_relationship=46
        )
        assert footers.relationship_ids == ("rId46", "rId47", "rId48", "rId49")
        assert sorted(footers.parts) == [
            "word/footer10.xml",
            "word/footer11.xml",
            "word/footer12.xml",
            "word/footer9.xml",
        ]
        assert "<w:t>Appendix D</w:t>" in footers.parts["word/footer12.xml"].decode()

    def test_each_footer_is_registered_in_the_relationships_and_content_types(
        self, layout: package.TemplateLayout
    ) -> None:
        """A part with no content type override, or no relationship, makes Word repair the file."""
        footers = package.appendix_footers(["A", "B"], layout.appendix_footer, first_index=9, first_relationship=46)
        for identifier in footers.relationship_ids:
            assert f'Id="{identifier}"' in footers.relationships
        for name in footers.parts:
            assert f'PartName="/{name}"' in footers.overrides

    def test_no_appendices_generates_nothing(self, layout: package.TemplateLayout) -> None:
        footers = package.appendix_footers([], layout.appendix_footer, first_index=9, first_relationship=46)
        assert footers.parts == {}
        assert footers.relationships == ""


# --------------------------------------------------------------------------- #
# Validators
# --------------------------------------------------------------------------- #


class TestValidatorsRefuseWhatWordWouldSilentlyDiscard:
    def test_a_missing_close_tag_is_named(self) -> None:
        with pytest.raises(package.PackageError, match="w:p"):
            package._reject_unbalanced_tags("<w:body><w:p><w:r></w:r></w:body>")

    def test_a_run_directly_inside_the_body_is_rejected(self) -> None:
        """The bug that shipped. Word's response is to declare the document unreadable."""
        document = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:r><w:t>x</w:t></w:r></w:body></w:document>"
        )
        with pytest.raises(package.PackageError, match="r"):
            package._reject_invalid_body_children(document)

    def test_a_paragraph_and_a_table_are_accepted(self) -> None:
        document = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p/><w:tbl/><w:sectPr/></w:body></w:document>"
        )
        package._reject_invalid_body_children(document)

    def test_a_dangling_bookmark_start_is_rejected(self) -> None:
        """An unclosed bookmark makes Word repair the file, and a repair drops content."""
        with pytest.raises(package.PackageError):
            package._reject_unbalanced_bookmarks('<w:body><w:bookmarkStart w:id="10" w:name="x"/></w:body>')

    def test_a_matched_bookmark_is_accepted(self) -> None:
        package._reject_unbalanced_bookmarks(
            '<w:body><w:bookmarkStart w:id="10" w:name="x"/><w:bookmarkEnd w:id="10"/></w:body>'
        )


class TestDocumentProperties:
    def test_core_properties_carry_the_identifier_and_the_date(self) -> None:
        properties = package.DocumentProperties(
            title="Smoke Test",
            author="Mauricio E. Tano",
            subject="Generator verification",
            keywords="molten salt reactor",
            identifier="INL/RPT-26-XXXXX",
            created=dt.date(2026, 9, 20),
        )
        core = properties.core_xml().decode()
        ElementTree.fromstring(core)
        assert "INL/RPT-26-XXXXX" in core
        assert "2026-09-20" in core
        assert "Mauricio E. Tano" in core


# --------------------------------------------------------------------------- #
# End to end
# --------------------------------------------------------------------------- #


def build_sample_report() -> Report:
    """A report that exercises every block type, three appendices, and a bibliography field."""
    report = Report(title="Generator Verification")
    report.front_matter.extend(
        [
            Raw(ooxml.frontmatter_heading("SUMMARY")),
            Paragraph("This document exercises the generator."),
            Raw(ooxml.frontmatter_heading("ACRONYMS")),
            *acronyms([("MSR", "molten salt reactor"), ("OMML", "Office MathML")]),
        ]
    )
    chapter = Chapter("INTRODUCTION")
    chapter.add(
        Paragraph("The platform models a molten salt reactor. See {eq:kinetics} and {fig:flow}."),
        Heading(2, "Point kinetics"),
        Equation(
            r"\frac{dP}{dt} = \frac{\rho - \beta_{\mathrm{eff}}}{\Lambda} P + \sum_{i=1}^{6} \lambda_i C_i",
            label="kinetics",
            where=[(r"P", "reactor power in W"), (r"\Lambda", "prompt neutron generation time in s")],
        ),
        *bullets(["First item.", "Second item."]),
        Figure("Primary loop flow schematic", label="flow", placeholder="Figure placeholder"),
        Table(
            "Reference design parameters",
            header=[Cell("Parameter"), Cell("Value", align="center")],
            rows=[[Cell("Thermal power"), Cell("300", align="center")]],
            label="design",
        ),
        Paragraph("Table {tab:design} lists the parameters."),
    )
    report.chapters.append(chapter)
    references = Chapter("REFERENCES")
    references.add(Raw(ooxml.bibliography_field()))
    report.chapters.append(references)
    for letter, name in (("A", "Generator verification"), ("B", "Symbol reference"), ("C", "Record catalogue")):
        report.appendices.append(Appendix(letter, name).add(Paragraph(f"Appendix {letter} body."), Equation(r"e^{i\pi} + 1 = 0")))
    return report


@pytest.fixture(scope="module")
def written_report(tmp_path_factory: pytest.TempPathFactory) -> Path:
    report = build_sample_report()
    body, appendix_bodies = report.render_parts()
    return package.write_report(
        template=TEMPLATE,
        destination=tmp_path_factory.mktemp("report") / "verification.docx",
        body=body,
        bibliography_xml=bibliography.bibliography_xml(TEMPLATE),
        properties=package.DocumentProperties(
            title=report.title,
            author="Mauricio E. Tano",
            subject="Generator verification",
            keywords="molten salt reactor",
            identifier="INL/RPT-26-XXXXX",
            created=dt.date(2026, 9, 20),
        ),
        appendices=appendix_bodies,
        appendix_letters=report.appendix_letters(),
        front_matter={"Title": report.title, "Date": "September 2026", "Author": "Mauricio E. Tano"},
    )


@requires_template
class TestWrittenArchive:
    def test_the_archive_is_intact_and_every_part_parses(self, written_report: Path) -> None:
        with zipfile.ZipFile(written_report) as archive:
            assert archive.testzip() is None
            names = archive.namelist()
            assert len(names) == len(set(names)), "a duplicate part makes Word repair the file"
            for name in names:
                if name.endswith((".xml", ".rels")):
                    ElementTree.fromstring(archive.read(name))

    def test_every_relationship_the_document_references_is_declared(self, written_report: Path) -> None:
        with zipfile.ZipFile(written_report) as archive:
            document = archive.read("word/document.xml").decode()
            rels = archive.read("word/_rels/document.xml.rels").decode()
        for identifier in set(re.findall(r'r:id="(rId\d+)"', document)):
            assert f'Id="{identifier}"' in rels, f"{identifier} is referenced but not declared"

    def test_every_footer_part_has_a_content_type(self, written_report: Path) -> None:
        with zipfile.ZipFile(written_report) as archive:
            content_types = archive.read("[Content_Types].xml").decode()
            footers = [name for name in archive.namelist() if name.startswith("word/footer")]
        assert len(footers) >= 11
        for name in footers:
            assert f'PartName="/{name}"' in content_types

    def test_the_live_fields_survive_so_word_builds_the_listings(self, written_report: Path) -> None:
        """The generator never lays out pages. Word recalculates the contents and the reference list."""
        with zipfile.ZipFile(written_report) as archive:
            document = archive.read("word/document.xml").decode()
            settings = archive.read("word/settings.xml").decode()
        assert document.count("TOC \\h") == 2
        assert document.count(" BIBLIOGRAPHY ") == 1
        assert document.count('w:name="Title"') == 1, "a second Title bookmark would shadow the cover page"
        assert '<w:updateFields w:val="true"/>' in settings

    def test_the_equations_are_native_office_math(self, written_report: Path) -> None:
        with zipfile.ZipFile(written_report) as archive:
            document = archive.read("word/document.xml").decode()
        assert document.count("<m:oMath>") >= 4
        assert "EQ \\f(" not in document, "an EQ field is not searchable and does not reflow"

    def test_the_sections_run_front_matter_then_body_then_one_per_appendix(self, written_report: Path) -> None:
        """The ordering test. A misplaced break puts the cover page in the middle of the report."""
        with zipfile.ZipFile(written_report) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
            rels = archive.read("word/_rels/document.xml.rels").decode()
            footers = {
                name: "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", archive.read(name).decode()))
                for name in archive.namelist()
                if re.fullmatch(r"word/footer\d+\.xml", name)
            }
        targets = dict(re.findall(r'Id="(rId\d+)"[^>]*Target="([^"]*)"', rels))
        body = root.find(f"{W}body")
        assert body is not None
        sections = [
            child if child.tag == f"{W}sectPr" else child.find(f".//{W}sectPr")
            for child in body
            if child.tag == f"{W}sectPr" or child.find(f".//{W}sectPr") is not None
        ]

        # The cover and title pages also start at 1, so the body's break is the last such section, and
        # it has to fall after the roman-numbered front matter rather than among it.
        restarts = [index for index, section in enumerate(sections) if _page_numbering(section)[0] == "1"]
        roman = [index for index, section in enumerate(sections) if _page_numbering(section)[1] == "lowerRoman"]
        assert roman, "the front matter numbers in lower roman"
        body_index = restarts[-1]
        assert body_index > max(roman), "the body restarts numbering after the roman front matter"
        # Body, then the blank separator page, then one section per appendix.
        assert body_index == len(sections) - 5

        # The three appendix sections are the last three, and each binds a footer naming its letter.
        appendix_sections = sections[-3:]
        for letter, section in zip("ABC", appendix_sections, strict=True):
            assert section is not None
            reference = section.find(f'{W}footerReference[@{W}type="default"]')
            assert reference is not None, f"Appendix {letter} inherits a footer instead of binding one"
            part = f"word/{targets[reference.get(f'{R}id')]}"
            assert f"Appendix {letter}" in footers[part], f"{part} does not name Appendix {letter}"

    def test_the_appendix_footers_are_not_shared(self, written_report: Path) -> None:
        """Reusing the template's two footers gave Appendix C a footer reading Appendix B."""
        with zipfile.ZipFile(written_report) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
        body = root.find(f"{W}body")
        assert body is not None
        bound = [
            reference.get(f"{R}id")
            for reference in root.iter(f"{W}footerReference")
            if reference.get(f"{W}type") == "default"
        ]
        assert len(bound) == len(set(bound)), "two sections share a footer part"

    def test_python_docx_opens_it_and_resolves_the_styles(self, written_report: Path) -> None:
        """An independent reader. A style falling back to Normal resolves to a different name here."""
        docx = pytest.importorskip("docx")
        document = docx.Document(str(written_report))
        assert len(document.sections) == 17
        assert len(document.tables) >= 1
        names = {paragraph.style.name for paragraph in document.paragraphs if paragraph.style is not None}
        assert {"Heading 1", "Heading 2", "Body Text"} <= names

    def test_the_document_is_not_a_stub(self, written_report: Path) -> None:
        assert written_report.stat().st_size > 1_000_000


def _page_numbering(section: ElementTree.Element | None) -> tuple[str | None, str | None]:
    if section is None:
        return (None, None)
    pgnum = section.find(f"{W}pgNumType")
    if pgnum is None:
        return (None, None)
    return (pgnum.get(f"{W}start"), pgnum.get(f"{W}fmt"))
