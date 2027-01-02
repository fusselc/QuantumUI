from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import JSONResponse

from app.models.schemas import (
    CircuitOperation,
    CodeAuthor,
    CodeVersionEntry,
    CreateExperimentRequest,
    ExecuteExperimentRequest,
    ExecutionRunRecord,
    ExecutionStatus,
    ExperimentRecord,
    ExplanationByLevel,
    GenerateRequest,
    Provenance,
    Template,
    UpdateSharingRequest,
    ValidateCodeRequest,
)
from app.services.adapters import AdapterUnavailableError
from app.services.execution import CircuitBuildError, describe_circuit_code, package_version
from app.services.explanation import ExplanationService
from app.services.export import ExportService
from app.services.generation import (
    UnrecognizedPromptError,
    matched_experiment_id,
)
from app.services.policy import SafetyPolicyException
from app.services.registry import get_execution_provider, get_generation_adapter, list_execution_providers
from app.services.sandbox_contract import SandboxCircuitView
from app.services.schema_migrate import ExperimentRecordLoadError, UnsupportedExperimentSchemaError
from app.services.store import ExperimentStore
from app.services.templates import get_template, list_templates
from app.services.validation import validate_code

router = APIRouter(prefix="/v1")
store = ExperimentStore()
SIMULATOR_ID = "aer_simulator"


def installed_provenance(adapter_used: str = "offline_generator") -> Provenance:
    return Provenance(
        qiskit_version=package_version("qiskit"),
        qiskit_aer_version=package_version("qiskit-aer"),
        adapter_used=adapter_used,
        schema_version="1.1.0",
        hardware_confirmed=False,
    )


def remember_code_version(record: ExperimentRecord, code: str, author: CodeAuthor) -> None:
    latest = record.code_version_history[-1].code if record.code_version_history else None
    if latest == code:
        return
    record.code_version_history.append(
        CodeVersionEntry(
            version=len(record.code_version_history) + 1,
            code=code,
            author=author,
            timestamp=datetime.now(UTC).isoformat(),
        )
    )


def _resolve_code_version(record: ExperimentRecord, code: str, fallback_author: CodeAuthor) -> tuple[int, CodeAuthor]:
    for entry in reversed(record.code_version_history):
        if entry.code == code:
            return entry.version, entry.author
    return max(len(record.code_version_history), 1), fallback_author


def explain_current_code(record: ExperimentRecord, code: str) -> ExplanationByLevel:
    """Include the counts when the last finished run used exactly this code."""
    result = record.execution_result
    version = result.backend_metadata.get("code_version")
    ran = next((entry.code for entry in record.code_version_history if entry.version == version), None)
    if result.status == ExecutionStatus.COMPLETE and ran == code:
        return ExplanationService.generate_explanation(code, result)
    return ExplanationService.before_run(code)


def apply_circuit_view(
    record: ExperimentRecord,
    code: str,
    circuit_view: SandboxCircuitView | None = None,
) -> None:
    report = record.validation_report
    if report is not None and not report.is_valid:
        record.circuit_operations = []
        record.circuit_source_code = code
        record.circuit_description = "This code did not build a circuit. " + "; ".join(report.errors)
        return
    if circuit_view is not None:
        record.circuit_description = circuit_view.description
        record.circuit_operations = [
            CircuitOperation(
                name=op.name,
                label=op.label,
                qubits=list(op.qubits),
                clbits=list(op.clbits),
                parameters=list(op.parameters),
                summary=op.summary,
            )
            for op in circuit_view.operations
        ]
        record.circuit_source_code = code
        return
    try:
        description, operations = describe_circuit_code(code)
    except CircuitBuildError as exc:
        record.circuit_operations = []
        record.circuit_source_code = code
        record.circuit_description = str(exc)
        return
    record.circuit_description = description
    record.circuit_operations = operations
    record.circuit_source_code = code


# RFC 9457 Problem Details Exception Helper
def make_problem_exception(
    status_code: int,
    title: str,
    detail: str,
    problem_type: str = "about:blank",
) -> HTTPException:
    return HTTPException(
        status_code=status_code, detail={"type": problem_type, "title": title, "status": status_code, "detail": detail}
    )


def require_experiment(experiment_id: UUID) -> ExperimentRecord:
    try:
        record = store.get(experiment_id)
    except UnsupportedExperimentSchemaError as exc:
        raise make_problem_exception(
            status_code=409,
            title="Unsupported Experiment Schema",
            detail=(
                f"Experiment {experiment_id} uses a schema version this QuantumUI release cannot read. "
                "The saved file was left unchanged."
            ),
            problem_type="https://quantumui.org/errors/unsupported-experiment-schema",
        ) from exc
    except ExperimentRecordLoadError as exc:
        raise make_problem_exception(
            status_code=422,
            title="Experiment Record Unreadable",
            detail=(f"Experiment {experiment_id} could not be read. The saved file is incomplete or damaged."),
            problem_type="https://quantumui.org/errors/experiment-record-unreadable",
        ) from exc
    if not record:
        raise make_problem_exception(
            status_code=404,
            title="Experiment Not Found",
            detail=f"No experiment record found with ID {experiment_id}",
        )
    return record


@router.get("/templates", response_model=list[Template])
def get_all_templates() -> list[Template]:
    return list_templates()


@router.get("/templates/{template_id}", response_model=Template)
def get_single_template(template_id: str) -> Template:
    t = get_template(template_id)
    if not t:
        raise make_problem_exception(
            status_code=404,
            title="Template Not Found",
            detail=f"Template '{template_id}' was not found in the catalog.",
        )
    return t


@router.post("/experiments", response_model=ExperimentRecord, status_code=status.HTTP_201_CREATED)
def create_experiment(req: CreateExperimentRequest) -> ExperimentRecord:
    adapter = get_generation_adapter("offline_generator")

    # 1. If created from template
    circuit_view: SandboxCircuitView | None = None
    adapter_used = adapter.adapter_id
    if req.template_id:
        t = get_template(req.template_id)
        if not t:
            raise make_problem_exception(
                status_code=404, title="Template Not Found", detail=f"Template '{req.template_id}' not found."
            )
        prompt = req.prompt_text or t.prompt_text
        code = t.qiskit_code
    elif req.prompt_text:
        prompt = req.prompt_text
        try:
            draft = adapter.generate_code(prompt)
            code = draft.code
            circuit_view = draft.circuit_view
            adapter_used = draft.adapter_id
        except SafetyPolicyException as e:
            raise make_problem_exception(
                status_code=400,
                title="Safety Policy Rejection",
                detail=str(e),
                problem_type="https://quantumui.org/errors/safety-policy-violation",
            ) from e
        except UnrecognizedPromptError as e:
            raise make_problem_exception(
                status_code=400,
                title="Unrecognized Experiment",
                detail=str(e),
            ) from e
        except AdapterUnavailableError as e:
            raise make_problem_exception(
                status_code=400,
                title="Model Adapter Unavailable",
                detail=str(e),
            ) from e
    else:
        raise make_problem_exception(
            status_code=400, title="Invalid Request", detail="Either prompt_text or template_id must be provided."
        )

    val_report = validate_code(code)

    record = ExperimentRecord(
        experiment_id=uuid4(),
        prompt_text=prompt,
        template_id=req.template_id or matched_experiment_id(code),
        generated_code=code,
        validation_report=val_report,
        explanation_by_level=ExplanationService.before_run(code),
        provenance=installed_provenance(adapter_used),
        code_version_history=[
            CodeVersionEntry(version=1, code=code, author="ai", timestamp=datetime.now(UTC).isoformat())
        ],
    )
    apply_circuit_view(record, code, circuit_view=circuit_view)
    store.save(record)
    return record


@router.get("/experiments", response_model=list[ExperimentRecord])
def list_experiments(limit: int = Query(default=50, ge=1, le=100)) -> list[ExperimentRecord]:
    return store.list_all(limit=limit)


@router.get("/experiments/{experiment_id}", response_model=ExperimentRecord)
def get_experiment(experiment_id: UUID) -> ExperimentRecord:
    return require_experiment(experiment_id)


@router.post("/experiments/{experiment_id}/generate", response_model=ExperimentRecord)
def regenerate_code(experiment_id: UUID, req: GenerateRequest | None = None) -> ExperimentRecord:
    record = require_experiment(experiment_id)

    prompt = (req and req.prompt_text) or record.prompt_text
    adapter_name = (req and req.model_adapter) or "offline_generator"
    try:
        adapter = get_generation_adapter(adapter_name)
        draft = adapter.generate_code(prompt)
        code = draft.code
        circuit_view = draft.circuit_view
    except SafetyPolicyException as e:
        raise make_problem_exception(400, "Safety Policy Rejection", str(e)) from e
    except UnrecognizedPromptError as e:
        raise make_problem_exception(400, "Unrecognized Experiment", str(e)) from e
    except AdapterUnavailableError as e:
        raise make_problem_exception(400, "Model Adapter Unavailable", str(e)) from e

    val_report = validate_code(code)

    record.prompt_text = prompt
    record.template_id = matched_experiment_id(code)
    record.generated_code = code
    record.user_edited_code = None
    record.validation_report = val_report
    record.explanation_by_level = explain_current_code(record, code)
    record.provenance = installed_provenance(draft.adapter_id)
    record.updated_at = datetime.now(UTC)
    remember_code_version(record, code, "ai")
    apply_circuit_view(record, code, circuit_view=circuit_view)

    store.save(record)
    return record


@router.post("/experiments/{experiment_id}/validate", response_model=ExperimentRecord)
def validate_user_code(experiment_id: UUID, req: ValidateCodeRequest) -> ExperimentRecord:
    record = require_experiment(experiment_id)

    report = validate_code(req.code)
    record.user_edited_code = req.code
    record.validation_report = report
    record.explanation_by_level = explain_current_code(record, req.code)
    record.updated_at = datetime.now(UTC)
    remember_code_version(record, req.code, "user")
    apply_circuit_view(record, req.code)

    store.save(record)
    return record


@router.post("/experiments/{experiment_id}/execute", response_model=ExperimentRecord)
def execute_experiment(
    experiment_id: UUID,
    req: ExecuteExperimentRequest | None = None,
) -> ExperimentRecord:
    record = require_experiment(experiment_id)

    if req and req.execution_config:
        record.execution_config = req.execution_config

    if req and req.code is not None:
        code_to_run = req.code
    else:
        code_to_run = record.current_code

    if record.execution_config.backend_id != SIMULATOR_ID:
        raise make_problem_exception(
            status_code=400,
            title="Hardware Not Available",
            detail="Hardware is not available in this version. Runs stay on the local simulator.",
        )

    author: CodeAuthor = "user" if code_to_run != record.generated_code else "ai"
    remember_code_version(record, code_to_run, author)
    record.user_edited_code = code_to_run if code_to_run != record.generated_code else None

    report = validate_code(code_to_run)
    record.validation_report = report

    result, circuit_view = get_execution_provider().execute_with_view(
        code_str=code_to_run,
        config=record.execution_config,
    )

    # Recorded for failed runs too, so the page can tell when a result is older than the code.
    code_version, version_author = _resolve_code_version(record, code_to_run, author)
    result.backend_metadata["code_version"] = code_version
    record.execution_result = result
    record.updated_at = datetime.now(UTC)
    if circuit_view is not None or not report.is_valid:
        apply_circuit_view(record, code_to_run, circuit_view=circuit_view)
    elif result.status == ExecutionStatus.FAILED:
        record.circuit_operations = []
        record.circuit_source_code = code_to_run
        record.circuit_description = result.error_message or "The circuit did not run in the local simulator."
    else:
        apply_circuit_view(record, code_to_run)

    if result.status == ExecutionStatus.COMPLETE:
        if result.raw_result is not None:
            completed_at = result.timestamps.get("completed_at") or datetime.now(UTC).isoformat()
            record.execution_history.append(
                ExecutionRunRecord(
                    run_id=str(uuid4()),
                    run_number=len(record.execution_history) + 1,
                    code_version=code_version,
                    author=version_author,
                    shots=record.execution_config.shots,
                    seed_simulator=record.execution_config.seed_simulator,
                    raw_result=dict(result.raw_result),
                    noise_metadata=result.noise_metadata,
                    backend_metadata=dict(result.backend_metadata),
                    execution_time_ms=result.execution_time_ms,
                    completed_at=completed_at,
                    prompt_text=record.prompt_text,
                    backend_id=record.execution_config.backend_id,
                    consent_private=record.sharing_state.private,
                    hardware_confirmed=False,
                )
            )
        record.explanation_by_level = ExplanationService.generate_explanation(code_to_run, result)
    else:
        record.explanation_by_level = ExplanationService.before_run(code_to_run)

    store.save(record)
    return record


@router.post("/experiments/{experiment_id}/sharing", response_model=ExperimentRecord)
def update_sharing_consent(experiment_id: UUID, req: UpdateSharingRequest) -> ExperimentRecord:
    record = require_experiment(experiment_id)

    publication_requested = any(
        flag is True for flag in (req.repository, req.dataset, req.social, req.research_package)
    )
    if publication_requested:
        raise make_problem_exception(
            status_code=400,
            title="Publishing Not Available",
            detail=(
                "Publishing to a repository, dataset, social post, or research package is not available "
                "in this version. Experiments stay on this machine. Download a notebook if you want a copy."
            ),
        )

    return record


@router.get("/experiments/{experiment_id}/export/notebook")
def export_notebook(experiment_id: UUID) -> JSONResponse:
    record = require_experiment(experiment_id)

    notebook_data = ExportService.to_jupyter_notebook(record)
    return JSONResponse(
        content=notebook_data,
        headers={"Content-Disposition": f"attachment; filename=quantumui_exp_{experiment_id}.ipynb"},
    )


@router.get("/experiments/{experiment_id}/export/colab")
def export_colab_link(experiment_id: UUID) -> None:
    require_experiment(experiment_id)

    raise make_problem_exception(
        status_code=400,
        title="Colab Launch Not Available",
        detail=(
            "This version does not open the experiment in Google Colab. "
            "Download the notebook and upload that file to Colab."
        ),
    )


@router.get("/providers")
def list_providers() -> list[dict[str, Any]]:
    return [provider.to_provider_info() for provider in list_execution_providers()]
