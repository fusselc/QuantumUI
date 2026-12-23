"""Load-time migrations for private experiment records."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

from pydantic import ValidationError

from app.models.schemas import (
    EXPERIMENT_SCHEMA_VERSION,
    CircuitOperation,
    CodeVersionEntry,
    ExecutionConfig,
    ExecutionResult,
    ExecutionRunRecord,
    ExperimentRecord,
    ExplanationByLevel,
    NoiseMetadata,
    Provenance,
    SharingState,
    TranspilerSettings,
    ValidationReport,
)

LEGACY_SCHEMA_VERSIONS = frozenset({"0.1.0", "1.0.0"})
_EXPERIMENT_FIELDS = frozenset(ExperimentRecord.model_fields)
_NESTED_MODELS: dict[str, type[Any]] = {
    "sharing_state": SharingState,
    "provenance": Provenance,
    "execution_config": ExecutionConfig,
    "execution_result": ExecutionResult,
    "validation_report": ValidationReport,
    "explanation_by_level": ExplanationByLevel,
}
_LIST_MODELS: dict[str, type[Any]] = {
    "code_version_history": CodeVersionEntry,
    "circuit_operations": CircuitOperation,
    "execution_history": ExecutionRunRecord,
}


class ExperimentRecordLoadError(Exception):
    """Raised when a stored experiment file cannot be read as a valid record."""


class UnsupportedExperimentSchemaError(ExperimentRecordLoadError):
    """Raised when a stored experiment uses a schema version this release cannot migrate."""


def detect_schema_version(data: dict[str, Any]) -> str | None:
    """Return the declared schema version, or None for unversioned v0.1.0 files."""
    if "schema_version" in data:
        value = data["schema_version"]
        if not isinstance(value, str) or not value.strip():
            raise ExperimentRecordLoadError("This experiment file has an unreadable schema version.")
        return value
    provenance = data.get("provenance")
    if isinstance(provenance, dict) and "schema_version" in provenance:
        nested = provenance["schema_version"]
        if nested is None:
            return None
        if not isinstance(nested, str) or not nested.strip():
            raise ExperimentRecordLoadError("This experiment file has an unreadable schema version.")
        return nested
    return None


def _as_dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _strip_unknown_fields(model_cls: type[Any], payload: dict[str, Any]) -> dict[str, Any]:
    allowed = frozenset(model_cls.model_fields)
    return {key: value for key, value in payload.items() if key in allowed}


def _strip_legacy_unknown_fields(data: dict[str, Any]) -> dict[str, Any]:
    cleaned = {key: value for key, value in data.items() if key in _EXPERIMENT_FIELDS}
    for field_name, model_cls in _NESTED_MODELS.items():
        nested = _as_dict(cleaned.get(field_name))
        if nested is None:
            continue
        nested = _strip_unknown_fields(model_cls, nested)
        if field_name == "execution_config":
            transpiler = _as_dict(nested.get("transpiler_settings"))
            if transpiler is not None:
                nested["transpiler_settings"] = _strip_unknown_fields(TranspilerSettings, transpiler)
        if field_name == "execution_result":
            noise = _as_dict(nested.get("noise_metadata"))
            if noise is not None:
                nested["noise_metadata"] = _strip_unknown_fields(NoiseMetadata, noise)
        cleaned[field_name] = nested
    for field_name, model_cls in _LIST_MODELS.items():
        items = cleaned.get(field_name)
        if not isinstance(items, list):
            continue
        stripped_items: list[Any] = []
        for item in items:
            item_dict = _as_dict(item)
            if item_dict is None:
                stripped_items.append(item)
                continue
            item_dict = _strip_unknown_fields(model_cls, item_dict)
            if field_name == "execution_history":
                noise = _as_dict(item_dict.get("noise_metadata"))
                if noise is not None:
                    item_dict["noise_metadata"] = _strip_unknown_fields(NoiseMetadata, noise)
            stripped_items.append(item_dict)
        cleaned[field_name] = stripped_items
    return cleaned


def _default_sharing_state() -> dict[str, Any]:
    return {
        "private": True,
        "repository": False,
        "dataset": False,
        "social": False,
        "research_package": False,
        "consent_timestamps": {},
    }


def _default_provenance() -> dict[str, Any]:
    return {
        "qiskit_version": "unknown",
        "qiskit_aer_version": "unknown",
        "adapter_used": "offline_generator",
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "hardware_confirmed": False,
    }


def _fill_sharing_state(raw: Any) -> dict[str, Any]:
    sharing = _as_dict(raw)
    filled = _default_sharing_state()
    if sharing is None:
        return filled
    for flag in ("repository", "dataset", "social", "research_package"):
        if flag in sharing:
            filled[flag] = sharing[flag]
    if "consent_timestamps" in sharing:
        filled["consent_timestamps"] = sharing["consent_timestamps"]
    if "private" in sharing:
        filled["private"] = sharing["private"]
    flags_are_bool = all(
        isinstance(filled[flag], bool) for flag in ("repository", "dataset", "social", "research_package")
    )
    if flags_are_bool:
        filled["private"] = not (
            filled["repository"] or filled["dataset"] or filled["social"] or filled["research_package"]
        )
    return filled


def _fill_provenance(raw: Any) -> dict[str, Any]:
    provenance = _as_dict(raw)
    filled = _default_provenance()
    if provenance is None:
        return filled
    for key in ("qiskit_version", "qiskit_aer_version", "adapter_used"):
        if key in provenance:
            filled[key] = provenance[key]
    if "hardware_confirmed" in provenance:
        filled["hardware_confirmed"] = provenance["hardware_confirmed"]
    filled["schema_version"] = EXPERIMENT_SCHEMA_VERSION
    return filled


def _parent_backend_id(data: dict[str, Any]) -> str:
    config = _as_dict(data.get("execution_config"))
    if config is not None:
        backend_id = config.get("backend_id")
        if isinstance(backend_id, str) and backend_id:
            return backend_id
    return "aer_simulator"


def _fill_run_snapshots(run: dict[str, Any], parent: dict[str, Any], consent_private: bool) -> dict[str, Any]:
    filled = dict(run)
    if "prompt_text" not in filled:
        prompt_text = parent.get("prompt_text")
        filled["prompt_text"] = prompt_text if isinstance(prompt_text, str) else ""
    if "backend_id" not in filled:
        metadata = _as_dict(filled.get("backend_metadata"))
        simulator = metadata.get("simulator") if metadata is not None else None
        if isinstance(simulator, str) and simulator:
            filled["backend_id"] = simulator
        else:
            filled["backend_id"] = _parent_backend_id(parent)
    if "consent_private" not in filled:
        filled["consent_private"] = consent_private
    if "hardware_confirmed" not in filled:
        filled["hardware_confirmed"] = False
    return filled


def _synthesize_code_history(data: dict[str, Any]) -> list[Any]:
    history = data.get("code_version_history")
    if isinstance(history, list) and history:
        return history
    generated_code = data.get("generated_code")
    if not isinstance(generated_code, str):
        return history if isinstance(history, list) else []
    created_at = data.get("created_at")
    timestamp = created_at if isinstance(created_at, str) and created_at else "1970-01-01T00:00:00+00:00"
    return [{"version": 1, "code": generated_code, "author": "ai", "timestamp": timestamp}]


def migrate_to_1_1_0(data: dict[str, Any], *, legacy: bool) -> dict[str, Any]:
    """Return a deterministic 1.1.0 document without inventing experiment content."""
    migrated = deepcopy(data)
    if legacy:
        migrated = _strip_legacy_unknown_fields(migrated)

    migrated["schema_version"] = EXPERIMENT_SCHEMA_VERSION
    if "sharing_state" not in migrated:
        migrated["sharing_state"] = _default_sharing_state()
    elif isinstance(migrated.get("sharing_state"), dict):
        migrated["sharing_state"] = _fill_sharing_state(migrated.get("sharing_state"))

    if "provenance" not in migrated:
        migrated["provenance"] = _default_provenance()
    elif isinstance(migrated.get("provenance"), dict):
        migrated["provenance"] = _fill_provenance(migrated.get("provenance"))

    if "execution_config" not in migrated:
        migrated["execution_config"] = ExecutionConfig().dump_dict()
    if "execution_result" not in migrated:
        migrated["execution_result"] = ExecutionResult().dump_dict()
    if "execution_history" not in migrated:
        migrated["execution_history"] = []
    if "circuit_operations" not in migrated:
        migrated["circuit_operations"] = []

    sharing = _as_dict(migrated.get("sharing_state")) or _default_sharing_state()
    consent_private = bool(sharing.get("private", True))
    history = migrated.get("execution_history")
    if isinstance(history, list):
        filled_runs: list[Any] = []
        for item in history:
            run = _as_dict(item)
            if run is None:
                filled_runs.append(item)
                continue
            filled_runs.append(_fill_run_snapshots(run, migrated, consent_private))
        migrated["execution_history"] = filled_runs

    migrated["code_version_history"] = _synthesize_code_history(migrated)
    return migrated


def _canonical_record_dict(record: ExperimentRecord) -> dict[str, Any]:
    loaded = json.loads(record.dump_json())
    if not isinstance(loaded, dict):
        raise ExperimentRecordLoadError("This experiment file could not be normalized.")
    return loaded


def load_experiment_payload(data: Any) -> tuple[ExperimentRecord, bool]:
    """Validate and migrate a stored JSON object to ExperimentRecord 1.1.0.

    Returns the record and whether the on-disk document should be rewritten.
    """
    if not isinstance(data, dict):
        raise ExperimentRecordLoadError("This experiment file is not a JSON object.")

    version = detect_schema_version(data)
    if version is None or version in LEGACY_SCHEMA_VERSIONS:
        migrated = migrate_to_1_1_0(data, legacy=True)
    elif version == EXPERIMENT_SCHEMA_VERSION:
        migrated = migrate_to_1_1_0(data, legacy=False)
    else:
        raise UnsupportedExperimentSchemaError(
            f"This experiment uses schema version '{version}', which this QuantumUI release cannot read."
        )

    try:
        record = ExperimentRecord.load_dict(migrated)
    except ValidationError as exc:
        raise ExperimentRecordLoadError("This experiment file is incomplete or damaged.") from exc

    should_rewrite = _canonical_record_dict(record) != data
    return record, should_rewrite


def migrate_experiment_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return the canonical 1.1.0 dict for a supported stored document."""
    record, _changed = load_experiment_payload(data)
    return _canonical_record_dict(record)
