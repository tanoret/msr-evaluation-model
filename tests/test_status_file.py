"""Makes the ``STATUS.md`` honesty rule executable.

The rule: **every ✅ row names a CI-runnable test.** These tests enforce it from inside the suite,
so a bad claim fails ``pytest`` as well as the dedicated ``status-consistency`` CI job.

Test *existence* is checked here by pytest collection rather than by executing the cited tests.
Running them from inside a test run would recurse; the CI job runs them for real via
``msr-em status-check``.
"""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from msr_em.status import ABSENT, DEFECT_LEDGER, VERIFIED, parse_status_file, validate_rows
from test_known_defects import CLEARED, ClearedDefect

REPO_ROOT = Path(__file__).resolve().parents[1]
STATUS_PATH = REPO_ROOT / "STATUS.md"


@pytest.fixture(scope="module")
def rows() -> list:
    return parse_status_file(STATUS_PATH)


@pytest.fixture(scope="module")
def collected_node_ids() -> set[str]:
    """Every node id pytest can actually collect, with parametrisation stripped."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "--no-header", "-p", "no:cacheprovider", "tests"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"collection failed:\n{result.stdout}\n{result.stderr}"
    nodes: set[str] = set()
    for line in result.stdout.splitlines():
        line = line.strip()
        if "::" not in line or " " in line:
            continue
        nodes.add(line)
        nodes.add(line.split("[", 1)[0])
    return nodes


def test_status_file_is_structurally_valid(rows: list) -> None:
    problems = validate_rows(rows)
    assert problems == [], "STATUS.md structural problems:\n  " + "\n  ".join(problems)


def test_every_verified_row_names_an_existing_test(rows: list, collected_node_ids: set[str]) -> None:
    missing: list[str] = []
    for row in rows:
        if not row.claims_verified:
            continue
        for node in row.node_ids:
            if node not in collected_node_ids:
                missing.append(f"{row} cites {node!r}, which pytest cannot collect")
    assert missing == [], "STATUS.md cites nonexistent tests:\n  " + "\n  ".join(missing)


def test_verified_rows_exist_at_all(rows: list) -> None:
    """A STATUS.md with no ✅ rows would pass the checks above vacuously."""
    assert sum(1 for row in rows if row.claims_verified) >= 10


def test_absent_rows_only_cite_the_defect_ledger(rows: list) -> None:
    """An ❌ row may cite the strict-xfail that proves the absence, and nothing else."""
    for row in rows:
        if row.symbol != ABSENT:
            continue
        offenders = [node for node in row.node_ids if not node.startswith(DEFECT_LEDGER)]
        assert offenders == [], f"{row} is marked {ABSENT} but cites passing tests {offenders}"


def test_verified_rows_never_cite_the_defect_ledger(rows: list) -> None:
    """A ✅ backed by an xfail would be a claim backed by a known failure."""
    for row in rows:
        if not row.claims_verified:
            continue
        offenders = [node for node in row.node_ids if node.startswith(DEFECT_LEDGER)]
        assert offenders == [], f"{row} claims {VERIFIED} while citing the defect ledger: {offenders}"


def test_legend_defines_every_symbol_in_use(rows: list) -> None:
    lines = STATUS_PATH.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip().startswith("## Legend"))
    end = next(
        (i for i, line in enumerate(lines[start + 1 :], start=start + 1) if line.strip().startswith("## ")),
        len(lines),
    )
    legend = "\n".join(lines[start:end])
    for row in rows:
        assert row.symbol in legend, f"{row.symbol} is used at STATUS.md:{row.line_number} but absent from the legend"


def test_open_defect_ledger_entries_are_strict() -> None:
    """An open ledger entry must be ``xfail(strict=True)`` with a reason naming the source location.

    A non-strict xfail lets a fix land silently, which is the failure mode this repository has already
    demonstrated seventeen times over: the behaviour becomes correct, nobody notices, and the
    ``STATUS.md`` row stays 🟡 while the code is actually fine -- or worse, a later change breaks it
    again and the xfail absorbs that too.

    The ledger currently has no open entries, so this passes over an empty set. It is the constraint
    that applies when the next defect is recorded, not a measurement of the present state; the
    anti-deletion guard for the *cleared* entries lives in the ledger itself, as
    ``test_every_cleared_defect_still_has_a_live_test``.
    """
    ledger = REPO_ROOT / "tests" / "test_known_defects.py"
    tree = ast.parse(ledger.read_text(encoding="utf-8"), filename=str(ledger))

    problems: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("test_"):
            continue
        for decorator in node.decorator_list:
            if not (isinstance(decorator, ast.Call) and ast.unparse(decorator.func).endswith("xfail")):
                continue
            keywords = {kw.arg: kw.value for kw in decorator.keywords}
            strict = keywords.get("strict")
            if not (isinstance(strict, ast.Constant) and strict.value is True):
                problems.append(f"{node.name}: xfail is not strict=True")
            reason = keywords.get("reason")
            if reason is None:
                problems.append(f"{node.name}: xfail has no reason")
            elif isinstance(reason, ast.Constant) and len(str(reason.value)) < 60:
                problems.append(f"{node.name}: xfail reason is too terse to identify the defect")
            elif isinstance(reason, ast.Constant) and ".py" not in str(reason.value):
                problems.append(f"{node.name}: xfail reason names no source location")

    assert problems == [], "defect ledger problems:\n  " + "\n  ".join(problems)


@pytest.mark.parametrize("cleared", CLEARED, ids=lambda c: c.node_id)
def test_every_cleared_defect_still_has_a_live_test(cleared: ClearedDefect) -> None:
    """The relocated assertion must still exist, under the name the ledger records.

    This is the anti-deletion guard. Relocating a test and deleting it look identical to the ledger,
    so the destination is resolved by import rather than trusted.

    It lives here rather than in the ledger for the same reason the ledger holds no assertions about
    itself: the ✅ ``STATUS.md`` row for the ledger has to cite the test that backs it, and a ✅ row
    may not cite ``tests/test_known_defects.py``. Putting the guard in the file it guards would have
    left the claim either uncitable or citing a file the checker rejects.
    """
    module = importlib.import_module(cleared.module)
    assert hasattr(module, cleared.test), (
        f"{cleared.phase} defect ({cleared.defect}) cites {cleared.node_id}, which no longer exists. "
        "If the test was renamed, update CLEARED; if it was deleted, the defect is unguarded again."
    )
    assert callable(getattr(module, cleared.test))


def test_the_ledger_records_every_phase_that_claimed_a_fix() -> None:
    """A phase that closed defects but left no ledger entry would be an unaudited claim."""
    phases = {entry.phase for entry in CLEARED}
    for expected in ("P1", "P2", "P3", "P4", "P5"):
        assert any(expected in phase for phase in phases), f"no cleared defect recorded for {expected}"
    assert len(CLEARED) >= 17, f"the ledger records {len(CLEARED)} cleared defects; entries must not be dropped"


def test_every_cleared_defect_is_still_cited_by_a_status_row(rows: list) -> None:
    """A cleared defect's relocated test must be the node ``STATUS.md`` cites, not the ledger.

    ``msr-em status-check`` already rejects a ✅ row that cites ``tests/test_known_defects.py``. This
    approaches the same rule from the other side: every destination recorded in the ledger's
    ``CLEARED`` manifest must be cited by at least one row, so relocating a test cannot quietly orphan
    the claim it was supporting -- which would leave the defect fixed, the guard in place, and nothing
    in the status file admitting that either happened.
    """
    cited: set[str] = set()
    for row in rows:
        cited.update(row.node_ids)

    orphaned = [f"{entry.phase}: {entry.node_id}" for entry in CLEARED if entry.node_id not in cited]
    assert orphaned == [], "cleared defects whose relocated test is cited by no STATUS.md row:\n  " + "\n  ".join(orphaned)


def test_status_check_cli_runs(tmp_path: Path) -> None:
    """The CLI must report a fabricated ✅ as a failure."""
    bad = tmp_path / "STATUS.md"
    bad.write_text(
        "# Legend\n\n| Symbol | Meaning |\n|---|---|\n| \u2705 unit | verified |\n\n"
        "## Fake\n\n| Capability | Status | Evidence |\n|---|---|---|\n"
        "| Something impressive | \u2705 unit | it works, trust me |\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "msr_em.cli", "--status-file", str(bad), "status-check", "--no-run"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "names no pytest node id" in result.stderr
