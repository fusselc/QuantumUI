# 18_CHANGELOG.md

All notable changes to QuantumUI are documented in this file. The format is based on Keep a Changelog, and this project adheres to Semantic Versioning.

## [Unreleased]

### Added
- `STATUS.md` live project snapshot and `.cursor/rules/quantumui.mdc` rule pointer for AI coding agents.
- Three local Qiskit Aer `NoiseModel` templates (depolarizing Bell state, asymmetric readout error on superposition, and amplitude/phase damping decoherence) with `qiskit_aer.noise` import allowlisting, noise telemetry, and noise-aware 3-level explanations.
- Side-by-side local simulator run comparison panel (`ResultComparisonPanel.tsx`) and accessible "What changed?" code diff & provenance view (`CodeDiffPanel.tsx`, `utils/lineDiff.ts`).
- Automated golden-set Qiskit evaluation suite (`tests/evals/golden_prompts.json`, `tests/evals/runner.py`, `tests/test_golden_eval.py`) and frontend ESLint, Vitest, and axe accessibility test suite.
- Root `SECURITY.md` vulnerability disclosure policy and Phase 0 core architecture review record (`docs/reviews/2026-12-architecture-review.md`).
- `.pre-commit-config.yaml`, `.gitleaks.toml`, `.dockerignore`, CI `secret-scan` (`gitleaks`) and `docker-build` jobs in `.github/workflows/ci.yml`, and secrets-handling / compromised-key rotation guidance in `INSTALL.md` and `SECURITY.md`.
- Simulator-only CI guard tests (`tests/test_ci_guards.py`), `QUANTUMUI_HARDWARE_ENABLED="false"` + `pytest -m "not hardware"` CI enforcement, `pytest-cov` baseline coverage floor (`--cov-fail-under=83`, measured `83.82%`), and `ruff format --check` in CI and pre-commit.
- Adversarial execution sandbox test suite (`tests/test_execution_sandbox.py`, 37 tests) and `DEC-008` documenting local-mode defense-in-depth limits and Option C isolation requirements for hosted multi-tenant deployments.
- Versioned private experiment records (`ExperimentRecord` schema `1.1.0`) with a committed JSON Schema artifact (`backend/app/models/experiment_record.v1.1.0.schema.json`), load-time migrations from unversioned v0.1.0 / nested `1.0.0` files, derived private-by-default sharing state, per-run provenance snapshots, and schema-drift plus provenance completeness tests (`DEC-009`).
- Option C disposable Linux container isolation (PR 2, `DEC-010`): minimal non-root (`10001:10001`) worker image (`backend/sandbox/Dockerfile`, `backend/sandbox/requirements.txt`, `backend/sandbox/entrypoint.py`), shared circuit-metadata helpers (`backend/app/services/circuit_metadata.py`), stdlib host-managed Unix-domain-socket broker (`backend/sandbox/broker.py`), fail-closed container client (`backend/app/services/container_runner.py`), cross-platform Docker-free unit suite (`tests/test_container_runner.py`), real-container integration suite (`tests/integration/test_docker_sandbox.py`, marker `container_integration`), and enforced `sandbox-integration` CI job on `ubuntu-latest`.
- Provider-neutral `GenerationAdapter` and `ExecutionProvider` protocols, a fail-closed adapter/provider registry, a local Aer provider wrapping the sandboxed simulator path, deterministic fake adapters, and protocol conformance tests (`DEC-011`).
- Small screens (below 768px) now show the template list behind a "Show templates" button, so the circuit is no longer far down the page.
- `frontend/src/__tests__/styles.test.ts` fails when a component uses a CSS class that no stylesheet defines.
- The Circuit panel now shows which experiment a prompt matched, for example "Matched: The Quantum Link (Bell State)" or "Matched: GHZ State (3 qubits)", and announces it to screen readers. The label is hidden once the code is edited.
- The page explains a known circuit before it is run, under "What to expect" (`DEC-012`).
- A welcome that says what QuantumUI does and that everything is private and simulated. It goes away once an experiment is open.
- "Try changing something" after a finished run: related experiments that open straight away, and a shortcut to the Shots box.
- Short definitions for 14 terms in beginner explanations, and for "shots" beside its box.
- Keyboard-only browser tests (`frontend/e2e/`, `npm run e2e`) and a `keyboard-tests` CI job.
- `docs/22_USABILITY_TEST.md`, a script for testing the first experiment with beginners.

### Fixed
- Honest prompts are no longer refused for wording such as "break the cryptography unit into lessons", "has RSA been broken?", "I don't understand entanglement, show me a Bell state", or "no rush, show me a Bell state" (`DEC-014`). A negative word now stops a prompt only when it is about the circuit.
- Validate now reports circuits that cannot be built or have no measurement, instead of "passed". A failed run no longer leaves a "passed" check beside it (`DEC-014`).
- Errors stay on screen wherever the person is on the page, and a server that cannot be reached is explained in plain English instead of "Failed to fetch".
- The definition of "noise" no longer says the simulator added noise after an ideal run.
- On screens narrower than about 416px the header scrolls with the page, so it cannot hide the control that has focus.
- Run now sits beside the circuit instead of below the code, which is closed under "See and edit the code" (`DEC-013`).
- Keyboard focus is no longer lost when a request starts. It moves to the circuit when an experiment opens, and to the results when a run finishes.
- The status badge says "Running (Simulator)" and "Validating" while those happen, and progress text names the action in progress.
- Explanations now describe the code that is on screen. Edited circuits no longer get the original circuit's explanation, and no explanation claims that a run "confirms" an effect (`DEC-012`).
- Results from before an edit are marked as old, the status badge returns to Draft, and the notebook download waits until the edit is validated or run.
- Every suggestion chip now opens a different working experiment. Before, 13 of the 22 chips were refused and 5 opened a circuit without the change they described.
- Prompts are refused, with a pointer to the right control, when the matched circuit would ignore part of them: a gate, angle, or value it does not use, a shot count other than 1024, an instruction to change a circuit, or a request to run on real hardware.
- Opening the page no longer saves an experiment, and it now says when the local server cannot be reached (`DEC-012`).
- The code editor can be emptied, is locked while a request is in progress (template cards too, so a late response cannot replace newer work), and shows "Edited by You" only while the code differs from the original. Running the original code again no longer brings a previous edit back.
- The validation result is hidden while an edit is unchecked, so a "passed" message never sits beside code that was not checked.
- The Shots box can be cleared and retyped, and explains any value that is not a whole number from 1 to 100,000.
- Empty code and code without a circuit now get a clear message, and invalid API requests are described without server file paths or submitted values.
- Exported notebooks include cell IDs, so Jupyter tools no longer warn about them.
- The offline prompt matcher now refuses, instead of returning a different circuit, when a prompt contains a negation, asks for a qubit count the matched experiment does not have, or asks for noise on an experiment without it. Phrases now match only at the start of a word ("swap gate" no longer matches "p gate").
- The web page is styled again. Components used about 250 utility class names that no stylesheet defined; they now use plain CSS classes built on the design tokens (`frontend/src/styles/components.css`), with a two-column layout from 768px and 16px body text.
- Refused prompts and other errors in the page banner are now announced to screen readers, and scrolling diagrams and tables can be scrolled by keyboard.
- The "Cancelled" status colour now meets the WCAG AA contrast minimum.
- "flip a quantum coin", "flip a coin" and "coin toss" now match the Quantum Coin Flipper.

### Security
- Prompts and code share one safety filter (`services/policy.py`) that recognises attack requests by action and target, and points to something the lab can do instead. Learning questions are meant to be allowed, and a refused line of code is quoted in the error (`DEC-014`).
- Prompts are limited to 2,000 characters and code to 20,000.
- Replaced in-process `exec()` circuit construction in `backend/app/services/execution.py` with an isolated scrubbed-environment `python -I` child process (`sandbox_policy.py`, `sandbox_runner.py`, `sandbox_worker.py`, `noise_serialization.py`) enforcing a closed `FrozenModuleProxy` symbol allowlist, Qiskit file-I/O and module-traversal AST bans, early `MAX_SIMULATOR_QUBITS` guards, 10s hard timeout, Windows Job Object / Linux `RLIMIT_AS` memory caps, QPY + pure-JSON `NoiseModel` return transport, and a `sys.addaudithook` tripwire.
- Implemented Option C disposable Linux container isolation (`DEC-010`, `feature/sandbox-container-isolation`): confined QPY loading and `NoiseModel` reconstruction inside minimal non-root (`10001:10001`) `python:3.11-slim` containers emitting JSON-only `SandboxExecutionContract` payloads (`<= 10 MiB`, streaming-enforced during receipt); isolated Docker access in a host-managed Unix-domain-socket broker (`backend/sandbox/broker.py`, no `docker.sock` in FastAPI or worker containers) enforcing fixed hardening flags (`--rm --network none --read-only --tmpfs /tmp:rw,size=64m --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64`), 10 s deadline, explicit `docker rm -f` cleanup, and bounded concurrency; enforced fail-closed inner Linux `RLIMIT_AS`/`RLIMIT_CPU` verification in container mode; and wired `QUANTUMUI_SANDBOX_MODE=container` to fail closed with HTTP `503 Service Unavailable` (`SandboxUnavailableError`) without ever silently falling back to local subprocess mode (local mode remains the zero-Docker default). Recorded `ubuntu-latest` spike metrics (~153 MiB image, ~40 s build, ~0.90–0.96 s median wall time, 74–79 MiB peak cgroup memory, non-conflicting ~1.71 GiB `RLIMIT_AS` vs. 1 GiB cgroup `memory.max`) and remaining limitations (shared Linux kernel / `gVisor` runtime gate for hostile multi-tenant hosting; macOS local mode lacks OS memory enforcement).

### Changed
- Experiments created or regenerated from a prompt now save the matched experiment in the existing `template_id` field, which was previously null for new prompts. GHZ uses `ghz-3qubit`, which is not a catalog template. The record schema stays at `1.1.0`.
- Removed hardcoded local `X-RateLimit-Limit` / `X-RateLimit-Remaining` placeholder headers from `GET /v1/templates`. The local lab still does not enforce rate limits.
- Aligned unit IDs in `docs/reviews/2026-12-architecture-review.md` and scheduled `/v1/` markers in `docs/13_API.md` with the live `STATUS.md` queue (`U4` schema, `U5` adapters, `U6` validation, `U7` orchestration). The architecture review remains unsigned.
- Documented the 28-prompt golden evaluation set in `tests/evals/` in `README.md` and `INSTALL.md`.
- Elevated experiment persistence to top-level schema `1.1.0`, derived `sharing_state.private` from channel flags, and tightened persisted models to reject unknown fields after migration. Nested `provenance.schema_version` remains present and is kept in sync at `1.1.0`.
- Cleaned repository documentation placeholders and cross-references across `INSTALL.md`, `AGENTS.md`, `RELEASE_PROCESS.md`, and `/docs`.
- Completed Phase 0 documentation consistency pass: fixed broken documentation cross-references in `06_ARCHITECTURE.md`, `10_PIPELINE.md`, and `15_CODING_STANDARDS.md` (now pointing to `12_AI.md`, `14_TESTING.md`, `15_CODING_STANDARDS.md`, and `21_FRONTEND.md`), removed 30 leftover `[web:NNN]` placeholders in favor of normative references, aligned `00_PROJECT.md`, `07_UX_SPEC.md`, `08_GUI_SPEC.md`, and `13_API.md` with private-by-default simulator scope, added `chore/` branches to `19_DEVELOPMENT_WORKFLOW.md`, updated `21_FRONTEND.md`, re-baselined `STATUS.md`, and recorded `DEC-006` and `DEC-007` in `16_DECISIONS.md`.
- Completed Unit U1 repository hygiene: made `pyproject.toml` the canonical Python dependency source of truth (with `pre-commit>=4.0.0` in `[dev]`), trimmed root `requirements.txt` to runtime-only dependencies, removed unused `pydantic-settings` and `python-dotenv`, deleted duplicate `backend/requirements.txt` and `backend/.env.example`, updated `backend/Dockerfile`, `docker-compose.yml`, `README.md`, and `INSTALL.md` to use root configs, hardened `.gitignore` for `.env.*` (except `.env.example`), commented obviously fake placeholders in `.env.example`, and enabled stricter `ruff` (`E,F,W,I,B,UP,S`) and `mypy` (`disallow_untyped_defs`) checks.
- Normalized Python formatting across `backend/` and `tests/` with `ruff format`, and documented the open Phase 0 in-process `exec()` sandboxing risk and Unit `U3` remediation plan in `STATUS.md`.

## [0.1.0] - 2026-10-23

### Added
- Phase 1 Private Simulator Lab MVP (`backend/`, `frontend/`, `tests/`, `docker-compose.yml`).
- Offline natural-language template matching for 5 foundational experiments (superposition, Bell entanglement, phase shift, interference, and phase flip), failing closed in plain English on unmatched prompts.
- AST static validation, import restrictions, and educational safety screening blocking cryptographic-attack requests.
- Local Qiskit Aer simulator execution with transpilation telemetry and 3-level explanations (beginner, intermediate, technical).
- Private file-backed experiment store with version history and runnable `.ipynb` Jupyter notebook export.
- Initial `/docs` documentation set (`00_PROJECT.md` through `21_FRONTEND.md`) and governance files (`AGENTS.md`, `COMMUNITY.md`, `DATA_LICENSE.md`, `CODE_OF_CONDUCT.md`).

## Versioning Policy

QuantumUI follows Semantic Versioning (MAJOR.MINOR.PATCH):

- **MAJOR** — incompatible API changes or breaking changes to the experiment data model.
- **MINOR** — backward-compatible functionality, such as a new template category, adapter, or export target.
- **PATCH** — backward-compatible bug fixes.

Every release entry should reference the relevant pull requests or issues and note any change to default behavior (for example, execution defaults, sharing defaults, or accessibility-relevant UI changes), since these carry extra scrutiny per `16_DECISIONS.md`.

## Template for New Releases

```
## [X.Y.Z] - YYYY-MM-DD
### Added
### Changed
### Deprecated
### Removed
### Fixed
### Security
```
