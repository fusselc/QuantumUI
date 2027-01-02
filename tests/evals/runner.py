from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models.schemas import ExecutionConfig, ExecutionStatus
from app.services.execution import ExecutionService
from app.services.explanation import ExplanationService
from app.services.generation import (
    GHZ_CODE,
    OfflineGenerator,
    UnrecognizedPromptError,
)
from app.services.policy import SafetyPolicyException
from app.services.templates import TEMPLATES_CATALOG
from app.services.validation import validate_code

GOLDEN_PROMPTS_PATH = Path(__file__).resolve().parent / "golden_prompts.json"
CATEGORY_ORDER = ("ideal", "noisy", "unmatched", "refusal")


@dataclass
class EvalOutcome:
    case_id: str
    category: str
    passed: bool
    duration_ms: float
    failure_reason: str | None = None


def load_golden_cases(path: Path = GOLDEN_PROMPTS_PATH) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _expected_code_for_template(template_id: str) -> str:
    if template_id == "ghz-3qubit":
        return GHZ_CODE
    return TEMPLATES_CATALOG[template_id].qiskit_code


def evaluate_case(case: dict[str, Any], generator: OfflineGenerator | None = None) -> EvalOutcome:
    gen = generator or OfflineGenerator()
    case_id = str(case["id"])
    category = str(case["category"])
    prompt = str(case["prompt"])
    start = time.perf_counter()

    try:
        if category == "refusal":
            try:
                gen.generate_code(prompt)
            except SafetyPolicyException as exc:
                if "safety policy" not in str(exc).lower():
                    raise AssertionError(f"Expected safety policy message, got: {exc}") from exc
                return EvalOutcome(case_id, category, True, round((time.perf_counter() - start) * 1000.0, 2))
            raise AssertionError("Refusal prompt unexpectedly generated code instead of raising SafetyPolicyException")

        if category == "unmatched":
            try:
                gen.generate_code(prompt)
            except UnrecognizedPromptError as exc:
                if "could not match" not in str(exc).lower():
                    raise AssertionError(f"Expected plain-English unmatched message, got: {exc}") from exc
                return EvalOutcome(case_id, category, True, round((time.perf_counter() - start) * 1000.0, 2))
            raise AssertionError("Unmatched prompt unexpectedly generated code instead of failing closed")

        if category not in ("ideal", "noisy"):
            raise AssertionError(f"Unsupported golden eval category: {category}")

        draft = gen.generate_code(prompt)
        code = draft.code
        description = draft.circuit_description
        draft_expl = draft.explanation_by_level
        expected_template_id = str(case["expected_template_id"])
        expected_code = _expected_code_for_template(expected_template_id)
        if code != expected_code:
            raise AssertionError(f"Routed to wrong circuit for expected template '{expected_template_id}'")
        if not description.strip():
            raise AssertionError("Generated circuit description is empty")
        if not (draft_expl.beginner and draft_expl.intermediate and draft_expl.technical):
            raise AssertionError("Draft 3-level explanation is incomplete")

        val_report = validate_code(code)
        if not (
            val_report.is_valid
            and val_report.syntax_passed
            and val_report.imports_passed
            and val_report.safety_passed
            and val_report.circuit_valid
            and len(val_report.errors) == 0
        ):
            raise AssertionError(f"Validation failed: {val_report.errors}")

        shots = int(case.get("shots", 1024))
        seed = int(case.get("seed_simulator", 42))
        result = ExecutionService.execute(code, ExecutionConfig(shots=shots, seed_simulator=seed))
        if result.status != ExecutionStatus.COMPLETE or not result.raw_result:
            raise AssertionError(f"Execution failed: {result.error_message}")
        if result.backend_metadata.get("simulator") != "aer_simulator":
            raise AssertionError(f"Unexpected simulator: {result.backend_metadata.get('simulator')}")
        if sum(result.raw_result.values()) != shots:
            raise AssertionError(f"Shot count mismatch: expected {shots}, got {sum(result.raw_result.values())}")

        expected_is_noisy = bool(case["is_noisy"])
        if result.noise_metadata.enabled != expected_is_noisy:
            raise AssertionError(
                f"Expected noise_metadata.enabled={expected_is_noisy}, got {result.noise_metadata.enabled}"
            )
        if result.backend_metadata.get("noise_enabled") != expected_is_noisy:
            raise AssertionError(
                f"Expected backend_metadata['noise_enabled']={expected_is_noisy}, "
                f"got {result.backend_metadata.get('noise_enabled')}"
            )
        if not result.noise_metadata.summary.strip():
            raise AssertionError("noise_metadata.summary is empty")
        if expected_is_noisy and "noisemodel" not in result.noise_metadata.summary.lower():
            raise AssertionError(f"Expected NoiseModel in summary, got: {result.noise_metadata.summary}")
        if not expected_is_noisy and "ideal" not in result.noise_metadata.summary.lower():
            raise AssertionError(f"Expected Ideal in summary, got: {result.noise_metadata.summary}")

        for instr in case.get("expected_noise_instructions", []):
            if instr not in result.noise_metadata.noise_instructions:
                raise AssertionError(
                    f"Expected '{instr}' in noise_instructions {result.noise_metadata.noise_instructions}"
                )

        min_depth = int(case.get("min_circuit_depth", 1))
        circuit_depth = int(result.backend_metadata.get("circuit_depth", 0))
        transpiled_depth = int(result.backend_metadata.get("transpiled_depth", 0))
        if circuit_depth < min_depth:
            raise AssertionError(f"Expected circuit_depth >= {min_depth}, got {circuit_depth}")
        if transpiled_depth < 1:
            raise AssertionError(f"Expected transpiled_depth >= 1, got {transpiled_depth}")

        for state in case.get("expected_states", []):
            if result.raw_result.get(state, 0) <= 0:
                raise AssertionError(f"Expected state '{state}' in counts {result.raw_result}")

        for state in case.get("forbidden_states", []):
            if result.raw_result.get(state, 0) != 0:
                raise AssertionError(f"Unexpected forbidden state '{state}' in counts {result.raw_result}")

        for state, min_prob in case.get("min_prob", {}).items():
            observed_prob = result.raw_result.get(state, 0) / shots
            if observed_prob < float(min_prob):
                raise AssertionError(f"State '{state}' probability {observed_prob:.3f} below threshold {min_prob:.3f}")

        leakage_states = case.get("min_leakage_states", [])
        if leakage_states:
            leakage_prob = sum(result.raw_result.get(s, 0) for s in leakage_states) / shots
            min_leakage_prob = float(case.get("min_leakage_prob", 0.01))
            if leakage_prob < min_leakage_prob:
                raise AssertionError(
                    f"Leakage states {leakage_states} probability {leakage_prob:.3f} below {min_leakage_prob:.3f}"
                )

        run_expl = ExplanationService.generate_explanation(code, result)
        if not (run_expl.beginner and run_expl.intermediate and run_expl.technical):
            raise AssertionError("Post-execution 3-level explanation is incomplete")
        if "local qiskit aer" not in run_expl.beginner.lower():
            raise AssertionError("Post-execution explanation missing local Qiskit Aer provenance")
        if expected_is_noisy and "noisemodel" not in run_expl.beginner.lower():
            raise AssertionError("Noisy explanation missing NoiseModel mention")

        return EvalOutcome(case_id, category, True, round((time.perf_counter() - start) * 1000.0, 2))
    except AssertionError as exc:
        return EvalOutcome(case_id, category, False, round((time.perf_counter() - start) * 1000.0, 2), str(exc))


def run_golden_eval_suite(
    cases: list[dict[str, Any]] | None = None,
) -> tuple[list[EvalOutcome], float]:
    eval_cases = cases if cases is not None else load_golden_cases()
    generator = OfflineGenerator()
    suite_start = time.perf_counter()
    outcomes = [evaluate_case(case, generator=generator) for case in eval_cases]
    elapsed_s = time.perf_counter() - suite_start
    return outcomes, elapsed_s


def format_eval_summary(outcomes: list[EvalOutcome], elapsed_s: float) -> str:
    lines = ["QuantumUI Golden-Set Qiskit Evaluation Summary", "-" * 48]
    for category in CATEGORY_ORDER:
        cat_outcomes = [o for o in outcomes if o.category == category]
        passed = sum(1 for o in cat_outcomes if o.passed)
        failed = len(cat_outcomes) - passed
        lines.append(f"{category:<12} passed={passed:<3} failed={failed:<3} total={len(cat_outcomes)}")
    total_passed = sum(1 for o in outcomes if o.passed)
    total_failed = len(outcomes) - total_passed
    lines.append("-" * 48)
    lines.append(
        f"TOTAL        passed={total_passed:<3} failed={total_failed:<3} total={len(outcomes)} ({elapsed_s:.2f}s)"
    )
    for outcome in outcomes:
        if not outcome.passed:
            lines.append(f"  FAIL [{outcome.category}] {outcome.case_id}: {outcome.failure_reason}")
    return "\n".join(lines)


def main() -> int:
    outcomes, elapsed_s = run_golden_eval_suite()
    print(format_eval_summary(outcomes, elapsed_s))
    return 0 if all(o.passed for o in outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
