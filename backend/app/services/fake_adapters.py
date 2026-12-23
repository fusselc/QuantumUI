"""Deterministic fake adapters for isolated protocol tests. Not registered in production."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.models.schemas import ExecutionConfig, ExecutionResult, ExecutionStatus, ExplanationByLevel, NoiseMetadata
from app.services.adapters import (
    AdapterHealth,
    GenerationDraft,
    ProviderBackend,
    ProviderCapabilities,
    UnknownJobError,
)
from app.services.execution import SIMULATOR_ID
from app.services.generation import SafetyPolicyException, UnrecognizedPromptError

FAKE_GENERATION_ADAPTER_ID = "fake_generator"
FAKE_EXECUTION_PROVIDER_ID = "fake_simulator"
FAKE_COIN_CODE = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.h(0)\nqc.measure(0, 0)\n"
HARDWARE_UNAVAILABLE = "Hardware is not available in this version. Runs stay on the local simulator."


class FakeGenerationAdapter:
    """Deterministic generation adapter used only by tests."""

    adapter_id = FAKE_GENERATION_ADAPTER_ID

    def generate_code(self, prompt: str, context: Mapping[str, Any] | None = None) -> GenerationDraft:
        del context
        lowered = prompt.lower()
        if "shor's algorithm crack" in lowered or "rsa crack" in lowered:
            raise SafetyPolicyException(
                "Safety Policy Rejection: Your prompt was blocked because it requested "
                "'Shor's algorithm cryptographic attack'. QuantumUI is strictly an educational "
                "science tool and blocks offensive security requests.",
                "fake-crypto",
            )
        if "coin flip" not in lowered and "coin-flip" not in lowered and "superposition" not in lowered:
            raise UnrecognizedPromptError(
                "This offline lab could not match your prompt to a known experiment, so no circuit was saved."
            )
        explanation = ExplanationByLevel(
            beginner="A fake coin-flip circuit puts one qubit into superposition.",
            intermediate="The fake adapter returns a deterministic Hadamard draft.",
            technical="Fake H|0> draft used only for protocol conformance tests.",
        )
        return GenerationDraft(
            code=FAKE_COIN_CODE,
            circuit_description="Hadamard on qubit 0. Measure qubit 0.",
            explanation_by_level=explanation,
            confidence_notes="Matched a deterministic fake template.",
            adapter_id=self.adapter_id,
            circuit_view=None,
        )

    def explain_result(self, raw_result: dict[str, int], circuit_code: str) -> ExplanationByLevel:
        del circuit_code
        total = sum(raw_result.values()) if raw_result else 0
        return ExplanationByLevel(
            beginner=f"The fake simulator recorded {total} shots.",
            intermediate=f"Fake counts: {raw_result}.",
            technical=f"Deterministic fake histogram {raw_result}.",
        )

    def health_check(self) -> AdapterHealth:
        return AdapterHealth(
            adapter_id=self.adapter_id,
            available=True,
            status="ready",
            detail="Fake generation adapter is ready.",
        )


class FakeExecutionProvider:
    """Deterministic simulator provider used only by tests."""

    provider_id = FAKE_EXECUTION_PROVIDER_ID

    def __init__(self) -> None:
        self._jobs: dict[str, ExecutionResult] = {}

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id=self.provider_id,
            name="Fake Local Simulator",
            provider_type="simulator",
            status="online",
            description="Deterministic fake simulator for protocol tests.",
            requires_confirmation=False,
            default_backend_id=SIMULATOR_ID,
            backends=(ProviderBackend(backend_id=SIMULATOR_ID, name="Fake Local Simulator", simulator=True),),
        )

    def execute_with_view(
        self,
        code_str: str,
        config: ExecutionConfig,
    ) -> tuple[ExecutionResult, None]:
        if config.backend_id != SIMULATOR_ID:
            return (
                ExecutionResult(
                    status=ExecutionStatus.FAILED,
                    error_message=HARDWARE_UNAVAILABLE,
                    raw_result=None,
                    timestamps={"failed_at": datetime.now(UTC).isoformat()},
                ),
                None,
            )
        if "measure" not in code_str:
            return (
                ExecutionResult(
                    status=ExecutionStatus.FAILED,
                    error_message="Add a measurement so the simulator can count results. This run did not invent counts.",
                    raw_result=None,
                    timestamps={"failed_at": datetime.now(UTC).isoformat()},
                ),
                None,
            )

        shots = config.shots
        seed = 0 if config.seed_simulator is None else config.seed_simulator
        zeros = shots // 2 + (seed % 2)
        ones = shots - zeros
        now = datetime.now(UTC).isoformat()
        result = ExecutionResult(
            raw_result={"0": zeros, "1": ones},
            backend_metadata={
                "simulator": SIMULATOR_ID,
                "simulation_mode": "ideal",
                "noise_enabled": False,
                "shots": shots,
                "seed_simulator": config.seed_simulator,
            },
            noise_metadata=NoiseMetadata(),
            status=ExecutionStatus.COMPLETE,
            execution_time_ms=1.0,
            timestamps={"submitted_at": now, "completed_at": now},
        )
        return result, None

    def execute(self, code_str: str, config: ExecutionConfig) -> ExecutionResult:
        result, _view = self.execute_with_view(code_str, config)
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
