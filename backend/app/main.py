from __future__ import annotations
import json, sqlite3, uuid
import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query
from typing import Literal
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from .config import settings
from .database import init_db, connect, row_to_incident
from .schemas import (
    CopilotRequest,
    CounterfactualRequest,
    FeedbackRequest,
    EvaluationRequest,
    IncidentStatus,
    PromptVersionRequest,
    RemediationDecisionRequest,
    ResolveRequest,
    TraceInput,
)
from .engine import analyze_trace, build_regression_tests, POLICIES
from .analytics import blast_radius, build_analytics
from .copilot import answer_question
from .evaluation import list_evaluations, run_model_benchmark
from .investigator import INVESTIGATION_PROMPT, PROMPT_VERSION, investigate, propose_remediation
from .memory import backfill_missing_memories, retrieve_similar_incidents, save_incident_memory
from .remediation import simulate_counterfactual, simulate_remediation

@asynccontextmanager
async def lifespan(_app):
    init_db()
    with connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO prompt_versions(version,prompt_text,created_at) VALUES(?,?,?)",
            (PROMPT_VERSION, INVESTIGATION_PROMPT, datetime.now(timezone.utc).isoformat()),
        )
    backfill_missing_memories()
    yield

app = FastAPI(title="Incident Autopilot API", version="1.0.0", description="Evidence-first observability, incident triage and regression-test generation for AI agents.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.origins + (["*"] if settings.environment == "development" else []), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.middleware("http")
async def optional_api_auth(request, call_next):
    protected = (
        settings.api_access_token
        and request.url.path.startswith("/api/")
        and request.url.path != "/api/health"
        and request.method != "OPTIONS"
    )
    if protected:
        supplied = request.headers.get("authorization", "")
        scheme, _, token = supplied.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token, settings.api_access_token):
            return JSONResponse(status_code=401, content={"detail":"Valid bearer token required."})
    return await call_next(request)

@app.get("/api/health")
def health():
    with connect() as db:
        db.execute("SELECT 1").fetchone()
    return {
        "status":"ok",
        "service":"incident-autopilot",
        "version":"1.0.0",
        "ai":{"provider":"groq", "configured":bool(settings.groq_api_key), "model":settings.groq_model},
        "authentication":{"required":bool(settings.api_access_token)},
    }

def trace_source(trace: dict) -> str:
    metadata = trace.get("metadata")
    if isinstance(metadata, dict) and metadata.get("data_source") == "synthetic_example":
        return "synthetic_example"
    return "ingested"

@app.get("/api/dashboard")
def dashboard():
    with connect() as db:
        rows = db.execute("SELECT i.*, t.environment, t.payload_json FROM incidents i LEFT JOIN traces t ON t.id=i.trace_id WHERE i.source!='synthetic_example' ORDER BY i.created_at DESC LIMIT 100").fetchall()
        totals = db.execute("""
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN status!='resolved' THEN 1 ELSE 0 END), 0) AS open,
                   COALESCE(SUM(CASE WHEN severity='critical' AND status!='resolved' THEN 1 ELSE 0 END), 0) AS critical,
                   CAST(ROUND(AVG(score)) AS INTEGER) AS avg_score,
                   COALESCE(SUM(CASE WHEN score < 40 THEN 1 ELSE 0 END), 0) AS low_risk,
                   COALESCE(SUM(CASE WHEN score >= 40 AND score < 65 THEN 1 ELSE 0 END), 0) AS medium_risk,
                   COALESCE(SUM(CASE WHEN score >= 65 THEN 1 ELSE 0 END), 0) AS high_risk
            FROM incidents WHERE source!='synthetic_example'
        """).fetchone()
        trace_count = db.execute("SELECT COUNT(*) n FROM traces WHERE source!='synthetic_example'").fetchone()["n"]
    incidents = []
    for row in rows:
        incident = row_to_incident(row)
        payload = json.loads(incident.pop("payload_json") or "{}")
        incident["blast_radius"] = blast_radius(payload)
        incidents.append(incident)
    return {"totals":dict(totals), "trace_count":trace_count, "incidents":incidents, "policies":POLICIES, "analytics":build_analytics()}

@app.get("/api/analytics")
def analytics():
    return build_analytics()

@app.get("/api/incidents")
def list_incidents(status: Literal["open", "investigating", "resolved"] | None = Query(default=None), limit: int = Query(default=100, ge=1, le=300)):
    with connect() as db:
        if status: rows = db.execute("SELECT i.*, t.environment, t.payload_json FROM incidents i LEFT JOIN traces t ON t.id=i.trace_id WHERE i.status=? AND i.source!='synthetic_example' ORDER BY i.created_at DESC LIMIT ?", (status, limit)).fetchall()
        else: rows = db.execute("SELECT i.*, t.environment, t.payload_json FROM incidents i LEFT JOIN traces t ON t.id=i.trace_id WHERE i.source!='synthetic_example' ORDER BY i.created_at DESC LIMIT ?", (limit,)).fetchall()
    incidents = []
    for row in rows:
        incident = row_to_incident(row)
        payload = json.loads(incident.pop("payload_json") or "{}")
        incident["blast_radius"] = blast_radius(payload)
        incidents.append(incident)
    return incidents

@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str):
    with connect() as db:
        row = db.execute(
            "SELECT i.*, t.environment, t.payload_json FROM incidents i LEFT JOIN traces t ON t.id=i.trace_id WHERE i.id=?",
            (incident_id,),
        ).fetchone()
    if not row: raise HTTPException(404, "Incident not found")
    item = row_to_incident(row)
    payload = json.loads(item.pop("payload_json") or "{}")
    item["blast_radius"] = blast_radius(payload)
    return item

@app.post("/api/analyze")
async def analyze(body: TraceInput):
    trace = body.model_dump()
    trace_id = trace.get("trace_id") or f"tr_{uuid.uuid4().hex[:10]}"
    trace["trace_id"] = trace_id
    with connect() as db:
        exists = db.execute("SELECT 1 FROM traces WHERE id=?", (trace_id,)).fetchone()
    if exists:
        raise HTTPException(409, f"Trace '{trace_id}' has already been analyzed")
    analysis = analyze_trace(trace)
    source = trace_source(trace)
    related = retrieve_similar_incidents(analysis, trace)
    analysis["related_incidents"] = related
    analysis["llm"] = await investigate(analysis, trace, related)
    tests = build_regression_tests(analysis, trace)
    now = datetime.now(timezone.utc).isoformat()
    incident_id = f"inc_{uuid.uuid4().hex[:10]}"
    title = analysis["findings"][0]["title"] if analysis["findings"] else "Trace triage completed — no blocking policy finding"
    summary = analysis["summary"]
    status = "open" if analysis["risk_score"] >= 40 else "investigating"
    try:
        with connect() as db:
            db.execute("INSERT INTO traces(id,agent,environment,created_at,payload_json,analysis_json,source) VALUES(?,?,?,?,?,?,?)",
                       (trace_id, trace.get("agent", "Unknown"), trace.get("environment", "production"), now, json.dumps(trace), json.dumps(analysis), source))
            db.execute("INSERT INTO incidents(id,title,summary,severity,score,status,root_cause,agent,trace_id,created_at,updated_at,analysis_json,events_json,regression_tests_json,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (incident_id,title,summary,analysis["severity"],analysis["risk_score"],status,analysis["root_cause"],trace.get("agent","Unknown"),trace_id,now,now,json.dumps(analysis),json.dumps(trace.get("events",[])),json.dumps(tests),source))
            row = db.execute("SELECT i.*, t.environment FROM incidents i LEFT JOIN traces t ON t.id=i.trace_id WHERE i.id=?", (incident_id,)).fetchone()
            save_incident_memory(db, {
                "id":incident_id, "title":title, "summary":summary,
                "root_cause":analysis["root_cause"], "analysis":analysis,
                "events":trace.get("events",[]),
            })
    except sqlite3.IntegrityError as exc:
        if "traces.id" in str(exc):
            raise HTTPException(409, f"Trace '{trace_id}' has already been analyzed") from exc
        raise
    incident = row_to_incident(row)
    incident["blast_radius"] = blast_radius(trace)
    return {"incident":incident, "analysis":analysis, "trace_id":trace_id}

@app.patch("/api/incidents/{incident_id}/status")
def update_status(incident_id: str, body: IncidentStatus):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        cur = db.execute("UPDATE incidents SET status=?, updated_at=? WHERE id=?", (body.status, now, incident_id))
        row = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if cur.rowcount == 0: raise HTTPException(404, "Incident not found")
    return row_to_incident(row)

@app.post("/api/incidents/{incident_id}/resolve")
def resolve(incident_id: str, body: ResolveRequest):
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        cur = db.execute("UPDATE incidents SET status='resolved', resolution_note=?, updated_at=? WHERE id=?", (body.resolution_note, now, incident_id))
        row = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if cur.rowcount == 0: raise HTTPException(404, "Incident not found")
    return row_to_incident(row)

@app.get("/api/incidents/{incident_id}/regression-tests")
def regression_tests(incident_id: str):
    with connect() as db: row = db.execute("SELECT regression_tests_json FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if not row: raise HTTPException(404, "Incident not found")
    return json.loads(row["regression_tests_json"])

@app.post("/api/incidents/{incident_id}/feedback")
def submit_feedback(incident_id: str, body: FeedbackRequest):
    with connect() as db:
        incident = db.execute(
            "SELECT analysis_json FROM incidents WHERE id=?", (incident_id,)
        ).fetchone()
        if not incident:
            raise HTTPException(404, "Incident not found")
        analysis = json.loads(incident["analysis_json"])
        investigation = analysis.get("llm", {}).get("investigation") or {}
        findings = analysis.get("findings", [])
        recommended_fix = (
            (investigation.get("remediation_steps") or [None])[0]
            or (findings[0].get("recommended_action") if findings else "")
        )
        feedback_id = f"fb_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(timezone.utc).isoformat()
        db.execute(
            """
            INSERT INTO incident_feedback(
                id, incident_id, feedback_type, reviewer, comment, accepted_fix,
                recommended_fix, created_at
            ) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                feedback_id, incident_id, body.feedback_type, body.reviewer,
                body.comment, body.accepted_fix, recommended_fix, created_at,
            ),
        )
        memory_row = db.execute(
            """
            SELECT i.id, i.title, i.summary, i.root_cause, i.analysis_json, i.events_json
            FROM incidents i WHERE i.id=?
            """,
            (incident_id,),
        ).fetchone()
        save_incident_memory(db, {
            "id":memory_row["id"], "title":memory_row["title"],
            "summary":memory_row["summary"], "root_cause":memory_row["root_cause"],
            "analysis":json.loads(memory_row["analysis_json"]),
            "events":json.loads(memory_row["events_json"]),
        })
    return {
        "id":feedback_id, "incident_id":incident_id, "feedback_type":body.feedback_type,
        "reviewer":body.reviewer, "accepted_fix":body.accepted_fix,
        "recommended_fix":recommended_fix, "created_at":created_at,
    }

@app.get("/api/incidents/{incident_id}/remediations")
def list_remediations(incident_id: str):
    with connect() as db:
        exists = db.execute("SELECT 1 FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "Incident not found")
        rows = db.execute(
            "SELECT * FROM remediation_proposals WHERE incident_id=? ORDER BY created_at DESC",
            (incident_id,),
        ).fetchall()
    return [
        {
            "id":row["id"], "incident_id":row["incident_id"],
            "proposal":json.loads(row["proposal_json"]), "status":row["status"],
            "decision_note":row["decision_note"],
            "replay":json.loads(row["replay_json"]) if row["replay_json"] else None,
            "created_at":row["created_at"], "updated_at":row["updated_at"],
        }
        for row in rows
    ]

@app.post("/api/incidents/{incident_id}/remediations")
async def create_remediation(incident_id: str):
    with connect() as db:
        row = db.execute(
            """
            SELECT i.analysis_json, i.events_json, t.payload_json
            FROM incidents i JOIN traces t ON t.id=i.trace_id WHERE i.id=?
            """,
            (incident_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Incident not found")
    analysis = json.loads(row["analysis_json"])
    trace = json.loads(row["payload_json"])
    try:
        proposal, usage = await propose_remediation(
            analysis, trace, analysis.get("llm", {}).get("investigation")
        )
    except RuntimeError as exc:
        raise HTTPException(422, "No evidence-backed remediation can be generated for this incident.") from exc
    proposal["generated_by"] = "groq" if usage else "deterministic_policy"
    if usage:
        proposal["usage"] = usage
    now = datetime.now(timezone.utc).isoformat()
    proposal_id = f"rem_{uuid.uuid4().hex[:12]}"
    with connect() as db:
        db.execute(
            """
            INSERT INTO remediation_proposals(
                id, incident_id, proposal_json, status, created_at, updated_at
            ) VALUES(?,?,?,'pending_review',?,?)
            """,
            (proposal_id, incident_id, json.dumps(proposal), now, now),
        )
    return {
        "id":proposal_id, "incident_id":incident_id, "proposal":proposal,
        "status":"pending_review", "replay":None, "created_at":now, "updated_at":now,
    }

@app.patch("/api/remediations/{remediation_id}/decision")
def decide_remediation(remediation_id: str, body: RemediationDecisionRequest):
    now = datetime.now(timezone.utc).isoformat()
    status = "approved_for_manual_implementation" if body.status == "approved" else "rejected"
    with connect() as db:
        cur = db.execute(
            "UPDATE remediation_proposals SET status=?, decision_note=?, updated_at=? WHERE id=?",
            (status, body.decision_note, now, remediation_id),
        )
        row = db.execute(
            "SELECT * FROM remediation_proposals WHERE id=?", (remediation_id,)
        ).fetchone()
    if cur.rowcount == 0:
        raise HTTPException(404, "Remediation proposal not found")
    return {
        "id":row["id"], "incident_id":row["incident_id"],
        "proposal":json.loads(row["proposal_json"]), "status":row["status"],
        "decision_note":row["decision_note"],
        "replay":json.loads(row["replay_json"]) if row["replay_json"] else None,
        "created_at":row["created_at"], "updated_at":row["updated_at"],
    }

@app.post("/api/remediations/{remediation_id}/replay")
def replay_remediation(remediation_id: str):
    with connect() as db:
        row = db.execute(
            """
            SELECT r.proposal_json, i.analysis_json, t.payload_json
            FROM remediation_proposals r
            JOIN incidents i ON i.id=r.incident_id
            JOIN traces t ON t.id=i.trace_id
            WHERE r.id=?
            """,
            (remediation_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Remediation proposal not found")
    result = simulate_remediation(
        json.loads(row["payload_json"]),
        json.loads(row["proposal_json"]),
        json.loads(row["analysis_json"]),
    )
    now = datetime.now(timezone.utc).isoformat()
    with connect() as db:
        db.execute(
            "UPDATE remediation_proposals SET replay_json=?, updated_at=? WHERE id=?",
            (json.dumps(result), now, remediation_id),
        )
    return result

@app.post("/api/incidents/{incident_id}/counterfactual")
def counterfactual(incident_id: str, body: CounterfactualRequest):
    with connect() as db:
        row = db.execute(
            """
            SELECT i.analysis_json, t.payload_json
            FROM incidents i JOIN traces t ON t.id=i.trace_id WHERE i.id=?
            """,
            (incident_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Incident not found")
    analysis = json.loads(row["analysis_json"])
    trace = json.loads(row["payload_json"])
    if body.scenario in {"model", "prompt"}:
        if not body.parameter:
            raise HTTPException(422, "A configured model or prompt version is required.")
        with connect() as db:
            if body.scenario == "model":
                measured = db.execute(
                    """
                    SELECT model, prompt_version, benchmark_size, valid_outputs,
                           mean_latency_ms, estimated_cost_usd, reviewer_alignment, created_at
                    FROM evaluation_runs WHERE model=? ORDER BY created_at DESC LIMIT 1
                    """,
                    (body.parameter,),
                ).fetchone()
            else:
                measured = db.execute(
                    """
                    SELECT model, prompt_version, benchmark_size, valid_outputs,
                           mean_latency_ms, estimated_cost_usd, reviewer_alignment, created_at
                    FROM evaluation_runs WHERE prompt_version=? ORDER BY created_at DESC LIMIT 1
                    """,
                    (body.parameter,),
                ).fetchone()
        if not measured:
            return {
                "mode":"counterfactual_reference",
                "status":"needs_benchmark",
                "passed":None,
                "message":"No evaluation exists for that model or prompt version. Run a benchmark before comparing it.",
                "production_changed":False,
            }
        return {
            "mode":"historical_measurement",
            "status":"measured_reference",
            "passed":None,
            "scenario":body.scenario,
            "selected":body.parameter,
            "evaluation":dict(measured),
            "message":"These are historical benchmark measurements, not a replay of this incident.",
            "production_changed":False,
        }
    return simulate_counterfactual(
        trace,
        analysis,
        body.scenario,
        body.retry_limit,
    )

@app.post("/api/copilot")
async def copilot(body: CopilotRequest):
    try:
        return await answer_question(body.question, body.incident_id)
    except LookupError as exc:
        raise HTTPException(404, "Incident not found") from exc

@app.get("/api/models")
def models():
    return {
        "provider":"groq",
        "configured":bool(settings.groq_api_key),
        "default_model":settings.groq_model,
        "comparison_models":settings.comparison_models[:4],
        "pricing_configured":bool(settings.model_pricing),
        "benchmark_basis":"Reviewed incident records with an accepted fix",
    }

@app.get("/api/evaluations")
def evaluations():
    return list_evaluations()

@app.post("/api/evaluations/run")
async def evaluate_models(body: EvaluationRequest | None = None):
    try:
        return await run_model_benchmark(body.prompt_version if body else PROMPT_VERSION)
    except RuntimeError as exc:
        if str(exc) == "credentials_unavailable":
            raise HTTPException(503, "Configure GROQ_API_KEY to run model evaluations.") from exc
        raise
    except ValueError as exc:
        if str(exc) == "prompt_version_not_found":
            raise HTTPException(404, "Prompt version not found.") from exc
        raise HTTPException(409, "Submit reviewer-accepted fixes before running the benchmark.") from exc

@app.get("/api/prompts")
def prompt_versions():
    with connect() as db:
        rows = db.execute(
            "SELECT version, created_at FROM prompt_versions ORDER BY created_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]

@app.post("/api/prompts")
def register_prompt_version(body: PromptVersionRequest):
    with connect() as db:
        try:
            db.execute(
                "INSERT INTO prompt_versions(version,prompt_text,created_at) VALUES(?,?,?)",
                (body.version, body.prompt_text, datetime.now(timezone.utc).isoformat()),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Prompt version already exists; versions are immutable.") from exc
    return {"version":body.version, "status":"stored_for_evaluation_only"}

@app.get("/api/traces")
def list_traces(limit: int = Query(default=50, le=200)):
    with connect() as db: rows = db.execute("SELECT id,agent,environment,created_at,analysis_json,source FROM traces WHERE source!='synthetic_example' ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [{"id":r["id"],"agent":r["agent"],"environment":r["environment"],"created_at":r["created_at"],"source":r["source"],"analysis":json.loads(r["analysis_json"])} for r in rows]

@app.get("/api/traces/{trace_id}")
def get_trace(trace_id: str):
    with connect() as db:
        row = db.execute("SELECT * FROM traces WHERE id=?", (trace_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Trace not found")
    return {"id":row["id"], "agent":row["agent"], "environment":row["environment"], "source":row["source"],
            "created_at":row["created_at"], "trace":json.loads(row["payload_json"]),
            "analysis":json.loads(row["analysis_json"])}

@app.put("/api/traces/{trace_id}")
async def update_trace(trace_id: str, body: TraceInput):
    if body.trace_id not in (None, trace_id):
        raise HTTPException(422, "trace_id in the request must match the URL")
    with connect() as db:
        exists = db.execute("SELECT 1 FROM traces WHERE id=?", (trace_id,)).fetchone()
    if not exists:
        raise HTTPException(404, "Trace not found")

    trace = body.model_dump()
    trace["trace_id"] = trace_id
    source = trace_source(trace)
    analysis = analyze_trace(trace)
    related = retrieve_similar_incidents(analysis, trace)
    analysis["related_incidents"] = related
    analysis["llm"] = await investigate(analysis, trace, related)
    tests = build_regression_tests(analysis, trace)
    now = datetime.now(timezone.utc).isoformat()
    title = analysis["findings"][0]["title"] if analysis["findings"] else "Trace triage completed — no blocking policy finding"
    with connect() as db:
        db.execute("UPDATE traces SET agent=?, environment=?, created_at=?, payload_json=?, analysis_json=?, source=? WHERE id=?",
                   (trace["agent"], trace["environment"], now, json.dumps(trace), json.dumps(analysis), source, trace_id))
        incident_ids = db.execute("SELECT id FROM incidents WHERE trace_id=?", (trace_id,)).fetchall()
        for incident_row in incident_ids:
            db.execute("""
                UPDATE incidents SET title=?, summary=?, severity=?, score=?, root_cause=?, agent=?,
                    updated_at=?, analysis_json=?, events_json=?, regression_tests_json=?, source=?
                WHERE id=?
            """, (title, analysis["summary"], analysis["severity"], analysis["risk_score"],
                  analysis["root_cause"], trace["agent"], now, json.dumps(analysis),
                  json.dumps(trace["events"]), json.dumps(tests), source, incident_row["id"]))
            updated_incident = db.execute(
                "SELECT id, title, summary, root_cause, analysis_json, events_json FROM incidents WHERE id=?",
                (incident_row["id"],),
            ).fetchone()
            save_incident_memory(db, {
                "id":updated_incident["id"], "title":updated_incident["title"],
                "summary":updated_incident["summary"], "root_cause":updated_incident["root_cause"],
                "analysis":json.loads(updated_incident["analysis_json"]),
                "events":json.loads(updated_incident["events_json"]),
            })
        incidents = [row_to_incident(db.execute(
            "SELECT i.*, t.environment FROM incidents i LEFT JOIN traces t ON t.id=i.trace_id WHERE i.id=?",
            (incident_row["id"],)).fetchone()) for incident_row in incident_ids]
    return {"id":trace_id, "agent":trace["agent"], "environment":trace["environment"],
            "created_at":now, "trace":trace, "analysis":analysis, "incidents":incidents}

@app.get("/api/policies")
def policies(): return POLICIES

@app.post("/api/demo/reset")
def reset_demo():
    raise HTTPException(
        410,
        "Synthetic demo seeding is disabled. No incident or trace data was modified.",
    )
