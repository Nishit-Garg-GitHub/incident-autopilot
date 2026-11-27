from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="allow")
    timestamp: str = Field(default_factory=now_iso, max_length=80)
    type: str = Field(default="tool_call", max_length=80)
    tool: str = Field(default="unknown", max_length=200)
    status: str = Field(default="success", max_length=50)
    duration_ms: float = Field(default=0, ge=0, allow_inf_nan=False)
    input_summary: str = ""
    output_summary: str = ""
    approval_required: bool = False
    approval_granted: bool = False
    policy: str | None = None

class TraceInput(BaseModel):
    model_config = ConfigDict(extra="allow")
    trace_id: str | None = Field(default=None, max_length=200)
    agent: str = Field(default="Unknown agent", min_length=1, max_length=200)
    environment: str = Field(default="production", min_length=1, max_length=100)
    user_id: str | None = Field(default=None, max_length=200)
    events: list[TraceEvent] = Field(default_factory=list, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)

class IncidentStatus(BaseModel):
    status: Literal["open", "investigating", "resolved"]

class ResolveRequest(BaseModel):
    resolution_note: str = "Resolved by operator"

class FeedbackRequest(BaseModel):
    feedback_type: Literal["accepted", "rejected"]
    reviewer: str = Field(default="Operator", min_length=1, max_length=120)
    comment: str = Field(default="", max_length=2000)
    accepted_fix: str | None = Field(default=None, max_length=2000)

class RemediationDecisionRequest(BaseModel):
    status: Literal["approved", "rejected"]
    decision_note: str = Field(default="", max_length=2000)

class CopilotRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1200)
    incident_id: str | None = Field(default=None, max_length=200)

class CounterfactualRequest(BaseModel):
    scenario: Literal["approval_gate", "bounded_retries", "model", "prompt"]
    parameter: str | None = Field(default=None, max_length=160)
    retry_limit: int = Field(default=2, ge=1, le=5)

class PromptVersionRequest(BaseModel):
    version: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    prompt_text: str = Field(min_length=30, max_length=8000)

class EvaluationRequest(BaseModel):
    prompt_version: str = Field(default="investigation-v1", min_length=1, max_length=80)

class AnalyzeResponse(BaseModel):
    incident: dict[str, Any]
    analysis: dict[str, Any]
    trace_id: str
