# STATUS.md

Live project snapshot for human contributors and AI coding agents (Cursor, Codex, Google Antigravity, Claude Code). Update this file in the same pull request whenever phase status, active scope, or repo structure changes.

## Current Release & Phase

- **Repository:** `https://github.com/fusselc/QuantumUI`
- **Current version:** `0.1.0` (local simulator lab)
- **Active phase:** Phase 0 (Foundation) closing & Phase 1 (Private Simulator Lab MVP) gap-closing (`DEC-006`)
- **Last updated:** 2026-12-14

## What Is Built Today (v0.1.0 Baseline + Early Phase 2 Features)

Phase status is tracked strictly against the outcome-based exit criteria in `docs/05_ROADMAP.md` (see `DEC-006` in `docs/16_DECISIONS.md`). Several Phase 2 learning capabilities landed early in the repository, while formal Phase 0/1 architecture, security, schema, and usability exit criteria are being closed in ordered units (`U0`–`U8`).

- Offline natural-language template matcher with 8 curated templates: 5 foundational templates (superposition, Bell entanglement, phase shift, interference, phase flip) and 3 local Aer noise templates (depolarizing Bell state, asymmetric readout error on superposition, and amplitude/phase damping decoherence). Unknown prompts fail closed in plain English.
- AST static validation with tight import allowlisting (`qiskit`, `qiskit_aer.noise`, `math`) and cryptographic-attack/offensive-security refusal.
- Local Qiskit Aer simulator execution supporting both ideal and `NoiseModel` runs with optional deterministic seeding, noise & depth telemetry, per-experiment `execution_history`, and noise-aware 3-level explanations (beginner, intermediate, technical).
- File-backed atomic private experiment store with version history and runnable `.ipynb` notebook export.
- React + TypeScript + Vite frontend with noisy vs. ideal simulation badges (`ResultPanel.tsx`), accessible side-by-side run comparison (`ResultComparisonPanel.tsx`), and an accessible "What changed?" code diff & provenance view (`CodeDiffPanel.tsx` + pure-TS LCS helper `utils/lineDiff.ts`); `ExecutionControlBar.tsx` and `SharingPanel.tsx` remain local-only scaffolding (hardware execution and public sharing are inactive).
- Automated golden-set Qiskit evaluation suite (`tests/evals/golden_prompts.json`, `tests/evals/runner.py`, `tests/test_golden_eval.py`) verifying routing, AST validation, deterministic local Aer execution, noise telemetry, 3-level explanations, fail-closed unmatched prompts, and cryptographic-attack refusals.

## Repository Map

```text
QuantumUI/
├── AGENTS.md                       # Permanent agent rules & safety boundaries
├── STATUS.md                       # This file: live status & active task queue
├── SECURITY.md                     # Private vulnerability reporting policy
├── IMPLEMENTATION_PLAN.md          # Phase blueprint & handover details
├── README.md / INSTALL.md          # Public overview & local setup
├── .pre-commit-config.yaml         # Local pre-commit hooks (gitleaks, ruff, YAML/TOML/whitespace checks)
├── .gitleaks.toml                  # Gitleaks secret-scanning configuration
├── .dockerignore                   # Docker build context exclusions (excludes .env, .venv, node_modules)
├── .cursor/rules/quantumui.mdc     # Cursor auto-load rule pointer
├── .github/
│   ├── dependabot.yml              # Weekly grouped dependency updates (pip, npm, github-actions)
│   └── workflows/ci.yml            # CI checks (gitleaks secret-scan; backend ruff, mypy, pytest; frontend lint, test, build; docker-build)
├── backend/app/
│   ├── main.py                     # FastAPI app, CORS, RFC 9457 error handling
│   ├── api/router.py               # /v1/templates, /v1/experiments, /v1/providers
│   ├── models/schemas.py           # Pydantic schemas
│   └── services/                   # validation, generation, execution, sandbox_policy, sandbox_runner, sandbox_worker, noise_serialization, explanation, store, export, templates
├── frontend/src/
│   ├── api/client.ts               # Typed API client
│   ├── types/index.ts              # Shared TypeScript interfaces
│   ├── utils/lineDiff.ts           # Pure-TypeScript LCS line diff helper
│   ├── styles/                     # WCAG 2.2 AA design tokens
│   └── components/                 # StatusBadge, PromptBox, TemplateCard, CircuitVisualizer, CodePanel, CodeDiffPanel, ExecutionControlBar, ResultPanel, ResultComparisonPanel, SharingPanel
├── tests/                          # Backend pytest suite (test_api, test_ci_guards, test_execution, test_execution_sandbox, test_generation, test_golden_eval, test_store_and_export, test_validation) + evals/ (golden_prompts.json, runner.py)
└── docs/                           # Reference specs (00_PROJECT.md .. 21_FRONTEND.md) & reviews/
```

## Explicitly Out of Scope Right Now

Do not implement any of the following until `STATUS.md` and `IMPLEMENTATION_PLAN.md` explicitly open that phase:

- Real quantum hardware execution (IBM Quantum / Qiskit Runtime tokens or job submission)
- Hosted language-model API calls or external provider credentials
- Public community dataset publishing, social media posting, or arXiv submission packaging

## Open Phase 0 Risks

- **Local-mode execution sandbox is defense-in-depth only — multi-tenant hosting requires OS/container isolation (`DEC-008`):** Unit `U3` (`feature/execution-sandbox`) eliminated in-process `exec()` in `backend/app/services/execution.py` and added closed symbol proxies, AST file-I/O/attribute bans, a scrubbed-env `python -I` subprocess with 5s timeout, Windows Job Object / Linux `RLIMIT_AS` memory caps, QPY/JSON-only return data, and a `sys.addaudithook` tripwire. Residual limitations: `sys.addaudithook` is a tripwire (not a boundary against native C/C++ extensions), macOS Mach VM does not enforce `RLIMIT_AS`, and QPY loading + Aer simulation still run in the parent process. **Gate:** Hosted multi-tenant mode MUST implement Option C (`--network=none --read-only` container or `nsjail`/`bubblewrap`) before serving untrusted multi-user traffic.

## Active Task Queue (Phase 0 Exit & Phase 1 Gap-Closing)

1. ~~**U0 (`docs/phase0-consistency`):** Resolve doc cross-reference errors, remove `[web:NNN]` placeholders, align `00_PROJECT.md`/`13_API.md` scope, add `SECURITY.md` and Phase 0 architecture review, record `DEC-006`/`DEC-007`, and re-baseline `STATUS.md`/`18_CHANGELOG.md`.~~ *(Completed)*
2. ~~**U1 (`chore/repo-hygiene`):** Add `.pre-commit-config.yaml`, `.gitleaks.toml`, `.dockerignore`, CI `secret-scan` and `docker-build` jobs, tighten ruff/mypy checks, harden `.gitignore`, consolidate root `pyproject.toml`/`requirements.txt`, delete `backend/` duplicates, and document secrets handling.~~ *(Completed)*
3. ~~**U2 (`chore/ci-hardening`):** Normalize Python formatting with `ruff format`, add `pytest-cov` baseline floor (`83%`, measured `83.82%`), enforce `QUANTUMUI_HARDWARE_ENABLED="false"` + `pytest -m "not hardware"`, add `tests/test_ci_guards.py`, and document the Phase 0 `exec()` sandboxing risk.~~ *(Completed)*
4. ~~**U3 (`feature/execution-sandbox`):** Isolate local circuit construction in a scrubbed-env `python -I` subprocess (`sandbox_policy.py`, `sandbox_runner.py`, `sandbox_worker.py`, `noise_serialization.py`) with closed `FrozenModuleProxy` allowlisting, AST bans, early `MAX_SIMULATOR_QUBITS` guards, 5s timeout, Windows/Linux memory caps, `sys.addaudithook` tripwire, 37 adversarial & unit tests (`tests/test_execution_sandbox.py`), and `DEC-008`.~~ *(Completed)*
5. **U4 (`feature/experiment-schema-v1`):** Elevate top-level versioned `ExperimentRecord` schema (`1.1.0`), load-time migrations, derived privacy state, committed JSON Schema, and provenance completeness tests.
6. **U5 (`feature/adapter-interfaces`):** Define `GenerationAdapter` and `ExecutionProvider` protocols, registry, local Aer provider, deterministic fake adapters, and conformance tests.
7. **U6 (`feature/validation-policy`):** Consolidate shared `PolicyFilter`, add circuit-construction validation and resource/timeout caps, and add adversarial policy tests.
8. **U7 (`feature/orchestration-flow`):** Add `ExperimentOrchestrator` enforcing explicit approval and no-implicit-escalation boundaries, align `/v1/` endpoints, and remove synthetic rate-limit headers.
9. **U8 (`feature/first-experiment-ui`):** Align first-experiment flow and token-based CSS with `07_UX_SPEC.md`/`08_GUI_SPEC.md` WCAG 2.2 baseline, add keyboard-only tests, and provide a beginner usability test protocol (`<=10 min` exit evidence).

### Early Phase 2 Features Already In Tree
- Noise-oriented local Aer templates (`NoiseModel` execution, telemetry, and 3-level explanations)
- Side-by-side result comparisons (`ResultComparisonPanel.tsx`)
- "What changed?" code diff & provenance view (`CodeDiffPanel.tsx`, `utils/lineDiff.ts`)
- Golden-set Qiskit evaluation suite (`tests/evals/golden_prompts.json`, `tests/evals/runner.py`, `tests/test_golden_eval.py`)

## Verification Commands

```bash
# Backend tests (required today — simulator-only with coverage floor, includes golden-set evaluation suite)
pytest -m "not hardware" --cov=app --cov-report=term-missing --cov-fail-under=83

# Run golden-set Qiskit evaluation suite directly or print category summary
pytest tests/test_golden_eval.py
python tests/evals/runner.py

# Backend lint, formatting & type check (enforced in CI; install dev extras via: pip install -e ".[dev]")
ruff check backend tests
ruff format --check backend tests
mypy backend

# Frontend build & type check (required today)
cd frontend && npm run build

# Frontend lint & tests (enforced in CI)
cd frontend && npm run lint && npm test

# Local secret scan & pre-commit checks
gitleaks git --redact -v --config .gitleaks.toml
gitleaks dir --redact -v --config .gitleaks.toml .
pre-commit run --all-files
```
