"""Parse and enforce ``STATUS.md``.

``STATUS.md`` is the single claim surface for this repository. The rule it enforces, adopted
verbatim from the sibling ``montecarlo_gpu`` project, is:

    **Every ✅ row names a CI-runnable test.**

This module makes that rule executable. :func:`parse_status_file` reads the capability tables and
:func:`check_status` runs the named tests, so a ✅ cannot be written without a test behind it. The
``status-consistency`` CI job calls ``msr-em status-check``; a ✅ with a missing, misnamed, skipped
or failing test fails the build.

Legend symbols and their meaning (see ``STATUS.md`` for the authoritative copy):

=========  ===================================================================
``✅``      Verified by a named test that passes in CI
``🟡``      Partially implemented; behaviour is known-incomplete
``⚪``      Implemented but unvalidated — no source or benchmark behind it
``❌``      Absent; named here so its absence is not mistaken for presence
=========  ===================================================================
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

VERIFIED = "\u2705"  # ✅
PARTIAL = "\U0001f7e1"  # 🟡
UNVALIDATED = "\u26aa"  # ⚪
ABSENT = "\u274c"  # ❌

LEGEND_SYMBOLS = (VERIFIED, PARTIAL, UNVALIDATED, ABSENT)

#: Qualifiers a ✅ may carry to say *what kind* of evidence exists.
VERIFIED_KINDS = ("unit", "integration", "benchmark")

_TABLE_ROW = re.compile(r"^\s*\|(?P<body>.*)\|\s*$")
_SEPARATOR = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_CODE_SPAN = re.compile(r"`([^`]+)`")
#: A pytest node id: a path ending in ``.py`` followed by ``::name`` at least once.
_NODE_ID = re.compile(r"^[\w./\-]+\.py::[\w:\[\]\-. =,/]+$")


class StatusError(RuntimeError):
    """Raised when ``STATUS.md`` is malformed or makes an unbacked claim."""


@dataclass(frozen=True)
class StatusRow:
    """One capability row from a ``STATUS.md`` table."""

    capability: str
    symbol: str
    status_text: str
    evidence: str
    line_number: int
    section: str
    node_ids: tuple[str, ...] = field(default_factory=tuple)

    @property
    def claims_verified(self) -> bool:
        return self.symbol == VERIFIED

    def __str__(self) -> str:
        return f"{self.section} / {self.capability} (STATUS.md:{self.line_number})"


def _split_row(body: str) -> list[str]:
    return [cell.strip() for cell in body.split("|")]


def _extract_symbol(cell: str) -> str | None:
    for symbol in LEGEND_SYMBOLS:
        if symbol in cell:
            return symbol
    return None


def _extract_node_ids(cell: str) -> tuple[str, ...]:
    return tuple(span for span in _CODE_SPAN.findall(cell) if _NODE_ID.match(span))


def parse_status_file(path: Path) -> list[StatusRow]:
    """Read every capability row out of ``STATUS.md``.

    A capability row is any markdown table row whose second column carries a legend symbol.
    Rows in the legend table itself are skipped, since they define the symbols rather than
    make claims with them.
    """
    if not path.is_file():
        raise StatusError(f"{path} does not exist; the repository must publish a STATUS.md")

    rows: list[StatusRow] = []
    section = "(top)"
    in_legend = False

    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#"):
            section = stripped.lstrip("#").strip()
            in_legend = section.lower().startswith("legend")
            continue
        if in_legend or _SEPARATOR.match(line):
            continue
        match = _TABLE_ROW.match(line)
        if match is None:
            continue
        cells = _split_row(match.group("body"))
        if len(cells) < 3:
            continue
        symbol = _extract_symbol(cells[1])
        if symbol is None:
            continue
        evidence = cells[2]
        rows.append(
            StatusRow(
                capability=cells[0],
                symbol=symbol,
                status_text=cells[1],
                evidence=evidence,
                line_number=line_number,
                section=section,
                node_ids=_extract_node_ids(evidence),
            )
        )
    if not rows:
        raise StatusError(f"{path} contains no capability rows; the parser or the file is wrong")
    return rows


#: Test module holding the strict-xfail ledger. A ❌ or 🟡 row may cite a node here — an xfail
#: test is positive evidence that the capability is *missing*, which is exactly what those
#: symbols claim. Citing a passing test from a ❌ row is what must be rejected.
DEFECT_LEDGER = "tests/test_known_defects.py"


def validate_rows(rows: list[StatusRow]) -> list[str]:
    """Structural checks that need no test run. Returns human-readable problems."""
    problems: list[str] = []
    for row in rows:
        if row.claims_verified:
            if not row.node_ids:
                problems.append(f"{row} claims {VERIFIED} but its evidence column names no pytest node id. Evidence was: {row.evidence!r}")
                continue
            kind = row.status_text.replace(VERIFIED, "").strip().lower()
            if kind and kind not in VERIFIED_KINDS:
                problems.append(f"{row} uses unknown {VERIFIED} qualifier {kind!r}; expected one of {VERIFIED_KINDS}")
            offenders = [node for node in row.node_ids if node.startswith(DEFECT_LEDGER)]
            if offenders:
                problems.append(
                    f"{row} claims {VERIFIED} but cites the defect ledger {offenders}. "
                    "Move the test out of the ledger once the defect is fixed."
                )
        elif row.symbol == ABSENT:
            offenders = [node for node in row.node_ids if not node.startswith(DEFECT_LEDGER)]
            if offenders:
                problems.append(
                    f"{row} is marked {ABSENT} yet cites {offenders}, which are not in {DEFECT_LEDGER}. "
                    f"An {ABSENT} row may only cite the strict-xfail test that proves the absence."
                )
    return problems


def _run_pytest(node_ids: list[str], *, repo_root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", *node_ids],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def check_status(
    status_path: Path,
    *,
    repo_root: Path | None = None,
    run_tests: bool = True,
) -> tuple[bool, list[str]]:
    """Enforce the ✅-needs-a-test rule.

    Returns ``(ok, messages)``. ``messages`` is non-empty on failure and describes every
    problem found, so one CI run reports all of them rather than the first.
    """
    repo_root = repo_root or status_path.parent
    rows = parse_status_file(status_path)
    problems = validate_rows(rows)

    verified = [row for row in rows if row.claims_verified]
    node_ids = sorted({node for row in verified for node in row.node_ids})

    messages = list(problems)
    if run_tests and node_ids:
        result = _run_pytest(node_ids, repo_root=repo_root)
        if result.returncode != 0:
            tail = (result.stdout or result.stderr).strip().splitlines()[-25:]
            messages.append(
                "The tests named by "
                + VERIFIED
                + " rows did not all pass. pytest exit code "
                + f"{result.returncode}:\n  "
                + "\n  ".join(tail)
            )
        elif "skipped" in (result.stdout or "") and "0 skipped" not in (result.stdout or ""):
            messages.append(
                f"Some tests named by {VERIFIED} rows were skipped. A skipped test is not evidence; "
                "mark the row 🟡 or make the test run unconditionally in CI."
            )

    summary = _summarise(rows, node_count=len(node_ids))
    return (not messages), [*messages, summary]


def _summarise(rows: list[StatusRow], *, node_count: int) -> str:
    counts = {symbol: sum(1 for row in rows if row.symbol == symbol) for symbol in LEGEND_SYMBOLS}
    parts = [f"{symbol} {counts[symbol]}" for symbol in LEGEND_SYMBOLS]
    return f"STATUS.md: {len(rows)} capability rows ({', '.join(parts)}); {node_count} distinct test nodes cited."
