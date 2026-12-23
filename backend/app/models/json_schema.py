"""Canonical JSON Schema export for ExperimentRecord 1.1.0."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.models.schemas import EXPERIMENT_SCHEMA_VERSION, ExperimentRecord

SCHEMA_ARTIFACT_NAME = "experiment_record.v1.1.0.schema.json"
SCHEMA_ARTIFACT_PATH = Path(__file__).resolve().parent / SCHEMA_ARTIFACT_NAME


def experiment_record_json_schema() -> dict[str, Any]:
    """Return the JSON Schema generated from the current ExperimentRecord model."""
    schema = ExperimentRecord.model_json_schema()
    schema["$id"] = "https://quantumui.org/schemas/experiment-record-1.1.0.json"
    schema["title"] = "ExperimentRecord"
    schema["description"] = (
        f"QuantumUI private experiment record schema {EXPERIMENT_SCHEMA_VERSION}. "
        "Privacy is derived from per-channel consent flags and defaults to private."
    )
    return schema


def canonical_schema_json(schema: dict[str, Any] | None = None) -> str:
    """Serialize a schema document with stable key ordering for drift checks."""
    payload = experiment_record_json_schema() if schema is None else schema
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def write_schema_artifact(path: Path | None = None) -> Path:
    """Write the committed JSON Schema artifact."""
    target = SCHEMA_ARTIFACT_PATH if path is None else path
    target.write_text(canonical_schema_json(), encoding="utf-8")
    return target
