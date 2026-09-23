"""Scientific display labels for categorical values supplied by the analysis models."""

from __future__ import annotations

import re
from dataclasses import replace

from msr_em.report.document import Report, Table

_NAMES = {
    "test_or_micro": "test or microreactor",
    "circulating_liquid_fuel": "circulating liquid fuel",
    "static_salt_fuel": "stationary fuel",
    "li7_enriched": "lithium-7 enriched",
    "cl37_enriched": "chlorine-37 enriched",
    "flibe": "FLiBe",
    "flinak": "FLiNaK",
    "hastelloy_n": "Hastelloy N",
    "lif_naf_kf": "LiF-NaF-KF",
    "nacl_mgcl2": "NaCl-MgCl2",
    "kcl_zrcl4": "KCl-ZrCl4",
    "str": "text",
    "str or None": "text or unspecified",
    "None": "unspecified",
    "bool": "yes or no",
    "float": "numerical value",
    "ScenarioSpec": "scenario definition",
    "HydraulicLoopSpec": "hydraulic loop specification",
    "HeatTransferSurface": "thermal exchange surface",
    "ScopeV1": "design specification",
    "PlantDesignPackage": "plant design basis",
    "HazopStudy": "hazard study",
}


def scientific_text(text: str) -> str:
    """Preserve mathematical notation while spelling out machine-readable category labels."""
    if text.startswith("Cause/consequence/safeguard text written for this repository"):
        if "no subject-specific" in text:
            return "Generic engineering assessment for a guideword and parameter at a salt-wetted node."
        return "Equipment-specific engineering assessment for the stated subject, parameter, and guideword."
    if text.startswith("Reduced-order value inherited from this repository"):
        return "Preliminary inherited estimate; external source unspecified"
    if "'BPE' is this repository's label" in text:
        return "Below the stated screening frequency. The study uses BPE as an internal category for screened events."
    if text.startswith("The effect occurs earlier in a sequence"):
        return "The effect occurs earlier in the intended sequence of operations."
    if text.startswith("The effect occurs later in a sequence"):
        return "The effect occurs later in the intended sequence of operations."
    pieces = re.split(r"(\$[^$]*\$|\{(?:eq|fig|tab):[^}]+\})", text)
    for i in range(0, len(pieces), 2):
        part = pieces[i]
        part = _NAMES.get(part, part)
        part = re.sub(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b", lambda m: _NAMES.get(m[0], m[0].replace("_", " ")), part)
        for identifier, phrase in _NAMES.items():
            if identifier[:1].isupper() and identifier != "None":
                part = re.sub(r"\b" + re.escape(identifier) + r"\b", phrase, part)
        pieces[i] = part
    return "".join(pieces)


def apply_scientific_labels(report: Report) -> None:
    sections = [report.front_matter, *(chapter.blocks for chapter in report.chapters), *(appendix.blocks for appendix in report.appendices)]
    for blocks in sections:
        for block in blocks:
            for field in ("text", "caption", "title"):
                value = getattr(block, field, None)
                if isinstance(value, str):
                    setattr(block, field, scientific_text(value))
            for field in ("where", "definitions"):
                value = getattr(block, field, None)
                if value:
                    setattr(block, field, [(symbol, scientific_text(description)) for symbol, description in value])
            if isinstance(block, Table):
                block.header = [replace(cell, text=scientific_text(cell.text)) for cell in block.header]
                block.rows = [[replace(cell, text=scientific_text(cell.text)) for cell in row] for row in block.rows]
