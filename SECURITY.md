# Security Policy

QuantumUI is an open-source, educational quantum computing lab. Security and privacy boundaries — including secret isolation, safe execution of generated Qiskit code, and blocking offensive cryptographic-attack generation — are core requirements documented in `docs/20_SECURITY.md`.

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.1.x` (local simulator lab) | Yes |

## Reporting a Vulnerability

Please **do not** report suspected security vulnerabilities through public GitHub issues, discussions, or pull requests.

Instead, submit a private report using GitHub Private Vulnerability Reporting:

- **Private disclosure channel:** https://github.com/fusselc/QuantumUI/security/advisories/new

### What to Include

- Affected component or file path (for example, AST validation, restricted execution, safety policy filter, experiment store, export, or frontend)
- Step-by-step reproduction instructions or a minimal proof of concept
- Potential security or privacy impact
- Suggested fix or mitigation, if you have one

## Disclosure Process

QuantumUI follows coordinated vulnerability disclosure aligned with `docs/20_SECURITY.md`:

1. **Acknowledgement:** Maintainers aim to acknowledge private reports promptly and confirm triage.
2. **Assessment and remediation:** Confirmed issues are investigated privately, patched on a private branch/advisory fork when appropriate, and verified with regression tests.
3. **Coordinated release:** A fix and security note are published before public disclosure, following an agreed-upon remediation window.
4. **Post-incident follow-up:** Confirmed incidents involving credential exposure, unauthorized data disclosure, or safety-boundary bypasses trigger a documented post-incident review and an ADR entry in `docs/16_DECISIONS.md` where systemic changes are needed.

## Security Scope

High-priority areas include:

- **Secret isolation:** Accidental logging, persistence, or export of API keys, provider tokens, or environment secrets.
- **Validation and execution safety:** Bypasses of AST static checks, import allowlists, restricted builtins, or resource bounds during circuit construction and local Aer simulation.
- **Educational safety boundaries:** Bypasses enabling generation or execution of cryptographic attacks, key breaking, malware, or offensive cybersecurity tooling.
- **Privacy and consent enforcement:** Any path that exposes private experiment records or escalates from local simulator execution without explicit user confirmation.
