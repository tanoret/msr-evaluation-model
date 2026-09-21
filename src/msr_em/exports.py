from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import yaml

from msr_scope_v1 import ScopeV1, dump_scope_json, dump_scope_yaml

from .models import PlantDesignPackage


def _flatten_mapping(item: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in item.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(_flatten_mapping(value, full_key))
        elif isinstance(value, list):
            if value and all(isinstance(entry, dict) for entry in value):
                flat[full_key] = json.dumps(value, ensure_ascii=False)
            else:
                flat[full_key] = "; ".join(str(entry) for entry in value)
        else:
            flat[full_key] = value
    return flat


def table_to_csv(rows: Iterable[dict[str, Any]]) -> str:
    rows_list = [dict(row) for row in rows]
    if not rows_list:
        return ""
    flattened = [_flatten_mapping(row) for row in rows_list]
    fieldnames: list[str] = []
    for row in flattened:
        for field in row:
            if field not in fieldnames:
                fieldnames.append(field)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(flattened)
    return buffer.getvalue()


def package_to_dict(package: PlantDesignPackage) -> dict[str, Any]:
    return package.model_dump(mode="json")


def package_to_json(package: PlantDesignPackage) -> str:
    return json.dumps(package_to_dict(package), indent=2, ensure_ascii=False)


def package_to_yaml(package: PlantDesignPackage) -> str:
    return yaml.safe_dump(package_to_dict(package), sort_keys=False, allow_unicode=True)


def package_to_markdown(scope: ScopeV1, package: PlantDesignPackage) -> str:
    lines: list[str] = []
    lines.append(f"# MSR Evaluation Model Design Package — {package.variant_id}")
    lines.append("")
    lines.append(package.architecture_summary)
    lines.append("")
    lines.append("## Step 1 scope summary")
    lines.append("")
    for key, value in package.scope_summary.items():
        lines.append(f"- **{key.replace('_', ' ')}:** {value}")
    lines.append("")
    lines.append("## Controlled baseline")
    lines.append("")
    lines.append("### Systems")
    for system in package.systems:
        lines.append(f"- **{system.system_id} — {system.name}:** {system.description}")
    lines.append("")
    lines.append("### Components")
    for component in package.components:
        basis = component.basis.status
        lines.append(
            f"- **{component.tag} — {component.name}** ({component.kind}, {component.zone}) — {component.description} _Basis: {basis}_"
        )
    lines.append("")
    lines.append("### Control narrative")
    lines.append(package.control_narrative)
    lines.append("")
    lines.append("### Representative trips")
    for trip in package.trips:
        lines.append(f"- **{trip.tag} — {trip.name}:** {trip.cause_logic}")
    lines.append("")
    lines.append("### Startup sequence")
    for step in package.startup_sequence:
        lines.append(f"{step.step}. {step.action} — _{step.expected_confirmation}_")
    lines.append("")
    lines.append("### Shutdown sequence")
    for step in package.shutdown_sequence:
        lines.append(f"{step.step}. {step.action} — _{step.expected_confirmation}_")
    lines.append("")
    lines.append("### Design assumptions")
    for assumption in package.design_assumptions:
        lines.append(f"- {assumption}")
    lines.append("")
    lines.append("## Scope payload")
    lines.append("")
    lines.append("```yaml")
    lines.append(dump_scope_yaml(scope).strip())
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def build_export_bundle(scope: ScopeV1, package: PlantDesignPackage) -> bytes:
    payload = package_to_dict(package)
    buffer = io.BytesIO()
    with ZipFile(buffer, mode="w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("scope/msr_scope_v1.json", dump_scope_json(scope))
        zf.writestr("scope/msr_scope_v1.yaml", dump_scope_yaml(scope))
        zf.writestr("design/plant_design.json", json.dumps(payload, indent=2, ensure_ascii=False))
        zf.writestr("design/plant_design.yaml", yaml.safe_dump(payload, sort_keys=False, allow_unicode=True))
        zf.writestr("design/plant_design.md", package_to_markdown(scope, package))
        zf.writestr("design/pfd.svg", package.pfd_svg)
        zf.writestr("design/pid.svg", package.pid_svg)
        zf.writestr("tables/systems.csv", table_to_csv(item.model_dump(mode="json") for item in package.systems))
        zf.writestr("tables/components.csv", table_to_csv(item.model_dump(mode="json") for item in package.components))
        zf.writestr("tables/interfaces.csv", table_to_csv(item.model_dump(mode="json") for item in package.interfaces))
        zf.writestr("tables/instruments.csv", table_to_csv(item.model_dump(mode="json") for item in package.instruments))
        zf.writestr("tables/control_loops.csv", table_to_csv(item.model_dump(mode="json") for item in package.control_loops))
        zf.writestr("tables/trips.csv", table_to_csv(item.model_dump(mode="json") for item in package.trips))
        zf.writestr("tables/modes.csv", table_to_csv(item.model_dump(mode="json") for item in package.modes))
        zf.writestr("tables/startup_sequence.csv", table_to_csv(item.model_dump(mode="json") for item in package.startup_sequence))
        zf.writestr("tables/shutdown_sequence.csv", table_to_csv(item.model_dump(mode="json") for item in package.shutdown_sequence))
        zf.writestr(
            "tables/design_assumptions.csv",
            table_to_csv({"assumption": text, "index": idx + 1} for idx, text in enumerate(package.design_assumptions)),
        )
        zf.writestr(
            "tables/simulation_defaults.json", json.dumps(package.simulation_defaults.model_dump(mode="json"), indent=2, ensure_ascii=False)
        )
    return buffer.getvalue()


def write_bundle(scope: ScopeV1, package: PlantDesignPackage, path: str | Path) -> Path:
    output_path = Path(path)
    output_path.write_bytes(build_export_bundle(scope, package))
    return output_path
