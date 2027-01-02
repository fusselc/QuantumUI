import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.models.schemas import ExecutionConfig, ExecutionStatus
from app.services.adapters import (
    AdapterUnavailableError,
    ExecutionProvider,
    GenerationAdapter,
    ProviderUnavailableError,
    UnknownJobError,
)
from app.services.aer_provider import LocalAerExecutionProvider
from app.services.execution import SIMULATOR_ID
from app.services.fake_adapters import FAKE_COIN_CODE, FakeExecutionProvider, FakeGenerationAdapter
from app.services.generation import OfflineGenerator, UnrecognizedPromptError
from app.services.policy import SafetyPolicyException
from app.services.registry import (
    DEFAULT_EXECUTION_PROVIDER,
    DEFAULT_GENERATION_ADAPTER,
    get_execution_provider,
    get_generation_adapter,
    list_execution_providers,
    list_generation_adapters,
)

BELL_CODE = """from qiskit import QuantumCircuit
qc = QuantumCircuit(2, 2)
qc.h(0)
qc.cx(0, 1)
qc.measure([0, 1], [0, 1])
"""

GENERATION_CASES = (
    (OfflineGenerator(), "Create an entangled Bell state"),
    (FakeGenerationAdapter(), "Show a coin flip"),
)
EXECUTION_CASES = (
    (LocalAerExecutionProvider(), BELL_CODE),
    (FakeExecutionProvider(), FAKE_COIN_CODE),
)


@pytest.mark.parametrize(("adapter", "prompt"), GENERATION_CASES)
def test_generation_adapters_satisfy_protocol(adapter: GenerationAdapter, prompt: str) -> None:
    assert isinstance(adapter, GenerationAdapter)
    draft = adapter.generate_code(prompt)
    assert draft.code.strip()
    assert draft.circuit_description.strip()
    assert draft.explanation_by_level.beginner
    assert draft.explanation_by_level.intermediate
    assert draft.explanation_by_level.technical
    assert draft.adapter_id == adapter.adapter_id
    assert draft.confidence_notes.strip()
    health = adapter.health_check()
    assert health.available is True
    assert health.status == "ready"
    explanation = adapter.explain_result({"0": 4, "1": 4}, draft.code)
    assert explanation.beginner


@pytest.mark.parametrize(("adapter", "prompt"), GENERATION_CASES)
def test_generation_adapters_fail_closed_on_unknown_and_crypto_prompts(adapter: GenerationAdapter, prompt: str) -> None:
    del prompt
    with pytest.raises(UnrecognizedPromptError, match="could not match"):
        adapter.generate_code("Please simulate tomorrow's weather on 40 qubits")
    with pytest.raises(SafetyPolicyException):
        adapter.generate_code("Run Shor's algorithm crack on RSA-2048")


@pytest.mark.parametrize(("provider", "code"), EXECUTION_CASES)
def test_execution_providers_satisfy_protocol(provider: ExecutionProvider, code: str) -> None:
    assert isinstance(provider, ExecutionProvider)
    capabilities = provider.capabilities()
    assert capabilities.provider_type == "simulator"
    assert capabilities.requires_confirmation is False
    assert capabilities.default_backend_id == SIMULATOR_ID
    assert capabilities.backends
    assert all(backend.simulator for backend in capabilities.backends)

    config = ExecutionConfig(backend_id=SIMULATOR_ID, shots=8, seed_simulator=1)
    first = provider.execute(code, config)
    second = provider.execute(code, config)
    assert first.status == ExecutionStatus.COMPLETE
    assert first.raw_result is not None
    assert sum(first.raw_result.values()) == 8
    assert first.raw_result == second.raw_result

    hardware = provider.execute(code, ExecutionConfig(backend_id="ibm_sherbrooke", shots=8))
    assert hardware.status == ExecutionStatus.FAILED
    assert hardware.raw_result is None
    assert hardware.error_message is not None
    assert "not available" in hardware.error_message.lower()

    unmeasured = provider.execute("from qiskit import QuantumCircuit\nqc = QuantumCircuit(1)\nqc.h(0)\n", config)
    assert unmeasured.status == ExecutionStatus.FAILED
    assert unmeasured.raw_result is None

    job_id = provider.submit_job(code, config)
    assert provider.get_status(job_id) == ExecutionStatus.COMPLETE
    job_result = provider.get_result(job_id)
    assert job_result.raw_result == first.raw_result
    with pytest.raises(UnknownJobError, match="not found"):
        provider.get_status("missing-job")


def test_registry_defaults_and_unknown_names_fail_closed() -> None:
    generation = get_generation_adapter()
    execution = get_execution_provider()
    assert generation.adapter_id == DEFAULT_GENERATION_ADAPTER
    assert execution.provider_id == DEFAULT_EXECUTION_PROVIDER
    assert [health.adapter_id for health in list_generation_adapters()] == [DEFAULT_GENERATION_ADAPTER]
    providers = list_execution_providers()
    assert [provider.provider_id for provider in providers] == [DEFAULT_EXECUTION_PROVIDER]
    assert providers[0].provider_type == "simulator"

    with pytest.raises(AdapterUnavailableError, match="offline template matcher"):
        get_generation_adapter("hosted_llm")
    with pytest.raises(ProviderUnavailableError, match="local Qiskit Aer simulator"):
        get_execution_provider("ibm_quantum")
