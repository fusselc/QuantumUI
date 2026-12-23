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
- Provider-neutral `GenerationAdapter` and `ExecutionProvider` protocols, a fail-closed adapter/provider registry, a local Aer provider wrapping the sandboxed simulator path, deterministic fake adapters, and protocol conformance tests (`DEC-010`).

### Security
- Replaced in-process `exec()` circuit construction in `backend/app/services/execution.py` with an isolated scrubbed-environment `python -I` child process (`sandbox_policy.py`, `sandbox_runner.py`, `sandbox_worker.py`, `noise_serialization.py`) enforcing a closed `FrozenModuleProxy` symbol allowlist, Qiskit file-I/O and module-traversal AST bans, early `MAX_SIMULATOR_QUBITS` guards, 10s hard timeout, Windows Job Object / Linux `RLIMIT_AS` memory caps, QPY + pure-JSON `NoiseModel` return transport, and a `sys.addaudithook` tripwire.
- Hardened the local execution sandbox (U3b, `fix/sandbox-hardening`; local commits, not yet pushed — CI matrix defined but not yet run on GitHub): pinned exact seeded execution baselines; added a child decompose-expanded 5000-operation gate (catches `repeat()`/appended-subcircuit expansion hidden in a single instruction) and runner QPY decoded-length/single-circuit checks; moved transpile-depth and Aer simulation into the child in simulate mode behind pre-tripwire priming (tripwire unchanged) with strict in-child payload validation and parent-side simulation-counts validation (distinct-key bound `min(shots, 2**num_clbits)`); raised the single shared child timeout from 5s to 10s; and defined an ubuntu+windows backend CI matrix (83% coverage floor enforced on Ubuntu only, Windows report-only). The `DEC-008` hosted multi-tenant Option C isolation gate is unchanged. No version bump.

### Changed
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
