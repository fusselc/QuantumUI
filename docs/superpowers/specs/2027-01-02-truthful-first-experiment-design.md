# Truthful first experiment: design

Status: approved 2027-01-02; two prompt rules refined while planning (see Part 2)
Branch: `claude/gracious-rubin-6rqurv`

## Why

Phase 1 exits on a beginner usability test. Running the app on 2027-01-02 showed that parts of the screen are wrong or lead nowhere. Testing now would measure those faults, not the product.

**Goal:** everything on screen is true of the code on screen, and every control we offer works.

**Non-goals:** moving the Run button, onboarding, keyboard tests and the usability protocol (rest of U8); U6; U7; new templates; hosted models; hardware; a screen for reopening saved experiments. Record schema stays at `1.1.0`.

**Would count as failure:** hiding a problem behind vaguer wording, or refusing prompts that work correctly today.

## Approaches

| Approach | Trade-off |
|---|---|
| **A. Fix what the user sees, then finish U8 (chosen)** | Delays U6 and U7 |
| B. U6, U7, then U8 | These faults stay while more is built on them |
| C. Usability test now | Testers mostly hit known faults |

## Part 1: Truthful screen

**Old results are marked.** Each run, successful or failed, records the code version it used in `execution_result.backend_metadata["code_version"]` (a free-form field, so no schema change). When the editor no longer matches that version:

- the histogram stays, under the notice "These results are from before your edit. Run again to update them.";
- the explanation is hidden;
- a failure message from the old code is hidden;
- the header badge shows Draft instead of Complete or Failed;
- the notice is announced to screen readers.

**Explanations describe the code they sit beside.** One backend function decides the text, used on create, regenerate, validate and run:

| Code | Before a run | After a run |
|---|---|---|
| Exactly a known experiment (8 templates or GHZ) | Its written explanation | Written explanation, then the counts |
| Anything else | "You edited this circuit, so QuantumUI has no written explanation for it. Run it to see what it does." | The counts, and whether the run was ideal or noisy |

- The pre-run text appears in the result panel under "What to expect".
- The heading "AI Explanation Layer" becomes "What this means", because no AI writes it.
- "This confirms the state superposition/entanglement" and the claim that the spread "conforms to" projection noise are removed. Noisy runs "can differ" from ideal results, not "differ".
- Two template texts are corrected now that people will read them. The coin flipper does not give "true quantum randomness" on a simulator, and its outcomes have equal *probabilities*, not "equal eigenvalues".

**Notebooks match the screen.** Export uses the last validated or run code, so an unsaved edit is silently left out today. The download button is disabled while there is one, with the text "Validate or run your edit to include it." After validating an edit, the notebook no longer carries the previous circuit's explanation.

## Part 2: No dead ends

**Chips.** Every chip is a prompt that opens a different, correct experiment. All of these already route correctly:

| Template | Chips |
|---|---|
| Coin flipper | Show interference with two Hadamard gates; Flip a noisy quantum coin |
| Quantum link | Entangle three qubits; Make a noisy Bell state |
| Phase shift | Make a phase flip; Show interference with two Hadamard gates |
| Interference | Show decoherence between two Hadamard gates; Flip a quantum coin |
| Phase flip | Flip a quantum coin; Apply a phase shift |
| Noisy Bell | Make a Bell state without noise; Flip a noisy quantum coin |
| Readout error | Flip a quantum coin without noise; Make a noisy Bell state |
| Damping | Show interference without noise; Make a noisy Bell state |

**Prompts.** After a match, the matcher refuses when the prompt asks for something the circuit does not do:

| The prompt mentions | Refused when | The message points to |
|---|---|---|
| A gate (X, Y, Z, S, T, SWAP, CZ, Toffoli, RX/RY/RZ, CNOT, Hadamard, P) | The circuit lacks that gate | Editing the code |
| A shot or repeat count | It is not the default 1024 | The Shots box |
| Real hardware, a real device, IBM, QPU | Unless it is only a question or comparison | Runs stay on the local simulator |
| An angle (pi or degrees), a decimal, or a noise percentage | The code lacks that value | Editing the code |
| Increase, decrease, lower, raise, reduce, replace | The word starts an instruction | Editing the code |

Refusals save nothing, as today.

Refined while planning: degrees and percentages were added because they were ignored in the same way as pi angles and decimals. Change words count only as instructions, because refusing them everywhere also refused "Show how gate noise can reduce entanglement", which works today.

Refined after the final review: shot counts are also recognised as "a hundred times", "twice", "100 coin flips" and "1000x". Chances such as "70% heads" are compared with the circuit's own outcome, so "probability 0.5" still opens a coin flip. Change words that continue a question ("how noise can add errors and reduce entanglement") are not instructions.

Changed by the maintainer after review: a question or comparison that only mentions real quantum computers ("Show how decoherence affects real quantum computers") is answered with the matching simulation. Anything that asks to run on real hardware is still refused.

**Known limit:** this is keyword matching. "Bell state with another Hadamard" still returns a plain Bell state, because the circuit does contain a Hadamard. The "Matched:" label and the circuit table remain the user's check.

## Part 3: Small bugs

- **Code editor:** it can be emptied. Running or validating empty code says "There is no code to run. Write a circuit or choose a template." The "Edited by You" badge goes away when the text matches the original again.
- **Shots box:** it holds whatever is typed. Anything but a whole number from 1 to 100,000 shows an inline message and disables Run.
- **Invalid requests (422):** `detail` names the field and the problem in plain English. It never includes file paths, the submitted value or validator internals.
- **Page load:** loading the page saves nothing. It opens with no experiment and the line "Choose a template or describe an experiment to begin." Existing saved files are left alone.
- **Notebook cells:** each gets an `id`, so the file passes `nbformat` validation without warnings.

## Testing

Test-first, in the existing suites:

- Chips: every chip routes to its listed experiment, never its own template. This fails if a future chip is a dead end.
- Prompts: the five old chips that were silently ignored, plus the examples found in the evaluation, are refused. All existing supported prompts and the 28 golden cases still pass.
- Explanations: no edited circuit gets a template's text; no text contains "confirms" or "proves".
- Browser run: repeat the evaluation's walkthrough (edit H to X, validate, run, export, reload) and check each fault is gone.

Coverage floor, lint, types and accessibility checks stay as they are.

## Delivery

Three commits, one per part, each updating `STATUS.md` and `docs/18_CHANGELOG.md`. Part 1 adds `DEC-012` for the explanation rule and for no longer opening a template on load.

## Left to the builder

File layout, function names, exact regular expressions, and message wording beyond the quoted text.
