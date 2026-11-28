"""Explicit legacy and OTLP JSON adapters; no external calls."""
from datetime import datetime, timezone
import hashlib, json
from .domain import Trace, Span

def legacy(payload):
    if 'agent_id' in payload:
        return Trace.model_validate(payload)
    tid = payload.get('trace_id') or hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32]
    events = []
    status = {'success': 'ok', 'ok': 'ok', 'error': 'error', 'failed': 'error', 'failure': 'error', 'timeout': 'timeout', 'denied': 'blocked', 'blocked': 'blocked'}
    for idx, e in enumerate(payload.get('events', [])):
        events.append(Span(span_id=e.get('span_id') or f'{tid}-{idx}', timestamp=e.get('timestamp') or '1970-01-01T00:00:00Z', tool_name=e.get('tool', 'unknown'), status=status.get(e.get('status', 'success').lower(), 'error'), duration_ms=e.get('duration_ms', 0), tool_arguments={'summary': e.get('input_summary', '')}, tool_output=e.get('output_summary', ''), requires_approval=e.get('approval_required', False), approval='approved' if e.get('approval_granted') else 'pending' if e.get('approval_required') else 'not_required', retry_count=e.get('retry_count', 0)))
    return Trace(trace_id=tid, agent_id=payload.get('agent', 'Unknown agent'), environment=payload.get('environment', 'production'), synthetic=payload.get('source') == 'synthetic_example' or payload.get('metadata', {}).get('source') == 'synthetic_example', events=events)

def otlp(payload):
    """OTLP HTTP JSON subset. Complete traces only; protobuf and partial batches unsupported."""
    traces = {}

    def attrs(xs):
        return {a['key']: next(iter(a.get('value', {}).values()), None) for a in xs}
    for rs in payload.get('resourceSpans', []):
        resource = attrs(rs.get('resource', {}).get('attributes', []))
        for scope in rs.get('scopeSpans', []):
            for s in scope.get('spans', []):
                a = attrs(s.get('attributes', []))
                tid = s['traceId']
                span_id = s['spanId']
                start = int(s['startTimeUnixNano'])
                end = int(s['endTimeUnixNano'])
                code = s.get('status', {}).get('code', 0)
                agent = str(a.get('agent.id') or resource.get('service.name') or 'unknown')
                trace = traces.setdefault(tid, {'trace_id': tid, 'agent_id': agent, 'environment': str(resource.get('deployment.environment.name', 'local')), 'events': []})
                trace['events'].append(dict(span_id=span_id, parent_span_id=s.get('parentSpanId') or None, agent_id=agent, tool_name=str(a.get('gen_ai.tool.name') or s.get('name', 'unknown')), timestamp=datetime.fromtimestamp(start / 1000000000.0, timezone.utc).isoformat(), duration_ms=max(0, (end - start) / 1000000.0), status='error' if code in (2, 'STATUS_CODE_ERROR') else 'ok', input_tokens=int(a.get('gen_ai.usage.input_tokens', 0)), output_tokens=int(a.get('gen_ai.usage.output_tokens', 0)), service=str(resource.get('service.name', 'unknown'))))
    return [Trace.model_validate(t) for t in traces.values()]

def otlp_protobuf(body):
    """Translate standard OTLP protobuf into the same validated JSON adapter."""
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
    from google.protobuf.json_format import MessageToDict
    request = ExportTraceServiceRequest()
    request.ParseFromString(body)
    payload = MessageToDict(request)
    import base64
    for resource in payload.get('resourceSpans', []):
        for scope in resource.get('scopeSpans', []):
            for span in scope.get('spans', []):
                for key in ('traceId', 'spanId', 'parentSpanId'):
                    if span.get(key):
                        span[key] = base64.b64decode(span[key]).hex()
    return otlp(payload)
