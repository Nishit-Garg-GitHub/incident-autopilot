"""Rank plausible failure origins using trace structure and event time, not causal certainty."""
from collections import defaultdict, deque
from datetime import datetime


def investigate_graph(trace, findings):
    events={e['span_id']:e for e in trace['events']}
    children=defaultdict(list)
    flagged=defaultdict(list)
    for finding in findings:
        flagged[finding['span_id']].append(finding)
    for e in events.values():
        if e['parent_span_id']:
            children[e['parent_span_id']].append(e['span_id'])
    failures={sid for sid,e in events.items() if e['status'] in ('error','timeout') or sid in flagged}
    def descendants(root):
        pending=deque([(root,0)]); visited={root}; result=[]
        while pending:
            node,depth=pending.popleft()
            for child in children[node]:
                if child not in visited:
                    visited.add(child);result.append((child,depth+1));pending.append((child,depth+1))
        return result
    ordered=sorted(failures,key=lambda sid:events[sid]['timestamp'])
    candidates=[]
    for sid in ordered:
        e=events[sid]; down=descendants(sid); failed_down=[x for x,d in down if x in failures]
        parents=[]; parent=e['parent_span_id']
        while parent:
            parents.append(parent);parent=events[parent]['parent_span_id']
        upstream=[x for x in parents if x in failures]
        candidates.append({'span_id':sid,'component':e['service'] or e['tool_name'],'agent':e['agent_id'] or trace['agent_id'],
            'observed_at':e['timestamp'],'downstream_spans':[x for x,d in down],'downstream_failures':failed_down,
            'upstream_failures':upstream,'evidence':[{'span_id':sid,'status':e['status'],'findings':flagged[sid]}],
            'rank_score':(2 if not upstream else 0)+len(failed_down)/max(1,len(failures)),
            'hypothesis':'Possible independent origin' if not upstream else 'May be downstream of an observed failure'})
    candidates.sort(key=lambda c:(-c['rank_score'],c['observed_at']))
    return {'first_observed_failure':ordered[0] if ordered else None,'candidates':candidates,
            'nodes':[{'id':sid,'label':e['tool_name'],'agent':e['agent_id'] or trace['agent_id'],'status':e['status'],'service':e['service']} for sid,e in events.items()],
            'edges':[{'source':e['parent_span_id'],'target':sid,'relation':'recorded_parent','timestamp_order_consistent':events[e['parent_span_id']]['timestamp']<=e['timestamp']} for sid,e in events.items() if e['parent_span_id']],
            'alternative_hypotheses':['Shared dependency or external condition may have caused multiple failures','Missing spans or clock skew may change the apparent origin'] if failures else [],
            'limitation':'Rank scores are heuristic, not calibrated causal probabilities. Parent edges are observed execution structure.'}
