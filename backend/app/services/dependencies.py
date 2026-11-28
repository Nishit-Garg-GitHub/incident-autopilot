"""Evidence-linked ecosystem dependency graph and directional impact analysis."""
from collections import defaultdict, deque


def build_graph(rows, regressions=()):
    nodes = {}
    edges = {}
    def node(kind, value):
        key = f'{kind}:{value}'
        nodes[key] = {'id':key,'kind':kind,'label':str(value)}
        return key
    def edge(source, target, relation, trace, span=None):
        key = (source,target,relation)
        item = edges.setdefault(key, {'source':source,'target':target,'relation':relation,'evidence':[],'observations':0})
        item['observations'] += 1
        ref = {'trace_id':trace,'span_id':span}
        if ref not in item['evidence'] and len(item['evidence'])<30:
            item['evidence'].append(ref)
    for r in rows:
        t = r['trace']; tid=t['trace_id']
        root=node('agent',t['agent_id']); workflow=node('workflow',t['workflow_id']); incident=node('trace',tid)
        edge(workflow,root,'uses',tid)
        edge(root,incident,'observed',tid)
        for e in t['events']:
            actor=node('agent',e['agent_id'] or t['agent_id']); tool=node('tool',e['tool_name']); sid=e['span_id']
            edge(actor,tool,'depends_on',tid,sid)
            if e['service']:
                edge(tool,node('service',e['service']),'depends_on',tid,sid)
            if e['handoff']:
                edge(actor,node('agent',e['handoff']),'depends_on',tid,sid)
            for dependency in e.get('dependencies',[]):
                edge(tool,node('dependency',dependency),'depends_on',tid,sid)
            for f in r['findings']:
                if f['span_id']==sid:
                    failure=node('failure',f['category']); edge(tool,failure,'observed_failure',tid,sid); edge(failure,incident,'documented_in',tid,sid)
        if r.get('review'):
            review=r['review']; cause=node('verified_root_cause',review['root_cause'] or 'unspecified')
            edge(incident,cause,'reviewed_as',tid)
            if review['remediation']:
                fix=node('remediation',review['remediation']); edge(cause,fix,'outcome:'+review['outcome'],tid)
    allowed={r['trace']['trace_id'] for r in rows}
    for test in regressions:
        if test['trace_id'] in allowed:
            edge(node('trace',test['trace_id']),node('regression',test['id']),'tested_by',test['trace_id'])
    return {'nodes':list(nodes.values()),'edges':list(edges.values()),'limitations':'Observed dependencies only. Shared resources must appear in submitted telemetry.'}


def blast_radius(graph, component):
    """Traverse reverse dependency links: a failed dependency can affect its consumers."""
    nodes={n['id']:n for n in graph['nodes']}
    if component not in nodes:
        raise ValueError('Unknown component')
    reverse=defaultdict(list)
    for e in graph['edges']:
        if e['relation'] in ('depends_on','uses'):
            reverse[e['target']].append(e)
    pending=deque([(component,[],0)])
    visited={component}; affected=[]
    while pending:
        current,path,depth=pending.popleft()
        for e in reverse[current]:
            target=e['source']
            if target in visited:
                continue
            visited.add(target)
            chain=path+[e]
            affected.append({'component':nodes[target],'distance':depth+1,'path':chain})
            pending.append((target,chain,depth+1))
    return {'origin':nodes[component],'direct':[x for x in affected if x['distance']==1],
            'indirect':[x for x in affected if x['distance']>1], 'affected_agents':sum(x['component']['kind']=='agent' for x in affected),
            'workflows':[x['component']['label'] for x in affected if x['component']['kind']=='workflow'],
            'limitation':'Potential impact inferred from observed dependency paths, not confirmed outage.'}
