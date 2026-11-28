"""Durable job state with a bounded in-process executor (single API process)."""
from concurrent.futures import ThreadPoolExecutor
from threading import RLock
from fastapi import HTTPException
from ..domain import now, uid


class JobQueue:
    def __init__(self, store, workers=2):
        self.store=store
        self.pool=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='autopilot-job')
        self.lock=RLock()

    def submit(self, tenant, actor, kind, task, metadata=None):
        with self.lock:
            active=[j for j in self.store.rows('jobs',tenant) if j['status'] in ('queued','running')]
            if len(active)>=8:
                raise ValueError('Tenant job queue is full')
            created = now()
            job={'id':uid(),'created':created,'kind':kind,'actor':actor,'status':'queued','metadata':metadata or {},
                 'result':None,'error':None,'events':[{'at':created,'stage':'queued'}]}
            self.store.put('jobs',tenant,job['id'],job['created'],job)
            self.pool.submit(self._run,tenant,job,task)
            return job.copy()

    def _run(self,tenant,job,task):
        job={**job,'status':'running','started':now()}
        job['events'] = [*job['events'], {'at':job['started'],'stage':'running'}]
        self.store.put('jobs',tenant,job['id'],job['created'],job,True)
        try:
            result=task()
            job.update(status='succeeded',result=result)
        except HTTPException as error:
            job.update(status='failed', error=type(error).__name__, detail=error.detail)
        except Exception as error:
            job.update(status='failed',error=type(error).__name__)
        finally:
            job['finished']=now()
            job['events'].append({'at':job['finished'],'stage':job['status']})
            self.store.put('jobs',tenant,job['id'],job['created'],job,True)

    def close(self):
        self.pool.shutdown(wait=True,cancel_futures=False)
