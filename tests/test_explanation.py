import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.models.schemas import ExecutionResult, ExecutionStatus, NoiseMetadata
from app.services.explanation import ExplanationService
from app.services.generation import GHZ_CODE, written_explanation
from app.services.templates import list_templates

EDITED = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n"
LEVELS = ("beginner", "intermediate", "technical")
KNOWN = [*(template.qiskit_code for template in list_templates()), GHZ_CODE]


def complete(noisy: bool = False) -> ExecutionResult:
    return ExecutionResult(
        raw_result={"1": 1024},
        status=ExecutionStatus.COMPLETE,
        noise_metadata=NoiseMetadata(enabled=noisy, noise_instructions=["x"] if noisy else []),
    )


@pytest.mark.parametrize("code", KNOWN)
def test_known_code_keeps_its_written_explanation_after_a_run(code):
    written = written_explanation(code)
    assert written is not None
    assert ExplanationService.before_run(code) == written
    after = ExplanationService.generate_explanation(code, complete())
    for level in LEVELS:
        assert getattr(after, level).startswith(getattr(written, level))
        assert "1024" in getattr(after, level)


def test_edited_code_gets_no_written_explanation():
    assert written_explanation(EDITED) is None
    for level in LEVELS:
        assert getattr(ExplanationService.before_run(EDITED), level) == (
            "You edited this circuit, so QuantumUI has no written explanation for it. Run it to see what it does."
        )


@pytest.mark.parametrize("noisy", [False, True])
def test_edited_run_states_only_facts(noisy):
    after = ExplanationService.generate_explanation(EDITED, complete(noisy))
    text = " ".join(getattr(after, level) for level in LEVELS).lower()
    assert "local qiskit aer" in after.beginner.lower()
    assert ("noisemodel" in text) is noisy
    for banned in ("superposition", "entangle", "confirm", "prove", "conforms", "these counts differ"):
        assert banned not in text


def test_catalog_text_makes_no_false_claims():
    text = " ".join(
        template.description + " ".join(getattr(template.explanation_by_level, level) for level in LEVELS)
        for template in list_templates()
    )
    assert "true quantum randomness" not in text
    assert "equal eigenvalues" not in text
