# 18_CHANGELOG.md

All notable changes to QuantumUI are documented in this file. The format is based on Keep a Changelog, and this project adheres to Semantic Versioning.

## [Unreleased]

### Added
- `STATUS.md` live project snapshot and `.cursor/rules/quantumui.mdc` rule pointer for AI coding agents.

### Changed
- Cleaned repository documentation placeholders and cross-references across `INSTALL.md`, `AGENTS.md`, `RELEASE_PROCESS.md`, and `/docs`.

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
