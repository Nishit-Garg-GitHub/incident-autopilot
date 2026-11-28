"""Measure deployed-model predictions against later verified human reviews."""
from collections import defaultdict
from ..learning import metrics
from ..domain import CATEGORIES
from .behavior import drift


def evaluate_observed(rows):
    predictions=defaultdict(list)
    for record in rows:
        if record.get('review') and record.get('classification'):
            predictions[record['classification']['model_version']].append(record)
    results=[]
    for version,records in predictions.items():
        true=[r['review']['label'] for r in records]
        predicted=[r['classification']['category'] for r in records]
        labels=sorted(set(true)|set(predicted))
        measured=metrics(true,predicted,labels)
        cohorts={}
        for key in ('agent_id','environment'):
            cohorts[key]={}
            for value in sorted({r['trace'][key] for r in records}):
                group=[r for r in records if r['trace'][key]==value]
                cohorts[key][value]=metrics([r['review']['label'] for r in group],[r['classification']['category'] for r in group],labels)
        results.append({'model_version':version,'observations':len(records),'metrics':measured,'cohorts':cohorts})
    return {'versions':results,'review_coverage':sum(bool(r.get('review')) for r in rows)/len(rows) if rows else None,
            'feature_drift':drift(rows),'limitation':'Only original recorded predictions with later verified labels count. Reviewer sampling may introduce selection bias.'}


def lifecycle(rows,models,jobs):
    production=next((m for m in models if m['status']=='production'),None)
    previous=next((m for m in models if production and m['id']==production.get('previous_id')),None)
    metrics_history=[]
    for m in models:
        scores=m['metrics'];macro=scores['report']['macro avg']
        metrics_history.append({'version':m['id'],'created':m['created'],'status':m['status'],'precision':macro['precision'],
                                'recall':macro['recall'],'macro_f1':scores['macro_f1'],'false_positive_rate':scores['false_positive_rate'],
                                'critical_recall':scores['critical_recall'],'dataset_version':m['dataset_version']})
    improvement=None
    if production and previous:
        a=production['metrics'];b=previous['metrics']
        improvement={'precision_change':a['report']['macro avg']['precision']-b['report']['macro avg']['precision'],
                     'recall_change':a['report']['macro avg']['recall']-b['report']['macro avg']['recall'],
                     'false_positive_reduction':b['false_positive_rate']-a['false_positive_rate'] if None not in (a['false_positive_rate'],b['false_positive_rate']) else None}
    return {'production_version':production['id'] if production else None,'previous_version':previous['id'] if previous else None,
            'last_successful_training':models[-1]['created'] if models else None,'model_history':metrics_history,'improvement':improvement,
            'jobs':[j for j in jobs if j['kind']=='training'],'observed_monitoring':evaluate_observed(rows)}
