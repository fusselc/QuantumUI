"""Provider-neutral generation and execution adapter contracts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from app.models.schemas import ExecutionConfig, ExecutionResult, ExecutionStatus, ExplanationByLevel
from app.services.sandbox_contract import SandboxCircuitView

AdapterHealthStatus = Literal["ready", "unavailable"]
ProviderType = Literal["simulator", "hardware"]


class AdapterUnavailableError(Exception):
    """A requested model adapter is not part of this version."""


class ProviderUnavailableError(Exception):
    """A requested execution provider is not part of this version."""


class UnknownJobError(Exception):
    """The requested execution job id is not known to this provider."""


@dataclass(frozen=True)
class AdapterHealth:
    adapter_id: str
    available: bool
    status: AdapterHealthStatus
    detail: str


@dataclass(frozen=True)
class GenerationDraft:
    code: str
    circuit_description: str
    explanation_by_level: ExplanationByLevel
    confidence_notes: str
    adapter_id: str
    circuit_view: SandboxCircuitView | None = None


@dataclass(frozen=True)
class ProviderBackend:
    backend_id: str
    name: str
    simulator: bool


@dataclass(frozen=True)
class ProviderCapabilities:
    provider_id: str
    name: str
    provider_type: ProviderType
    status: str
    description: str
    requires_confirmation: bool
    default_backend_id: str
    backends: tuple[ProviderBackend, ...]

    def to_provider_info(self) -> dict[str, Any]:
        """Serialize to the existing GET /v1/providers payload shape."""
        return {
            "id": self.provider_id,
            "name": self.name,
            "type": self.provider_type,
            "status": self.status,
            "description": self.description,
            "requires_confirmation": self.requires_confirmation,
        }


@runtime_checkable
class GenerationAdapter(Protocol):
    adapter_id: str

    def generate_code(self, prompt: str, context: Mapping[str, Any] | None = None) -> GenerationDraft:
        """Return a structured draft or fail closed for unknown or unsafe prompts."""

    def explain_result(self, raw_result: dict[str, int], circuit_code: str) -> ExplanationByLevel:
        """Return a 3-level explanation for a completed run."""

    def health_check(self) -> AdapterHealth:
        """Return typed adapter availability."""


@runtime_checkable
class ExecutionProvider(Protocol):
    provider_id: str

    def capabilities(self) -> ProviderCapabilities:
        """Return simulator/hardware capability metadata."""

    def execute_with_view(
        self,
        code_str: str,
        config: ExecutionConfig,
    ) -> tuple[ExecutionResult, SandboxCircuitView | None]:
        """Run code and return the execution result plus an optional circuit view."""

    def execute(self, code_str: str, config: ExecutionConfig) -> ExecutionResult:
        """Run code and return the execution result."""

    def submit_job(self, code_str: str, config: ExecutionConfig) -> str:
        """Submit a job and return its id. Local providers may complete immediately."""

    def get_status(self, job_id: str) -> ExecutionStatus:
        """Return the current status of a previously submitted job."""

    def get_result(self, job_id: str) -> ExecutionResult:
        """Return the stored result of a previously submitted job."""
