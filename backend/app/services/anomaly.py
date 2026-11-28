"""Normal-only adaptive detector with an IsolationForest and interpretable novelty guard.

IsolationForest can miss features that were constant in training. The complementary
robust guard scores departures from feature-specific engineering floors. All scores
are uncalibrated; the thresholds are configuration, not learned probabilities.
"""
import os
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler
from ..domain import FEATURES

# Floors prevent near-constant fields and tiny rounding errors from exploding.
FLOORS = {
    'avg_latency':10., 'max_latency':10., 'calls':1., 'errors':.25,
    'retries':1., 'approval_violations':.25, 'sensitive':.25, 'writes':.25,
    'tokens':20., 'diversity':1., 'handoffs':.25, 'failed_handoffs':.25,
    'repeated':1., 'payload_bytes':100., 'cost':.01, 'unauthorized':.25,
    'injection':.25, 'leak':.25, 'retrieval_failed':.25, 'blocked':.25,
    'workflow_failed':.25, 'max_repeat_run':1., 'sequence_transitions':1.,
    'cost_known_fraction':.1,
}


class HybridDetector:
    """Trusted internal artifact; use normal-only examples and a fixed scoring rule."""
    def __init__(self, random_state=42, trees=100):
        self.random_state=random_state;self.trees=trees
        self.version='hybrid-iforest-v3'
        self.forest_threshold=float(os.getenv('IA_FOREST_SCORE_SCALE','0.15'))
        self.deviation_threshold=float(os.getenv('IA_ROBUST_DEVIATION_THRESHOLD','3'))
        if self.forest_threshold<=0 or self.deviation_threshold<=0:
            raise ValueError('Anomaly score scales must be positive')

    def fit(self, values):
        X=np.asarray(values,dtype=float)
        self.center=np.median(X,axis=0)
        iqr=np.percentile(X,75,axis=0)-np.percentile(X,25,axis=0)
        self.scale=np.maximum(iqr,np.array([FLOORS.get(k,1.) for k in FEATURES]))
        self.scaler=RobustScaler().fit(X)
        self.forest=IsolationForest(n_estimators=self.trees,random_state=self.random_state,contamination=.1)
        self.forest.fit(self.scaler.transform(X))
        self.normal_count=len(X)
        return self

    def components(self, values):
        X=np.asarray(values,dtype=float)
        forest=-self.forest.decision_function(self.scaler.transform(X))
        deviations=np.abs(X-self.center)/self.scale
        robust=np.max(deviations,axis=1)
        score=np.maximum(forest/self.forest_threshold,robust/self.deviation_threshold)-1
        return score,forest,deviations

    def decision_function(self, values):
        return -self.components(values)[0]

    def predict(self, values):
        return np.where(self.decision_function(values)<0,-1,1)

    def explain(self, value):
        score,forest,deviations=self.components([value]);delta=deviations[0]
        return {'score':float(score[0]),'isolation_forest_score':float(forest[0]),
                'robust_novelty_score':float(np.max(delta)),
                'deviations':[{'feature':FEATURES[i],'observed':float(value[i]),
                               'median':float(self.center[i]),'robust_deviation':float(delta[i])}
                              for i in np.argsort(delta)[-5:][::-1]],
                'thresholds':{'forest_scale':self.forest_threshold,'robust_deviation':self.deviation_threshold}}
