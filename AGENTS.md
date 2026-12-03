# AGENTS.md

## Start Here
Before making changes, read **`STATUS.md`** to verify the active phase, repository map, and what is currently in or out of scope. This file defines QuantumUI's permanent product mission and non-negotiable rules; `STATUS.md` defines what is active in the current release.

## Who You Are Working For
You are building **QuantumUI** — an open-source, no-code interface where users who don't know Qiskit, Python, or quantum mechanics can design, execute, and understand real quantum computing experiments.

**This is strictly an educational science tool. It contains zero offensive or defensive cybersecurity features and must never generate cryptographic attack tools.**

---

## Long-Term Product Capabilities
*(Check `STATUS.md` before implementing capabilities beyond the current local simulator phase.)*

1. **Interactive Web GUI:** Ready-made templates, natural-language prompt box, suggestion chips, and live circuit viewer.
2. **NL-to-Qiskit Translation:** Converts user prompts to valid Qiskit code using swappable model adapters (offline template matcher in v0.1.0; self-hosted open models and user-provided API keys in later phases).
3. **Simulator-First Execution:** Executes on local Qiskit Aer simulators by default. Real hardware execution is a later phase and always requires explicit user confirmation.
4. **Automated Documentation:** Auto-documents hypotheses, circuits, execution telemetry, and 3-level explanations.
5. **Notebook Export:** Generates clean Jupyter notebooks (`.ipynb`) compatible with Jupyter and Google Colab.
6. **Opt-In Community Dataset (Later Phase):** Explicit per-experiment consent controls for repository, dataset, and social sharing.

---

## Non-Negotiable Rules

### ALWAYS DO:
- Write natural-language-to-Qiskit generation that fails safely and explains errors in plain English.
- Treat API keys and credentials as sensitive; never log or commit them.
- Enforce AST static validation before code execution.
- Maintain immutable version history for code edits.
- Pair all visual circuit renderings with text-based operational descriptions for screen readers (WCAG 2.2 AA).
- Default all new experiments to local simulators.
- Work on short-lived branches (`feature/`, `fix/`, `chore/`, `docs/`) and update relevant docs in the same PR.

### NEVER DO:
- NEVER generate code for Shor's algorithm RSA cracking, key exfiltration, or cryptographic attacks.
- NEVER execute jobs on real hardware without explicit user confirmation.
- NEVER publish or share an experiment without per-experiment opt-in consent.
- NEVER store secrets in frontend state or `localStorage`.

---

## Where to Read Next
- Live Status & Active Tasks: `STATUS.md`
- Phase Blueprint: `IMPLEMENTATION_PLAN.md`
- Architecture: `docs/06_ARCHITECTURE.md`
- Backend & Schemas: `docs/09_BACKEND.md`
- AI Model Adapters: `docs/12_AI.md`
- Testing & Release Gates: `docs/14_TESTING.md`
- ADR Decisions: `docs/16_DECISIONS.md`
- Development Workflow: `docs/19_DEVELOPMENT_WORKFLOW.md`
- Security & Threat Model: `docs/20_SECURITY.md`
- Frontend Specs: `docs/21_FRONTEND.md` & `docs/08_GUI_SPEC.md`
