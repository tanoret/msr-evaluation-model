from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import yaml

from msr_scope_v1 import ScopeV1, dump_scope_json, dump_scope_yaml

from .exports import package_to_json, package_to_yaml, table_to_csv
from .models import PlantDesignPackage
from .step4_models import Step4ExecutionBundle


def bundle_to_dict(bundle: Step4ExecutionBundle) -> dict[str, Any]:
    return bundle.to_metadata_dict()


def bundle_to_json(bundle: Step4ExecutionBundle) -> str:
    return json.dumps(bundle_to_dict(bundle), indent=2, ensure_ascii=False)


def bundle_to_yaml(bundle: Step4ExecutionBundle) -> str:
    return yaml.safe_dump(bundle_to_dict(bundle), sort_keys=False, allow_unicode=True)


def build_step4_export_bundle(scope: ScopeV1, package: PlantDesignPackage, bundle: Step4ExecutionBundle) -> bytes:
    buffer = io.BytesIO()
    metadata = bundle_to_dict(bundle)
    with ZipFile(buffer, mode="w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("scope/msr_scope_v1.json", dump_scope_json(scope))
        zf.writestr("scope/msr_scope_v1.yaml", dump_scope_yaml(scope))
        zf.writestr("design/plant_design.json", package_to_json(package))
        zf.writestr("design/plant_design.yaml", package_to_yaml(package))
        zf.writestr("step4/metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False))
        zf.writestr("step4/metadata.yaml", yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True))
        zf.writestr("tables/thermal_history.csv", bundle.thermal_history.to_csv(index=False))
        zf.writestr("tables/regime_history.csv", bundle.regime_history.to_csv(index=False))
        zf.writestr("tables/mechanics_history.csv", bundle.mechanics_history.to_csv(index=False))
        zf.writestr("tables/energy_history.csv", bundle.energy_history.to_csv(index=False))
        zf.writestr("tables/event_log.csv", table_to_csv(bundle.event_log))
    return buffer.getvalue()


def write_step4_bundle(scope: ScopeV1, package: PlantDesignPackage, bundle: Step4ExecutionBundle, path: str | Path) -> Path:
    output_path = Path(path)
    output_path.write_bytes(build_step4_export_bundle(scope, package, bundle))
    return output_path
