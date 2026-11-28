"""Small, dependency-light Python telemetry SDK with trace and span context managers."""
from contextlib import contextmanager
from datetime import datetime, timezone
from time import monotonic
from uuid import uuid4
import httpx


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class IncidentAutopilot:
    def __init__(self, api_key='', endpoint='http://localhost:8010', timeout=30):
        self.endpoint=endpoint.rstrip('/')
        self._client=httpx.Client(base_url=self.endpoint,headers={'Authorization':f'Bearer {api_key}'},timeout=timeout)

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()

    def log_trace(self,agent_id,workflow_id,events,**metadata):
        payload={'trace_id':uuid4().hex,'agent_id':agent_id,'workflow_id':workflow_id,'events':events,**metadata}
        for event in payload['events']:
            event.setdefault('span_id',uuid4().hex)
            event.setdefault('timestamp',timestamp())
        response=self._client.post('/api/traces',json=payload)
        response.raise_for_status()
        return response.json()

    def log_batch(self,traces):
        response=self._client.post('/api/ingestion/batch',json=traces)
        response.raise_for_status()
        return response.json()

    @contextmanager
    def trace(self,agent_id,workflow_id,**metadata):
        recorder=TraceRecorder(self,agent_id,workflow_id,metadata)
        try:
            yield recorder
        except BaseException:
            # Preserve application error; submitting telemetry must not mask it.
            try:recorder.flush()
            except Exception:pass
            raise
        else:
            recorder.flush()


class TraceRecorder:
    def __init__(self,client,agent_id,workflow_id,metadata):
        self.client=client;self.agent_id=agent_id;self.workflow_id=workflow_id
        self.metadata={'trace_id':uuid4().hex,**metadata};self.events=[];self._stack=[];self.result=None

    @contextmanager
    def span(self,tool_name,**fields):
        sid=uuid4().hex
        event={'span_id':sid,'parent_span_id':self._stack[-1] if self._stack else None,'tool_name':tool_name,'timestamp':timestamp(),'status':'ok',**fields}
        self.events.append(event);self._stack.append(sid);started=monotonic()
        try:
            yield event
        except BaseException as error:
            event['status']='error';event['error']=type(error).__name__
            raise
        finally:
            event['duration_ms']=(monotonic()-started)*1000
            self._stack.pop()

    def flush(self):
        if self.events:
            self.result=self.client.log_trace(self.agent_id,self.workflow_id,self.events,**self.metadata)
        return self.result
