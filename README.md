# Incident Autopilot

Incident Autopilot helps teams investigate AI agent failures, test safer policies against recorded executions, and improve incident detection through human-verified feedback. The local application uses FastAPI, SQLite, scikit-learn, and a buildless dashboard.

![Demo Workspace overview showing the AI Operations Brief, fleet reliability, incident trend, and agent risk scores](docs/images/demo-overview.png)

## Install from GitHub

Clone the repository and use Python 3.12. On Windows, run these commands on a drive with space for Python packages and SQLite data.

```powershell
git clone https://github.com/Nishit-Garg-GitHub/incident-autopilot.git
Set-Location .\incident-autopilot
py -3.12 -m venv .venv
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1 -Install
```

The first launch creates a local `.env` from the credential-free example and seeds Demo Workspace. Groq is optional. Local investigation, anomaly detection, and policy replay can run without a provider key.

## Run locally on Windows

```powershell
Set-Location D:\incident-autopilot-pro
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [Incident Autopilot](http://127.0.0.1:8010/). The launcher checks `.venv` and `.venv-1` for a working Python 3.12 interpreter and opens Demo Workspace by default. Pass `-Python <path>` to select an interpreter, `-Install` to install dependencies, `-Operational` to disable demo mode, or `-Port <number>` to change the port. The launcher creates `.env` only when the file is missing.

The equivalent direct launch in this checkout is:

```powershell
$env:IA_DEMO_MODE = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
.\.venv-1\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8010
```

Wait for Uvicorn's startup completion message. A fresh Demo Workspace processes 360 synthetic executions across 12 agents, 12 workflows, 26 tools and 30 days. Subsequent starts reuse stored records. Enter the application bearer token through **Access token** when authentication is enabled.

## Founder walkthrough

1. Open **Overview** in Demo Workspace. Read the operations brief, inspect a day in the trend, and generate a fresh AI summary when Groq is configured.
2. Choose **Investigate incident**. Inspect the recorded timeline, evidence and ranked hypotheses. Run an investigation, then open **Similar incidents and verified fixes**.
3. In **AI Copilot**, ask “Why did the payment agent fail?” and follow up with “Which agents are affected by that incident?” Ask “What happens if we cap retries at two?” for a scoped offline replay.
4. In **Safety & Simulation**, run a replay, review a remediation proposal and evaluate a release against recorded incidents. Generate a regression test from a verified incident in the detail view.
5. In **Learning Center**, queue a candidate, open **Training jobs**, and refresh for progress. Inspect the stored precision, recall, F1, confusion matrices and safety gates. Administrators can promote an eligible model and roll back after a successor has been promoted.
6. In **Settings & Integrations**, check provider connectivity and database readiness. **Regenerate Demo Workspace** replaces that tenant's demo history, reviews, tests, runs and model registry.

Synthetic reviews and outcomes come from fixture definitions. The workspace starts without a promoted model. Trace identifiers and scenario assignments are deterministic within the fixture version. Historical timestamps are relative to initialization.

## Architecture

```mermaid
flowchart LR
  SDK[SDK, webhook and OTLP] --> API[FastAPI and workspace authorization]
  UI[Six-section dashboard] --> API
  API --> Detect[Redaction, features, policy and ML]
  Detect --> DB[(SQLite WAL)]
  DB --> Evidence[Causal graph and incident retrieval]
  Evidence --> AI[Local analysis and GroqCloud]
  Evidence --> Replay[Declarative replay and regression]
  AI --> Review[Verified reviews and outcomes]
  Review --> DB
  DB --> Train[Background grouped training]
  Train --> Gate[Evaluation gates and human approval]
  Gate --> Registry[Versioned registry and artifact digests]
  Registry --> Detect
```

- **Detection** combines deterministic safety checks, robust feature deviations, IsolationForest and rolling reviewed-normal baselines. Anomaly scores are uncalibrated.
- **Learning** evaluates balanced logistic regression, random forest and histogram gradient boosting on an incident-grouped chronological holdout. Random forest is preselected for promotion evaluation to avoid selecting a winner on the fixed holdout. Human-approved promotion compares it with the active model and checks critical recall and operational sample support.
- **Evidence** combines lexical hashing, local latent semantic analysis, workspace filters and review outcome weighting. Causal ranking uses recorded failure order and parent relationships. Copilot routes questions to bounded read-only tools, streams retrieval progress, and returns the validated answer.
- **Isolation** uses a server-derived workspace namespace for demo traces, reviews, models and tests. Operational training uses verified operational labels. Provider credentials stay in server environment variables.

## GroqCloud

Set these values in the backend `.env` file and restart the service.

```dotenv
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
GROQ_TIMEOUT_SECONDS=30
GROQ_MAX_RETRIES=2
```

The official async SDK checks catalogue availability and uses strict structured output on supported GPT-OSS models. The backend validates reference IDs within the supplied evidence and records latency, prompt version, usage and optional cost from `GROQ_PRICING_JSON`. Local analysis supplies a fallback when the provider is unavailable. [Groq model catalogue](https://console.groq.com/docs/models) · [Groq structured outputs](https://console.groq.com/docs/structured-outputs)

## Deployment and validation

```powershell
docker compose up --build
```

Compose binds to loopback and uses a persistent data volume. Set `IA_DEMO_MODE=1` in the environment or `.env` to enable Demo Workspace. The deployment runbook covers credentials, backup and retention, and single-process SQLite hosting. [Deployment runbook](docs/DEPLOYMENT.md)

See [validation](VALIDATION.md) for the test results and [implementation checklist](docs/IMPLEMENTATION_STATUS.md) for code locations and limitations.
