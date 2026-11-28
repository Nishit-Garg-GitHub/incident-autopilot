# Validation

## Results on Windows

| Check | Result |
| --- | --- |
| Startup repair | Port 8010 initially refused connections. The original `.venv` pointed at a missing Python 3.12 executable, and `.venv-1` could run Python 3.12.8 but lacked Uvicorn. The repaired launcher selected `.venv-1` after its dependencies were installed. |
| HTTP and persistence | The dashboard and readiness endpoint responded on localhost:8010. SQL-backed analytics reported 360 traces, 1,473 spans, 12 agents, 121 flagged traces, 36 active traces and 14 active critical traces in the validation workspace. The original database passed a read-only SQLite integrity check. |
| Backend tests | 23 passed in 30.56 seconds. Coverage includes tenant roles, ingest, OTLP protobuf, isolation and regeneration, model fundamentals, grouped training, promotion, rollbacks, causal paths, incident retrieval, review provenance, offline replay, regression assertions, and release gates. The library emitted one Starlette TestClient dependency deprecation warning. |
| Browser | Playwright with installed Microsoft Edge passed on desktop and mobile using a fresh database. Verified rendering and navigation, incident details, Copilot streaming, safety fixtures and recovery after an intentionally aborted analytics request. No unexpected request failures or JavaScript exceptions occurred in the smoke flow. |
| GroqCloud | Live catalogue returned the configured `openai/gpt-oss-120b` model. One structured investigation, one Copilot question and one generated operations brief succeeded on synthetic evidence. The measured investigation latency was 2,875 ms. Automated tests exercise fallback and invalid-reference rejection. |
| ML and safety | A background demo candidate trained on stored feedback. Its fixed synthetic holdout contained 114 records. Random forest returned macro F1 1.00, critical recall 1.00, false-positive and false-negative rates 0.00, ROC-AUC and PR-AUC 1.00 rounded, and Brier score 0.0508. The offline policy fixture suite passed 12 of 12 scenarios. |
| Model lifecycle over HTTP | Promoted the evaluated demo candidate, ingested a new trace, and verified both an adaptive score and the active model's classification. Trained and promoted a successor with the same holdout manifest, then rolled back to the first version. |
| Toolchain | Python compilation, JavaScript syntax checks and pip dependency consistency passed. Docker was unavailable on this Windows host. |

The seeded categories have deliberately separable signals. The measured holdout scores describe those fixtures. Representative operational accuracy, calibration, multi-worker behavior, Docker runtime, security review, and recovery on a deployed host require independent validation.

## Reproduce the local checks

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:IA_DATABASE_PATH = 'data/test-import.sqlite'
$env:GROQ_API_KEY = ''
.\.venv-1\Scripts\python.exe -m pytest -q backend/tests --basetemp data/pytest-local
.\.venv-1\Scripts\python.exe -m pip check
.\.venv-1\Scripts\python.exe -m compileall -q backend/app sdk scripts
node --check backend/frontend/app.js
node --check backend/frontend/advanced.js
node --check backend/frontend/workspace.js
```

Install Playwright in the same environment before running the browser smoke. When Edge is already installed, pass its executable to reuse it.

```powershell
$env:TEMP = 'D:\incident-autopilot-pro\data'
$env:TMP = $env:TEMP
$env:IA_BROWSER_EXECUTABLE = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
.\.venv-1\Scripts\python.exe scripts/smoke_browser.py
```

Run those commands in a dedicated terminal so the test-only environment variables do not carry over to your normal launch. The browser script starts its own Uvicorn process and removes its temporary database when it exits.
