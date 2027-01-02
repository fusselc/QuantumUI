# Truthful First Experiment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything on screen is true of the code on screen, and every control offered works.

**Architecture:** The backend records which code version each run used and picks explanations by exact code match; the frontend derives "stale" from that record. Prompt rules live in one new pure module called after a template match. No record schema change.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic 2, pytest; React 18, TypeScript, Vitest, Testing Library, axe.

**Spec:** `docs/superpowers/specs/2027-01-02-truthful-first-experiment-design.md`

## Global Constraints

- Experiment record schema stays `1.1.0`; `experiment_record.v1.1.0.schema.json` is unchanged.
- No new dependencies. No hardware, hosted model or sharing features.
- All existing supported prompts and the 28 golden cases keep passing. Never skip or weaken a test to get green.
- Coverage floor 83%; `ruff check`, `ruff format --check`, `mypy backend`, `npm run lint`, `npm run build` stay clean; axe checks pass.
- New CSS class names must exist in `frontend/src/styles/` (`styles.test.ts` enforces this). Reuse `notice notice-warning`, `text-small`, `text-warning`, `empty-note`.
- User-facing text: second person, plain English, no blame, never "confirms" or "proves".
- Branch `claude/gracious-rubin-6rqurv`. Each task commits locally. At the end of a part, squash that part's commits into one (`git reset --soft <commit before the part>`, then commit) and push, giving the three commits the spec promises.

## Review Focus

1. Typing in the code editor while a run is in flight: the edit must not be silently overwritten by the response (Task 6).
2. The backend is not running when the page opens: say so, rather than inviting the user to choose from an empty list (Task 6).
3. Supported prompts that merely resemble a refused one ("the qubit's gate", "0.5 probability", "Hadamard two times", "can reduce"): still work (Task 3).
4. Values written another way ("90 degrees", "-pi/4", "5% error", "10k shots"): refused, not ignored (Task 3).
5. Non-empty code with no `QuantumCircuit`, such as `x = 1`: say what is missing. Today the error list is empty (Task 5).

## Files

| File | Responsibility |
|---|---|
| `backend/app/services/explanation.py` | All explanation text, before and after a run |
| `backend/app/services/generation.py` | Matching; adds `written_explanation` |
| `backend/app/services/prompt_fit.py` (new) | Does a matched circuit honor the prompt? |
| `backend/app/services/templates.py` | Chips; two text corrections |
| `backend/app/services/validation.py`, `export.py`, `backend/app/main.py`, `backend/app/models/schemas.py` | Part 3 fixes |
| `backend/app/api/router.py` | Wiring |
| `frontend/src/utils/experimentState.ts` (new) | `currentCode`, `hasUncheckedEdit`, `resultIsStale` |
| `frontend/src/components/*`, `App.tsx`, `api/client.ts` | Display |

---

## Part 1: Truthful screen

### Task 1: Backend explanations and run version

**Files:**
- Modify: `backend/app/services/explanation.py`, `generation.py`, `templates.py`, `backend/app/api/router.py`, `tests/evals/runner.py`
- Test: `tests/test_explanation.py` (new), `tests/test_api.py`

**Interfaces:**
- Produces:
  - `generation.written_explanation(code: str) -> ExplanationByLevel | None` (exact code match; 8 templates and GHZ)
  - `ExplanationService.before_run(code: str) -> ExplanationByLevel`
  - `ExplanationService.generate_explanation(circuit_code: str, result: ExecutionResult) -> ExplanationByLevel` (replaces the four-argument version; the prompt is no longer quoted because it can misdescribe edited code)
  - `execution_result.backend_metadata["code_version"]: int` on every run, Complete or Failed

- [ ] **Step 1: Write failing tests** in `tests/test_explanation.py`

```python
EDITED = "from qiskit import QuantumCircuit\nqc = QuantumCircuit(1, 1)\nqc.x(0)\nqc.measure(0, 0)\n"
LEVELS = ("beginner", "intermediate", "technical")
KNOWN = [*(t.qiskit_code for t in list_templates()), GHZ_CODE]

def complete(noisy=False):
    return ExecutionResult(raw_result={"1": 1024}, status=ExecutionStatus.COMPLETE,
        noise_metadata=NoiseMetadata(enabled=noisy, noise_instructions=["x"] if noisy else []))

@pytest.mark.parametrize("code", KNOWN)
def test_known_code_keeps_its_written_explanation_after_a_run(code):
    written = written_explanation(code)
    assert ExplanationService.before_run(code) == written
    after = ExplanationService.generate_explanation(code, complete())
    for level in LEVELS:
        assert getattr(after, level).startswith(getattr(written, level))
        assert "1024" in getattr(after, level)

def test_edited_code_gets_no_written_explanation():
    assert written_explanation(EDITED) is None
    for level in LEVELS:
        assert getattr(ExplanationService.before_run(EDITED), level) == (
            "You edited this circuit, so QuantumUI has no written explanation for it. Run it to see what it does.")

@pytest.mark.parametrize("noisy", [False, True])
def test_edited_run_states_only_facts(noisy):
    after = ExplanationService.generate_explanation(EDITED, complete(noisy))
    text = " ".join(getattr(after, level) for level in LEVELS).lower()
    assert "local qiskit aer" in after.beginner.lower()
    assert ("noisemodel" in text) is noisy
    for banned in ("superposition", "entangle", "confirm", "prove", "conforms", "these counts differ"):
        assert banned not in text

def test_catalog_text_makes_no_false_claims():
    text = " ".join(t.description + " ".join(getattr(t.explanation_by_level, x) for x in LEVELS) for t in list_templates())
    assert "true quantum randomness" not in text and "equal eigenvalues" not in text
```

Add to `TestAPI` in `tests/test_api.py` (coin flipper, `EDITED` as the edit):
  - `test_run_records_code_version`: run the original, `code_version == 1`; run `EDITED`, `== 2`; run `"import os"`, status `Failed` and `== 3`.
  - `test_validating_an_edit_drops_the_old_explanation`: run, then validate `EDITED`; beginner text starts "You edited this circuit", and the exported notebook contains neither the coin flipper's beginner text nor `|0>:`.
  - `test_failed_edit_drops_the_old_explanation`: execute `"import os"`; same beginner text.

- [ ] **Step 2: Run** `pytest tests/test_explanation.py tests/test_api.py -q`. Expected: FAIL (import error, then missing `code_version`).

- [ ] **Step 3: Implement.**
  - `generation.py`: move the inline GHZ text to `GHZ_EXPLANATION`; add `written_explanation`. Delete "This matches the quantum probability predicted by your circuit." from `OfflineGenerator.explain_result`.
  - `explanation.py`: run facts per level are the shot count, the outcomes as formatted today, and "ideal, so no hardware noise" or the `NoiseModel` summary with its instructions. After-run text is written text, a space, then facts. Noisy facts say counts "can differ" from ideal. Keep "local Qiskit Aer" and "NoiseModel" in beginner, "NoiseModel" in intermediate and "Kraus" in technical for noisy runs (existing tests). Keep `sigma ~ 1/sqrt(N)` only as the expected size of sampling variation.
  - `router.py`: set `explanation_by_level` from `before_run(code)` in create, regenerate, validate and on a Failed execute; from `generate_explanation` on Complete. Set `code_version` from `_resolve_code_version` before the history entry copies `backend_metadata`.
  - `templates.py`: description ends "using a Hadamard gate. The simulator imitates quantum randomness."; technical ends "with equal probabilities."
  - `tests/evals/runner.py`: call the two-argument `generate_explanation`.

- [ ] **Step 4: Run** `pytest -m "not hardware and not container_integration" -q`, `ruff check backend tests`, `ruff format --check backend tests`, `mypy backend`. Expected: all pass.

- [ ] **Step 5: Commit** `feat: explain the code that actually ran`

### Task 2: Stale results, expectations and download button

**Files:**
- Create: `frontend/src/utils/experimentState.ts`, `frontend/src/utils/__tests__/experimentState.test.ts`
- Modify: `frontend/src/App.tsx`, `components/ResultPanel.tsx`, `components/SharingPanel.tsx`, `STATUS.md`, `docs/16_DECISIONS.md`, `docs/18_CHANGELOG.md`
- Test: `frontend/src/__tests__/App.test.tsx`, `components/__tests__/ResultAndComparison.test.tsx`, `components/__tests__/LocalOnlyScaffolding.test.tsx`

**Interfaces:**
- Consumes: `backend_metadata.code_version` (Task 1).
- Produces:
  - `currentCode(e: ExperimentRecord): string` is `user_edited_code ?? generated_code`; use it everywhere `App.tsx` has `||`.
  - `hasUncheckedEdit(e): boolean`: `circuit_source_code` is not null or undefined, and differs from `currentCode(e)`. Replaces `circuitIsStale`.
  - `resultIsStale(e): boolean`: the run's version in `code_version_history` holds different code from `currentCode(e)`; false when nothing has run.
  - `ResultPanel` gains optional `isStale?: boolean`; `SharingPanel` gains optional `hasUncheckedEdit?: boolean`.

- [ ] **Step 1: Write failing tests**
  - `experimentState.test.ts`: `resultIsStale` is false with no run, true after an edit, **false again when the text is changed back to the code that ran**, and true after validating the edit (history has v2, run used v1). `currentCode` returns `''` for `user_edited_code: ''`, and `generated_code` for `null`.
  - `ResultPanel`:
    - with `isStale` and a result: histogram present; a `role="status"` region that existed before the rerender contains "These results are from before your edit. Run again to update them."; no explanation text.
    - with `isStale` and a Failed result: no `alert`.
    - with no result and an explanation: "What to expect" and the beginner text; level buttons switch it.
    - with a result: heading "What this means"; "AI Explanation Layer" absent.
    - axe passes for stale and expectation states.
  - `SharingPanel` with `hasUncheckedEdit`: button disabled, described by "Validate or run your edit to include it."; enabled without it.
  - `App`: given a Complete record whose run used v1, typing in the editor changes the badge to `Status: Draft`, shows the stale notice and disables the download button.

- [ ] **Step 2: Run** `cd frontend && npm test`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.** `ResultPanel` keeps one outer element with an always-mounted status region, so screen readers announce the notice. `App` passes `explanation={undefined}` when `hasUncheckedEdit` is true, or when a stale result with counts is showing. Badge status is `Draft` when stale.

- [ ] **Step 4: Run** `npm test && npm run lint && npm run build`. Expected: all pass.

- [ ] **Step 5: Document.** Add `DEC-012` (explanations follow exact code; edited code gets run facts only; results are marked stale by code version). Update the changelog and `STATUS.md`.

- [ ] **Step 6: Commit, squash Part 1, push:** `feat: keep results and explanations true to the code on screen`

---

## Part 2: No dead ends

### Task 3: Refuse what the circuit will not do

**Files:**
- Create: `backend/app/services/prompt_fit.py`
- Modify: `backend/app/services/generation.py`
- Test: `tests/test_generation.py`

**Interfaces:**
- Produces: `unmet_request(prompt_lower: str, code: str) -> tuple[str, str] | None`, returning `(reason, hint)`. `_check_circuit_fits_prompt` calls it after its existing checks. `_refusal(reason, hint="")` places the hint after "so no circuit was saved."
- Move `NUMBER_WORDS` to `prompt_fit.py` and import it back, to avoid an import cycle.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("prompt, hint", [
    ("Add a Z gate between Hadamards to see constructive interference on state 1", "edit its code"),
    ("Lower the CNOT depolarizing error from 0.08 to 0.01", "edit its code"),
    ("Make the readout error symmetric [[0.90, 0.10], [0.10, 0.90]]", "edit its code"),
    ("Set phase damping to 0.0 to isolate amplitude damping", "edit its code"),
    ("Increase damping rates to watch |1> error counts grow", "edit its code"),
    ("Bell state with an extra X gate on qubit 1", "edit its code"),
    ("put a qubit in superposition then apply a Z gate", "edit its code"),
    ("GHZ state with a swap", "edit its code"),
    ("coin flip using a CNOT", "edit its code"),
    ("make a noisy bell state and lower the error", "edit its code"),
    ("apply a pi/2 phase shift", "edit its code"),
    ("phase shift of pi", "edit its code"),
    ("phase shift of -pi/4", "edit its code"),
    ("phase shift of 3pi/4", "edit its code"),
    ("phase shift of 90 degrees", "edit its code"),
    ("noisy Bell with 0.5 depolarizing error", "edit its code"),
    ("depolarizing bell state with 5% error", "edit its code"),
    ("bell state with 5000 shots", "Shots box"),
    ("bell state with 10k shots", "Shots box"),
    ("bell state with shot count of 2048", "Shots box"),
    ("show me superposition and measure 3 times", "Shots box"),
    ("flip a coin 10 times", "Shots box"),
    ("bell state on real IBM hardware", "local simulator"),
    ("bell state on a real quantum computer", "local simulator"),
])
def test_refuses_what_the_circuit_will_not_do(prompt, hint):
    with pytest.raises(UnrecognizedPromptError) as caught:
        OfflineGenerator().generate_code(prompt)
    assert hint in str(caught.value)
    assert "no circuit was saved" in str(caught.value)
```

Add these to `test_supported_requests_still_work`: "Apply the Hadamard gate two times to show interference" → `quantum-interference`; "Show how gate noise can reduce entanglement" → `noisy-bell-depolarizing`; "coin flip with 0.5 probability", "superposition with 50% probability" and "Show how a superposition uses the qubit's gate" → `coin-flipper`; "Bell state with 1,024 shots" and "Bell state using a controlled-NOT gate" → `quantum-link`; "phase shift of 45 degrees" and "phase shift of π/4" → `phase-shift`; "readout error of 18%" → `readout-error-superposition`.

- [ ] **Step 2: Run** `pytest tests/test_generation.py -q`. Expected: the refusal cases FAIL with "DID NOT RAISE".

- [ ] **Step 3: Implement** with these patterns. They were tried on 2027-01-02 against the 51 supported prompts (none refused) and the 24 above (all refused). Check in this order: hardware, shots, change verbs, gates, angles, decimals, percentages.

```python
_START = r"(?<![\w'])"  # so "the qubit's gate" is not an S gate
GATES = [  # (name, Qiskit method, pattern); missing when f"qc.{method}(" is not in the code
    ("CNOT", "cx", rf"{_START}(?:cnot|cx|controlled[\s-](?:not|x))\b"),
    ("Toffoli", "ccx", rf"{_START}(?:toffoli|ccx|ccnot)\b"),
    ("CZ", "cz", rf"{_START}(?:cz|controlled[\s-]z)\b"),
    ("SWAP", "swap", rf"{_START}swap\b"),
    ("Hadamard", "h", rf"{_START}(?:hadamards?|h[\s-]gates?)\b"),
    ("X", "x", rf"{_START}(?:pauli[\s-]x\b|(?<!controlled[\s-])(?:x|not)[\s-]gates?\b)"),
    ("Y", "y", rf"{_START}(?:pauli[\s-]y\b|y[\s-]gates?\b)"),
    ("Z", "z", rf"{_START}(?:pauli[\s-]z\b|(?<!controlled[\s-])z[\s-]gates?\b)"),
    ("S", "s", rf"{_START}s[\s-]gates?\b"),
    ("T", "t", rf"{_START}t[\s-]gates?\b"),
    ("P", "p", rf"{_START}(?:p|phase)[\s-]gates?\b"),
    ("RX", "rx", rf"{_START}rx\b"), ("RY", "ry", rf"{_START}ry\b"), ("RZ", "rz", rf"{_START}rz\b"),
]
_COUNT = rf"(\d[\d,]*k?|{'|'.join(NUMBER_WORDS)})"
SHOTS = [  # refused unless every count is 1024; "10k" is 10,000
    rf"\b{_COUNT}\s+(?:shots?|trials?|runs?|repetitions?|samples?)\b",
    rf"\bshots?(?:\s+count)?\s*(?:=|:|to|of)\s*{_COUNT}\b",
    rf"\b(?:measure|flip|toss|run|repeat|sample)\b[^.]*?\b{_COUNT}\s+times\b",
]
HARDWARE = (r"\b(?:real|actual|physical)\s+(?:\w+\s+){0,2}"
            r"(?:hardware|devices?|computers?|machines?|processors?|chips?|qpus?)\b"
            r"|\bibm\w*|\bqpus?\b|\bquantum hardware\b")
# Only where a clause starts: "gate noise can reduce entanglement" is a question, not an edit.
CHANGE = (r"(?:^|[,.;:]\s*|\b(?:and|then|but|also|please)\s+)"
          r"(?:increase|decrease|lower|raise|reduce|replace)\b")
# Angles are compared in units of pi with each `math.pi / n` in the code; degrees / 180.
PI_ANGLE = r"(-?)(\d*)\s*\*?\s*(?<![a-z])(?:pi|π)(?![a-z])\s*(?:/\s*(\d+))?"
DEGREES = r"(-?\d+(?:\.\d+)?)\s*(?:°|degrees?\b|deg\b)"
# Decimals are compared as floats with the decimals in the code, after removing PROBABILITY.
PROBABILITY = r"(?<![\w.])0?\.50?\s+(?:probability|chance)"
DECIMAL = r"(?<![\w.])\d*\.\d+(?![\w.])(?!\s*(?:°|deg))"
# Checked only when the code has a noise_model; value / 100 is compared with the code's decimals.
PERCENT = r"(\d+(?:\.\d+)?)\s*(?:%|percent\b)"
```

Hints: gates, changes, angles and values use "To change a circuit, open a template and edit its code."; shots use "Open the experiment, then set the number in the Shots box."; hardware uses "Every run stays on the local simulator."

- [ ] **Step 4: Run** the full backend command and linters from Task 1 Step 4. Expected: all pass, including the 28 golden cases.

- [ ] **Step 5: Commit** `fix: refuse prompts the matched circuit would ignore`

### Task 4: Chips that work

**Files:**
- Modify: `backend/app/services/templates.py`, `STATUS.md`, `docs/18_CHANGELOG.md`
- Test: `tests/test_generation.py`

- [ ] **Step 1: Write the failing test.** `CHIPS` is the full expected table, so adding a chip without a working destination fails.

```python
CHIPS = {
    "coin-flipper": {"Show interference with two Hadamard gates": "quantum-interference", "Flip a noisy quantum coin": "readout-error-superposition"},
    "quantum-link": {"Entangle three qubits": "ghz-3qubit", "Make a noisy Bell state": "noisy-bell-depolarizing"},
    "phase-shift": {"Make a phase flip": "phase-flip", "Show interference with two Hadamard gates": "quantum-interference"},
    "quantum-interference": {"Show decoherence between two Hadamard gates": "decoherence-damping", "Flip a quantum coin": "coin-flipper"},
    "phase-flip": {"Flip a quantum coin": "coin-flipper", "Apply a phase shift": "phase-shift"},
    "noisy-bell-depolarizing": {"Make a Bell state without noise": "quantum-link", "Flip a noisy quantum coin": "readout-error-superposition"},
    "readout-error-superposition": {"Flip a quantum coin without noise": "coin-flipper", "Make a noisy Bell state": "noisy-bell-depolarizing"},
    "decoherence-damping": {"Show interference without noise": "quantum-interference", "Make a noisy Bell state": "noisy-bell-depolarizing"},
}

def test_every_chip_opens_the_experiment_it_promises():
    assert {t.template_id: t.suggestion_chips for t in list_templates()} == {k: list(v) for k, v in CHIPS.items()}
    for template_id, chips in CHIPS.items():
        for chip, expected in chips.items():
            assert expected != template_id
            assert matched_experiment_id(OfflineGenerator().generate_code(chip).code) == expected, chip
```

- [ ] **Step 2: Run it.** Expected: FAIL on the first assertion.
- [ ] **Step 3: Replace the chips** in `templates.py` with the keys above, in that order.
- [ ] **Step 4: Run** the full backend suite. Expected: PASS. Update the changelog and `STATUS.md`.
- [ ] **Step 5: Commit, squash Part 2, push:** `fix: make every suggestion and prompt lead somewhere true`

---

## Part 3: Small bugs

### Task 5: Backend messages and notebook

**Files:**
- Modify: `backend/app/services/validation.py`, `backend/app/services/export.py`, `backend/app/main.py`, `backend/app/models/schemas.py`, `backend/app/api/router.py`
- Test: `tests/test_validation.py`, `tests/test_api.py`, `tests/test_store_and_export.py`

**Interfaces:**
- Produces:
  - `ExperimentRecord.current_code` (read-only property, not serialized): `user_edited_code` if it is not `None`, otherwise `generated_code`. Used by `execute_experiment` and `to_jupyter_notebook`.
  - `main.describe_validation_errors(errors: Sequence[Any]) -> str`

- [ ] **Step 1: Write failing tests**
  - `validate_code("")` and `validate_code("  \n")`: invalid, `errors == ["There is no code to run. Write a circuit or choose a template."]`.
  - `validate_code("x = 1")`: invalid, `errors == ["This code does not create a QuantumCircuit."]`.
  - Execute with `code=""`: status `Failed`, error contains "There is no code to run"; exporting afterwards does not contain `qc.h(0)`.
  - Execute with `shots: 200000`: 422, `detail == "Shots should be less than or equal to 100000."` POST `/v1/experiments` with `{"prompt_text": 5}`: `"Prompt should be a valid string."` GET `/v1/experiments/zzz`: `"Experiment id is not valid."` Malformed JSON body: `"The request body is not valid JSON."` Validate with `{}`: `"Code is required."` None contains `router.py`, `File "` or `{'`.
  - Exported notebook: `nbformat.validate` passes with `warnings.simplefilter("error")`; cell ids are `cell-1` to `cell-5`.

- [ ] **Step 2: Run** the three test files. Expected: new tests FAIL.

- [ ] **Step 3: Implement.** `describe_validation_errors` only passes through Pydantic's message for `less_than_equal`, `greater_than_equal` and `string_type`, replacing the leading "Input" with the field label. `missing` gives "{Label} is required."; `json_invalid` gives the line above; anything else gives "{Label} is not valid.", because other messages can quote the input. Labels: `shots` Shots, `seed_simulator` Seed, `code` Code, `prompt_text` Prompt, otherwise the last location name with spaces and a capital. Join several errors with a space. Add the no-circuit error only when no other error was found.

- [ ] **Step 4: Run** the full backend command and linters. Expected: all pass.
- [ ] **Step 5: Commit** `fix: plain messages for empty code and invalid requests`

### Task 6: Editor, shots box and page load

**Files:**
- Modify: `frontend/src/App.tsx`, `components/CodePanel.tsx`, `components/ExecutionControlBar.tsx`, `components/CircuitVisualizer.tsx`, `docs/16_DECISIONS.md`, `docs/18_CHANGELOG.md`, `STATUS.md`
- Test: `frontend/src/__tests__/App.test.tsx`, `components/__tests__/LocalOnlyScaffolding.test.tsx`

**Interfaces:**
- Consumes: `currentCode` (Task 2).
- Produces: `CircuitVisualizer` gains optional `emptyMessage?: string`. When set, it shows that text and no operations table. Its `role="status"` region stays mounted, so the first match on an empty page is announced.

- [ ] **Step 1: Write failing tests**
  - Page load: `createExperiment` is not called; "Choose a template or describe an experiment to begin." is shown; the code editor and Run button are absent; axe passes.
  - Page load with `getTemplates` rejected: an `alert` reads "QuantumUI could not reach its local server. Check that the backend is running, then reload this page."
  - Editor: clearing it leaves it `''`. Typing shows "Edited by You" in the code panel; restoring the original text shows "AI-Generated Draft".
  - Editor while `executeExperiment` is pending: has the `readonly` attribute; removed after it resolves.
  - Shots: clear, then type `500`: box shows `500` and the last `onConfigChange` has `shots: 500`. For `''`, `0`, `100001`, `1.5` and `-5`: "Enter a whole number from 1 to 100,000." is shown and linked by `aria-describedby`, `aria-invalid` is true, Run is disabled and `onConfigChange` is not called.

  Update `renderLoadedApp`: wait for the template card, then type a prompt so Generate is enabled. The expected `createExperiment` call counts drop by one (3 to 2, and 2 to 1).

- [ ] **Step 2: Run** `npm test`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.** `loadInitial` no longer opens a template and sets the banner on failure. `isUserEdited` is `currentCode(e) !== e.generated_code`. `ExecutionControlBar` holds the typed text in local state, accepts `/^\d+$/` within range, and is keyed by `experiment_id` in `App`. Render `CodePanel` and `ResultPanel` only with an experiment; keep `ResultComparisonPanel` as is.

- [ ] **Step 4: Run** `npm test && npm run lint && npm run build`. Expected: all pass.
- [ ] **Step 5: Document.** Extend `DEC-012` with opening empty on load. Update the changelog and `STATUS.md`.
- [ ] **Step 6: Commit** `fix: editable code box, usable shots box, no saves on page load`

### Task 7: Verify in the browser

- [ ] **Step 1: Run everything:** the backend command with `--cov=app --cov-fail-under=83`, both ruff checks, mypy, `npm run lint`, `npm test`, `npm run build`.
- [ ] **Step 2: Walk through the app** with Playwright against a temporary `QUANTUMUI_DATA_DIR`. Keep the script out of the repository. Check at 1280×900 and 390×844:
  - loading and reloading leaves 0 saved experiments;
  - open the coin flipper: "What to expect" shows its written text; run: the text stays, with counts;
  - change `qc.h(0)` to `qc.x(0)`: stale notice, Draft badge, download disabled; validate: still stale; run: `|1⟩` 100%, no "superposition" in the explanation;
  - download the notebook: contains `qc.x(0)`, not the coin flipper text, and runs;
  - click every chip on every template and generate: no error banner;
  - clear the editor and run: "There is no code to run";
  - type 500 shots and run: 500 shots reported;
  - "Bell state with an extra X gate": refused, and no new saved file.
- [ ] **Step 3: Fix anything found** with a failing test first, in the task that owns the code.
- [ ] **Step 4: Squash Part 3 and push:** `fix: small faults in the first experiment`. Report results with screenshots. Do not open a pull request unless asked.
