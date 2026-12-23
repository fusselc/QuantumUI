# STATUS.md

Live project snapshot for human contributors and AI coding agents (Cursor, Codex, Google Antigravity, Claude Code). Update this file in the same pull request whenever phase status, active scope, or repo structure changes.

## Current Release & Phase

- **Repository:** `https://github.com/fusselc/QuantumUI`
- **Current version:** `0.1.0` (local simulator lab)
- **Active phase:** Phase 0 (Foundation) closing & Phase 1 (Private Simulator Lab MVP) gap-closing (`DEC-006`)
- **Last updated:** 2026-12-23

## What Is Built Today (v0.1.0 Baseline + Early Phase 2 Features)

Phase status is tracked strictly against the outcome-based exit criteria in `docs/05_ROADMAP.md` (see `DEC-006` in `docs/16_DECISIONS.md`). Several Phase 2 learning capabilities landed early in the repository, while formal Phase 0/1 architecture, security, schema, and usability exit criteria are being closed in ordered units (`U0`–`U8`).

- Offline natural-language template matcher with 8 curated templates: 5 foundational templates (superposition, Bell entanglement, phase shift, interference, phase flip) and 3 local Aer noise templates (depolarizing Bell state, asymmetric readout error on superposition, and amplitude/phase damping decoherence). Unknown prompts fail closed in plain English. Generation and execution now go through `GenerationAdapter` / `ExecutionProvider` protocols and a fail-closed registry (`offline_generator`, `aer_simulator`).
- AST static validation with tight import allowlisting (`qiskit`, `qiskit_aer.noise`, `math`) and cryptographic-attack/offensive-security refusal.
- Local Qiskit Aer simulator execution supporting both ideal and `NoiseModel` runs with optional deterministic seeding, noise & depth telemetry, per-experiment `execution_history`, and noise-aware 3-level explanations (beginner, intermediate, technical).
- File-backed atomic private experiment store with versioned `ExperimentRecord` schema `1.1.0`, load-time migrations from unversioned/`1.0.0` files, derived private-by-default sharing state, committed JSON Schema, version history, and runnable `.ipynb` notebook export.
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
│   └── workflows/ci.yml            # CI checks (gitleaks secret-scan; backend ruff, mypy, pytest on ubuntu+windows matrix — 83% coverage floor ubuntu-enforced, windows report-only, matrix defined in U3b Unit 4 but not yet run on GitHub pending push approval; frontend lint, test, build; docker-build)
├── backend/app/
│   ├── main.py                     # FastAPI app, CORS, RFC 9457 error handling
│   ├── api/router.py               # /v1/templates, /v1/experiments, /v1/providers
│   ├── models/schemas.py           # Pydantic schemas
│   ├── models/json_schema.py       # Canonical ExperimentRecord 1.1.0 JSON Schema export
│   ├── models/experiment_record.v1.1.0.schema.json  # Committed ExperimentRecord JSON Schema
│   └── services/                   # validation, generation, execution, adapters, registry, aer_provider, fake_adapters, sandbox_policy, sandbox_runner, sandbox_worker, sandbox_contract, noise_serialization, explanation, store, schema_migrate, export, templates
├── frontend/src/
│   ├── api/client.ts               # Typed API client
│   ├── types/index.ts              # Shared TypeScript interfaces
│   ├── utils/lineDiff.ts           # Pure-TypeScript LCS line diff helper
│   ├── styles/                     # WCAG 2.2 AA design tokens
│   └── components/                 # StatusBadge, PromptBox, TemplateCard, CircuitVisualizer, CodePanel, CodeDiffPanel, ExecutionControlBar, ResultPanel, ResultComparisonPanel, SharingPanel
├── tests/                          # Backend pytest suite (test_adapter_conformance, test_api, test_ci_guards, test_execution, test_execution_sandbox, test_experiment_schema, test_generation, test_golden_eval, test_sandbox_contract, test_store_and_export, test_validation) + evals/ (golden_prompts.json, runner.py) + fixtures/experiment_records/
└── docs/                           # Reference specs (00_PROJECT.md .. 21_FRONTEND.md) & reviews/
```

## Explicitly Out of Scope Right Now

Do not implement any of the following until `STATUS.md` and `IMPLEMENTATION_PLAN.md` explicitly open that phase:

- Real quantum hardware execution (IBM Quantum / Qiskit Runtime tokens or job submission)
- Hosted language-model API calls or external provider credentials
- Public community dataset publishing, social media posting, or arXiv submission packaging

## Open Phase 0 Risks

- **Local-mode execution sandbox is defense-in-depth only — multi-tenant hosting requires OS/container isolation (`DEC-008`, amended 2026-12-15 for U3b):** Unit `U3` (`feature/execution-sandbox`) eliminated in-process `exec()` in `backend/app/services/execution.py` and added closed symbol proxies, AST file-I/O/attribute bans, a scrubbed-env `python -I` subprocess (10s shared child budget since U3b Unit 3), Windows Job Object / Linux `RLIMIT_AS` memory caps, QPY/JSON-only return data, and a `sys.addaudithook` tripwire. U3b (`fix/sandbox-hardening`, Units 1–4, pushed to origin) then moved transpile-depth + Aer simulation into the child in simulate mode (pre-tripwire priming; tripwire unchanged), added the decompose-expanded 5000-operation child gate, runner QPY decoded-length/single-circuit hardening, parent-side counts validation, and the ubuntu+windows CI matrix (defined; **not yet run on GitHub — the workflow triggers on main/PR only, so pushing this branch does not run it**). Residual limitations: `sys.addaudithook` is a tripwire (not a boundary against native C/C++ extensions); macOS Mach VM does not enforce `RLIMIT_AS` (darwin has no OS memory cap — open limitation, no macOS CI leg); QPY loading still runs in the parent in both modes (bounded by the child gate plus 10 MiB stdout/decode caps); the Ubuntu CI leg has not yet exercised Aer-in-child under `RLIMIT_AS` post-priming or cross-platform seeded 20-qubit determinism on GitHub; direct `repeat()` circuits fail safely in-child with a plain-English message (a `repeat()` block cannot be run directly; build it with `compose()` instead) because simulation intentionally runs the original circuit (transpile is depth-only; the parent maps the internal Aer `unknown instruction: circuit-*` trigger to that message). **Gate:** Hosted multi-tenant mode MUST implement Option C (`--network=none --read-only` container or `nsjail`/`bubblewrap`) before serving untrusted multi-user traffic.

## Active Task Queue (Phase 0 Exit & Phase 1 Gap-Closing)

1. ~~**U0 (`docs/phase0-consistency`):** Resolve doc cross-reference errors, remove `[web:NNN]` placeholders, align `00_PROJECT.md`/`13_API.md` scope, add `SECURITY.md` and Phase 0 architecture review, record `DEC-006`/`DEC-007`, and re-baseline `STATUS.md`/`18_CHANGELOG.md`.~~ *(Completed)*
2. ~~**U1 (`chore/repo-hygiene`):** Add `.pre-commit-config.yaml`, `.gitleaks.toml`, `.dockerignore`, CI `secret-scan` and `docker-build` jobs, tighten ruff/mypy checks, harden `.gitignore`, consolidate root `pyproject.toml`/`requirements.txt`, delete `backend/` duplicates, and document secrets handling.~~ *(Completed)*
3. ~~**U2 (`chore/ci-hardening`):** Normalize Python formatting with `ruff format`, add `pytest-cov` baseline floor (`83%`, measured `83.82%`), enforce `QUANTUMUI_HARDWARE_ENABLED="false"` + `pytest -m "not hardware"`, add `tests/test_ci_guards.py`, and document the Phase 0 `exec()` sandboxing risk.~~ *(Completed)*
4. ~~**U3 (`feature/execution-sandbox`):** Isolate local circuit construction in a scrubbed-env `python -I` subprocess (`sandbox_policy.py`, `sandbox_runner.py`, `sandbox_worker.py`, `noise_serialization.py`) with closed `FrozenModuleProxy` allowlisting, AST bans, early `MAX_SIMULATOR_QUBITS` guards, 5s timeout, Windows/Linux memory caps, `sys.addaudithook` tripwire, 37 adversarial & unit tests (`tests/test_execution_sandbox.py`), and `DEC-008`.~~ *(Completed)*
5. ~~**U3b (`fix/sandbox-hardening`):** Harden the local sandbox after U3 — pin exact seeded execution baselines (Unit 1); add the child decompose-expanded 5000-operation gate and runner QPY decoded-length/single-circuit checks (Unit 2); move transpile-depth + Aer simulation into the child in simulate mode with pre-tripwire priming, parent-side counts validation, and the 5s→10s shared timeout (Unit 3, spike-gated); define the ubuntu+windows backend CI matrix (83% floor ubuntu-only, windows report-only) and platform-limits/adversarial completion tests (Unit 4); record the verified end-state in `DEC-008` (amended 2026-12-15), `20_SECURITY.md`, this file, and `18_CHANGELOG.md` (Unit 5).~~ *(Completed locally; not yet pushed — GitHub CI matrix defined but not yet run, pending user push approval)*
6. ~~**U4 (`feature/experiment-schema-v1`):** Elevate top-level versioned `ExperimentRecord` schema (`1.1.0`), load-time migrations, derived privacy state, committed JSON Schema, and provenance completeness tests.~~ *(Completed)*
7. ~~**U5 (`feature/adapter-interfaces`):** Define `GenerationAdapter` and `ExecutionProvider` protocols, registry, local Aer provider, deterministic fake adapters, and conformance tests.~~ *(Completed)*
8. **U6 (`feature/validation-policy`):** Consolidate shared `PolicyFilter`, add circuit-construction validation and resource/timeout caps, and add adversarial policy tests.
9. **U7 (`feature/orchestration-flow`):** Add `ExperimentOrchestrator` enforcing explicit approval and no-implicit-escalation boundaries, align `/v1/` endpoints, and remove synthetic rate-limit headers.
10. **U8 (`feature/first-experiment-ui`):** Align first-experiment flow and token-based CSS with `07_UX_SPEC.md`/`08_GUI_SPEC.md` WCAG 2.2 baseline, add keyboard-only tests, and provide a beginner usability test protocol (`<=10 min` exit evidence).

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
