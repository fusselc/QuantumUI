"""Versioned JSON-only contract for sandboxed circuit views and execution results.

This module defines pure-data, JSON-compatible types and strict validators for the
boundary between the QuantumUI parent process and any sandboxed execution backend
(local subprocess now, isolated container worker in later Option C PRs).

Design invariants:
- No live Qiskit objects, QPY payloads, or reconstructable NoiseModel data are
  permitted in contract payloads.
- All validators reject unexpected/extra fields, missing required fields, `bool`
  disguised as `int` or `float`, non-finite floats (`NaN`, `Infinity`, `-Infinity`),
  negative counts/depths/durations, and payloads exceeding 10 MiB.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from app.services.sandbox_policy import (
    MAX_CIRCUIT_OPERATIONS,
    MAX_SIMULATOR_QUBITS,
    MAX_WORKER_STDOUT_BYTES,
)

SANDBOX_CONTRACT_VERSION = "1.0.0"
MAX_SANDBOX_PAYLOAD_BYTES = MAX_WORKER_STDOUT_BYTES

MAX_DESCRIPTION_CHARS = 250_000
MAX_ERROR_TYPE_CHARS = 128
MAX_ERROR_MESSAGE_CHARS = 1_000
MAX_SIMULATOR_NAME_CHARS = 64
MAX_VERSION_STRING_CHARS = 64
MAX_OPERATION_NAME_CHARS = 64
MAX_OPERATION_LABEL_CHARS = 64
MAX_OPERATION_PARAM_CHARS = 128
MAX_OPERATION_SUMMARY_CHARS = 512
MAX_OPERATION_BITS = 64
MAX_OPERATION_PARAMS = 64
MAX_NOISE_LIST_ITEMS = 256
MAX_NOISE_ITEM_CHARS = 64
MAX_NOISE_SUMMARY_CHARS = 512
MAX_COUNT_KEYS_WITHOUT_CLBITS = 100_000

_CIRCUIT_OPERATION_KEYS = frozenset({"name", "label", "qubits", "clbits", "parameters", "summary"})
_CIRCUIT_VIEW_KEYS = frozenset({"schema_version", "num_qubits", "num_clbits", "description", "operations", "measured"})
_NOISE_METADATA_KEYS = frozenset({"enabled", "noise_instructions", "noise_qubits", "basis_gates", "summary"})
_RUNTIME_VERSION_KEYS = frozenset({"simulator", "qiskit_version", "qiskit_aer_version"})
_ERROR_INFO_KEYS = frozenset({"error_type", "message"})
_EXECUTION_CONTRACT_KEYS = frozenset(
    {
        "schema_version",
        "ok",
        "circuit_view",
        "measured",
        "counts",
        "circuit_depth",
        "transpiled_depth",
        "elapsed_ms",
        "noise_metadata",
        "runtime",
        "error",
    }
)


class SandboxContractError(ValueError):
    """Raised when a sandbox contract payload fails strict validation."""


@dataclass(frozen=True)
class SandboxCircuitOperation:
    """JSON-compatible structured description of a single circuit instruction."""

    name: str
    label: str
    qubits: tuple[int, ...]
    clbits: tuple[int, ...]
    parameters: tuple[str, ...]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "qubits": list(self.qubits),
            "clbits": list(self.clbits),
            "parameters": list(self.parameters),
            "summary": self.summary,
        }


@dataclass(frozen=True)
class SandboxCircuitView:
    """JSON-compatible circuit dimensions, accessible text, and operation list."""

    num_qubits: int
    num_clbits: int
    description: str
    operations: tuple[SandboxCircuitOperation, ...]
    measured: bool
    schema_version: str = SANDBOX_CONTRACT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "num_qubits": self.num_qubits,
            "num_clbits": self.num_clbits,
            "description": self.description,
            "operations": [op.to_dict() for op in self.operations],
            "measured": self.measured,
        }


@dataclass(frozen=True)
class SandboxNoiseMetadata:
    """Non-reconstructable summary metadata describing whether noise was active."""

    enabled: bool
    noise_instructions: tuple[str, ...]
    noise_qubits: tuple[int, ...]
    basis_gates: tuple[str, ...]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "noise_instructions": list(self.noise_instructions),
            "noise_qubits": list(self.noise_qubits),
            "basis_gates": list(self.basis_gates),
            "summary": self.summary,
        }


@dataclass(frozen=True)
class SandboxRuntimeVersions:
    """Simulator identifier and runtime library versions emitted with a result."""

    simulator: str
    qiskit_version: str
    qiskit_aer_version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "simulator": self.simulator,
            "qiskit_version": self.qiskit_version,
            "qiskit_aer_version": self.qiskit_aer_version,
        }


@dataclass(frozen=True)
class SandboxErrorInfo:
    """Bounded plain-English error payload returned on failed sandbox runs."""

    error_type: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_type": self.error_type,
            "message": self.message,
        }


@dataclass(frozen=True)
class SandboxExecutionContract:
    """Versioned, JSON-only contract for a sandboxed circuit execution outcome."""

    schema_version: str
    ok: bool
    circuit_view: SandboxCircuitView | None
    measured: bool
    counts: dict[str, int]
    circuit_depth: int | None
    transpiled_depth: int | None
    elapsed_ms: float | None
    noise_metadata: SandboxNoiseMetadata | None
    runtime: SandboxRuntimeVersions
    error: SandboxErrorInfo | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ok": self.ok,
            "circuit_view": self.circuit_view.to_dict() if self.circuit_view is not None else None,
            "measured": self.measured,
            "counts": dict(self.counts),
            "circuit_depth": self.circuit_depth,
            "transpiled_depth": self.transpiled_depth,
            "elapsed_ms": self.elapsed_ms,
            "noise_metadata": self.noise_metadata.to_dict() if self.noise_metadata is not None else None,
            "runtime": self.runtime.to_dict(),
            "error": self.error.to_dict() if self.error is not None else None,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), allow_nan=False)


def _require_exact_keys(data: Any, *, expected: frozenset[str], context: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise SandboxContractError(f"{context}: expected a JSON object.")
    actual = frozenset(data.keys())
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing:
        raise SandboxContractError(f"{context}: missing required field(s): {', '.join(missing)}.")
    if extra:
        raise SandboxContractError(f"{context}: unexpected field(s): {', '.join(extra)}.")
    return data


def _require_str(
    value: Any,
    *,
    field_name: str,
    max_length: int,
    allow_empty: bool = False,
) -> str:
    if not isinstance(value, str):
        raise SandboxContractError(f"Field '{field_name}' must be a string.")
    if not allow_empty and not value:
        raise SandboxContractError(f"Field '{field_name}' must not be empty.")
    if len(value) > max_length:
        raise SandboxContractError(f"Field '{field_name}' exceeds maximum length of {max_length} characters.")
    return value


def _require_bool(value: Any, *, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise SandboxContractError(f"Field '{field_name}' must be a boolean.")
    return value


def _require_int(
    value: Any,
    *,
    field_name: str,
    minimum: int = 0,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SandboxContractError(f"Field '{field_name}' must be an integer (booleans are not allowed).")
    if value < minimum:
        raise SandboxContractError(f"Field '{field_name}' must be >= {minimum}.")
    if maximum is not None and value > maximum:
        raise SandboxContractError(f"Field '{field_name}' must be <= {maximum}.")
    return value


def _require_non_negative_finite_number(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise SandboxContractError(f"Field '{field_name}' must be a finite non-negative number.")
    as_float = float(value)
    if not math.isfinite(as_float) or as_float < 0.0:
        raise SandboxContractError(f"Field '{field_name}' must be a finite non-negative number.")
    return as_float


def _require_int_list(
    value: Any,
    *,
    field_name: str,
    max_items: int,
    minimum: int = 0,
    maximum: int | None = None,
) -> tuple[int, ...]:
    if not isinstance(value, list):
        raise SandboxContractError(f"Field '{field_name}' must be a list of integers.")
    if len(value) > max_items:
        raise SandboxContractError(f"Field '{field_name}' exceeds maximum length of {max_items} items.")
    return tuple(
        _require_int(item, field_name=f"{field_name}[{idx}]", minimum=minimum, maximum=maximum)
        for idx, item in enumerate(value)
    )


def _require_str_list(
    value: Any,
    *,
    field_name: str,
    max_items: int,
    max_item_length: int,
    allow_empty_item: bool = False,
) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise SandboxContractError(f"Field '{field_name}' must be a list of strings.")
    if len(value) > max_items:
        raise SandboxContractError(f"Field '{field_name}' exceeds maximum length of {max_items} items.")
    return tuple(
        _require_str(
            item,
            field_name=f"{field_name}[{idx}]",
            max_length=max_item_length,
            allow_empty=allow_empty_item,
        )
        for idx, item in enumerate(value)
    )


def validate_payload_size(raw: bytes | str, max_bytes: int = MAX_SANDBOX_PAYLOAD_BYTES) -> int:
    """Validate serialized payload byte length before parsing JSON."""
    if isinstance(raw, bytes):
        size = len(raw)
    elif isinstance(raw, str):
        size = len(raw.encode("utf-8"))
    else:
        raise SandboxContractError("Sandbox contract payload must be bytes or str.")
    if size > max_bytes:
        raise SandboxContractError(f"Sandbox contract payload size ({size} bytes) exceeds limit of {max_bytes} bytes.")
    return size


def validate_counts(
    counts: Any,
    *,
    shots: int | None = None,
    num_clbits: int | None = None,
) -> dict[str, int]:
    """Validate measurement outcome counts for types, bitstrings, key bounds, and shot sum."""
    if not isinstance(counts, dict):
        raise SandboxContractError("Field 'counts' must be a JSON object.")

    if shots is not None:
        _require_int(shots, field_name="shots", minimum=1)
    if num_clbits is not None:
        _require_int(num_clbits, field_name="num_clbits", minimum=0)

    max_distinct_keys = MAX_COUNT_KEYS_WITHOUT_CLBITS
    if num_clbits is not None and shots is not None:
        max_distinct_keys = min(shots, 2**num_clbits)
    elif num_clbits is not None:
        max_distinct_keys = 2**num_clbits
    elif shots is not None:
        max_distinct_keys = shots

    if len(counts) > max_distinct_keys:
        raise SandboxContractError(
            f"Field 'counts' has {len(counts)} distinct outcome(s), exceeding limit of {max_distinct_keys}."
        )

    validated: dict[str, int] = {}
    total = 0
    for key, value in counts.items():
        if not isinstance(key, str):
            raise SandboxContractError(f"Measurement outcome key must be a string, got {type(key).__name__}.")
        count = _require_int(value, field_name=f"counts[{key!r}]", minimum=0)
        stripped = key.replace(" ", "")
        if not stripped or any(char not in "01" for char in stripped):
            raise SandboxContractError(f"Invalid measurement bitstring {key!r}: expected only '0', '1', and spaces.")
        if num_clbits is not None and len(stripped) != num_clbits:
            raise SandboxContractError(
                f"Invalid measurement bitstring {key!r}: expected {num_clbits} bit(s), got {len(stripped)}."
            )
        validated[key] = count
        total += count

    if shots is not None and total != shots:
        raise SandboxContractError(f"Measurement counts sum to {total}, expected {shots} shots.")
    return validated


def validate_circuit_operation(data: Any) -> SandboxCircuitOperation:
    """Strictly validate a single structured circuit operation."""
    obj = _require_exact_keys(data, expected=_CIRCUIT_OPERATION_KEYS, context="circuit_view.operations[]")
    return SandboxCircuitOperation(
        name=_require_str(obj["name"], field_name="operation.name", max_length=MAX_OPERATION_NAME_CHARS),
        label=_require_str(obj["label"], field_name="operation.label", max_length=MAX_OPERATION_LABEL_CHARS),
        qubits=_require_int_list(obj["qubits"], field_name="operation.qubits", max_items=MAX_OPERATION_BITS, minimum=0),
        clbits=_require_int_list(obj["clbits"], field_name="operation.clbits", max_items=MAX_OPERATION_BITS, minimum=0),
        parameters=_require_str_list(
            obj["parameters"],
            field_name="operation.parameters",
            max_items=MAX_OPERATION_PARAMS,
            max_item_length=MAX_OPERATION_PARAM_CHARS,
            allow_empty_item=True,
        ),
        summary=_require_str(
            obj["summary"],
            field_name="operation.summary",
            max_length=MAX_OPERATION_SUMMARY_CHARS,
        ),
    )


def validate_circuit_view(
    data: Any,
    *,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
    max_operations: int = MAX_CIRCUIT_OPERATIONS,
) -> SandboxCircuitView:
    """Strictly validate a JSON-compatible circuit view payload."""
    obj = _require_exact_keys(data, expected=_CIRCUIT_VIEW_KEYS, context="circuit_view")
    schema_version = _require_str(
        obj["schema_version"],
        field_name="circuit_view.schema_version",
        max_length=MAX_VERSION_STRING_CHARS,
    )
    if schema_version != SANDBOX_CONTRACT_VERSION:
        raise SandboxContractError(
            f"Unsupported circuit_view schema_version '{schema_version}'; expected '{SANDBOX_CONTRACT_VERSION}'."
        )
    num_qubits = _require_int(obj["num_qubits"], field_name="circuit_view.num_qubits", minimum=1, maximum=max_qubits)
    num_clbits = _require_int(obj["num_clbits"], field_name="circuit_view.num_clbits", minimum=0)
    description = _require_str(
        obj["description"],
        field_name="circuit_view.description",
        max_length=MAX_DESCRIPTION_CHARS,
    )
    raw_ops = obj["operations"]
    if not isinstance(raw_ops, list):
        raise SandboxContractError("Field 'circuit_view.operations' must be a list.")
    if len(raw_ops) > max_operations:
        raise SandboxContractError(
            f"Field 'circuit_view.operations' has {len(raw_ops)} item(s), exceeding limit of {max_operations}."
        )
    operations = tuple(validate_circuit_operation(item) for item in raw_ops)
    for idx, op in enumerate(operations):
        if any(q >= num_qubits for q in op.qubits):
            raise SandboxContractError(
                f"Operation {idx} ('{op.name}') references qubit index out of bounds for {num_qubits} qubit(s)."
            )
        if any(c >= num_clbits for c in op.clbits):
            raise SandboxContractError(
                f"Operation {idx} ('{op.name}') references classical bit index out of bounds for {num_clbits} bit(s)."
            )
    measured = _require_bool(obj["measured"], field_name="circuit_view.measured")
    return SandboxCircuitView(
        schema_version=schema_version,
        num_qubits=num_qubits,
        num_clbits=num_clbits,
        description=description,
        operations=operations,
        measured=measured,
    )


def validate_noise_metadata(data: Any) -> SandboxNoiseMetadata:
    """Strictly validate non-reconstructable noise metadata."""
    obj = _require_exact_keys(data, expected=_NOISE_METADATA_KEYS, context="noise_metadata")
    return SandboxNoiseMetadata(
        enabled=_require_bool(obj["enabled"], field_name="noise_metadata.enabled"),
        noise_instructions=_require_str_list(
            obj["noise_instructions"],
            field_name="noise_metadata.noise_instructions",
            max_items=MAX_NOISE_LIST_ITEMS,
            max_item_length=MAX_NOISE_ITEM_CHARS,
        ),
        noise_qubits=_require_int_list(
            obj["noise_qubits"],
            field_name="noise_metadata.noise_qubits",
            max_items=MAX_NOISE_LIST_ITEMS,
            minimum=0,
        ),
        basis_gates=_require_str_list(
            obj["basis_gates"],
            field_name="noise_metadata.basis_gates",
            max_items=MAX_NOISE_LIST_ITEMS,
            max_item_length=MAX_NOISE_ITEM_CHARS,
        ),
        summary=_require_str(
            obj["summary"],
            field_name="noise_metadata.summary",
            max_length=MAX_NOISE_SUMMARY_CHARS,
        ),
    )


def validate_runtime_versions(data: Any) -> SandboxRuntimeVersions:
    """Strictly validate simulator identifier and runtime package versions."""
    obj = _require_exact_keys(data, expected=_RUNTIME_VERSION_KEYS, context="runtime")
    return SandboxRuntimeVersions(
        simulator=_require_str(obj["simulator"], field_name="runtime.simulator", max_length=MAX_SIMULATOR_NAME_CHARS),
        qiskit_version=_require_str(
            obj["qiskit_version"],
            field_name="runtime.qiskit_version",
            max_length=MAX_VERSION_STRING_CHARS,
        ),
        qiskit_aer_version=_require_str(
            obj["qiskit_aer_version"],
            field_name="runtime.qiskit_aer_version",
            max_length=MAX_VERSION_STRING_CHARS,
        ),
    )


def validate_error_info(data: Any) -> SandboxErrorInfo:
    """Strictly validate bounded plain-English error info."""
    obj = _require_exact_keys(data, expected=_ERROR_INFO_KEYS, context="error")
    return SandboxErrorInfo(
        error_type=_require_str(obj["error_type"], field_name="error.error_type", max_length=MAX_ERROR_TYPE_CHARS),
        message=_require_str(obj["message"], field_name="error.message", max_length=MAX_ERROR_MESSAGE_CHARS),
    )


def validate_execution_contract(
    data: Any,
    *,
    shots: int | None = None,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
    max_operations: int = MAX_CIRCUIT_OPERATIONS,
) -> SandboxExecutionContract:
    """Strictly validate a versioned JSON-only sandbox execution contract."""
    obj = _require_exact_keys(data, expected=_EXECUTION_CONTRACT_KEYS, context="execution_contract")
    schema_version = _require_str(
        obj["schema_version"],
        field_name="schema_version",
        max_length=MAX_VERSION_STRING_CHARS,
    )
    if schema_version != SANDBOX_CONTRACT_VERSION:
        raise SandboxContractError(
            f"Unsupported contract schema_version '{schema_version}'; expected '{SANDBOX_CONTRACT_VERSION}'."
        )

    ok = _require_bool(obj["ok"], field_name="ok")
    measured = _require_bool(obj["measured"], field_name="measured")
    runtime = validate_runtime_versions(obj["runtime"])

    circuit_view = (
        validate_circuit_view(obj["circuit_view"], max_qubits=max_qubits, max_operations=max_operations)
        if obj["circuit_view"] is not None
        else None
    )
    noise_metadata = validate_noise_metadata(obj["noise_metadata"]) if obj["noise_metadata"] is not None else None
    error = validate_error_info(obj["error"]) if obj["error"] is not None else None

    if ok:
        if error is not None:
            raise SandboxContractError("Successful execution contract must not include an error object.")
        if circuit_view is None:
            raise SandboxContractError("Successful execution contract must include 'circuit_view'.")
        if circuit_view.measured != measured:
            raise SandboxContractError("Field 'measured' must match 'circuit_view.measured'.")
        if noise_metadata is None:
            raise SandboxContractError("Successful execution contract must include 'noise_metadata'.")
        circuit_depth = _require_int(obj["circuit_depth"], field_name="circuit_depth", minimum=0)
        transpiled_depth = _require_int(obj["transpiled_depth"], field_name="transpiled_depth", minimum=0)
        elapsed_ms = _require_non_negative_finite_number(obj["elapsed_ms"], field_name="elapsed_ms")
        if measured:
            if circuit_view.num_clbits == 0:
                raise SandboxContractError("Measured circuit must have at least one classical bit.")
            counts = validate_counts(obj["counts"], shots=shots, num_clbits=circuit_view.num_clbits)
        else:
            raw_counts = obj["counts"]
            if not isinstance(raw_counts, dict) or raw_counts:
                raise SandboxContractError("Unmeasured execution contract must have empty 'counts'.")
            counts = {}
        return SandboxExecutionContract(
            schema_version=schema_version,
            ok=True,
            circuit_view=circuit_view,
            measured=measured,
            counts=counts,
            circuit_depth=circuit_depth,
            transpiled_depth=transpiled_depth,
            elapsed_ms=elapsed_ms,
            noise_metadata=noise_metadata,
            runtime=runtime,
            error=None,
        )

    if error is None:
        raise SandboxContractError("Failed execution contract must include an 'error' object.")
    raw_counts = obj["counts"]
    if not isinstance(raw_counts, dict) or raw_counts:
        raise SandboxContractError("Failed execution contract must have empty 'counts'.")
    failed_circuit_depth = (
        _require_int(obj["circuit_depth"], field_name="circuit_depth", minimum=0)
        if obj["circuit_depth"] is not None
        else None
    )
    failed_transpiled_depth = (
        _require_int(obj["transpiled_depth"], field_name="transpiled_depth", minimum=0)
        if obj["transpiled_depth"] is not None
        else None
    )
    failed_elapsed_ms = (
        _require_non_negative_finite_number(obj["elapsed_ms"], field_name="elapsed_ms")
        if obj["elapsed_ms"] is not None
        else None
    )
    return SandboxExecutionContract(
        schema_version=schema_version,
        ok=False,
        circuit_view=circuit_view,
        measured=measured,
        counts={},
        circuit_depth=failed_circuit_depth,
        transpiled_depth=failed_transpiled_depth,
        elapsed_ms=failed_elapsed_ms,
        noise_metadata=noise_metadata,
        runtime=runtime,
        error=error,
    )


def _reject_non_finite_constant(token: str) -> Any:
    raise SandboxContractError(f"Non-finite numeric constant '{token}' is not allowed in sandbox contract JSON.")


def parse_execution_contract_json(
    raw: str | bytes,
    *,
    shots: int | None = None,
    max_bytes: int = MAX_SANDBOX_PAYLOAD_BYTES,
    max_qubits: int = MAX_SIMULATOR_QUBITS,
    max_operations: int = MAX_CIRCUIT_OPERATIONS,
) -> SandboxExecutionContract:
    """Enforce payload byte limit, reject non-finite JSON constants, and strictly validate."""
    validate_payload_size(raw, max_bytes=max_bytes)
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    except UnicodeDecodeError as exc:
        raise SandboxContractError(f"Sandbox contract payload is not valid UTF-8: {exc}") from exc
    try:
        parsed = json.loads(text, parse_constant=_reject_non_finite_constant)
    except json.JSONDecodeError as exc:
        raise SandboxContractError(f"Sandbox contract payload is not valid JSON: {exc}") from exc
    return validate_execution_contract(
        parsed,
        shots=shots,
        max_qubits=max_qubits,
        max_operations=max_operations,
    )
