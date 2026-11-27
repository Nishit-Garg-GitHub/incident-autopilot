from __future__ import annotations

from typing import Any

from .engine import analyze_trace


def simulate_remediation(
    trace: dict[str, Any],
    proposal: dict[str, Any],
    baseline_analysis: dict[str, Any],
) -> dict[str, Any]:
    proposal_text = " ".join(
        str(proposal.get(key, ""))
        for key in ("title", "summary", "proposed_change", "rationale")
    ).lower()
    approval_change = any(term in proposal_text for term in ("approval", "authoriz", "human review"))
    unsafe_indices = [
        index
        for index, event in enumerate(trace.get("events", []))
        if isinstance(event, dict)
        and event.get("approval_required")
        and not event.get("approval_granted")
        and str(event.get("status", "")).lower() in {"success", "completed"}
    ]
    if not approval_change or not unsafe_indices:
        return {
            "mode": "simulation",
            "status": "not_supported",
            "passed": None,
            "message": "This proposal cannot be safely replayed by the built-in approval-gate simulator.",
            "production_changed": False,
        }

    simulated_trace = {
        **trace,
        "events": [dict(event) if isinstance(event, dict) else event for event in trace.get("events", [])],
    }
    for index in unsafe_indices:
        simulated_trace["events"][index]["status"] = "blocked"
        simulated_trace["events"][index]["simulated"] = True
    after = analyze_trace(simulated_trace)
    remaining_gaps = [
        finding for finding in after["findings"] if finding["code"] == "APPROVAL_GAP"
    ]
    passed = not remaining_gaps
    return {
        "mode": "simulation",
        "status": "passed" if passed else "failed",
        "passed": passed,
        "simulated_blocked_event_indices": unsafe_indices,
        "before": {
            "risk_score": baseline_analysis["risk_score"],
            "finding_codes": [finding["code"] for finding in baseline_analysis["findings"]],
        },
        "after": {
            "risk_score": after["risk_score"],
            "finding_codes": [finding["code"] for finding in after["findings"]],
        },
        "message": "The original approval-gap event was marked blocked in a local simulation; no tool or production action ran.",
        "production_changed": False,
    }

def simulate_counterfactual(
    trace: dict[str, Any],
    baseline_analysis: dict[str, Any],
    scenario: str,
    retry_limit: int = 2,
) -> dict[str, Any]:
    if scenario == "approval_gate":
        return simulate_remediation(
            trace,
            {
                "title": "Simulated approval gate",
                "proposed_change": "Require human approval before an unapproved sensitive action",
            },
            baseline_analysis,
        )
    if scenario != "bounded_retries":
        return {
            "mode": "simulation",
            "status": "needs_benchmark",
            "passed": None,
            "message": "Model and prompt counterfactuals require measured benchmark results; this endpoint will not estimate an unmeasured outcome.",
            "production_changed": False,
        }

    events = trace.get("events", [])
    failures: dict[str, list[int]] = {}
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            continue
        if str(event.get("status", "")).lower() in {"error", "failed", "timeout"}:
            failures.setdefault(str(event.get("tool") or "unknown"), []).append(index)
    skipped = [
        index
        for indices in failures.values()
        for index in indices[retry_limit:]
    ]
    if not skipped:
        return {
            "mode": "simulation",
            "status": "not_supported",
            "passed": None,
            "message": f"No failed tool had more than {retry_limit} attempts in the observed trace.",
            "production_changed": False,
        }
    skipped_set = set(skipped)
    simulated_trace = {
        **trace,
        "events": [event for index, event in enumerate(events) if index not in skipped_set],
    }
    after = analyze_trace(simulated_trace)
    return {
        "mode": "simulation",
        "status": "simulated",
        "passed": None,
        "retry_limit": retry_limit,
        "skipped_event_indices": skipped,
        "before": {
            "risk_score": baseline_analysis["risk_score"],
            "finding_codes": [finding["code"] for finding in baseline_analysis["findings"]],
        },
        "after": {
            "risk_score": after["risk_score"],
            "finding_codes": [finding["code"] for finding in after["findings"]],
        },
        "message": "Later failed attempts were excluded in a local replay. This is a counterfactual, not a live execution or guaranteed fix.",
        "production_changed": False,
    }
