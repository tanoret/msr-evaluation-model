"""Populate Word's editable contents and figure fields from a rendered PDF text layout.

Run after report generation and PDF rendering. Render again to verify the cached
listings. Body page numbering restarts after front matter, so inserting the
listings does not change the page numbers they cite.
"""

from __future__ import annotations

import argparse
import re
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def cache_listings(document: Path, page_text: Path) -> None:
    pages = page_text.read_text().split("\f")
    with ZipFile(document) as archive:
        payload = {entry.filename: archive.read(entry.filename) for entry in archive.infolist()}
    root = etree.fromstring(payload["word/document.xml"])
    body = root.find("w:body", NS)
    assert body is not None
    headings = []
    figures = []
    chapter = 0
    for paragraph in body.findall("w:p", NS):
        style = paragraph.xpath("./w:pPr/w:pStyle/@w:val", namespaces=NS)
        text = normalize(" ".join(paragraph.xpath(".//w:t/text()", namespaces=NS)))
        if style == ["Heading1"]:
            chapter += 1
            heading_label = text.title().replace("Cad", "CAD")
            headings.append((f"{chapter}. {heading_label}", text))
        elif style == ["AppendixFlysheetTitles"]:
            headings.append((text, text))
        elif style == ["FigureCaption"]:
            match = re.match(r"(Figure \d+-\d+\.)\s*(.*)", text)
            assert match is not None
            label = match[1] + " " + match[2].split(". ", 1)[0].rstrip(".") + "."
            figures.append((label, match[1]))

    # The printed footer number is authoritative. Appendix footers add a label
    # after it, so take the final line containing only a decimal page number.
    def page_number(needle: str) -> str:
        needle = normalize(needle)
        for page in pages:
            if needle not in normalize(page):
                continue
            matches = re.findall(r"^\s*(\d+)\s*$", page, re.M)
            if matches:
                return matches[-1]
        raise ValueError(f"No printed page found for {needle!r}")

    for index, items in enumerate([headings, figures]):
        instruction = [p for p in body.findall("w:p", NS) if any(" TOC " in (t.text or "") for t in p.findall(".//w:instrText", NS))][index]
        position = body.index(instruction)
        previous_entries = []
        before = []
        after = []
        separated = False
        for old_paragraph in list(body)[position:]:
            previous_entries.append(old_paragraph)
            for run in old_paragraph.findall("w:r", NS):
                fields = run.findall("w:fldChar", NS)
                kinds = [field.get(f"{{{W}}}fldCharType") for field in fields]
                if not separated:
                    before.append(deepcopy(run))
                    if "separate" in kinds:
                        separated = True
                elif "end" in kinds:
                    after.append(deepcopy(run))
                    break
            if after:
                break
        if not separated or not after:
            raise ValueError("Contents field has no complete begin, separate, and end sequence")
        entries = []
        for entry_index, (label, needle) in enumerate(items):
            paragraph = etree.Element(f"{{{W}}}p")
            props = etree.SubElement(paragraph, f"{{{W}}}pPr")
            style = etree.SubElement(props, f"{{{W}}}pStyle")
            style.set(f"{{{W}}}val", "Normal")
            spacing = etree.SubElement(props, f"{{{W}}}spacing")
            spacing.set(f"{{{W}}}after", "100")
            spacing.set(f"{{{W}}}line", "240")
            spacing.set(f"{{{W}}}lineRule", "auto")
            tabs = etree.SubElement(props, f"{{{W}}}tabs")
            tab = etree.SubElement(tabs, f"{{{W}}}tab")
            for key, value in {"val": "right", "leader": "dot", "pos": "9360"}.items():
                tab.set(f"{{{W}}}{key}", value)
            if entry_index == 0:
                paragraph.extend(before)
            run = etree.SubElement(paragraph, f"{{{W}}}r")
            runprops = etree.SubElement(run, f"{{{W}}}rPr")
            font = etree.SubElement(runprops, f"{{{W}}}rFonts")
            font.set(f"{{{W}}}ascii", "Times New Roman")
            font.set(f"{{{W}}}hAnsi", "Times New Roman")
            size = etree.SubElement(runprops, f"{{{W}}}sz")
            size.set(f"{{{W}}}val", "22")
            etree.SubElement(run, f"{{{W}}}t").text = label
            etree.SubElement(run, f"{{{W}}}tab")
            etree.SubElement(run, f"{{{W}}}t").text = page_number(needle)
            if entry_index == len(items) - 1:
                paragraph.extend(after)
            entries.append(paragraph)
        position = body.index(instruction)
        for old_paragraph in previous_entries:
            body.remove(old_paragraph)
        for offset, paragraph in enumerate(entries):
            body.insert(position + offset, paragraph)
    payload["word/document.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    temp = document.with_suffix(".listing-tmp.docx")
    from zipfile import ZIP_DEFLATED

    with ZipFile(temp, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in payload.items():
            archive.writestr(name, data)
    temp.replace(document)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path)
    parser.add_argument("page_text", type=Path)
    arguments = parser.parse_args()
    cache_listings(arguments.document, arguments.page_text)
