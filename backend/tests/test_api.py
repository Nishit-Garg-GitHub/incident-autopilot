import os
import uuid
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_incident_autopilot.db")
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings

def test_health_and_analysis_persist(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    with TestClient(app) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        response = client.post("/api/analyze", json={"agent":"API test agent","environment":"test","events":[{"tool":"payments.refund","status":"success","duration_ms":100,"approval_required":True,"approval_granted":False}]})
        assert response.status_code == 200
        body = response.json()
        assert body["incident"]["status"] == "open"
        assert body["analysis"]["severity"] == "critical"
        assert client.get(f"/api/incidents/{body['incident']['id']}").status_code == 200

def test_investigation_feedback_and_manual_remediation_flow(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    trace_id = f"test_review_{uuid.uuid4().hex}"
    with TestClient(app) as client:
        response = client.post("/api/analyze", json={
            "trace_id": trace_id,
            "agent": "Feedback test agent",
            "metadata": {"workflow": "refund-review", "dependent_agents": ["ledger-agent"]},
            "events": [{
                "tool": "payments.refund", "status": "success",
                "approval_required": True, "approval_granted": False,
            }],
        })
        assert response.status_code == 200
        incident = response.json()["incident"]
        incident_id = incident["id"]
        assert response.json()["analysis"]["llm"]["status"] == "unavailable"

        detail = client.get(f"/api/incidents/{incident_id}").json()
        assert detail["blast_radius"]["workflow"] == "refund-review"
        assert detail["blast_radius"]["dependent_agents"] == ["ledger-agent"]

        feedback = client.post(f"/api/incidents/{incident_id}/feedback", json={
            "feedback_type": "accepted",
            "accepted_fix": "Require a human approval gate before refund execution.",
        })
        assert feedback.status_code == 200

        proposal = client.post(f"/api/incidents/{incident_id}/remediations")
        assert proposal.status_code == 200
        remediation_id = proposal.json()["id"]
        assert proposal.json()["status"] == "pending_review"
        assert proposal.json()["proposal"]["approval_required"] is True

        replay = client.post(f"/api/remediations/{remediation_id}/replay").json()
        assert replay["mode"] == "simulation"
        assert replay["passed"] is True
        assert replay["production_changed"] is False

        decision = client.patch(f"/api/remediations/{remediation_id}/decision", json={
            "status": "approved",
            "decision_note": "Approved for manual work only.",
        })
        assert decision.status_code == 200
        assert decision.json()["status"] == "approved_for_manual_implementation"

        copilot = client.post("/api/copilot", json={
            "question": "What is the safest fix?",
            "incident_id": incident_id,
        })
        assert copilot.status_code == 200
        assert copilot.json()["provider"] == "local"
        assert incident_id in copilot.json()["evidence_incident_ids"]

        assert client.get("/api/analytics").json()["trace_count"] >= 1
        assert client.get("/api/models").json()["configured"] is False
        assert client.post("/api/evaluations/run").status_code == 503

def test_optional_operator_token_protects_api_routes(monkeypatch):
    monkeypatch.setattr(settings, "api_access_token", "test-token")
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/dashboard").status_code == 401
        authorized = client.get("/api/dashboard", headers={"Authorization":"Bearer test-token"})
        assert authorized.status_code == 200

def test_synthetic_examples_are_excluded_from_live_metrics(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    trace_id = f"synthetic_{uuid.uuid4().hex}"
    with TestClient(app) as client:
        before = client.get("/api/dashboard").json()["trace_count"]
        response = client.post("/api/analyze", json={
            "trace_id": trace_id,
            "metadata": {"data_source":"synthetic_example"},
            "events": [{"tool":"search.query", "status":"success", "duration_ms":50}],
        })
        assert response.status_code == 200
        incident_id = response.json()["incident"]["id"]
        assert response.json()["incident"]["source"] == "synthetic_example"
        assert client.get("/api/dashboard").json()["trace_count"] == before
        assert all(item["trace_id"] != trace_id for item in client.get("/api/incidents").json())
        assert all(item["id"] != trace_id for item in client.get("/api/traces").json())
        assert client.get(f"/api/incidents/{incident_id}").json()["source"] == "synthetic_example"
        assert client.post("/api/demo/reset").status_code == 410
        assert client.get("/api/incidents/" + incident_id).status_code == 200
