# Architecture

```text
Browser (React 19 + TypeScript + Vite)
          | JSON over HTTP
          v
FastAPI API (optional bearer auth)
    |              |                    |
    v              v                    v
SQLite store   Local analysis       Groq SDK (optional)
               - IsolationForest   - validated JSON
               - policy findings   - bounded retry/timeout
               - regression ideas  - evidence-grounded reasoning
    |              |                    |
    +------> memory / analytics <-------+
```

## Data flow

1. The client submits a trace payload (`agent`, `environment`, `events`, optional metadata).
2. The API extracts measurable trace features and runs the local anomaly model.
3. Deterministic policy rules inspect denials, failed-call loops, latency, sensitive tools and approval gaps. They set the risk score independently of Groq.
4. The API retrieves similar historical records using local hashed n-gram vectors. When configured, the backend sends a redacted, bounded trace view to Groq as untrusted evidence and validates the returned schema and event references.
5. The API stores raw traces, findings, investigations, generated regression-test ideas, embeddings, reviewer feedback, remediation proposals and evaluation measurements in SQLite.
6. Analytics aggregate only observed trace fields. Missing cost, latency, workflow or dependency data remains explicitly unavailable; configured prices are required for cost estimates.
7. Operators can review proposals, run supported local simulations, and approve a proposal for manual implementation. No generated code, prompt, or configuration is executed or changed.

## Components

- `backend/app/engine.py`: model and explainable rule layer.
- `backend/app/main.py`: REST endpoints and persistence orchestration.
- `backend/app/database.py`: SQLite schema and connection management.
- `backend/app/investigator.py`: official Groq SDK calls, prompt versioning, output validation and safe trace projection.
- `backend/app/memory.py`: local vector representation, cosine similarity retrieval and reviewer fix memory.
- `backend/app/analytics.py`: telemetry aggregation, transparent reliability scores, cost coverage, blast radius and correlations.
- `backend/app/evaluation.py`: shared historical benchmark, model metrics and versioned evaluation records.
- `backend/app/copilot.py`: grounded natural-language answers and citations.
- `backend/app/remediation.py`: safe local counterfactual simulation; never executes changes.
- `frontend/src/App.tsx`: application shell and incident workflows.
- `frontend/src/styles.css`: responsive dark observability design system.

The backend and frontend are independently buildable. The included Compose stack is a convenient single-host deployment, not a multi-region architecture. SQLite remains the persistence layer; use a migration plan before production scale or multi-replica deployment.

## Trust boundaries and limitations

- Groq credentials stay in backend environment variables and are never compiled into the frontend.
- Trace fields may contain prompt injection. Model requests use an explicit untrusted-data instruction, omit unapproved fields, redact common credentials and accept no tool calls.
- Groq output is schema-validated and cannot override deterministic risk scoring.
- The similarity index is a local hashing-vector representation, not a semantic embedding model.
- Reviewer alignment is lexical overlap against accepted fixes; it is a heuristic, not accuracy or a calibrated quality score.
- The optional API bearer token is a shared single-workspace control. Deploy behind HTTPS and a real identity/authorization gateway for production.
