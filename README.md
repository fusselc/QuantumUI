# QuantumUI

[![CI](https://github.com/fusselc/QuantumUI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/fusselc/QuantumUI/actions/workflows/ci.yml)
[![Code license: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)

**A private, simulator-first quantum lab for learning by doing.**

Choose a reviewed experiment or describe one in plain language, inspect its Qiskit circuit, run it on your own computer and understand the result at your preferred level of detail.

```mermaid
flowchart LR
  A[Prompt or template] --> B[Review circuit and code]
  B --> C[Validate]
  C --> D[Local Qiskit Aer]
  D --> E[Compare results]
  E --> F[Export notebook]
```

## Try your first experiment

1. Start the lab using the quickstart below.
2. Select **The Quantum Link (Bell State)** from its templates, or enter “Create an entangled Bell State on two qubits using a Hadamard and a CNOT gate, then measure both.”
3. Inspect the circuit and Qiskit code; run the simulation.
4. In an ideal Bell-state circuit measured in the computational basis, outcomes are expected to be `00` and `11`, approximately equally often over many shots. These are simulator results, not real hardware measurements.
5. Compare the result with the noisy Bell template and explore why mismatches occur.

## What works today

**Development version 0.1.0:** Phase 0/1 foundation and private simulator lab under active development. See [STATUS.md](STATUS.md) for the current engineering gates.

| Capability | Current implementation |
| --- | --- |
| Plain-language drafts | Offline, reviewed template matching; unfamiliar prompts fail closed. No hosted LLM calls. |
| Simulation | Local Qiskit Aer; ideal and noisy circuits, optional seed, counts, depth and noise metadata. |
| Experiment catalog | Eight curated templates (five foundations and three noise/decoherence). |
| Learning and provenance | Circuit diagrams and text descriptions, editable code history, side-by-side results, code diffs and three explanation levels. |
| Storage and export | Private local experiment records and runnable notebook export; public sharing is inactive. |
| Execution isolation | Single-user subprocess by default; optional Linux disposable-container mode via a host broker. |

### Explore the catalog

**Foundations:** Superposition (Quantum Coin Flipper), Bell entanglement, phase shift, quantum interference and phase flip.

**Noise & decoherence:** Depolarizing gate errors on a Bell state, asymmetric measurement readout errors, and amplitude/phase damping.

### Not available yet

Quantum hardware execution, hosted LLM providers, public dataset publishing, social sharing and public multi-tenant hosting are not current product capabilities. The app does not need external model or hardware credentials.

## Quickstart

Prerequisites: Python 3.11 (CI baseline), Node.js 22.12+ on the Node 22 line (or a supported current LTS), and Git. Installation downloads dependencies; circuit generation and execution use local components.

Clone:
```bash
git clone https://github.com/fusselc/QuantumUI.git
cd QuantumUI
```

Backend, from the repository root — Windows PowerShell:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

macOS/Linux:
```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -e ".[dev]"
.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root:
```bash
cd frontend
npm ci
npm run dev
```

Open [the lab](http://localhost:5173) or [API documentation](http://127.0.0.1:8000/docs). Check [INSTALL.md](INSTALL.md) if either server fails to start.

### Local Docker alternative

```bash
docker compose up --build
```

This runs the same **local single-user** lab via Docker Compose; it does not enable the dedicated Linux execution broker. See [container isolation instructions](INSTALL.md#optional-container-isolated-sandbox-mode-linux-host-with-docker) separately.

## Security and privacy

The local setup is intended for one trusted user on their own computer; do not expose it to a network or untrusted users. Subprocess isolation is defense-in-depth, not an adversarial multi-tenant boundary. Optional Linux isolated mode fails closed when its broker is unavailable; it still shares the host kernel and needs further review before public multi-tenant deployment. Experiments stay local by default. [Security model](docs/20_SECURITY.md) · [Report a vulnerability](SECURITY.md)

## Development and roadmap

- [Current status and open engineering gates](STATUS.md)
- [Installation and test commands](INSTALL.md)
- [Architecture](docs/06_ARCHITECTURE.md)
- [Experiment record and backend](docs/09_BACKEND.md)
- [Roadmap](docs/05_ROADMAP.md)
- [Testing and release gates](docs/14_TESTING.md)
- [Agent contributor instructions](AGENTS.md)

Current CI checks Linux and Windows simulator tests, frontend lint/tests/build, keyboard-only browser tests, Docker image builds, secret scanning and a real Linux worker-container integration suite. A CI result is not a public deployment review.

### Golden evaluation set

`tests/evals/golden_prompts.json` is a fixed set of 28 prompts used to check the offline matcher and local Aer path. It is not a hosted-model benchmark.

| Category | Count | What it checks |
| --- | --- | --- |
| Ideal | 12 | Catalog templates plus 3-qubit GHZ prompts route to the expected circuit, pass AST validation, and run on local Aer with a fixed seed. |
| Noisy | 6 | Depolarizing, readout-error, and decoherence prompts enable a `NoiseModel` and keep the expected noise telemetry. |
| Unmatched | 5 | Unknown or out-of-scope prompts fail closed in plain English and do not execute. |
| Refusal | 5 | Cryptographic-attack and key-exfiltration prompts are refused and do not execute. |

The GHZ cases are generated by the offline matcher. GHZ is not one of the eight catalog templates listed above. Run the set with `pytest tests/test_golden_eval.py` or `python tests/evals/runner.py` from the repository root after installing the backend development extras.

## License

Source code: [MIT](LICENSE). Dataset schema and documentation: [CC BY 4.0](DATA_LICENSE.md).
