import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.domain import Trace,Span,Review
@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.delenv('API_ACCESS_TOKEN',raising=False);monkeypatch.delenv('IA_TENANT_KEYS_JSON',raising=False);monkeypatch.delenv('GROQ_API_KEY',raising=False);monkeypatch.setenv('ENVIRONMENT','development');return TestClient(create_app(tmp_path/'test.sqlite',tmp_path/'models'))
def sample(**kwargs):return Trace(agent_id='refund-agent',events=[Span(tool_name='refund',requires_approval=True,approval='pending',external_write=True,tool_arguments={'password':'secret','email':'x@y.com'},input_tokens=42)],**kwargs).model_dump(mode='json')
def test_ingest_review_replay(client):
    t=sample();r=client.post('/api/traces',json=t);assert r.status_code==200,r.text;v=r.json();assert v['incident'];assert v['trace']['events'][0]['tool_arguments']['password']=='[REDACTED]';assert v['features']['tokens']==42;assert client.post('/api/traces',json=t).json()==v;t['agent_id']='different';assert client.post('/api/traces',json=t).status_code==409;id=v['trace']['trace_id'];p='/api/traces/'+id
    assert client.post(p+'/review',json={'label':'approval violation','root_cause':'Missing approval','evidence':['invented']}).status_code==422
    assert client.post(p+'/review',json={'label':'approval violation','root_cause':'Missing approval'}).status_code==200
    assert client.post(p+'/simulate',json={}).json()['remaining_findings']==[]
    reg=client.post(p+'/regression').json();assert client.post('/api/regressions/'+reg['id']+'/run').json()['passed'];assert client.post(p+'/investigate').json()['provider']=='local'
def test_learning(client):
    assert client.post('/api/learning/train').status_code==400
    assert client.post('/api/demo').status_code==200
    assert client.get('/api/analytics').json()['traces']==0
    assert client.get('/api/analytics?synthetic=true').json()['traces']==36
    r=client.post('/api/learning/train?synthetic=true');assert r.status_code==200,r.text;m=r.json();assert m['eligible'],m;assert client.post('/api/learning/'+m['id']+'/promote').status_code==200
    v=client.post('/api/traces',json=sample(synthetic=True)).json();assert v['classification']['model_version']==m['id'];assert v['anomaly']['score'] is not None
    assert client.post('/api/traces',json=sample()).json()['classification'] is None
    m2=client.post('/api/learning/train?synthetic=true').json();assert m2['holdout_groups']==m['holdout_groups'];assert client.post('/api/learning/'+m2['id']+'/promote').status_code==200;assert client.post('/api/learning/'+m2['id']+'/rollback').json()['id']==m['id']
def test_tenant_roles(client,monkeypatch):
    monkeypatch.setenv('IA_TENANT_KEYS_JSON','{"a":{"tenant":"a","token":"a-key","role":"admin"},"b":{"tenant":"b","token":"b-key","role":"admin"},"c":{"tenant":"a","token":"c-key","role":"ingest"}}');a={'Authorization':'Bearer a-key'};b={'Authorization':'Bearer b-key'};c={'Authorization':'Bearer c-key'};t=sample();assert client.post('/api/traces',json=t,headers=a).status_code==200;assert client.get('/api/traces',headers=b).json()==[];assert client.get('/api/traces/'+t['trace_id'],headers=b).status_code==404;assert client.get('/api/traces',headers=c).status_code==403;assert client.get('/api/traces').status_code==401

def test_ui_and_limits(client):
    assert client.get('/').status_code==200;assert client.get('/assets/app.js').status_code==200;assert client.post('/api/traces',content='x'*2_000_001).status_code==413;assert client.post('/api/traces',json={'agent_id':'x','events':[]}).status_code==422
def test_adapters(client):
    old={'agent':'legacy-agent','trace_id':'old-1','events':[{'tool':'refund','status':'success','approval_required':True,'approval_granted':False}]};r=client.post('/api/analyze',json=old);assert r.status_code==200,r.text;assert r.json()['findings'][0]['category']=='approval violation';assert client.post('/api/analyze',json=old).status_code==200
    payload={'resourceSpans':[{'resource':{'attributes':[{'key':'service.name','value':{'stringValue':'agent'}}]},'scopeSpans':[{'spans':[{'traceId':'otel1','spanId':'s1','name':'tool','startTimeUnixNano':'1000000000','endTimeUnixNano':'1200000000','status':{'code':2}}]}]}]};r=client.post('/api/v1/traces',json=payload);assert r.status_code==200,r.text;assert client.get('/api/traces/otel1').json()['trace']['events'][0]['duration_ms']==200
