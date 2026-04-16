from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .models import ScopeV1


SUPPORTED_EXTENSIONS = {".json", ".yaml", ".yml"}


def load_scope_data(raw_text: str, suffix: str) -> dict[str, Any]:
    suffix = suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix}. Use JSON or YAML.")
    if suffix == ".json":
        data = json.loads(raw_text)
    else:
        data = yaml.safe_load(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Loaded scope data must be a JSON/YAML object.")
    return data


def load_scope_file(path: str | Path) -> dict[str, Any]:
    file_path = Path(path)
    return load_scope_data(file_path.read_text(encoding="utf-8"), file_path.suffix)


def dump_scope_json(scope: ScopeV1 | dict[str, Any]) -> str:
    payload = scope.to_clean_dict() if isinstance(scope, ScopeV1) else scope
    return json.dumps(payload, indent=2, sort_keys=False)


def dump_scope_yaml(scope: ScopeV1 | dict[str, Any]) -> str:
    payload = scope.to_clean_dict() if isinstance(scope, ScopeV1) else scope
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
