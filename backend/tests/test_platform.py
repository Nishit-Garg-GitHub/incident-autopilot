import time
import json
from types import SimpleNamespace
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.domain import Trace,Span
from app.services.simulation import TwinConfig,replay
from app.intelligence import Investigation


@pytest.fixture
def client(tmp_path,monkeypatch):
    for name in ('API_ACCESS_TOKEN','IA_TENANT_KEYS_JSON','GROQ_API_KEY','IA_AUTO_TRAIN'):
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setenv('ENVIRONMENT','development')
    with TestClient(create_app(tmp_path/'test.db',tmp_path/'models')) as c:
        yield c


def trace(agent='billing-agent',synthetic=False):
    return Trace(agent_id=agent,workflow_id='checkout',environment='staging',synthetic=synthetic,
                 events=[Span(span_id='parent',tool_name='payment',service='payments',dependencies=['ledger-db'],status='timeout',duration_ms=14000),
                         Span(span_id='child',parent_span_id='parent',tool_name='write',agent_id='ledger-agent',service='ledger',requires_approval=True,approval='pending',cost_usd=.1)]).model_dump(mode='json')


def submit(client,body=None):
    r=client.post('/api/traces',json=body or trace());assert r.status_code==200,r.text;return r.json()


def test_cross_trace_blast_radius(client):
    submit(client);submit(client,trace('second-agent'))
    graph=client.get('/api/graph').json()
    assert any(e['target']=='service:payments' for e in graph['edges'])
    radius=client.get('/api/blast-radius',params={'component':'service:payments'}).json()
    assert radius['affected_agents']==2
    assert radius['workflows']==['checkout']
    assert radius['direct'][0]['component']['id']=='tool:payment'
    assert client.get('/api/blast-radius',params={'component':'service:fake'}).status_code==404


def test_twin_and_safety(client):
    record=submit(client);tid=record['trace']['trace_id']
    response=client.post(f'/api/traces/{tid}/twin',json={'timeout_ms':100,'approval_tools':['write']})
    assert response.status_code==200,response.text
    result=response.json();assert result['simulated'];assert result['simulated_metrics']['blocked_spans']==1
    assert result['simulated_metrics']['sum_span_latency_ms']==100
    safe=client.post('/api/safety/run',json={}).json();assert safe['passed']==safe['total']==12
    unsafe=client.post('/api/safety/run',json={'enforce_approval':False,'block_sensitive':False,'enforce_authorization':False}).json()
    assert unsafe['passed']<12;assert len(client.get('/api/safety').json())==2


def test_release_gate(client):
    submit(client)
    result=client.post('/api/releases/evaluate',json={'version':'bad','current':{},'candidate':{'enforce_approval':False}}).json()
    assert not result['gate_passed'];assert client.post('/api/releases/'+result['id']+'/approve').status_code==409
    safe=client.post('/api/releases/evaluate',json={'version':'safe','current':{},'candidate':{}}).json()
    assert safe['gate_passed'];assert client.post('/api/releases/'+safe['id']+'/approve').status_code==200


def test_behavior_reliability_cost(client):
    for _ in range(20):submit(client)
    behavior=client.get('/api/behavior').json();assert behavior['drift']['available'];assert behavior['forecast']['sample_count']==20
    reliability=client.get('/api/reliability').json()['agents'][0];assert 0<=reliability['score']<=100;assert reliability['dimensions']['recovery'] is None
    costs=client.get('/api/cost').json()['groups'];assert any(x['known_cost_usd'] is None for x in costs);assert any(x['known_cost_usd']==pytest.approx(2) for x in costs)


def test_async_jobs(client):
    job=client.post('/api/ingestion/async',json=trace()).json()
    for _ in range(100):
        state=client.get('/api/jobs/'+job['id']).json()
        if state['status'] not in ('queued','running'):break
        time.sleep(.02)
    assert state['status']=='succeeded';assert client.get('/api/traces/'+state['result']['trace_id']).status_code==200
    assert client.post('/api/learning/auto-check').json()['queued'] is False


def test_async_training_and_registry(client):
    client.post('/api/demo')
    checked=client.post('/api/learning/auto-check?synthetic=true').json();assert checked['queued']
    job=checked['job']
    for _ in range(100):
        state=client.get('/api/jobs/'+job['id']).json()
        if state['status'] not in ('queued','running'):break
        time.sleep(.05)
    assert state['status']=='succeeded',state
    model=state['result'];assert 'roc_auc' in model['metrics'];assert model['status']=='candidate'
    assert client.post('/api/learning/auto-check?synthetic=true').json()['queued'] is False


def test_standard_protobuf_ingestion(client):
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
    request=ExportTraceServiceRequest();resource=request.resource_spans.add();scope=resource.scope_spans.add();span=scope.spans.add()
    span.trace_id=b'1'*16;span.span_id=b'2'*8;span.name='sdk-tool';span.start_time_unix_nano=1_000_000_000;span.end_time_unix_nano=1_200_000_000
    result=client.post('/v1/traces',content=request.SerializeToString(),headers={'content-type':'application/x-protobuf'})
    assert result.status_code==200,result.text
    assert client.get('/api/traces/'+span.trace_id.hex()).json()['trace']['events'][0]['duration_ms']==200


def test_provider_fallback_and_grounded_success(client,monkeypatch):
    from app import intelligence
    r=submit(client);tid=r['trace']['trace_id']
    assert client.post('/api/traces/'+tid+'/investigate').json()['provider']=='local'
    monkeypatch.setenv('GROQ_API_KEY','test-placeholder')
    async def mocked(schema,*args,**kwargs):
        local=intelligence.local(r)
        payload={k:local[k] for k in Investigation.model_fields};payload['evidence']=['invented']
        return schema.model_validate(payload),{'provider':'groq','model':'fake','provider_status':'ok'}
    monkeypatch.setattr(intelligence,'completion',mocked)
    assert client.post('/api/traces/'+tid+'/investigate').json()['provider_status']=='fallback'
    async def valid(schema,*args,**kwargs):
        local=intelligence.local(r);payload={k:local[k] for k in Investigation.model_fields}
        return schema.model_validate(payload),{'provider':'groq','model':'mock','provider_status':'ok'}
    monkeypatch.setattr(intelligence,'completion',valid)
    assert client.post('/api/traces/'+tid+'/investigate').json()['provider']=='groq'
    assert len(client.get('/api/provider').json()['recent_runs'])==3


def test_memory_and_review_provenance(client):
    r=submit(client);tid=r['trace']['trace_id'];review=client.post('/api/traces/'+tid+'/review',json={'label':'approval violation','root_cause':'missing approval in checkout','evidence':['child'],'remediation':'add reviewer gate','outcome':'worked'}).json()
    assert review['snapshot']['trace']['trace_id']==tid
    result=client.post('/api/copilot',json={'question':'checkout approval gate'}).json();assert tid in result['trace_ids']
    graph=client.get('/api/graph').json();assert any(n['kind']=='remediation' for n in graph['nodes'])


def test_retention_disabled_and_backup(client,monkeypatch,tmp_path):
    assert client.post('/api/maintenance/backup').status_code==403
    assert client.post('/api/maintenance/retention',json={'confirm':True}).status_code==403
    monkeypatch.setenv('IA_ENABLE_MAINTENANCE','1');monkeypatch.setenv('IA_BACKUP_PATH',str(tmp_path/'backups'))
    backup=client.post('/api/maintenance/backup').json();assert backup['integrity']=='ok';assert (tmp_path/'backups'/backup['id']).exists()


def test_production_auth(client,monkeypatch):
    monkeypatch.setenv('ENVIRONMENT','production');assert client.get('/api/traces').status_code==503
    monkeypatch.setenv('API_ACCESS_TOKEN','example-long-token');assert client.get('/api/traces').status_code==401
    assert client.get('/api/traces',headers={'Authorization':'Bearer example-long-token'}).status_code==200


def test_invalid_payload_and_headers(client):
    r=client.get('/');assert r.headers['X-Frame-Options']=='DENY';assert 'frame-ancestors' in r.headers['Content-Security-Policy']
    assert client.post('/v1/traces',content=b'bad',headers={'content-type':'application/x-protobuf'}).status_code==422
    assert client.post('/api/safety/run',json={'retry_limit':-1}).status_code==422
