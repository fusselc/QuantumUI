# 20_SECURITY.md

## Scope

This document defines QuantumUI's security posture: threat model, secret handling, vulnerability disclosure, and safety boundaries related to misuse.

## Threat Model Summary

Primary risks include: leaked provider credentials or API keys, unauthorized public disclosure of private experiments, prompt-injection attempts seeking cryptographic-attack or offensive-security code, abuse of shared hardware queue time, and injection of unsafe or malicious code through generated Qiskit output.

## Secret Handling

- Provider credentials and API keys are stored in a dedicated secrets store, never in the Experiment Store, logs, or exported notebooks, per `09_BACKEND.md`.
- Secret scanning runs on every commit and blocks merges on detection, per `10_PIPELINE.md`.
- Access to secrets is scoped and short-lived; no service holds broader credential access than it needs for its immediate task.

## Safety Boundaries

- The Generation Service and Validation Service must reject or redirect any request for cryptographic attacks, key breaking, malware, or other offensive-security content, replacing it with an educational, non-actionable explanation, per `12_AI.md`.
- One filter (`backend/app/services/policy.py`) holds these rules for prompts and for code. It refuses a sentence that aims an action, such as "crack" or "steal", at a target, such as a password or RSA. Questions and lessons about how things work are meant to be allowed, unless they ask the lab to do it or name someone else's property. It makes mistakes in both directions (`DEC-014`).
- The filter states what the lab is for. It is not a security control, because rewording can get past it. The sandbox below is what protects the computer.
- Execution Adapter Plugins must pass a policy-compliance test suite before listing, per `11_PLUGINS.md`.
- Hardware execution always requires explicit, distinct user confirmation to prevent accidental or abusive consumption of shared quantum compute, per `07_UX_SPEC.md`.

## Local Execution Defense-in-Depth

Generated and user-edited Qiskit code is treated as untrusted input. In local single-user mode (`DEC-008` in `16_DECISIONS.md`, as amended 2026-12-15 for U3b Units 1–4), circuit construction — and, in simulate mode, transpilation-depth measurement and Aer simulation — use layered defense-in-depth rather than in-process `exec()`:

- **Closed symbol proxy allowlist (`sandbox_policy.py`, `validation.py`):** Only named classes, functions, and constants are exposed through read-only `FrozenModuleProxy` objects (`QuantumCircuit`, `QuantumRegister`, `ClassicalRegister`, curated elementary gates, `NoiseModel` + error constructors, and `math` constants/functions). Raw module objects are never exposed, `qiskit.*` prefix imports and wildcard imports are rejected, and `build_circuit_and_noise_model()` always runs `validate_code()` before spawning a worker.
- **AST bans & early resource caps:** Static AST checks reject Qiskit file-I/O (`from_qasm_file`, `qasm2.load`/`dump`, `draw` with `filename` or unpacked kwargs, `save`/`load` helpers), format-string traversal (`format`/`format_map`), `_`-prefixed and module-escape attributes, forbidden builtins/aliases, `while` loops, and literal qubit counts exceeding `MAX_SIMULATOR_QUBITS` (20). Runtime guarded constructors enforce `MAX_SIMULATOR_QUBITS` pre-allocation, circuit operations are capped at `5000` top-level, and the child additionally rejects circuits whose **decompose-expanded** size exceeds `5000` (per-pass cutoff to a decompose fixpoint; this catches subcircuits/`repeat()` composites hidden inside a single appended instruction).
- **Scrubbed-environment child subprocess (`sandbox_runner.py`, `sandbox_worker.py`):** Circuit building runs in a short-lived `python -I` subprocess with zero inherited application environment variables or secrets, returning only validated QPY bytes and pure-JSON `NoiseModel` data (never `pickle`). In simulate mode the same child (after pre-tripwire priming of transpiler/Aer lazy loading, with the tripwire unchanged) also measures transpiled depth and runs Aer on the **original** circuit, returning counts/depths/elapsed for parent-side validation. A single shared 10s child budget (`DEFAULT_BUILD_TIMEOUT_SECONDS`, raised from 5s in U3b Unit 3) covers build + priming + transpile + simulation.
- **Platform resource limits:**
  - **Windows:** 10s parent wall-clock timeout + Win32 Job Object (`512 MiB` commit memory cap + kill-on-close), covering the in-child simulation.
  - **Linux:** 10s parent wall-clock timeout + `RLIMIT_CPU` (`ceil(timeout_seconds)`) + `RLIMIT_AS` (`max(1024 MiB, post-import/post-priming VmSize + 384 MiB)`, set after trusted imports/priming and before user code/simulation).
  - **macOS:** 10s parent wall-clock timeout + `RLIMIT_CPU` only — `RLIMIT_AS` is not reliably enforced by the macOS Mach VM, so **no OS memory cap is enforced on darwin (open limitation)**.
- **`sys.addaudithook` tripwire (not the security boundary):** After trusted Qiskit/Aer imports finish, the worker installs an audit hook blocking `open`, `socket.*`, `subprocess.*`, `os.system`/`popen`/`posix_spawn`/`fork`, `ctypes.*`, `urllib.*`, `http.client.*`, and `webbrowser.open`. This is explicitly a defense-in-depth tripwire and **not** a complete security boundary (native C/C++ extensions can bypass Python audit hooks).
- **Returned-payload validation (parent side):** Decoded QPY bytes are size-capped (`MAX_WORKER_STDOUT_BYTES`) before `qpy.load`, exactly one returned circuit is required, and post-load qubit/top-level-operation checks are re-applied. Simulation counts are validated before use: dict with string keys only, integer (non-bool) values ≥ 0, distinct keys ≤ `min(shots, 2**num_clbits)`, space-stripped keys of exactly `num_clbits` `0`/`1` characters, summing to `shots`. Residual risk stated honestly: the parent still `qpy.load`s returned circuits in both modes (needed for build/describe paths), bounded by the child expanded-size gate plus the stdout/decode caps. Preserved limitation: direct `repeat()` circuit instructions fail safely in-child with a plain-English message explaining that the local simulator cannot run a `repeat()` block directly and suggesting `compose()` instead, because simulation runs the original circuit by design (transpile is depth-only, preserving seeded-result identity); `compose()`-built equivalents work.
- **Multi-tenant hosting gate (`DEC-008` / `DEC-010`):** This subprocess runner is approved for **local single-user mode only** (the zero-Docker default). Hosted or hardened Linux deployments must enable Option C disposable container isolation (`QUANTUMUI_SANDBOX_MODE=container`, documented below).

## Container Execution Isolation (Option C — `DEC-010`)

When `QUANTUMUI_SANDBOX_MODE=container` is configured on a Linux host, untrusted Qiskit circuit building, QPY loading, `NoiseModel` reconstruction, transpilation-depth measurement, and Aer simulation execute inside short-lived disposable Linux containers managed by a separate host broker:

- **Privilege separation (no Docker socket in FastAPI or workers):** Neither FastAPI (`backend/Dockerfile`, `docker-compose.yml`) nor the worker image (`backend/sandbox/Dockerfile`) mounts or accesses `/var/run/docker.sock`. Only the host-managed broker (`backend/sandbox/broker.py`) talks to Docker, exposing a restricted local Unix-domain socket (`AF_UNIX`, mode `0o600` or `0o660`; world-accessible sockets are rejected by both broker and client).
- **Fixed container policy (client cannot override):** Every request spawns a fresh container with the fixed policy `--rm --network none --read-only --tmpfs /tmp:rw,size=64m --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64`, a 10 s wall-clock deadline, bounded concurrency (`Semaphore`), and unconditional `docker rm -f` cleanup on completion, failure, or timeout. The broker validates daemon cgroup capability (`MemoryLimit`, `SwapLimit`, `PidsLimit`) and worker image `USER 10001:10001`, and rejects any client request containing arbitrary image names, mounts, flags, environment variables, or commands.
- **Minimal non-root worker image & fail-closed inner limits (`backend/sandbox/Dockerfile`, `backend/sandbox/entrypoint.py`):** Built from `python:3.11-slim` with pinned worker-only dependencies (no FastAPI, Uvicorn, store, host broker, frontend, or project data) and read-only `/app` permissions. `entrypoint.py` verifies Linux non-root `10001:10001`, read-only `/` and `/app`, and writable `/tmp`, runs `validate_code()`, and invokes `sandbox_worker.py` with `require_linux_limits=True` — failing closed (exit code `2` -> `SandboxUnavailableError`) if `RLIMIT_CPU` or `RLIMIT_AS` cannot be applied and verified via `getrlimit()`, while keeping the `FrozenModuleProxy` allowlist, `sys.addaudithook` tripwire, 20-qubit limit, and 5000 top-level / decompose-expanded operation gates.
- **JSON-only boundary (zero QPY or Kraus data on host):** QPY loading and `NoiseModel` reconstruction occur strictly inside the disposable container. Only a validated `SandboxExecutionContract` JSON payload (`schema_version="1.0.0"`) crosses back to the host. Both broker and client (`backend/app/services/container_runner.py`) enforce a `<= 10 MiB` cap during streaming receipt and reject incomplete/invalid JSON, non-finite constants, extra fields (`qpy_b64`, `noise_model`), or inconsistent measurement counts.
- **Fail closed with zero silent fallback:** If `QUANTUMUI_SANDBOX_MODE=container` is active and the broker, Docker runtime, worker image, or required runtime protections are missing or unhealthy, `container_runner.py` raises `SandboxUnavailableError` (HTTP `503 Service Unavailable` RFC 9457 Problem Details via `backend/app/main.py`) and **never** falls back to local subprocess execution.
- **Verified `ubuntu-latest` spike baseline:** `python:3.11-slim`, non-root `10001:10001`, image ~153 MiB, build ~40 s; median wall time ~0.90–0.96 s (vs. 10 s deadline); peak cgroup memory 74–79 MiB (vs. 1 GiB `memory.max`); inner `RLIMIT_AS` (~1.71 GiB post-import `VmSize` + 384 MiB) and outer cgroup `memory.max` (`1 GiB`) do not conflict.
- **Remaining limitations:**
  - Standard `runc` containers share the host Linux kernel; hostile public multi-tenant deployments should evaluate a user-space kernel or microVM runtime (`gVisor` `runsc` or `Kata` / Firecracker) before public exposure.
  - Default local subprocess mode (`QUANTUMUI_SANDBOX_MODE=local`) still has **no OS memory cap on macOS (`darwin`)** (Mach VM does not enforce `RLIMIT_AS`) and retains host-side QPY loading for local dev only.

## Data Protection

- Public dataset releases require secret and personally identifying information filtering, moderation review, and explicit per-experiment consent, per `COMMUNITY.md` and `DATA_LICENSE.md`.
- Private experiments are never included in any public release, training corpus, or social share without an explicit, separate consent action.
- Saved experiment records are private by default. `sharing_state.private` is derived from the per-channel consent flags; missing flags never imply repository, dataset, social, research, or hardware consent. Load-time migration of legacy local files preserves experiment content and fails closed on corrupt files or unsupported future schema versions rather than guessing a public or hardware state.

## Vulnerability Disclosure

QuantumUI follows a coordinated disclosure process consistent with widely used industry guidance: researchers report suspected vulnerabilities privately, are given a reasonable remediation window before public disclosure, and receive acknowledgment and, where appropriate, credit.

- Report suspected vulnerabilities privately following `SECURITY.md` at the repository root, not through public issues.
- Include reproduction steps, affected component, and potential impact.
- Maintainers aim to acknowledge reports promptly and provide a remediation timeline; public disclosure follows an agreed-upon or reasonable default window after a fix is available.

## Secure Coding Practices

Development follows established secure-coding guidance covering input validation, output encoding, authentication, session management, access control, and error handling, adapted for QuantumUI's specific services. Security-sensitive pull requests require additional review per `19_DEVELOPMENT_WORKFLOW.md`.

## Incident Response

Confirmed incidents involving credential exposure, unauthorized data disclosure, or safety-boundary bypass trigger: immediate containment, credential rotation where relevant, user notification proportionate to impact, a documented post-incident review, and a corresponding entry in `16_DECISIONS.md` if a systemic fix is required.

## Related Documents

See `09_BACKEND.md` for secrets architecture, `12_AI.md` and `11_PLUGINS.md` for safety-boundary enforcement points, and `COMMUNITY.md`/`DATA_LICENSE.md` for public-data protection rules.

## References

- ISO/IEC 29147 — Vulnerability Disclosure & CERT Guide to Coordinated Vulnerability Disclosure: https://vuls.cert.org/confluence/display/CVD
- OWASP Secure Coding Practices Quick Reference Guide: https://owasp.org/www-project-secure-coding-practices-quick-reference-guide/
