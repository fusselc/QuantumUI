"""Local Qiskit Aer execution provider wrapping the sandboxed simulator path."""

from __future__ import annotations

from uuid import uuid4

from app.models.schemas import ExecutionConfig, ExecutionResult, ExecutionStatus
from app.services.adapters import ProviderBackend, ProviderCapabilities, UnknownJobError
from app.services.execution import SIMULATOR_ID, run_simulator_with_view
from app.services.sandbox_contract import SandboxCircuitView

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
        return run_simulator_with_view(code_str, config)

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
