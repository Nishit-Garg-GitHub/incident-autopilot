'use strict';
const $ = id => document.getElementById(id), content = $('content');
let page = 'overview', selected = null;
const esc = v => String(v ?? '—').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const json = v => `<pre>${esc(JSON.stringify(v, null, 2))}</pre>`;
const fmt = v => v == null ? '—' : typeof v === 'number' ? Number(v.toFixed(3)).toLocaleString() : esc(v);
const pct = v => v == null ? '—' : `${(v * 100).toFixed(1)}%`;
const demo = () => $('demoMode').checked;
const query = () => `?synthetic=${demo()}`;
const card = (k, v) => `<div class="card"><div class="muted">${esc(k)}</div><div class="metric">${v}</div></div>`;
const table = (heads, rows) => `<table><thead><tr>${heads.map(x => `<th scope="col">${esc(x)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(v => `<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
let demoAvailable = false;
async function api(path, body, onEvent) {
    const headers = {};
    const token = sessionStorage.getItem('ia-token');
    if (token) headers.Authorization = 'Bearer ' + token;
    if (demo() && demoAvailable) headers['X-IA-Workspace'] = 'demo';
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    let response;
    try {
        response = await fetch('/api' + path, {
            method: body === undefined ? 'GET' : 'POST', headers,
            signal: AbortSignal.timeout(path.includes('regenerate') || path.includes('model-lab') ? 180000 : 120000),
            ...(body === undefined ? {} : { body: JSON.stringify(body) })
        });
    } catch (error) {
        setConnection('offline', 'API unavailable');
        throw Error(error.name === 'TimeoutError' ? 'The API request timed out. Try again.' : 'Cannot reach the Incident Autopilot API. Check that the server is running.');
    }
    const contentType = response.headers.get('Content-Type') || '';
    if (response.ok && contentType.includes('application/x-ndjson')) {
        setConnection('online', 'API connected');
        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
        let remainder = '';
        let answer;
        try {
            while (true) {
                const {value, done} = await reader.read();
                if (done) {
                    if (answer) return answer;
                    throw Error('The Copilot response ended before the answer arrived.');
                }
                const lines = (remainder + value).split('\n');
                remainder = lines.pop();
                for (const line of lines) {
                    if (!line) continue;
                    const event = JSON.parse(line);
                    onEvent?.(event);
                    if (event.event === 'answer') answer = event.result;
                }
            }
        } finally {
            await reader.cancel();
        }
    }
    const isJson = contentType.includes('application/json');
    if (!isJson) throw Error('The server returned an unexpected response (HTTP ' + response.status + ').');
    const result = await response.json();
    setConnection('online', 'API connected');
    if (response.status === 401) throw Error('Open Access token to connect to this workspace.');
    if (!response.ok) throw Error(typeof result.detail === 'string' ? result.detail : JSON.stringify(result.detail || result));
    return result;
}
function setConnection(state, label) {
    $('connection').dataset.state = state;
    $('connection').textContent = label;
}
function note(s) { $('notice').textContent = s; }
async function act(fn) { try {
    note('');
    await fn();
}
catch (e) {
    note(e.message);
} }
function bind(id, fn) {
    $(id).onclick = async event => {
        const button = event.currentTarget;
        button.disabled = true;
        try { await act(fn); }
        finally { button.disabled = false; }
    };
}
async function render() {
    tabs();
    content.setAttribute('aria-busy', 'true');
    content.innerHTML = '<div class="card" role="status">Loading workspace data<div class="skeleton" aria-hidden="true"></div><div class="skeleton short" aria-hidden="true"></div></div>';
    try {
        await renderPage();
    } catch (error) {
        content.innerHTML = '<div class="card"><h2>Workspace data unavailable</h2><p>' + esc(error.message) + '</p><button id="retry" class="primary">Try again</button></div>';
        bind('retry', render);
    } finally {
        content.removeAttribute('aria-busy');
    }
}
async function renderPage() {
    const handler = workspacePages[page] || window.advancedPages?.[page];
    if (handler) {
        await handler();
        return;
    }
    if (page === 'detail') {
        let r = await api('/traces/' + encodeURIComponent(selected)), t = r.trace, causal = await api('/traces/' + encodeURIComponent(selected) + '/causal');
        content.innerHTML = `<div class="row"><button id="back">← Traces</button><span class="pill">${esc(t.agent_id)} / ${esc(t.environment)}</span><small>${esc(t.trace_id)}</small></div><div class="cards">${card('Policy findings', r.findings.length)}${card('Anomaly score', fmt(r.anomaly.score))}${card('Classifier', esc(r.classification?.category || 'Not trained'))}</div><div class="split"><div class="card"><h2>Investigation</h2><button id="investigate" class="primary">Investigate with configured provider</button>${investigationView(r.investigation)}</div><div class="card"><h2>Evidence / propagation</h2><p>Potential first failure: ${esc(r.graph.first_observed_failure)}</p>${table(['Span / Tool', 'Parent', 'Status'], t.events.map(e => [esc(e.span_id.slice(0, 8)) + ' / ' + esc(e.tool_name), esc(e.parent_span_id?.slice(0, 8)), esc(e.status)]))}<p>Potential affected agents: ${esc(r.graph.potential_affected_agents.join(', ') || 'None identified')}</p><details><summary>Policy findings</summary>${json(r.findings)}</details><h3>Ranked causal hypotheses</h3>${causalView(causal)}</div></div><div class="card"><h2>Adaptive anomaly explanation</h2>${json(r.anomaly)}</div><div class="split"><div class="card"><h2>Verified human review</h2><label>Category<select id="label">${['normal', 'retry storm', 'tool failure', 'prompt injection', 'approval violation', 'sensitive-data leakage', 'incorrect agent handoff', 'retrieval failure', 'cost anomaly', 'latency anomaly', 'unauthorized action', 'workflow failure'].map(x => `<option ${r.review?.label === x ? 'selected' : ''}>${x}</option>`).join('')}</select></label><label>Root cause<textarea id="cause">${esc(r.review?.root_cause || '')}</textarea></label><label>Remediation<textarea id="fix">${esc(r.review?.remediation || '')}</textarea></label><label>Outcome<select id="outcome"><option>unknown</option><option>worked</option><option>failed</option></select></label><button id="review" class="primary">Save verified label</button> <button id="regression">Generate regression</button></div><div class="card"><h2>Digital twin / offline replay</h2><p>Offline policy replay of this recorded trace.</p><label>Retry cap<input id="retries" type="number" min="0" max="100" value="2"></label><label><input id="approval" type="checkbox" checked> Enforce approval</label><label><input id="authorization" type="checkbox" checked> Enforce authorization</label><label><input id="sensitive" type="checkbox" checked> Block safety indicators</label><button id="simulate">Run simulation</button><div id="result"></div></div></div>`;
        let base = '/traces/' + encodeURIComponent(selected);
        attachIncidentControls(r);
        bind('back', async () => { page = 'incidents'; await render(); });
        bind('investigate', async () => { await api(base + '/investigate', {}); await render(); });
        bind('review', async () => { await api(base + '/review', reviewPayload()); await render(); note('Review saved'); });
        bind('regression', async () => { await api(base + '/regression', {}); note('Regression created'); });
        bind('simulate', async () => { $('result').innerHTML = json(await api(base + '/simulate', { retry_limit: Number($('retries').value), enforce_approval: $('approval').checked, enforce_authorization: $('authorization').checked, block_sensitive: $('sensitive').checked })); });
    }
    else if (page === 'learning') {
        let l = await api('/learning' + query());
        content.innerHTML = `<p>${demo() ? 'Synthetic training and evaluation — not real-world performance.' : 'Verified operational feedback only.'}</p><div class="cards">${card('Observed', l.observed)}${card('Verified labels', l.reviewed)}${card('Pending', l.pending)}${card('Model versions', l.models.length)}</div><div class="card"><h2>Model registry</h2><button id="train" class="primary">Train candidate</button> <button id="autoTrain">Check learning threshold</button><p>Incident-group holdout, three classifier benchmarks, explicit safety gates and manual promotion.</p>${table(['Version', 'Status', 'Macro F1', 'Critical recall', 'Gates', 'Action'], l.models.map((m, i) => [esc(m.id.slice(0, 10)), esc(m.status), pct(m.metrics.macro_f1), pct(m.metrics.critical_recall), m.eligible ? 'Passed' : 'Not passed', `<button data-model="${i}">Metrics</button> ${m.status === 'candidate' && m.eligible ? `<button data-promote="${i}">Promote</button>` : ''}${m.status === 'production' && m.previous_id ? `<button data-rollback="${i}">Rollback</button>` : ''}`]))}<div id="modelDetails"></div></div><div class="card"><h2>Learning activity</h2>${table(['Time', 'Event', 'Actor'], l.activity.map(x => [esc(x.created.slice(0, 19)), esc(x.kind), esc(x.actor)]))}</div>`;
        const life=l.lifecycle;
        if(life){
            content.insertAdjacentHTML('beforeend', `<div class="card"><h2>Production monitoring</h2><p>Production model: ${esc(life.production_version||'Not promoted')} · Previous: ${esc(life.previous_version||'None')}</p>${table(['Version','Precision','Recall','Macro F1','False positive rate'],life.model_history.map(m=>[esc(m.version.slice(0,10)),pct(m.precision),pct(m.recall),pct(m.macro_f1),pct(m.false_positive_rate)]))}<h3>Measured production feedback</h3>${json(life.observed_monitoring)}<h3>Measured benchmark change</h3>${json(life.improvement)}</div>`);
        }
        bind('train', async () => { await api('/learning/train-async' + query(), {}); page = 'jobs'; await render(); note('Candidate training queued'); });
        bind('autoTrain', async () => { const result = await api('/learning/auto-check' + query(), {}); note(result.queued ? 'Training queued' : JSON.stringify(result)); });
        document.querySelectorAll('[data-model]').forEach(b => b.onclick = () => { $('modelDetails').innerHTML = json(l.models[+b.dataset.model]); });
        for (let kind of ['promote', 'rollback'])
            document.querySelectorAll('[data-' + kind + ']').forEach(b => b.onclick = () => act(async () => { if (confirm(`Confirm ${kind}?`)) {
                await api('/learning/' + l.models[+b.dataset[kind]].id + '/' + kind, {});
                await render();
            } }));
    }
    else if (page === 'regressions') {
        let rows = await api('/regressions');
        content.innerHTML = `<div class="card"><h2>Verified incident regression tests</h2><p>Generate a test from a reviewed incident in the trace explorer. Tests run only against the offline simulator.</p>${table(['Category', 'Trace', 'Last result', ''], rows.map((r, i) => [esc(r.category), esc(r.trace_id.slice(0, 12)), r.runs.length ? (r.runs.at(-1).passed ? 'Pass' : 'Fail') : 'Not run', `<button data-test="${i}">Run</button>`]))}</div>`;
        document.querySelectorAll('[data-test]').forEach(b => b.onclick = () => act(async () => { let result = await api('/regressions/' + rows[+b.dataset.test].id + '/run', {}); await render(); note(result.passed ? 'Regression passed' : 'Regression did not pass'); }));
    }
    else if (page === 'ingest') {
        content.innerHTML = `<div class="card"><h2>Submit structured trace</h2><p>JSON is validated and sensitive fields are redacted on the server. Do not submit real secrets.</p><input type="file" id="upload" accept="application/json,.json"><textarea id="payload" style="min-height:300px">${esc(JSON.stringify({ agent_id: 'refund-agent', workflow_id: 'refunds', synthetic: demo(), events: [{ tool_name: 'refund', requires_approval: true, approval: 'pending', external_write: true, retry_count: 5 }] }, null, 2))}</textarea><button id="submit" class="primary">Ingest trace</button><div id="result"></div></div>`;
        $('upload').onchange = async (e) => { if (e.target.files[0])
            $('payload').value = await e.target.files[0].text(); };
        bind('submit', async () => { $('result').innerHTML = json(await api('/traces', JSON.parse($('payload').value))); });
    }
}
