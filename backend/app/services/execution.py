from datetime import UTC, datetime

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
from app.services.circuit_metadata import (
    GATE_LABELS as GATE_LABELS,
)
from app.services.circuit_metadata import (
    SIMULATOR_ID as SIMULATOR_ID,
)
from app.services.circuit_metadata import (
    build_circuit_view as build_circuit_view,
)
from app.services.circuit_metadata import (
    build_noise_metadata as _build_noise_metadata,
)
from app.services.circuit_metadata import (
    circuit_operations_from_view,
    map_sandbox_error_message,
    noise_metadata_from_sandbox,
)
from app.services.circuit_metadata import (
    describe_circuit as describe_circuit,
)
from app.services.circuit_metadata import (
    package_version as package_version,
)
from app.services.container_runner import (
    SandboxUnavailableError,
    load_sandbox_config,
    run_circuit_view_in_container,
    run_simulation_in_container,
)
from app.services.sandbox_contract import (
    SANDBOX_CONTRACT_VERSION,
    SandboxCircuitView,
    SandboxExecutionContract,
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

NO_MEASUREMENT = "Add a measurement so the simulator can count results."


class CircuitBuildError(Exception):
    """The validated text did not become a runnable Qiskit circuit."""


def build_circuit_and_noise_model(
    code_str: str,
    *,
    timeout_seconds: float = DEFAULT_BUILD_TIMEOUT_SECONDS,
) -> tuple[QuantumCircuit, NoiseModel | None]:
    sandbox_config = load_sandbox_config()
    if sandbox_config.mode == "container":
        raise SandboxUnavailableError(
            "Raw QPY circuit deserialization on the host is disabled in container sandbox mode; "
            "use JSON circuit-view or simulation contracts instead."
        )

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


def describe_circuit_view_code(code_str: str) -> SandboxCircuitView:
    sandbox_config = load_sandbox_config()
    if sandbox_config.mode == "container":
        report = validate_code(code_str)
        if not report.is_valid:
            details = "; ".join(report.errors) if report.errors else "The circuit did not pass safety checks."
            raise CircuitBuildError(f"This circuit did not pass checks. {details}")
        try:
            return run_circuit_view_in_container(code_str, timeout_seconds=sandbox_config.timeout_seconds)
        except SandboxExecutionError as exc:
            raise CircuitBuildError(str(exc)) from exc
    return build_circuit_view(build_circuit(code_str))


def check_circuit(code_str: str) -> tuple[ValidationReport, SandboxCircuitView | None]:
    """Check the code and build its circuit, so a circuit that Run would refuse is not reported as valid."""
    report = validate_code(code_str)
    if not report.is_valid:
        return report, None
    try:
        view = describe_circuit_view_code(code_str)
    except CircuitBuildError as exc:
        return circuit_rejected(report, map_sandbox_error_message(str(exc))), None
    if view.num_clbits == 0 or not view.measured:
        return circuit_rejected(report, NO_MEASUREMENT), view
    return report, view


def circuit_rejected(report: ValidationReport, reason: str) -> ValidationReport:
    return report.model_copy(update={"is_valid": False, "circuit_valid": False, "errors": [*report.errors, reason]})


def describe_circuit_code(code_str: str) -> tuple[str, list[CircuitOperation]]:
    sandbox_config = load_sandbox_config()
    if sandbox_config.mode == "container":
        view = describe_circuit_view_code(code_str)
        return view.description, circuit_operations_from_view(view)
    return describe_circuit(build_circuit(code_str))


def _failed(message: str) -> ExecutionResult:
    return ExecutionResult(
        status=ExecutionStatus.FAILED,
        error_message=message,
        raw_result=None,
        timestamps={"failed_at": datetime.now(UTC).isoformat()},
    )


def _result_from_contract(
    contract: SandboxExecutionContract,
    config: ExecutionConfig,
) -> tuple[ExecutionResult, SandboxCircuitView | None]:
    circuit_view = contract.circuit_view
    if circuit_view is None:
        return _failed("The simulator did not return circuit metadata."), None

    if circuit_view.num_clbits == 0 or not contract.measured:
        return (
            _failed(f"{NO_MEASUREMENT} This run did not invent counts."),
            circuit_view,
        )

    noise_meta = (
        noise_metadata_from_sandbox(contract.noise_metadata)
        if contract.noise_metadata is not None
        else NoiseMetadata(enabled=False, summary="Ideal noiseless local Aer simulation.")
    )
    raw_result = {str(bitstring).replace(" ", ""): int(count) for bitstring, count in contract.counts.items()}
    now = datetime.now(UTC).isoformat()
    return (
        ExecutionResult(
            raw_result=raw_result,
            backend_metadata={
                "simulator": contract.runtime.simulator,
                "simulation_mode": "noisy" if noise_meta.enabled else "ideal",
                "noise_enabled": noise_meta.enabled,
                "noise_model": noise_meta.dump_dict(),
                "seed_simulator": config.seed_simulator,
                "qubits": circuit_view.num_qubits,
                "shots": config.shots,
                "circuit_depth": contract.circuit_depth,
                "transpiled_depth": contract.transpiled_depth,
                "qiskit_version": contract.runtime.qiskit_version,
                "qiskit_aer_version": contract.runtime.qiskit_aer_version,
                "circuit_description": circuit_view.description,
            },
            noise_metadata=noise_meta,
            status=ExecutionStatus.COMPLETE,
            execution_time_ms=round(contract.elapsed_ms or 0.0, 2),
            timestamps={"submitted_at": now, "completed_at": now},
        ),
        circuit_view,
    )


def run_simulator_with_view(
    code_str: str,
    config: ExecutionConfig,
) -> tuple[ExecutionResult, SandboxCircuitView | None]:
    """Run validated circuits through the configured local or container sandbox."""
    sandbox_config = load_sandbox_config()

    report: ValidationReport = validate_code(code_str)
    if not report.is_valid:
        details = "; ".join(report.errors) if report.errors else "The circuit did not pass the safety checks."
        return _failed(f"This circuit did not pass checks. {details}"), None

    if config.backend_id != SIMULATOR_ID:
        return _failed("Hardware is not available in this version. Runs stay on the local simulator."), None

    if sandbox_config.mode == "container":
        try:
            contract = run_simulation_in_container(
                code_str,
                shots=config.shots,
                seed_simulator=config.seed_simulator,
                optimization_level=config.transpiler_settings.optimization_level,
                timeout_seconds=sandbox_config.timeout_seconds,
            )
        except SandboxExecutionError as exc:
            return _failed(map_sandbox_error_message(str(exc))), None
        return _result_from_contract(contract, config)

    # Local single-user mode (default): build, transpile-depth, and Aer simulation
    # run in the scrubbed-env `python -I` subprocess; parent assembles metadata.
    try:
        simulation = run_simulation_in_sandbox(
            code_str,
            shots=config.shots,
            seed_simulator=config.seed_simulator,
            optimization_level=config.transpiler_settings.optimization_level,
        )
    except SandboxExecutionError as exc:
        return _failed(map_sandbox_error_message(str(exc))), None

    qc = simulation.qc
    noise_model = simulation.noise_model
    circuit_view = build_circuit_view(qc)
    if qc.num_clbits == 0 or not simulation.measured:
        return (
            _failed(f"{NO_MEASUREMENT} This run did not invent counts."),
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
    return _result_from_contract(contract, config)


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
