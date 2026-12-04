# STATUS.md

Live project snapshot for human contributors and AI coding agents (Cursor, Codex, Google Antigravity, Claude Code). Update this file in the same pull request whenever phase status, active scope, or repo structure changes.

## Current Release & Phase

- **Repository:** `https://github.com/fusselc/QuantumUI`
- **Current version:** `0.1.0` (Phase 1 — Private Simulator Lab MVP)
- **Active focus:** Phase 1.5 complete (CI hardening, frontend dependency upgrade, and frontend/a11y test setup); ready to open Phase 2 (Trust and Learning Depth)
- **Last updated:** 2026-12-03

## What Is Built Today (v0.1.0)

- Offline natural-language template matcher with 5 curated templates (superposition, Bell entanglement, phase shift, interference, phase flip). Unknown prompts fail closed in plain English.
- AST static validation, import restrictions, and cryptographic-attack/offensive-security refusal.
- Local Qiskit Aer simulator execution with transpilation telemetry and 3-level explanations (beginner, intermediate, technical).
- File-backed atomic private experiment store with version history and runnable `.ipynb` notebook export.
- React + TypeScript + Vite frontend (`ExecutionControlBar.tsx` and `SharingPanel.tsx` exist as local-only scaffolding; hardware execution and public sharing are inactive in v0.1.0).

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
│   ├── styles/                     # WCAG 2.2 AA design tokens
│   └── components/                 # StatusBadge, PromptBox, TemplateCard, CircuitVisualizer, CodePanel, ExecutionControlBar, ResultPanel, SharingPanel
├── tests/                          # Backend pytest suite (test_api, test_execution, test_generation, test_store_and_export, test_validation)
└── docs/                           # Reference specs (00_PROJECT.md .. 21_FRONTEND.md)
```

## Explicitly Out of Scope Right Now

Do not implement any of the following until `STATUS.md` and `IMPLEMENTATION_PLAN.md` explicitly open that phase:

- Real quantum hardware execution (IBM Quantum / Qiskit Runtime tokens or job submission)
- Hosted language-model API calls or external provider credentials
- Public community dataset publishing, social media posting, or arXiv submission packaging

## Active Task Queue (Next Up)

1. ~~**CI & Dependabot hardening:** Add `ruff`, `mypy`, pip/npm caching, `concurrency`, and read-only permissions to `.github/workflows/ci.yml`; add `.github/dependabot.yml` grouping minor/patch updates separately from major bumps.~~ *(Completed)*
2. ~~**Coordinated `/frontend` dependency upgrade:** Upgrade `vite`, `@vitejs/plugin-react`, and `source-map-js` (CVE-2026-93749) together and regenerate `frontend/package-lock.json` cleanly.~~ *(Completed)*
3. ~~**Frontend linting & tests:** Install `eslint` so `npm run lint` works, and add Vitest + React Testing Library + `axe-core` with an `npm test` script wired into CI.~~ *(Completed)*
4. **Phase 2 (once Tasks 1-3 are green):** Noise-oriented Aer templates, side-by-side result comparisons, "what changed?" code diff view, and golden-set Qiskit evaluation suite.

## Verification Commands

```bash
# Backend tests (required today)
pytest

# Backend lint & type check (enforced in CI; install dev extras via: pip install -e ".[dev]")
ruff check backend tests
mypy backend

# Frontend build & type check (required today)
cd frontend && npm run build

# Frontend lint & tests (enforced in CI)
cd frontend && npm run lint && npm test
```
