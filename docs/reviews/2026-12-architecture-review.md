# Phase 0 Core Architecture Review — QuantumUI

- **Review date:** 2026-12-14
- **Scope:** Phase 0 (Foundation) exit criterion *"Core architecture receives review"* (`05_ROADMAP.md`)
- **Reviewed specs:** `06_ARCHITECTURE.md`, `09_BACKEND.md`, `10_PIPELINE.md`, `12_AI.md`, `13_API.md`, `16_DECISIONS.md`, `20_SECURITY.md`, `21_FRONTEND.md`
- **Reviewed implementation baseline:** `backend/app/`, `frontend/src/`, `tests/`, `.github/workflows/ci.yml` at `v0.1.0` (`main` commit `079db3c`)

---

## Executive Summary

The `v0.1.0` codebase delivers a working, tested local simulator lab (66 backend tests and 24 frontend unit/accessibility tests passing). To satisfy Phase 0 and Phase 1 architectural guarantees before advancing toward Phase 3 (Connected Workspaces), six concrete architectural areas were audited and mapped to tracked gap-closing units (`U0`–`U8` in the live `STATUS.md` queue).

Unit IDs below follow the current `STATUS.md` numbering. This review remains unsigned; the numbering correction does not record maintainer sign-off.

---

## Area-by-Area Architecture Findings

### 1. Service Boundaries & Deployment Shape (`06_ARCHITECTURE.md`, `DEC-007`)
- **Current state:** All backend services run in one FastAPI process (`backend/app/services/`).
- **Assessment:** Appropriate for the local/classroom simulator lab, provided internal module contracts remain decoupled and testable without HTTP wiring.
- **Resolution:** Formally recorded in `DEC-007` (`16_DECISIONS.md`) and documented in `06_ARCHITECTURE.md`.

### 2. Provider-Neutral Adapter Interfaces (`DEC-002`, `12_AI.md`, `09_BACKEND.md`)
- **Current state:**
  - `ModelAdapter` exists in `backend/app/services/generation.py`, but its signatures diverge from `12_AI.md` (returns `(code, circuit_description, explanation)` and `bool` health check instead of structured drafts with confidence notes and typed health status).
  - No `ExecutionProvider` adapter interface exists; `ExecutionService.execute` directly instantiates `AerSimulator`.
- **Risk:** Adding future open-model adapters or execution backends would couple tightly to concrete Qiskit Aer code.
- **Tracked remediation:** **Unit U5 (`feature/adapter-interfaces`)** — define `GenerationAdapter` and `ExecutionProvider` protocols, registry, local Aer provider, deterministic fake adapters, and a shared conformance test suite.

### 3. Orchestration Layer & No-Implicit-Escalation Boundary (`06_ARCHITECTURE.md`, `09_BACKEND.md`)
- **Current state:** `backend/app/api/router.py` directly coordinates generation, validation, execution, explanation, and persistence, and enforces simulator-only execution via inline `if` checks in both the router and `ExecutionService`.
- **Risk:** Escalation enforcement ("no implicit hardware execution", "no implicit public sharing") is spread across HTTP handlers rather than centralized in a testable orchestration boundary.
- **Tracked remediation:** **Unit U7 (`feature/orchestration-flow`)** — introduce `ExperimentOrchestrator` owning state transitions, explicit `ExecutionApproval` records invalidated on code edits, idempotency keys, and fail-closed hardware/sharing guards.

### 4. Static Validation, Execution Safety & Policy Filter (`12_AI.md`, `14_TESTING.md`, `20_SECURITY.md`)
- **Current state:**
  - AST import allowlisting (`qiskit`, `qiskit_aer.noise`, `math`) and restricted builtins are active.
  - `circuit_valid` currently checks only `"QuantumCircuit" in code_str` without constructing the circuit during validation.
  - Policy screening patterns are duplicated across `generation.py` and `validation.py` and rely on narrow regex phrases that miss broader cryptographic-attack phrasing.
  - Restricted `exec()` lacks qubit/depth/loop/wall-clock execution caps.
- **Tracked remediation:** **Unit U6 (`feature/validation-policy`)** — consolidate a shared `PolicyFilter`, add circuit-construction validation, enforce resource and timeout bounds, and add an adversarial policy test suite.
- **Update 2027-01-02:** Addressed. The shared filter, circuit construction during validation, and the test suite came with `DEC-014`. Qubit, operation, memory, and time limits came earlier with `DEC-008` and `DEC-010`. The "current state" above describes December 2026.

### 5. Versioned Private-by-Default Experiment Schema (`05_ROADMAP.md`, `09_BACKEND.md`, `DEC-003`)
- **Current state:** `ExperimentRecord` stores `schema_version="1.0.0"` inside `provenance` and defaults `SharingState.private=True`, but uses `extra="ignore"`, lacks load-time schema version validation/migrations, and stores a separate `private` boolean alongside individual sharing flags that could diverge.
- **Tracked remediation:** **Unit U4 (`feature/experiment-schema-v1`)** — elevate top-level `schema_version`, derive privacy from per-channel consent flags, publish a committed JSON Schema artifact, add load-time migration from `1.0.0`, and enforce provenance completeness tests.

### 6. Secret Isolation & CI Controls (`DEC-005`, `10_PIPELINE.md`, `20_SECURITY.md`)
- **Current state:** `.env` and `data/experiments/` are gitignored and untracked; CI runs `ruff`, `mypy`, `pytest`, `eslint`, `vitest`, and Vite build. However, CI lacks automated secret scanning, local pre-commit hooks are absent, and root `SECURITY.md` was missing.
- **Tracked remediation:**
  - `SECURITY.md` added in **Unit U0** (this unit).
  - Pre-commit hooks, tightened lint/type config, and `.env.example` cleanup in **Unit U1 (`chore/repo-hygiene`)**.
  - Dedicated `gitleaks` CI secret-scanning job and simulator-only CI guards in **Unit U2 (`chore/ci-secret-scanning`)**.

---

## Sign-Off Checklist (Maintainer Verification)

- [x] Documentation cross-references, scope boundaries, and ADRs (`DEC-006`, `DEC-007`) reviewed for consistency (Unit U0)
- [ ] Maintainer sign-off on Phase 0 architecture findings and `U0`–`U8` remediation sequence
- [ ] Post-remediation verification once Units `U1`–`U8` land on `main`
