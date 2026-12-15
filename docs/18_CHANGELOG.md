# 18_CHANGELOG.md

All notable changes to QuantumUI are documented in this file. The format is based on Keep a Changelog, and this project adheres to Semantic Versioning.

## [Unreleased]

### Added
- `STATUS.md` live project snapshot and `.cursor/rules/quantumui.mdc` rule pointer for AI coding agents.
- Three local Qiskit Aer `NoiseModel` templates (depolarizing Bell state, asymmetric readout error on superposition, and amplitude/phase damping decoherence) with `qiskit_aer.noise` import allowlisting, noise telemetry, and noise-aware 3-level explanations.
- Side-by-side local simulator run comparison panel (`ResultComparisonPanel.tsx`) and accessible "What changed?" code diff & provenance view (`CodeDiffPanel.tsx`, `utils/lineDiff.ts`).
- Automated golden-set Qiskit evaluation suite (`tests/evals/golden_prompts.json`, `tests/evals/runner.py`, `tests/test_golden_eval.py`) and frontend ESLint, Vitest, and axe accessibility test suite.
- Root `SECURITY.md` vulnerability disclosure policy and Phase 0 core architecture review record (`docs/reviews/2026-12-architecture-review.md`).

### Changed
- Cleaned repository documentation placeholders and cross-references across `INSTALL.md`, `AGENTS.md`, `RELEASE_PROCESS.md`, and `/docs`.
- Completed Phase 0 documentation consistency pass: fixed broken documentation cross-references in `06_ARCHITECTURE.md`, `10_PIPELINE.md`, and `15_CODING_STANDARDS.md` (now pointing to `12_AI.md`, `14_TESTING.md`, `15_CODING_STANDARDS.md`, and `21_FRONTEND.md`), removed 30 leftover `[web:NNN]` placeholders in favor of normative references, aligned `00_PROJECT.md`, `07_UX_SPEC.md`, `08_GUI_SPEC.md`, and `13_API.md` with private-by-default simulator scope, added `chore/` branches to `19_DEVELOPMENT_WORKFLOW.md`, updated `21_FRONTEND.md`, re-baselined `STATUS.md`, and recorded `DEC-006` and `DEC-007` in `16_DECISIONS.md`.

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
