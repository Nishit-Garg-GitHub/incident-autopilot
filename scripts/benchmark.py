"""Run the full synthetic benchmark without touching existing databases or using live API keys."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
os.environ.update(ENVIRONMENT='development',GROQ_API_KEY='',API_ACCESS_TOKEN='',IA_TENANT_KEYS_JSON='',IA_AUTO_TRAIN='0',IA_EMBEDDING_ENDPOINT='',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with tempfile.TemporaryDirectory() as directory:
    os.environ.update(IA_DATABASE_PATH=directory+'/db.sqlite',IA_ARTIFACT_PATH=directory+'/models')
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(directory+'/benchmark.sqlite',directory+'/artifacts')) as client:
        seed=client.post('/api/demo/full');seed.raise_for_status()
        train=client.post('/api/learning/train?synthetic=true');train.raise_for_status();model=train.json()
        safety=client.post('/api/safety/run',json={});safety.raise_for_status()
        result={'synthetic_only':True,'dataset_count':seed.json()['created'],'training_count':model['training_count'],
                'holdout_count':model['metrics']['n'],'class_count':len(model['metrics']['labels']),
                'classifier':model['metrics'],'model_comparisons':model['comparisons'],'anomaly_evaluation':model['anomaly_evaluation'],
                'gates':model['gates'],'candidate_eligible':model['eligible'],'safety_suite_passed':safety.json()['passed'],
                'safety_suite_total':safety.json()['total'],'warning':'Generated labeled traces; results are engineering checks, not real-world performance.'}
        output=ROOT/'docs'/'SYNTHETIC_BENCHMARK.json'
        output.write_text(json.dumps(result,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k not in ('classifier','model_comparisons')},indent=2))
