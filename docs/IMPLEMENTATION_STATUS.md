# Implementation checklist

The [original specification](ORIGINAL_SPECIFICATION.md) remains the requirements reference.

| Phase | Implemented | Remaining boundary |
| --- | --- | --- |
| Startup and connectivity | Python 3.12 interpreter validation, fallback to the working virtual environment, install scratch space on D:, database readiness, same-origin API retry, loading and empty states. | Startup needs a working interpreter and installed dependencies. |
| Demo workspace | 360 persisted executions, 12 agents and workflows, 26 tools, 30 days of telemetry. Shared redaction, feature, policy, ML and local investigation pipeline. Transactional initialization and regeneration in a tenant-derived namespace. | Labels and outcomes are synthetic. Registry entries are reset with the workspace, while unreferenced files remain on disk. |
| Dashboard | Six navigation sections, responsive layout, contextual tabs, interactive trends, trace search, evidence panels, AI operations brief, dependency health and verified outcomes. | The trace list uses the capped API result set. Persistent browser deep links and server-side pagination are outstanding. |
| Groq and Copilot | Async Groq SDK, cached catalogue, model health and version metadata, Pydantic replies, evidence reference validation, provider usage tracking and fallback. Copilot uses read-only incident, cost, learning, reliability, dependency and replay tools. | Tool routing is deterministic. Streaming delivers progress and a validated final answer. Contextual history lives for the page session. Reference checks cover existence and scope. Semantic entailment still requires review. |
| ML and learning | Rolling IsolationForest and robust baseline, versioned features, balanced classifiers, grouped holdout, per-agent metrics, AUC, average precision and Brier score, durable jobs, manifests, gates, atomic artifact writes, promotion and rollback. | Operational measurement requires prospective labels. Model and anomaly scores are uncalibrated. Benchmark re-versioning remains a maintenance operation. |
| Causal and memory | Recorded span paths, ranked candidates, downstream impact, lexical and local LSA search, optional external embeddings and verified remediation weighting. | Structural hypotheses depend on submitted telemetry. Local LSA fits a bounded corpus. Neural embeddings and an independent retrieval benchmark remain open. |
| Safety and release | Declarative policy replay, synthetic safety fixtures, remediation proposals, verified-incident regression and release comparison. | Actual model or prompt execution and business outcomes lie outside the replay engine. |
| Deployment | Tenant roles, redaction, request limits, SQLite WAL, schema version, health and readiness, backup and retention APIs, Docker and CI definitions. | Single process and SQLite. PostgreSQL, distributed workers, load testing, independent security review, and container runtime validation remain open. |

## Changed files

- Backend entry points and persistence in [main.py](../backend/app/main.py), [store.py](../backend/app/store.py), [domain.py](../backend/app/domain.py), and [demo.py](../backend/app/demo.py).
- Analysis, learning, and jobs in [intelligence.py](../backend/app/intelligence.py), [learning.py](../backend/app/learning.py), [copilot.py](../backend/app/services/copilot.py), [overview.py](../backend/app/services/overview.py), and [jobs.py](../backend/app/services/jobs.py).
- Dashboard in [index.html](../backend/frontend/index.html), [style.css](../backend/frontend/style.css), [app.js](../backend/frontend/app.js), and [workspace.js](../backend/frontend/workspace.js).
- Startup and deployment in [start.ps1](../scripts/start.ps1), [ci.yaml](../.github/workflows/ci.yaml), [Dockerfile](../backend/Dockerfile), [compose.yaml](../compose.yaml), [.env.example](../.env.example), and [.gitignore](../.gitignore).
- End-to-end checks in [test_workspace.py](../backend/tests/test_workspace.py) and [smoke_browser.py](../scripts/smoke_browser.py).
