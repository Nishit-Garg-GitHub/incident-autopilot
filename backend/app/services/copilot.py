"""Read-only evidence tools selected by the question and scoped by the API."""
import re

from ..intelligence import similar
from .behavior import reliability, timestamp
from .dependencies import blast_radius, build_graph
from .simulation import TwinConfig, replay


def collect_evidence(question, rows, tests, models, follow_up=None, trace_ids=()):
    query = question.strip().lower()
    by_id = {row['trace']['trace_id']: row for row in rows}
    incidents = [row for row in rows if row['incident']]
    reviewed_fixes = [row for row in incidents if (row.get('review') or {}).get('outcome') == 'worked']
    priority = sorted(incidents, key=lambda row: (
        any(finding['severity'] == 'critical' for finding in row['findings']), timestamp(row)), reverse=True)
    active = [row for row in priority if (row.get('review') or {}).get('outcome') != 'worked'
              and (row.get('review') or {}).get('label') != 'normal']
    explicit = [row for trace_id, row in by_id.items() if trace_id.lower() in query]
    previous = [by_id[trace_id] for trace_id in trace_ids if trace_id in by_id]
    contextual = bool(re.search(r'\b(that|those|this|same|it|they|again)\b', query))
    related = similar(question + (' ' + follow_up if contextual and follow_up else ''), incidents or rows, 8)
    selected = explicit + (previous if contextual else []) + [by_id[item['trace_id']] for item in related]
    summary = {}

    if re.search(r'prioriti|critical|urgent', query):
        selected = explicit + active + selected
        summary['priorities'] = [
            {'trace_id': row['trace']['trace_id'], 'agent': row['trace']['agent_id'],
             'critical': any(finding['severity'] == 'critical' for finding in row['findings'])}
            for row in active[:5]
        ]
    if re.search(r'remediat|worked|successful fix', query):
        ranked_fixes = [row for row in selected if row in reviewed_fixes]
        fixes = (ranked_fixes or list(reversed(reviewed_fixes)))[:5]
        selected = explicit + fixes + selected
        summary['verified_remediations'] = [
            {'trace_id': row['trace']['trace_id'], 'action': row['review']['remediation'][:500]}
            for row in fixes
        ]
    metric_rows = rows
    names = {row['trace']['agent_id'] for row in rows}
    stem_counts = {stem: sum(name.lower().split('-')[0] == stem for name in names)
                   for stem in {name.lower().split('-')[0] for name in names}}
    named_agents = set()
    for name in names:
        slug = name.lower()
        stem = slug.split('-')[0]
        if (slug in query or slug.replace('-', ' ') in query
                or len(stem) >= 4 and stem_counts[stem] == 1 and re.search(r'\b' + re.escape(stem) + r'\b', query)):
            named_agents.add(name)
    if named_agents:
        metric_rows = [row for row in rows if row['trace']['agent_id'] in named_agents]
        selected = explicit + [row for row in selected if row['trace']['agent_id'] in named_agents] + list(reversed(metric_rows))
    if re.search(r'reliab|perform|health|vulnerab', query):
        summary['reliability'] = sorted(reliability(metric_rows, tests)['agents'], key=lambda agent: agent['score'])[:8]
        if 'injection' in query:
            exposures = {}
            for row in metric_rows:
                if any(finding['category'] == 'prompt injection' for finding in row['findings']):
                    agent = row['trace']['agent_id']
                    exposures[agent] = exposures.get(agent, 0) + 1
            summary['observed_injection_counts'] = exposures
    if re.search(r'cost|token|spend', query):
        spans = [span for row in metric_rows for span in row['trace']['events']]
        costs = [span['cost_usd'] for span in spans if span['cost_usd'] is not None]
        summary['usage'] = {'reported_cost_usd': round(sum(costs), 6) if costs else None,
                            'cost_records': len(costs), 'spans': len(spans),
                            'tokens': sum(span['input_tokens'] + span['output_tokens'] for span in spans)}
    if re.search(r'model|learn|train|version', query):
        summary['learning'] = {'reviewed': sum(bool(row.get('review')) for row in rows),
                               'models': [{key: model.get(key) for key in ('id', 'status', 'algorithm', 'previous_id')}
                                          | {'macro_f1': model.get('metrics', {}).get('macro_f1'),
                                             'critical_recall': model.get('metrics', {}).get('critical_recall')}
                                          for model in models[-5:]]}
    if re.search(r'affect|blast radius|dependency', query) and selected:
        source = selected[0]
        component = next((span['service'] for span in source['trace']['events']
                          if span['service'] and any(f['span_id'] == span['span_id'] for f in source['findings'])), None)
        if component:
            result = blast_radius(build_graph(rows), 'service:' + component)
            summary['dependency_impact'] = {
                'trace_id': source['trace']['trace_id'], 'component': component,
                'affected_agents': result['affected_agents'], 'workflows': result['workflows'][:20],
                'paths': [[{'source': edge['source'], 'target': edge['target']}
                           for edge in item['path']] for item in (result['direct'] + result['indirect'])[:8]],
            }
    if re.search(r'what if|what happens|simulat|retry (cap|limit)', query):
        retry = re.search(r'\b(\d{1,3}|zero|one|two|three)\b', query)
        if retry:
            value = retry.group()
            limit = {'zero': 0, 'one': 1, 'two': 2, 'three': 3}.get(value, int(value) if value.isdigit() else 2)
        else:
            limit = 2
        target = next((row for row in selected if any(f['category'] == 'retry storm' for f in row['findings'])), None)
        target = (explicit or (previous if contextual else []))[:1] or ([target] if target else [])
        if not target:
            target = [row for row in reversed(incidents) if any(f['category'] == 'retry storm' for f in row['findings'])][:1]
        if target:
            row = target[0]
            config = TwinConfig(retry_limit=min(limit, 100))
            result = replay(row['trace'], config)
            selected = [row] + selected
            summary['replay'] = {'trace_id': row['trace']['trace_id'], 'retry_limit': config.retry_limit,
                                 'findings_before': len(result['original_findings']),
                                 'findings_after': len(result['remaining_findings']),
                                 'blocked_spans': result['simulated_metrics']['blocked_spans']}

    matches = []
    seen = set()
    for row in selected:
        trace = row['trace']
        trace_id = trace['trace_id']
        if trace_id in seen:
            continue
        seen.add(trace_id)
        review = row.get('review') or {}
        matches.append({
            'trace_id': trace_id, 'agent': trace['agent_id'], 'workflow': trace['workflow_id'],
            'observed_at': timestamp(row), 'findings': row['findings'][:8],
            'summary': row['investigation']['incident_summary'][:500],
            'review': {key: review.get(key, '')[:500] for key in ('label', 'root_cause', 'remediation', 'outcome')} if review else None,
        })
        if len(matches) == 8:
            break
    return {'matches': matches, 'tool_results': summary}
