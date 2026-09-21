"""Command-line entry points.

``msr-em status-check`` is the one that matters for honesty: it is wired into the
``status-consistency`` CI job and fails the build if ``STATUS.md`` claims a ✅ that no passing
test backs up.

``msr-em report`` builds the milestone report. It exists as a command rather than a script because the
report has to be reproducible: the same checkout produces the same document, and a build that fails
leaves the previous good report in place.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .status import check_status, parse_status_file


def _repo_root() -> Path:
    """Walk up from this file to the directory holding ``pyproject.toml``."""
    here = Path(__file__).resolve()
    for candidate in (here, *here.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
    return Path.cwd()


def _cmd_status_check(args: argparse.Namespace) -> int:
    root = Path(args.repo_root) if args.repo_root else _repo_root()
    status_path = Path(args.status_file) if args.status_file else root / "STATUS.md"

    ok, messages = check_status(status_path, repo_root=root, run_tests=not args.no_run)
    for message in messages:
        print(message, file=sys.stdout if ok else sys.stderr)
    if ok:
        print("status-check: every \u2705 row names a test that passes.")
        return 0
    print("status-check: FAILED. Fix the claim or fix the test.", file=sys.stderr)
    return 1


def _cmd_status_list(args: argparse.Namespace) -> int:
    root = Path(args.repo_root) if args.repo_root else _repo_root()
    status_path = Path(args.status_file) if args.status_file else root / "STATUS.md"
    for row in parse_status_file(status_path):
        nodes = ", ".join(row.node_ids) or "-"
        print(f"{row.symbol}  {row.section:<28}  {row.capability:<46}  {nodes}")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    """Build the milestone report.

    Imported here rather than at module scope because the report content package pulls in the whole
    platform, and ``msr-em status-check`` runs in continuous integration where that import is wasted.
    """
    from msr_em.report import content

    root = Path(args.repo_root) if args.repo_root else _repo_root()
    destination = Path(args.output) if args.output else root / "report" / "out" / "MSR_EM_Platform_Milestone.docx"
    template = Path(args.template) if args.template else None

    try:
        written, statistics = content.write(destination, template=template)
    except content.ReportError as error:
        print(f"report: {error}", file=sys.stderr)
        return 1

    summary = ", ".join(f"{count} {name}" for name, count in statistics.items())
    print(f"report: wrote {written} ({written.stat().st_size / 1e6:.2f} MB)")
    print(f"report: {summary}")
    print("report: open in Word and choose Update Field to build the contents, figures, and references.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="msr-em", description="MSR EM Platform maintenance commands.")
    parser.add_argument("--repo-root", default=None, help="Repository root (default: located via pyproject.toml).")
    parser.add_argument("--status-file", default=None, help="Path to STATUS.md.")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("status-check", help="Assert every STATUS.md \u2705 row names a passing test.")
    check.add_argument("--no-run", action="store_true", help="Parse and validate structure without running pytest.")
    check.set_defaults(func=_cmd_status_check)

    listing = sub.add_parser("status-list", help="Print the parsed capability matrix.")
    listing.set_defaults(func=_cmd_status_list)

    report = sub.add_parser("report", help="Build the milestone report as a .docx.")
    report.add_argument("-o", "--output", default=None, help="Destination path (default: report/out/).")
    report.add_argument("--template", default=None, help="Word template (default: report/ART_MSR_M3_FY25.docx).")
    report.set_defaults(func=_cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
