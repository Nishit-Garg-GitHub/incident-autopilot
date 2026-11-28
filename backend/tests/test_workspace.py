import json

from fastapi.testclient import TestClient

from app.main import create_app


def test_demo_workspace_lifecycle(tmp_path, monkeypatch):
    for name in ('API_ACCESS_TOKEN', 'IA_TENANT_KEYS_JSON', 'GROQ_API_KEY', 'IA_EMBEDDING_ENDPOINT'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('ENVIRONMENT', 'development')
    monkeypatch.setenv('IA_DEMO_MODE', '1')
    db_path = tmp_path / 'workspace.sqlite'
    artifacts = tmp_path / 'models'
    demo = {'X-IA-Workspace': 'demo'}
    demo_query = '?synthetic=true'

    with TestClient(create_app(db_path, artifacts)) as client:
        assert client.get('/api/ready').json()['status'] == 'ready'
        metrics = client.get('/api/analytics' + demo_query, headers=demo).json()
        assert metrics['traces'] == 360 and metrics['agent_count'] == 12
        assert len(metrics['daily']) >= 30
        assert metrics['critical'] > 0 and metrics['active'] >= metrics['critical']
        assert 0 < metrics['learning']['reviewed'] < metrics['traces']
        assert metrics['learning']['worked'] and metrics['learning']['failed']
        assert sum(day['traces'] for day in metrics['daily']) == metrics['traces']
        assert client.get('/api/analytics' + demo_query).json()['traces'] == 0

        trace = {'agent_id': 'operational', 'trace_id': 'operational-trace', 'events': [{'tool_name': 'lookup'}]}
        assert client.post('/api/traces', json=trace).status_code == 200
        assert client.get('/api/traces/operational-trace', headers=demo).status_code == 404
        assert client.post('/api/traces', headers=demo, json=trace).status_code == 422

        focus = metrics['focus_trace_id']
        path = '/api/traces/' + focus
        graph = client.get(path + '/causal', headers=demo).json()
        assert graph['edges'] and graph['candidates']
        investigation = client.post(path + '/investigate', headers=demo).json()
        assert investigation['provider'] == 'local' and investigation['related_incidents']
        brief = client.post('/api/analytics/brief' + demo_query, headers=demo).json()
        assert brief['summary'] == metrics['brief']

        result = client.post('/api/copilot', headers=demo, json={
            'question': 'What happens if we cap retries at two?', 'synthetic': True,
            'trace_ids': ['operational-trace'], 'stream': True,
        })
        events = [json.loads(line) for line in result.text.splitlines()]
        assert [event['event'] for event in events] == ['evidence', 'answer']
        answer = events[-1]['result']
        assert 'Offline replay' in answer['answer']
        assert answer['tool_results']['replay']['retry_limit'] == 2
        assert 'operational-trace' not in answer['trace_ids']

        response = client.post('/api/learning/train' + demo_query, headers=demo)
        assert response.status_code == 200, response.text
        candidate = response.json()
        assert set(candidate['comparisons']) == {'logistic', 'random_forest', 'gradient_boosting'}
        assert candidate['metrics']['n'] > 0

    with TestClient(create_app(db_path, artifacts)) as client:
        assert client.get('/api/analytics' + demo_query, headers=demo).json()['focus_trace_id'] == focus
        assert client.get('/api/analytics' + demo_query, headers=demo).json()['traces'] == 360
        response = client.post('/api/demo/workspace/regenerate', headers=demo)
        assert response.status_code == 200, response.text
        assert response.json()['created'] == 360
        assert client.get('/api/traces/operational-trace').status_code == 200
        assert client.get('/api/learning' + demo_query, headers=demo).json()['models'] == []
