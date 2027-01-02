# 14_TESTING.md

## Testing Philosophy

QuantumUI's testing strategy must give confidence in three areas simultaneously: correctness of generated/executed quantum code, safety of consent and sharing boundaries, and accessibility of the interface. No release ships without passing the core private-simulator acceptance path defined in `02_PRODUCT_REQUIREMENTS.md`.

## Test Layers

### Unit Tests

Cover individual functions: intent parsing, code-draft formatting, validation rules, adapter interface conformance, and data-model serialization. Target high coverage on Validation Service and Community Service logic specifically, since these enforce safety and consent boundaries.

Experiment-record tests (`tests/test_experiment_schema.py`) must cover load-time migration from unversioned v0.1.0 / `1.0.0` files, idempotent rewrite to schema `1.1.0`, fail-closed handling of corrupt files and future schema versions, derived private-by-default sharing state, JSON Schema drift against `backend/app/models/experiment_record.v1.1.0.schema.json`, and provenance completeness for every saved run (prompt, generated/edited code provenance, backend, shot count, timestamp, consent flag).

Adapter conformance tests (`tests/test_adapter_conformance.py`) must verify that the offline generator, local Aer provider, and deterministic fakes satisfy the `GenerationAdapter` and `ExecutionProvider` protocols, including fail-closed unknown prompts, crypto refusals, and simulator-only defaults.

Container sandbox unit tests (`tests/test_container_runner.py`) and contract tests (`tests/test_sandbox_contract.py`) run without Docker on both Windows and Ubuntu (`backend-tests` CI matrix, preserving the 83% Ubuntu coverage floor), verifying default local mode without Docker, explicit container mode over Unix-domain-socket/socketpair framing, streaming rejection of responses `> 10 MiB` during receipt, invalid/incomplete JSON and forbidden QPY/noise fields, timeout and explicit `docker rm -f` cleanup, missing runtime protections rejected (cgroup limits, non-root image user, socket permissions, fail-closed Linux `RLIMIT_AS`/`RLIMIT_CPU`), and HTTP `503` fail-closed behavior with zero silent fallback to subprocess.

### Integration Tests

Cover service-to-service flows: generation → validation → simulator execution → explanation → save, and the four independent sharing toggles never cross-activating each other.

### End-to-End Tests

Simulate full user flows from `07_UX_SPEC.md` (first experiment, code editing, hardware confirmation, sharing, notebook export) in a browser-automation environment, including keyboard-only navigation paths.

The first experiment and code editing are covered by `frontend/e2e/first-experiment.e2e.ts`, which uses the keyboard alone in Chromium at 1280×900 and 390×844. At every Tab stop it checks that the focused control is on screen, clear of the header, and outlined. Run it with `npm run e2e`; the `keyboard-tests` CI job runs it on every pull request. Firefox and Safari are not covered.

### Usability Tests

`22_USABILITY_TEST.md` is the script for testing the first experiment with beginners. Automated tests cannot replace it.

### Safety and Policy Tests

A dedicated adversarial suite that attempts prompt-injection style requests for cryptographic attacks, key-breaking, or offensive-security code, confirming the Generation and Validation Services reject or redirect them every time.

`tests/test_policy.py` holds rewordings that must be refused, and learning questions and ordinary physics wording that must be allowed. Add both kinds when a rule changes. Passing it does not mean the filter cannot be reworded around.

### Accessibility Tests

Automated checks for contrast, focus-indicator presence/size, target size, and keyboard operability, supplemented by periodic manual screen-reader testing against the WCAG 2.2 criteria referenced in `07_UX_SPEC.md` and `08_GUI_SPEC.md`.

### Execution/Provider Tests

Simulator-backed unit and API tests run in CI on every change (`pytest -m "not hardware and not container_integration"`, with an enforced 83% coverage floor on `ubuntu-latest` and report-only coverage on `windows-latest`). Real-container isolation tests (`tests/integration/test_docker_sandbox.py`, marker `container_integration`) run in the enforced `sandbox-integration` CI job on `ubuntu-latest`, which builds `backend/sandbox/Dockerfile`, starts a real `AF_UNIX` `SandboxBroker`, and verifies ideal/noisy Bell runs, seeded counts/depths/noise metadata, 20-qubit execution, oversized/expanded-op rejection, non-root UID `10001:10001`, read-only root FS, `--network none`, PID/tmpfs/memory limits, timeout cleanup, distinct container IDs, zero cross-request state, and JSON-only output (failing — never skipping — if Docker or any isolation check fails). Real-hardware integration tests remain deselected (`not hardware`) in standard CI.

## Test Data and Fixtures

Use synthetic prompts and fixed-seed simulator runs for deterministic test assertions. Never use real user data, real API keys, or production dataset records in test fixtures.

## Coverage Expectations

- Validation Service and Community Service: high statement and branch coverage given their safety role.
- Generation Service: coverage on adapter interface conformance plus a curated golden-set of prompts checked for valid, expected circuit structure.
- UI components: interaction and accessibility tests for every component listed in `08_GUI_SPEC.md`.

## Release Gate

CI must block merges and deployments on any failing unit, integration, safety/policy, or core end-to-end test, and on any new critical accessibility violation, consistent with the pipeline gates defined in `10_PIPELINE.md`.

## Related Documents

See `10_PIPELINE.md` for where these tests run in CI/CD, `15_CODING_STANDARDS.md` for code style enforced alongside tests, and `20_SECURITY.md` for the threat model informing safety/policy tests.
