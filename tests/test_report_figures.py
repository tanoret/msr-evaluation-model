"""Rendering contracts that catch stretched figures and routes through blocks."""

from xml.etree import ElementTree as ET

import pytest

from msr_em.report import ooxml
from msr_em.report.diagrams import DIAGRAMS, Block, Connector, Diagram
from msr_em.report.package import _embed_figure, _figure_drawing


@pytest.mark.parametrize("diagram", DIAGRAMS.values(), ids=DIAGRAMS.keys())
def test_every_published_connector_misses_every_block_interior(diagram):
    diagram.validate()


def test_feedback_path_through_an_intervening_block_is_rejected():
    diagram = Diagram((Block("A", 1, 1), Block("B", 3, 1), Block("C", 5, 1)), (Connector(2, 0, "W", "E"),))
    with pytest.raises(ValueError, match="crosses 'B'"):
        diagram.validate()


@pytest.mark.parametrize("placeholder", ["Plain figure description", "Chart from `package.module` with **labels**"])
def test_figure_replaces_all_formatted_placeholder_runs(placeholder):
    paragraph = ooxml.paragraph(f"[{placeholder}]", style="figure_graphic", keep_next=True, keep_lines=True)
    result = _embed_figure(paragraph, placeholder, "rId9", 1, "regime", (1920, 1080))
    assert "<w:drawing>" in result
    assert "<w:t" not in result


@pytest.mark.parametrize("pixels", [(1920, 870), (1920, 1440), (1920, 1080)])
def test_document_preserves_figure_aspect_ratio(pixels):
    fragment = _figure_drawing("rId9", 1, "figure", pixels)
    root = ET.fromstring(
        '<root xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' + fragment + "</root>"
    )
    extent = root.find(".//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent")
    assert int(extent.attrib["cy"]) / int(extent.attrib["cx"]) == pytest.approx(pixels[1] / pixels[0], abs=1e-6)
