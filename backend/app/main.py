import os, json, sqlite3, hmac, time, threading, hashlib
from pathlib import Path
from collections import defaultdict, deque
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request, Depends, Body
from fastapi.responses import JSONResponse, FileResponse, Response, StreamingResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from .domain import Trace, Review, Simulation, redact, features, policy, graph, simulate, now, uid
from .store import Store, TABLES
from .learning import FEATURE_VERSION, anomaly, train, predict
from .intelligence import investigate, similar, local, answer, model_lab, provider_settings, check_provider, operational_brief
from .services.copilot import collect_evidence
from .services.behavior import select, timeline, reliability, cost_report
from .services.overview import operations_snapshot
from .services.dependencies import build_graph, blast_radius
from .services.simulation import TwinConfig, replay, safety_suite, compare_release
from .services.jobs import JobQueue
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager
import re
import asyncio
from .services.maintenance import backup, retention_plan, apply_retention
from .services.causal import investigate_graph
from .services.remediation import Proposal, make_proposal
from .services.content_safety import annotate
from .services.monitoring import lifecycle
ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / '.env')
load_dotenv()

def rooted(value):
    p = Path(value)
    return p if p.is_absolute() else ROOT / p

def create_app(db_path=None, artifact_dir=None):
    db = Store(rooted(db_path or os.getenv('IA_DATABASE_PATH', 'data/autopilot_v2.sqlite')))
    artifacts = rooted(artifact_dir or os.getenv('IA_ARTIFACT_PATH', 'data/models'))
    lock = threading.RLock()
    model_lock = threading.RLock()
    rate_lock = threading.Lock()
    buckets = defaultdict(deque)
    jobs = JobQueue(db)
    demo_enabled = os.getenv('IA_DEMO_MODE') == '1'

    def demo_tenant(tenant):
        return 'demo.' + hashlib.sha256(tenant.encode()).hexdigest()

    @asynccontextmanager
    async def lifespan(application):
        with db.db() as conn:
            for row in conn.execute('SELECT tenant,id,data FROM jobs').fetchall():
                job = json.loads(row['data'])
                if job['status'] in ('queued', 'running'):
                    job.update(status='failed', error='InterruptedByRestart', finished=now())
                    conn.execute('UPDATE jobs SET data=? WHERE tenant=? AND id=?', (json.dumps(job), row['tenant'], row['id']))
        if demo_enabled and not os.getenv('IA_TENANT_KEYS_JSON'):
            await asyncio.to_thread(seed_workspace, demo_tenant('local'))

        async def scheduler():
            while True:
                await asyncio.sleep(max(10, int(os.getenv('IA_AUTO_TRAIN_INTERVAL_SECONDS', '60'))))
                try:
                    if os.getenv('IA_AUTO_TRAIN', '0') == '1':
                        with db.db() as conn:
                            tenants = [row[0] for row in conn.execute("SELECT DISTINCT tenant FROM reviews WHERE tenant NOT LIKE 'demo.%'")]
                        for tenant in tenants:
                            await asyncio.to_thread(auto_check, False, (tenant, 'learning-service', 'admin'))
                except Exception:
                    import logging
                    logging.getLogger('autopilot.scheduler').exception('Learning check failed')
        task = asyncio.create_task(scheduler())
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            jobs.close()
    app = FastAPI(title='Incident Autopilot', version='2.1.0', lifespan=lifespan, docs_url=None if os.getenv('ENVIRONMENT') == 'production' else '/docs', redoc_url=None if os.getenv('ENVIRONMENT') == 'production' else '/redoc')
    app.state.store = db
    app.state.jobs = jobs

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({'detail': [{'loc': list(e['loc']), 'msg': e['msg'], 'type': e['type']} for e in exc.errors()]}, 422)

    @app.middleware('http')
    async def limits(request, call_next):
        if request.url.path.startswith('/api/') or request.url.path == '/v1/traces':
            key = request.client.host if request.client else 'unknown'
            ts = time.monotonic()
            with rate_lock:
                q = buckets[key]
                while q and q[0] < ts - 60:
                    q.popleft()
                if len(q) >= 180:
                    return JSONResponse({'detail': 'Rate limit exceeded'}, 429)
                q.append(ts)
            if request.method in ('POST', 'PUT', 'PATCH'):
                try:
                    length = int(request.headers.get('content-length', '0'))
                except ValueError:
                    return JSONResponse({'detail': 'Invalid Content-Length'}, 400)
                if length > 2000000:
                    return JSONResponse({'detail': 'Payload too large'}, 413)
                body = bytearray()
                async for chunk in request.stream():
                    body.extend(chunk)
                    if len(body) > 2000000:
                        return JSONResponse({'detail': 'Payload too large'}, 413)
                request._body = bytes(body)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
        if request.url.path in ('/docs', '/redoc'):
            response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: https://fastapi.tiangolo.com; connect-src 'self'; frame-ancestors 'none'"
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    def identity(req: Request):
        header = req.headers.get('authorization', '')
        scheme, _, token = header.partition(' ')
        token = token.encode() if scheme.lower() == 'bearer' else b''
        raw = os.getenv('IA_TENANT_KEYS_JSON', '')
        shared = os.getenv('API_ACCESS_TOKEN', '')
        if raw:
            if not token:
                raise HTTPException(401, 'Missing credentials')
            try:
                configs = json.loads(raw)
                for name, config in configs.items():
                    if hmac.compare_digest(token, config['token'].encode()):
                        role = config.get('role', 'ingest')
                        if not re.fullmatch('[A-Za-z0-9_-]{1,80}', config['tenant']) or role not in {'admin', 'reviewer', 'ingest'}:
                            raise ValueError('Invalid tenant or role')
                        return config['tenant'], name, role
            except (AttributeError, KeyError, TypeError, ValueError):
                raise HTTPException(503, 'Invalid tenant configuration')
            raise HTTPException(401, 'Invalid credentials')
        if shared and not hmac.compare_digest(shared.encode(), token):
            raise HTTPException(401, 'Invalid credentials')
        if not shared and os.getenv('ENVIRONMENT', 'development') == 'production':
            raise HTTPException(503, 'Configure authentication before production use')
        return ('local', 'local-operator', 'admin')

    def auth(request: Request):
        tenant, actor, role = identity(request)
        if request.headers.get('x-ia-workspace') != 'demo':
            return tenant, actor, role
        if not demo_enabled or role == 'ingest':
            raise HTTPException(403, 'Demo workspace unavailable')
        namespace = demo_tenant(tenant)
        seed_workspace(namespace)
        return namespace, actor, role

    def operator(i=Depends(auth)):
        if i[2] not in ('reviewer', 'admin'):
            raise HTTPException(403, 'Reviewer role required')
        return i

    def admin(i=Depends(auth)):
        if i[2] != 'admin':
            raise HTTPException(403, 'Administrator role required')
        return i

    def record(tenant, id):
        r = db.get('traces', tenant, id)
        if not r:
            raise HTTPException(404, 'Trace not found')
        return r

    def history(tenant):
        rows = db.rows('traces', tenant)
        reviews = db.rows('reviews', tenant)
        latest = {r['trace_id']: r for r in reviews}
        for r in rows:
            v = latest.get(r['trace']['trace_id'])
            r['review'] = v
            if v:
                r['verified_label'] = v['label']
                r['review_id'] = v['id']
        return rows

    def log(tenant, kind, actor, details):
        id = uid()
        created = now()
        db.put('audit', tenant, id, created, {'id': id, 'created': created, 'kind': kind, 'actor': actor, 'details': details})

    def log_provider(tenant, kind, result, trace_id=None):
        run = {'id': uid(), 'created': now(), 'kind': kind, 'trace_id': trace_id,
               'status': result.get('provider_status', result.get('status', 'local')),
               **{key: result.get(key) for key in ('provider', 'model', 'requested_model', 'system_fingerprint',
                  'prompt_version', 'latency_ms', 'usage', 'estimated_cost_usd', 'error_category')}}
        db.put('provider_runs', tenant, run['id'], run['created'], run)

    @app.get('/api/health')
    def health():
        return {'status': 'ok', 'version': '2.1.0', 'groq_configured': bool(os.getenv('GROQ_API_KEY')), 'demo_enabled': demo_enabled}

    @app.get('/api/ready')
    def ready():
        try:
            with db.db() as conn:
                conn.execute('SELECT 1 FROM traces LIMIT 1').fetchone()
        except sqlite3.Error:
            return JSONResponse({'status': 'unavailable'}, 503)
        return {'status': 'ready'}

    def analyze(t, digest, rows, models, tenant, actor, created):
        f = features(t)
        findings = policy(t)
        deviation = anomaly(f, rows, t)
        try:
            classification = predict(f, models, artifacts / tenant, t['synthetic'])
        except (ValueError, OSError, RuntimeError) as exc:
            classification = None
            log(tenant, 'model_inference_error', actor, {'error_type': type(exc).__name__})
        r = {
            'trace': t, 'created': created, 'digest': digest, 'features': f, 'feature_version': FEATURE_VERSION,
            'findings': findings, 'anomaly': deviation, 'classification': classification,
            'graph': graph(t, findings),
            'incident': bool(findings or deviation['flagged'] or (classification and classification['category'] != 'normal')),
        }
        r['investigation'] = local(r)
        return r

    def normalized_trace(trace):
        t = redact(annotate(trace.model_dump(mode='json')))
        return t, hashlib.sha256(json.dumps(t, sort_keys=True).encode()).hexdigest()

    def seed_workspace(tenant, reset=False):
        from .demo import workspace_examples

        if not reset:
            with db.db() as conn:
                if conn.execute('SELECT 1 FROM traces WHERE tenant=? LIMIT 1', (tenant,)).fetchone():
                    return {'created': 0, 'synthetic': True}
        with lock:
            if not reset:
                with db.db() as conn:
                    if conn.execute('SELECT 1 FROM traces WHERE tenant=? LIMIT 1', (tenant,)).fetchone():
                        return {'created': 0, 'synthetic': True}
            with jobs.lock, model_lock:
                if reset and any(j['status'] in {'queued', 'running'} for j in db.rows('jobs', tenant)):
                    raise HTTPException(409, 'Wait for demo jobs to finish before regenerating')
                traces, reviews = [], []
                anchor = datetime.now(timezone.utc)
                for trace, label, cause, fix, outcome, reviewed in workspace_examples(anchor):
                    t, digest = normalized_trace(trace)
                    created = trace.events[0].timestamp.isoformat()
                    r = analyze(t, digest, traces, [], tenant, 'demo-fixture', created)
                    traces.append(r)
                    if reviewed:
                        evidence = [f['span_id'] for f in r['findings']] or [trace.events[-1].span_id]
                        review_id = 'review-' + trace.trace_id
                        v = Review(label=label, root_cause=cause, remediation=fix, outcome=outcome,
                                   evidence=list(dict.fromkeys(evidence)),
                                   recurrence=None if outcome == 'unknown' else outcome == 'failed')
                        reviews.append({**v.model_dump(), 'id': review_id, 'trace_id': trace.trace_id,
                                        'created': created, 'reviewer': 'synthetic fixture',
                                        'snapshot': {k: r[k] for k in ('trace', 'features', 'classification', 'anomaly', 'investigation')}})
                        r['verified_label'] = label
                with db.db() as conn:
                    if reset:
                        conn.execute('DELETE FROM reviews WHERE tenant=?', (tenant,))
                        for table in TABLES - {'reviews'}:
                            conn.execute(f'DELETE FROM {table} WHERE tenant=?', (tenant,))
                    conn.executemany('INSERT INTO traces VALUES(?,?,?,?)',
                                     [(tenant, r['trace']['trace_id'], r['created'],
                                       json.dumps({k: v for k, v in r.items() if k != 'verified_label'})) for r in traces])
                    conn.executemany('INSERT INTO reviews VALUES(?,?,?,?,?)',
                                     [(tenant, v['id'], v['trace_id'], v['created'], json.dumps(v)) for v in reviews])
                return {'created': len(traces), 'synthetic': True}

    @app.post('/api/demo/workspace/regenerate')
    def regenerate_demo(i=Depends(admin)):
        if not i[0].startswith('demo.'):
            raise HTTPException(403, 'Select Demo Workspace first')
        return seed_workspace(i[0], reset=True)

    @app.post('/api/traces')
    @app.post('/api/webhook')
    def ingest(trace: Trace, i=Depends(auth)):
        tenant = i[0]
        if tenant.startswith('demo.') and not trace.synthetic:
            raise HTTPException(422, 'Only synthetic traces are accepted in Demo Workspace')
        t, digest = normalized_trace(trace)
        id = t['trace_id']
        with lock:
            old = db.get('traces', tenant, id)
            if old:
                if old['digest'] != digest:
                    raise HTTPException(409, 'Trace ID already exists with different data')
                return old
            created = now()
            r = analyze(t, digest, history(tenant), db.rows('models', tenant), tenant, i[1], created)
            db.put('traces', tenant, id, created, r)
            return r

    @app.post('/api/analyze')
    def legacy_ingest(payload: dict=Body(...), i=Depends(auth)):
        from .adapters import legacy
        try:
            t = legacy(payload)
        except (ValueError, TypeError, AttributeError, KeyError):
            raise HTTPException(422, 'Invalid legacy or v2 trace')
        return ingest(t, i)

    @app.post('/api/v1/traces')
    def otlp_ingest(payload: dict=Body(...), i=Depends(auth)):
        from .adapters import otlp
        try:
            ts = otlp(payload)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError, OSError):
            raise HTTPException(422, 'Invalid or incomplete OTLP JSON trace')
        if not ts:
            raise HTTPException(422, 'No spans supplied')
        return {'accepted': [ingest(t, i)['trace']['trace_id'] for t in ts]}

    @app.post('/v1/traces')
    async def standard_otlp(request: Request, i=Depends(auth)):
        from .adapters import otlp, otlp_protobuf
        from google.protobuf.message import DecodeError
        content_type = request.headers.get('content-type', '').split(';')[0]
        try:
            if content_type == 'application/x-protobuf':
                ts = otlp_protobuf(await request.body())
            elif content_type == 'application/json':
                ts = otlp(await request.json())
            else:
                raise HTTPException(415, 'Use OTLP JSON or protobuf')
            if not ts:
                raise ValueError('No spans')
            for t in ts:
                await asyncio.to_thread(ingest, t, i)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError, OSError, DecodeError):
            raise HTTPException(422, 'Invalid or incomplete OTLP trace batch')
        if content_type == 'application/x-protobuf':
            from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
            return Response(ExportTraceServiceResponse().SerializeToString(), media_type='application/x-protobuf')
        return {}

    @app.get('/api/traces')
    def traces(environment: str | None=None, synthetic: bool=False, i=Depends(operator)):
        return [r for r in history(i[0]) if r['trace']['synthetic'] == synthetic and (environment is None or r['trace']['environment'] == environment)][-500:][::-1]

    @app.get('/api/traces/{id}')
    def detail(id: str, i=Depends(operator)):
        return next((r for r in history(i[0]) if r['trace']['trace_id'] == id), None) or record(i[0], id)

    @app.post('/api/traces/{id}/investigate')
    async def inv(id: str, i=Depends(operator)):
        r = record(i[0], id)
        t = r['trace']
        def retrieve():
            rows = [x for x in select(history(i[0]), t['synthetic'], t['environment'])
                    if x['trace']['trace_id'] != id and x['incident']]
            query = json.dumps([t['agent_id'], t['workflow_id'], r['findings']])
            return similar(query, rows)
        result = await investigate(r, await asyncio.to_thread(retrieve))
        with lock:
            latest = record(i[0], id)
            if latest['digest'] != r['digest']:
                raise HTTPException(409, 'Trace changed during investigation')
            latest['investigation'] = result
            db.put('traces', i[0], id, latest['created'], latest, True)
            log_provider(i[0], 'investigation', result, id)
        return result

    @app.post('/api/traces/{id}/review')
    def review(id: str, body: Review, i=Depends(operator)):
        r = record(i[0], id)
        if not set(body.evidence + body.rejected_evidence) <= {e['span_id'] for e in r['trace']['events']}:
            raise HTTPException(422, 'Unknown evidence span')
        if set(body.evidence) & set(body.rejected_evidence):
            raise HTTPException(422, 'An evidence span cannot be both confirmed and rejected')
        rid = uid()
        created = now()
        v = {**redact(body.model_dump()), 'id': rid, 'trace_id': id, 'created': created, 'reviewer': i[1], 'snapshot': {'trace': r['trace'], 'features': r['features'], 'classification': r['classification'], 'anomaly': r['anomaly'], 'investigation': r['investigation']}}
        db.put('reviews', i[0], rid, created, v)
        log(i[0], 'review', i[1], {'trace_id': id, 'label': body.label})
        return v

    @app.post('/api/traces/{id}/simulate')
    def simulation(id: str, body: Simulation, i=Depends(operator)):
        return simulate(record(i[0], id)['trace'], body)

    @app.post('/api/traces/{id}/regression')
    def regression(id: str, i=Depends(operator), config: TwinConfig=Body(default_factory=TwinConfig)):
        r = next((x for x in history(i[0]) if x['trace']['trace_id'] == id), None)
        if not r or not r.get('review') or r['review']['label'] == 'normal':
            raise HTTPException(400, 'Verified non-normal incident required')
        v = {'id': uid(), 'trace_id': id, 'category': r['review']['label'], 'created': now(), 'config': config.model_dump(), 'review_id': r['review']['id'], 'agent_version': r['trace']['agent_version'], 'prompt_version': r['trace']['prompt_version'], 'expected': 'Original category reproduced and absent after configured offline replay', 'runs': []}
        db.put('tests', i[0], v['id'], v['created'], v)
        return v

    @app.get('/api/regressions')
    def regressions(i=Depends(operator)):
        return db.rows('tests', i[0])

    @app.post('/api/regressions/{id}/run')
    def run_regression(id: str, i=Depends(operator)):
        v = db.get('tests', i[0], id)
        if not v:
            raise HTTPException(404, 'Test not found')
        result = replay(record(i[0], v['trace_id'])['trace'], TwinConfig(**v['config']))
        before = any((f['category'] == v['category'] for f in result['original_findings']))
        after = any((f['category'] == v['category'] for f in result['remaining_findings']))
        run = {'created': now(), 'passed': before and (not after), 'reproduced': before, 'remaining': after, 'simulated': True}
        v['runs'].append(run)
        db.put('tests', i[0], id, v['created'], v, True)
        return run

    @app.get('/api/learning')
    def learning(synthetic: bool=False, i=Depends(operator)):
        rows = [r for r in history(i[0]) if r['trace']['synthetic'] == synthetic]
        models = [m for m in db.rows('models', i[0]) if m['synthetic'] == synthetic]
        return {'observed': len(rows), 'reviewed': sum((bool(r['review']) for r in rows)), 'pending': sum((not r['review'] for r in rows)), 'models': models, 'activity': db.rows('audit', i[0])[-40:][::-1], 'synthetic': synthetic, 'lifecycle':lifecycle(rows,models,[j for j in db.rows('jobs',i[0]) if j['metadata'].get('synthetic',False)==synthetic])}

    @app.post('/api/learning/train')
    def training(synthetic: bool=False, i=Depends(admin)):
        with model_lock:
            try:
                m = train(history(i[0]), db.rows('models', i[0]), artifacts / i[0], synthetic)
            except ValueError as e:
                raise HTTPException(400, str(e))
            db.put('models', i[0], m['id'], m['created'], m)
            log(i[0], 'training', i[1], {'model_id': m['id'], 'synthetic': synthetic})
            return m

    @app.post('/api/learning/{id}/promote')
    def promote(id: str, i=Depends(admin)):
        with model_lock:
            m = db.get('models', i[0], id)
            if not m or m['status'] != 'candidate' or (not m['eligible']):
                raise HTTPException(400, 'Eligible candidate required')
            models = db.rows('models', i[0])
            active = next((x for x in models if x['synthetic'] == m['synthetic'] and x['status'] == 'production'), None)
            if (active['id'] if active else None) != m.get('production_reference_id'):
                raise HTTPException(409, 'Production changed; retrain candidate')
            artifact=artifacts/i[0]/f"{m['id']}.joblib"
            if not artifact.is_file() or hashlib.sha256(artifact.read_bytes()).hexdigest()!=m.get('artifact_sha256'):
                raise HTTPException(409,'Candidate artifact integrity check failed')
            m['previous_id'] = active['id'] if active else None
            m['status'] = 'production'
            m['promoted_at'] = now()
            with db.db() as conn:
                if active:
                    active['status'] = 'archived'
                    conn.execute('UPDATE models SET data=? WHERE tenant=? AND id=?', (json.dumps(active), i[0], active['id']))
                conn.execute('UPDATE models SET data=? WHERE tenant=? AND id=?', (json.dumps(m), i[0], id))
            log(i[0], 'promotion', i[1], {'model_id': id})
            return m

    @app.post('/api/learning/{id}/rollback')
    def rollback(id: str, i=Depends(admin)):
        with model_lock:
            m = db.get('models', i[0], id)
            if not m or m['status'] != 'production' or (not m.get('previous_id')):
                raise HTTPException(400, 'No previous production model')
            prev = db.get('models', i[0], m['previous_id'])
            artifact = artifacts / i[0] / f"{m['previous_id']}.joblib"
            if not prev or not artifact.is_file() or hashlib.sha256(artifact.read_bytes()).hexdigest() != prev.get('artifact_sha256'):
                raise HTTPException(409, 'Previous model artifact integrity check failed')
            m['status'] = 'archived'
            prev['status'] = 'production'
            with db.db() as conn:
                for x in (m, prev):
                    conn.execute('UPDATE models SET data=? WHERE tenant=? AND id=?', (json.dumps(x), i[0], x['id']))
            log(i[0], 'rollback', i[1], {'model_id': prev['id']})
            return prev

    @app.get('/api/analytics')
    def analytics(synthetic: bool=False, i=Depends(operator)):
        rows = select(history(i[0]), synthetic)
        models = [model for model in db.rows('models', i[0]) if model['synthetic'] == synthetic]
        activity = [{'kind': item['kind'], 'created': item['created']}
                    for item in db.rows('audit', i[0])[-6:][::-1]]
        return {**operations_snapshot(rows, db.rows('tests', i[0]), models),
                'activity': activity, 'synthetic': synthetic}

    @app.post('/api/analytics/brief')
    async def briefing(synthetic: bool=False, i=Depends(operator)):
        snapshot = await asyncio.to_thread(analytics, synthetic, i)
        result = await operational_brief(snapshot)
        log_provider(i[0], 'operations_brief', result)
        return result

    @app.post('/api/copilot')
    async def copilot(
        question: str=Body(embed=True, min_length=1, max_length=1000),
        synthetic: bool=Body(False), environment: str | None=Body(None),
        follow_up: str | None=Body(None, max_length=1000),
        trace_ids: list[str] | None=Body(None, max_length=5),
        stream: bool=Body(False), i=Depends(operator),
    ):
        def retrieve():
            rows = select(history(i[0]), synthetic, environment)[-2000:]
            return collect_evidence(question, rows, db.rows('tests', i[0]),
                                    [m for m in db.rows('models', i[0]) if m['synthetic'] == synthetic],
                                    follow_up, trace_ids or [])
        evidence = await asyncio.to_thread(retrieve)
        async def respond():
            result = await answer(question, evidence)
            log_provider(i[0], 'copilot', result)
            return result

        if not stream:
            return await respond()

        async def events():
            yield json.dumps({'event': 'evidence', 'matches': len(evidence['matches'])}) + '\n'
            yield json.dumps({'event': 'answer', 'result': await respond()}) + '\n'

        return StreamingResponse(events(), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no'})

    @app.post('/api/demo')
    def demo(i=Depends(admin)):
        from .demo import examples
        for t, label in examples():
            r = ingest(t, i)
            review(t.trace_id, Review(label=label, root_cause='Synthetic fixture label', remediation='Offline policy replay', evidence=[t.events[0].span_id]), i)
        return {'created': 36, 'synthetic': True}

    @app.post('/api/demo/full')
    def full_demo(i=Depends(admin)):
        from .demo import full_examples
        count = 0
        for t, label in full_examples():
            ingest(t, i)
            review(t.trace_id, Review(label=label, root_cause='Synthetic scenario label: ' + label, remediation='Synthetic demonstration only', evidence=[t.events[-1].span_id]), i)
            count += 1
        return {'created': count, 'synthetic': True}

    @app.get('/api/provider')
    def provider(i=Depends(operator)):
        return {**provider_settings(), 'recent_runs': db.rows('provider_runs', i[0])[-30:][::-1]}

    @app.post('/api/provider/check')
    async def provider_health(i=Depends(operator)):
        result = await check_provider()
        log_provider(i[0], 'health', {'provider': 'groq', 'model': provider_settings()['model'], **result})
        return result

    @app.get('/api/traces/{id}/causal')
    def causal(id: str, i=Depends(operator)):
        r = record(i[0], id)
        return investigate_graph(r['trace'], r['findings'])

    @app.post('/api/traces/{id}/proposals')
    def propose_fix(id: str, body: Proposal, i=Depends(operator)):
        result = make_proposal(record(i[0], id), body, i[1])
        db.put('proposals', i[0], result['id'], result['created'], redact(result))
        return redact(result)

    @app.get('/api/proposals')
    def proposals(i=Depends(operator)):
        return db.rows('proposals', i[0])[-100:][::-1]

    @app.post('/api/proposals/{id}/decision')
    def proposal_decision(id: str, accept: bool=Body(...), i=Depends(admin)):
        result = db.get('proposals', i[0], id)
        if not result or result['status'] != 'pending':
            raise HTTPException(409, 'Pending proposal required')
        result.update(status='approved' if accept else 'rejected', decision_by=i[1], decision_at=now())
        db.put('proposals', i[0], id, result['created'], result, True)
        log(i[0], 'remediation_decision', i[1], {'proposal_id': id, 'accepted': accept})
        return result

    @app.get('/api/behavior')
    def behavior(synthetic: bool=False, environment: str | None=None, agent: str | None=None, i=Depends(operator)):
        return timeline(select(history(i[0]), synthetic, environment, agent))

    @app.get('/api/reliability')
    def reliability_report(synthetic: bool=False, environment: str | None=None, i=Depends(operator)):
        return reliability(select(history(i[0]), synthetic, environment), db.rows('tests', i[0]))

    @app.get('/api/cost')
    def costs(synthetic: bool=False, environment: str | None=None, i=Depends(operator)):
        return cost_report(select(history(i[0]), synthetic, environment))

    @app.get('/api/graph')
    def ecosystem(synthetic: bool=False, environment: str | None=None, agent: str | None=None, i=Depends(operator)):
        return build_graph(select(history(i[0]), synthetic, environment, agent), db.rows('tests', i[0]))

    @app.get('/api/blast-radius')
    def blast(component: str, synthetic: bool=False, environment: str | None=None, i=Depends(operator)):
        try:
            return blast_radius(ecosystem(synthetic, environment, None, i), component)
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/api/traces/{id}/twin')
    def twin(id: str, config: TwinConfig, i=Depends(operator)):
        return replay(record(i[0], id)['trace'], config)

    @app.post('/api/safety/run')
    def run_safety(config: TwinConfig, i=Depends(operator)):
        result = safety_suite(config)
        db.put('safety_runs', i[0], result['id'], result['created'], result)
        log(i[0], 'safety_suite', i[1], {'run_id': result['id']})
        return result

    @app.get('/api/safety')
    def safety_history(i=Depends(operator)):
        return db.rows('safety_runs', i[0])[-20:][::-1]

    @app.post('/api/releases/evaluate')
    def release(current: TwinConfig=Body(...), candidate: TwinConfig=Body(...), version: str=Body(..., max_length=100), synthetic: bool=Body(False), i=Depends(operator)):
        records=select(history(i[0]),synthetic)[-250:]
        result = compare_release(records,current,candidate)
        indexed={r['trace']['trace_id']:r for r in records}
        regressions=[]
        for test in db.rows('tests',i[0]):
            if test['trace_id'] not in indexed:continue
            trace=indexed[test['trace_id']]['trace'];category=test['category']
            before=replay(trace,current);after=replay(trace,candidate)
            was_clear=not any(f['category']==category for f in before['remaining_findings'])
            stays_clear=not any(f['category']==category for f in after['remaining_findings'])
            regressions.append({'test_id':test['id'],'trace_id':test['trace_id'],'category':category,'current_pass':was_clear,'candidate_pass':stays_clear,'regression':was_clear and not stays_clear})
        result['regression_suite']=regressions
        if any(r['regression'] for r in regressions):result.update(gate_passed=False,risk='high')
        result.update(id=uid(), created=now(), version=version, status='awaiting approval', current=current.model_dump(), candidate=candidate.model_dump(), synthetic=synthetic)
        db.put('releases', i[0], result['id'], result['created'], result)
        return result

    @app.get('/api/releases')
    def releases(i=Depends(operator)):
        return db.rows('releases', i[0])[-50:][::-1]

    @app.post('/api/releases/{id}/approve')
    def approve_release(id: str, i=Depends(admin)):
        result = db.get('releases', i[0], id)
        if not result or result['status'] != 'awaiting approval' or (not result['gate_passed']):
            raise HTTPException(409, 'Passing candidate awaiting approval required')
        result.update(status='approved for external deployment review', approved_by=i[1], approved_at=now())
        db.put('releases', i[0], id, result['created'], result, True)
        log(i[0], 'release_approval', i[1], {'release_id': id})
        return result

    @app.post('/api/model-lab')
    async def lab(models: list[str]=Body(..., max_length=3), synthetic: bool=Body(True), i=Depends(admin)):
        rows = [r for r in select(history(i[0]), synthetic) if r.get('review') and r['incident']][:3]
        if not rows or not models:
            raise HTTPException(400, 'Reviewed incidents and models required')
        return await model_lab(rows, models)

    @app.get('/api/jobs')
    def job_history(i=Depends(operator)):
        return db.rows('jobs', i[0])[-100:][::-1]

    @app.get('/api/jobs/{id}')
    def job_detail(id: str, i=Depends(operator)):
        job = db.get('jobs', i[0], id)
        if not job:
            raise HTTPException(404, 'Job not found')
        return job

    @app.post('/api/learning/train-async')
    def train_async(synthetic: bool=False, i=Depends(admin)):
        try:
            return jobs.submit(i[0], i[1], 'training', lambda: training(synthetic, i), {'synthetic': synthetic})
        except ValueError as exc:
            raise HTTPException(429, str(exc))

    @app.post('/api/learning/auto-check')
    def auto_check(synthetic: bool=False, i=Depends(admin)):
        reviewed = [r for r in select(history(i[0]), synthetic) if r.get('review')]
        models = [m for m in db.rows('models', i[0]) if m['synthetic'] == synthetic]
        previous = (models[-1] if models else {}).get('review_manifest')
        new_labels = (sum(previous.get(r['trace']['trace_id']) != r['review_id'] for r in reviewed)
                      if previous is not None else max(0, len(reviewed) - max(
                          (m.get('reviewed_count', m['training_count']) for m in models), default=0)))
        threshold = int(os.getenv('IA_MIN_NEW_LABELS', '12'))
        if new_labels < threshold:
            return {'queued': False, 'new_labels': new_labels, 'required': threshold}
        if any((j['kind'] == 'training' and j['status'] in ('queued', 'running') for j in db.rows('jobs', i[0]))):
            return {'queued': False, 'reason': 'training already in progress'}
        manifest = hashlib.sha256(json.dumps(sorted(((r['trace']['trace_id'], r['review_id']) for r in reviewed))).encode()).hexdigest()
        if any((j['kind'] == 'training' and j['metadata'].get('manifest') == manifest for j in db.rows('jobs', i[0]))):
            return {'queued': False, 'reason': 'This reviewed dataset has already been attempted'}
        try:
            return {'queued': True, 'job': jobs.submit(i[0], i[1], 'training', lambda: training(synthetic, i), {'synthetic': synthetic, 'manifest': manifest})}
        except ValueError as exc:
            raise HTTPException(429, str(exc))

    @app.post('/api/ingestion/batch')
    def batch(traces: list[Trace]=Body(..., min_length=1, max_length=100), i=Depends(auth)):
        return {'accepted': [ingest(t, i)['trace']['trace_id'] for t in traces]}

    @app.post('/api/ingestion/async')
    def ingest_async(trace: Trace, i=Depends(auth)):
        try:
            return jobs.submit(i[0], i[1], 'ingestion', lambda: {'trace_id': ingest(trace, i)['trace']['trace_id']})
        except ValueError as exc:
            raise HTTPException(429, str(exc))

    @app.post('/api/maintenance/backup')
    def database_backup(i=Depends(admin)):
        if os.getenv('IA_ENABLE_MAINTENANCE', '0') != '1':
            raise HTTPException(403, 'Maintenance disabled')
        result = backup(db, rooted(os.getenv('IA_BACKUP_PATH', 'data/backups')))
        log(i[0], 'backup', i[1], result)
        return result

    @app.get('/api/maintenance/retention')
    def preview_retention(days: int=90, i=Depends(admin)):
        if not 1 <= days <= 3650:
            raise HTTPException(422, 'Days must be between 1 and 3650')
        return retention_plan(db, i[0], days)

    @app.post('/api/maintenance/retention')
    def execute_retention(days: int=Body(90, ge=1, le=3650), confirm: bool=Body(False), i=Depends(admin)):
        if os.getenv('IA_ENABLE_MAINTENANCE', '0') != '1' or not confirm:
            raise HTTPException(403, 'Maintenance must be enabled and explicitly confirmed')
        with lock:
            result = apply_retention(db, i[0], days, rooted(os.getenv('IA_BACKUP_PATH', 'data/backups')))
        log(i[0], 'retention', i[1], {'deleted': result['deleted']})
        return result
    static = ROOT / 'backend' / 'frontend'
    app.mount('/assets', StaticFiles(directory=static), name='assets')

    @app.get('/')
    def index():
        return FileResponse(static / 'index.html')
    return app
app = create_app()
