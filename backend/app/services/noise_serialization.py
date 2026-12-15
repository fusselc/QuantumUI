"""Pure-JSON serialization for Qiskit Aer NoiseModel objects across the sandbox boundary.

Avoids pickle (unsafe for untrusted child output) and avoids Qiskit Aer's deprecated
`NoiseModel.from_dict()` (which also fails on composed Kraus channels in qiskit-aer 0.18).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from qiskit.quantum_info import Kraus
from qiskit_aer.noise import NoiseModel, QuantumError, ReadoutError


def _serialize_quantum_error(err: Any) -> list[list[list[list[float]]]]:
    kraus_mats = Kraus(err).data
    return [[[[float(val.real), float(val.imag)] for val in row] for row in mat] for mat in kraus_mats]


def _deserialize_quantum_error(data: Any) -> QuantumError:
    if not isinstance(data, list) or not data:
        raise ValueError("Invalid Kraus operator list in serialized noise model.")
    mats: list[np.ndarray[Any, Any]] = []
    for mat in data:
        if not isinstance(mat, list) or not mat:
            raise ValueError("Invalid Kraus matrix in serialized noise model.")
        rows: list[list[complex]] = []
        for row in mat:
            if not isinstance(row, list) or not row:
                raise ValueError("Invalid Kraus row in serialized noise model.")
            parsed_row: list[complex] = []
            for pair in row:
                if (
                    not isinstance(pair, list)
                    or len(pair) != 2
                    or not isinstance(pair[0], int | float)
                    or not isinstance(pair[1], int | float)
                ):
                    raise ValueError("Invalid complex entry in serialized Kraus matrix.")
                parsed_row.append(complex(float(pair[0]), float(pair[1])))
            rows.append(parsed_row)
        mats.append(np.array(rows, dtype=complex))
    return QuantumError(Kraus(mats))


def _validate_probability_matrix(matrix: Any) -> list[list[float]]:
    if not isinstance(matrix, list) or not matrix:
        raise ValueError("Invalid readout probability matrix.")
    parsed: list[list[float]] = []
    for row in matrix:
        if not isinstance(row, list) or not row:
            raise ValueError("Invalid readout probability row.")
        parsed_row: list[float] = []
        for val in row:
            if not isinstance(val, int | float) or isinstance(val, bool):
                raise ValueError("Invalid probability value in readout matrix.")
            parsed_row.append(float(val))
        parsed.append(parsed_row)
    return parsed


def serialize_noise_model(noise_model: NoiseModel) -> dict[str, Any]:
    """Serialize a Qiskit Aer NoiseModel into a validated pure-JSON dictionary."""
    default_q_errors = {
        str(inst): _serialize_quantum_error(err) for inst, err in noise_model._default_quantum_errors.items()
    }
    local_q_errors = {
        str(inst): [
            {"qubits": [int(q) for q in qubits], "kraus": _serialize_quantum_error(err)} for qubits, err in qmap.items()
        ]
        for inst, qmap in noise_model._local_quantum_errors.items()
    }
    default_ro = (
        noise_model._default_readout_error.probabilities.tolist()
        if noise_model._default_readout_error is not None
        else None
    )
    local_ro = [
        {"qubits": [int(q) for q in qubits], "probabilities": err.probabilities.tolist()}
        for qubits, err in noise_model._local_readout_errors.items()
    ]
    return {
        "basis_gates": [str(g) for g in noise_model.basis_gates],
        "default_quantum_errors": default_q_errors,
        "local_quantum_errors": local_q_errors,
        "default_readout_error": default_ro,
        "local_readout_errors": local_ro,
    }


def deserialize_noise_model(payload: Any) -> NoiseModel:
    """Reconstruct a Qiskit Aer NoiseModel from a validated pure-JSON dictionary."""
    if not isinstance(payload, dict):
        raise ValueError("Serialized noise model must be a JSON object.")

    basis_gates_raw = payload.get("basis_gates")
    if isinstance(basis_gates_raw, list) and all(isinstance(g, str) for g in basis_gates_raw):
        noise_model = NoiseModel(basis_gates=basis_gates_raw)
    else:
        noise_model = NoiseModel()

    default_q = payload.get("default_quantum_errors", {})
    if not isinstance(default_q, dict):
        raise ValueError("Invalid default_quantum_errors in serialized noise model.")
    for inst, kraus_data in default_q.items():
        if not isinstance(inst, str):
            raise ValueError("Invalid instruction name in default_quantum_errors.")
        noise_model.add_all_qubit_quantum_error(_deserialize_quantum_error(kraus_data), [inst])

    local_q = payload.get("local_quantum_errors", {})
    if not isinstance(local_q, dict):
        raise ValueError("Invalid local_quantum_errors in serialized noise model.")
    for inst, entries in local_q.items():
        if not isinstance(inst, str) or not isinstance(entries, list):
            raise ValueError("Invalid local_quantum_errors entry.")
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Invalid local quantum error record.")
            qubits = entry.get("qubits")
            if not isinstance(qubits, list) or not all(isinstance(q, int) and not isinstance(q, bool) for q in qubits):
                raise ValueError("Invalid qubits list in local quantum error.")
            noise_model.add_quantum_error(_deserialize_quantum_error(entry.get("kraus")), [inst], qubits)

    default_ro = payload.get("default_readout_error")
    if default_ro is not None:
        noise_model.add_all_qubit_readout_error(ReadoutError(_validate_probability_matrix(default_ro)))

    local_ro = payload.get("local_readout_errors", [])
    if not isinstance(local_ro, list):
        raise ValueError("Invalid local_readout_errors in serialized noise model.")
    for entry in local_ro:
        if not isinstance(entry, dict):
            raise ValueError("Invalid local readout error record.")
        qubits = entry.get("qubits")
        if not isinstance(qubits, list) or not all(isinstance(q, int) and not isinstance(q, bool) for q in qubits):
            raise ValueError("Invalid qubits list in local readout error.")
        noise_model.add_readout_error(ReadoutError(_validate_probability_matrix(entry.get("probabilities"))), qubits)

    return noise_model
