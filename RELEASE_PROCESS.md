# RELEASE_PROCESS.md

## Release Checklist
1. Verify all unit, integration, safety, and accessibility tests pass.
2. Update `docs/18_CHANGELOG.md` with semantic versioning (`X.Y.Z`).
3. Ensure any architectural trade-offs are logged in `docs/16_DECISIONS.md`.
4. Verify Docker container builds cleanly (`docker compose up --build`).
5. Tag the release on GitHub and publish release notes.
