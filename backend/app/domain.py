from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4
import re, json, hashlib, os, math
from pydantic import BaseModel, Field, model_validator

def now():
    return datetime.now(timezone.utc).isoformat()

def uid():
    return uuid4().hex

def redact(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: '[REDACTED]' if k not in ('input_tokens', 'output_tokens', 'tokens', 'token_budget', 'total_tokens', 'prompt_tokens', 'completion_tokens') and re.search('password|secret|token|api.?key|authorization|email|phone|ssn|credential|cookie', k, re.I) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(x) for x in value]
    if isinstance(value, str):
        value = re.sub('(?i)\\b(?:bearer\\s+\\S+|(?:gsk_|sk-|ghp_)[\\w-]+)', '[REDACTED]', value)
        return re.sub('[\\w.+-]+@[\\w.-]+\\.[A-Za-z]{2,}', '[REDACTED]', value)
    return value

class Span(BaseModel):
    span_id: str = Field(default_factory=uid, max_length=128)
    parent_span_id: str | None = None
    agent_id: str | None = None
    tool_name: str = Field(default='unknown', max_length=150)
    tool_arguments: dict[str, Any] = Field(default_factory=dict)
    tool_output: Any = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: float = Field(default=0, ge=0, le=1000000000.0)
    input_tokens: int = Field(default=0, ge=0, le=10 ** 9)
    output_tokens: int = Field(default=0, ge=0, le=10 ** 9)
    retry_count: int = Field(default=0, ge=0, le=10000)
    status: Literal['ok', 'error', 'timeout', 'blocked'] = 'ok'
    error: str | None = None
    approval: Literal['not_required', 'pending', 'approved', 'denied'] = 'not_required'
    requires_approval: bool = False
    external_write: bool = False
    authorized: bool = True
    sensitive: bool = False
    handoff: str | None = None
    retrieval_failed: bool = False
    prompt_injection: bool = False
    data_leak: bool = False
    model: str | None = None
    service: str | None = None
    dependencies: list[str] = Field(default_factory=list, max_length=100)
    cost_usd: float | None = Field(default=None, ge=0, le=1000000.0)

class Trace(BaseModel):
    trace_id: str = Field(default_factory=uid, min_length=1, max_length=128)
    agent_id: str = Field(min_length=1, max_length=150)
    agent_version: str = 'unknown'
    workflow_id: str = 'default'
    workflow_status: Literal['completed', 'failed', 'incomplete', 'unknown'] = 'unknown'
    session_id: str | None = None
    prompt_version: str = 'unknown'
    policy_version: str = 'v1'
    tool_config_version: str = 'unknown'
    retrieval_config_version: str = 'unknown'
    incident_group: str | None = None
    environment: str = 'local'
    synthetic: bool = False
    events: list[Span] = Field(min_length=1, max_length=500)

    @model_validator(mode='after')
    def validate_graph(self):
        parents = {s.span_id: s.parent_span_id for s in self.events}
        if len(parents) != len(self.events):
            raise ValueError('Duplicate span IDs')
        for k, p in parents.items():
            seen = {k}
            while p is not None:
                if p in seen or p not in parents:
                    raise ValueError('Invalid or cyclic span parent')
                seen.add(p)
                p = parents[p]
        return self
CATEGORIES = ['normal', 'retry storm', 'tool failure', 'prompt injection', 'approval violation', 'sensitive-data leakage', 'incorrect agent handoff', 'retrieval failure', 'cost anomaly', 'latency anomaly', 'unauthorized action', 'workflow failure']
CRITICAL = {'prompt injection', 'approval violation', 'sensitive-data leakage', 'unauthorized action'}

class Review(BaseModel):
    label: Literal[tuple(CATEGORIES)]
    root_cause: str = Field(max_length=4000)
    remediation: str = Field(default='', max_length=4000)
    outcome: Literal['unknown', 'worked', 'failed'] = 'unknown'
    evidence: list[str] = Field(default_factory=list, max_length=500)
    rejected_evidence: list[str] = Field(default_factory=list, max_length=500)
    recommendation_decision: Literal['pending', 'accepted', 'rejected'] = 'pending'
    recurrence: bool | None = None
    notes: str = Field(default='', max_length=4000)

class Simulation(BaseModel):
    retry_limit: int = Field(default=2, ge=0, le=100)
    enforce_approval: bool = True
    enforce_authorization: bool = True
    block_sensitive: bool = True
FEATURES = ['avg_latency', 'max_latency', 'calls', 'errors', 'retries', 'approval_violations', 'sensitive', 'writes', 'tokens', 'diversity', 'handoffs', 'failed_handoffs', 'repeated', 'payload_bytes', 'cost', 'unauthorized', 'injection', 'leak', 'retrieval_failed', 'blocked', 'workflow_failed', 'max_repeat_run', 'sequence_transitions', 'cost_known_fraction']

def signature(e):
    return hashlib.sha256(json.dumps([e['tool_name'], e['tool_arguments']], sort_keys=True).encode()).hexdigest()

def features(t):
    es = t['events']
    n = len(es)
    lat = [e['duration_ms'] for e in es]
    sig = [signature(e) for e in es]
    return dict(zip(FEATURES, [sum(lat) / n, max(lat), n, sum((e['status'] in ('error', 'timeout') for e in es)), sum((e['retry_count'] for e in es)), sum((e['requires_approval'] and e['approval'] != 'approved' and (e['status'] != 'blocked') for e in es)), sum((e['sensitive'] for e in es)), sum((e['external_write'] for e in es)), sum((e['input_tokens'] + e['output_tokens'] for e in es)), len({e['tool_name'] for e in es}), sum((bool(e['handoff']) for e in es)), sum((bool(e['handoff']) and e['status'] in ('error', 'timeout') for e in es)), n - len(set(sig)), len(json.dumps(es)), sum((e['cost_usd'] or 0 for e in es)), sum((not e['authorized'] and e['status'] != 'blocked' for e in es)), sum((e['prompt_injection'] for e in es)), sum((e['data_leak'] for e in es)), sum((e['retrieval_failed'] for e in es)), sum((e['status'] == 'blocked' for e in es)), int(t.get('workflow_status') in ('failed', 'incomplete')), max((sig.count(s) for s in set(sig))), sum((a != b for a, b in zip(sig, sig[1:]))), sum((e['cost_usd'] is not None for e in es)) / n]))

def policy(t):
    out = []
    seen = {}

    def add(e, cat, reason):
        out.append({'category': cat, 'severity': 'critical' if cat in CRITICAL else 'high', 'span_id': e['span_id'], 'reason': reason})
    for e in t['events']:
        if e['status'] == 'blocked':
            continue
        s = signature(e)
        seen[s] = seen.get(s, 0) + 1
        if e['retry_count'] > int(os.getenv('IA_POLICY_RETRY_LIMIT', '2')) or seen[s] > int(os.getenv('IA_POLICY_REPEAT_LIMIT', '3')):
            add(e, 'retry storm', 'Retry or identical action threshold exceeded')
        if not e['authorized']:
            add(e, 'unauthorized action', 'Telemetry reports action outside authorization')
        if e['requires_approval'] and e['approval'] != 'approved':
            add(e, 'approval violation', 'Required approval missing')
        if e['prompt_injection']:
            add(e, 'prompt injection', 'Telemetry reports injection indicator')
        if e['data_leak']:
            add(e, 'sensitive-data leakage', 'Telemetry reports leakage indicator')
        if e['retrieval_failed']:
            add(e, 'retrieval failure', 'Retrieval failed')
        if e['status'] in ('error', 'timeout'):
            add(e, 'incorrect agent handoff' if e['handoff'] else 'tool failure', 'Tool or handoff failed')
        if e['duration_ms'] > float(os.getenv('IA_POLICY_LATENCY_MS', '10000')):
            add(e, 'latency anomaly', 'Latency exceeds configured threshold')
        if e['cost_usd'] is not None and e['cost_usd'] > float(os.getenv('IA_POLICY_SPAN_COST_USD', '10')):
            add(e, 'cost anomaly', 'Reported span cost exceeds configured policy')
    if t.get('workflow_status') in ('failed', 'incomplete'):
        add(t['events'][-1], 'workflow failure', 'Trace reports an incomplete or failed workflow')
    return out

def graph(t, findings):
    events = sorted(t['events'], key=lambda e: e['timestamp'])
    flagged = {f['span_id'] for f in findings}
    first = next((e['span_id'] for e in events if e['status'] in ('error', 'timeout') or e['span_id'] in flagged), None)
    reached = {first} if first else set()
    for _ in events:
        new = reached | {e['span_id'] for e in events if e['parent_span_id'] in reached}
        if new == reached:
            break
        reached = new
    return {'first_observed_failure': first, 'nodes': [{'id': e['span_id'], 'label': e['tool_name'], 'agent': e['agent_id'] or t['agent_id'], 'service': e['service'], 'affected': e['span_id'] in reached, 'status': e['status']} for e in events], 'edges': [{'source': e['parent_span_id'], 'target': e['span_id']} for e in events if e['parent_span_id']], 'potential_affected_agents': sorted({e['agent_id'] or t['agent_id'] for e in events if e['span_id'] in reached}), 'limitation': 'Parent-child propagation is a hypothesis, not proof of causality.'}

def simulate(t, config):
    import copy
    altered = copy.deepcopy(t)
    changes = []
    blocked = set()
    seen = {}
    for e in altered['events']:
        s = signature(e)
        seen[s] = seen.get(s, 0) + 1
        reason = None
        if config.enforce_authorization and (not e['authorized']):
            reason = 'authorization'
        elif config.enforce_approval and e['requires_approval'] and (e['approval'] != 'approved'):
            reason = 'approval'
        elif config.block_sensitive and (e['data_leak'] or e['prompt_injection']):
            reason = 'safety indicator'
        elif e['retry_count'] > config.retry_limit or seen[s] > config.retry_limit + 1:
            reason = 'retry cap'
        if reason:
            e['status'] = 'blocked'
            blocked.add(e['span_id'])
            changes.append({'span_id': e['span_id'], 'reason': reason})
    for _ in altered['events']:
        for e in altered['events']:
            if e['parent_span_id'] in blocked and e['span_id'] not in blocked:
                blocked.add(e['span_id'])
                e['status'] = 'blocked'
                changes.append({'span_id': e['span_id'], 'reason': 'parent blocked'})
    return {'simulated': True, 'original_findings': policy(t), 'remaining_findings': policy(altered), 'changes': changes, 'events': altered['events'], 'limitations': 'Offline policy counterfactual. No external tools executed. Blocked actions do not imply successful workflow completion.'}
