'use strict';

const sections = {
    overview: {title: 'Overview', subtitle: 'Monitor reliability across your agent fleet.', pages: {}},
    incidents: {title: 'Incident Intelligence', subtitle: 'Investigate failures and inspect their evidence.', pages: {
        incidents: 'Incident & trace explorer', graph: 'Dependencies & blast radius', reliability: 'Agent reliability', cost: 'Cost & performance'
    }},
    copilot: {title: 'AI Copilot', subtitle: 'Ask questions about incidents, agent reliability, and policy replay.', pages: {}},
    learning: {title: 'Learning Center', subtitle: 'Track verified feedback and evaluate model candidates.', pages: {
        learning: 'Model registry', jobs: 'Training jobs', behavior: 'Behavior & drift'
    }},
    twin: {title: 'Safety & Simulation', subtitle: 'Replay recorded behavior and evaluate changes to policy.', pages: {
        twin: 'Digital twin', proposals: 'Remediation review', regressions: 'Regression tests', safety: 'Safety fixtures', releases: 'Release risk'
    }},
    provider: {title: 'Settings & Integrations', subtitle: 'Manage providers, telemetry, and the local workspace.', pages: {
        provider: 'Provider & Model Lab', ingest: 'Telemetry ingestion', settings: 'Workspace & system'
    }}
};
const primaryNav = document.querySelectorAll('aside nav button');
const conversations = new Map();
let renderQueue = Promise.resolve();
let healthChecked = false;

function tabs() {
    const primary = Object.keys(sections).find(key => key === page || page in sections[key].pages) || 'incidents';
    const section = sections[primary];
    for (const button of primaryNav) {
        const active = button.dataset.page === primary;
        button.classList.toggle('active', active);
        if (active) button.setAttribute('aria-current', 'page');
        else button.removeAttribute('aria-current');
        button.title = button.querySelector('.nav-text').textContent;
    }
    $('title').textContent = page === 'detail' ? 'Incident investigation' : section.title;
    $('subtitle').textContent = section.subtitle;
    $('sectionTabs').hidden = Object.keys(section.pages).length === 0;
    $('sectionTabs').innerHTML = Object.entries(section.pages).map(([key, label]) =>
        `<button data-go="${key}" ${key === page ? 'class="active" aria-current="page"' : ''}>${esc(label)}</button>`).join('');
    connectNavigation($('sectionTabs'));
}

function navigate(next, traceId = null) {
    const task = renderQueue.then(async () => {
        page = next;
        if (traceId) selected = traceId;
        document.body.classList.remove('mobile-open');
        $('mobileMenu').setAttribute('aria-expanded', 'false');
        note('');
        await render();
    });
    renderQueue = task.catch(() => {});
    return task;
}

function connectNavigation(target) {
    for (const button of target.querySelectorAll('[data-go]')) {
        button.onclick = () => act(() => navigate(button.dataset.go, button.dataset.trace));
    }
}

function severity(value) {
    const style = value === 'critical' || value === 'high' ? value : '';
    return `<span class="pill ${style}">${esc(value || 'Observed')}</span>`;
}

function traceLink(traceId, label) {
    return `<button data-go="detail" data-trace="${esc(traceId)}">${esc(label)}</button>`;
}

function overviewTrend(points) {
    if (!points.length) return '<p>No telemetry is available for this workspace.</p>';
    const days = points.slice(-30);
    const ceiling = Math.max(1, ...days.map(day => day.incidents));
    return `<div class="trend" aria-label="Flagged incidents by UTC date">${days.map((day, index) =>
        `<button data-day="${index}" aria-pressed="false" title="${esc(day.date)} · ${day.incidents} flagged" aria-label="${esc(day.date)}, ${day.incidents} flagged" style="height:${Math.max(3, day.incidents * 100 / ceiling)}%"></button>`).join('')}</div>
        <div class="trend-labels"><small>${esc(days[0].date)}</small><small id="dayDetail" aria-live="polite"></small><small>${esc(days.at(-1).date)}</small></div>`;
}

async function overview() {
    const data = await api('/analytics' + query());
    const life = data.learning;
    const mode = demo() ? 'Synthetic telemetry' : 'Operational telemetry';
    content.innerHTML = `
      <section class="card brief">
        <div class="brief-heading"><span class="brief-icon" aria-hidden="true">✧</span><div><h2>AI Operations Brief</h2><small>${mode} · Local analysis</small></div></div>
        <p id="briefSummary">${esc(data.brief)}</p>
        <div id="briefRefs" class="row" hidden></div>
        ${data.recommendation ? `<p><strong>Next action</strong> ${esc(data.recommendation)}</p>` : ''}
        <div class="row"><button class="primary" data-go="copilot">Ask AI Copilot</button>
        ${data.focus_trace_id ? traceLink(data.focus_trace_id, 'Investigate incident') : '<button data-go="ingest">Connect telemetry</button>'}
        <button data-go="twin">Run what-if simulation</button>${data.traces ? '<button id="generateBrief">Generate AI brief</button>' : ''}</div>
      </section>
      <div class="cards">
        ${card('Fleet reliability', data.reliability_score == null ? '—' : fmt(data.reliability_score) + '%')}
        ${card('Active incidents', fmt(data.active))}
        ${card('Critical incidents', fmt(data.critical))}
        ${card('Observed agents', fmt(data.agent_count))}
      </div>
      <div class="split overview-split">
        <section class="card"><h2>Incident detection trend</h2><p>${fmt(data.traces)} recorded executions · ${pct(data.tool_success_rate)} tool success</p>${overviewTrend(data.daily)}</section>
        <section class="card"><h2>Highest-risk agents</h2>${data.risks.map(agent => `<div class="risk-row"><span>${esc(agent.agent)}</span><strong>${fmt(agent.score)}%</strong><progress max="100" value="${agent.score}" aria-label="${esc(agent.agent)} reliability"></progress></div>`).join('') || '<p>Agent scores appear after the first traces arrive.</p>'}</section>
      </div>
      <section class="card"><h2>Recent investigations</h2>${data.recent.length ? table(['Agent', 'Category', 'Severity', 'Analysis', 'Review', 'Evidence'],
        data.recent.slice(0, 6).map(row => [esc(row.agent), esc(row.category), severity(row.severity), esc(row.provider), row.reviewed ? 'Reviewed' : 'Pending', traceLink(row.trace_id, row.reviewed ? 'Inspect' : 'Review incident')])) : '<p>Flagged traces will appear here as they are investigated.</p>'}</section>
      <div class="split">
        <section class="card"><h2>Learning progress</h2><p>${fmt(life.reviewed)} verified labels · ${fmt(life.models)} model versions</p><p>${life.production ? 'Production version ' + esc(life.production.slice(0, 10)) + ' · Holdout F1 ' + pct(life.production_macro_f1) : 'Awaiting model promotion'}</p><button data-go="learning">View learning progress</button></section>
        <section class="card"><h2>Verified remediation outcomes</h2><p>${fmt(life.worked)} worked · ${fmt(life.failed)} failed</p><h3>Recent activity</h3>${data.activity.length ? table(['Event', 'Time (UTC)'], data.activity.map(row => [esc(row.kind.replaceAll('_', ' ')), esc(row.created.slice(0, 16).replace('T', ' '))])) : '<p>Reviews and model changes will appear here.</p>'}</section>
      </div>
      <div class="split">
        <section class="card"><h2>Dependency health</h2>${data.dependencies.length ? table(['Service', 'Failed spans', 'Agents'],
            data.dependencies.map(row => [esc(row.service), fmt(row.failed_spans), fmt(row.agents)])) : '<p>Service dependencies appear when spans report them.</p>'}
            <button data-go="graph">View agent dependencies</button></section>
      </div>`;
    connectNavigation(content);
    if ($('generateBrief')) bind('generateBrief', async () => {
        const result = await api('/analytics/brief' + query(), {});
        $('briefSummary').textContent = result.summary;
        const refs = $('briefRefs');
        refs.hidden = false;
        refs.innerHTML = `<small>${esc(result.provider)} · ${esc(result.provider_status)}</small>` +
            result.trace_ids.map(id => traceLink(id, id)).join('');
        connectNavigation(refs);
    });
    const days = data.daily.slice(-30);
    const bars = content.querySelectorAll('[data-day]');
    function selectDay(index) {
        for (const button of bars) button.setAttribute('aria-pressed', String(Number(button.dataset.day) === index));
        const day = days[index];
        $('dayDetail').textContent = `${day.incidents} flagged · ${day.anomalies} anomalous · ${day.traces} executions`;
    }
    for (const button of bars) {
        button.onclick = () => selectDay(Number(button.dataset.day));
        button.onfocus = button.onclick;
    }
    if (days.length) selectDay(days.length - 1);
}

async function incidents() {
    const rows = await api('/traces' + query());
    content.innerHTML = `<section class="card"><h2>Trace history</h2>
      <div class="split"><label>Search agents, workflows, or trace IDs<input id="traceSearch" type="search"></label>
      <label>Show<select id="traceFilter"><option value="all">All executions</option><option value="flagged">Flagged incidents</option><option value="pending">Pending review</option><option value="critical">Critical incidents</option></select></label></div>
      <div id="traceRows"></div></section>`;
    function update() {
        const term = $('traceSearch').value.toLowerCase().trim();
        const filter = $('traceFilter').value;
        const matches = rows.filter(row => {
            const trace = row.trace;
            const text = [trace.agent_id, trace.workflow_id, trace.trace_id, ...row.findings.map(f => f.category)].join(' ').toLowerCase();
            const critical = row.findings.some(f => f.severity === 'critical');
            return text.includes(term) && (filter === 'all' || (filter === 'flagged' && row.incident) ||
                (filter === 'critical' && critical) || (filter === 'pending' && row.incident && !row.review));
        });
        $('traceRows').innerHTML = matches.length ? `<p>${matches.length} executions</p>` + table(
            ['Agent / workflow', 'Status', 'Anomaly', 'Review', 'Details'], matches.map(r => [
                esc(r.trace.agent_id) + '<br><small>' + esc(r.trace.workflow_id) + '</small>',
                severity(r.incident ? r.investigation.severity : 'Observed'),
                fmt(r.anomaly.score), esc(r.review?.label || (r.incident ? 'Pending' : '—')), traceLink(r.trace.trace_id, 'Inspect')
            ])) : '<p>No executions match the current filters.</p>';
        connectNavigation($('traceRows'));
    }
    $('traceSearch').oninput = update;
    $('traceFilter').onchange = update;
    update();
}

function investigationView(result) {
    const list = values => values?.length ? '<ul>' + values.map(value => '<li>' + esc(value) + '</li>').join('') + '</ul>' : '<p>None recorded.</p>';
    return `<div class="row">${severity(result.severity)}<small>${esc(result.provider)} · ${esc(result.model)}</small></div>
       <p>${esc(result.incident_summary)}</p><h3>Probable origin</h3><p>${esc(result.root_cause)}</p>
       <h3>Recommended actions</h3>${list(result.recommended_actions)}
       <details><summary>Confirmed findings</summary>${list(result.confirmed_facts)}</details>
       <details><summary>Hypotheses and uncertainties</summary>${list([...(result.hypotheses || []), ...(result.uncertainties || [])])}</details>
       <details><summary>Evidence span IDs</summary>${list(result.evidence)}</details>
       <details><summary>Regression test ideas</summary>${list(result.regression_tests)}</details>
       ${result.related_incidents?.length ? `<details><summary>Similar incidents and verified fixes</summary>
       ${result.related_incidents.map(item => `<div class="row">${traceLink(item.trace_id, item.agent)}<small>${pct(item.similarity)} similarity</small></div>${item.verified_remediation ? '<p>' + esc(item.verified_remediation) + '</p>' : ''}`).join('')}</details>` : ''}`;
}

function attachIncidentControls(record) {
    const review = record.review || {};
    $('outcome').value = review.outcome || 'unknown';
    if (!review.label && record.findings.length) $('label').value = record.findings[0].category;
    const verdicts = new Map((review.evidence || []).map(span => [span, 'confirmed']));
    for (const span of review.rejected_evidence || []) verdicts.set(span, 'rejected');
    $('review').insertAdjacentHTML('beforebegin', `
      <label>Recommendation decision<select id="recommendationDecision"><option>pending</option><option>accepted</option><option>rejected</option></select></label>
      <label>Did the issue recur?<select id="recurrence"><option value="">Unknown</option><option value="yes">Yes</option><option value="no">No</option></select></label>
      <details><summary>Validate evidence</summary>${record.trace.events.map(span => `<label>${esc(span.tool_name)} · ${esc(span.span_id)}
        <select data-evidence="${esc(span.span_id)}">${['unreviewed', 'confirmed', 'rejected'].map(value =>
            `<option ${verdicts.get(span.span_id) === value ? 'selected' : ''}>${value}</option>`).join('')}</select></label>`).join('')}</details>`);
    $('recommendationDecision').value = review.recommendation_decision || 'pending';
    $('recurrence').value = review.recurrence == null ? '' : review.recurrence ? 'yes' : 'no';
    const spans = [...record.trace.events].sort((left, right) => new Date(left.timestamp) - new Date(right.timestamp));
    const evidenceTable = content.querySelector('.split table');
    const byId = new Map(spans.map(span => [span.span_id, span]));
    evidenceTable.insertAdjacentHTML('beforebegin', '<h3>Incident timeline</h3>');
    evidenceTable.outerHTML = table(['Tool', 'UTC time', 'Parent tool', 'Status', 'Latency'],
        spans.map(span => [esc(span.tool_name), esc(span.timestamp.slice(11, 23)),
            esc(byId.get(span.parent_span_id)?.tool_name), esc(span.status), fmt(span.duration_ms) + ' ms']));
    $('simulate').insertAdjacentHTML('afterend', ' <button data-go="proposals">Review a remediation</button>');
    connectNavigation(content);
}

function reviewPayload() {
    const selections = [...content.querySelectorAll('[data-evidence]')];
    const spansFor = verdict => selections.filter(input => input.value === verdict).map(input => input.dataset.evidence);
    return {label: $('label').value, root_cause: $('cause').value, remediation: $('fix').value,
            outcome: $('outcome').value, recommendation_decision: $('recommendationDecision').value,
            recurrence: $('recurrence').value ? $('recurrence').value === 'yes' : null,
            evidence: spansFor('confirmed'), rejected_evidence: spansFor('rejected')};
}

function causalView(causal) {
    return causal.candidates.length ? causal.candidates.slice(0, 8).map(candidate =>
        `<details><summary>${esc(candidate.component)} · ${esc(candidate.agent)}</summary><p>${esc(candidate.hypothesis)}</p><p>${candidate.downstream_failures.length} downstream failures · ${candidate.upstream_failures.length} upstream failures</p><small>${esc(candidate.observed_at)} · ${esc(candidate.span_id)}</small></details>`).join('') : '<p>No failed spans were observed.</p>';
}

async function copilotPage() {
    const key = String(demo());
    const messages = conversations.get(key) || [];
    conversations.set(key, messages);
    const suggestions = ['Which incidents should I prioritize?', 'Show payment failures and their evidence', 'Which remediations worked?', 'What happens if we cap retries at two?'];
    content.innerHTML = `<section class="card"><h2>Ask about your workspace</h2>
      <div class="row">${suggestions.map((question, index) => `<button data-question="${index}">${esc(question)}</button>`).join('')}</div>
      <div id="conversation" aria-live="polite"></div>
      <label>Your question<textarea id="question" maxlength="1000" placeholder="What caused the recent payment failures?"></textarea></label>
      <div class="row"><button id="ask" class="primary">Ask AI Copilot</button><button id="clearChat">Clear conversation</button></div></section>`;
    const conversation = $('conversation');
    function showMessages() {
        conversation.innerHTML = messages.map(message => `<div class="message question">${esc(message.question)}</div>
          <div class="message"><small>${esc(message.result.mode)}</small><p>${esc(message.result.answer)}</p>
          ${message.result.matches?.length ? `<details><summary>Supporting records</summary><div class="row">${message.result.matches.map(item => traceLink(item.trace_id, item.agent + ' · ' + item.trace_id)).join('')}</div></details>` : ''}
          ${message.result.uncertainties?.map(text => `<small>${esc(text)}</small>`).join('<br>') || ''}</div>`).join('');
        connectNavigation(conversation);
    }
    showMessages();
    for (const button of content.querySelectorAll('[data-question]')) button.onclick = () => {
        $('question').value = suggestions[Number(button.dataset.question)];
        $('question').focus();
    };
    bind('clearChat', async () => { messages.length = 0; showMessages(); });
    bind('ask', async () => {
        const input = $('question');
        const question = input.value.trim();
        if (!question) { input.focus(); return; }
        const status = document.createElement('p');
        status.textContent = 'Searching workspace evidence…';
        conversation.append(status);
        try {
            const result = await api('/copilot', {
                question, synthetic: demo(),
                follow_up: messages.at(-1)?.question || null,
                trace_ids: messages.at(-1)?.result.trace_ids?.slice(0, 5) || [], stream: true,
            }, event => {
                if (event.event === 'evidence') status.textContent = `Found ${event.matches} matching records. Preparing the answer…`;
            });
            messages.push({question, result});
            if (messages.length > 20) messages.shift();
            input.value = '';
            showMessages();
        } finally { status.remove(); }
    });
}

async function settings() {
    const [health, ready] = await Promise.all([api('/health'), api('/ready')]);
    content.innerHTML = `<section class="card"><h2>System health</h2><p>API ${esc(health.version)} · Database ${esc(ready.status)}</p></section>
      <section class="card"><h2>Workspace data</h2><p>${demo() && demoAvailable ? 'Demo Workspace contains isolated synthetic traces, reviews, and models.' : 'This workspace holds operational data.'}</p>
      ${demo() && demoAvailable ? '<button id="regenerateDemo">Regenerate Demo Workspace</button>' : ''}</section>
      <section class="card"><h2>Telemetry and SDK</h2><p>Send structured traces to <code>/api/traces</code> or configure an OTLP HTTP exporter for <code>/v1/traces</code>. Use a bearer token when authentication is configured.</p><button data-go="ingest">Submit a trace</button></section>`;
    connectNavigation(content);
    if ($('regenerateDemo')) bind('regenerateDemo', async () => {
        if (!confirm('Regenerate synthetic traces and replace this demo workspace’s reviews, runs and model registry?')) return;
        const result = await api('/demo/workspace/regenerate', {});
        conversations.delete(String(true));
        note(`Regenerated ${result.created} synthetic traces.`);
    });
}

const workspacePages = {overview, incidents, copilot: copilotPage, settings};
async function initialize() {
    if (!healthChecked) {
        const health = await api('/health');
        demoAvailable = health.demo_enabled;
        const preference = sessionStorage.getItem('ia-demo');
        $('demoMode').checked = demoAvailable && preference !== 'false';
        $('demoMode').disabled = !demoAvailable;
        $('demoMode').closest('label').title = demoAvailable ? 'Switch between synthetic and operational data' : 'Demo mode is disabled on this server';
        healthChecked = true;
    }
    await navigate('overview');
}

for (const button of primaryNav) button.onclick = () => act(() => navigate(button.dataset.page));
$('demoMode').onchange = () => {
    sessionStorage.setItem('ia-demo', String(demo()));
    act(() => navigate(page === 'detail' ? 'incidents' : page));
};
bind('refresh', async () => { await (healthChecked ? navigate(page) : initialize()); });
bind('token', async () => {
    const value = prompt('API bearer token (stored in this browser session)', sessionStorage.getItem('ia-token') || '');
    if (value !== null) {
        sessionStorage.setItem('ia-token', value.trim());
        conversations.clear();
        await (healthChecked ? navigate('overview') : initialize());
    }
});
$('collapse').onclick = () => {
    const collapsed = document.body.classList.toggle('sidebar-collapsed');
    $('collapse').setAttribute('aria-expanded', String(!collapsed));
    $('collapse').textContent = collapsed ? 'Expand' : 'Collapse sidebar';
};
$('mobileMenu').onclick = () => {
    const open = document.body.classList.toggle('mobile-open');
    $('mobileMenu').setAttribute('aria-expanded', String(open));
};
initialize().catch(error => {
    content.innerHTML = `<div class="card"><h2>Cannot load the workspace</h2><p>${esc(error.message)}</p><button id="retry" class="primary">Try again</button></div>`;
    bind('retry', initialize);
});
