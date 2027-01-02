# 13_API.md

## Purpose

This document specifies QuantumUI's public API surface: resources, endpoints, versioning, error format, and authentication rules. It complements the representative endpoints listed in `09_BACKEND.md`.

## Versioning

The API is versioned in the URL path (for example, `/v1/experiments`), since path-based versioning remains the dominant approach for public-facing APIs and is simplest for external integrators to reason about. Breaking changes require a new major version; additive, backward-compatible changes may ship within the same version.

## Authentication

- **Hosted multi-tenant mode (planned):** User-facing requests use short-lived bearer tokens issued after standard account authentication.
- **Local single-user lab (`v0.1.0`):** Runs locally on `localhost` with an anonymous local owner (`anonymous_local`) and no external provider credentials required.
- Provider credentials (for example, an IBM Quantum API key) are stored server-side in the secrets layer defined in `09_BACKEND.md` and referenced by an internal credential ID; they are never returned in any API response.
- Self-hosted/open-model adapters authenticate through a local service token, not a public-facing credential.

## Core Resources

Status markers below distinguish endpoints active in local `v0.1.0` from endpoints scheduled in Phase 1 gap-closing (`Unit U7`) or later roadmap phases (`05_ROADMAP.md`).

### Experiments

```
POST   /v1/experiments                     Create from prompt or template                  [active v0.1.0]
GET    /v1/experiments                     List experiments (limit today; cursor planned)  [active v0.1.0]
GET    /v1/experiments/{id}                Retrieve one                                    [active v0.1.0]
POST   /v1/experiments/{id}/generate       Request or regenerate code                      [active v0.1.0]
POST   /v1/experiments/{id}/validate       Check code and build its circuit                [active v0.1.0]
POST   /v1/experiments/{id}/approve        Record explicit execution approval              [scheduled Unit U7]
POST   /v1/experiments/{id}/execute        Submit for execution (simulator default)        [active v0.1.0]
GET    /v1/experiments/{id}/status         Poll execution status                           [scheduled Unit U7]
POST   /v1/experiments/{id}/sharing        Set one sharing flag (repository/dataset/social/research_package) [active fail-closed guard; publishing Phase 5/6]
POST   /v1/experiments/{id}/export/notebook Export runnable Jupyter notebook               [scheduled Unit U7; GET alias active in v0.1.0]
POST   /v1/experiments/{id}/export/github  Commit reviewed experiment to GitHub            [planned Phase 3]
```

> **Note (`v0.1.0`):** `GET /v1/experiments/{id}/export/colab` is currently present as a fail-closed stub explaining that Colab launch is unavailable in the local lab (download the `.ipynb` instead).

Prompts can have up to 2,000 characters and code up to 20,000. Longer input returns `422`. A saved experiment with longer code still opens, but must be shortened before it can be checked or run. `validate` reports a circuit that cannot be built, or has no measurement, in `validation_report`; it does not simulate.

Experiment responses include top-level `schema_version: "1.1.0"`. `GET /v1/experiments/{id}` returns RFC 9457 problem details when a saved file is unreadable (`422`, title `Experiment Record Unreadable`) or uses an unsupported schema version (`409`, title `Unsupported Experiment Schema`). List skips unreadable files so one damaged record cannot hide the rest of the private history.

### Templates

```
GET    /v1/templates                       [active v0.1.0]
GET    /v1/templates/{id}                  [active v0.1.0]
```

### Providers and Backends

```
GET    /v1/providers                       List configured execution providers             [active v0.1.0; registry lists only aer_simulator]
GET    /v1/providers/{id}/backends         List available backends (simulator/hardware)    [scheduled Unit U7]
```

## Pagination

List endpoints will use cursor-based pagination (`?cursor=...&limit=...`) rather than offset pagination, which scales better and avoids skipped/duplicated records under concurrent writes. In local `v0.1.0`, `GET /v1/experiments` accepts `?limit=...`; cursor pagination is deferred until multi-user/large-store scale requires it.

## Error Format

Errors follow a structured problem format (aligned with RFC 9457 "Problem Details"): a `type`, `title`, `status`, `detail`, and an optional `instance` identifying the specific request.

```json
{
  "type": "https://quantumui.dev/errors/validation-failed",
  "title": "Circuit validation failed",
  "status": 422,
  "detail": "The generated circuit references an undefined qubit register.",
  "instance": "/v1/experiments/abc123/validate"
}
```

## Idempotency

State-changing requests that could trigger real hardware execution (`POST /v1/experiments/{id}/execute` with a hardware backend) must include an `Idempotency-Key` header. Repeated requests with the same key return the original result rather than submitting a duplicate job, which is essential given shared, finite hardware queue time.

## Rate Limiting

Hosted multi-user deployments may later emit `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `X-RateLimit-Reset` headers, with stricter limits on hardware-execution endpoints to protect shared provider capacity. The local single-user lab does not enforce rate limits and does not emit those headers. Placeholder `X-RateLimit-*` values are not part of the local API contract.

## Documentation Format

The API is specified with OpenAPI 3.1, generated from source annotations so documentation cannot drift from the implemented contract.

## Related Documents

See `09_BACKEND.md` for service-level responsibilities behind these endpoints and `20_SECURITY.md` for authentication and credential-handling requirements.

## References

- RFC 9457 — Problem Details for HTTP APIs: https://www.rfc-editor.org/rfc/rfc9457
- OpenAPI Specification 3.1.0: https://spec.openapis.org/oas/v3.1.0
