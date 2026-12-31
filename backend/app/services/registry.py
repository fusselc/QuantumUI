"""Fail-closed registries for generation adapters and execution providers."""

from __future__ import annotations

from app.services.adapters import (
    AdapterHealth,
    AdapterUnavailableError,
    ExecutionProvider,
    GenerationAdapter,
    ProviderCapabilities,
    ProviderUnavailableError,
)
from app.services.aer_provider import LocalAerExecutionProvider
from app.services.generation import OfflineGenerator

DEFAULT_GENERATION_ADAPTER = "offline_generator"
DEFAULT_EXECUTION_PROVIDER = "aer_simulator"

HOSTED_ADAPTER_UNAVAILABLE = (
    "Hosted language models are not available in this version. Drafts use the offline template matcher."
)
PROVIDER_UNAVAILABLE = (
    "That execution provider is not available in this version. Runs stay on the local Qiskit Aer simulator."
)

_GENERATION_ADAPTERS: dict[str, GenerationAdapter] = {
    DEFAULT_GENERATION_ADAPTER: OfflineGenerator(),
}
_EXECUTION_PROVIDERS: dict[str, ExecutionProvider] = {
    DEFAULT_EXECUTION_PROVIDER: LocalAerExecutionProvider(),
}


def get_generation_adapter(name: str | None = None) -> GenerationAdapter:
    adapter_name = DEFAULT_GENERATION_ADAPTER if name is None else name
    adapter = _GENERATION_ADAPTERS.get(adapter_name)
    if adapter is None:
        raise AdapterUnavailableError(HOSTED_ADAPTER_UNAVAILABLE)
    return adapter


def get_execution_provider(name: str | None = None) -> ExecutionProvider:
    provider_name = DEFAULT_EXECUTION_PROVIDER if name is None else name
    provider = _EXECUTION_PROVIDERS.get(provider_name)
    if provider is None:
        raise ProviderUnavailableError(PROVIDER_UNAVAILABLE)
    return provider


def list_generation_adapters() -> list[AdapterHealth]:
    return [adapter.health_check() for adapter in _GENERATION_ADAPTERS.values()]


def list_execution_providers() -> list[ProviderCapabilities]:
    return [provider.capabilities() for provider in _EXECUTION_PROVIDERS.values()]
