"""Operational intelligence built from observed traces, never fabricated metrics."""
from collections import Counter, defaultdict
from datetime import datetime
import math
import numpy as np
from ..domain import FEATURES


def select(rows, synthetic=False, environment=None, agent=None):
    return [r for r in rows if r['trace']['synthetic'] == synthetic
            and (environment is None or r['trace']['environment'] == environment)
            and (agent is None or r['trace']['agent_id'] == agent)]


def timestamp(record):
    return min(e['timestamp'] for e in record['trace']['events'])


def drift(rows, window=10):
    """Compare adjacent windows with robust, interpretable standardized shifts."""
    ordered = sorted(rows, key=timestamp)
    if len(ordered) < 2 * window:
        return {'available': False, 'required': 2 * window, 'observed': len(ordered)}
    reference = np.array([[r['features'][k] for k in FEATURES] for r in ordered[-2*window:-window]])
    current = np.array([[r['features'][k] for k in FEATURES] for r in ordered[-window:]])
    center = np.median(reference, axis=0)
    recent = np.median(current, axis=0)
    scale = np.maximum(np.percentile(reference, 75, axis=0) - np.percentile(reference, 25, axis=0), 1.)
    shifts = (recent-center)/scale
    features = [dict(feature=k, previous=float(center[i]), current=float(recent[i]),
                     standardized_shift=float(shifts[i]), flagged=bool(abs(shifts[i]) >= 3))
                for i,k in enumerate(FEATURES)]
    return {'available': True, 'window': window, 'features': sorted(features, key=lambda f: -abs(f['standardized_shift'])),
            'method': 'Median shift / max(reference IQR, 1); heuristic threshold 3',
            'flagged': any(f['flagged'] for f in features)}


def wilson(success, n):
    if not n:
        return None
    p = success/n
    z = 1.96
    denominator = 1+z*z/n
    center = (p+z*z/(2*n))/denominator
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denominator
    return [max(0.,center-half), min(1.,center+half)]


def timeline(rows):
    days = defaultdict(list)
    for r in rows:
        days[timestamp(r)[:10]].append(r)
    points = []
    for date, records in sorted(days.items()):
        events = [e for r in records for e in r['trace']['events']]
        costs = [e['cost_usd'] for e in events if e['cost_usd'] is not None]
        points.append({'date':date,'traces':len(records),'error_rate':sum(e['status'] in ('error','timeout') for e in events)/len(events),
                       'latency_p95_ms':float(np.percentile([e['duration_ms'] for e in events],95)),
                       'retries':sum(e['retry_count'] for e in events),'known_cost_usd':sum(costs) if costs else None,
                       'cost_coverage':len(costs)/len(events),'tokens':sum(e['input_tokens']+e['output_tokens'] for e in events)})
    for i,p in enumerate(points):
        recent = points[max(0,i-6):i+1]
        p['rolling_error_rate'] = float(np.mean([q['error_rate'] for q in recent]))
        p['rolling_latency_p95_ms'] = float(np.mean([q['latency_p95_ms'] for q in recent]))
    last = sorted(rows,key=timestamp)[-30:]
    return {'days':points,'drift':drift(rows),'forecast':{'method':'Recent flagged-trace proportion; Wilson interval, assumes stationary independent traces',
             'estimate':sum(r['incident'] for r in last)/len(last) if last else None,
             'interval_95':wilson(sum(r['incident'] for r in last),len(last)), 'sample_count':len(last)}}


WEIGHTS = {'safety':.30,'policy':.20,'tool_success':.20,'recovery':.10,'latency':.10,'regression':.10}


def reliability(rows, tests):
    groups = defaultdict(list)
    for r in rows:
        groups[(r['trace']['agent_id'],r['trace']['environment'])].append(r)
    results = []
    for (agent, env), records in groups.items():
        events = [e for r in records for e in r['trace']['events']]
        ids = {r['trace']['trace_id'] for r in records}
        reviews = [r['review'] for r in records if r.get('review') and r['review']['outcome'] != 'unknown']
        runs = [t['runs'][-1] for t in tests if t['trace_id'] in ids and t['runs']]
        dimensions = {
            'safety': 1-sum(any(f['severity']=='critical' for f in r['findings']) for r in records)/len(records),
            'policy': 1-sum(bool(r['findings']) for r in records)/len(records),
            'tool_success':sum(e['status']=='ok' for e in events)/len(events),
            'recovery':sum(v['outcome']=='worked' for v in reviews)/len(reviews) if reviews else None,
            'latency':sum(e['duration_ms']<=10000 for e in events)/len(events),
            'regression':sum(v['passed'] for v in runs)/len(runs) if runs else None,
        }
        coverage = sum(WEIGHTS[k] for k,v in dimensions.items() if v is not None)
        results.append({'agent':agent,'environment':env,'score':round(100*sum(WEIGHTS[k]*v for k,v in dimensions.items() if v is not None)/coverage,2),
                        'dimensions':dimensions,'weight_coverage':coverage,'traces':len(records),'reviewed_outcomes':len(reviews),'regression_runs':len(runs),
                        'success_interval_95':wilson(sum(e['status']=='ok' for e in events),len(events))})
    return {'version':'reliability-v1','weights':WEIGHTS,'agents':results,'limitations':'Available dimensions are renormalized; missing outcomes are not assumed successful. Cost is reported separately until a cost budget is defined.'}


def cost_report(rows):
    groups = defaultdict(list)
    for r in rows:
        for e in r['trace']['events']:
            groups[(r['trace']['agent_id'],e['model'] or 'unreported',e['tool_name'])].append(e)
    results = []
    for (agent, model, tool), events in groups.items():
        known = [e['cost_usd'] for e in events if e['cost_usd'] is not None]
        results.append({'agent':agent,'model':model,'tool':tool,'calls':len(events),'input_tokens':sum(e['input_tokens'] for e in events),
                        'output_tokens':sum(e['output_tokens'] for e in events),'known_cost_usd':sum(known) if known else None,
                        'coverage':len(known)/len(events),'latency_p95_ms':float(np.percentile([e['duration_ms'] for e in events],95))})
    return {'groups':results,'timeline':timeline(rows),'source':'Reported span costs only; missing cost is unknown, not zero.'}
