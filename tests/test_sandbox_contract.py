import copy
import json
import math
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from app.api import router as api_router
from app.main import app
from app.services import execution
from app.services.sandbox_contract import (
    MAX_DESCRIPTION_CHARS,
    MAX_ERROR_MESSAGE_CHARS,
    MAX_NOISE_LIST_ITEMS,
    MAX_SANDBOX_PAYLOAD_BYTES,
    SANDBOX_CONTRACT_VERSION,
    SandboxContractError,
    parse_execution_contract_json,
    validate_circuit_view,
    validate_counts,
    validate_execution_contract,
    validate_payload_size,
)
from app.services.store import ExperimentStore
from fastapi.testclient import TestClient


def _ideal_contract() -> dict[str, Any]:
    return {
        "schema_version": SANDBOX_CONTRACT_VERSION,
        "ok": True,
        "circuit_view": {
            "schema_version": SANDBOX_CONTRACT_VERSION,
            "num_qubits": 2,
            "num_clbits": 2,
            "description": (
                "Circuit with 2 qubit(s) and 2 classical bit(s). Hadamard on qubit 0. "
                "CNOT with control qubit 0 and target qubit 1. Measure qubit 0 into classical bit 0. "
                "Measure qubit 1 into classical bit 1."
            ),
            "operations": [
                {
                    "name": "h",
                    "label": "Hadamard",
                    "qubits": [0],
                    "clbits": [],
                    "parameters": [],
                    "summary": "Hadamard on qubit 0.",
                },
                {
                    "name": "cx",
                    "label": "CNOT",
                    "qubits": [0, 1],
                    "clbits": [],
                    "parameters": [],
                    "summary": "CNOT with control qubit 0 and target qubit 1.",
                },
                {
                    "name": "measure",
                    "label": "Measure",
                    "qubits": [0],
                    "clbits": [0],
                    "parameters": [],
                    "summary": "Measure qubit 0 into classical bit 0.",
                },
                {
                    "name": "measure",
                    "label": "Measure",
                    "qubits": [1],
                    "clbits": [1],
                    "parameters": [],
                    "summary": "Measure qubit 1 into classical bit 1.",
                },
            ],
            "measured": True,
        },
        "measured": True,
        "counts": {"00": 512, "11": 512},
        "circuit_depth": 3,
        "transpiled_depth": 3,
        "elapsed_ms": 2.45,
        "noise_metadata": {
            "enabled": False,
            "noise_instructions": [],
            "noise_qubits": [],
            "basis_gates": [],
            "summary": "Ideal noiseless local Aer simulation.",
        },
        "runtime": {
            "simulator": "aer_simulator",
            "qiskit_version": "2.0.0",
            "qiskit_aer_version": "0.17.0",
        },
        "error": None,
    }


def _noisy_contract() -> dict[str, Any]:
    payload = _ideal_contract()
    payload["counts"] = {"00": 480, "01": 20, "10": 24, "11": 500}
    payload["noise_metadata"] = {
        "enabled": True,
        "noise_instructions": ["cx", "h", "measure"],
        "noise_qubits": [0, 1],
        "basis_gates": ["cx", "h", "id"],
        "summary": "Local Aer NoiseModel active on gates (cx, h) and measurement readout.",
    }
    return payload


def _unmeasured_contract() -> dict[str, Any]:
    payload = _ideal_contract()
    payload["circuit_view"]["num_clbits"] = 0
    payload["circuit_view"]["measured"] = False
    payload["circuit_view"]["operations"] = payload["circuit_view"]["operations"][:2]
    payload["circuit_view"]["description"] = (
        "Circuit with 2 qubit(s) and 0 classical bit(s). Hadamard on qubit 0. "
        "CNOT with control qubit 0 and target qubit 1."
    )
    payload["measured"] = False
    payload["counts"] = {}
    payload["circuit_depth"] = 2
    payload["transpiled_depth"] = 2
    payload["elapsed_ms"] = 0.0
    return payload


def _multi_register_contract() -> dict[str, Any]:
    payload = _ideal_contract()
    payload["counts"] = {"0 0": 512, "1 1": 512}
    return payload


def _failed_contract() -> dict[str, Any]:
    return {
        "schema_version": SANDBOX_CONTRACT_VERSION,
        "ok": False,
        "circuit_view": None,
        "measured": False,
        "counts": {},
        "circuit_depth": None,
        "transpiled_depth": None,
        "elapsed_ms": None,
        "noise_metadata": None,
        "runtime": {
            "simulator": "aer_simulator",
            "qiskit_version": "2.0.0",
            "qiskit_aer_version": "0.17.0",
        },
        "error": {
            "error_type": "TimeoutError",
            "message": "Circuit construction timed out safely.",
        },
    }


def test_valid_ideal_contract_round_trips_json() -> None:
    contract = validate_execution_contract(_ideal_contract(), shots=1024)
    serialized = contract.to_json()
    reparsed = parse_execution_contract_json(serialized, shots=1024)
    assert reparsed == contract
    assert reparsed.schema_version == SANDBOX_CONTRACT_VERSION
    assert reparsed.counts == {"00": 512, "11": 512}
    assert "qpy_b64" not in serialized
    assert "noise_model" not in serialized


def test_valid_noisy_contract() -> None:
    contract = validate_execution_contract(_noisy_contract(), shots=1024)
    assert contract.ok is True
    assert contract.noise_metadata is not None
    assert contract.noise_metadata.enabled is True
    assert contract.noise_metadata.noise_instructions == ("cx", "h", "measure")


def test_valid_unmeasured_contract() -> None:
    contract = validate_execution_contract(_unmeasured_contract(), shots=1024)
    assert contract.ok is True
    assert contract.measured is False
    assert contract.counts == {}
    assert contract.elapsed_ms == 0.0


def test_valid_multi_register_contract_allows_spaces() -> None:
    contract = validate_execution_contract(_multi_register_contract(), shots=1024)
    assert contract.counts == {"0 0": 512, "1 1": 512}


def test_valid_failed_contract() -> None:
    contract = parse_execution_contract_json(json.dumps(_failed_contract()))
    assert contract.ok is False
    assert contract.error is not None
    assert contract.error.error_type == "TimeoutError"


def test_rejects_oversized_payload() -> None:
    oversized = b" " * (MAX_SANDBOX_PAYLOAD_BYTES + 1)
    with pytest.raises(SandboxContractError, match="exceeds limit"):
        validate_payload_size(oversized)
    with pytest.raises(SandboxContractError, match="exceeds limit"):
        parse_execution_contract_json(oversized)


def test_rejects_non_utf8_and_invalid_json() -> None:
    with pytest.raises(SandboxContractError, match="UTF-8"):
        parse_execution_contract_json(b"\xff\xfe")
    with pytest.raises(SandboxContractError, match="not valid JSON"):
        parse_execution_contract_json("{bad json")


@pytest.mark.parametrize("bad_value", [True, False])
def test_rejects_bool_as_int_or_float(bad_value: bool) -> None:
    for field in ("circuit_depth", "transpiled_depth", "elapsed_ms"):
        payload = _ideal_contract()
        payload[field] = bad_value
        with pytest.raises(SandboxContractError):
            validate_execution_contract(payload, shots=1024)

    payload = _ideal_contract()
    payload["counts"] = {"00": bad_value, "11": 1024}
    with pytest.raises(SandboxContractError):
        validate_execution_contract(payload, shots=1024)

    payload = _ideal_contract()
    payload["circuit_view"]["num_qubits"] = bad_value
    with pytest.raises(SandboxContractError):
        validate_execution_contract(payload, shots=1024)


@pytest.mark.parametrize(
    "bad_counts",
    [
        {"02": 1024},
        {"0": 1024},
        {"000": 1024},
        {"   ": 1024},
        {"": 1024},
        {"00": -1, "11": 1025},
        {"00": 100, "11": 100},
        {0: 1024},
    ],
)
def test_rejects_invalid_bitstrings_and_shot_mismatches(bad_counts: dict[Any, Any]) -> None:
    with pytest.raises(SandboxContractError):
        validate_counts(bad_counts, shots=1024, num_clbits=2)


def test_rejects_distinct_count_keys_above_bound() -> None:
    # For num_clbits=1, at most 2 distinct outcomes exist.
    with pytest.raises(SandboxContractError, match="distinct outcome"):
        validate_counts({"0": 1, "1": 1, "00": 0}, shots=2, num_clbits=1)


@pytest.mark.parametrize("bad_elapsed", [-0.01, -10, math.nan, math.inf, -math.inf, "1.2"])
def test_rejects_non_finite_or_negative_elapsed_ms(bad_elapsed: Any) -> None:
    payload = _ideal_contract()
    payload["elapsed_ms"] = bad_elapsed
    with pytest.raises(SandboxContractError, match="elapsed_ms"):
        validate_execution_contract(payload, shots=1024)


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_parse_json_rejects_non_finite_constants(token: str) -> None:
    raw = json.dumps(_ideal_contract()).replace("2.45", token)
    with pytest.raises(SandboxContractError, match="Non-finite"):
        parse_execution_contract_json(raw, shots=1024)


def test_rejects_missing_and_extra_fields() -> None:
    missing = _ideal_contract()
    del missing["runtime"]
    with pytest.raises(SandboxContractError, match="missing required field"):
        validate_execution_contract(missing, shots=1024)

    for forbidden_extra in ("qpy_b64", "noise_model", "unexpected"):
        extra = _ideal_contract()
        extra[forbidden_extra] = "forbidden"
        with pytest.raises(SandboxContractError, match="unexpected field"):
            validate_execution_contract(extra, shots=1024)

    extra_nested = copy.deepcopy(_ideal_contract())
    extra_nested["circuit_view"]["extra_field"] = 123
    with pytest.raises(SandboxContractError, match="unexpected field"):
        validate_execution_contract(extra_nested, shots=1024)


def test_rejects_unsupported_schema_version_and_wrong_types() -> None:
    bad_ver = _ideal_contract()
    bad_ver["schema_version"] = "2.0.0"
    with pytest.raises(SandboxContractError, match="schema_version"):
        validate_execution_contract(bad_ver, shots=1024)

    with pytest.raises(SandboxContractError, match="JSON object"):
        validate_execution_contract(["not", "a", "dict"])

    bad_ops = _ideal_contract()
    bad_ops["circuit_view"]["operations"] = "not-a-list"
    with pytest.raises(SandboxContractError, match="operations"):
        validate_execution_contract(bad_ops, shots=1024)


def test_rejects_oversized_collections_and_error_message() -> None:
    big_noise = _ideal_contract()
    big_noise["noise_metadata"]["noise_instructions"] = ["h"] * (MAX_NOISE_LIST_ITEMS + 1)
    with pytest.raises(SandboxContractError, match="exceeds maximum length"):
        validate_execution_contract(big_noise, shots=1024)

    big_desc = _ideal_contract()["circuit_view"]
    big_desc["description"] = "x" * (MAX_DESCRIPTION_CHARS + 1)
    with pytest.raises(SandboxContractError, match="exceeds maximum length"):
        validate_circuit_view(big_desc)

    big_err = _failed_contract()
    big_err["error"]["message"] = "e" * (MAX_ERROR_MESSAGE_CHARS + 1)
    with pytest.raises(SandboxContractError, match="exceeds maximum length"):
        validate_execution_contract(big_err)


def test_rejects_out_of_bounds_operation_indices_and_inconsistent_state() -> None:
    oob = _ideal_contract()["circuit_view"]
    oob["operations"][0]["qubits"] = [5]
    with pytest.raises(SandboxContractError, match="out of bounds"):
        validate_circuit_view(oob)

    ok_with_error = _ideal_contract()
    ok_with_error["error"] = {"error_type": "Boom", "message": "Should not be present."}
    with pytest.raises(SandboxContractError, match="must not include an error"):
        validate_execution_contract(ok_with_error, shots=1024)

    unmeasured_with_counts = _unmeasured_contract()
    unmeasured_with_counts["counts"] = {"": 1}
    with pytest.raises(SandboxContractError, match="empty 'counts'"):
        validate_execution_contract(unmeasured_with_counts, shots=1024)

    measured_mismatch = _ideal_contract()
    measured_mismatch["measured"] = False
    with pytest.raises(SandboxContractError, match="must match"):
        validate_execution_contract(measured_mismatch, shots=1024)


def test_api_requests_invoke_sandbox_once_per_operation() -> None:
    """Regression test: prompt create, regenerate, and execute each spawn the sandbox once."""
    with tempfile.TemporaryDirectory() as tmpdir:
        original_store = api_router.store
        api_router.store = ExperimentStore(storage_dir=Path(tmpdir))
        client = TestClient(app)
        try:
            with (
                patch(
                    "app.services.execution.run_circuit_in_sandbox",
                    wraps=execution.run_circuit_in_sandbox,
                ) as mock_build,
                patch(
                    "app.services.execution.run_simulation_in_sandbox",
                    wraps=execution.run_simulation_in_sandbox,
                ) as mock_sim,
            ):
                # 1. Create from prompt: exactly 1 build sandbox call, 0 sim calls.
                create_resp = client.post("/v1/experiments", json={"prompt_text": "Create a Bell state"})
                assert create_resp.status_code == 201
                created = create_resp.json()
                assert mock_build.call_count == 1
                assert mock_sim.call_count == 0
                assert "Hadamard" in created["circuit_description"]
                assert len(created["circuit_operations"]) == 4
                exp_id = created["experiment_id"]

                # 2. Regenerate: exactly 1 additional build sandbox call.
                regen_resp = client.post(
                    f"/v1/experiments/{exp_id}/generate",
                    json={"prompt_text": "Create a Bell state"},
                )
                assert regen_resp.status_code == 200
                assert mock_build.call_count == 2
                assert mock_sim.call_count == 0

                # 3. Execute: exactly 1 sim sandbox call, 0 additional build calls.
                exec_resp = client.post(
                    f"/v1/experiments/{exp_id}/execute",
                    json={"execution_config": {"shots": 256, "seed_simulator": 42}},
                )
                assert exec_resp.status_code == 200
                executed = exec_resp.json()
                assert mock_build.call_count == 2
                assert mock_sim.call_count == 1
                assert executed["execution_result"]["status"] == "Complete"
                assert sum(executed["execution_result"]["raw_result"].values()) == 256
                assert "Hadamard" in executed["circuit_description"]
                assert len(executed["circuit_operations"]) == 4
                assert executed["execution_result"]["backend_metadata"]["circuit_depth"] >= 1
                assert executed["execution_result"]["backend_metadata"]["transpiled_depth"] >= 1

                # 4. Unmeasured execution: still exactly 1 sim sandbox call, 0 additional build calls.
                unmeasured_code = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1)\nqc.h(0)\n"
                unmeasured_resp = client.post(
                    f"/v1/experiments/{exp_id}/execute",
                    json={"code": unmeasured_code, "execution_config": {"shots": 128}},
                )
                assert unmeasured_resp.status_code == 200
                unmeasured_data = unmeasured_resp.json()
                assert mock_build.call_count == 2
                assert mock_sim.call_count == 2
                assert unmeasured_data["execution_result"]["status"] == "Failed"
                assert "measurement" in unmeasured_data["execution_result"]["error_message"].lower()
                assert "Hadamard" in unmeasured_data["circuit_description"]
                assert len(unmeasured_data["circuit_operations"]) == 1

                # 5. Validate, and create from a template: exactly 1 build each, no simulation.
                client.post(f"/v1/experiments/{exp_id}/validate", json={"code": created["generated_code"]})
                assert mock_build.call_count == 3
                client.post("/v1/experiments", json={"template_id": "coin-flipper"})
                assert mock_build.call_count == 4
                assert mock_sim.call_count == 2
        finally:
            api_router.store = original_store
