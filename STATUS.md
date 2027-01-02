# STATUS.md

Live project snapshot for human contributors and AI coding agents (Cursor, Codex, Google Antigravity, Claude Code). Update this file in the same pull request whenever phase status, active scope, or repo structure changes.

## Current Release & Phase

- **Repository:** `https://github.com/fusselc/QuantumUI`
- **Current version:** `0.1.0` (local simulator lab)
- **Active phase:** Phase 0 (Foundation) closing & Phase 1 (Private Simulator Lab MVP) gap-closing (`DEC-006`)
- **Last updated:** 2027-01-02 (U5, U6 and U8 completed, but the beginner usability sessions have not been run; architecture review remains unsigned)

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
│   └── workflows/ci.yml            # CI checks (gitleaks secret-scan; backend ruff, mypy, pytest on ubuntu+windows matrix — 83% coverage floor ubuntu-enforced, windows report-only; enforced ubuntu-latest sandbox-integration real-container job; frontend lint, test, build; keyboard-only browser tests; docker-build)
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app, CORS, startup sandbox config validation, RFC 9457 error handling (422 & 503)
│   │   ├── api/router.py           # /v1/templates, /v1/experiments, /v1/providers
│   │   ├── models/schemas.py       # Pydantic schemas
│   │   ├── models/json_schema.py   # Canonical ExperimentRecord 1.1.0 JSON Schema export
│   │   ├── models/experiment_record.v1.1.0.schema.json  # Committed ExperimentRecord JSON Schema
│   │   └── services/               # policy, validation, generation, negation, prompt_fit, execution, adapters, registry, aer_provider, fake_adapters, circuit_metadata, container_runner, sandbox_policy, sandbox_runner, sandbox_worker, sandbox_contract, noise_serialization, explanation, store, schema_migrate, export, templates
│   └── sandbox/                    # Option C disposable Linux worker image (Dockerfile, requirements.txt, entrypoint.py) & host-managed AF_UNIX broker (broker.py)
├── frontend/e2e/                   # Keyboard-only browser tests (Playwright)
├── frontend/src/
│   ├── api/client.ts               # Typed API client
│   ├── types/index.ts              # Shared TypeScript interfaces
│   ├── utils/lineDiff.ts           # Pure-TypeScript LCS line diff helper
│   ├── utils/experimentState.ts    # Editor code, unchecked edits, and stale results
│   ├── utils/glossary.ts           # Terms defined in beginner explanations
│   ├── styles/                     # WCAG 2.2 AA design tokens
│   └── components/                 # StatusBadge, PromptBox, TemplateCard, CircuitVisualizer, CodePanel, CodeDiffPanel, ExecutionControlBar, ResultPanel, ResultComparisonPanel, ScrollRegion, SharingPanel, ActionButton, WelcomePanel, ExplanationPanel, CodeSection, TryNextPanel, Definition
├── tests/                          # Backend pytest suite (test_adapter_conformance, test_api, test_ci_guards, test_container_runner, test_execution, test_execution_sandbox, test_experiment_schema, test_explanation, test_generation, test_golden_eval, test_learner_prompts, test_policy, test_sandbox_contract, test_store_and_export, test_validation) + integration/test_docker_sandbox.py + evals/ (golden_prompts.json, runner.py) + fixtures/experiment_records/
└── docs/                           # Reference specs (00_PROJECT.md .. 22_USABILITY_TEST.md) & reviews/
```

## Explicitly Out of Scope Right Now

Do not implement any of the following until `STATUS.md` and `IMPLEMENTATION_PLAN.md` explicitly open that phase:

- Real quantum hardware execution (IBM Quantum / Qiskit Runtime tokens or job submission)
- Hosted language-model API calls or external provider credentials
- Public community dataset publishing, social media posting, or arXiv submission packaging

Latest recorded main verification: [Dec. 24 CI run](https://github.com/fusselc/QuantumUI/actions/runs/51650118777), all six jobs passed including the real Linux sandbox integration job. This does not replace the unsigned architecture review.

## Open Phase 0 Risks

- **Execution sandbox posture & remaining limitations (`DEC-008`, `DEC-010`):**
  - **Local default (`QUANTUMUI_SANDBOX_MODE=local`, `DEC-008`):** Zero-Docker single-user development remains the default via the scrubbed-env `python -I` subprocess sandbox (`sandbox_runner.py`, `sandbox_worker.py`) with closed `FrozenModuleProxy` allowlisting, AST bans, 20-qubit / 5000 top-level & decompose-expanded op caps, 10 s shared timeout, Windows Job Object / Linux `RLIMIT_AS` caps, and `sys.addaudithook` tripwire. Residual local-mode limitations remain: `sys.addaudithook` is a tripwire (not a native C/C++ boundary), **macOS (`darwin`) Mach VM does not enforce `RLIMIT_AS` (no OS memory cap on macOS)**, and local mode still deserializes QPY on the host.
  - **Option C disposable Linux container isolation (`QUANTUMUI_SANDBOX_MODE=container`, `DEC-010`, PR 1 + PR 2):** Dedicated non-root (`10001:10001`) `python:3.11-slim` worker image (`backend/sandbox/Dockerfile`, `entrypoint.py`), host-managed `AF_UNIX` broker (`backend/sandbox/broker.py`, no `docker.sock` in FastAPI or worker containers), fixed policy (`--rm --network none --read-only --tmpfs /tmp:rw,size=64m --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64`), 10 s deadline, explicit `docker rm -f` cleanup, fail-closed Linux `RLIMIT_AS`/`RLIMIT_CPU` verification inside the container, QPY and `NoiseModel` reconstruction confined inside the container, JSON-only `SandboxExecutionContract` (`<= 10 MiB` streaming cap), fail-closed HTTP `503` (`SandboxUnavailableError`) with zero silent fallback to subprocess, and enforced `sandbox-integration` CI job on `ubuntu-latest`. Verified `ubuntu-latest` spike baseline: ~153 MiB image, ~40 s build, ~0.90–0.96 s median wall time, 74–79 MiB peak cgroup memory, non-conflicting ~1.71 GiB inner `RLIMIT_AS` vs. 1 GiB cgroup `memory.max`.
  - **Remaining container/architecture gates:** Standard `runc` containers share the host Linux kernel — hostile public multi-tenant deployments should evaluate a `gVisor` (`runsc`) or microVM runtime gate before public internet exposure. Direct `repeat()` circuits without `compose()` continue to fail safely with plain-English guidance. The Phase 0 core architecture review (`docs/reviews/2026-12-architecture-review.md`) remains open and unsigned pending maintainer sign-off.

## Active Task Queue (Phase 0 Exit & Phase 1 Gap-Closing)

1. ~~**U0 (`docs/phase0-consistency`):** Resolve doc cross-reference errors, remove `[web:NNN]` placeholders, align `00_PROJECT.md`/`13_API.md` scope, add `SECURITY.md` and Phase 0 architecture review, record `DEC-006`/`DEC-007`, and re-baseline `STATUS.md`/`18_CHANGELOG.md`.~~ *(Completed)*
2. ~~**U1 (`chore/repo-hygiene`):** Add `.pre-commit-config.yaml`, `.gitleaks.toml`, `.dockerignore`, CI `secret-scan` and `docker-build` jobs, tighten ruff/mypy checks, harden `.gitignore`, consolidate root `pyproject.toml`/`requirements.txt`, delete `backend/` duplicates, and document secrets handling.~~ *(Completed)*
3. ~~**U2 (`chore/ci-hardening`):** Normalize Python formatting with `ruff format`, add `pytest-cov` baseline floor (`83%`, measured `83.82%`), enforce `QUANTUMUI_HARDWARE_ENABLED="false"` + `pytest -m "not hardware"`, add `tests/test_ci_guards.py`, and document the Phase 0 `exec()` sandboxing risk.~~ *(Completed)*
4. ~~**U3 (`feature/execution-sandbox`):** Isolate local circuit construction in a scrubbed-env `python -I` subprocess (`sandbox_policy.py`, `sandbox_runner.py`, `sandbox_worker.py`, `noise_serialization.py`) with closed `FrozenModuleProxy` allowlisting, AST bans, early `MAX_SIMULATOR_QUBITS` guards, 5s timeout, Windows/Linux memory caps, `sys.addaudithook` tripwire, 37 adversarial & unit tests (`tests/test_execution_sandbox.py`), and `DEC-008`.~~ *(Completed)*
5. ~~**U3b (`fix/sandbox-hardening`):** Harden the local sandbox after U3 — pin exact seeded execution baselines (Unit 1); add the child decompose-expanded 5000-operation gate and runner QPY decoded-length/single-circuit checks (Unit 2); move transpile-depth + Aer simulation into the child in simulate mode with pre-tripwire priming, parent-side counts validation, and the 5s→10s shared timeout (Unit 3, spike-gated); define the ubuntu+windows backend CI matrix (83% floor ubuntu-only, windows report-only) and platform-limits/adversarial completion tests (Unit 4); record the verified end-state in `DEC-008` (amended 2026-12-15), `20_SECURITY.md`, this file, and `18_CHANGELOG.md` (Unit 5).~~ *(Completed on main; Ubuntu and Windows backend jobs passed on the Dec. 24 main CI run)*
6. ~~**U4 (`feature/experiment-schema-v1`):** Elevate top-level versioned `ExperimentRecord` schema (`1.1.0`), load-time migrations, derived privacy state, committed JSON Schema, and provenance completeness tests.~~ *(Completed)*
7. ~~**U5 (`feature/adapter-interfaces`):** Define `GenerationAdapter` and `ExecutionProvider` protocols, registry, local Aer provider, deterministic fake adapters, and conformance tests.~~ *(Completed)*
8. ~~**U6 (`feature/validation-policy`):** Consolidate shared `PolicyFilter`, add circuit-construction validation and resource/timeout caps, and add adversarial policy tests.~~ *(Completed: `DEC-014`, `services/policy.py`, `tests/test_policy.py`; execution caps came earlier with `DEC-008`/`DEC-010`)*
9. **U7 (`feature/orchestration-flow`):** Add `ExperimentOrchestrator` enforcing explicit approval and no-implicit-escalation boundaries, and align `/v1/` endpoints. Synthetic local `X-RateLimit-*` placeholder headers have already been removed; remaining U7 work is orchestration and approval.
10. ~~**U8 (`feature/first-experiment-ui`):** Align first-experiment flow and token-based CSS with `07_UX_SPEC.md`/`08_GUI_SPEC.md` WCAG 2.2 baseline, add keyboard-only tests, and provide a beginner usability test protocol.~~ *(Completed: `DEC-012`, `DEC-013`, `frontend/e2e/`, and `docs/22_USABILITY_TEST.md`)*

**Still open for Phase 1:** the beginner usability criterion (`<=10 min`). The script is ready, but it needs sessions with five beginners. No results exist yet.

### Early Phase 2 Features Already In Tree
- Noise-oriented local Aer templates (`NoiseModel` execution, telemetry, and 3-level explanations)
- Side-by-side result comparisons (`ResultComparisonPanel.tsx`)
- "What changed?" code diff & provenance view (`CodeDiffPanel.tsx`, `utils/lineDiff.ts`)
- Golden-set Qiskit evaluation suite (`tests/evals/golden_prompts.json`, `tests/evals/runner.py`, `tests/test_golden_eval.py`)

## Verification Commands

```bash
# Backend tests (required today — simulator-only without Docker, enforced 83% coverage floor on Ubuntu)
pytest -m "not hardware and not container_integration" --cov=app --cov-report=term-missing --cov-fail-under=83

# Real-container isolation integration tests (Linux host with Docker; enforced in CI sandbox-integration job)
docker build -f backend/sandbox/Dockerfile -t quantumui-sandbox-worker:ci .
QUANTUMUI_SANDBOX_IMAGE=quantumui-sandbox-worker:ci pytest -m container_integration -v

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

# Keyboard-only browser tests (enforced in CI; activate the Python environment first, ports 8000 and 5173 free)
cd frontend && npx playwright install chromium && npm run e2e

# Local secret scan & pre-commit checks
gitleaks git --redact -v --config .gitleaks.toml
gitleaks dir --redact -v --config .gitleaks.toml .
pre-commit run --all-files
```
