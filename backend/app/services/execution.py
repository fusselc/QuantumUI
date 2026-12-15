import time
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel

from app.models.schemas import (
    CircuitOperation,
    ExecutionConfig,
    ExecutionResult,
    ExecutionStatus,
    NoiseMetadata,
    ValidationReport,
)
from app.services.validation import validate_code

SIMULATOR_ID = "aer_simulator"
MAX_SIMULATOR_QUBITS = 20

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


def _restricted_import(
    name: str,
    globals: Mapping[str, Any] | None = None,
    locals: Mapping[str, Any] | None = None,
    fromlist: Sequence[str] = (),
    level: int = 0,
) -> Any:
    if level != 0:
        raise ImportError("Relative imports are not allowed in experiment code.")
    allowed = (
        name in {"qiskit", "math", "qiskit_aer.noise"}
        or name.startswith("qiskit.")
        or name.startswith("qiskit_aer.noise.")
        or (name == "qiskit_aer" and bool(fromlist) and set(fromlist) <= {"noise"})
    )
    if not allowed:
        raise ImportError(
            f"This lab only allows importing 'qiskit', 'qiskit_aer.noise', and 'math'. Import of '{name}' is not allowed."
        )
    return __import__(name, globals, locals, fromlist, level)


_SAFE_BUILTINS = {
    "None": None,
    "True": True,
    "False": False,
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
    "len": len,
    "range": range,
    "enumerate": enumerate,
    "zip": zip,
    "list": list,
    "tuple": tuple,
    "dict": dict,
    "int": int,
    "float": float,
    "str": str,
    "bool": bool,
    "sum": sum,
    "pow": pow,
    "__import__": _restricted_import,
}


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

    header = (
        f"Circuit with {qc.num_qubits} qubit(s) and {qc.num_clbits} classical bit(s)."
    )
    if operations:
        description = header + " " + " ".join(op.summary for op in operations)
    else:
        description = header + " No gates have been added yet."
    return description, operations


def build_circuit_and_noise_model(code_str: str) -> tuple[QuantumCircuit, NoiseModel | None]:
    namespace: dict[str, Any] = {"__builtins__": _SAFE_BUILTINS}
    try:
        exec(code_str, namespace, namespace)  # noqa: S102  # Restricted AST-validated namespace with _SAFE_BUILTINS only
    except ImportError as exc:
        raise CircuitBuildError(str(exc)) from exc
    except Exception as exc:
        raise CircuitBuildError(
            "The local simulator could not build this circuit. "
            f"{exc.__class__.__name__}: {exc}"
        ) from exc

    qc = namespace.get("qc")
    if not isinstance(qc, QuantumCircuit):
        raise CircuitBuildError(
            "This code did not create a variable named qc that is a Qiskit QuantumCircuit. "
            "Assign the circuit to qc, then try again."
        )
    if qc.num_qubits < 1 or qc.num_qubits > MAX_SIMULATOR_QUBITS:
        raise CircuitBuildError(
            f"Local simulator circuits must use between 1 and {MAX_SIMULATOR_QUBITS} qubits "
            f"(this circuit uses {qc.num_qubits})."
        )

    raw_noise_model = namespace.get("noise_model")
    if raw_noise_model is not None and not isinstance(raw_noise_model, NoiseModel):
        raise CircuitBuildError(
            "If you define noise_model, it must be a Qiskit Aer NoiseModel instance."
        )
    return qc, raw_noise_model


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
        summary = (
            f"Local Aer NoiseModel active on gates ({', '.join(gate_ops)}) and measurement readout."
        )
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
    def execute(code_str: str, config: ExecutionConfig) -> ExecutionResult:
        report: ValidationReport = validate_code(code_str)
        if not report.is_valid:
            details = "; ".join(report.errors) if report.errors else "The circuit did not pass the safety checks."
            return _failed(f"This circuit did not pass checks. {details}")

        if config.backend_id != SIMULATOR_ID:
            return _failed(
                "Hardware is not available in this version. Runs stay on the local simulator."
            )

        try:
            qc, noise_model = build_circuit_and_noise_model(code_str)
        except CircuitBuildError as exc:
            return _failed(str(exc))

        measured = any(instruction.operation.name == "measure" for instruction in qc.data)
        if qc.num_clbits == 0 or not measured:
            return _failed(
                "Add a measurement so the simulator can count results. This run did not invent counts."
            )

        noise_meta = _build_noise_metadata(noise_model)
        description, _operations = describe_circuit(qc)
        circuit_depth = qc.depth()
        opt_level = 0 if noise_meta.enabled else config.transpiler_settings.optimization_level
        transpiled_depth = transpile(qc, AerSimulator(), optimization_level=opt_level).depth()

        sim_kwargs: dict[str, Any] = {}
        if noise_meta.enabled and noise_model is not None:
            sim_kwargs["noise_model"] = noise_model
        if config.seed_simulator is not None:
            sim_kwargs["seed_simulator"] = config.seed_simulator

        start_time = time.perf_counter()
        try:
            job = AerSimulator(**sim_kwargs).run(qc, shots=config.shots)
            counts = job.result().get_counts()
        except Exception as exc:
            return _failed(
                "The local simulator could not run this circuit. "
                f"{exc.__class__.__name__}: {exc}"
            )
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        raw_result = {str(bitstring).replace(" ", ""): int(count) for bitstring, count in counts.items()}
        now = datetime.now(UTC).isoformat()
        return ExecutionResult(
            raw_result=raw_result,
            backend_metadata={
                "simulator": SIMULATOR_ID,
                "simulation_mode": "noisy" if noise_meta.enabled else "ideal",
                "noise_enabled": noise_meta.enabled,
                "noise_model": noise_meta.dump_dict(),
                "seed_simulator": config.seed_simulator,
                "qubits": qc.num_qubits,
                "shots": config.shots,
                "circuit_depth": circuit_depth,
                "transpiled_depth": transpiled_depth,
                "qiskit_version": package_version("qiskit"),
                "qiskit_aer_version": package_version("qiskit-aer"),
                "circuit_description": description,
            },
            noise_metadata=noise_meta,
            status=ExecutionStatus.COMPLETE,
            execution_time_ms=round(elapsed_ms, 2),
            timestamps={"submitted_at": now, "completed_at": now},
        )
