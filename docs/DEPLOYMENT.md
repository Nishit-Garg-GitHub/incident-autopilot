# Deployment and security runbook

## Deployment scope

This build targets one trusted operator-controlled server running a single API process, SQLite in WAL mode, and filesystem-backed model artifacts. It is suitable for local or controlled staging demonstrations after verification. It has not undergone an external security audit, load test, or live provider certification. Do not expose it directly to the public internet.

## Configuration

Set `ENVIRONMENT=production` and generate a long random token. For multiple roles, configure `IA_TENANT_KEYS_JSON` instead of a shared token. Example with placeholder values:

```dotenv
ENVIRONMENT=production
API_ACCESS_TOKEN=
IA_TENANT_KEYS_JSON='{"demo-admin":{"tenant":"demo-team","token":"REPLACE_WITH_LONG_RANDOM_ADMIN_TOKEN","role":"admin"},"demo-ingest":{"tenant":"demo-team","token":"REPLACE_WITH_DIFFERENT_INGEST_TOKEN","role":"ingest"},"demo-reviewer":{"tenant":"demo-team","token":"REPLACE_WITH_DIFFERENT_REVIEWER_TOKEN","role":"reviewer"}}'
```

Do not use the placeholder values. Generate credentials on your machine, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep the environment file outside source control, restrict its filesystem permissions, and rotate tokens if exposed. An ingest role cannot read the reviewer dashboard. Tenant is derived from authenticated server configuration, not the incoming trace payload. Environments are metadata filters, not independent authorization boundaries. Use separate tenants or deployments if staging and production require strict isolation. The dashboard token is stored in session storage, not permanent browser storage; for a broader deployment use a dedicated identity provider, short-lived sessions and appropriate CSRF/XSS review.

The service rejects authenticated API operations when `ENVIRONMENT=production` and no credentials are configured. Development mode intentionally permits local unauthenticated use. Use the localhost binding and a TLS reverse proxy, enforce request size and rate limits at the proxy, and restrict inbound traffic. Do not pass untrusted forwarded identity headers through.

## Container startup

1. Copy `.env.example` to `.env`, configure credentials, and leave optional providers disabled until approved.
2. Run `docker compose config` and `docker compose up --build -d`.
3. Check `docker compose ps`, `docker compose logs --tail 100`, and `curl http://127.0.0.1:8010/api/ready`.
4. Access the service through an approved TLS reverse proxy or local SSH tunnel. The Compose mapping is intentionally localhost only.
5. Confirm unauthenticated requests receive 401 or 503, tenant tests pass, and real provider validation succeeds if enabled.

Do not increase Uvicorn workers above one for this build. The job executor and rate limiter are process-local and startup marks interrupted jobs failed. Multi-worker or multi-instance deployment requires external queue coordination, distributed locking/rate limiting, and a shared database and model registry. Persistent job state does not imply crash-resumable work.

## Demo mode and migrations

`IA_DEMO_MODE=1` enables the Demo Workspace selector and auto-initializes the local tenant on startup. Authenticated tenant namespaces initialize on first use. Demo regeneration is administrator-only and scoped to the demo namespace. It replaces demo rows, including review and registry history. Unreferenced artifact files may be removed separately after verifying they are orphaned.

SQLite tracks the schema with `PRAGMA user_version`. The first migration adopts existing tables and indexes in an immediate transaction. Back up the database and artifact directory before running migrations against operational data. Restore to a separate path and check database readiness and artifact digests before switching the service to the restored copy.

PostgreSQL would provide a shared store for multiple processes and remove the SQLite single-writer constraint. Moving there requires a persistence adapter, an explicit schema and data migration, transaction tests for model promotion and review writes, and external coordination for background jobs. The present app reads the filesystem-based SQLite path only.

## Data and secrets

- SQLite and artifact directories are mounted to persistent storage. Never mount an upstream database over this application's default path. No migration from the upstream project is provided beyond the legacy input adapter.
- Submitted data is validated, credential-like content is redacted, and provider context is restricted to selected telemetry. Redaction and pattern detection are best-effort, not guaranteed PII/DLP coverage; do not submit actual secrets or raw customer data unnecessarily.
- Optional external Groq and embedding calls transmit selected redacted context. Review your provider agreements and tenant data policy first. Keep external embeddings off unless expressly allowed.
- Joblib artifacts are executable serialization. Never upload or substitute untrusted artifacts. Restrict write access to the application service account. SHA-256 integrity checks detect accidental changes but are not cryptographic authenticity against an attacker who can edit the database and files.
- Backups include the complete SQLite database and must remain accessible only to trusted server operators. Enable maintenance explicitly, then use the backup API. Retention protects reviewed and regression-linked traces and performs a verified SQLite backup before deletion; it is not a comprehensive retention policy for every derived record. Copy the model artifact directory alongside the database backup, preferably during an approved maintenance window. Test restoration in an isolated directory.

## Monitoring and failure modes

- Review `/api/health`, structured provider run statuses, `/api/jobs`, and audit activity. Health indicates process availability, not an external provider guarantee.
- A missing Groq key, SDK failure, provider timeout or invalid evidence triggers a deterministic fallback. It is labeled as local; do not interpret it as a completed remote investigation.
- Candidate training requires distinct incident groups, class coverage, a fixed holdout and review labels. Operational promotion also requires at least 50 holdout records and five distinct groups per critical category. A changed holdout manifest blocks retraining until an operator establishes a new benchmark.
- The automated scheduler checks for new reviewed operational data and queues candidates. It does not promote models. In an incident, disable automated checks, roll back to a verified previous model, and inspect the original inference and review records.
- Anomaly scores are not calibrated probabilities. A lack of 12 reviewed normal traces yields no adaptive score. The hybrid detector is heuristic and needs validation on representative data.
- Replay and safety tests operate on declarative local traces only. They are not real external agent executions, not full penetration tests, and do not establish successful remediation. Release approvals record decisions only.

## Release checklist (required before public deployment)

- [ ] Validate the original data migration or use a new independent data store.
- [ ] Run all tests and browser smoke tests in the target environment.
- [ ] Build and run Docker, verify non-root write permissions and restoration.
- [ ] Validate real Groq credentials, supported model IDs, evidence rejection, cost budgets and provider terms.
- [ ] Review dependency licenses, scan vulnerabilities and pin a platform-specific dependency lockfile.
- [ ] Conduct security testing of auth, authorization, redaction, secret storage, rate limits, and isolation.
- [ ] Conduct load testing and set appropriate capacity limits. Add queue infrastructure and PostgreSQL if needed.
- [ ] Train/evaluate on representative verified operational data with a prospective holdout and approved safety metrics.
- [ ] Confirm monitoring, incident response, backup/restore, privacy, and TLS configuration.
