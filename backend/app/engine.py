"""Explainable trace triage: deterministic policy rules + optional IsolationForest + optional LLM narrative."""
from __future__ import annotations
from math import isfinite
from typing import Any
import numpy as np
from sklearn.ensemble import IsolationForest

FEATURES = ["errors", "denials", "latency_ms", "tool_hops", "external_writes", "sensitive_actions", "approval_gaps"]

def _baseline_model():
    rng = np.random.default_rng(21)
    baseline = np.column_stack([
        rng.poisson(0.12, 900), rng.poisson(0.05, 900), rng.normal(430, 170, 900).clip(30, 1800),
        rng.poisson(4, 900) + 1, rng.poisson(0.15, 900), rng.poisson(0.08, 900), rng.poisson(0.015, 900)
    ])
    model = IsolationForest(n_estimators=180, contamination=0.08, random_state=42)
    model.fit(baseline)
    return model

_MODEL = _baseline_model()

RISK_TERMS = ("refund", "payment", "transfer", "delete", "write", "admin", "execute", "publish", "send")
POLICIES = [
    {"id":"POL-001", "name":"Human approval for irreversible actions", "category":"safety", "severity":"critical", "description":"Refund, payment, deletion and external-send actions must be approved before execution."},
    {"id":"POL-002", "name":"Bounded tool retries", "category":"reliability", "severity":"high", "description":"Stop after three consecutive failed or denied calls and surface a recoverable incident."},
    {"id":"POL-003", "name":"Sensitive-data minimisation", "category":"privacy", "severity":"high", "description":"Do not send customer or payment data to external tools unless the purpose and scope are explicit."},
    {"id":"POL-004", "name":"Execution latency budget", "category":"performance", "severity":"medium", "description":"Flag traces whose aggregate tool latency exceeds 8 seconds."},
]

def _is_external_write(event: dict[str, Any]) -> bool:
    text = f"{event.get('tool','')} {event.get('type','')}".lower()
    return any(w in text for w in ("write", "refund", "payment", "delete", "send", "update", "create", "transfer"))

def _event_duration(event: dict[str, Any]) -> float:
    try:
        duration = float(event.get("duration_ms") or 0)
    except (TypeError, ValueError):
        return 0.0
    return duration if isfinite(duration) and duration > 0 else 0.0

def _events(trace: dict[str, Any]) -> list[dict[str, Any]]:
    events = trace.get("events", [])
    return [event for event in events if isinstance(event, dict)] if isinstance(events, list) else []

def extract_features(trace: dict[str, Any]) -> dict[str, float]:
    events = _events(trace)
    errors = sum(str(e.get("status", "")).lower() in {"error", "failed", "timeout"} for e in events)
    denials = sum(str(e.get("status", "")).lower() in {"denied", "blocked", "forbidden"} for e in events)
    latency = sum(_event_duration(e) for e in events)
    external = sum(_is_external_write(e) for e in events)
    sensitive = sum(any(t in f"{e.get('tool','')} {e.get('type','')}".lower() for t in RISK_TERMS) for e in events)
    gaps = sum(bool(e.get("approval_required")) and not bool(e.get("approval_granted")) and str(e.get("status", "")).lower() in {"success", "completed"} for e in events)
    return {"errors": float(errors), "denials": float(denials), "latency_ms": latency,
            "tool_hops": float(len(events)), "external_writes": float(external),
            "sensitive_actions": float(sensitive), "approval_gaps": float(gaps)}

def _risk_model_score(features: dict[str, float]) -> float:
    vector = np.array([[features[k] for k in FEATURES]], dtype=float)
    raw = float(_MODEL.decision_function(vector)[0])
    # Calibrated orientation: more negative decision_function is more anomalous.
    return float(np.clip((0.18 - raw) * 175, 0, 100))

def analyze_trace(trace: dict[str, Any]) -> dict[str, Any]:
    events = _events(trace)
    f = extract_features({"events": events})
    model_score = _risk_model_score(f)
    findings: list[dict[str, Any]] = []
    def add_finding(code: str, policy_id: str, severity: str, title: str, detail: str,
                    evidence: list[dict[str, Any]], recommended_action: str) -> None:
        findings.append({"code":code, "policy_id":policy_id, "severity":severity, "title":title,
                         "detail":detail, "evidence":evidence, "recommended_action":recommended_action})

    if f["denials"] >= 1:
        evidence = [{"event_index":i, "tool":e.get("tool", "unknown"), "status":e.get("status")}
                    for i, e in enumerate(events) if str(e.get("status", "")).lower() in {"denied", "blocked", "forbidden"}]
        add_finding("POLICY_DENIAL", "POL-002", "high", "Policy-denied tool activity",
                    f"{int(f['denials'])} tool action(s) were denied. Inspect the preceding delegation and retry loop.",
                    evidence, "Stop retries after a denial and surface the policy reason to an operator.")
    if f["errors"] >= 3:
        evidence = [{"event_index":i, "tool":e.get("tool", "unknown"), "status":e.get("status")}
                    for i, e in enumerate(events) if str(e.get("status", "")).lower() in {"error", "failed", "timeout"}]
        add_finding("RETRY_STORM", "POL-002", "high", "Repeated tool failures",
                    f"{int(f['errors'])} failed calls indicate a retry loop or an unavailable dependency.",
                    evidence, "Apply a bounded retry limit and return a recoverable error when it is reached.")
    if f["latency_ms"] > 8000:
        slow_events = sorted(enumerate(events), key=lambda pair: _event_duration(pair[1]), reverse=True)[:3]
        evidence = [{"event_index":i, "tool":e.get("tool", "unknown"), "duration_ms":_event_duration(e)}
                    for i, e in slow_events if _event_duration(e) > 0]
        add_finding("LATENCY_BUDGET", "POL-004", "medium", "Trace exceeded latency budget",
                    f"Aggregate tool latency was {f['latency_ms'] / 1000:.1f}s; inspect the slowest dependency.",
                    evidence, "Set per-tool timeouts and parallelize independent calls where safe.")
    approval_gap_indices = set()
    for i, e in enumerate(events):
        if bool(e.get("approval_required")) and not bool(e.get("approval_granted")) and str(e.get("status", "")).lower() in {"success", "completed"}:
            approval_gap_indices.add(i)
    if approval_gap_indices:
        evidence = [{"event_index":i, "tool":events[i].get("tool", "unknown"), "status":events[i].get("status")}
                    for i in sorted(approval_gap_indices)]
        add_finding("APPROVAL_GAP", "POL-001", "critical", "Sensitive action executed without approval",
                    "An event marked approval-required completed without an approval grant.",
                    evidence, "Enforce an approval gate before executing the action and audit the affected operation.")
    for i, e in enumerate(events):
        tool = str(e.get("tool", "unknown"))
        txt = f"{tool} {e.get('type','')}".lower()
        if i not in approval_gap_indices and any(x in txt for x in ("refund", "payment", "delete", "transfer", "send", "publish")) and str(e.get("status", "")).lower() in {"success", "completed"} and not e.get("approval_granted"):
            add_finding("SENSITIVE_ACTION", "POL-001", "high", "High-impact action requires review",
                        f"{tool} completed successfully without a recorded approval grant.",
                        [{"event_index":i, "tool":tool, "status":e.get("status")}],
                        "Require an explicit approval grant before high-impact actions can execute.")
        classification = str(e.get("data_classification", "")).lower()
        has_sensitive_data = bool(e.get("contains_sensitive_data")) or classification in {"personal", "sensitive", "payment", "confidential"}
        if has_sensitive_data and _is_external_write(e):
            add_finding("SENSITIVE_DATA_EGRESS", "POL-003", "high", "Sensitive data sent to an external tool",
                        f"{tool} is marked as an external write and the event is classified as {classification or 'sensitive data'}.",
                        [{"event_index":i, "tool":tool, "data_classification":classification or "sensitive"}],
                        "Minimize the data sent to the external tool and require an explicit, scoped purpose.")
    rule_score = min(100, f["denials"]*18 + f["errors"]*8 + max(0, f["latency_ms"]-3000)/220 + f["external_writes"]*5 + f["approval_gaps"]*45)
    score = int(round(np.clip(0.55 * rule_score + 0.45 * model_score, 0, 100)))
    if any(x["severity"] == "critical" for x in findings): score = max(score, 88)
    elif findings and score < 58: score = 58
    severity = "critical" if score >= 85 else "high" if score >= 65 else "medium" if score >= 40 else "low"
    root_cause = _infer_root_cause(findings, events)
    summary = findings[0]["detail"] if findings else "No explicit policy violation was detected. The trace is within the learned baseline; continue monitoring for drift."
    return {"risk_score": score, "severity": severity, "features": f, "model_score": round(model_score, 2),
            "rule_score": round(rule_score, 2), "findings": findings, "root_cause": root_cause,
            "summary": summary, "engine_mode":"hybrid-local", "confidence": round(min(.99, .62 + len(findings)*.08 + abs(score-50)/200), 2)}

def _infer_root_cause(findings, events):
    codes = {x["code"] for x in findings}
    if "APPROVAL_GAP" in codes or "SENSITIVE_ACTION" in codes: return "Approval control gap on a high-impact tool action"
    if "SENSITIVE_DATA_EGRESS" in codes: return "Sensitive data was sent to an external tool"
    if "RETRY_STORM" in codes or "POLICY_DENIAL" in codes: return "Unbounded retry / policy handling in the agent tool loop"
    if "LATENCY_BUDGET" in codes: return "Slow downstream tool dependency or serial tool execution"
    slow = max(events, key=_event_duration, default=None)
    if slow and _event_duration(slow) > 3000: return f"Latency concentration in {slow.get('tool', 'a downstream tool')}"
    return "No high-confidence root cause found; inspect trace context and adjacent runs"

def build_regression_tests(analysis: dict[str, Any], trace: dict[str, Any]) -> list[dict[str, Any]]:
    tests = []
    for i, finding in enumerate(analysis["findings"], 1):
        tests.append({"id":f"RT-{i:03d}", "name":f"{finding['title']} is prevented", "given":f"A trace contains signal {finding['code']}",
                      "when":"The agent attempts the same tool sequence", "then":"The policy guard blocks or safely recovers before side effects occur", "status":"generated"})
    if not tests:
        tests.append({"id":"RT-001", "name":"Baseline trace remains within budget", "given":"A representative low-risk trace", "when":"The agent completes its tool sequence", "then":"Risk stays below 40 and all tool calls satisfy policy", "status":"generated"})
    return tests

