from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import yaml

from msr_scope_v1 import ScopeV1, dump_scope_json, dump_scope_yaml

from .exports import package_to_json, package_to_yaml, table_to_csv
from .models import PlantDesignPackage
from .step3_models import Step3ExecutionBundle


def bundle_to_dict(bundle: Step3ExecutionBundle) -> dict[str, Any]:
    payload = bundle.to_metadata_dict()
    payload["tables"] = {
        "branch_states_rows": int(len(bundle.branch_states)),
        "depletion_history_rows": int(len(bundle.depletion_history)),
        "transient_history_rows": int(len(bundle.transient_history)),
        "precursor_history_rows": int(len(bundle.precursor_history)),
        "chemistry_history_rows": int(len(bundle.chemistry_history)),
        "event_log_rows": int(len(bundle.event_log)),
    }
    payload["flux_shapes"] = {
        "radial_flux_map": list(np.asarray(bundle.radial_flux_map).shape),
        "axial_flux_map": list(np.asarray(bundle.axial_flux_map).shape),
        "snapshots": {key: list(np.asarray(value).shape) for key, value in bundle.flux_snapshots.items()},
    }
    return payload


def bundle_to_json(bundle: Step3ExecutionBundle) -> str:
    return json.dumps(bundle_to_dict(bundle), indent=2, ensure_ascii=False)


def bundle_to_yaml(bundle: Step3ExecutionBundle) -> str:
    return yaml.safe_dump(bundle_to_dict(bundle), sort_keys=False, allow_unicode=True)


def _npy_bytes(array: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    np.save(buffer, array)
    return buffer.getvalue()


def _array_to_csv(array: np.ndarray) -> str:
    array = np.asarray(array)
    if array.ndim == 1:
        return "index,value\n" + "\n".join(f"{idx},{value}" for idx, value in enumerate(array.tolist())) + "\n"
    rows = []
    header = ",".join(["row"] + [f"col_{idx}" for idx in range(array.shape[1])])
    rows.append(header)
    for idx, row in enumerate(array):
        rows.append(",".join([str(idx)] + [str(value) for value in row.tolist()]))
    return "\n".join(rows) + "\n"


def build_step3_export_bundle(scope: ScopeV1, package: PlantDesignPackage, bundle: Step3ExecutionBundle) -> bytes:
    buffer = io.BytesIO()
    metadata = bundle_to_dict(bundle)
    with ZipFile(buffer, mode="w", compression=ZIP_DEFLATED) as zf:
        zf.writestr("scope/msr_scope_v1.json", dump_scope_json(scope))
        zf.writestr("scope/msr_scope_v1.yaml", dump_scope_yaml(scope))
        zf.writestr("design/plant_design.json", package_to_json(package))
        zf.writestr("design/plant_design.yaml", package_to_yaml(package))
        zf.writestr("step3/metadata.json", json.dumps(metadata, indent=2, ensure_ascii=False))
        zf.writestr("step3/metadata.yaml", yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True))
        zf.writestr("step3/openmc_model.py", bundle.openmc_script)
        zf.writestr("step3/openmc_manifest.json", json.dumps(bundle.openmc_manifest, indent=2, ensure_ascii=False))
        zf.writestr("tables/branch_states.csv", bundle.branch_states.to_csv(index=False))
        if not bundle.depletion_history.empty:
            zf.writestr("tables/depletion_history.csv", bundle.depletion_history.to_csv(index=False))
        zf.writestr("tables/transient_history.csv", bundle.transient_history.to_csv(index=False))
        zf.writestr("tables/precursor_history.csv", bundle.precursor_history.to_csv(index=False))
        zf.writestr("tables/chemistry_history.csv", bundle.chemistry_history.to_csv(index=False))
        zf.writestr("tables/event_log.csv", table_to_csv(bundle.event_log))
        radial = np.asarray(bundle.radial_flux_map)
        axial = np.asarray(bundle.axial_flux_map)
        zf.writestr("arrays/radial_flux_map.npy", _npy_bytes(radial))
        zf.writestr("arrays/radial_flux_map.csv", _array_to_csv(radial))
        zf.writestr("arrays/axial_flux_map.npy", _npy_bytes(axial))
        zf.writestr("arrays/axial_flux_map.csv", _array_to_csv(axial))
        for key, value in bundle.flux_snapshots.items():
            arr = np.asarray(value)
            zf.writestr(f"arrays/{key}.npy", _npy_bytes(arr))
            zf.writestr(f"arrays/{key}.csv", _array_to_csv(arr))
    return buffer.getvalue()


def write_step3_bundle(scope: ScopeV1, package: PlantDesignPackage, bundle: Step3ExecutionBundle, path: str | Path) -> Path:
    output_path = Path(path)
    output_path.write_bytes(build_step3_export_bundle(scope, package, bundle))
    return output_path
