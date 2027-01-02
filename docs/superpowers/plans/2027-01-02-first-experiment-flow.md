# First Experiment Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A beginner can finish a first experiment without hunting for Run or losing their place, proved by keyboard-only browser tests.

**Architecture:** Frontend only. `App.tsx` replaces its `loading` flag with a named activity, owns focus after a request, and lays out the new order. New pieces are small components that receive everything through props. Playwright tests run against the real backend.

**Tech Stack:** React 18, TypeScript, Vitest, Testing Library, axe-core, Playwright.

**Spec:** `docs/superpowers/specs/2027-01-02-first-experiment-flow-design.md`

## Global Constraints

- The only new dependency is `@playwright/test`, exactly `1.63.0`, in `devDependencies`.
- No backend change. Record schema stays at `1.1.0`.
- No hardware, sharing or publishing control appears anywhere.
- Every class used in a component is defined in `src/styles/`, using tokens (`styles.test.ts` enforces this).
- Every new component has an axe test.
- Targets are at least 24×24 CSS pixels, except terms inside a sentence. Focus outline is at least 2px.
- Copy uses second person and never says "proof" or "confirmed".

## Review Focus

1. A run that fails or a server that stops: the person sees why, and focus is not lost (Task 1).
2. Run pressed twice quickly, now that the button is not `disabled`: one run only (Task 1).
3. Invalid text in the Shots box while the code section's Run button is used: no run with a different count (Task 3).
4. A suggestion opened while an edit is unchecked, or from a prompt-made experiment: the right experiment opens (Task 4).
5. A term that is part of another word or appears twice: only real first uses become buttons (Task 5).

## Files

| File | Responsibility |
|---|---|
| `src/App.tsx` | Activity, focus, page order |
| `src/components/ActionButton.tsx` (new) | A button that stays focusable while blocked |
| `src/components/WelcomePanel.tsx` (new) | First-visit text |
| `src/components/ExplanationPanel.tsx` (new) | Level switch and explanation, moved from `ResultPanel` |
| `src/components/CodeSection.tsx` (new) | Opens and closes the code area |
| `src/components/TryNextPanel.tsx` (new) | Suggestions after a run |
| `src/components/Definition.tsx`, `src/utils/glossary.ts` (new) | Terms and their definitions |
| `playwright.config.ts`, `e2e/first-experiment.e2e.ts` (new) | Keyboard tests |
| `docs/22_USABILITY_TEST.md` (new) | Beginner test script |

Paths starting with `src/` or `e2e/` are inside `frontend/`.

---

### Task 1: Say what is happening and keep focus

**Files:** create `ActionButton.tsx`; modify `App.tsx`, `PromptBox.tsx`, `CodePanel.tsx`, `ExecutionControlBar.tsx`, `CircuitVisualizer.tsx`, `ResultPanel.tsx`; test `App.test.tsx` and the component tests.

**Interfaces — produces:**
- `type Activity = 'idle' | 'opening' | 'generating' | 'validating' | 'running'`, exported from `src/types`; `const loading = activity !== 'idle'` in `App`.
- `ActionButton`: button props plus `blocked: boolean`. Sets `aria-disabled={blocked}` and ignores clicks while blocked; never sets `disabled` for `blocked`.
- `PromptBox`, `CodePanel`, `ExecutionControlBar` take `activity: Activity` in place of `isLoading`.
- `CircuitVisualizer` and `ResultPanel` take `headingRef?: React.Ref<HTMLHeadingElement>`. Each heading has `tabIndex={-1}`. `ResultPanel` always starts with an `h3` named "Results".

- [ ] **Step 1: Write failing tests** in `App.test.tsx`, group `Progress and focus`, using a pending promise where needed:
  - `shows Running (Simulator) during a run and the saved status afterwards`: badge text goes `Draft` → `Running (Simulator)` → `Complete`.
  - `shows Validating during a check`.
  - `moves focus to the results when a run finishes`: `Results` heading has focus, for a `Complete` and for a `Failed` record.
  - `keeps focus on Run when the request is refused`: `executeExperiment` rejects; Run has focus and the alert shows the reason.
  - `moves focus to the circuit when an experiment opens`: from a template and from a prompt.
  - `keeps focus on Generate when a prompt is refused`.
  - `runs once when Run is pressed twice`: second click while pending; `executeExperiment` called once.
  - `names the action in progress`: a status region says `Turning your idea into a quantum circuit...` while generating, `Opening the experiment...` while opening a template, and neither during a run.
- [ ] **Step 2: Run** `npx vitest run src/__tests__/App.test.tsx`. Expected: the new tests fail on badge text, focus or missing text.
- [ ] **Step 3: Implement.** Set the activity at the start of each request and `idle` in `finally`. Badge status: `running` → `Running (Simulator)`, `validating` → `Validating`, otherwise as now. Use an effect to move focus after the new record has rendered. Button labels stay the same during a request ("Generate Circuit", "Run on local simulator", "Re-Validate").
- [ ] **Step 4: Update tests whose behaviour changed on purpose:** `toBeDisabled()` becomes an `aria-disabled` check for Generate, Re-Validate and Run during a request, and `closes after a template is chosen…` now expects focus on the circuit. An empty prompt and invalid shots still block their buttons.
- [ ] **Step 5: Run** `npm test && npm run lint && npm run build`. Expected: all pass.
- [ ] **Step 6: Commit** `feat: show progress and keep keyboard focus in the first experiment`.

### Task 2: Welcome, and Run beside the circuit

**Files:** create `WelcomePanel.tsx`, `ExplanationPanel.tsx`; modify `App.tsx`, `ResultPanel.tsx`, `components.css`; test `App.test.tsx`, `components/__tests__/Welcome.test.tsx`.

**Interfaces — produces:** `WelcomePanel` (no props); `ExplanationPanel: { title: string; explanation: ExplanationByLevel }`.

Copy for the welcome, heading `Welcome to QuantumUI`:

> Build a small quantum circuit, run it, and see what the results mean. You don't need Python or any quantum background.
>
> Everything runs on a simulator on this computer. Your experiments stay private, and nothing is published.
>
> Choose a template, or describe an experiment in your own words.

- [ ] **Step 1: Write failing tests**
  - `welcomes a new visitor until an experiment is open`: heading present at first and gone after `openTemplate`; still present after a refused prompt.
  - `puts what to expect and Run between the circuit and the results`: document order of Circuit heading, "What to expect", Run, Results heading, checked with `compareDocumentPosition`.
  - `explains the result under it after a run`: "What to expect" is gone and "What this means" follows the Results heading.
  - `WelcomePanel has no axe violations`.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Implement.** Welcome goes above the grid. "What to expect" shows when there is an explanation, no counts and no failure, as now. `ResultPanel` uses `ExplanationPanel` for "What this means".
- [ ] **Step 4: Run** `npm test && npm run lint && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: welcome beginners and put Run beside the circuit`.

### Task 3: Close the code below the results

**Files:** create `CodeSection.tsx`; modify `App.tsx`, `CodePanel.tsx`, `ExecutionControlBar.tsx`, `components.css`; test `App.test.tsx`, `components/__tests__/CodeSection.test.tsx`.

**Interfaces — produces:**
- `CodeSection: { children: React.ReactNode }`: an `h3` holding a button named `See and edit the code` with `aria-expanded` and `aria-controls`; the body uses `hidden` while closed. `App` keys it by experiment, so it starts closed each time.
- `CodePanel` gains `onRun: () => void` and `canRun: boolean`; its button is named `Run this code`.
- `ExecutionControlBar` gains `onShotsValidChange: (valid: boolean) => void`. `App` holds `shotsValid`, set to `true` when an experiment opens.

- [ ] **Step 1: Write failing tests**
  - `keeps the code closed until it is asked for`: editor not visible, then visible after the button; closed again for the next experiment.
  - `keeps an edit when the code is closed and opened again`.
  - `runs the edited code from the code section`: `executeExperiment` gets the edited code and the shots on screen; focus goes to Results.
  - `does not run from the code section while the shot count is invalid`: clear Shots, press `Run this code`; `executeExperiment` not called, and the button is `aria-disabled`.
  - `places the code after the results and before the comparison`.
  - `CodeSection has no axe violations`, open and closed.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Implement,** and make the shared `openTemplate` test helper open the code section, so tests only type into a visible editor. `CodeDiffPanel` moves inside the section.
- [ ] **Step 4: Run** `npm test && npm run lint && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: keep the code closed below the results`.

### Task 4: Try changing something

**Files:** create `TryNextPanel.tsx`; modify `App.tsx`, `ExecutionControlBar.tsx`; test `App.test.tsx`, `components/__tests__/TryNext.test.tsx`.

**Interfaces — produces:** `TryNextPanel: { suggestions: string[]; onSuggestion: (prompt: string) => void; onChangeShots: () => void; blocked: boolean }`; `ExecutionControlBar` gains `shotsRef?: React.Ref<HTMLInputElement>`. `App`'s generate handler takes the prompt text as an argument.

- [ ] **Step 1: Write failing tests**
  - `offers changes only after a current, finished run`: absent before a run, present after `Complete`, absent after an edit, absent after `Failed`.
  - `opens a suggestion straight away`: `createExperiment` called with `{ prompt_text: <suggestion> }`, the prompt box shows it, and focus is on the circuit.
  - `offers the template's suggestions for an experiment made from a prompt`: uses `experiment.template_id`, not the selected card.
  - `offers only the shot count when there are no suggestions`: GHZ.
  - `goes to the Shots box`: pressing `Change the number of shots` focuses it.
  - `TryNextPanel has no axe violations`.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Implement.** Heading `Try changing something`, placed after "What this means".
- [ ] **Step 4: Run** `npm test && npm run lint && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: suggest what to change after a run`.

### Task 5: Definitions

**Files:** create `glossary.ts`, `Definition.tsx`; modify `ExplanationPanel.tsx`, `ExecutionControlBar.tsx`, `components.css`; test `utils/__tests__/glossary.test.ts`, `components/__tests__/Definition.test.tsx`.

**Interfaces — produces:**
- `interface GlossaryEntry { name: string; pattern: string; definition: string }`, `GLOSSARY: GlossaryEntry[]`.
- `splitTerms(text: string): Array<string | { text: string; entry: GlossaryEntry }>`: whole words, any letter case, longest match first, first use of each entry only. Joining the pieces gives back the original text.
- `DefinedText: { text: string }` and `DefinitionButton: { entry: GlossaryEntry; label: string }`.

| Name | Matches | Definition |
|---|---|---|
| Qubit | qubit, qubits | The quantum version of a bit. A bit is 0 or 1. A qubit can also be in a combination of both until it is measured. |
| Superposition | superposition | A combination of 0 and 1. Measuring it gives just one of them, with a probability set by the combination. |
| Entangled | entangle, entangles, entangled, entanglement | Entangled qubits have linked results, so measuring one tells you about the other. This cannot be used to send a message. |
| Phase | phase | A part of a quantum state that you cannot see by measuring it directly. It changes what happens when states combine later. |
| Bloch Sphere | bloch sphere | A way to draw one qubit as a point on a ball, with 0 at the top and 1 at the bottom. |
| Hadamard | hadamard | A gate that turns 0 or 1 into an equal combination of both. Using it twice in a row brings the qubit back. |
| Gate | gate, gates | One step that changes qubits, like an instruction in a program. |
| Noise | noise | Unwanted changes to qubits. Real quantum computers have it. Here, the simulator adds it on purpose. |
| NoiseModel | noisemodel | The Qiskit setting that tells the simulator which errors to add, and how often. |
| Bell state | bell state | Two entangled qubits. In the one used here, both give the same result when there is no noise. |
| GHZ state | ghz state | Three or more entangled qubits that all give the same result when there is no noise. |
| Histogram | histogram | A bar chart of how often each result came up. |
| Qiskit Aer | qiskit aer | The program that imitates a quantum computer on an ordinary one. |
| Shots | shots | How many times the circuit is run and measured. More shots give a steadier picture of the probabilities. |

- [ ] **Step 1: Write failing tests**
  - `splitTerms`: marks only the first "qubit" in "A qubit and another qubit"; treats "NoiseModel" as its own term, not "Noise"; finds nothing in "investigate" or "phased"; gives back the exact text for every string tried, including an empty one.
  - `opens and closes a definition`: button has `aria-expanded`; the definition shows; `Close` and Escape both hide it and return focus to the term.
  - `shows one definition at a time`.
  - `defines terms only at the beginner level`.
  - `defines shots beside the Shots box`: button named `What are shots?`.
  - axe passes with a definition open.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Implement.** The definition appears under the text, not as a hover tooltip. Changing level or experiment closes it.
- [ ] **Step 4: Run** `npm test && npm run lint && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: define quantum terms where beginners meet them`.

### Task 6: Keyboard tests in a real browser

**Files:** create `playwright.config.ts`, `e2e/first-experiment.e2e.ts`; modify `package.json`, `package-lock.json`, `vite.config.ts`, `tsconfig.json`, `.gitignore`, `.github/workflows/ci.yml`, `tests/test_ci_guards.py`.

**Interfaces — produces:** `npm run e2e`. Config: `testDir: 'e2e'`, `testMatch: '**/*.e2e.ts'`, Chromium projects `desktop` (1280×900) and `phone` (390×844), no retries, `webServer` starting the backend on 8000 with a temporary `QUANTUMUI_DATA_DIR` and Vite on 5173. Vitest `include` becomes `src/**/*.test.{ts,tsx}`.

Helper `tabTo(page, name)`: presses Tab until the named control has focus (at most 60 times). At **every** stop it asserts that the element is inside the viewport, is not under the sticky header, and has a visible outline of at least 2px. No test uses the mouse or `.focus()`.

- [ ] **Step 1: Write the tests**
  - `finishes a first experiment`: open the Bell template (through `Show templates` on the phone), Tab to Run, run, see focus on Results and the badge `Complete`, then reach and use the notebook download.
  - `shows Run without scrolling`: desktop only, after opening the coin flip and the Bell state.
  - `reaches Run within 6 Tabs of opening an experiment`.
  - `edits and runs code`: open the code section, change the gate, leave the editor with Tab, press `Run this code`; focus on Results.
  - `opens a suggestion after a run`.
  - `reads and closes a definition with Escape`.
- [ ] **Step 2: Prove the tests can fail.** Run them against `main`'s frontend. Expected: `finishes a first experiment` and `shows Run without scrolling` fail.
- [ ] **Step 3: Run** `npm run e2e -- --trace off` on this branch. Expected: pass at both sizes. Fix the layout, not the test, if Run is below the fold.
- [ ] **Step 4: Add the CI job `keyboard-tests`** on `ubuntu-latest`: Python 3.11 and the backend dependencies, Node 20, `npm ci`, `npx playwright install --with-deps chromium`, `npm run e2e`, with `QUANTUMUI_HARDWARE_ENABLED: "false"`. Add a guard test that the job exists and sets that variable, and watch it fail first.
- [ ] **Step 5: Run** `npm test && npm run lint && npm run build` and `pytest tests/test_ci_guards.py`. Expected: all pass, and Vitest does not pick up `e2e/`.
- [ ] **Step 6: Commit** `test: prove the first experiment works with a keyboard alone`.

### Task 7: Beginner test script and docs

**Files:** create `docs/22_USABILITY_TEST.md`; modify `STATUS.md`, `docs/07_UX_SPEC.md`, `docs/08_GUI_SPEC.md`, `docs/14_TESTING.md`, `docs/16_DECISIONS.md` (`DEC-013`), `docs/18_CHANGELOG.md`, `docs/21_FRONTEND.md`.

The script contains, in this order:
1. **Who:** five adults who have not used Qiskit or studied quantum computing. Ask; do not assume.
2. **Before each session:** start QuantumUI with an empty data folder, open the page, and check one run works, then clear the folder again. The person does not install anything.
3. **Consent:** they can stop at any time. Record a number (P1–P5), never a name, recording or contact detail. Only totals go in this public repository.
4. **Read aloud:** "This page lets you try quantum experiments. Please use it to run an experiment in which two qubits are linked, and then tell me what the result means. I am testing the page, not you. I can't help, but please say what you are thinking."
5. **Timing:** start when they first see the page; stop when a simulator result for two linked qubits is on screen. End at 15 minutes and mark it "not finished".
6. **One question:** "What does your result tell you about the two qubits?" Correct: their results match, or nearly always match if they chose the noisy version. Record the answer in their words before marking it.
7. **Recording sheet:** person, finished (yes/no), time, answer correct (yes/no), where they got stuck.
8. **Reading the results:** median time 10 minutes or less, counting "not finished" as over 10; at least four of five finish; at least four of five answer correctly. If a target is missed, or two people get stuck in the same place, fix that and test with new people. Five sessions find problems; they do not measure all beginners.

- [ ] **Step 1: Write the script and update the docs.** `STATUS.md` marks U8 complete except for the sessions themselves, and keeps the Phase 1 usability criterion **open** until results are recorded. `DEC-013` records the page order, focus rules and Playwright.
- [ ] **Step 2: Follow the script once** in the browser to check that every instruction works. This checks the script only. It is not usability evidence and must not be reported as any.
- [ ] **Step 3: Run every check:** the backend suite with its coverage floor, `npm test`, lint, build and `npm run e2e`. Expected: all pass.
- [ ] **Step 4: Commit** `docs: add the beginner test script and record the new flow`.
