"""Workspace-scoped operational briefing derived from persisted telemetry."""
from collections import Counter, defaultdict

from .behavior import reliability, timestamp


def operations_snapshot(rows, tests, models):
    by_agent = defaultdict(list)
    by_day = defaultdict(list)
    categories = Counter()
    for row in rows:
        by_agent[row['trace']['agent_id']].append(row)
        by_day[timestamp(row)[:10]].append(row)
        categories.update(f['category'] for f in row['findings'])

    def counts(records):
        spans = [span for row in records for span in row['trace']['events']]
        reported_costs = [span['cost_usd'] for span in spans if span['cost_usd'] is not None]
        count = len(spans)
        return {
            'traces': len(records), 'incidents': sum(row['incident'] for row in records), 'spans': count,
            'tool_success_rate': sum(span['status'] == 'ok' for span in spans) / count if count else None,
            'avg_latency_ms': sum(span['duration_ms'] for span in spans) / count if count else None,
            'tokens': sum(span['input_tokens'] + span['output_tokens'] for span in spans),
            'known_cost_usd': sum(reported_costs) if reported_costs else None,
            'cost_coverage': len(reported_costs) / count if count else None,
        }

    ordered = sorted((row for row in rows if row['incident']), key=timestamp, reverse=True)
    active = [row for row in ordered if (row.get('review') or {}).get('label') != 'normal'
              and (row.get('review') or {}).get('outcome') != 'worked']
    critical = [row for row in active if any(f['severity'] == 'critical' for f in row['findings'])]
    ranked = sorted(reliability(rows, tests)['agents'], key=lambda agent: agent['score'])
    fleet_size = sum(agent['traces'] for agent in ranked)
    score = round(sum(agent['score'] * agent['traces'] for agent in ranked) / fleet_size, 1) if fleet_size else None
    reviews = [row['review'] for row in rows if row.get('review')]
    production = next((model for model in models if model['status'] == 'production'), None)
    services = defaultdict(lambda: {'spans': 0, 'failed_spans': 0, 'agents': set()})
    for row in rows:
        for span in row['trace']['events']:
            if span['service']:
                service = services[span['service']]
                service['spans'] += 1
                service['failed_spans'] += span['status'] in {'error', 'timeout'}
                service['agents'].add(span['agent_id'] or row['trace']['agent_id'])
    dependency_health = [
        {'service': name, 'spans': values['spans'], 'failed_spans': values['failed_spans'], 'agents': len(values['agents'])}
        for name, values in sorted(services.items(), key=lambda item: (-item[1]['failed_spans'], item[0]))[:5]
    ]
    focus = critical[:1] or active[:1]
    brief = 'Connect telemetry or open Demo Workspace to begin monitoring.'
    if rows:
        brief = f'{len(rows)} executions across {len(by_agent)} agents. {len(active)} flagged incidents remain open, including {len(critical)} critical.'
        if focus:
            brief += ' Review ' + focus[0]['trace']['agent_id'] + ' first.'
    recent = []
    for row in ordered[:12]:
        investigation = row['investigation']
        recent.append({
            'trace_id': row['trace']['trace_id'], 'agent': row['trace']['agent_id'],
            'workflow': row['trace']['workflow_id'], 'timestamp': timestamp(row),
            'summary': investigation['incident_summary'], 'severity': investigation['severity'],
            'category': (row.get('review') or {}).get('label') or next(
                (f['category'] for f in row['findings']), (row.get('classification') or {}).get('category', 'behavioral deviation')),
            'provider': investigation['provider'], 'reviewed': bool(row.get('review')),
        })
    return {
        **counts(rows), 'active': len(active), 'critical': len(critical), 'reliability_score': score,
        'agent_count': len(by_agent), 'agents': [{'agent': name, **counts(group)} for name, group in by_agent.items()],
        'risks': ranked[:5], 'categories': dict(categories), 'recent': recent, 'brief': brief,
        'dependencies': dependency_health,
        'focus_trace_id': focus[0]['trace']['trace_id'] if focus else None,
        'recommendation': next(iter(focus[0]['investigation']['recommended_actions']), None) if focus else None,
        'daily': [{'date': day, **counts(group), 'anomalies': sum(row['anomaly']['flagged'] for row in group)}
                  for day, group in sorted(by_day.items())],
        'learning': {'reviewed': len(reviews), 'models': len(models), 'production': production['id'] if production else None,
                     'production_macro_f1': production['metrics']['macro_f1'] if production else None,
                     'worked': sum(review['outcome'] == 'worked' for review in reviews),
                     'failed': sum(review['outcome'] == 'failed' for review in reviews)},
    }
