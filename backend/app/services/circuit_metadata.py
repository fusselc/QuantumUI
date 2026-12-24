"""Shared pure-Qiskit metadata builders for local and container sandbox boundaries.

Used by both the parent `execution.py` service (local mode) and the in-container
`sandbox/entrypoint.py` worker so circuit descriptions, gate labels, and noise
summaries stay identical across both isolation modes without duplicating logic.
"""

from __future__ import annotations

from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel

from app.models.schemas import CircuitOperation, NoiseMetadata
from app.services.sandbox_contract import (
    SandboxCircuitOperation,
    SandboxCircuitView,
    SandboxNoiseMetadata,
    SandboxRuntimeVersions,
)

SIMULATOR_ID = "aer_simulator"

REPEAT_DIRECT_ERROR_MESSAGE = (
    "The local simulator could not run this circuit. It still contains a repeat() block, "
    "which the local simulator cannot run directly. Build the repeated circuit with "
    "compose() instead (compose the repeated base circuit into your measured circuit), "
    "then run it again."
)

GATE_LABELS: dict[str, str] = {
    "h": "Hadamard",
    "x": "Pauli-X",
    "y": "Pauli-Y",
    "z": "Pauli-Z",
    "s": "S",
    "sdg": "Sdg",
    "t": "T",
    "tdg": "Tdg",
    "p": "Phase",
    "rx": "RX",
    "ry": "RY",
    "rz": "RZ",
    "cx": "CNOT",
    "cz": "CZ",
    "swap": "SWAP",
    "measure": "Measure",
    "barrier": "Barrier",
    "id": "Identity",
}


def package_version(distribution: str) -> str:
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "unknown"


def _format_parameter(param: Any) -> str:
    try:
        return f"{float(param):.6g}"
    except (TypeError, ValueError):
        return str(param)


def _qubit_indexes(qc: QuantumCircuit, qubits: Iterable[Any]) -> list[int]:
    return [qc.find_bit(qubit).index for qubit in qubits]


def _clbit_indexes(qc: QuantumCircuit, clbits: Iterable[Any]) -> list[int]:
    return [qc.find_bit(clbit).index for clbit in clbits]


def _operation_summary(
    name: str,
    label: str,
    qubits: list[int],
    clbits: list[int],
    parameters: list[str],
) -> str:
    if name == "cx" and len(qubits) == 2:
        return f"CNOT with control qubit {qubits[0]} and target qubit {qubits[1]}."
    if name == "measure" and qubits and clbits:
        return f"Measure qubit {qubits[0]} into classical bit {clbits[0]}."
    if name == "p" and parameters and qubits:
        return f"Phase gate P({parameters[0]}) on qubit {qubits[0]}."
    if name == "h" and qubits:
        return f"Hadamard on qubit {', '.join(str(q) for q in qubits)}."
    if qubits and parameters:
        return f"{label}({', '.join(parameters)}) on qubit {', '.join(str(q) for q in qubits)}."
    if qubits:
        return f"{label} on qubit {', '.join(str(q) for q in qubits)}."
    return f"{label}."


def describe_circuit(qc: QuantumCircuit) -> tuple[str, list[CircuitOperation]]:
    operations: list[CircuitOperation] = []
    for instruction in qc.data:
        operation = instruction.operation
        if operation.name == "barrier":
            continue
        qubits = _qubit_indexes(qc, instruction.qubits)
        clbits = _clbit_indexes(qc, instruction.clbits)
        parameters = [_format_parameter(param) for param in operation.params]
        label = GATE_LABELS.get(operation.name, operation.name)
        summary = _operation_summary(operation.name, label, qubits, clbits, parameters)
        operations.append(
            CircuitOperation(
                name=operation.name,
                label=label,
                qubits=qubits,
                clbits=clbits,
                parameters=parameters,
                summary=summary,
            )
        )

    header = f"Circuit with {qc.num_qubits} qubit(s) and {qc.num_clbits} classical bit(s)."
    if operations:
        description = header + " " + " ".join(op.summary for op in operations)
    else:
        description = header + " No gates have been added yet."
    return description, operations


def build_circuit_view(qc: QuantumCircuit) -> SandboxCircuitView:
    description, operations = describe_circuit(qc)
    measured = any(instruction.operation.name == "measure" for instruction in qc.data)
    return SandboxCircuitView(
        num_qubits=qc.num_qubits,
        num_clbits=qc.num_clbits,
        description=description,
        operations=tuple(
            SandboxCircuitOperation(
                name=op.name,
                label=op.label,
                qubits=tuple(op.qubits),
                clbits=tuple(op.clbits),
                parameters=tuple(op.parameters),
                summary=op.summary,
            )
            for op in operations
        ),
        measured=measured,
    )


def circuit_operations_from_view(view: SandboxCircuitView) -> list[CircuitOperation]:
    return [
        CircuitOperation(
            name=op.name,
            label=op.label,
            qubits=list(op.qubits),
            clbits=list(op.clbits),
            parameters=list(op.parameters),
            summary=op.summary,
        )
        for op in view.operations
    ]


def build_sandbox_noise_metadata(noise_model: NoiseModel | None) -> SandboxNoiseMetadata:
    if noise_model is None or noise_model.is_ideal():
        return SandboxNoiseMetadata(
            enabled=False,
            noise_instructions=(),
            noise_qubits=(),
            basis_gates=(),
            summary="Ideal noiseless local Aer simulation.",
        )

    noise_instructions = tuple(sorted(str(op) for op in noise_model.noise_instructions))
    noise_qubits = tuple(sorted(int(q) for q in noise_model.noise_qubits))
    basis_gates = tuple(sorted(str(g) for g in noise_model.basis_gates))
    gate_ops = [op for op in noise_instructions if op != "measure"]
    has_readout = "measure" in noise_instructions

    if gate_ops and has_readout:
        summary = f"Local Aer NoiseModel active on gates ({', '.join(gate_ops)}) and measurement readout."
    elif has_readout:
        summary = "Local Aer NoiseModel active on measurement readout."
    elif gate_ops:
        summary = f"Local Aer NoiseModel active on instructions: {', '.join(gate_ops)}."
    else:
        summary = "Local Aer NoiseModel active."

    return SandboxNoiseMetadata(
        enabled=True,
        noise_instructions=noise_instructions,
        noise_qubits=noise_qubits,
        basis_gates=basis_gates,
        summary=summary,
    )


def noise_metadata_from_sandbox(meta: SandboxNoiseMetadata) -> NoiseMetadata:
    return NoiseMetadata(
        enabled=meta.enabled,
        noise_instructions=list(meta.noise_instructions),
        noise_qubits=list(meta.noise_qubits),
        basis_gates=list(meta.basis_gates),
        summary=meta.summary,
    )


def build_noise_metadata(noise_model: NoiseModel | None) -> NoiseMetadata:
    return noise_metadata_from_sandbox(build_sandbox_noise_metadata(noise_model))


def build_sandbox_runtime_versions() -> SandboxRuntimeVersions:
    return SandboxRuntimeVersions(
        simulator=SIMULATOR_ID,
        qiskit_version=package_version("qiskit"),
        qiskit_aer_version=package_version("qiskit-aer"),
    )


def map_sandbox_error_message(message: str) -> str:
    if "unknown instruction: circuit-" in message:
        return REPEAT_DIRECT_ERROR_MESSAGE
    return message
