from typing import Any, Dict
from unittest.mock import patch

import pytest

from app.services.execution import ExecutionService
from tests.evals.runner import (
    CATEGORY_ORDER,
    evaluate_case,
    format_eval_summary,
    load_golden_cases,
    run_golden_eval_suite,
)

GOLDEN_CASES = load_golden_cases()


def test_golden_dataset_covers_all_required_categories():
    categories = {case["category"] for case in GOLDEN_CASES}
    assert set(CATEGORY_ORDER).issubset(categories)
    assert len(GOLDEN_CASES) >= 20


@pytest.mark.parametrize("case", GOLDEN_CASES, ids=lambda c: str(c["id"]))
def test_golden_eval_case(case: Dict[str, Any]):
    category = str(case["category"])
    if category in ("unmatched", "refusal"):
        with patch.object(ExecutionService, "execute", wraps=ExecutionService.execute) as spy:
            outcome = evaluate_case(case)
            assert outcome.passed, f"{outcome.case_id} failed: {outcome.failure_reason}"
            assert spy.call_count == 0, f"{outcome.case_id} must not execute any code"
    else:
        outcome = evaluate_case(case)
        assert outcome.passed, f"{outcome.case_id} failed: {outcome.failure_reason}"


def test_golden_eval_summary_report():
    outcomes, elapsed_s = run_golden_eval_suite(GOLDEN_CASES)
    assert len(outcomes) == len(GOLDEN_CASES)
    assert all(outcome.passed for outcome in outcomes)

    report = format_eval_summary(outcomes, elapsed_s)
    for category in CATEGORY_ORDER:
        assert category in report
    assert "failed=0" in report
