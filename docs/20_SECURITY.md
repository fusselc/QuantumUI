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
- Execution Adapter Plugins must pass a policy-compliance test suite before listing, per `11_PLUGINS.md`.
- Hardware execution always requires explicit, distinct user confirmation to prevent accidental or abusive consumption of shared quantum compute, per `07_UX_SPEC.md`.

## Local Execution Defense-in-Depth

Generated and user-edited Qiskit code is treated as untrusted input. In local single-user mode (`DEC-008` in `16_DECISIONS.md`), circuit construction uses layered defense-in-depth rather than in-process `exec()`:

- **Closed symbol proxy allowlist (`sandbox_policy.py`, `validation.py`):** Only named classes, functions, and constants are exposed through read-only `FrozenModuleProxy` objects (`QuantumCircuit`, `QuantumRegister`, `ClassicalRegister`, curated elementary gates, `NoiseModel` + error constructors, and `math` constants/functions). Raw module objects are never exposed, `qiskit.*` prefix imports and wildcard imports are rejected, and `build_circuit_and_noise_model()` always runs `validate_code()` before spawning a worker.
- **AST bans & early resource caps:** Static AST checks reject Qiskit file-I/O (`from_qasm_file`, `qasm2.load`/`dump`, `draw` with `filename` or unpacked kwargs, `save`/`load` helpers), format-string traversal (`format`/`format_map`), `_`-prefixed and module-escape attributes, forbidden builtins/aliases, `while` loops, and literal qubit counts exceeding `MAX_SIMULATOR_QUBITS` (20). Runtime guarded constructors enforce `MAX_SIMULATOR_QUBITS` pre-allocation, and circuit operations are capped at `5000`.
- **Scrubbed-environment child subprocess (`sandbox_runner.py`, `sandbox_worker.py`):** Circuit building runs in a short-lived `python -I` subprocess with zero inherited application environment variables or secrets, returning only validated QPY bytes and pure-JSON `NoiseModel` data (never `pickle`).
- **Platform resource limits:**
  - **Windows:** 5s parent wall-clock timeout + Win32 Job Object (`512 MiB` commit memory cap + kill-on-close).
  - **Linux:** 5s parent wall-clock timeout + `RLIMIT_CPU` + `RLIMIT_AS` (`max(1024 MiB, post-import VmSize + 384 MiB)`).
  - **macOS:** 5s parent wall-clock timeout + `RLIMIT_CPU` (`RLIMIT_AS` is not reliably enforced by macOS Mach VM).
- **`sys.addaudithook` tripwire (not the security boundary):** After trusted Qiskit/Aer imports finish, the worker installs an audit hook blocking `open`, `socket.*`, `subprocess.*`, `os.system`/`popen`/`posix_spawn`/`fork`, `ctypes.*`, `urllib.*`, `http.client.*`, and `webbrowser.open`. This is explicitly a defense-in-depth tripwire and **not** a complete security boundary (native C/C++ extensions can bypass Python audit hooks).
- **Multi-tenant hosting gate (`DEC-008`):** This subprocess runner is approved for **local single-user mode only**. Any hosted multi-tenant deployment must enforce OS/container isolation (Option C: ephemeral `--network=none --read-only` containers or `nsjail`/`bubblewrap` with cgroup limits) before accepting untrusted user code.

## Data Protection

- Public dataset releases require secret and personally identifying information filtering, moderation review, and explicit per-experiment consent, per `COMMUNITY.md` and `DATA_LICENSE.md`.
- Private experiments are never included in any public release, training corpus, or social share without an explicit, separate consent action.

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
