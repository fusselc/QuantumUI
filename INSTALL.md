# INSTALL.md

## Prerequisites
- Python 3.11 or higher
- Node.js 22.12+ on the Node 22 line (or supported current LTS)
- Git
- [gitleaks](https://github.com/gitleaks/gitleaks) (recommended for local pre-commit secret scanning: `winget install --id Gitleaks.Gitleaks -e` on Windows or `brew install gitleaks` on macOS)

---

## Local Setup Instructions

### 1. Clone the Repository
```bash
git clone https://github.com/fusselc/QuantumUI.git
cd QuantumUI
```

### 2. Configure Backend
Run from the repository root (`pyproject.toml` is the canonical source of truth for Python dependencies):
Windows PowerShell (activation is not required):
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
For contributing, activate your environment and optionally run `pre-commit install`.

### 3. Configure Frontend
In a new terminal:
```bash
cd frontend
npm ci
npm run dev
```
Navigate to `http://localhost:5173`. The local servers listen only on loopback by default. Docker Compose also publishes ports only on loopback and is a single-user local development path, not the dedicated sandbox broker.

The backend uses environment variables, not automatic root `.env` loading. Set optional variables in your shell or explicitly supply Uvicorn's `--env-file` option with an environment file. Copying `.env.example` is not necessary for default setup.

---

## Running Tests
With the virtual environment activated, run:
```bash
# Run backend lint, formatting, type check, and simulator-only test suite (no Docker required)
ruff check backend tests
ruff format --check backend tests
mypy backend
pytest -m "not hardware and not container_integration" --cov=app --cov-report=term-missing --cov-fail-under=83
pytest tests/test_golden_eval.py
python tests/evals/runner.py

# Run frontend lint, unit/accessibility tests, and production build
cd frontend
npm run lint
npm test
npm run build

# Keyboard-only browser tests. Activate the Python environment first, and stop anything using ports 8000 and 5173.
npx playwright install chromium   # once
npm run e2e
```

---

## Optional: Container-Isolated Sandbox Mode (Linux Host with Docker)

By default, QuantumUI runs in local single-user mode (`QUANTUMUI_SANDBOX_MODE=local`) with no Docker dependency. On Linux hosts that need OS-level container isolation (`DEC-010`), run the dedicated host-managed sandbox broker outside FastAPI (never mount `/var/run/docker.sock` into the FastAPI or worker containers):

```bash
# 1. Build the minimal non-root (10001:10001) sandbox worker image from the repo root
docker build -f backend/sandbox/Dockerfile -t quantumui-sandbox-worker:local .

# 2. Start the host-managed Unix-domain-socket broker (restricted 0600 socket)
python backend/sandbox/broker.py \
  --socket-path /tmp/quantumui-sandbox/broker.sock \
  --image quantumui-sandbox-worker:local \
  --max-concurrent 4

# 3. Start FastAPI pointing at the broker socket (fails closed with HTTP 503 if unavailable; never falls back)
QUANTUMUI_SANDBOX_MODE=container \
QUANTUMUI_SANDBOX_BROKER_SOCKET=/tmp/quantumui-sandbox/broker.sock \
uvicorn app.main:app --app-dir backend --port 8000

# 4. Run the real-container isolation integration suite (Linux + Docker required; fails rather than skips)
docker build -f backend/sandbox/Dockerfile -t quantumui-sandbox-worker:ci .
QUANTUMUI_SANDBOX_IMAGE=quantumui-sandbox-worker:ci pytest -m container_integration -v
```

> **Security & platform notes:** Container mode uses Linux `AF_UNIX` sockets and Docker cgroup v2 (`--network none --read-only --tmpfs /tmp:rw,size=64m --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64`). Hostile public multi-tenant deployments should additionally evaluate a `gVisor` (`runsc`) or microVM runtime gate to isolate the shared Linux kernel. Local subprocess mode (`QUANTUMUI_SANDBOX_MODE=local`) remains single-user defense-in-depth only and has no OS memory cap on macOS (`darwin`).

---

## Secrets Handling

- **Local `.env` only:** If you customize local settings (such as `QUANTUMUI_DATA_DIR`), set environment variables in your shell or explicitly load a local `.env` file. `.env` and `.env.*` (except `.env.example`) are gitignored and must never be committed. No external LLM API keys or IBM Quantum tokens are required or active in `v0.1.0`.
- **Automated scanning:** Local `pre-commit` hooks (`gitleaks` + `detect-private-key`) and the CI `secret-scan` job check commits for credentials before merge.
- **If a real secret is ever exposed:**
  1. **Rotate/revoke the credential at the issuing provider immediately** (for example, OpenAI, Anthropic, IBM Quantum, or GitHub). Do this *before* any git cleanup.
  2. Never rely on git history rewrites (`git commit --amend`, `git rebase`, `git filter-repo`, or force-pushing) to un-leak a pushed key — clones, forks, CI logs, and GitHub event caches can retain pushed commits permanently. Always treat a pushed key as compromised.
  3. Only after rotation is confirmed, remove the secret from tracked files (and coordinate history cleanup if needed) and verify with `gitleaks git --redact -v --config .gitleaks.toml`.
