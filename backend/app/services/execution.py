from collections.abc import Iterable
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel

from app.models.schemas import (
    CircuitOperation,
    ExecutionConfig,
    ExecutionResult,
    ExecutionStatus,
    NoiseMetadata,
)
from app.services.sandbox_contract import (
    SandboxCircuitOperation,
    SandboxCircuitView,
)
from app.services.sandbox_policy import (
    DEFAULT_BUILD_TIMEOUT_SECONDS,
)
from app.services.sandbox_policy import (
    MAX_SIMULATOR_QUBITS as MAX_SIMULATOR_QUBITS,
)
from app.services.sandbox_runner import (
    SandboxExecutionError,
    run_circuit_in_sandbox,
)
from app.services.validation import validate_code

SIMULATOR_ID = "aer_simulator"

GATE_LABELS = {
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


class CircuitBuildError(Exception):
    """The validated text did not become a runnable Qiskit circuit."""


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


def _operation_summary(name: str, label: str, qubits: list[int], clbits: list[int], parameters: list[str]) -> str:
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


def build_circuit_and_noise_model(
    code_str: str,
    *,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
) -> tuple[QuantumCircuit, NoiseModel | None]:
    report = validate_code(code_str)
    if not report.is_valid:
        details = "; ".join(report.errors) if report.errors else "The circuit did not pass safety checks."
        raise CircuitBuildError(f"This circuit did not pass checks. {details}")

    try:
        return run_circuit_in_sandbox(code_str, timeout_seconds=timeout_seconds)
    except SandboxExecutionError as exc:
        raise CircuitBuildError(str(exc)) from exc


def build_circuit(code_str: str) -> QuantumCircuit:
    qc, _noise_model = build_circuit_and_noise_model(code_str)
    return qc


def _build_noise_metadata(noise_model: NoiseModel | None) -> NoiseMetadata:
    if noise_model is None or noise_model.is_ideal():
        return NoiseMetadata(
            enabled=False,
            summary="Ideal noiseless local Aer simulation.",
        )

    noise_instructions = sorted(str(op) for op in noise_model.noise_instructions)
    noise_qubits = sorted(int(q) for q in noise_model.noise_qubits)
    basis_gates = sorted(str(g) for g in noise_model.basis_gates)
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

    return NoiseMetadata(
        enabled=True,
        noise_instructions=noise_instructions,
        noise_qubits=noise_qubits,
        basis_gates=basis_gates,
        summary=summary,
    )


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


def describe_circuit_view_code(code_str: str) -> SandboxCircuitView:
    return build_circuit_view(build_circuit(code_str))


def describe_circuit_code(code_str: str) -> tuple[str, list[CircuitOperation]]:
    return describe_circuit(build_circuit(code_str))


def _failed(message: str) -> ExecutionResult:
    return ExecutionResult(
        status=ExecutionStatus.FAILED,
        error_message=message,
        raw_result=None,
        timestamps={"failed_at": datetime.now(UTC).isoformat()},
    )


class ExecutionService:
    """Facade over the default local execution provider."""

    @staticmethod
    def execute_with_view(
        code_str: str,
        config: ExecutionConfig,
    ) -> tuple[ExecutionResult, SandboxCircuitView | None]:
        from app.services.registry import get_execution_provider

        return get_execution_provider().execute_with_view(code_str, config)

    @staticmethod
    def execute(code_str: str, config: ExecutionConfig) -> ExecutionResult:
        result, _circuit_view = ExecutionService.execute_with_view(code_str, config)
        return result
