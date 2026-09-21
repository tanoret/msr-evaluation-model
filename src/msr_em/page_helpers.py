from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pandas as pd
from pydantic import ValidationError

from msr_scope_v1 import ScopeV1, build_default_scope, load_scope_data


def get_scope_payload(session_state: dict[str, Any]) -> dict[str, Any]:
    payload = session_state.get("scope_data")
    if isinstance(payload, dict):
        return payload
    payload = build_default_scope()
    session_state["scope_data"] = payload
    return payload


def validate_scope_payload(payload: dict[str, Any]) -> ScopeV1:
    return ScopeV1.model_validate(payload)


def load_scope_text_into_session(session_state: dict[str, Any], raw_text: str, suffix: str) -> ScopeV1:
    payload = load_scope_data(raw_text, suffix)
    scope = ScopeV1.model_validate(payload)
    session_state["scope_data"] = scope.to_clean_dict()
    return scope


def scope_badges(scope: ScopeV1) -> list[str]:
    dv = scope.design_variant
    return [
        dv.fuel_form.replace("_", " "),
        dv.salt_family,
        dv.neutron_spectrum,
        dv.primary_configuration.replace("_", " "),
        dv.drain_system.replace("_", " "),
        f"{dv.target_power_mwth:g} MWth",
    ]


def normalize_records(records: Iterable[Any]) -> pd.DataFrame:
    payloads: list[dict[str, Any]] = []
    for record in records:
        if hasattr(record, "model_dump"):
            payloads.append(record.model_dump(mode="json"))
        elif isinstance(record, dict):
            payloads.append(record)
        else:
            payloads.append({"value": str(record)})
    if not payloads:
        return pd.DataFrame()
    return pd.json_normalize(payloads, sep=".")


def validation_error_text(exc: ValidationError) -> str:
    lines = []
    for item in exc.errors():
        location = ".".join(str(part) for part in item.get("loc", []))
        message = item.get("msg", "Invalid value")
        lines.append(f"- {location}: {message}")
    return "\n".join(lines)
