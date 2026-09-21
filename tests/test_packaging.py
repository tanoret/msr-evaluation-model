"""Guards the P0 packaging invariants.

These exist because ``sys.path`` manipulation was previously duplicated across all eight entry
points, and because an editable install is what lets ``pages/`` import ``msr_em`` without it.
"""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
THIS_FILE = Path(__file__).resolve()
ENTRY_POINTS = [
    path
    for path in (REPO_ROOT / "app.py", *sorted((REPO_ROOT / "pages").glob("*.py")), *sorted((REPO_ROOT / "tests").glob("*.py")))
    if path.resolve() != THIS_FILE
]


def _mutates_sys_path(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr not in {"insert", "append", "extend"}:
            continue
        target = func.value
        if isinstance(target, ast.Attribute) and target.attr == "path":
            owner = target.value
            if isinstance(owner, ast.Name) and owner.id == "sys":
                return True
    return False


@pytest.mark.parametrize("path", ENTRY_POINTS, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_sys_path_manipulation_in_entry_points(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assert not _mutates_sys_path(tree), (
        f"{path.relative_to(REPO_ROOT)} mutates sys.path. Install the package instead: pip install -e '.[dev]'"
    )


@pytest.mark.parametrize("path", ENTRY_POINTS, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_module_level_import_not_at_top(path: Path) -> None:
    """E402 was previously suppressed in all eight entry points to excuse the sys.path hack.

    Checked structurally rather than by looking for the suppression comment, so a renamed or
    differently-spelled suppression cannot slip through.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    seen_statement = False
    offenders: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            if seen_statement:
                offenders.append(f"line {node.lineno}: {ast.unparse(node)[:70]}")
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # module docstring
        else:
            seen_statement = True
    assert offenders == [], f"{path.relative_to(REPO_ROOT)} has module-level imports after code: {offenders}"


def test_package_is_importable_without_path_setup() -> None:
    import msr_em
    import msr_scope_v1

    assert Path(msr_em.__file__).parent.name == "msr_em"
    assert Path(msr_scope_v1.__file__).parent.name == "msr_scope_v1"


def test_pyproject_declares_src_layout_and_both_packages() -> None:
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["setuptools"]["package-dir"] == {"": "src"}
    include = config["tool"]["setuptools"]["packages"]["find"]["include"]
    assert "msr_em*" in include
    assert "msr_scope_v1*" in include


def test_pytest_enforces_strict_xfail_and_strict_markers() -> None:
    """The defect ledger is only meaningful if xfail is strict."""
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    options = config["tool"]["pytest"]["ini_options"]
    assert options["xfail_strict"] is True
    assert "--strict-markers" in options["addopts"]
