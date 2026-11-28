'use strict';
// Pages share the same authenticated API client and data/synthetic context.
const section = (title, body) => `<div class="card"><h2>${esc(title)}</h2>${body}</div>`;
const configEditor = (id, value) => `<label>Policy configuration (JSON)<textarea class="code-editor" id="${id}">${esc(JSON.stringify(value, null, 2))}</textarea></label>`;
const baseConfig = { retry_limit: 2, max_calls: 100, timeout_ms: 10000, token_budget: 100000, enforce_approval: true, enforce_authorization: true, block_sensitive: true };
const parseConfig = id => JSON.parse($(id).value);
const percentBar = value => value == null ? 'Unknown' : `<div>${pct(value)}</div><div class="bar"><span style="width:${Math.min(100, Math.max(0, value * 100))}%"></span></div>`;
function lineChart(points, field, title) {
    if (!points.length)
        return '<p>No observed data for this workspace.</p>';
    const values = points.map(p => Number(p[field] ?? 0));
    const max = Math.max(1e-9, ...values);
    const coords = values.map((v, i) => [45 + i * 550 / Math.max(1, values.length - 1), 165 - 125 * v / max]);
    const path = coords.map(([x, y], i) => `${i ? 'L' : 'M'}${x} ${y}`).join(' ');
    return `<figure class="plot"><svg role="img" aria-label="${esc(title)}" viewBox="0 0 640 200">
    <line x1="45" y1="165" x2="595" y2="165" stroke="#43566a"/><line x1="45" y1="40" x2="595" y2="40" stroke="#43566a" stroke-dasharray="4 5"/>
    <text x="4" y="44">${fmt(max)}</text><text x="20" y="168">0</text>
    <path d="${path}" fill="none" stroke="#65e3cf" stroke-width="3"/>${coords.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="4" fill="#65e3cf"><title>${esc(points[i].date)}: ${fmt(values[i])}</title></circle>`).join('')}
    <text x="45" y="190">${esc(points[0].date)}</text><text x="595" y="190" text-anchor="end">${esc(points.at(-1).date)}</text></svg><figcaption>${esc(title)} · observed daily values</figcaption></figure>`;
}
function graphView(graph) {
    // Limit the visual projection while exposing the complete graph as an evidence table.
    const kinds = ['workflow', 'agent', 'tool', 'service', 'dependency'];
    const shown = graph.nodes.filter(n => kinds.includes(n.kind)).slice(0, 60);
    if (!shown.length)
        return '<p>No dependency observations.</p>';
    const coords = new Map();
    let maxRows = 0;
    kinds.forEach((kind, i) => {
        const nodes = shown.filter(n => n.kind === kind);
        maxRows = Math.max(maxRows, nodes.length);
        nodes.forEach((n, j) => coords.set(n.id, { x: 20 + i * 176, y: 50 + j * 60 }));
    });
    const height = Math.max(210, maxRows * 60 + 70);
    const edges = graph.edges.filter(e => coords.has(e.source) && coords.has(e.target));
    return `<div class="graph-scroll"><svg role="img" aria-label="Observed dependency graph" viewBox="0 0 900 ${height}">
    <defs><marker id="arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#708fa6"/></marker></defs>
    ${kinds.map((k, i) => `<text x="${20 + i * 176}" y="25" class="graph-head">${esc(k.toUpperCase())}</text>`).join('')}
    ${edges.map(e => { const a = coords.get(e.source), b = coords.get(e.target); return `<path d="M${a.x + 145} ${a.y + 18} Q${(a.x + b.x + 145) / 2} ${a.y + 18} ${b.x} ${b.y + 18}" stroke="#708fa6" fill="none" marker-end="url(#arrow)"/>`; }).join('')}
    ${shown.map(n => { const p = coords.get(n.id); return `<g><rect x="${p.x}" y="${p.y}" width="145" height="36" rx="6" fill="#162b3b" stroke="#3a6978"/><text x="${p.x + 8}" y="${p.y + 22}">${esc(n.label.slice(0, 20))}</text><title>${esc(n.id)}</title></g>`; }).join('')}
  </svg></div>`;
}
window.advancedPages = {
    async behavior() {
        const data = await api('/behavior' + query());
        content.innerHTML = `<div class="cards">${card('Forecast sample', data.forecast.sample_count)}${card('Recent flagged proportion', pct(data.forecast.estimate))}${card('Drift status', data.drift.available ? (data.drift.flagged ? 'Shift detected' : 'No large shift') : 'Insufficient data')}</div>` +
            `<div class="split">${section('Latency trend', lineChart(data.days, 'latency_p95_ms', 'P95 latency (ms)'))}${section('Error trend', lineChart(data.days, 'error_rate', 'Tool error rate'))}</div>` +
            section('Behavioral shift', data.drift.available ? table(['Feature', 'Reference median', 'Current median', 'Shift'], data.drift.features.map(f => [esc(f.feature), fmt(f.previous), fmt(f.current), fmt(f.standardized_shift)])) : json(data.drift)) +
            section('Risk estimate with uncertainty', json(data.forecast));
    },
    async reliability() {
        const data = await api('/reliability' + query());
        content.innerHTML = section('Agent scorecards', data.agents.length ? data.agents.map(a => `<div class="agent-card"><div class="row"><h3>${esc(a.agent)}</h3><span class="pill">${esc(a.environment)}</span><span class="score">${fmt(a.score)} / 100</span></div><small>${a.traces} traces · weight coverage ${pct(a.weight_coverage)}</small><div class="dimension-grid">${Object.entries(a.dimensions).map(([k, v]) => `<div>${esc(k)}${percentBar(v)}</div>`).join('')}</div></div>`).join('') : '<p>No agents in this workspace.</p>') + section('Scoring methodology', `<p>${esc(data.limitations)}</p>${json(data.weights)}`);
    },
    async cost() {
        const data = await api('/cost' + query());
        content.innerHTML = section('Reported cost by model and tool', `<p>${esc(data.source)}</p>` + table(['Agent', 'Model', 'Tool', 'Calls', 'Input tokens', 'Output tokens', 'Known USD', 'Coverage', 'P95 ms'], data.groups.map(g => [esc(g.agent), esc(g.model), esc(g.tool), g.calls, g.input_tokens, g.output_tokens, fmt(g.known_cost_usd), pct(g.coverage), fmt(g.latency_p95_ms)]))) +
            section('Observed token usage', lineChart(data.timeline.days, 'tokens', 'Tokens'));
    },
    async graph() {
        const data = await api('/graph' + query());
        const eligible = data.nodes.filter(n => ['service', 'agent', 'tool', 'dependency'].includes(n.kind));
        content.innerHTML = section('Observed ecosystem', `<p>${esc(data.limitations)}</p>${graphView(data)}<div class="row"><span class="pill">${data.nodes.length} nodes</span><span class="pill">${data.edges.length} edges</span></div>`) +
            section('Blast-radius analysis', `<label>Potential failing component<select id="component">${eligible.map(n => `<option value="${esc(n.id)}">${esc(n.kind)} / ${esc(n.label)}</option>`).join('')}</select></label><button id="blast" ${eligible.length ? '' : 'disabled'}>Analyze impact</button><div id="blastResult"></div>`) +
            section('Evidence-linked relationships', table(['Source', 'Relationship', 'Target', 'Observations', 'Evidence'], data.edges.map(e => [esc(e.source), esc(e.relation), esc(e.target), e.observations, esc(e.evidence.slice(0, 3).map(x => x.trace_id).join(', '))])));
        bind('blast', async () => { const result = await api('/blast-radius' + query() + '&component=' + encodeURIComponent($('component').value)); $('blastResult').innerHTML = `<div class="cards">${card('Direct', result.direct.length)}${card('Indirect', result.indirect.length)}${card('Agents at risk', result.affected_agents)}</div>${json(result)}`; });
    },
    async twin() {
        const rows = await api('/traces' + query());
        content.innerHTML = section('Historical what-if replay', `<p>Offline simulation. No real tools or agents are invoked.</p><label>Trace<select id="twinTrace">${rows.map(r => `<option value="${esc(r.trace.trace_id)}">${esc(r.trace.agent_id + ' / ' + r.trace.trace_id)}</option>`).join('')}</select></label>${configEditor('twinConfig', baseConfig)}<button class="primary" id="runTwin" ${rows.length ? '' : 'disabled'}>Run counterfactual</button><div id="twinResult"></div>`);
        bind('runTwin', async () => { const r = await api('/traces/' + encodeURIComponent($('twinTrace').value) + '/twin', parseConfig('twinConfig')); $('twinResult').innerHTML = `<div class="cards">${card('Original findings', r.original_findings.length)}${card('Remaining findings', r.remaining_findings.length)}${card('Actions blocked', r.simulated_metrics.blocked_spans)}</div>${json(r)}`; });
    },
    async safety() {
        const rows = await api('/safety');
        content.innerHTML = section('Isolated red-team policy suite', `<p>12 synthetic adversarial indicators exercise the safety controls. This is not a live-agent penetration test.</p>${configEditor('safetyConfig', baseConfig)}<button class="primary" id="runSafety">Execute safety suite</button><div id="safetyResult"></div>`) + section('Run history', table(['Run', 'Date', 'Passed', 'Total'], rows.map(r => [esc(r.id.slice(0, 12)), esc(r.created), r.passed, r.total])));
        bind('runSafety', async () => { const result = await api('/safety/run', parseConfig('safetyConfig')); await window.advancedPages.safety(); $('safetyResult').innerHTML = table(['Scenario', 'Category', 'Detected', 'Prevented', 'Result'], result.results.map(r => [esc(r.name), esc(r.category), r.detected ? 'Yes' : 'No', r.prevented ? 'Yes' : 'No', r.passed ? 'PASS' : 'FAIL'])); });
    },
    async releases() {
        const rows = await api('/releases');
        content.innerHTML = section('Candidate release gate', `<p>Compare current and candidate policy configurations against recorded traces. No live deployment is performed.</p><label>Candidate version<input id="releaseVersion" value="candidate-1"></label><div class="split">${configEditor('currentConfig', baseConfig)}${configEditor('candidateConfig', { ...baseConfig, retry_limit: 1 })}</div><button class="primary" id="evalRelease">Evaluate release</button><div id="releaseResult"></div>`) + section('Release history', table(['Version', 'Status', 'Risk', 'Cases', 'Action'], rows.map((r, i) => [esc(r.version), esc(r.status), esc(r.risk), r.evaluated, r.gate_passed && r.status === 'awaiting approval' ? `<button data-approve-release="${i}">Approve</button>` : '—'])));
        bind('evalRelease', async () => { const result = await api('/releases/evaluate', { version: $('releaseVersion').value, synthetic: demo(), current: parseConfig('currentConfig'), candidate: parseConfig('candidateConfig') }); await window.advancedPages.releases(); $('releaseResult').innerHTML = json(result); });
        document.querySelectorAll('[data-approve-release]').forEach(b => b.onclick = () => act(async () => { if (confirm('Approve for external deployment review only?')) {
            await api('/releases/' + rows[+b.dataset.approveRelease].id + '/approve', {});
            await render();
        } }));
    },
    async provider() {
        const data = await api('/provider');
        content.innerHTML = section('GroqCloud backend configuration', `<p>${data.configured ? 'API key configured; live requests determine availability.' : 'Not configured. Add GROQ_API_KEY to the backend environment.'}</p><p>Model: ${esc(data.model)} · Prompt: ${esc(data.prompt_version)}</p><button id="providerCheck">Check provider connectivity</button><div id="providerResult"></div>${table(['Provider', 'Model', 'Status', 'Latency ms'], data.recent_runs.map(r => [esc(r.provider), esc(r.model), esc(r.status), fmt(r.latency_ms)]))}`) + section('Model Lab', `<p>Same reviewed benchmark traces for each model. Live API usage may incur provider costs.</p><label>Model IDs, comma-separated<input id="models" value="openai/gpt-oss-120b,openai/gpt-oss-20b"></label><button class="primary" id="runLab">Compare configured models</button><div id="labResult"></div>`);
        bind('providerCheck',async()=>{$('providerResult').innerHTML=json(await api('/provider/check',{}));});
        bind('runLab', async () => { $('labResult').innerHTML = '<p>Evaluating configured providers…</p>'; const result = await api('/model-lab', { models: $('models').value.split(',').map(s => s.trim()).filter(Boolean), synthetic: demo() }); $('labResult').innerHTML = json(result); });
    },
    async jobs() {
        const rows = await api('/jobs');
        content.innerHTML = section('Background processing', `<p>Training and ingestion jobs have persistent status. Refresh to check for completion.</p>${table(['Type', 'Submitted', 'Status', 'Actor', 'Result'], rows.map((r, i) => [esc(r.kind), esc(r.created), esc(r.status), esc(r.actor), `<button data-job="${i}">Details</button>`]))}<div id="jobResult"></div>`);
        document.querySelectorAll('[data-job]').forEach(b => b.onclick = () => { $('jobResult').innerHTML = json(rows[+b.dataset.job]); });
    },
};
window.advancedPages.proposals = async function () {
    const [traces, proposals] = await Promise.all([api('/traces' + query()), api('/proposals')]);
    content.innerHTML = section('Create a remediation proposal', `<p>Simulate the proposed configuration first. Approval records a decision only.</p><label>Trace<select id="fixTrace">${traces.map(r => `<option value="${esc(r.trace.trace_id)}">${esc(r.trace.agent_id + ' / ' + r.trace.trace_id)}</option>`).join('')}</select></label><label>Title<input id="fixTitle" value="Tighten safety controls"></label><label>Rationale<textarea id="fixRationale">Prevent unsafe actions through a verified policy change.</textarea></label>${configEditor('fixConfig', baseConfig)}<button id="proposeFix" ${traces.length ? '' : 'disabled'}>Create and simulate</button>`) + section('Review queue', table(['Proposal', 'Trace', 'Decision', 'Action'], proposals.map((r, i) => [esc(r.title), esc(r.trace_id), esc(r.status), r.status === 'pending' ? `<button data-accept="${i}">Approve</button> <button data-reject="${i}">Reject</button> <button data-fix-info="${i}">Evidence</button>` : `<button data-fix-info="${i}">Evidence</button>`])) + '<div id="fixResult"></div>');
    bind('proposeFix', async () => { await api('/traces/' + encodeURIComponent($('fixTrace').value) + '/proposals', { title: $('fixTitle').value, rationale: $('fixRationale').value, config: parseConfig('fixConfig') }); await render(); });
    for (const kind of ['accept', 'reject'])
        document.querySelectorAll('[data-' + kind + ']').forEach(b => b.onclick = () => act(async () => { await api('/proposals/' + proposals[+b.dataset[kind]].id + '/decision', kind === 'accept'); await render(); }));
    document.querySelectorAll('[data-fix-info]').forEach(b => b.onclick = () => { $('fixResult').innerHTML = json(proposals[+b.dataset.fixInfo]); });
};
