"""Local Qiskit Aer execution provider wrapping the sandboxed simulator path."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.models.schemas import ExecutionConfig, ExecutionResult, ExecutionStatus, ValidationReport
from app.services.adapters import ProviderBackend, ProviderCapabilities, UnknownJobError
from app.services.execution import (
    SIMULATOR_ID,
    _build_noise_metadata,
    _failed,
    build_circuit_view,
    package_version,
)
from app.services.sandbox_contract import (
    SANDBOX_CONTRACT_VERSION,
    SandboxCircuitView,
    validate_execution_contract,
)
from app.services.sandbox_runner import SandboxExecutionError, run_simulation_in_sandbox
from app.services.validation import validate_code

HARDWARE_UNAVAILABLE = "Hardware is not available in this version. Runs stay on the local simulator."


class LocalAerExecutionProvider:
    """Simulator-only provider that runs validated circuits through the local sandbox."""

    provider_id = SIMULATOR_ID

    def __init__(self) -> None:
        self._jobs: dict[str, ExecutionResult] = {}

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id=SIMULATOR_ID,
            name="Qiskit Aer Simulator (Local)",
            provider_type="simulator",
            status="online",
            description="Local Qiskit Aer simulator. This version does not submit jobs to quantum hardware.",
            requires_confirmation=False,
            default_backend_id=SIMULATOR_ID,
            backends=(
                ProviderBackend(
                    backend_id=SIMULATOR_ID,
                    name="Qiskit Aer Simulator (Local)",
                    simulator=True,
                ),
            ),
        )

    def execute_with_view(
        self,
        code_str: str,
        config: ExecutionConfig,
    ) -> tuple[ExecutionResult, SandboxCircuitView | None]:
        report: ValidationReport = validate_code(code_str)
        if not report.is_valid:
            details = "; ".join(report.errors) if report.errors else "The circuit did not pass the safety checks."
            return _failed(f"This circuit did not pass checks. {details}"), None

        if config.backend_id != SIMULATOR_ID:
            return _failed(HARDWARE_UNAVAILABLE), None

        # Build, transpile-depth, and Aer simulation all run in the sandbox child
        # (U3b Unit 3); this parent only assembles metadata from the validated result.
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

    def execute(self, code_str: str, config: ExecutionConfig) -> ExecutionResult:
        result, _circuit_view = self.execute_with_view(code_str, config)
        return result

    def submit_job(self, code_str: str, config: ExecutionConfig) -> str:
        job_id = str(uuid4())
        self._jobs[job_id] = self.execute(code_str, config)
        return job_id

    def get_status(self, job_id: str) -> ExecutionStatus:
        return self.get_result(job_id).status

    def get_result(self, job_id: str) -> ExecutionResult:
        result = self._jobs.get(job_id)
        if result is None:
            raise UnknownJobError("That simulation job was not found. Run the experiment again on the local simulator.")
        return result
