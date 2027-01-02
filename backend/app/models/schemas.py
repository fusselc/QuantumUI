from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator

EXPERIMENT_SCHEMA_VERSION: Literal["1.1.0"] = "1.1.0"
CodeAuthor = Literal["ai", "user"]


# Pydantic v1 / v2 compatibility helper
class CompatBaseModel(BaseModel):
    def dump_json(self, indent: int | None = None) -> str:
        if hasattr(self, "model_dump_json"):
            return self.model_dump_json(indent=indent)
        return self.json(indent=indent)

    def dump_dict(self) -> dict[str, Any]:
        if hasattr(self, "model_dump"):
            return self.model_dump()
        return self.dict()

    @classmethod
    def load_dict(cls, data: dict[str, Any]) -> Self:
        if hasattr(cls, "model_validate"):
            return cls.model_validate(data)
        return cls.parse_obj(data)

    class Config:
        extra = "ignore"
        use_enum_values = True


class PersistBaseModel(CompatBaseModel):
    """On-disk experiment models reject unknown fields after migration to schema 1.1.0."""

    class Config:
        extra = "forbid"
        use_enum_values = True


class DifficultyLevel(StrEnum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class PrimitiveType(StrEnum):
    SAMPLER = "Sampler"
    ESTIMATOR = "Estimator"


class ExecutionStatus(StrEnum):
    DRAFT = "Draft"
    VALIDATING = "Validating"
    READY = "Ready"
    RUNNING_SIMULATOR = "Running (Simulator)"
    RUNNING_HARDWARE = "Running (Hardware)"
    COMPLETE = "Complete"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


class ExplanationByLevel(PersistBaseModel):
    beginner: str = Field(..., description="Intuitive, jargon-free explanation for beginners.")
    intermediate: str = Field(..., description="Statevector, amplitude, and wave-function explanation.")
    technical: str = Field(..., description="Formal quantum mechanics notation, operators, and density matrices.")


class Template(CompatBaseModel):
    template_id: str = Field(..., description="Unique slug for the template.")
    name: str = Field(..., description="Human-readable title.")
    description: str = Field(..., description="Short single-sentence overview.")
    difficulty: DifficultyLevel = Field(default=DifficultyLevel.BEGINNER)
    category: str = Field(..., description="Foundations, Protocols, or Applications.")
    prompt_text: str = Field(..., description="Natural language starter prompt.")
    suggestion_chips: list[str] = Field(default_factory=list)
    qiskit_code: str = Field(..., description="Verified Qiskit circuit code.")
    circuit_description: str = Field(..., description="Text-alternative operational breakdown.")
    explanation_by_level: ExplanationByLevel


class ValidationReport(PersistBaseModel):
    is_valid: bool = Field(..., description="True if code passes syntax, AST import, and safety policy checks.")
    syntax_passed: bool = Field(..., description="Syntax valid Python.")
    imports_passed: bool = Field(..., description="No unauthorized modules imported.")
    safety_passed: bool = Field(..., description="No cryptographic attacks or blocked patterns detected.")
    circuit_valid: bool = Field(..., description="Valid Qiskit circuit construction.")
    errors: list[str] = Field(default_factory=list)
    unauthorized_imports: list[str] = Field(default_factory=list)
    blocked_keywords: list[str] = Field(default_factory=list)


class TranspilerSettings(PersistBaseModel):
    optimization_level: int = Field(default=1, ge=0, le=3)
    coupling_map: list[list[int]] | None = None
    basis_gates: list[str] | None = None


class ExecutionConfig(PersistBaseModel):
    primitive_type: PrimitiveType = Field(default=PrimitiveType.SAMPLER)
    backend_id: str = Field(default="aer_simulator", description="Target backend identifier.")
    shots: int = Field(default=1024, ge=1, le=100000)
    seed_simulator: int | None = Field(
        default=None,
        ge=0,
        le=2147483647,
        description="Optional random seed for reproducible local Aer simulation.",
    )
    mode: str = Field(default="job", description="job, session, or batch")
    transpiler_settings: TranspilerSettings = Field(default_factory=TranspilerSettings)


class NoiseMetadata(PersistBaseModel):
    enabled: bool = Field(default=False, description="True when a non-trivial local Aer NoiseModel was applied.")
    noise_instructions: list[str] = Field(default_factory=list, description="Instructions affected by the NoiseModel.")
    noise_qubits: list[int] = Field(
        default_factory=list, description="Specific qubits targeted by local errors, if any."
    )
    basis_gates: list[str] = Field(default_factory=list, description="Noise model basis gates.")
    summary: str = Field(
        default="Ideal noiseless local Aer simulation.",
        description="Plain-English summary of active noise model.",
    )


class ExecutionResult(PersistBaseModel):
    raw_result: dict[str, int] | None = Field(
        default=None, description="Measurement outcome counts (e.g. {'00': 512, '11': 512})."
    )
    backend_metadata: dict[str, Any] = Field(default_factory=dict)
    noise_metadata: NoiseMetadata = Field(default_factory=NoiseMetadata)
    status: ExecutionStatus = Field(default=ExecutionStatus.DRAFT)
    error_message: str | None = None
    execution_time_ms: float | None = None
    timestamps: dict[str, str] = Field(default_factory=dict)


class CodeVersionEntry(PersistBaseModel):
    version: int = Field(..., ge=1, description="1-based immutable code version index.")
    code: str = Field(..., description="Qiskit source recorded for this version.")
    author: CodeAuthor = Field(..., description="'ai' or 'user' provenance of this code version.")
    timestamp: str = Field(..., description="UTC timestamp when this version was recorded.")


class ExecutionRunRecord(PersistBaseModel):
    run_id: str = Field(..., description="Unique identifier for this completed simulator run.")
    run_number: int = Field(..., ge=1, description="1-based run index within this experiment.")
    code_version: int = Field(..., ge=1, description="Code version number from code_version_history.")
    author: CodeAuthor = Field(default="ai", description="'ai' or 'user' provenance of executed code.")
    shots: int = Field(..., ge=1)
    seed_simulator: int | None = None
    raw_result: dict[str, int] = Field(default_factory=dict)
    noise_metadata: NoiseMetadata = Field(default_factory=NoiseMetadata)
    backend_metadata: dict[str, Any] = Field(default_factory=dict)
    execution_time_ms: float | None = None
    completed_at: str
    prompt_text: str = Field(default="", description="Prompt snapshot recorded with this run.")
    backend_id: str = Field(default="aer_simulator", description="Backend identifier snapshot for this run.")
    consent_private: bool = Field(
        default=True,
        description="Derived private-sharing snapshot at run time. True when no channel flag is set.",
    )
    hardware_confirmed: bool = Field(
        default=False,
        description="Hardware confirmation snapshot. Always false in the local simulator lab.",
    )


class SharingState(PersistBaseModel):
    private: bool = Field(default=True, description="Derived: true only when every sharing channel flag is false.")
    repository: bool = Field(default=False)
    dataset: bool = Field(default=False)
    social: bool = Field(default=False)
    research_package: bool = Field(default=False)
    consent_timestamps: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def derive_private_from_channel_flags(self) -> Self:
        self.private = not (self.repository or self.dataset or self.social or self.research_package)
        return self


class CircuitOperation(PersistBaseModel):
    name: str
    label: str
    qubits: list[int] = Field(default_factory=list)
    clbits: list[int] = Field(default_factory=list)
    parameters: list[str] = Field(default_factory=list)
    summary: str


class Provenance(PersistBaseModel):
    qiskit_version: str = Field(default="unknown")
    qiskit_aer_version: str = Field(default="unknown")
    adapter_used: str = Field(default="offline_generator")
    schema_version: str = Field(default=EXPERIMENT_SCHEMA_VERSION)
    hardware_confirmed: bool = Field(default=False)


class ExperimentRecord(PersistBaseModel):
    schema_version: Literal["1.1.0"] = Field(
        default=EXPERIMENT_SCHEMA_VERSION,
        description="Canonical experiment record schema version.",
    )
    experiment_id: UUID = Field(default_factory=uuid4)
    owner_id: str = Field(default="anonymous_local")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    prompt_text: str = Field(..., description="User's natural-language prompt.")
    template_id: str | None = None
    generated_code: str = Field(..., description="Qiskit circuit code generated by AI.")
    user_edited_code: str | None = None
    code_version_history: list[CodeVersionEntry] = Field(default_factory=list)
    circuit_description: str | None = None
    circuit_operations: list[CircuitOperation] = Field(default_factory=list)
    circuit_source_code: str | None = None
    validation_report: ValidationReport | None = None
    execution_config: ExecutionConfig = Field(default_factory=ExecutionConfig)
    execution_result: ExecutionResult = Field(default_factory=ExecutionResult)
    execution_history: list[ExecutionRunRecord] = Field(default_factory=list)
    explanation_by_level: ExplanationByLevel | None = None
    sharing_state: SharingState = Field(default_factory=SharingState)
    provenance: Provenance = Field(default_factory=Provenance)

    @property
    def current_code(self) -> str:
        """The code in the editor. An emptied editor stays empty instead of reverting."""
        return self.generated_code if self.user_edited_code is None else self.user_edited_code

    @model_validator(mode="after")
    def sync_schema_version_and_privacy(self) -> Self:
        self.schema_version = EXPERIMENT_SCHEMA_VERSION
        self.provenance.schema_version = EXPERIMENT_SCHEMA_VERSION
        self.sharing_state.private = not (
            self.sharing_state.repository
            or self.sharing_state.dataset
            or self.sharing_state.social
            or self.sharing_state.research_package
        )
        return self


# Request & Response API DTOs
# Limits on new requests only, so saved experiments with longer text still open.
MAX_PROMPT_CHARACTERS = 2_000
MAX_CODE_CHARACTERS = 20_000


class CreateExperimentRequest(CompatBaseModel):
    prompt_text: str | None = Field(default=None, max_length=MAX_PROMPT_CHARACTERS)
    template_id: str | None = None


class GenerateRequest(CompatBaseModel):
    prompt_text: str | None = Field(default=None, max_length=MAX_PROMPT_CHARACTERS)
    model_adapter: str | None = None


class ValidateCodeRequest(CompatBaseModel):
    code: str = Field(..., max_length=MAX_CODE_CHARACTERS, description="Python Qiskit code to validate.")


class ExecuteExperimentRequest(CompatBaseModel):
    execution_config: ExecutionConfig | None = None
    code: str | None = Field(
        default=None, max_length=MAX_CODE_CHARACTERS, description="Circuit code currently shown in the editor."
    )
    hardware_confirmation_token: str | None = None


class UpdateSharingRequest(CompatBaseModel):
    repository: bool | None = None
    dataset: bool | None = None
    social: bool | None = None
    research_package: bool | None = None


class ProblemDetails(CompatBaseModel):
    type: str = Field(default="about:blank")
    title: str
    status: int
    detail: str
    instance: str | None = None
