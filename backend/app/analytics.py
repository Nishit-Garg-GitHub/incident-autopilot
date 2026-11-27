from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from .config import settings
from .database import connect

_FAILURES = {"error", "failed", "failure", "timeout", "denied", "blocked", "forbidden"}
_SUCCESS = {"success", "succeeded", "completed"}


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _integer(event: dict[str, Any], *keys: str) -> int:
    for key in keys:
        value = _number(event.get(key))
        if value is not None:
            return int(value)
    return 0


def trace_telemetry(trace: dict[str, Any]) -> dict[str, Any]:
    events = trace.get("events", [])
    events = [event for event in events if isinstance(event, dict)] if isinstance(events, list) else []
    model_usage: list[dict[str, Any]] = []
    cost_known = 0.0
    cost_available = False
    tool_calls: list[dict[str, Any]] = []
    latency_total = 0.0
    latency_samples = 0
    failures = 0
    successes = 0

    for event in events:
        status = str(event.get("status", "")).lower()
        if status in _FAILURES:
            failures += 1
        elif status in _SUCCESS:
            successes += 1
        reported_duration = _number(event.get("duration_ms"))
        duration = reported_duration or 0
        if reported_duration is not None:
            latency_total += reported_duration
            latency_samples += 1
        model = str(event.get("model") or "Unknown")
        event_type = str(event.get("type") or "").lower()
        input_tokens = _integer(event, "input_tokens", "prompt_tokens")
        output_tokens = _integer(event, "output_tokens", "completion_tokens")
        total_tokens = _integer(event, "total_tokens") or input_tokens + output_tokens
        is_model_call = bool(
            event.get("model")
            or input_tokens
            or output_tokens
            or any(term in event_type for term in ("model", "llm", "generation"))
        )
        if not is_model_call and (event.get("tool") or "tool" in event_type):
            tool_calls.append(
                {
                    "tool": str(event.get("tool") or "unknown"),
                    "status": status or "unknown",
                    "duration_ms": duration,
                    "failed": status in _FAILURES,
                    "succeeded": status in _SUCCESS,
                    "outcome_known": status in _FAILURES or status in _SUCCESS,
                }
            )
        if is_model_call:
            supplied_cost = _number(event.get("cost_usd"))
            if supplied_cost is None:
                supplied_cost = _number(event.get("cost"))
            estimated_cost = supplied_cost
            rates = settings.model_pricing.get(model)
            if estimated_cost is None and rates:
                estimated_cost = (
                    input_tokens * rates["input"] + output_tokens * rates["output"]
                ) / 1_000_000
            if estimated_cost is not None:
                cost_known += estimated_cost
                cost_available = True
            model_usage.append(
                {
                    "model": model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                    "cost_usd": estimated_cost,
                    "latency_ms": reported_duration,
                    "failed": status in _FAILURES,
                }
            )

    if not model_usage:
        metadata = trace.get("metadata")
        usage = metadata.get("usage") if isinstance(metadata, dict) else None
        if isinstance(usage, dict):
            model = str(usage.get("model") or trace.get("model") or "Unknown")
            input_tokens = _integer(usage, "input_tokens", "prompt_tokens")
            output_tokens = _integer(usage, "output_tokens", "completion_tokens")
            total_tokens = _integer(usage, "total_tokens") or input_tokens + output_tokens
            supplied_cost = _number(usage.get("cost_usd"))
            rates = settings.model_pricing.get(model)
            estimated_cost = supplied_cost
            if estimated_cost is None and rates:
                estimated_cost = (
                    input_tokens * rates["input"] + output_tokens * rates["output"]
                ) / 1_000_000
            if estimated_cost is not None:
                cost_known += estimated_cost
                cost_available = True
            model_usage.append(
                {
                    "model": model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                    "cost_usd": estimated_cost,
                    "latency_ms": _number(usage.get("latency_ms")),
                    "failed": False,
                }
            )

    metadata = trace.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    return {
        "events": events,
        "tools": tool_calls,
        "models": model_usage,
        "latency_ms": latency_total,
        "latency_samples": latency_samples,
        "failures": failures,
        "successes": successes,
        "cost_usd": cost_known if cost_available else None,
        "workflow": str(metadata.get("workflow") or trace.get("workflow") or "Unspecified"),
    }


def blast_radius(trace: dict[str, Any]) -> dict[str, Any]:
    metadata = trace.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    events = trace.get("events", [])
    tools = sorted(
        {
            str(event.get("tool"))
            for event in events
            if isinstance(event, dict) and event.get("tool")
        }
    ) if isinstance(events, list) else []
    downstream_tools = metadata.get("downstream_tools")
    dependent_agents = metadata.get("dependent_agents")
    affected_users = metadata.get("affected_users")
    return {
        "workflow": metadata.get("workflow") or trace.get("workflow"),
        "tools": downstream_tools if isinstance(downstream_tools, list) else tools,
        "dependent_agents": dependent_agents if isinstance(dependent_agents, list) else [],
        "affected_users": affected_users if isinstance(affected_users, list) else [],
        "telemetry_available": bool(
            metadata.get("workflow")
            or metadata.get("downstream_tools")
            or metadata.get("dependent_agents")
            or metadata.get("affected_users")
        ),
    }


def _group_cost(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        for model in row["telemetry"]["models"]:
            if key == "workflow":
                name = row["telemetry"].get("workflow")
            else:
                name = row.get(key)
            name = str(name or "Unknown")
            group = groups.setdefault(
                name,
                {"name": name, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
                     "priced_calls": 0, "calls": 0, "failures": 0, "latency_ms": 0.0,
                     "latency_samples": 0},
            )
            group["input_tokens"] += model["input_tokens"]
            group["output_tokens"] += model["output_tokens"]
            group["calls"] += 1
            group["failures"] += int(model["failed"])
            if model["latency_ms"] is not None:
                group["latency_ms"] += model["latency_ms"]
                group["latency_samples"] += 1
            if model["cost_usd"] is not None:
                group["cost_usd"] += model["cost_usd"]
                group["priced_calls"] += 1
    return [
        {
            **item,
            "cost_usd": round(item["cost_usd"], 8) if item["priced_calls"] else None,
            "mean_latency_ms": round(item["latency_ms"] / item["latency_samples"], 2) if item["latency_samples"] else None,
            "cost_coverage": round(item["priced_calls"] / item["calls"], 3) if item["calls"] else 0,
        }
        for item in groups.values()
    ]


def build_analytics() -> dict[str, Any]:
    with connect() as db:
        trace_rows = db.execute(
            "SELECT id, agent, created_at, payload_json, analysis_json FROM traces WHERE source!='synthetic_example' ORDER BY created_at"
        ).fetchall()
        incident_rows = db.execute(
            "SELECT id, agent, title, root_cause, severity, score, trace_id, analysis_json, events_json FROM incidents WHERE source!='synthetic_example'"
        ).fetchall()
        evaluation_rows = db.execute(
            """SELECT model, prompt_version, benchmark_size, valid_outputs,
                      mean_latency_ms, estimated_cost_usd, reviewer_alignment, created_at
               FROM evaluation_runs ORDER BY created_at"""
        ).fetchall()
        feedback_rows = db.execute(
            "SELECT recommended_fix, feedback_type FROM incident_feedback"
        ).fetchall()

    traces: list[dict[str, Any]] = []
    trace_costs: dict[str, float | None] = {}
    agent_stats: dict[str, dict[str, Any]] = {}
    tool_stats: dict[str, dict[str, Any]] = {}
    workflow_stats: dict[str, dict[str, Any]] = {}
    trends: dict[str, dict[str, Any]] = {}
    model_stats: dict[str, dict[str, Any]] = {}
    total_latency_samples = 0

    for row in trace_rows:
        trace = json.loads(row["payload_json"])
        telemetry = trace_telemetry(trace)
        try:
            stored_analysis = json.loads(row["analysis_json"])
        except (TypeError, json.JSONDecodeError):
            stored_analysis = {}
        llm_usage = stored_analysis.get("llm", {}).get("usage") if isinstance(stored_analysis, dict) else None
        if isinstance(llm_usage, dict):
            model_name = str(llm_usage.get("model") or "Unknown")
            input_tokens = _integer(llm_usage, "input_tokens")
            output_tokens = _integer(llm_usage, "output_tokens")
            supplied_cost = _number(llm_usage.get("cost_usd"))
            rates = settings.model_pricing.get(model_name)
            estimated_cost = supplied_cost
            if estimated_cost is None and rates:
                estimated_cost = (
                    input_tokens * rates["input"] + output_tokens * rates["output"]
                ) / 1_000_000
            telemetry["models"].append(
                {
                    "model": model_name,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": _integer(llm_usage, "total_tokens") or input_tokens + output_tokens,
                    "cost_usd": estimated_cost,
                    "latency_ms": _number(llm_usage.get("latency_ms")),
                    "failed": False,
                }
            )
            if estimated_cost is not None:
                telemetry["cost_usd"] = (telemetry["cost_usd"] or 0) + estimated_cost
        item = {
            "id": row["id"],
            "agent": row["agent"],
            "created_at": row["created_at"],
            "telemetry": telemetry,
        }
        traces.append(item)
        trace_costs[row["id"]] = telemetry["cost_usd"]
        agent = agent_stats.setdefault(
            row["agent"],
            {"name": row["agent"], "traces": 0, "calls": 0, "successes": 0,
             "failures": 0, "latency_ms": 0.0, "latency_samples": 0,
             "tool_success": 0, "tool_outcomes": 0, "tool_calls": 0},
        )
        agent["traces"] += 1
        agent["calls"] += telemetry["successes"] + telemetry["failures"]
        agent["successes"] += telemetry["successes"]
        agent["failures"] += telemetry["failures"]
        agent["latency_ms"] += telemetry["latency_ms"]
        agent["latency_samples"] += telemetry["latency_samples"]
        total_latency_samples += telemetry["latency_samples"]
        for event in telemetry["tools"]:
            tool = tool_stats.setdefault(
                event["tool"], {"name": event["tool"], "calls": 0, "successes": 0,
                                "failures": 0, "outcomes": 0, "latency_ms": 0.0,
                                "latency_samples": 0}
            )
            tool["calls"] += 1
            tool["failures"] += int(event["failed"])
            tool["successes"] += int(event["succeeded"])
            tool["outcomes"] += int(event["outcome_known"])
            if event["outcome_known"]:
                agent["tool_outcomes"] += 1
                agent["tool_success"] += int(event["succeeded"])
            if event["duration_ms"] > 0:
                tool["latency_ms"] += event["duration_ms"]
                tool["latency_samples"] += 1
            agent["tool_calls"] += 1
        workflow = workflow_stats.setdefault(
            telemetry["workflow"],
            {"name": telemetry["workflow"], "traces": 0, "calls": 0, "failures": 0, "cost_usd": 0.0, "priced_traces": 0},
        )
        workflow["traces"] += 1
        workflow["calls"] += telemetry["successes"] + telemetry["failures"]
        workflow["failures"] += telemetry["failures"]
        if telemetry["cost_usd"] is not None:
            workflow["cost_usd"] += telemetry["cost_usd"]
            workflow["priced_traces"] += 1
        day = row["created_at"][:10]
        trend = trends.setdefault(day, {"date": day, "traces": 0, "failures": 0, "cost_usd": 0.0, "priced_traces": 0})
        trend["traces"] += 1
        trend["failures"] += telemetry["failures"]
        if telemetry["cost_usd"] is not None:
            trend["cost_usd"] += telemetry["cost_usd"]
            trend["priced_traces"] += 1
        for model in telemetry["models"]:
            group = model_stats.setdefault(
                model["model"], {"name": model["model"], "calls": 0, "failures": 0, "input_tokens": 0,
                                 "output_tokens": 0, "latency_ms": 0.0, "latency_samples": 0,
                                 "cost_usd": 0.0, "priced_calls": 0},
            )
            group["calls"] += 1
            group["failures"] += int(model["failed"])
            group["input_tokens"] += model["input_tokens"]
            group["output_tokens"] += model["output_tokens"]
            if model["latency_ms"] is not None:
                group["latency_ms"] += model["latency_ms"]
                group["latency_samples"] += 1
            if model["cost_usd"] is not None:
                group["cost_usd"] += model["cost_usd"]
                group["priced_calls"] += 1

    total_calls = sum(item["calls"] for item in agent_stats.values())
    total_success = sum(item["successes"] for item in agent_stats.values())
    total_failures = sum(item["failures"] for item in agent_stats.values())
    total_latency = sum(item["latency_ms"] for item in agent_stats.values())
    for item in agent_stats.values():
        calls = item["calls"]
        item["success_rate"] = round(item["successes"] / calls * 100, 1) if calls else None
        item["mean_latency_ms"] = round(item["latency_ms"] / item["latency_samples"], 2) if item["latency_samples"] else None
        item["tool_reliability"] = round(item["tool_success"] / item["tool_outcomes"] * 100, 1) if item["tool_outcomes"] else None
        latency_score = max(0.0, 100 - (item["mean_latency_ms"] / 100)) if item["mean_latency_ms"] is not None else None
        incident_free_score = max(0.0, 100 - item["failures"] / max(1, item["traces"]) * 10)
        item["reliability_score"] = (
            round(
                item["success_rate"] * 0.55
                + incident_free_score * 0.25
                + latency_score * 0.20,
                1,
            )
            if item["success_rate"] is not None and latency_score is not None
            else None
        )
        item["score_components"] = {
            "success_rate_weight": 0.55,
            "incident_frequency_weight": 0.25,
            "latency_weight": 0.20,
            "incident_free_score": round(incident_free_score, 1),
            "latency_score": round(latency_score, 1) if latency_score is not None else None,
            "tool_reliability": item["tool_reliability"],
        }
    for item in tool_stats.values():
        item["reliability"] = round(item["successes"] / item["outcomes"] * 100, 1) if item["outcomes"] else None
        item["mean_latency_ms"] = round(item["latency_ms"] / item["latency_samples"], 2) if item["latency_samples"] else None
    for item in workflow_stats.values():
        item["failure_rate"] = round(item["failures"] / item["calls"] * 100, 1) if item["calls"] else None
        item["cost_usd"] = round(item["cost_usd"], 8) if item["priced_traces"] else None

    correlations: dict[str, dict[str, Any]] = {}
    for row in incident_rows:
        analysis = json.loads(row["analysis_json"])
        events = json.loads(row["events_json"] or "[]")
        tools = sorted({str(event.get("tool")) for event in events if isinstance(event, dict) and event.get("tool")})
        trace = next((item["telemetry"] for item in traces if item["id"] == row["trace_id"]), {})
        models = sorted({str(item.get("model")) for item in trace.get("models", []) if item.get("model") and item.get("model") != "Unknown"})
        investigation = analysis.get("llm", {})
        tags = [("finding", str(finding.get("code") or "UNKNOWN"), finding.get("severity")) for finding in analysis.get("findings", [])]
        tags.extend(("tool", tool, row["severity"]) for tool in tools)
        tags.extend(("model", model, row["severity"]) for model in models)
        if investigation.get("prompt_version"):
            tags.append(("prompt", str(investigation["prompt_version"]), row["severity"]))
        for kind, value, severity in tags:
            code = f"{kind}:{value}"
            group = correlations.setdefault(code, {"pattern": code, "incidents": [], "tools": defaultdict(int), "severity": severity})
            group["incidents"].append({"id": row["id"], "title": row["title"], "agent": row["agent"]})
            for tool in tools:
                group["tools"][tool] += 1
    correlation_groups = [
        {
            **group,
            "count": len(group["incidents"]),
            "tools": [{"name": name, "incidents": count} for name, count in group["tools"].items()],
        }
        for group in correlations.values()
        if len(group["incidents"]) > 1
    ]

    alignments: dict[str, list[float]] = defaultdict(list)
    prompt_runs: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in evaluation_rows:
        if row["reviewer_alignment"] is not None:
            alignments[row["model"]].append(row["reviewer_alignment"])
        prompt_runs[(row["model"], row["prompt_version"])].append(dict(row))
    alignment = {
        model: sum(scores) / len(scores)
        for model, scores in alignments.items()
        if scores
    }
    cheaper_comparable = []
    for candidate in model_stats.values():
        if not candidate["priced_calls"] or candidate["name"] not in alignment:
            continue
        candidate_cost = candidate["cost_usd"] / candidate["calls"]
        for baseline in model_stats.values():
            if baseline["name"] == candidate["name"] or not baseline["priced_calls"] or baseline["name"] not in alignment:
                continue
            baseline_cost = baseline["cost_usd"] / baseline["calls"]
            if candidate_cost < baseline_cost and alignment[candidate["name"]] >= alignment[baseline["name"]]:
                cheaper_comparable.append(
                    {
                        "model": candidate["name"],
                        "baseline_model": baseline["name"],
                        "reviewer_alignment": round(alignment[candidate["name"]], 4),
                        "baseline_alignment": round(alignment[baseline["name"]], 4),
                        "cost_per_call_usd": round(candidate_cost, 8),
                        "baseline_cost_per_call_usd": round(baseline_cost, 8),
                        "potential_savings_percent": round((1 - candidate_cost / baseline_cost) * 100, 1),
                    }
                )
    prompt_regressions = []
    for (model, version), runs in prompt_runs.items():
        if len(runs) < 2:
            continue
        previous, latest = runs[-2], runs[-1]
        previous_validity = previous["valid_outputs"] / previous["benchmark_size"] if previous["benchmark_size"] else None
        latest_validity = latest["valid_outputs"] / latest["benchmark_size"] if latest["benchmark_size"] else None
        previous_alignment = previous["reviewer_alignment"]
        latest_alignment = latest["reviewer_alignment"]
        validity_delta = latest_validity - previous_validity if latest_validity is not None and previous_validity is not None else None
        alignment_delta = latest_alignment - previous_alignment if latest_alignment is not None and previous_alignment is not None else None
        prompt_regressions.append(
            {
                "model": model,
                "prompt_version": version,
                "previous_validity_rate": round(previous_validity * 100, 1) if previous_validity is not None else None,
                "latest_validity_rate": round(latest_validity * 100, 1) if latest_validity is not None else None,
                "validity_delta": round(validity_delta * 100, 1) if validity_delta is not None else None,
                "alignment_delta": round(alignment_delta, 4) if alignment_delta is not None else None,
                "regression_detected": bool(
                    (validity_delta is not None and validity_delta < -0.05)
                    or (alignment_delta is not None and alignment_delta < -0.05)
                ),
            }
        )
    remediation_stats: dict[str, dict[str, int]] = {}
    for row in feedback_rows:
        strategy = str(row["recommended_fix"] or "").strip()
        if not strategy:
            continue
        stats = remediation_stats.setdefault(strategy, {"accepted": 0, "rejected": 0})
        stats[row["feedback_type"]] += 1
    remediation_effectiveness = [
        {
            "strategy": strategy,
            "accepted": stats["accepted"],
            "rejected": stats["rejected"],
            "review_count": stats["accepted"] + stats["rejected"],
            "acceptance_rate": round(stats["accepted"] / (stats["accepted"] + stats["rejected"]) * 100, 1),
        }
        for strategy, stats in sorted(
            remediation_stats.items(),
            key=lambda item: item[1]["accepted"] + item[1]["rejected"],
            reverse=True,
        )
    ]

    return {
        "generated_from": "stored trace and incident records",
        "trace_count": len(traces),
        "call_count": total_calls,
        "failure_count": total_failures,
        "success_rate": round(total_success / total_calls * 100, 1) if total_calls else None,
        "mean_latency_ms": round(total_latency / total_latency_samples, 2) if total_latency_samples else None,
        "cost_coverage": sum(
            1 for trace in traces if trace["telemetry"]["cost_usd"] is not None
        ),
        "agents": sorted(agent_stats.values(), key=lambda item: item["name"].lower()),
        "tools": sorted(tool_stats.values(), key=lambda item: (item["reliability"] if item["reliability"] is not None else -1, item["name"])),
        "workflows": sorted(workflow_stats.values(), key=lambda item: item["name"].lower()),
        "models": [
            {
                **item,
                "cost_usd": round(item["cost_usd"], 8) if item["priced_calls"] else None,
                "mean_latency_ms": round(item["latency_ms"] / item["latency_samples"], 2) if item["latency_samples"] else None,
                "cost_coverage": round(item["priced_calls"] / item["calls"], 3) if item["calls"] else 0,
                "failure_rate": round(item["failures"] / item["calls"] * 100, 1) if item["calls"] else None,
                "reviewer_alignment": alignment.get(item["name"]),
            }
            for item in model_stats.values()
        ],
        "cost_by_agent": _group_cost(traces, "agent"),
        "cost_by_workflow": _group_cost(traces, "workflow"),
        "cost_by_incident": [
            {
                "incident_id": row["id"],
                "title": row["title"],
                "agent": row["agent"],
                "cost_usd": trace_costs.get(row["trace_id"]),
            }
            for row in incident_rows
        ],
        "cost_trends": [
            {
                **trend,
                "cost_usd": round(trend["cost_usd"], 8) if trend["priced_traces"] else None,
            }
            for trend in sorted(trends.values(), key=lambda item: item["date"])
        ],
        "correlations": correlation_groups,
        "prompt_regressions": prompt_regressions,
        "remediation_effectiveness": remediation_effectiveness,
        "cheaper_comparable_models": cheaper_comparable,
        "cost_note": (
            "Costs use trace-reported cost_usd/cost values or configured model prices. "
            "Unpriced token usage is reported without a fabricated dollar estimate."
        ),
        "model_pricing_configured": bool(settings.model_pricing),
        "metrics_note": (
            "Reliability scores are advisory and use the disclosed 55% success, 25% incident-frequency, "
            "and 20% latency weighting. Metrics cover only telemetry supplied in stored traces."
        ),
    }
