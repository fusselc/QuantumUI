# STATUS.md

Live project snapshot for human contributors and AI coding agents (Cursor, Codex, Google Antigravity, Claude Code). Update this file in the same pull request whenever phase status, active scope, or repo structure changes.

## Current Release & Phase

- **Repository:** `https://github.com/fusselc/QuantumUI`
- **Current version:** `0.1.0` (Phase 1, Phase 1.5, and Phase 2 complete)
- **Active focus:** Phase 2 — Trust and Learning Depth complete; ready to plan Phase 3 (Connected Workspaces)
- **Last updated:** 2026-12-09

## What Is Built Today (v0.1.0 + Phase 2 Complete)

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
├── IMPLEMENTATION_PLAN.md          # Phase blueprint & handover details
├── README.md / INSTALL.md          # Public overview & local setup
├── .cursor/rules/quantumui.mdc     # Cursor auto-load rule pointer
├── .github/
│   ├── dependabot.yml              # Weekly grouped dependency updates (pip, npm, github-actions)
│   └── workflows/ci.yml            # CI checks (backend ruff, mypy, pytest; frontend lint, test, build)
├── backend/app/
│   ├── main.py                     # FastAPI app, CORS, RFC 9457 error handling
│   ├── api/router.py               # /v1/templates, /v1/experiments, /v1/providers
│   ├── models/schemas.py           # Pydantic schemas
│   └── services/                   # validation, generation, execution, explanation, store, export, templates
├── frontend/src/
│   ├── api/client.ts               # Typed API client
│   ├── types/index.ts              # Shared TypeScript interfaces
│   ├── utils/lineDiff.ts           # Pure-TypeScript LCS line diff helper
│   ├── styles/                     # WCAG 2.2 AA design tokens
│   └── components/                 # StatusBadge, PromptBox, TemplateCard, CircuitVisualizer, CodePanel, CodeDiffPanel, ExecutionControlBar, ResultPanel, ResultComparisonPanel, SharingPanel
├── tests/                          # Backend pytest suite (test_api, test_execution, test_generation, test_golden_eval, test_store_and_export, test_validation) + evals/ (golden_prompts.json, runner.py)
└── docs/                           # Reference specs (00_PROJECT.md .. 21_FRONTEND.md)
```

## Explicitly Out of Scope Right Now

Do not implement any of the following until `STATUS.md` and `IMPLEMENTATION_PLAN.md` explicitly open that phase:

- Real quantum hardware execution (IBM Quantum / Qiskit Runtime tokens or job submission)
- Hosted language-model API calls or external provider credentials
- Public community dataset publishing, social media posting, or arXiv submission packaging

## Active Task Queue (Phase 2 — Trust and Learning Depth)

*(Phase 1.5 prerequisites — CI & Dependabot hardening, coordinated `/frontend` dependency upgrade, and frontend ESLint + Vitest + axe tests — are complete.)*

1. ~~**Noise-oriented local Aer templates:** Add `qiskit_aer.noise` (`NoiseModel`) execution support, tight import allowlisting, noise telemetry, noise-aware 3-level explanations, and curated noisy Bell / readout-error / decoherence templates.~~ *(Completed)*
2. ~~**Side-by-side result comparisons:** Compare measurement histograms and telemetry across two local simulator runs (e.g., ideal vs. noisy or before/after code edits).~~ *(Completed)*
3. ~~**"What changed?" code diff view:** Surface an accessible diff and provenance summary whenever a user edits AI-generated or template Qiskit code.~~ *(Completed)*
4. ~~**Golden-set Qiskit evaluation suite:** Add an automated evaluation harness checking syntax, import allowlists, circuit validity, simulator execution, explanation structure, and safety/refusal policy across a curated prompt suite.~~ *(Completed)*

## Verification Commands

```bash
# Backend tests (required today — includes golden-set evaluation suite)
pytest

# Run golden-set Qiskit evaluation suite directly or print category summary
pytest tests/test_golden_eval.py
python tests/evals/runner.py

# Backend lint & type check (enforced in CI; install dev extras via: pip install -e ".[dev]")
ruff check backend tests
mypy backend

# Frontend build & type check (required today)
cd frontend && npm run build

# Frontend lint & tests (enforced in CI)
cd frontend && npm run lint && npm test
```
