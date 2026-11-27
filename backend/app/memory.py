from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

from .database import connect

_VECTOR_SIZE = 512
_VECTORIZER = HashingVectorizer(
    n_features=_VECTOR_SIZE,
    alternate_sign=False,
    norm="l2",
    ngram_range=(1, 2),
    stop_words="english",
)


def _analysis(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


def incident_memory_text(incident: dict[str, Any]) -> str:
    analysis = _analysis(incident.get("analysis"))
    findings = analysis.get("findings", [])
    findings_text = " ".join(
        f"{item.get('code', '')} {item.get('title', '')} {item.get('detail', '')}"
        for item in findings
        if isinstance(item, dict)
    )
    events = incident.get("events", [])
    tools = " ".join(
        str(event.get("tool", ""))
        for event in events
        if isinstance(event, dict)
    )
    return " ".join(
        str(value)
        for value in (
            incident.get("title"),
            incident.get("summary"),
            incident.get("root_cause") or analysis.get("root_cause"),
            findings_text,
            tools,
        )
        if value
    )


def _embedding(text: str) -> list[float]:
    return _VECTORIZER.transform([text]).toarray()[0].astype(float).tolist()


def save_incident_memory(db, incident: dict[str, Any]) -> None:
    text = incident_memory_text(incident)
    feedback = db.execute(
        """
        SELECT feedback_type, comment, accepted_fix FROM incident_feedback
        WHERE incident_id=? ORDER BY created_at DESC LIMIT 10
        """,
        (incident["id"],),
    ).fetchall()
    feedback_text = " ".join(
        str(value)
        for item in feedback
        for value in (item["feedback_type"], item["comment"], item["accepted_fix"])
        if value
    )
    text = " ".join((text, feedback_text))
    if not text.strip():
        return
    db.execute(
        """
        INSERT INTO incident_memory(incident_id, memory_text, embedding_json, updated_at)
        VALUES(?,?,?,?)
        ON CONFLICT(incident_id) DO UPDATE SET
            memory_text=excluded.memory_text,
            embedding_json=excluded.embedding_json,
            updated_at=excluded.updated_at
        """,
        (
            incident["id"],
            text,
            json.dumps(_embedding(text)),
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def backfill_missing_memories() -> None:
    with connect() as db:
        rows = db.execute(
            """
            SELECT i.id, i.title, i.summary, i.root_cause, i.analysis_json,
                   i.events_json, i.source
            FROM incidents i
            LEFT JOIN incident_memory m ON m.incident_id=i.id
            WHERE m.incident_id IS NULL AND i.source!='synthetic_example'
            """
        ).fetchall()
        for row in rows:
            save_incident_memory(
                db,
                {
                    "id":row["id"],
                    "title":row["title"],
                    "summary":row["summary"],
                    "root_cause":row["root_cause"],
                    "analysis":_analysis(row["analysis_json"]),
                    "events":json.loads(row["events_json"] or "[]"),
                },
            )


def retrieve_similar_incidents(
    analysis: dict[str, Any], trace: dict[str, Any], limit: int = 3
) -> list[dict[str, Any]]:
    query = incident_memory_text(
        {
            "title": analysis.get("findings", [{}])[0].get("title", "")
            if analysis.get("findings")
            else "",
            "summary": analysis.get("summary", ""),
            "root_cause": analysis.get("root_cause", ""),
            "analysis": analysis,
            "events": trace.get("events", []),
        }
    )
    query_vector = np.asarray(_embedding(query), dtype=float)
    if not np.any(query_vector):
        return []

    with connect() as db:
        rows = db.execute(
            """
            SELECT i.id, i.title, i.summary, i.severity, i.status, i.root_cause,
                   i.created_at, i.analysis_json, i.events_json, m.embedding_json,
                   (SELECT f.feedback_type FROM incident_feedback f
                    WHERE f.incident_id=i.id ORDER BY f.created_at DESC LIMIT 1) AS feedback_type,
                   (SELECT f.accepted_fix FROM incident_feedback f
                    WHERE f.incident_id=i.id AND f.accepted_fix IS NOT NULL
                    ORDER BY f.created_at DESC LIMIT 1) AS accepted_fix
            FROM incidents i
            LEFT JOIN incident_memory m ON m.incident_id=i.id
            WHERE i.source!='synthetic_example'
            """
        ).fetchall()

    matches: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        incident_analysis = _analysis(item.pop("analysis_json"))
        events = json.loads(item.pop("events_json") or "[]")
        try:
            stored = np.asarray(json.loads(item.pop("embedding_json")), dtype=float)
        except (TypeError, ValueError, json.JSONDecodeError):
            stored = np.asarray(
                _embedding(
                    incident_memory_text(
                        {
                            **item,
                            "analysis": incident_analysis,
                            "events": events,
                        }
                    )
                ),
                dtype=float,
            )
        similarity = float(np.dot(query_vector, stored)) if stored.shape == query_vector.shape else 0.0
        if similarity < 0.08:
            continue
        matches.append(
            {
                "id": item["id"],
                "title": item["title"],
                "root_cause": item["root_cause"],
                "severity": item["severity"],
                "status": item["status"],
                "similarity": round(similarity, 3),
                "feedback_type": item["feedback_type"],
                "accepted_fix": item["accepted_fix"],
                "findings": [
                    {"code": finding.get("code"), "title": finding.get("title")}
                    for finding in incident_analysis.get("findings", [])
                    if isinstance(finding, dict)
                ],
            }
        )
    return sorted(matches, key=lambda match: match["similarity"], reverse=True)[:limit]
