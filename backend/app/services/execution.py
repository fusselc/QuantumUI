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
    ValidationReport,
)
from app.services.sandbox_contract import (
    SANDBOX_CONTRACT_VERSION,
    SandboxCircuitOperation,
    SandboxCircuitView,
    validate_execution_contract,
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
    run_simulation_in_sandbox,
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
    """Runs validated circuits on the local Qiskit Aer simulator."""

    @staticmethod
    def execute_with_view(
        code_str: str,
        config: ExecutionConfig,
    ) -> tuple[ExecutionResult, SandboxCircuitView | None]:
        report: ValidationReport = validate_code(code_str)
        if not report.is_valid:
            details = "; ".join(report.errors) if report.errors else "The circuit did not pass the safety checks."
            return _failed(f"This circuit did not pass checks. {details}"), None

        if config.backend_id != SIMULATOR_ID:
            return _failed("Hardware is not available in this version. Runs stay on the local simulator."), None

        # Build, transpile-depth, and Aer simulation all run in the sandbox child
        # (U3b Unit 3); this parent only assembles metadata from the validated result.
        # The worker replicates the previous parent rules exactly (noisy opt level 0,
        # seed/noise sim kwargs, original-qc run, top-level measure check).
        try:
            simulation = run_simulation_in_sandbox(
                code_str,
                shots=config.shots,
                seed_simulator=config.seed_simulator,
                optimization_level=config.transpiler_settings.optimization_level,
            )
        except SandboxExecutionError as exc:
            message = str(exc)
            if "unknown instruction: circuit-" in message:
                # Direct repeat() blocks reach Aer as untranspiled circuit-*
                # instructions (simulation intentionally runs the original qc).
                # Translate that simulator failure into plain-English guidance;
                # all other simulator errors keep their existing messages.
                return (
                    _failed(
                        "The local simulator could not run this circuit. It still contains a repeat() block, "
                        "which the local simulator cannot run directly. Build the repeated circuit with "
                        "compose() instead (compose the repeated base circuit into your measured circuit), "
                        "then run it again."
                    ),
                    None,
                )
            return _failed(message), None

        qc = simulation.qc
        noise_model = simulation.noise_model
        circuit_view = build_circuit_view(qc)
        if qc.num_clbits == 0 or not simulation.measured:
            return (
                _failed("Add a measurement so the simulator can count results. This run did not invent counts."),
                circuit_view,
            )

        noise_meta = _build_noise_metadata(noise_model)
        qiskit_version = package_version("qiskit")
        qiskit_aer_version = package_version("qiskit-aer")
        contract = validate_execution_contract(
            {
                "schema_version": SANDBOX_CONTRACT_VERSION,
                "ok": True,
                "circuit_view": circuit_view.to_dict(),
                "measured": simulation.measured,
                "counts": dict(simulation.counts),
                "circuit_depth": simulation.circuit_depth,
                "transpiled_depth": simulation.transpiled_depth,
                "elapsed_ms": simulation.elapsed_ms,
                "noise_metadata": noise_meta.dump_dict(),
                "runtime": {
                    "simulator": SIMULATOR_ID,
                    "qiskit_version": qiskit_version,
                    "qiskit_aer_version": qiskit_aer_version,
                },
                "error": None,
            },
            shots=config.shots,
        )

        raw_result = {str(bitstring).replace(" ", ""): int(count) for bitstring, count in contract.counts.items()}
        now = datetime.now(UTC).isoformat()
        return (
            ExecutionResult(
                raw_result=raw_result,
                backend_metadata={
                    "simulator": SIMULATOR_ID,
                    "simulation_mode": "noisy" if noise_meta.enabled else "ideal",
                    "noise_enabled": noise_meta.enabled,
                    "noise_model": noise_meta.dump_dict(),
                    "seed_simulator": config.seed_simulator,
                    "qubits": circuit_view.num_qubits,
                    "shots": config.shots,
                    "circuit_depth": contract.circuit_depth,
                    "transpiled_depth": contract.transpiled_depth,
                    "qiskit_version": qiskit_version,
                    "qiskit_aer_version": qiskit_aer_version,
                    "circuit_description": circuit_view.description,
                },
                noise_metadata=noise_meta,
                status=ExecutionStatus.COMPLETE,
                execution_time_ms=round(contract.elapsed_ms or 0.0, 2),
                timestamps={"submitted_at": now, "completed_at": now},
            ),
            circuit_view,
        )

    @staticmethod
    def execute(code_str: str, config: ExecutionConfig) -> ExecutionResult:
        result, _circuit_view = ExecutionService.execute_with_view(code_str, config)
        return result
