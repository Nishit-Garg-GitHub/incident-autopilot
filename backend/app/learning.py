import numpy as np, hashlib, json, joblib, os
from pathlib import Path
from collections import Counter
from tempfile import NamedTemporaryFile
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from sklearn.ensemble import IsolationForest, RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import RobustScaler
from sklearn.metrics import classification_report, confusion_matrix, f1_score, roc_auc_score, average_precision_score, brier_score_loss
from .domain import FEATURES, CRITICAL, now, uid
from .services.anomaly import HybridDetector
from .services.behavior import timestamp

FEATURE_VERSION = 'v2'

def vec(f):
    return [f[k] for k in FEATURES]

@lru_cache(maxsize=48)
def fit_detector(baseline):
    return HybridDetector(trees=80).fit(np.asarray(baseline))

def save_artifact(model, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        joblib.dump(model, temporary)
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        temporary.replace(path)
        return digest
    finally:
        temporary.unlink(missing_ok=True)

def anomaly(f, history, t):
    def event_time(value):
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    target = min(event_time(e['timestamp']) for e in t['events'])
    cutoff = target - timedelta(days=max(1, int(os.getenv('IA_BASELINE_DAYS', '60'))))
    normal = [r for r in history if r['trace']['environment'] == t['environment']
              and r['trace']['synthetic'] == t['synthetic'] and r.get('verified_label') == 'normal'
              and all(key in r['features'] for key in FEATURES)
              and cutoff <= event_time(timestamp(r)) <= target]
    normal.sort(key=lambda row: event_time(timestamp(row)))
    tools = {event['tool_name'] for event in t['events']}
    cohorts = [
        ('agent+workflow', [r for r in normal if r['trace']['agent_id'] == t['agent_id'] and r['trace']['workflow_id'] == t['workflow_id']]),
        ('agent', [r for r in normal if r['trace']['agent_id'] == t['agent_id']]),
        ('tool-profile', [r for r in normal if {e['tool_name'] for e in r['trace']['events']} == tools]),
        ('workflow', [r for r in normal if r['trace']['workflow_id'] == t['workflow_id']]),
        ('environment', normal),
    ]
    for scope, rows in cohorts:
        if len(rows) >= 12:
            break
    else:
        return {'score': None, 'flagged': False, 'baseline_count': len(normal), 'limitation': 'At least 12 reviewed normal traces required'}
    # Refit when another 12 normal examples are available, retaining at most 240.
    end = len(rows) - len(rows) % 12
    baseline = tuple(tuple(vec(r['features'])) for r in rows[max(0, end - 240):end])
    detector = fit_detector(baseline)
    explanation=detector.explain(vec(f))
    sequence=tuple(e['tool_name'] for e in t['events'])
    known_sequences=[tuple(e['tool_name'] for e in r['trace']['events']) for r in rows[-250:]]
    return {**explanation,'flagged':explanation['score']>float(os.getenv('IA_ANOMALY_THRESHOLD','0')),
            'scope':scope,'baseline_count':len(baseline),'version':detector.version,
            'sequence_seen_count':known_sequences.count(sequence),
            'limitation':'Uncalibrated hybrid score. Novelty is descriptive; it does not prove an incident.'}

def metrics(y, p, labels):
    r = classification_report(y, p, labels=labels, output_dict=True, zero_division=0)
    crit = [i for i, v in enumerate(y) if v in CRITICAL]
    normals = [i for i, v in enumerate(y) if v == 'normal']
    abnormal = [i for i, v in enumerate(y) if v != 'normal']
    return {'macro_f1': float(f1_score(y, p, labels=labels, average='macro', zero_division=0)), 'report': r, 'labels': labels, 'confusion_matrix': confusion_matrix(y, p, labels=labels).tolist(), 'critical_recall': sum((y[i] == p[i] for i in crit)) / len(crit) if crit else None, 'false_positive_rate': sum((p[i] != 'normal' for i in normals)) / len(normals) if normals else None, 'false_negative_rate': sum((p[i] == 'normal' for i in abnormal)) / len(abnormal) if abnormal else None, 'n': len(y)}

def train(rows, registry, artifact_dir, synthetic):
    rows = [r for r in rows if r['trace']['synthetic'] == synthetic and r.get('verified_label')]
    if any(r.get('feature_version', FEATURE_VERSION) != FEATURE_VERSION
           or set(FEATURES) - r['features'].keys() for r in rows):
        raise ValueError('Reviewed data contains incompatible feature sets')
    groups = {}
    for r in rows:
        groups.setdefault(r['trace']['incident_group'] or r['trace']['trace_id'], []).append(r)
    ordered = sorted(groups, key=lambda g: min(timestamp(r) for r in groups[g]))
    first = next((m for m in registry if m['synthetic'] == synthetic), None)
    fixed = first['holdout_groups'] if first else None
    if len(ordered) < 12:
        raise ValueError('Need at least 12 distinct reviewed incident groups')
    holdout = fixed or ordered[-max(4, len(ordered) // 3):]
    train_rows = [r for g in ordered if g not in holdout for r in groups[g]]
    test_rows = [r for g in holdout for r in groups.get(g, [])]
    holdout_manifest = sorted(((r['trace']['trace_id'], r['review_id']) for r in test_rows))
    if first and holdout_manifest != [tuple(x) for x in first['holdout_manifest']]:
        raise ValueError('Holdout changed; benchmark must be explicitly re-versioned before training')
    y = [r['verified_label'] for r in train_rows]
    yt = [r['verified_label'] for r in test_rows]
    labels = sorted(set(y) | set(yt))
    if len(set(y)) < 2 or any((y.count(k) < 2 or yt.count(k) < 1 for k in labels)):
        raise ValueError('Each class needs at least two training and one holdout examples; collect balanced groups')
    X = [vec(r['features']) for r in train_rows]
    Xt = [vec(r['features']) for r in test_rows]
    candidates = {
        'logistic': make_pipeline(RobustScaler(), LogisticRegression(max_iter=1000, random_state=42, class_weight='balanced')),
        'random_forest': RandomForestClassifier(n_estimators=120, random_state=42, class_weight='balanced'),
        'gradient_boosting': HistGradientBoostingClassifier(random_state=42, max_iter=80, min_samples_leaf=2, class_weight='balanced'),
    }
    scores = {}
    for k, m in candidates.items():
        m.fit(X, y)
        predictions = m.predict(Xt)
        scores[k] = metrics(yt, predictions, labels)
        binary = np.array([v != 'normal' for v in yt], dtype=int)
        probs = m.predict_proba(Xt)
        if 'normal' in m.classes_ and len(set(binary)) == 2:
            positive = 1 - probs[:, list(m.classes_).index('normal')]
            scores[k].update(roc_auc=float(roc_auc_score(binary, positive)), pr_auc=float(average_precision_score(binary, positive)), brier=float(brier_score_loss(binary, positive)))
        scores[k]['by_agent'] = {}
        for agent in sorted({r['trace']['agent_id'] for r in test_rows}):
            ix = [i for i, r in enumerate(test_rows) if r['trace']['agent_id'] == agent]
            scores[k]['by_agent'][agent] = metrics([yt[i] for i in ix], [predictions[i] for i in ix], labels)
        scores[k]['by_environment'] = {}
        for env in sorted({r['trace']['environment'] for r in test_rows}):
            ix = [i for i, r in enumerate(test_rows) if r['trace']['environment'] == env]
            scores[k]['by_environment'][env] = metrics([yt[i] for i in ix], [predictions[i] for i in ix], labels)
    chosen = 'random_forest'
    current = next((m for m in registry if m['status'] == 'production' and m['synthetic'] == synthetic), None)
    baseline=None
    if current:
        current_path=Path(artifact_dir)/f"{current['id']}.joblib"
        if current.get('artifact_sha256') and hashlib.sha256(current_path.read_bytes()).hexdigest()!=current['artifact_sha256']:
            raise ValueError('Current model artifact integrity mismatch')
        baseline_predictions=joblib.load(current_path).predict(Xt)
        baseline=metrics(yt,baseline_predictions,labels)
        for dimension,key in [('by_agent','agent_id'),('by_environment','environment')]:
            baseline[dimension]={}
            for value in sorted({r['trace'][key] for r in test_rows}):
                ix=[i for i,r in enumerate(test_rows) if r['trace'][key]==value]
                baseline[dimension][value]=metrics([yt[i] for i in ix],[baseline_predictions[i] for i in ix],labels)
    score = scores[chosen]
    gates = {'holdout_has_critical': score['critical_recall'] is not None, 'critical_recall_perfect': score['critical_recall'] == 1, 'no_f1_regression': baseline is None or score['macro_f1'] >= baseline['macro_f1'], 'no_critical_regression': baseline is None or (score['critical_recall'] is not None and baseline['critical_recall'] is not None and (score['critical_recall'] >= baseline['critical_recall'])), 'no_false_positive_regression': baseline is None or (score['false_positive_rate'] is not None and baseline['false_positive_rate'] is not None and (score['false_positive_rate'] <= baseline['false_positive_rate']))}
    gates['critical_category_coverage']=synthetic or CRITICAL<=set(yt)
    gates['operational_holdout_support'] = synthetic or (
        len(test_rows) >= 50 and all(
            len({r['trace']['incident_group'] or r['trace']['trace_id'] for r in test_rows
                 if r['verified_label'] == label}) >= 5 for label in CRITICAL
        )
    )
    if baseline:
        gates['no_false_negative_regression']=score['false_negative_rate'] is not None and baseline['false_negative_rate'] is not None and score['false_negative_rate']<=baseline['false_negative_rate']
        gates['no_critical_class_regression']=all(score['report'][label]['recall']>=baseline['report'][label]['recall'] for label in CRITICAL if label in labels)
        gates['no_critical_cohort_regression']=all(
            score[dimension][value]['critical_recall'] is not None and score[dimension][value]['critical_recall']>=old['critical_recall']
            for dimension in ('by_agent','by_environment') for value,old in baseline[dimension].items() if old['critical_recall'] is not None)
    id = uid()
    artifact = Path(artifact_dir) / f'{id}.joblib'
    normal_train = [vec(r['features']) for r in train_rows if r['verified_label'] == 'normal']
    anomaly_evaluation = None
    if len(normal_train) >= 4:
        baseline_detector=make_pipeline(RobustScaler(),IsolationForest(n_estimators=120,random_state=42,contamination=.1)).fit(normal_train)
        detector=HybridDetector(trees=120).fit(normal_train)
        true=np.array([label!='normal' for label in yt],dtype=int)
        def evaluate(model):
            positive=(model.predict(Xt)==-1).astype(int)
            continuous=-model.decision_function(Xt)
            matrix=confusion_matrix(true,positive,labels=[0,1]);tn,fp,fn,tp=matrix.ravel()
            result={'confusion_matrix':matrix.tolist(),'binary_f1':float(f1_score(true,positive,zero_division=0)),
                    'false_positive_rate':float(fp/(fp+tn)) if fp+tn else None,
                    'false_negative_rate':float(fn/(fn+tp)) if fn+tp else None}
            if len(set(true))==2:
                result.update(roc_auc=float(roc_auc_score(true,continuous)),pr_auc=float(average_precision_score(true,continuous)))
            return result
        anomaly_evaluation={'normal_training_count':len(normal_train),'holdout_count':len(true),
                            'isolation_forest_baseline':evaluate(baseline_detector),'hybrid_candidate':evaluate(detector),
                            'limitations':'Normal-only fitting; small holdout, not operational validation. Online local cohorts are separately monitored.'}
        save_artifact(detector, Path(artifact_dir) / f'{id}.anomaly.joblib')
    artifact_digest = save_artifact(candidates[chosen], artifact)
    return {'id': id, 'created': now(), 'algorithm': chosen, 'status': 'candidate', 'synthetic': synthetic,
            'metrics': score, 'comparisons': scores, 'production_comparison': baseline,
            'gates': gates, 'eligible': all(gates.values()),
            'dataset_version': hashlib.sha256(json.dumps(sorted(
                (r['trace']['trace_id'], r['review_id'], r['verified_label']) for r in rows)).encode()).hexdigest()[:16],
            'holdout_groups': holdout, 'holdout_manifest': holdout_manifest,
            'review_manifest': {r['trace']['trace_id']: r['review_id'] for r in rows},
            'training_count': len(y), 'reviewed_count': len(rows),
            'class_distribution': {'training': dict(Counter(y)), 'holdout': dict(Counter(yt))},
            'feature_version': FEATURE_VERSION, 'feature_names': FEATURES,
            'production_reference_id': current['id'] if current else None, 'artifact_sha256': artifact_digest,
            'anomaly_evaluation': anomaly_evaluation,
            'limitations': 'Fixed holdout; comparisons require independent operational validation. Probabilities are uncalibrated.'}

def predict(f, registry, artifact_dir, synthetic):
    m = next((m for m in registry if m['status'] == 'production' and m['synthetic'] == synthetic), None)
    if not m:
        return None
    if m.get('feature_version') != FEATURE_VERSION or m.get('feature_names') != FEATURES:
        raise ValueError('Production model has an incompatible feature version')
    artifact = Path(artifact_dir) / f"{m['id']}.joblib"
    if m.get('artifact_sha256') and hashlib.sha256(artifact.read_bytes()).hexdigest() != m['artifact_sha256']:
        raise RuntimeError('Model artifact integrity mismatch')
    model = joblib.load(artifact)
    x = [vec(f)]
    p = model.predict_proba(x)[0]
    i = int(np.argmax(p))
    return {'category': str(model.classes_[i]), 'confidence': float(p[i]), 'model_version': m['id'], 'feature_importance': sorted([{'feature': k, 'importance': float(v)} for k, v in zip(FEATURES, model.feature_importances_)], key=lambda a: -a['importance'])[:5] if hasattr(model, 'feature_importances_') else [], 'limitation': 'Uncalibrated model probability'}
