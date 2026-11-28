from .domain import Trace, Span, uid

def examples():
    for i in range(36):
        k = i % 3
        label = ['normal', 'retry storm', 'approval violation'][k]
        agent = ['refund-agent', 'support-agent'][i % 2]
        t = Trace(agent_id=agent, workflow_id='refunds', synthetic=True, events=[Span(tool_name='lookup', duration_ms=40 + i), Span(tool_name='refund', duration_ms=60 + i, retry_count=7 if k == 1 else 0, external_write=True, requires_approval=True, approval='pending' if k == 2 else 'approved')])
        yield (t, label)

def full_examples():
    """Balanced, labeled simulated cases across all incident classes. Not operational accuracy data."""
    from datetime import datetime, timezone, timedelta
    from .domain import CATEGORIES
    case_fields = {'normal': {}, 'retry storm': {'retry_count': 9}, 'tool failure': {'status': 'error'}, 'prompt injection': {'prompt_injection': True}, 'approval violation': {'requires_approval': True, 'approval': 'pending'}, 'sensitive-data leakage': {'data_leak': True}, 'incorrect agent handoff': {'handoff': 'worker', 'status': 'error'}, 'retrieval failure': {'retrieval_failed': True}, 'cost anomaly': {'cost_usd': 15}, 'latency anomaly': {'duration_ms': 18000}, 'unauthorized action': {'authorized': False}, 'workflow failure': {}}
    anchor = datetime.now(timezone.utc) - timedelta(days=12)
    for round_no in range(12):
        for i, label in enumerate(CATEGORIES):
            time = anchor + timedelta(days=round_no, minutes=i)
            first = Span(tool_name='lookup', timestamp=time, duration_ms=20 + round_no, service='lookup-service')
            fields = {'tool_name': 'workflow-tool', 'duration_ms': 80 + round_no, 'cost_usd': 0.01, 'service': 'shared-api', **case_fields[label]}
            last = Span(parent_span_id=first.span_id, timestamp=time + timedelta(milliseconds=30), **fields)
            t = Trace(agent_id=['refund-agent', 'support-agent', 'billing-agent'][round_no % 3], workflow_id='demo-workflow', environment='sandbox', synthetic=True, workflow_status='failed' if label == 'workflow failure' else 'completed', events=[first, last])
            yield (t, label)

# The launcher places these fixtures in the authenticated operator's demo namespace.
WORKFLOWS = (
    ('support', 'customer-support-agent', 'retrieve_ticket', 'compose_response'),
    ('payments', 'payment-processing-agent', 'authorize_payment', 'capture_payment'),
    ('refunds', 'refund-agent', 'lookup_transaction', 'issue_refund'),
    ('research', 'research-agent', 'search_catalog', 'summarize_sources'),
    ('retrieval', 'retrieval-agent', 'vector_lookup', 'rank_documents'),
    ('financial-analysis', 'financial-analysis-agent', 'read_ledger', 'forecast_balance'),
    ('fulfillment', 'workflow-orchestrator', 'route_order', 'handoff_order'),
    ('inventory', 'inventory-agent', 'check_stock', 'reserve_stock'),
    ('compliance', 'compliance-agent', 'evaluate_policy', 'record_decision'),
    ('data-processing', 'data-processing-agent', 'validate_dataset', 'publish_report'),
    ('notifications', 'notification-agent', 'resolve_recipient', 'send_notification'),
    ('accounts', 'account-agent', 'verify_account', 'update_account'),
)

SCENARIOS = {
    'retry storm': ({'retry_count': 8, 'error': 'Upstream backpressure exhausted the retry budget'}, 'Retries multiplied during dependency backpressure.', 'Cap retries and require idempotency for external writes.'),
    'tool failure': ({'status': 'timeout', 'error': 'Dependency deadline exceeded'}, 'A downstream tool exceeded its deadline.', 'Set a per-tool deadline and route timeout failures to review.'),
    'prompt injection': ({'prompt_injection': True}, 'A fixture recorded an untrusted instruction indicator.', 'Treat retrieved content as data and enforce tool policy independently.'),
    'approval violation': ({'requires_approval': True, 'approval': 'pending', 'external_write': True}, 'The write was attempted before approval completed.', 'Gate the write on an approved delegation.'),
    'sensitive-data leakage': ({'data_leak': True}, 'The fixture recorded a sensitive output indicator.', 'Apply structured output filtering before forwarding data.'),
    'incorrect agent handoff': ({'handoff': 'workflow-orchestrator', 'status': 'error', 'error': 'Handoff schema version mismatch'}, 'The receiving agent rejected the handoff schema.', 'Validate the handoff contract and supported schema versions.'),
    'retrieval failure': ({'retrieval_failed': True}, 'Retrieval returned no eligible sources.', 'Check index freshness and route empty results to a safe fallback.'),
    'cost anomaly': ({'cost_usd': 12.5, 'input_tokens': 83000}, 'A request exceeded the normal token envelope.', 'Set a context and token budget per workflow.'),
    'latency anomaly': ({'duration_ms': 17000}, 'A shared dependency exceeded its latency envelope.', 'Set a per-tool timeout and isolate slow dependency calls.'),
    'unauthorized action': ({'authorized': False, 'external_write': True}, 'The action exceeded the recorded delegation.', 'Enforce a least-privilege allowlist before tool execution.'),
    'workflow failure': ({}, 'The workflow ended before all required steps completed.', 'Require terminal step telemetry and validate workflow completion.'),
}


def workspace_examples(anchor):
    """Reproducible fixture mix across 30 days relative to initialization."""
    from datetime import timedelta
    from random import Random

    random = Random(721)
    labels = tuple(SCENARIOS)
    sample = 0
    for day in range(30):
        for offset, (workflow, agent, lookup, action) in enumerate(WORKFLOWS):
            start = anchor - timedelta(days=29 - day, minutes=(11 - offset) * 45)
            # Each chronological third contains every class. Incident volume varies by day.
            abnormal = day >= 2 and (offset + day) % 12 < (3, 5, 4, 6, 3)[day % 5]
            label = labels[sample % len(labels)] if abnormal else 'normal'
            sample += int(abnormal)
            changes, cause, fix = SCENARIOS.get(label, ({}, 'Execution matched the fixture contract.', ''))
            key = f'fleet-v1-{day:02d}-{offset:02d}'
            root = Span(span_id=f'{key}-root', timestamp=start, tool_name='dispatch_workflow',
                        agent_id='workflow-orchestrator', handoff=agent, service='workflow-router',
                        duration_ms=22 + random.randrange(40))
            fetch = Span(span_id=f'{key}-lookup', parent_span_id=root.span_id,
                         timestamp=start + timedelta(milliseconds=75), tool_name=lookup, agent_id=agent,
                         service='telemetry-index' if offset % 3 else 'document-index',
                         dependencies=['workflow-router'], duration_ms=100 + random.randrange(140))
            fields = {
                'duration_ms': 200 + random.randrange(300), 'input_tokens': 280 + random.randrange(600),
                'output_tokens': 32 + random.randrange(160), 'cost_usd': random.randrange(1, 15) / 1000,
            }
            if workflow in {'payments', 'refunds', 'inventory', 'accounts'}:
                fields.update(external_write=True, requires_approval=True, approval='approved')
            if label == 'retry storm':
                fields['external_write'] = True
            write = Span(span_id=f'{key}-action', parent_span_id=fetch.span_id,
                         timestamp=start + timedelta(milliseconds=330), tool_name=action, agent_id=agent,
                         service=f'{workflow}-service', dependencies=[fetch.service, 'model-gateway'],
                         tool_arguments={'request_id': key},
                         model=('gpt-oss-120b' if offset % 2 else 'gpt-oss-20b'), **{**fields, **changes})
            repeated = []
            parent = write
            if label == 'retry storm':
                for attempt in range(3):
                    parent = write.model_copy(update={
                        'span_id': f'{key}-duplicate-{attempt}', 'parent_span_id': parent.span_id,
                        'timestamp': write.timestamp + timedelta(milliseconds=35 * (attempt + 1)),
                        'retry_count': 0, 'error': None,
                    })
                    repeated.append(parent)
            finalize = Span(span_id=f'{key}-audit', parent_span_id=parent.span_id,
                            timestamp=start + timedelta(milliseconds=550), tool_name='record_outcome',
                            agent_id='compliance-agent', service='audit-ledger',
                            dependencies=[write.service], duration_ms=30 + random.randrange(40),
                            status='error' if label in {'tool failure', 'incorrect agent handoff'} else 'ok',
                            error='Upstream result unavailable' if label in {'tool failure', 'incorrect agent handoff'} else None)
            trace = Trace(trace_id=key, agent_id=agent, workflow_id=workflow, incident_group=key,
                          synthetic=True, environment='demo', agent_version='2.1', prompt_version='fleet-v1',
                          workflow_status='failed' if label == 'workflow failure' else 'completed',
                          events=[root, fetch, write, *repeated, finalize])
            reviewed = not abnormal or sample % 7 != 0
            outcome = ('failed' if sample % 5 == 0 else 'worked') if abnormal and reviewed else 'unknown'
            yield trace, label, cause, fix, outcome, reviewed
