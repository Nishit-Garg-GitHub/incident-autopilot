# Incident Autopilot

**Incident Autopilot** is an AI agent reliability console built on the existing policy + IsolationForest detector. It adds optional Groq-powered structured investigations, reviewer-backed incident memory, cost/reliability analytics, a grounded incident copilot, measured model comparisons, and human-approved remediation proposals without automatically executing generated changes.

## Requirements

- Docker Desktop / Docker Engine with Compose, or
- Python 3.12+ and Node.js 24+ for local development

## Quick start (Docker)

1. Install Docker Desktop (or Docker Engine + Compose).
2. Copy `.env.example` to `.env` and adjust the settings. Groq credentials and model pricing are optional.
3. Run from this directory:

   ```bash
   docker compose up --build
   ```

4. Open **http://localhost:8080**. API docs are at **http://localhost:8000/docs** and health is at **http://localhost:8000/api/health**.

The compose file persists the SQLite database in a named Docker volume. Use `docker compose down -v` only when you intentionally want to delete that local database.

## Run locally without Docker

### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
# Optional: copy the root environment template here to configure Groq and API access locally.
# Windows PowerShell: Copy-Item ..\.env.example .env
# macOS / Linux: cp ../.env.example .env
uvicorn app.main:app --reload --port 8000
```

### Frontend (separate terminal)

```bash
cd frontend
# Optional: set the API URL for a remote backend. Local defaults are already configured.
npm install
npm run dev
```

Open the Vite URL printed in the terminal. By default the browser app calls `http://localhost:8000`. Override it with `VITE_API_BASE_URL` when building or running against a remote API.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLite database URL | `sqlite:///./data/incident_autopilot.db` |
| `CORS_ORIGINS` | Comma-separated browser origins | localhost dev origins |
| `GROQ_API_KEY` | Optional server-side Groq API key | unset |
| `GROQ_MODEL` | Investigation model | `llama-3.3-70b-versatile` |
| `GROQ_COMPARISON_MODELS` | Comma-separated models for benchmark comparison | empty |
| `GROQ_TIMEOUT_SECONDS` | Per-request timeout; SDK retries transient errors twice | `20` |
| `MODEL_PRICING_USD_PER_MILLION` | JSON mapping of model input/output USD per million tokens | `{}` |
| `API_ACCESS_TOKEN` | Optional bearer token for single-workspace API access | unset |
| `VITE_API_BASE_URL` | API URL compiled into the frontend bundle | `http://localhost:8000` |

Core analysis does not require Groq credentials. When configured, the backend uses the official Groq Python SDK and validates structured JSON before storing investigations. Deterministic findings and risk scores remain authoritative. Timeouts, retries, rate limits, invalid model responses, and missing keys leave local analysis available.

Costs are reported from trace-supplied cost fields or estimated from token counts and the explicitly configured per-model prices. Without those prices, token counts remain visible and dollar amounts are shown as unavailable. Model comparisons require reviewer-accepted fixes; the displayed reviewer-alignment metric is a token-overlap heuristic, not model accuracy.

The optional `API_ACCESS_TOKEN` is a shared bearer-token control for a single-workspace deployment, not a full identity provider. The console stores it only in browser session storage. Use HTTPS and a managed authentication/authorization gateway for public or multi-user production deployments.

## Tests

```bash
cd backend
pytest -q
```

## Deployment notes

- For a public deployment, place the frontend and API behind HTTPS and an authentication/authorization gateway. The included app is a single-workspace starter and does not implement multi-tenant identity or user login.
- Restrict `CORS_ORIGINS` to the exact deployed frontend origin; do not leave wildcard origins enabled.
- Keep API keys in your deployment platform's secret manager, never in source control or the frontend environment.
- SQLite is suitable for a single-instance demo or internal evaluation. Use managed PostgreSQL and a migration plan before running a multi-replica production service.
- Groq investigation sends a bounded, allowlisted trace projection to the configured provider. Review data-processing requirements before sending confidential or regulated logs.
- Synthetic example traces are marked and excluded from operational dashboard metrics. Existing database demo rows are marked as synthetic during schema migration.

## Repository map

- `frontend/src/` — React application, components and styling
- `backend/app/` — API, domain logic, persistence and analysis engine
- `backend/tests/` — automated tests
- `docs/` — architecture and model notes
- `compose.yaml` — local container deployment

See `docs/architecture.md` and `docs/ai-design.md` for the design and model limitations.

## Main workflows

- Review ingested incidents and fleet health; synthetic sample traces are excluded from operational metrics.
- Submit a JSON trace from the UI or `POST /api/analyze`.
- Inspect rule findings, anomaly score, trace timeline and likely root cause.
- View a Groq investigation when configured, including evidence, hypotheses, impact and origin classification.
- Submit reviewer feedback, retain accepted fixes, compare models on the reviewed benchmark, and review recurring patterns.
- Generate remediation proposals, replay supported scenarios locally, and record approval for manual implementation. No production changes are applied.
- Ask the incident copilot questions grounded in stored traces and review records.
- Inspect agent/tool reliability, model usage, cost coverage, blast radius and historical cost trends based only on supplied telemetry.

Sample traces in `backend/sample_data/` are synthetic examples for local evaluation. Submitting them marks their source so they remain separate from externally ingested telemetry.
