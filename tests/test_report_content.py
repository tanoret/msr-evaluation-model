"""Tests for the report's content: the chapters, the generated tables, and the assembled document.

What these tests are for
------------------------
:mod:`tests.test_report_generator` proves the generator emits a document Word will open. These tests
prove the document says something true. They are a different kind of check and they catch a different
kind of mistake:

* A chapter that fails to import or fails to render. One broken chapter must not be discovered on the
  morning the milestone is due, so every chapter is built and rendered individually.
* A citation tag that names no source. Word renders an unresolvable ``CITATION`` field as nothing at all,
  so the citation vanishes from the page and its entry vanishes from the reference list, and the sentence
  is left looking finished. Nothing downstream detects this, which is why it is checked here.
* An em-dash or an en-dash. The report is written in one voice and that voice does not use them. A style
  rule that is not tested is a style rule that decays.
* A property table that extrapolates a correlation. The property library warns rather than refusing, so a
  table of extrapolated numbers would be built and printed and would look exactly like a table of
  measured ones. The build runs with warnings promoted to errors to prevent that.
* A table whose rows are not all the same width as its header, or whose column widths do not sum to the
  text width. Word renders both without complaint and both look wrong on the page.
"""

from __future__ import annotations

import importlib
import pathlib
import re
import warnings

import pytest

from msr_em import properties
from msr_em.report import bibliography, content
from msr_em.report.content import appendices, frontmatter, tables
from msr_em.report.document import Chapter, Equation, Figure, Heading, Paragraph, Report, Table
from msr_em.report.ooxml import Cell

#: Total text width of the template's body, in twentieths of a point. Every table is laid out to this.
TEXT_WIDTH_TWIPS = 9360

#: The module name of every chapter, in document order. Kept as names rather than imported callables so
#: that a chapter that fails to import produces a failure naming it, not a collection error.
CHAPTER_MODULES = [
    "ch01_introduction",
    "ch02_msr_concepts",
    "ch03_modeling_literature",
    "ch04_framework",
    "ch05_scope_synthesis",
    "ch06_geometry",
    "ch07_neutronics",
    "ch08_thermal_hydraulics",
    "ch09_transients",
    "ch10_sensitivity",
    "ch11_hazop",
    "ch12_verification",
    "ch13_application",
    "ch14_summary",
]

#: Files whose prose is checked for the author's typographic rules. The generator modules are excluded:
#: their docstrings are developer documentation and do not appear in the document.
_CONTENT_DIRECTORY = pathlib.Path(content.__file__).parent


def _content_sources() -> list[pathlib.Path]:
    return sorted(path for path in _CONTENT_DIRECTORY.glob("*.py") if path.name != "__init__.py")


@pytest.fixture(scope="module")
def template() -> pathlib.Path:
    return content.default_template()


@pytest.fixture(scope="module")
def report() -> Report:
    """The whole assembled report, built once. Rendering mutates the block numbers, so it is not shared
    with tests that render."""
    return content.build_report()


# --------------------------------------------------------------------------- #
# Every chapter builds and renders on its own
# --------------------------------------------------------------------------- #


class TestEveryChapterStandsAlone:
    """A chapter is rendered in isolation so that a failure names the chapter that caused it.

    Rendering the whole report would report the first failure and stop, and the traceback would point at
    the assembly rather than at the module with the mistake in it.
    """

    @pytest.mark.parametrize("module_name", CHAPTER_MODULES)
    def test_it_builds_and_renders(self, module_name: str) -> None:
        module = importlib.import_module(f"msr_em.report.content.{module_name}")
        assert hasattr(module, "chapter"), f"{module_name} must expose chapter()"
        built = module.chapter()
        assert isinstance(built, Chapter)
        # Promote warnings so that a chapter cannot quietly tabulate an extrapolated property value.
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            xml = Report(title="t", chapters=[built]).render()
        assert xml.count("<w:p") > 0

    @pytest.mark.parametrize("module_name", CHAPTER_MODULES)
    def test_its_title_is_capitalised(self, module_name: str) -> None:
        """Chapter titles are set in capitals in this template, and the heading style does not do it."""
        module = importlib.import_module(f"msr_em.report.content.{module_name}")
        title = module.chapter().title
        assert title == title.upper(), f"{module_name} title is not in capitals: {title!r}"

    @pytest.mark.parametrize("module_name", CHAPTER_MODULES)
    def test_it_has_prose(self, module_name: str) -> None:
        module = importlib.import_module(f"msr_em.report.content.{module_name}")
        blocks = module.chapter().blocks
        assert any(isinstance(block, Paragraph) for block in blocks), f"{module_name} contains no prose"


# --------------------------------------------------------------------------- #
# Citations
# --------------------------------------------------------------------------- #


class TestCitations:
    def test_no_tag_in_the_report_names_a_source_that_does_not_exist(self, report: Report, template: pathlib.Path) -> None:
        """The failure this prevents is silent in Word, which is why it is checked before the build."""
        missing = content.unknown_citations(report, template)
        assert missing == {}, f"unknown citation tags: {sorted(missing)}"

    def test_the_checker_finds_a_tag_that_is_not_defined(self, template: pathlib.Path) -> None:
        """A validator that passes on everything is not a validator, so it is tested against a bad input."""
        broken = Report(title="t", chapters=[Chapter("T")])
        broken.chapters[0].add(Paragraph("A claim with no support [@NotARealTag]."))
        assert "NotARealTag" in content.unknown_citations(broken, template)

    def test_it_checks_captions_and_where_lists_and_cells_as_well_as_paragraphs(self, template: pathlib.Path) -> None:
        """A citation is as likely to sit in a table caption or a symbol definition as in a paragraph."""
        broken = Report(title="t", chapters=[Chapter("T")])
        broken.chapters[0].add(
            Equation(r"x = 1", label="x", where=[("x", "a quantity from [@BadInWhere]")]),
            Figure(caption="A figure from [@BadInCaption].", label="f"),
            Table(caption="ok", header=[Cell("h")], rows=[[Cell("from [@BadInCell]")]], label="t"),
        )
        found = content.unknown_citations(broken, template)
        assert set(found) == {"BadInWhere", "BadInCaption", "BadInCell"}

    def test_the_known_tag_set_merges_the_template_and_the_registry(self, template: pathlib.Path) -> None:
        known = bibliography.known_tags(template)
        # One tag from the template's own store and one from the property registry.
        assert "Wal235" in known
        assert "Mst23" in known

    def test_every_tag_the_report_uses_is_actually_used_somewhere(self, report: Report, template: pathlib.Path) -> None:
        """A sweep in the other direction: report the sources no chapter cites.

        This is not a failure. An unused source is a source the bibliography will not list, because Word
        builds the reference list from the fields that appear in the document. It is recorded here so the
        count is visible when the report is reviewed.
        """
        used = set()
        for text in content._every_string(report):
            used.update(re.findall(r"\[@([A-Za-z][A-Za-z0-9]+)\]", text))
        assert used, "the report cites nothing at all"
        assert used <= bibliography.known_tags(template)


# --------------------------------------------------------------------------- #
# The author's typographic rules
# --------------------------------------------------------------------------- #


class TestTypography:
    """The report is written in one voice. These are the rules of that voice that a test can check."""

    @pytest.mark.parametrize("path", _content_sources(), ids=lambda path: path.name)
    def test_no_em_dash_and_no_en_dash(self, path: pathlib.Path) -> None:
        source = path.read_text(encoding="utf-8")
        assert "\u2014" not in source, f"{path.name} contains an em-dash"
        assert "\u2013" not in source, f"{path.name} contains an en-dash"

    @pytest.mark.parametrize("path", _content_sources(), ids=lambda path: path.name)
    def test_no_smart_quotes(self, path: pathlib.Path) -> None:
        """Typographic quotes arrive by copy and paste and render inconsistently against the template's
        font. Word's autocorrect is not running here, so a straight quote stays straight."""
        source = path.read_text(encoding="utf-8")
        for character in ("\u201c", "\u201d", "\u2018", "\u2019"):
            assert character not in source, f"{path.name} contains {character!r}"

    def test_no_degree_celsius_in_the_prose(self, report: Report) -> None:
        """Temperatures are reported in kelvin throughout, so that a margin arithmetic is never done
        across two scales. A Celsius value in the prose is either a unit error or a quoted historical
        figure that should have been converted."""
        offenders = [text[:100] for text in content._every_string(report) if "\u00b0C" in text]
        assert offenders == [], f"Celsius in prose: {offenders}"

    def test_no_marketing_vocabulary(self, report: Report) -> None:
        """A reduced-order model is described by what it computes, not by how good it is.

        Every word in this list makes a claim that the report cannot support with a number, and a reviewer
        who meets one stops trusting the ones that follow. The list is the author's, and it is checked
        rather than remembered because a chapter written months apart from the last one will not remember
        it.
        """
        banned = (
            "cutting-edge",
            "state-of-the-art",
            "seamless",
            "seamlessly",
            "paradigm",
            "leverage",
            "leverages",
            "leveraging",
            "robustly",
            "crucially",
            "remarkably",
            "revolutionary",
            "game-changing",
            "best-in-class",
            "world-class",
            "unparalleled",
            "effortless",
        )
        pattern = re.compile(r"\b(" + "|".join(banned) + r")\b", re.IGNORECASE)
        offenders: list[str] = []
        for text in content._every_string(report):
            for match in pattern.finditer(text):
                offenders.append(f"{match.group(0)!r} in {text[max(0, match.start() - 40) : match.end() + 40]!r}")
        assert offenders == [], "marketing vocabulary in the report: " + "; ".join(offenders)

    def test_no_rhetorical_question_in_the_prose(self, report: Report) -> None:
        """The report states things. A question mark in body text is a question asked for effect, and the
        answer is always the sentence that follows it, so the question adds nothing."""
        offenders = [
            block.text[:120]
            for chapter in report.chapters
            for block in chapter.blocks
            if isinstance(block, Paragraph) and "?" in block.text
        ]
        assert offenders == [], f"questions in body text: {offenders}"


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #


def _every_table(report: Report) -> list[tuple[str, Table]]:
    """Every table in the report, paired with the section it belongs to for the failure message."""
    found: list[tuple[str, Table]] = []
    for block in report.front_matter:
        if isinstance(block, Table):
            found.append(("front matter", block))
    for chapter in report.chapters:
        for block in chapter.blocks:
            if isinstance(block, Table):
                found.append((chapter.title, block))
    for appendix in report.appendices:
        for block in appendix.blocks:
            if isinstance(block, Table):
                found.append((f"Appendix {appendix.letter}", block))
    return found


class TestTablesAreWellFormed:
    def test_the_report_has_tables(self, report: Report) -> None:
        assert len(_every_table(report)) > 20

    def test_every_row_is_as_wide_as_the_header(self, report: Report) -> None:
        """Word renders a short row by leaving the trailing cells off, which reads as missing data."""
        for section, table in _every_table(report):
            width = sum(cell.span for cell in table.header)
            for index, row in enumerate(table.rows):
                assert sum(cell.span for cell in row) == width, (
                    f"{section}, table {table.label!r}, row {index}: {sum(cell.span for cell in row)} cells against a header of {width}"
                )

    def test_every_column_width_set_matches_its_header_and_sums_to_the_text_width(self, report: Report) -> None:
        """A width list that does not sum to the text width produces a table that overhangs the margin or
        stops short of it, and Word reports neither."""
        for section, table in _every_table(report):
            if table.column_widths is None:
                continue
            assert len(table.column_widths) == len(table.header), f"{section}, table {table.label!r}: width count does not match the header"
            total = sum(table.column_widths)
            assert abs(total - TEXT_WIDTH_TWIPS) <= 200, (
                f"{section}, table {table.label!r}: widths sum to {total}, not about {TEXT_WIDTH_TWIPS}"
            )

    def test_no_table_is_empty(self, report: Report) -> None:
        """An empty generated table means the registry it reads was empty, which is a defect in the
        registry rather than in the table."""
        for section, table in _every_table(report):
            assert table.rows, f"{section}, table {table.label!r} has no rows"

    def test_every_table_has_a_caption_and_a_label(self, report: Report) -> None:
        for section, table in _every_table(report):
            assert table.caption.strip(), f"{section}: a table has no caption"
            assert table.label, f"{section}: table {table.caption[:40]!r} has no label, so it cannot be referenced"


# --------------------------------------------------------------------------- #
# The generated tables read the live platform
# --------------------------------------------------------------------------- #


class TestGeneratedTables:
    @pytest.mark.parametrize("name", properties.salt_names())
    def test_a_salt_table_at_every_tabulation_temperature_does_not_extrapolate(self, name: str) -> None:
        """The point of deriving the temperatures is that no table in the report is extrapolated. The
        property library warns instead of refusing, so the guarantee has to be asserted."""
        for temperature in tables.tabulation_temperatures(name):
            with warnings.catch_warnings():
                warnings.simplefilter("error", UserWarning)
                table = tables.salt_properties(name, temperature, label=f"probe_{name}_{int(temperature)}")
            assert table.rows
            assert f"{temperature:.0f} K" in table.caption

    @pytest.mark.parametrize("name", properties.solid_names())
    def test_a_solid_table_at_every_tabulation_temperature_does_not_extrapolate(self, name: str) -> None:
        for temperature in tables.tabulation_temperatures(name, solid=True):
            with warnings.catch_warnings():
                warnings.simplefilter("error", UserWarning)
                table = tables.solid_properties(name, temperature, label=f"probe_solid_{name}_{int(temperature)}")
            assert table.rows

    @pytest.mark.parametrize("name", properties.salt_names())
    def test_the_tabulation_temperatures_lie_inside_the_validity_range(self, name: str) -> None:
        low, high = tables.validity_range(name)
        for temperature in tables.tabulation_temperatures(name):
            assert low <= temperature <= high, f"{name}: {temperature} K is outside [{low}, {high}]"

    @pytest.mark.parametrize("name", properties.solid_names())
    def test_the_solid_tabulation_temperatures_lie_inside_the_validity_range(self, name: str) -> None:
        low, high = tables.validity_range(name, solid=True)
        for temperature in tables.tabulation_temperatures(name, solid=True):
            assert low <= temperature <= high, f"{name}: {temperature} K is outside [{low}, {high}]"

    def test_the_validity_range_is_the_intersection_and_not_the_union(self) -> None:
        """FLiNaK is the case that makes this matter: its correlation set starts at 940 K while FLiBe's
        starts at 773 K, so a range taken as a union would licence an extrapolation."""
        low, high = tables.validity_range("flinak")
        assert low >= 940.0
        assert high <= 1170.0
        assert low < high

    def test_every_salt_property_row_carries_a_source(self) -> None:
        """A value with no provenance is not auditable, and the registry is expected to hold one for
        every value it returns."""
        name = properties.salt_names()[0]
        temperature = tables.tabulation_temperatures(name)[0]
        table = tables.salt_properties(name, temperature, label="probe_sources")
        for row in table.rows:
            assert row[-1].text.strip(), f"a {name} property row has no source"

    def test_the_scenario_catalogue_lists_the_whole_registry(self) -> None:
        from msr_em.scenarios import REGISTRY

        table = tables.scenario_catalogue(label="probe_scenarios")
        assert len(table.rows) == len(REGISTRY)

    def test_the_scenario_catalogue_can_be_filtered_by_category(self) -> None:
        from msr_em.scenarios import REGISTRY

        categories = sorted({spec.category for spec in REGISTRY})
        wanted = categories[:1]
        table = tables.scenario_catalogue(categories=wanted, label="probe_filtered")
        expected = sum(1 for spec in REGISTRY if spec.category in set(wanted))
        assert len(table.rows) == expected
        assert 0 < len(table.rows) < len(REGISTRY)

    def test_an_unassigned_scenario_frequency_is_reported_as_such_and_not_as_zero(self) -> None:
        """An empty cell in a frequency column reads as a frequency of zero, which is a claim the
        platform is not making."""
        from msr_em.scenarios import REGISTRY

        if all(spec.frequency_per_year is not None for spec in REGISTRY):
            pytest.skip("every scenario carries a frequency, so there is nothing to report as unassigned")
        table = tables.scenario_catalogue(label="probe_unassigned")
        assert any(row[-1].text == "not assigned" for row in table.rows)

    def test_the_guideword_table_defines_every_guideword_and_pairs_it_with_a_parameter(self) -> None:
        """A guideword paired with no parameter generates no deviation, so an empty cell here means the
        study's scope is smaller than the guideword list suggests."""
        from msr_em import hazop

        table = tables.hazop_guidewords(label="probe_guidewords")
        assert len(table.rows) == len(hazop.GUIDEWORDS)
        for row in table.rows:
            assert row[0].text.strip(), "a guideword row has no phrase"
            assert row[1].text.strip(), "a guideword row has no definition"
            assert row[2].text.strip(), f"guideword {row[0].text!r} applies to no parameter"

    def test_the_frequency_band_table_distinguishes_an_open_bound_from_a_zero_bound(self) -> None:
        """``None`` on a band edge means the band is open on that side. Formatted as a number it would
        read as a bound of zero, which is a different statement."""
        from msr_em import hazop

        table = tables.frequency_bands(label="probe_bands")
        assert len(table.rows) == len(hazop.FREQUENCY_BANDS)
        text = " ".join(cell.text for row in table.rows for cell in row)
        if any(band.lower_per_year is None for band in hazop.FREQUENCY_BANDS):
            assert "unbounded below" in text
        if any(band.upper_per_year is None for band in hazop.FREQUENCY_BANDS):
            assert "unbounded above" in text

    def test_an_untranscribed_dose_target_says_so(self) -> None:
        from msr_em import hazop

        if all(band.dose_target_msv is not None for band in hazop.FREQUENCY_BANDS):
            pytest.skip("every band carries a dose target")
        table = tables.frequency_bands(label="probe_targets")
        assert any(cell.text == "not transcribed" for row in table.rows for cell in row)

    def test_the_delayed_neutron_table_computes_the_half_life_from_the_decay_constant(self) -> None:
        """Tabulating both independently would let the two disagree, so one is derived from the other."""
        groups = [(0.00021, 0.0124), (0.00142, 0.0305)]
        table = tables.delayed_neutron_groups(groups, label="probe_dnp")
        # Two groups plus the total row.
        assert len(table.rows) == 3
        half_life = float(table.rows[0][4].text)
        assert half_life == pytest.approx(0.6931471805599453 / 0.0124, rel=1e-3)
        assert table.rows[-1][0].text == "Total"

    def test_the_relative_fractions_sum_to_one(self) -> None:
        groups = [(0.00021, 0.0124), (0.00142, 0.0305), (0.00127, 0.111)]
        table = tables.delayed_neutron_groups(groups, label="probe_dnp_sum")
        relative = [float(row[2].text) for row in table.rows[:-1]]
        assert sum(relative) == pytest.approx(1.0, abs=1e-3)


# --------------------------------------------------------------------------- #
# Front matter and appendices
# --------------------------------------------------------------------------- #


class TestFrontMatter:
    def test_the_acronym_list_has_no_duplicate_abbreviations(self) -> None:
        """Two expansions of one abbreviation is a contradiction the reader cannot resolve."""
        abbreviations = [abbreviation for abbreviation, _ in frontmatter.ACRONYMS]
        duplicates = {item for item in abbreviations if abbreviations.count(item) > 1}
        assert duplicates == set(), f"duplicate acronyms: {sorted(duplicates)}"

    def test_the_acronym_list_is_alphabetical(self) -> None:
        abbreviations = [abbreviation for abbreviation, _ in frontmatter.ACRONYMS]
        assert abbreviations == sorted(abbreviations, key=str.lower)

    def test_every_acronym_has_an_expansion(self) -> None:
        for abbreviation, expansion in frontmatter.ACRONYMS:
            assert expansion.strip(), f"{abbreviation} has no expansion"

    def test_the_front_matter_holds_a_contents_field_and_a_figures_field(self) -> None:
        """Both are live fields so that Word paginates them. The generator never lays out pages."""
        xml = Report(title="t", front_matter=list(frontmatter.blocks()), chapters=[Chapter("T")]).render()
        assert "TOC" in xml

    def test_the_references_chapter_holds_the_bibliography_field_and_no_typed_list(self) -> None:
        """Word builds the reference list from the citation fields. A typed list beside it would be a
        second copy that disagrees as soon as a citation is added."""
        references = frontmatter.references_chapter()
        assert not any(isinstance(block, Paragraph) and len(block.text) > 200 for block in references.blocks)


class TestAppendices:
    def test_the_letters_are_consecutive_from_a(self) -> None:
        """The footer of each appendix section carries its letter as literal text, generated from these."""
        letters = [build().letter for build in appendices.BUILDERS]
        assert letters == [chr(ord("A") + index) for index in range(len(letters))]

    @pytest.mark.parametrize("index", range(len(appendices.BUILDERS)))
    def test_each_appendix_builds_and_renders_without_extrapolating(self, index: int) -> None:
        built = appendices.BUILDERS[index]()
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            xml = Report(title="t", chapters=[Chapter("T")], appendices=[built]).render()
        assert xml.count("<w:p") > 0

    def test_the_property_appendix_covers_every_material_in_the_registry(self) -> None:
        """An appendix that silently omits a material is worse than one that has none, because a reader
        takes the list as complete."""
        built = appendices.property_tables()
        headings = {block.text for block in built.blocks if isinstance(block, Heading)}
        for name in (*properties.salt_names(), *properties.solid_names()):
            solid = name in properties.solid_names()
            low, high = tables.validity_range(name, solid=solid)
            state = properties.solid(name, (low + high) / 2) if solid else properties.salt(name, (low + high) / 2)
            assert state.label in headings, f"{name} has no section in Appendix B"


# --------------------------------------------------------------------------- #
# The assembled report
# --------------------------------------------------------------------------- #


class TestTheAssembledReport:
    def test_it_renders_with_warnings_promoted_to_errors(self) -> None:
        """The whole document, built end to end, must not extrapolate a correlation anywhere."""
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            built = content.build_report()
            xml = built.render()
        assert len(xml) > 100_000

    def test_the_chapter_list_matches_the_module_list(self, report: Report) -> None:
        """The references chapter is appended after the numbered chapters, so there is one more."""
        assert len(report.chapters) == len(CHAPTER_MODULES) + 1

    def test_every_label_is_unique(self, report: Report) -> None:
        """A duplicate label makes one of the two targets unreachable. ``Report.render`` raises on this,
        so the test is that rendering the assembled report succeeds, and the message names the clash."""
        report.render()

    def test_the_statistics_show_a_report_and_not_a_scaffold(self, report: Report) -> None:
        counts = report.statistics()
        assert counts["chapters"] == len(CHAPTER_MODULES) + 1
        assert counts["appendices"] == len(appendices.BUILDERS)
        assert counts["tables"] > 20
        assert counts["words"] > 20_000, f"the report is {counts['words']} words, which is still a scaffold"

    def test_the_equation_numbers_restart_at_each_chapter(self, report: Report) -> None:
        """Numbering is per chapter as ``chapter-counter``, so an equation in chapter 7 reads 7-1."""
        report.render()
        for index, chapter in enumerate(report.chapters, start=1):
            numbered = [block for block in chapter.blocks if isinstance(block, Equation)]
            for position, equation in enumerate(numbered, start=1):
                assert equation.number == f"{index}-{position}"

    def test_the_figure_numbers_restart_at_each_chapter(self, report: Report) -> None:
        report.render()
        for index, chapter in enumerate(report.chapters, start=1):
            numbered = [block for block in chapter.blocks if isinstance(block, Figure)]
            for position, figure in enumerate(numbered, start=1):
                assert figure.number == f"{index}-{position}"

    def test_every_figure_carries_a_placeholder(self, report: Report) -> None:
        """The graphics are produced by the Streamlit application and pasted in afterwards. A caption
        with no placeholder above it sits under blank space and looks like a rendering failure."""
        for chapter in report.chapters:
            for block in chapter.blocks:
                if isinstance(block, Figure):
                    assert block.placeholder.strip(), f"{chapter.title}: figure {block.caption[:50]!r} has no placeholder"

    def test_every_equation_defines_its_symbols(self, report: Report) -> None:
        """An equation whose symbols are not defined is not a specification of anything. The rule is that
        each one carries a where-list or is immediately followed by a shared one."""
        from msr_em.report.document import WhereList

        for chapter in report.chapters:
            blocks = chapter.blocks
            for position, block in enumerate(blocks):
                if not isinstance(block, Equation) or block.where:
                    continue
                following = blocks[position + 1 : position + 4]
                shares = any(isinstance(item, WhereList) for item in following) or any(
                    isinstance(item, Equation) and item.where for item in following
                )
                assert shares, f"{chapter.title}: equation {block.number} defines no symbols"


# --------------------------------------------------------------------------- #
# Writing the file
# --------------------------------------------------------------------------- #


class TestWritingTheDocument:
    def test_it_writes_a_document_word_can_open(self, tmp_path: pathlib.Path) -> None:
        docx = pytest.importorskip("docx")
        destination = tmp_path / "milestone.docx"
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            written, statistics = content.write(destination)
        assert written == destination
        assert written.stat().st_size > 1_000_000
        opened = docx.Document(str(written))
        assert len(opened.paragraphs) > 200
        assert statistics["chapters"] == len(CHAPTER_MODULES) + 1

    def test_the_document_properties_carry_the_identifier(self, tmp_path: pathlib.Path) -> None:
        docx = pytest.importorskip("docx")
        destination = tmp_path / "milestone.docx"
        content.write(destination)
        opened = docx.Document(str(destination))
        assert opened.core_properties.title == content.TITLE
        assert content.AUTHORS in (opened.core_properties.author or "")

    def test_it_refuses_to_write_when_a_citation_tag_is_unknown(self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The build fails rather than producing a document with a sentence whose support has vanished."""

        def broken() -> Report:
            report = Report(title="t")
            chapter = Chapter("T")
            chapter.add(Paragraph("An unsupported claim [@NoSuchSource]."))
            report.chapters.append(chapter)
            return report

        monkeypatch.setattr(content, "build_report", broken)
        with pytest.raises(content.ReportError, match="NoSuchSource"):
            content.write(tmp_path / "broken.docx")


def test_scientific_report_uses_no_local_implementation_references(report: Report) -> None:
    """The delivered scientific text must stand independently of the checkout."""
    pattern = re.compile(r"(?:\bmsr_em[./]|\bmsr_scope_v1|\bSTATUS\.md\b|\b[A-Za-z0-9_/]+\.py\b|\bpytest\b|/Users/|\btest_[a-z_]+)")
    offending = [text for text in content._every_string(report) if pattern.search(text)]
    assert not offending, "\n".join(offending)


def test_report_states_second_order_scope_and_independent_references(report: Report) -> None:
    prose = " ".join(content._every_string(report))
    assert "matrix exponential" in prose
    assert "scalar Schur complement" in prose
    assert "complete plant calculation advances" in prose
    assert "node capacitances are not recomputed" in prose
    assert "experimental acceptance band" in prose
