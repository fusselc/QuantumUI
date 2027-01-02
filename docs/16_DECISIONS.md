# 16_DECISIONS.md

## Purpose

This is QuantumUI's architecture decision record (ADR) log. Each significant technical or product trade-off is recorded here so future contributors and AI agents understand *why* the system is built the way it is, not just *how*.

## Format

Each decision uses this structure:

```
## [DEC-XXX] Short title
Date:
Status: Proposed | Accepted | Superseded by DEC-YYY
Context:
Decision:
Consequences:
```

## Example Entries

### [DEC-001] Simulator-first default execution

Date: Phase 0 planning
Status: Accepted
Context: Beginners need a safe, free, always-available first experience; hardware queues are shared, finite, and can produce noisy or confusing results for newcomers.
Decision: All new experiments default to a local/cloud simulator backend. Hardware execution requires a separate, explicit confirmation step described in `07_UX_SPEC.md`.
Consequences: Slightly more friction for advanced users who want hardware immediately, offset by a safer, more predictable onboarding experience and reduced accidental hardware usage.

### [DEC-002] Provider-neutral adapter interfaces for models and execution backends

Date: Phase 0 planning
Status: Accepted
Context: Locking into a single LLM vendor or a single quantum hardware provider would contradict the openness goal in `01_VISION.md` and create business and technical risk.
Decision: Generation Service and Execution Service are defined by internal adapter interfaces (see `12_AI.md` and `09_BACKEND.md`), with IBM Qiskit Runtime as the first reference execution implementation, not an assumed dependency.
Consequences: Additional interface-design and testing overhead up front, in exchange for long-term flexibility and community-contributed adapters via `11_PLUGINS.md`.

### [DEC-003] Dataset participation is opt-in per experiment, not account-wide

Date: Phase 5 planning
Status: Accepted
Context: A single account-level consent setting risks accidental publication of sensitive or exploratory private experiments.
Decision: Every experiment carries independent sharing flags (Repository, Dataset, Social, Research) as specified in `07_UX_SPEC.md`; none defaults to on, and none implies another.
Consequences: More UI surface and explanation required, in exchange for meaningfully stronger privacy guarantees and user trust.

### [DEC-004] Progressive template rollout strategy

Date: Phase 1 planning
Status: Accepted
Context: Managing development velocity while meeting user onboarding goals across documentation targets (3 core foundational templates vs 5 MVP templates vs 10 v1 library templates).
Decision: Adopt a multi-phase progressive rollout:
- Phase 1 (MVP): Launch with 3 core foundational templates (The Coin Flipper, The Quantum Link, and The Phase Shift) plus 2 intermediate templates (Interference and Phase Flip) to satisfy the MVP standard of 5 templates.
- Phase 2 (Learning Depth): Expand the library to 10 reviewed templates including Deutsch-Jozsa, Superdense Coding, Quantum Teleportation, Grover's Search, and VQE.
Consequences: Allows developers and AI coding agents to focus on solidifying the foundational 3-to-5 templates in Phase 1 before scaling to complex algorithmic layouts.
Status note (2026-12-14): Eight reviewed templates are currently shipped in `backend/app/services/templates.py`: the 5 Phase 1 foundational/intermediate templates plus 3 local Aer noise templates (depolarizing Bell state, asymmetric readout error, and amplitude/phase damping). The remaining Phase 2 algorithmic templates (Deutsch-Jozsa, Superdense Coding, Quantum Teleportation, Grover's Search, and VQE) remain open for Phase 2 completion.

### [DEC-005] Secret management for multi-tenant vs. local deployments

Date: Phase 1 planning
Status: Accepted
Context: QuantumUI supports both self-hosted local execution and multi-tenant hosted service patterns. Secret handling must remain secure and coherent across both modes.
Decision: Secret management is split by deployment pattern:
- Local/Self-Hosted Mode: Credentials (IBM API tokens, LLM API keys) can be loaded from a local `.env` file into server environment variables or memory.
- Hosted Multi-Tenant Mode: Frontend never handles or stores raw keys in persistent storage. Users enter keys on-demand in the UI; they are transmitted via HTTPS to a server-side session-secrets store. The server returns a short-lived internal credential ID to the frontend to reference for that session.
Consequences: Maintains zero-credential persistence on clients in multi-user settings while keeping local setup friction-free for individual developers and students.

### [DEC-006] Re-baseline project phase status to outcome-based exit criteria

Date: 2026-12-14
Status: Accepted
Context: `STATUS.md` previously reported "Phase 1, Phase 1.5, and Phase 2 complete" after landing early Phase 2 learning features (noise templates, side-by-side result comparison, code diff view, and golden-set evaluation suite). However, `05_ROADMAP.md` defines outcome-based exit criteria rather than feature checklists, and several Phase 0 and Phase 1 exit criteria were not yet satisfied: documentation contained broken cross-references and `[web:NNN]` placeholders, no formal architecture review was recorded, CI lacked secret scanning, the experiment schema lacked load-time version validation, provider/orchestration boundaries were not yet separated from `router.py`, and no beginner usability test had been executed. Additionally, "Phase 1.5" is not a roadmap phase.
Decision: Re-baseline `STATUS.md` to track roadmap phases strictly against their exit criteria in `05_ROADMAP.md`: Phase 0 (Foundation) closing and Phase 1 (Private Simulator Lab MVP) gap-closing active across ordered units (`U0`–`U7`), while explicitly acknowledging the Phase 2 learning features already built in the repository.
Consequences: Prevents premature phase-advancement claims and keeps contributors focused on closing foundational architecture, security, schema, and usability gates before opening Phase 3 (Connected Workspaces).

### [DEC-007] Modular monolith deployment shape for local simulator lab

Date: 2026-12-14
Status: Accepted
Context: `06_ARCHITECTURE.md` describes independent services (API Gateway, Orchestration Layer, Generation, Validation, Execution, Explanation, Experiment Store, Export, Community) communicating through well-defined contracts. Shipping separate networked microservices for local single-user or classroom installations would add operational friction and contradict the goal of a sub-10-minute local onboarding experience.
Decision: Package QuantumUI's backend services for local and self-hosted deployments as clean, decoupled Python modules inside a single FastAPI application (`backend/app/`), while enforcing the same internal service boundaries, adapter protocols, and orchestration escalation guards defined in `06_ARCHITECTURE.md` and `09_BACKEND.md`.
Consequences: Keeps local installation simple (`uvicorn` or `docker-compose`) while preserving clean seams so individual services can be extracted for a future multi-tenant hosted deployment without rewriting core workflows.

### [DEC-008] Local-mode defense-in-depth subprocess sandbox for circuit building

Date: 2026-12-14
Status: Accepted
Context: Phase 0 security review identified that `backend/app/services/execution.py` previously executed validated Qiskit code via in-process `exec()` inside the FastAPI server worker with module-prefix allowlisting (`qiskit.*`), no timeout, and no process isolation. Because `qiskit.*` submodules expose non-underscore re-exports and file-I/O helpers (such as `qiskit.qasm2.os` and `QuantumCircuit.from_qasm_file`), user-edited code could read host files or environment variables or hang/OOM the server. At the same time, QuantumUI's local single-user lab must run cross-platform on Windows, macOS, and Linux without requiring Docker.
Decision: Implement hardened Option A defense-in-depth for **local single-user mode only**:
- Replace module-prefix allowlisting with a closed symbol proxy allowlist (`sandbox_policy.py`) exposing only read-only `FrozenModuleProxy` objects and pre-allocation qubit guards — never raw module objects — shared by both `validation.py` and the worker, with `build_circuit_and_noise_model()` self-validating before spawning any worker.
- Ban Qiskit file-I/O (`from_qasm_file`, `qasm2.load`/`dump`, `draw` with filename/kwargs, save/load helpers), format-string attribute traversal (`format`/`format_map`), dangerous names/attributes, and `while` loops in AST.
- Execute circuit construction in a short-lived `python -I` child process (`sandbox_runner.py` / `sandbox_worker.py`) with a scrubbed environment (zero inherited app secrets), a hard 5s wall-clock timeout, OS-supported memory/CPU caps (Windows: 512 MiB Win32 Job Object + kill-on-close; Linux: `RLIMIT_AS` post-import `max(1024 MiB, VmSize + 384 MiB)` + `RLIMIT_CPU`; macOS: `RLIMIT_CPU` only, as Mach VM does not reliably enforce `RLIMIT_AS`), and a `sys.addaudithook` tripwire for `open`/`socket`/`subprocess`/`ctypes`.
- Return only validated QPY circuit bytes and a pure-JSON Kraus/ReadoutError `NoiseModel` dict over stdout (never `pickle`).
Consequences: Substantially reduces local-mode blast radius without adding runtime dependencies or requiring Docker. This design is explicitly **defense-in-depth for local mode only, not a complete OS/VM sandbox** (Python audit hooks are a tripwire, not a security boundary against native C/C++ extensions, and macOS lacks `RLIMIT_AS` memory enforcement). **Hosted multi-tenant deployments MUST implement Option C container/OS isolation** (ephemeral `--network=none --read-only` containers or Linux `nsjail`/`bubblewrap` with cgroup limits) before accepting untrusted multi-user code.

**Amendment — 2026-12-15 (Task A/U3b, Units 1–4, branch `fix/sandbox-hardening`; local commits only, not yet pushed):** The original decision above is preserved as written (including its 5s timeout at decision time); this amendment records the verified end-state after U3b hardening:
- **Simulation moved in-child (Option (b) shipped):** In simulate mode the child now also transpiles (depth only) and runs `AerSimulator.run` on the **original** circuit; parent-side transpile/Aer execution is removed. Pre-tripwire priming (transpile at optimization level 0 + payload level, an Aer ideal run, and an Aer noisy run, following the existing trusted pre-import pattern) was spike-verified in 3 fresh `python -I` scrubbed-env trials under a 512 MiB Windows Job Object: post-tripwire transpile (opt 0–3), ideal, and noisy (direct and serialize→deserialize-reconstructed) runs all succeeded, reproducing the exact seeded pins below. External spawn-to-result for that 8-probe spike script was 3.396s / 3.322s / 3.314s (median 3.322s). The tripwire was not moved, weakened, or exempted (user code still runs only after it is armed). Fallback (a) (banning `repeat`/`power`) was **not** taken; `repeat`/`power` are not banned by this design. Preserved limitation, stated honestly: because the child runs the original circuit (transpiled circuit is used for depth only, guarding exact-count stability), a direct `repeat()`+measure circuit still fails safely in-child with a plain-English simulator message explaining that a `repeat()` block cannot be run directly and suggesting `compose()` instead (the parent maps the internal Aer `unknown instruction: circuit-*` trigger to that message; exact surfaced wording: "The local simulator could not run this circuit. It still contains a repeat() block, which the local simulator cannot run directly. Build the repeated circuit with compose() instead (compose the repeated base circuit into your measured circuit), then run it again.") — pre-existing parent limitation, now surfaced from the child. QPY transport is kept in simulate mode (Q4).
- **Expanded-size gate is decompose-based (not transpiled-size):** After the qubit and top-level `qc.size()` checks, the worker repeatedly decomposes the circuit in-child to a fixpoint, rejecting with the plain-English operation-limit message as soon as a pass exceeds the cap (5000, reusing `MAX_CIRCUIT_OPERATIONS`; no new env var). A transpile-based count was spiked first and fails in-child after the tripwire is armed (transpiler plugin loading via `TranspilerError: 'Invalid plugin name default for stage routing'`), while decompose also handles unbound-`Parameter` circuits on build-only paths; the per-pass cutoff bounds materialization near the cap. Huge eager constructions (e.g. `repeat(10**9)`) still fail safely by child timeout during construction.
- **Runner QPY hardening:** the parent rejects decoded QPY longer than `MAX_WORKER_STDOUT_BYTES` before `qpy.load`, requires exactly one returned circuit, and keeps the post-load qubit/top-level-operation checks. The parent still `qpy.load`s in both build and simulate modes (Q4, needed for describe/build paths); that residual parent-side load risk is bounded by the child expanded-size gate plus the 10 MiB stdout/decode caps, and is stated here rather than claimed away.
- **Timeout 5s → 10s (single shared child budget):** `DEFAULT_BUILD_TIMEOUT_SECONDS` was raised from 5.0 to 10.0 because build, priming, transpile-depth, and simulation now share one child budget. Q2 measurements (Windows dev machine, venv Python 3.11.4, Qiskit 2.6.1 / Aer 0.18.0; fresh `python -I` subprocesses, seeded Bell at 1024 shots, counts `{"00": 521, "11": 503}` in all trials): cold import median **1.899s** (trials 1.899 / 1.869 / 1.903), cold import+transpile+run median **2.080s** (2.108 / 2.057 / 2.080), external wall median 2.288s, warm median total 0.171s (transpile 0.166s / run 0.005s). Borderline note: the primary metric (cold import+transpile+run total) exceeded ~2s while import-only (1.899s) was just under ~2s; both are recorded here and the budget was raised to the approved 10s maximum.
- **Parent-side counts validation:** child-returned counts must be a dict with string keys only, integer (non-bool) values ≥ 0, distinct keys ≤ `min(shots, 2**num_clbits)`, space-stripped keys of exactly `num_clbits` characters drawn from `0/1`, and values summing to `shots`; any violation is rejected in the parent before use.
- **Per-platform enforced mechanisms (code-derived):** Windows — parent Win32 Job Object, 512 MiB commit cap (`JOB_OBJECT_LIMIT_PROCESS_MEMORY`) + kill-on-close, within the shared 10s parent timeout-kill. Linux — worker `RLIMIT_CPU` (`ceil(timeout_seconds)`) and `RLIMIT_AS = max(1024 MiB, post-import/post-priming VmSize + 384 MiB)` (hard-limit-capped), applied after trusted imports/priming and before user exec/simulation, with the parent timeout-kill as backstop. macOS — `RLIMIT_CPU` only: **OPEN LIMITATION (Q5)** — the Mach VM does not reliably enforce `RLIMIT_AS`, so darwin has no OS memory cap; there is intentionally no macOS CI leg.
- **CI:** the `backend-tests` job is now a `[ubuntu-latest, windows-latest]` matrix (`fail-fast: false`): the Ubuntu leg runs the existing pytest command verbatim including `--cov-fail-under=83`, and the Windows leg runs the equivalent without a coverage floor (report-only; floor enforced on Ubuntu only). **The matrix is defined but has not yet been run on GitHub** (push pending user approval; all Unit 1–4 verification to date is local on Windows). Ubuntu-leg residual risks not yet exercised on GitHub include Aer virtual-memory footprint under `RLIMIT_AS` after priming and cross-platform seeded 20-qubit exact-count determinism (both legs use the same Python 3.11 setup and requirements resolution).
- **Exact seeded pins unchanged through the in-child path** (Unit 1 baselines, re-verified after the move): ideal coin-flipper (1000 shots, seed 42) `{"0": 514, "1": 486}` at depths 2/2; noisy Bell `{"00": 491, "01": 23, "10": 14, "11": 472}` at depths 3/3, with exact `noise_metadata` / `backend_metadata["noise_model"]`.
- **Option C hosted gate unchanged:** this remains local single-user defense-in-depth only. Hosted multi-tenant deployments MUST still implement Option C container/OS isolation before accepting untrusted multi-user traffic. Nothing in this amendment weakens that gate.

### [DEC-009] Versioned private experiment records with derived privacy

Date: 2026-12-23
Status: Accepted
Context: Phase 0 exit requires a versioned private experiment schema. The v0.1.0 store wrote unversioned JSON (with `schema_version="1.0.0"` nested only under `provenance`), used `extra="ignore"`, and stored `SharingState.private` independently of the per-channel consent flags, so privacy could diverge from the flags. Phase 1 also requires every saved run to retain required provenance.
Decision: Elevate a top-level `ExperimentRecord.schema_version` of `1.1.0`, keep nested `provenance.schema_version` in sync, derive `sharing_state.private` from the channel flags, reject unknown fields on persisted records, migrate unversioned / `0.1.0` / `1.0.0` on-disk files to `1.1.0` on load without dropping experiment content, fail closed on corrupt files and future schema versions, commit a machine-readable JSON Schema artifact, and snapshot prompt, backend, consent, and hardware-confirmation metadata onto every saved run. Phase 0/1 writes keep every sharing flag false and `hardware_confirmed=false`.
Consequences: Existing private local records remain readable after upgrade. API consumers must read top-level `schema_version`. Sharing and hardware remain fail-closed in this phase; later consent or hardware work must bump the schema through a new decision rather than silently widening `1.1.0`.

### [DEC-010] Option C disposable Linux container isolation with host-managed broker

Date: 2026-12-24
Status: Accepted
Context: `DEC-008` established defense-in-depth subprocess sandboxing for local single-user mode while explicitly gating hosted multi-tenant deployments on Option C OS/container isolation. Even after U3b hardening moved transpilation-depth measurement and Aer simulation into the child subprocess, local mode still deserialized QPY bytes and reconstructed `NoiseModel` instances on the host process and relied on OS-dependent process limits (`sys.addaudithook` is a tripwire against Python-level events, not native C/C++ extensions, and macOS lacks `RLIMIT_AS` enforcement). PR 1 (`feature/sandbox-contract`, merged as `ce6b692`) introduced the versioned JSON-only `SandboxExecutionContract` (`1.0.0`) boundary.
Decision: Implement Option C disposable Linux container isolation (PR 2, `feature/sandbox-container-isolation`) while preserving zero-Docker local subprocess mode (`QUANTUMUI_SANDBOX_MODE=local`) as the default for local development:
- **Minimal non-root worker image (`backend/sandbox/Dockerfile`, `backend/sandbox/requirements.txt`, `backend/sandbox/entrypoint.py`):** Built on `python:3.11-slim` with pinned worker-only dependencies (excluding FastAPI, Uvicorn, httpx, nbformat, store, frontend, and project data) and fixed non-root user `10001:10001`. `entrypoint.py` verifies Linux non-root/read-only container protections, runs `validate_code()`, invokes the isolated `sandbox_worker.py` with fail-closed `require_linux_limits=True` (enforcing and verifying inner `RLIMIT_AS`, `RLIMIT_CPU`, `sys.addaudithook`, and qubit/top-level/decompose-expanded op caps), performs QPY loading and `NoiseModel` reconstruction strictly **inside** the container, and emits only a validated `SandboxExecutionContract` JSON payload (`<= 10 MiB`, zero QPY or Kraus noise bytes).
- **Host-managed Unix-domain-socket broker (`backend/sandbox/broker.py`, stdlib only):** Runs on the host outside both FastAPI and worker containers, listening on a restricted local `AF_UNIX` socket (`0o600`/`0o660`, rejecting world-accessible modes). Neither FastAPI nor any worker container ever mounts `/var/run/docker.sock`. The broker never accepts arbitrary image names, mounts, flags, env vars, or Docker commands; every execution spawns a fresh disposable container with the fixed policy `--rm --network none --read-only --tmpfs /tmp:rw,size=64m --user 10001:10001 --cap-drop ALL --security-opt no-new-privileges --memory 1g --memory-swap 1g --cpus 1 --pids-limit 64`, enforces bounded concurrency (`Semaphore`) and a 10 s wall-clock deadline, validates daemon cgroup capability (`MemoryLimit`, `SwapLimit`, `PidsLimit`) and image user `10001:10001`, streams stdout with a 10 MiB hard cap, and unconditionally removes the container via `docker rm -f` on completion, failure, or timeout.
- **Fail-closed client and API wiring (`backend/app/services/container_runner.py`, `execution.py`, `main.py`, stdlib only):** Activated strictly via trusted server-side configuration (`QUANTUMUI_SANDBOX_MODE=container`, `QUANTUMUI_SANDBOX_BROKER_SOCKET`). Rejects oversized responses during streaming receipt (`<= 10 MiB`), validates `SandboxExecutionContract`, and raises `SandboxUnavailableError` (mapped to HTTP `503 Service Unavailable` RFC 9457 Problem Details in `main.py`) whenever the broker, runtime, image, or runtime protections are unavailable — **never** silently falling back to subprocess execution.
- **Enforced CI verification (`.github/workflows/ci.yml`, `tests/integration/test_docker_sandbox.py`):** Dedicated `sandbox-integration` job on `ubuntu-latest` builds `backend/sandbox/Dockerfile` and runs `pytest -m container_integration` in the same job, failing (never skipping) if Docker or any isolation check fails, while keeping cross-platform Docker-free unit tests (`tests/test_container_runner.py`) and the 83% Ubuntu coverage floor intact.
- **Verified `ubuntu-latest` spike baseline:** `python:3.11-slim`, non-root `10001:10001`, image ~153 MiB, build ~40 s; median wall time ~0.90–0.96 s (vs. 10 s deadline); peak cgroup memory 74–79 MiB (vs. 1 GiB `memory.max`); inner `RLIMIT_AS` (~1.71 GiB post-import `VmSize` + 384 MiB headroom) and outer cgroup `memory.max` (`1 GiB`) verified non-conflicting.
Consequences:
- Eliminates host-side QPY deserialization and `NoiseModel` reconstruction in container mode and enforces Linux namespaces, read-only root FS, `--network none`, zero Linux capabilities, `no-new-privileges`, and cgroup memory/CPU/PID limits per request with zero cross-request state.
- **Remaining limitations (stated explicitly):**
  - Default Linux `runc` containers still share the host Linux kernel; before exposing a hosted multi-tenant deployment to hostile public internet traffic, operators should evaluate an additional user-space kernel or microVM runtime gate (`gVisor` `runsc` or `Kata` / Firecracker).
  - Local single-user mode (`QUANTUMUI_SANDBOX_MODE=local`, default for zero-Docker development) retains all `DEC-008` caveats, including **no OS memory cap on macOS (`darwin`)** because Mach VM does not enforce `RLIMIT_AS`.
  - Direct `repeat()` circuits without `compose()` continue to fail safely with plain-English guidance because simulation intentionally runs the original circuit (transpile is depth-only).
  - Phase 0 architecture review (`docs/reviews/2026-12-architecture-review.md`) remains open for maintainer sign-off.

### [DEC-011] Provider-neutral generation and execution adapter protocols

Date: 2026-12-23
Status: Accepted
Context: `DEC-002` requires provider-neutral generation and execution interfaces, but v0.1.0 still resolved a hardcoded offline matcher and called sandboxed Aer execution directly from `ExecutionService` and `router.py`. Adding later open-model or hardware providers would otherwise couple calling code to one implementation.
Decision: Define runtime-checkable `GenerationAdapter` and `ExecutionProvider` protocols with typed drafts, health, and capability metadata. Resolve the production defaults `offline_generator` and `aer_simulator` through a fail-closed registry. Keep `LocalAerExecutionProvider` as a wrapper around the existing sandbox path, keep `/v1/` request and response shapes unchanged, and use deterministic fake adapters only in tests. Hosted-model and hardware providers remain unregistered and unavailable in this phase.
Consequences: Later adapters can be added behind the same protocols without changing the private simulator API. Unknown names fail closed. U7 still owns orchestration, approval, and job-status HTTP endpoints.

### [DEC-012] Explanations and results follow the code on screen, and nothing opens on its own

Date: 2027-01-02
Status: Accepted
Context: Explanations were attached to an experiment rather than to its code. After an edit, the page kept describing the original circuit, showed counts from before the edit as current, and said a run "confirms" superposition or entanglement whatever it had measured.
Decision:
- A written explanation is used only when the code exactly matches a catalog template or the built-in GHZ circuit. It is shown before a run, and stays with the measured counts after one.
- Any other code gets no written explanation. Before a run the page says so. After a run it states only the counts and whether the simulation was ideal or noisy.
- Every run, complete or failed, records the code version it used in `execution_result.backend_metadata.code_version`. The page marks results as old when that version's code differs from the editor.
- Opening the page creates no experiment. It asks the user to choose a template or describe an experiment. Before, each page load saved a new copy of the first template.
Consequences: A harmless edit, such as a new comment, also loses the written explanation; that is preferred to describing the wrong circuit. `backend_metadata` is an open map, so the record schema stays at `1.1.0`. Results saved before this change have no `code_version` and are not marked as old. Experiments already saved by earlier page loads are left in place.

### [DEC-013] Run sits beside the circuit, code is closed by default, and keyboard tests use a real browser

Date: 2027-01-02
Status: Accepted
Context: The Run button was below the code, off the first screen on a desktop and about two screens down on a phone. Pressing Run dropped keyboard focus, and the page did not say that a run was in progress. The simulated browser used by Vitest has no layout and cannot detect either fault.
Decision:
- The page order is circuit, what to expect, Run, results, what to try next, then the code, closed. People who edit code open it once per experiment and can run it from there.
- Opening an experiment moves focus to the circuit, and a finished run moves it to the results.
- Keyboard tests run in Chromium with Playwright (`@playwright/test`, a development dependency only) against the real backend, in their own CI job.
- Alternatives considered: leaving the code open, which keeps the page long; and one step per screen, which is a larger rebuild and slows returning users.
Consequences: Editing takes one more click. Keyboard users who browse templates are taken to the circuit each time they open one. Running the keyboard tests locally needs the backend dependencies and a Chromium download.

### [DEC-014] One safety filter, and Validate builds the circuit

Date: 2027-01-02
Status: Accepted
Context: Prompts and code had separate copies of a narrow phrase list. "Hack a bitcoin wallet using superposition" was accepted, and a code comment containing "rsa break" was blocked. Validate reported "passed" for circuits that could not be built, because the failed build was not part of the report.
Decision:
- `services/policy.py` holds the only list. A sentence is refused when it aims an action at a target. Questions, explanations, denials, and lessons about Alice, Bob, and Eve are allowed, unless they ask the lab to do it or name someone else's property.
- Phrases refused by the first version are still refused as requests, including when run together or split over lines. Questions and lessons that contain them are now allowed.
- Dividing a lesson ("break the RSA lesson into parts") and reporting what has happened ("RSA has not been broken") are not requests. Only those words are set aside, so an attack beside them is still refused.
- Negative words about the learner or the explanation ("I don't understand", "no math") no longer stop a request. Negative words about the circuit or its results ("without entanglement", "never lands on tails") still do (`services/negation.py`). When the rule cannot tell what a negative word is about, the prompt goes ahead, so an unusual wording can return a circuit that ignores it. `tests/test_learner_prompts.py` holds both kinds.
- Validate builds the circuit in the sandbox and reports a failed build or a missing measurement. After a failed run, the report is no longer marked valid.
- "Validation Passed" promises only that no problems were found, not that the run will work. If the same code failed when it ran, the page says so.
- Requests are limited to 2,000 characters for prompts and 20,000 for code. Saved experiments are not limited.
- Detecting attacks from the shape of a circuit was rejected: it cannot be done reliably, and 20 simulated qubits cannot threaten real encryption.
Consequences: The filter makes mistakes in both directions. In an independent check of its first version, 11 of 26 plainly worded attack requests got through, such as "Get the secret key from a public key", and ordinary lesson wording was refused. The lesson wording was fixed; most of the misses remain. A miss only returns a harmless template today, but the filter must be checked again before a real model is connected. It is not a security control. Code that passed Validate before can now be rejected if it could not have run. Faults that appear only during simulation, such as a `repeat()` block or a parameter without a value, still surface at Run.

## Maintaining This Log

Add a new entry for any decision that changes a documented default, a public interface, a safety boundary, or a sharing/consent behavior. Superseding an old decision requires updating its status and linking the new entry, never silently deleting history.
