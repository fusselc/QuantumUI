# INSTALL.md

## Prerequisites
- Python 3.11 or higher
- Node.js 20 or higher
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
```bash
python -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
pre-commit install
uvicorn app.main:app --app-dir backend --reload --port 8000
```

### 3. Configure Frontend
In a new terminal:
```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```
Navigate to `http://localhost:5173`.

---

## Running Tests
```bash
# Run backend lint, type check, and test suite (from repository root)
ruff check backend tests
mypy backend
pytest

# Run frontend lint, unit/accessibility tests, and production build
cd frontend
npm run lint
npm test
npm run build
```

---

## Secrets Handling

- **Local `.env` only:** Copy `.env.example` to `.env` if you customize local settings (such as `QUANTUMUI_DATA_DIR`). `.env` and `.env.*` (except `.env.example`) are gitignored and must never be committed. No external LLM API keys or IBM Quantum tokens are required or active in `v0.1.0`.
- **Automated scanning:** Local `pre-commit` hooks (`gitleaks` + `detect-private-key`) and the CI `secret-scan` job check commits for credentials before merge.
- **If a real secret is ever exposed:**
  1. **Rotate/revoke the credential at the issuing provider immediately** (for example, OpenAI, Anthropic, IBM Quantum, or GitHub). Do this *before* any git cleanup.
  2. Never rely on git history rewrites (`git commit --amend`, `git rebase`, `git filter-repo`, or force-pushing) to un-leak a pushed key — clones, forks, CI logs, and GitHub event caches can retain pushed commits permanently. Always treat a pushed key as compromised.
  3. Only after rotation is confirmed, remove the secret from tracked files (and coordinate history cleanup if needed) and verify with `gitleaks git --redact -v --config .gitleaks.toml`.
