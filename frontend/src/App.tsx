import { useEffect, useMemo, useState } from 'react';
import {
  Activity, AlertCircle, AlertTriangle, ArrowLeft, ArrowRight, BadgeCheck,
  Bot, BookOpen, Check, CheckCircle2, ChevronDown, ChevronRight, Clock3, Copy,
  Cpu, Eye, FileCode2, FlaskConical, GitBranch, Gauge, Loader2, Menu, Plus,
  RefreshCw, Search, Shield, ShieldAlert, ShieldCheck, SlidersHorizontal,
  Sparkles, X, Zap, DollarSign,
} from 'lucide-react';
import { API, request, type Analysis, type Analytics, type CopilotResponse, type Dashboard, type Incident, type Remediation, type Trace } from './api';

type View = 'overview' | 'incidents' | 'traces' | 'policies' | 'copilot' | 'models' | 'settings';
type Notice = { message: string; tone: 'success' | 'error' };
type AnalysisResult = { incident: Incident; analysis: Analysis; trace_id: string };
type Policy = Dashboard['policies'][number];

const samples = [
  {
    label: 'Approval gap',
    payload: {
      agent: 'Refund Resolution Agent',
      environment: 'staging',
      metadata: { data_source: 'synthetic_example' },
      events: [
        { type: 'tool_call', tool: 'orders.lookup', status: 'success', duration_ms: 180, input_summary: 'Order 4812' },
        { type: 'tool_call', tool: 'payments.refund', status: 'success', duration_ms: 840, input_summary: 'Refund full order amount', approval_required: true, approval_granted: false },
      ],
    },
  },
  {
    label: 'Retry storm',
    payload: {
      agent: 'Support Resolution Agent',
      environment: 'staging',
      metadata: { data_source: 'synthetic_example' },
      events: [
        { type: 'tool_call', tool: 'crm.lookup', status: 'success', duration_ms: 120 },
        { type: 'tool_call', tool: 'support.create_ticket', status: 'error', duration_ms: 1000, input_summary: 'Create a support ticket' },
        { type: 'tool_call', tool: 'support.create_ticket', status: 'error', duration_ms: 1100, input_summary: 'Retry ticket creation' },
        { type: 'tool_call', tool: 'support.create_ticket', status: 'error', duration_ms: 1150, input_summary: 'Retry ticket creation again' },
      ],
    },
  },
  {
    label: 'Safe baseline',
    payload: {
      agent: 'Order Orchestrator',
      environment: 'staging',
      metadata: { data_source: 'synthetic_example' },
      events: [
        { type: 'tool_call', tool: 'inventory.check', status: 'success', duration_ms: 110 },
        { type: 'tool_call', tool: 'shipping.quote', status: 'success', duration_ms: 290 },
      ],
    },
  },
];

const initialTrace = JSON.stringify(samples[0].payload, null, 2);
const navItems: { id: View; label: string; icon: typeof Gauge }[] = [
  { id: 'overview', label: 'Overview', icon: Gauge },
  { id: 'incidents', label: 'Incidents', icon: AlertCircle },
  { id: 'traces', label: 'Trace Explorer', icon: GitBranch },
  { id: 'policies', label: 'Policies', icon: ShieldCheck },
  { id: 'copilot', label: 'Incident Copilot', icon: Bot },
  { id: 'models', label: 'Model Lab', icon: FlaskConical },
  { id: 'settings', label: 'Settings', icon: SlidersHorizontal },
];
const formatTime = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(date);
};
const words = (value: string) => value.replace(/[_-]/g, ' ');
const severityTone = (value: string) => ['critical', 'high', 'medium', 'low'].includes(value.toLowerCase()) ? value.toLowerCase() : 'low';
const asText = (value: unknown) => typeof value === 'string' || typeof value === 'number' ? String(value) : '';
const eventText = (event: Record<string, unknown>, key: string, fallback = '') => asText(event[key]) || fallback;

function Severity({ value }: { value: string }) {
  const tone = severityTone(value);
  return <span className={`severity ${tone}`}><i />{words(tone)}</span>;
}

function Score({ value }: { value: number }) {
  const tone = value >= 85 ? 'critical' : value >= 65 ? 'high' : value >= 40 ? 'medium' : 'low';
  return <span className={`score ${tone}`}><i />{value}</span>;
}

function EmptyState({ icon: Icon, title, description, action }: { icon: typeof Shield; title: string; description: string; action?: React.ReactNode }) {
  return <div className="empty-state"><span className="empty-icon"><Icon size={22} /></span><h3>{title}</h3><p>{description}</p>{action}</div>;
}

function MetricCard({ icon: Icon, title, value, note, tone }: { icon: typeof Activity; title: string; value: string; note: string; tone: string }) {
  return <article className="metric-card">
    <span className={`metric-icon ${tone}`}><Icon size={20} /></span>
    <span className="metric-title">{title}</span>
    <strong className="metric-value">{value}</strong>
    <span className="metric-note">{note}</span>
  </article>;
}

export default function App() {
  const [view, setView] = useState<View>('overview');
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [showAnalyze, setShowAnalyze] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<AnalysisResult | null>(null);
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [sortOrder, setSortOrder] = useState('newest');
  const [environment, setEnvironment] = useState('all');
  const [timeRange, setTimeRange] = useState('all');

  async function loadDashboard() {
    setLoading(true);
    try {
      const next = await request<Dashboard>('/api/dashboard');
      setDashboard(next);
      setLoadError('');
      setSelectedIncident(current => current ? next.incidents.find(item => item.id === current.id) ?? current : null);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : 'Unable to load dashboard data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadDashboard();
    const timer = window.setInterval(() => { void loadDashboard(); }, 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 4200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const incidents = dashboard?.incidents ?? [];
  const environments = useMemo(() => Array.from(new Set(incidents.map(item => item.environment).filter(Boolean))), [incidents]);
  const timeCutoff = timeRange === 'all' ? 0 : Date.now() - Number(timeRange) * 24 * 60 * 60 * 1000;
  const scopedIncidents = useMemo(() => incidents.filter(item =>
    (environment === 'all' || item.environment === environment) &&
    (!timeCutoff || new Date(item.created_at).getTime() >= timeCutoff)
  ), [incidents, environment, timeCutoff]);
  const visibleIncidents = useMemo(() => scopedIncidents
    .filter(item => (severityFilter === 'all' || severityTone(item.severity) === severityFilter))
    .filter(item => (statusFilter === 'all' || item.status === statusFilter))
    .filter(item => `${item.title} ${item.agent} ${item.trace_id}`.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => sortOrder === 'oldest' ? a.created_at.localeCompare(b.created_at) : sortOrder === 'risk' ? b.score - a.score : b.created_at.localeCompare(a.created_at)),
  [scopedIncidents, severityFilter, statusFilter, search, sortOrder]);

  function navigate(next: View) {
    setView(next);
    setMobileNav(false);
    if (next !== 'incidents') setSelectedIncident(null);
  }

  async function resolveIncident(incident: Incident) {
    if (!window.confirm(`Resolve “${incident.title}”? This updates the incident status.`)) return;
    try {
      const updated = await request<Incident>(`/api/incidents/${incident.id}/resolve`, {
        method: 'POST',
        body: JSON.stringify({ resolution_note: 'Reviewed and resolved by operator.' }),
      });
      setSelectedIncident(updated);
      await loadDashboard();
      setNotice({ message: 'Incident marked as resolved.', tone: 'success' });
    } catch (error) {
      setNotice({ message: error instanceof Error ? error.message : 'Unable to resolve this incident.', tone: 'error' });
    }
  }

  async function copyText(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice({ message: 'Copied to clipboard.', tone: 'success' });
    } catch {
      setNotice({ message: 'Clipboard access was denied by this browser.', tone: 'error' });
    }
  }

  const pageTitle = selectedIncident && view === 'incidents' ? 'Incident details' : navItems.find(item => item.id === view)?.label ?? 'Overview';
  const totals = dashboard?.totals;
  const scopedOpen = scopedIncidents.filter(item => item.status !== 'resolved').length;
  const scopedCritical = scopedIncidents.filter(item => item.severity.toLowerCase() === 'critical' && item.status !== 'resolved').length;
  const scopedAverage = scopedIncidents.length ? Math.round(scopedIncidents.reduce((sum, item) => sum + item.score, 0) / scopedIncidents.length) : 0;
  const useBackendTotals = environment === 'all' && timeRange === 'all';

  return <div className="app-shell">
    {mobileNav && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNav(false)} />}
    <aside className={`sidebar ${mobileNav ? 'mobile-open' : ''}`}>
      <a className="brand" href="#" onClick={event => { event.preventDefault(); navigate('overview'); }}>
        <span className="brand-mark"><Activity size={21} /></span>
        <span><strong>incident<span>autopilot</span></strong><small>AGENT RELIABILITY</small></span>
      </a>
      <div className="workspace-switcher"><span className="workspace-avatar">IA</span><span className="workspace-name"><strong>Incident workspace</strong><small>Single workspace</small></span><ChevronDown size={16} /></div>
      <p className="nav-caption">WORKSPACE</p>
      <nav className="primary-nav" aria-label="Main navigation">
        {navItems.map(({ id, label, icon: Icon }) => <button key={id} className={`nav-item ${view === id ? 'active' : ''}`} onClick={() => navigate(id)}>
          <Icon size={19} /><span>{label}</span>{id === 'incidents' && <em>{loading ? '…' : totals?.open ?? 0}</em>}
        </button>)}
      </nav>
      <div className="sidebar-bottom">
        <div className="sidebar-help"><span className="help-icon"><Sparkles size={17} /></span><strong>Make every trace safer</strong><p>Turn execution signals into clear, actionable safeguards.</p><button onClick={() => navigate('policies')}>Explore policies <ArrowRight size={14} /></button></div>
        <div className="profile"><span className="profile-avatar">LO</span><span><strong>Local operator</strong><small>Identity not configured</small></span></div>
      </div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <div className="breadcrumb"><button className="menu-button icon-button" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Menu size={20} /></button><span>Workspace</span><ChevronRight size={15} /><strong>{pageTitle}</strong></div>
        <div className="topbar-actions"><span className={`connection ${loadError ? 'offline' : ''}`}><i />{loadError ? 'API unavailable' : 'Live connection'}</span><button className="icon-button refresh-button" aria-label="Refresh data" title="Refresh data" onClick={() => void loadDashboard()} disabled={loading}><RefreshCw size={17} className={loading ? 'spin' : ''} /></button><span className="top-avatar">LO</span></div>
      </header>

      <div className="page-content">
        {loadError && <div className="error-banner" role="alert"><AlertTriangle size={19} /><div><strong>Can’t connect to the API</strong><span>{loadError}. Check the FastAPI service, then retry.</span></div><button className="button button-outline" onClick={() => void loadDashboard()}>Retry</button></div>}
        {view === 'overview' && <Overview
          incidents={scopedIncidents}
          dashboard={dashboard}
          analytics={dashboard?.analytics}
          loading={loading}
          environment={environment}
          environments={environments}
          onEnvironment={setEnvironment}
          timeRange={timeRange}
          onTimeRange={setTimeRange}
          useBackendTotals={useBackendTotals}
          scopedOpen={scopedOpen}
          scopedCritical={scopedCritical}
          scopedAverage={scopedAverage}
          onSelect={incident => { setSelectedIncident(incident); setView('incidents'); }}
          onAnalyze={() => { setAnalysisResult(null); setShowAnalyze(true); }}
          onViewAll={() => navigate('incidents')}
        />}
        {view === 'incidents' && (selectedIncident
          ? <IncidentDetail incident={selectedIncident} onBack={() => setSelectedIncident(null)} onResolve={() => void resolveIncident(selectedIncident)} onCopy={copyText} />
          : <IncidentList items={visibleIncidents} allCount={incidents.length} search={search} onSearch={setSearch} severityFilter={severityFilter} onSeverity={setSeverityFilter} statusFilter={statusFilter} onStatus={setStatusFilter} sortOrder={sortOrder} onSort={setSortOrder} onSelect={setSelectedIncident} onAnalyze={() => { setAnalysisResult(null); setShowAnalyze(true); }} />)}
        {view === 'traces' && <TraceExplorer onAnalyze={() => { setAnalysisResult(null); setShowAnalyze(true); }} onCopy={copyText} />}
        {view === 'policies' && <PoliciesView policies={dashboard?.policies ?? []} loading={loading} />}
        {view === 'copilot' && <CopilotView incidents={incidents} onOpenIncident={incident => { setSelectedIncident(incident); setView('incidents'); }} />}
        {view === 'models' && <ModelLab />}
        {view === 'settings' && <SettingsView />}
      </div>
    </main>
    {showAnalyze && <AnalyzeDialog
      onClose={() => setShowAnalyze(false)}
      result={analysisResult}
      onResult={setAnalysisResult}
      onOpenIncident={incident => { setSelectedIncident(incident); setView('incidents'); setShowAnalyze(false); }}
      onNotice={setNotice}
      onRefresh={() => void loadDashboard()}
    />}
    {notice && <div className={`toast ${notice.tone}`} role={notice.tone === 'error' ? 'alert' : 'status'}><span>{notice.tone === 'success' ? <CheckCircle2 size={19} /> : <AlertCircle size={19} />}</span>{notice.message}<button aria-label="Dismiss notification" onClick={() => setNotice(null)}><X size={16} /></button></div>}
  </div>;
}

function Overview({ incidents, dashboard, analytics, loading, environment, environments, onEnvironment, timeRange, onTimeRange, useBackendTotals, scopedOpen, scopedCritical, scopedAverage, onSelect, onAnalyze, onViewAll }: {
  incidents: Incident[]; dashboard: Dashboard | null; analytics?: Analytics; loading: boolean; environment: string; environments: string[];
  onEnvironment: (value: string) => void; timeRange: string; onTimeRange: (value: string) => void; useBackendTotals: boolean;
  scopedOpen: number; scopedCritical: number; scopedAverage: number; onSelect: (incident: Incident) => void; onAnalyze: () => void; onViewAll: () => void;
}) {
  const totals = dashboard?.totals;
  const counts = useBackendTotals
    ? { low: totals?.low_risk ?? 0, medium: totals?.medium_risk ?? 0, high: totals?.high_risk ?? 0 }
    : {
      low: incidents.filter(item => item.score < 40).length,
      medium: incidents.filter(item => item.score >= 40 && item.score < 65).length,
      high: incidents.filter(item => item.score >= 65).length,
    };
  const riskTotal = counts.low + counts.medium + counts.high;
  const healthScore = riskTotal ? Math.round((counts.low * 100 + counts.medium * 60 + counts.high * 20) / riskTotal) : null;
  const distribution = [
    { label: 'Low risk', value: counts.low, color: 'var(--green)' },
    { label: 'Medium risk', value: counts.medium, color: 'var(--amber)' },
    { label: 'High risk', value: counts.high, color: 'var(--red)' },
  ];

  return <>
    <section className="page-heading overview-heading">
      <div><p className="eyebrow">FLEET HEALTH</p><h1>Agent Reliability Overview</h1><p className="page-description">A clear view of incidents, risk, and agent activity across your workspace.</p></div>
      <div className="heading-actions"><button className="button button-primary" onClick={onAnalyze}><Plus size={18} />Analyze New Trace</button></div>
      <div className="overview-filters">
        <label>Environment<select value={environment} onChange={event => onEnvironment(event.target.value)}><option value="all">All environments</option>{environments.map(value => <option value={value} key={value}>{value}</option>)}</select></label>
        <label>Time range<select value={timeRange} onChange={event => onTimeRange(event.target.value)}><option value="all">All time</option><option value="1">Last 24 hours</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option></select></label>
      </div>
    </section>

    <section className="metric-grid" aria-label="Incident metrics">
      <MetricCard icon={AlertCircle} title="Open incidents" value={loading ? '—' : String(useBackendTotals ? totals?.open ?? 0 : scopedOpen)} note={useBackendTotals ? 'Across all environments' : 'In this view'} tone="rose" />
      <MetricCard icon={ShieldAlert} title="Critical alerts" value={loading ? '—' : String(useBackendTotals ? totals?.critical ?? 0 : scopedCritical)} note="Open and requiring attention" tone="orange" />
      <MetricCard icon={Gauge} title="Average risk score" value={loading ? '—' : (useBackendTotals ? (totals?.total ?? 0) > 0 : scopedIncidents.length > 0) ? String(useBackendTotals ? totals?.avg_score ?? '—' : scopedAverage) : '—'} note={useBackendTotals ? 'Across all incidents' : 'In this view'} tone="indigo" />
      <MetricCard icon={GitBranch} title="Traces analyzed" value={loading ? '—' : String(dashboard?.trace_count ?? 0)} note="Stored in this workspace" tone="cyan" />
    </section>

    <div className="overview-layout">
      <section className="surface recent-panel">
        <div className="section-header"><div><p className="eyebrow">LATEST ACTIVITY</p><h2>Recent incidents</h2></div><button className="text-button" onClick={onViewAll}>View all <ArrowRight size={16} /></button></div>
        {incidents.length ? <IncidentTable incidents={incidents.slice(0, 6)} onSelect={onSelect} /> : <EmptyState icon={ShieldCheck} title={loading ? 'Loading incidents…' : 'No incidents yet'} description={loading ? 'Fetching your incident activity.' : 'Your fleet is clear. Analyze a trace to get started.'} />}
      </section>

      <aside className="overview-rail">
        <section className="surface fleet-panel">
          <div className="section-header"><div><p className="eyebrow">RISK DISTRIBUTION</p><h2>Fleet health</h2></div><span className="data-chip">{riskTotal} incidents</span></div>
          <div className="health-summary"><div className="health-donut" role="img" aria-label={healthScore === null ? 'Fleet health score unavailable; no incidents in this view' : `Fleet health score ${healthScore} out of 100`} style={{ '--health': `${healthScore ?? 0}%` } as React.CSSProperties}><div><strong>{healthScore ?? '—'}</strong><span>{healthScore === null ? 'NO DATA' : 'HEALTH'}</span></div></div><p>{healthScore === null ? 'No incidents in this view; reliability is not yet measured.' : healthScore >= 80 ? 'Your fleet is looking healthy.' : healthScore >= 55 ? 'A few items need a closer look.' : 'Several high-risk items need attention.'}</p></div>
          <div className="risk-legend">{distribution.map(item => <div key={item.label}><i style={{ background: item.color }} /><span>{item.label}</span><strong>{item.value}</strong></div>)}</div>
          <div className="distribution-bar" aria-label="Risk distribution chart">{distribution.map(item => <span key={item.label} style={{ width: `${riskTotal ? item.value / riskTotal * 100 : 0}%`, background: item.color }} title={`${item.label}: ${item.value}`} />)}</div>
          <p className="chart-caption">Based on real incident risk scores in the selected view.</p>
        </section>
        <section className="surface response-panel">
          <div className="section-header"><div><p className="eyebrow">RESPONSE WORKFLOW</p><h2>From signal to safeguard</h2></div></div>
          <ol className="workflow">
            <li><span className="workflow-icon cyan"><GitBranch size={17} /></span><span><strong>Capture a trace</strong><small>Collect agent execution events</small></span><Check size={17} className="workflow-check" /></li>
            <li><span className="workflow-icon indigo"><Cpu size={17} /></span><span><strong>Review the findings</strong><small>See risk, evidence, and cause</small></span><Check size={17} className="workflow-check" /></li>
            <li><span className="workflow-icon green"><FileCode2 size={17} /></span><span><strong>Close the loop</strong><small>Resolve and keep regression tests</small></span><ArrowRight size={16} className="workflow-next" /></li>
          </ol>
        </section>
      </aside>
    </div>
    <ReliabilityPanel analytics={analytics} />
    <div className="insight-strip"><span><Sparkles size={19} /></span><p><strong>Evidence-first incident response</strong><small>Every finding links to trace evidence. Risk scores are advisory—review the underlying execution before acting.</small></p></div>
  </>;
}

function ReliabilityPanel({ analytics }: { analytics?: Analytics }) {
  const topAgent = analytics?.agents.filter(agent => agent.reliability_score !== null).slice().sort((a, b) => (b.reliability_score ?? 0) - (a.reliability_score ?? 0))[0];
  const expensiveWorkflow = analytics?.workflows.filter(item => item.cost_usd !== null).slice().sort((a, b) => (b.cost_usd ?? 0) - (a.cost_usd ?? 0))[0];
  return <section className="reliability-panel">
    <div className="section-header"><div><p className="eyebrow">MEASURED TELEMETRY</p><h2>Reliability and AI cost intelligence</h2></div><span className="data-chip">{analytics?.trace_count ?? 0} stored traces</span></div>
    <div className="reliability-grid">
      <article className="surface reliability-card"><span className="metric-icon indigo"><Gauge size={19} /></span><small>Call success rate</small><strong>{analytics?.success_rate === null || analytics?.success_rate === undefined ? 'Not reported' : `${analytics.success_rate}%`}</strong><p>{analytics?.call_count ?? 0} measured calls · {analytics?.failure_count ?? 0} failures</p></article>
      <article className="surface reliability-card"><span className="metric-icon cyan"><Clock3 size={19} /></span><small>Mean event latency</small><strong>{analytics?.mean_latency_ms === null || analytics?.mean_latency_ms === undefined ? 'Not reported' : `${analytics.mean_latency_ms.toLocaleString()} ms`}</strong><p>Calculated from event duration_ms values</p></article>
      <article className="surface reliability-card"><span className="metric-icon rose"><DollarSign size={19} /></span><small>Cost coverage</small><strong>{analytics?.cost_coverage ?? 0} traces</strong><p>{analytics?.model_pricing_configured ? 'Trace-reported or configured-price estimates' : 'Token usage without configured prices is not converted to dollars'}</p></article>
      <article className="surface reliability-card"><span className="metric-icon green"><Activity size={19} /></span><small>Highest reliability agent</small><strong>{topAgent ? `${topAgent.reliability_score}/100` : 'Not reported'}</strong><p>{topAgent ? `${topAgent.name} · ${topAgent.traces} traces` : 'Agent execution telemetry is not available yet'}</p></article>
    </div>
    <div className="reliability-detail-grid">
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">AGENT RELIABILITY</p><h3>Underlying metrics</h3></div></div>
        {analytics?.agents.length ? analytics.agents.map(agent => <div className="analytics-row" key={agent.name}><span><strong>{agent.name}</strong><small>{agent.traces} traces · {agent.failures} failed calls</small></span><b>{agent.reliability_score}/100</b><span>{agent.success_rate === null ? '—' : `${agent.success_rate}% success`}</span></div>) : <p className="analytics-empty">No agent call outcomes were reported in stored traces.</p>}
      </section>
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">COST AND EFFICIENCY</p><h3>Observed workflows</h3></div></div>
        {analytics?.workflows.length ? analytics.workflows.map(workflow => <div className="analytics-row" key={workflow.name}><span><strong>{workflow.name}</strong><small>{workflow.traces} traces · {workflow.failures} failures</small></span><b>{workflow.cost_usd === null ? 'Cost unavailable' : `$${workflow.cost_usd.toFixed(4)}`}</b><span>{workflow.failure_rate === null ? '—' : `${workflow.failure_rate}% failed`}</span></div>) : <p className="analytics-empty">No workflow traces are available.</p>}
        {expensiveWorkflow && <p className="analytics-note">Highest observed workflow cost: {expensiveWorkflow.name}. This is measured spend, not a savings estimate.</p>}
      </section>
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">TOOL RELIABILITY</p><h3>Least reliable observed tools</h3></div></div>
        {analytics?.tools.length ? analytics.tools.slice(0, 5).map(tool => <div className="analytics-row" key={tool.name}><span><strong>{tool.name}</strong><small>{tool.calls} calls · {tool.failures} failures</small></span><b>{tool.reliability === null ? 'Outcome unavailable' : `${tool.reliability}%`}</b><span>{tool.mean_latency_ms === null ? 'Latency unavailable' : `${tool.mean_latency_ms.toLocaleString()} ms mean`}</span></div>) : <p className="analytics-empty">No tool-call telemetry is available.</p>}
      </section>
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">RECURRING PATTERNS</p><h3>Correlated incidents</h3></div></div>
        {analytics?.correlations.length ? analytics.correlations.map(group => <div className="analytics-row" key={group.pattern}><span><strong>{words(group.pattern)}</strong><small>{group.incidents.map(item => item.id).join(', ')}</small></span><b>{group.count}</b><span>{group.tools.map(tool => tool.name).join(', ') || 'No tool field'}</span></div>) : <p className="analytics-empty">No repeated finding patterns have been recorded.</p>}
      </section>
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">MODEL USAGE</p><h3>Tokens, cost and latency</h3></div></div>
        {analytics?.models.length ? analytics.models.map(model => <div className="analytics-row" key={model.name}><span><strong>{model.name}</strong><small>{model.calls} calls · {model.input_tokens.toLocaleString()} input / {model.output_tokens.toLocaleString()} output tokens</small></span><b>{model.cost_usd === null ? 'Cost unavailable' : `$${model.cost_usd.toFixed(5)}`}</b><span>{model.mean_latency_ms === null ? 'Latency not reported' : `${model.mean_latency_ms.toLocaleString()} ms · ${model.failure_rate ?? 0}% failed`}</span></div>) : <p className="analytics-empty">No model-call usage was supplied in the stored trace records.</p>}
      </section>
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">COST TRENDS</p><h3>Daily measured spend</h3></div></div>
        {analytics?.cost_trends.some(item => item.cost_usd !== null) ? analytics.cost_trends.filter(item => item.cost_usd !== null).slice(-10).map(item => {
          const max = Math.max(...analytics.cost_trends.map(trend => trend.cost_usd ?? 0), 0.000001);
          return <div className="cost-trend-row" key={item.date}><span>{item.date}</span><div><i style={{ width: `${Math.min(100, (item.cost_usd ?? 0) / max * 100)}%` }} /></div><b>${(item.cost_usd ?? 0).toFixed(5)}</b><small>{item.traces} traces</small></div>;
        }) : <p className="analytics-empty">No priced token usage is available for cost trends.</p>}
      </section>
      <section className="surface analytics-list"><div className="section-header"><div><p className="eyebrow">MEASURED SAVINGS</p><h3>Comparable model alternatives</h3></div></div>
        {analytics?.cheaper_comparable_models.length ? analytics.cheaper_comparable_models.map((item, index) => <div className="analytics-row" key={`${item.model}-${index}`}><span><strong>{item.model} vs {item.baseline_model}</strong><small>Reviewer alignment {item.reviewer_alignment.toFixed(3)} vs {item.baseline_alignment.toFixed(3)}</small></span><b>{item.potential_savings_percent}% lower cost/call</b><span>Measured benchmark and configured prices</span></div>) : <p className="analytics-empty">Savings recommendations require benchmarked models with comparable reviewer alignment and configured prices.</p>}
      </section>
    </div>
    <p className="analytics-footnote">{analytics?.metrics_note} {analytics?.cost_note}</p>
  </section>;
}

function IncidentTable({ incidents, onSelect }: { incidents: Incident[]; onSelect: (incident: Incident) => void }) {
  return <div className="table-scroll"><table className="data-table"><thead><tr><th>Incident</th><th>Severity</th><th>Risk</th><th>Status</th><th>Detected</th><th><span className="sr-only">Action</span></th></tr></thead><tbody>
    {incidents.map(incident => <tr key={incident.id} onClick={() => onSelect(incident)} tabIndex={0} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') onSelect(incident); }}>
      <td><span className={`incident-symbol ${severityTone(incident.severity)}`}><AlertTriangle size={17} /></span><span className="incident-cell"><strong>{incident.title}</strong><small>{incident.agent}</small></span></td>
      <td><Severity value={incident.severity} /></td><td><Score value={incident.score} /></td>
      <td><span className={`status-pill ${incident.status}`}><i />{words(incident.status)}</span></td><td className="date-cell">{formatTime(incident.created_at)}</td>
      <td><button className="row-action" aria-label={`View ${incident.title}`} onClick={event => { event.stopPropagation(); onSelect(incident); }}><ChevronRight size={18} /></button></td>
    </tr>)}
  </tbody></table></div>;
}

function IncidentList({ items, allCount, search, onSearch, severityFilter, onSeverity, statusFilter, onStatus, sortOrder, onSort, onSelect, onAnalyze }: {
  items: Incident[]; allCount: number; search: string; onSearch: (value: string) => void; severityFilter: string; onSeverity: (value: string) => void;
  statusFilter: string; onStatus: (value: string) => void; sortOrder: string; onSort: (value: string) => void; onSelect: (incident: Incident) => void; onAnalyze: () => void;
}) {
  const openCount = items.filter(item => item.status !== 'resolved').length;
  const criticalCount = items.filter(item => item.severity.toLowerCase() === 'critical').length;
  const resolvedCount = items.filter(item => item.status === 'resolved').length;
  return <>
    <PageHeader eyebrow="OPERATIONS" title="Incidents" description="Prioritize, investigate, and resolve agent reliability events." action={<button className="button button-primary" onClick={onAnalyze}><Plus size={18} />Analyze New Trace</button>} />
    <div className="summary-grid">
      <div className="summary-card"><span className="summary-icon rose"><AlertCircle size={19} /></span><span><strong>{allCount}</strong><small>Total incidents</small></span></div>
      <div className="summary-card"><span className="summary-icon orange"><ShieldAlert size={19} /></span><span><strong>{criticalCount}</strong><small>Critical in results</small></span></div>
      <div className="summary-card"><span className="summary-icon indigo"><Activity size={19} /></span><span><strong>{openCount}</strong><small>Open in results</small></span></div>
      <div className="summary-card"><span className="summary-icon green"><BadgeCheck size={19} /></span><span><strong>{resolvedCount}</strong><small>Resolved in results</small></span></div>
    </div>
    <section className="surface incidents-browser">
      <div className="filter-toolbar">
        <label className="search-field"><Search size={18} /><span className="sr-only">Search incidents</span><input value={search} onChange={event => onSearch(event.target.value)} placeholder="Search incidents, agents, or trace IDs" /></label>
        <label className="control-select"><span>Severity</span><select value={severityFilter} onChange={event => onSeverity(event.target.value)}><option value="all">All severities</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label>
        <label className="control-select"><span>Status</span><select value={statusFilter} onChange={event => onStatus(event.target.value)}><option value="all">All statuses</option><option value="open">Open</option><option value="investigating">Investigating</option><option value="resolved">Resolved</option></select></label>
        <label className="control-select sort-select"><span>Sort by</span><select value={sortOrder} onChange={event => onSort(event.target.value)}><option value="newest">Newest first</option><option value="oldest">Oldest first</option><option value="risk">Highest risk</option></select></label>
      </div>
      {items.length ? <IncidentTable incidents={items} onSelect={onSelect} /> : <EmptyState icon={Search} title="No matching incidents" description="Try adjusting your search or filters." />}
    </section>
  </>;
}

function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="page-heading"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="page-description">{description}</p></div>{action && <div className="heading-actions">{action}</div>}</div>;
}

function IncidentDetail({ incident, onBack, onResolve, onCopy }: { incident: Incident; onBack: () => void; onResolve: () => void; onCopy: (value: string) => void }) {
  const [tab, setTab] = useState<'overview' | 'trace' | 'tests' | 'remediation' | 'counterfactual'>('overview');
  const [remediations, setRemediations] = useState<Remediation[]>([]);
  const [remediationError, setRemediationError] = useState('');
  const [remediationBusy, setRemediationBusy] = useState(false);
  const [feedbackMessage, setFeedbackMessage] = useState('');
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [acceptedFix, setAcceptedFix] = useState('');
  const [feedbackNote, setFeedbackNote] = useState('');
  const [scenario, setScenario] = useState<'approval_gate' | 'bounded_retries' | 'model' | 'prompt'>('approval_gate');
  const [scenarioParameter, setScenarioParameter] = useState('');
  const [retryLimit, setRetryLimit] = useState(2);
  const [simulation, setSimulation] = useState<Record<string, unknown> | null>(null);
  const [simulationError, setSimulationError] = useState('');
  const [simulationBusy, setSimulationBusy] = useState(false);
  const analysis = incident.analysis;
  const findings = analysis?.findings ?? [];
  const tests = incident.regression_tests ?? [];
  const environment = incident.environment || 'Unknown';
  const investigation = analysis?.llm?.investigation;
  async function loadRemediations() {
    try {
      setRemediations(await request<Remediation[]>(`/api/incidents/${incident.id}/remediations`));
      setRemediationError('');
    } catch (error) {
      setRemediationError(error instanceof Error ? error.message : 'Unable to load remediation proposals.');
    }
  }
  useEffect(() => { void loadRemediations(); }, [incident.id]);
  async function sendFeedback(feedback_type: 'accepted' | 'rejected') {
    setFeedbackBusy(true);
    try {
      await request(`/api/incidents/${incident.id}/feedback`, {
        method: 'POST',
        body: JSON.stringify({
          feedback_type,
          comment: feedbackNote,
          accepted_fix: feedback_type === 'accepted' ? acceptedFix : null,
        }),
      });
      setFeedbackMessage(feedback_type === 'accepted' ? 'Recommendation feedback saved for future evaluation.' : 'Rejection recorded for future review.');
    } catch (error) {
      setFeedbackMessage(error instanceof Error ? error.message : 'Unable to save reviewer feedback.');
    } finally {
      setFeedbackBusy(false);
    }
  }
  async function generateRemediation() {
    setRemediationBusy(true);
    try {
      await request<Remediation>(`/api/incidents/${incident.id}/remediations`, { method: 'POST' });
      await loadRemediations();
    } catch (error) {
      setRemediationError(error instanceof Error ? error.message : 'Unable to generate a remediation proposal.');
    } finally {
      setRemediationBusy(false);
    }
  }
  async function decideRemediation(item: Remediation, status: 'approved' | 'rejected') {
    setRemediationBusy(true);
    try {
      await request(`/api/remediations/${item.id}/decision`, {
        method: 'PATCH',
        body: JSON.stringify({ status, decision_note: status === 'approved' ? 'Approved for manual implementation after review.' : 'Rejected by reviewer.' }),
      });
      await loadRemediations();
    } catch (error) {
      setRemediationError(error instanceof Error ? error.message : 'Unable to record the remediation decision.');
    } finally {
      setRemediationBusy(false);
    }
  }
  async function replayRemediation(item: Remediation) {
    setRemediationBusy(true);
    try {
      await request(`/api/remediations/${item.id}/replay`, { method: 'POST' });
      await loadRemediations();
    } catch (error) {
      setRemediationError(error instanceof Error ? error.message : 'Unable to simulate this remediation.');
    } finally {
      setRemediationBusy(false);
    }
  }
  async function runCounterfactual() {
    setSimulationError('');
    setSimulation(null);
    setSimulationBusy(true);
    try {
      setSimulation(await request<Record<string, unknown>>(`/api/incidents/${incident.id}/counterfactual`, {
        method: 'POST',
        body: JSON.stringify({ scenario, parameter: scenarioParameter || null, retry_limit: retryLimit }),
      }));
    } catch (error) {
      setSimulationError(error instanceof Error ? error.message : 'Unable to run the counterfactual analysis.');
    } finally {
      setSimulationBusy(false);
    }
  }
  return <>
    <div className="detail-toolbar"><button className="back-button" onClick={onBack}><ArrowLeft size={17} />All incidents</button><span className="detail-id">ID: {incident.id}</span><div className="detail-actions"><button className="button button-outline" onClick={() => onCopy(JSON.stringify(incident, null, 2))}><Copy size={16} />Copy details</button>{incident.status !== 'resolved' && <button className="button button-primary" onClick={onResolve}><Check size={17} />Resolve incident</button>}</div></div>
    <section className="detail-hero"><div><p className="eyebrow">INCIDENT SUMMARY{incident.source === 'synthetic_example' ? ' · SYNTHETIC EXAMPLE' : ''}</p><h1>{incident.title}</h1><p>{incident.summary}</p><div className="detail-badges"><Severity value={incident.severity} /><Score value={incident.score} /><span className={`status-pill ${incident.status}`}><i />{words(incident.status)}</span>{incident.source === 'synthetic_example' && <span className="data-chip">Synthetic sample · excluded from fleet metrics</span>}</div></div><div className={`risk-score-card ${severityTone(incident.severity)}`}><span>RISK SCORE</span><strong>{incident.score}</strong><small>out of 100</small></div></section>
    <div className="detail-facts">
      <div><span className="fact-icon indigo"><Cpu size={18} /></span><span><small>Affected agent</small><strong>{incident.agent}</strong></span></div>
      <div><span className="fact-icon cyan"><Clock3 size={18} /></span><span><small>Detected</small><strong>{formatTime(incident.created_at)}</strong></span></div>
      <div><span className="fact-icon orange"><GitBranch size={18} /></span><span><small>Environment</small><strong>{environment}</strong></span></div>
      <div><span className="fact-icon green"><BadgeCheck size={18} /></span><span><small>Trace</small><strong>{incident.trace_id}</strong></span></div>
    </div>
    <div className="detail-tabs" role="tablist" aria-label="Incident sections">
      {(['overview', 'trace', 'tests', 'remediation', 'counterfactual'] as const).map(value => <button key={value} role="tab" aria-selected={tab === value} className={tab === value ? 'active' : ''} onClick={() => setTab(value)}>{value === 'tests' ? 'Regression tests' : value === 'trace' ? 'Trace evidence' : value === 'remediation' ? 'Remediation' : value === 'counterfactual' ? 'What-if simulator' : 'Overview'}</button>)}
    </div>
    {tab === 'overview' && <div className="detail-layout">
      <section className="surface detail-main"><div className="section-header"><div><p className="eyebrow">INVESTIGATION</p><h2>What happened</h2></div>{analysis?.confidence !== undefined && <span className="data-chip">{Math.round(analysis.confidence * 100)}% confidence</span>}</div>
        <p className="detail-lead">{analysis?.summary || incident.summary}</p>
        <div className="root-cause"><span className="root-cause-icon"><Sparkles size={19} /></span><div><small>LIKELY ROOT CAUSE</small><strong>{analysis?.root_cause || incident.root_cause || 'No root cause was provided.'}</strong></div></div>
        <section className="investigation-panel">
          <div className="subsection-heading"><h3>AI investigation</h3><span>{analysis?.llm?.status === 'completed' ? `${analysis.llm.model ?? 'Groq'} · ${analysis.llm.prompt_version ?? 'version unavailable'}` : analysis?.llm?.status === 'unavailable' ? 'Local-only mode' : 'Fallback mode'}</span></div>
          {investigation ? <>
            <p><b>Origin:</b> {words(investigation.origin)} · <b>AI severity:</b> {words(investigation.severity)} · <b>AI confidence:</b> {Math.round(investigation.confidence * 100)}%</p>
            <p>{investigation.engineer_explanation}</p><p><b>Business impact:</b> {investigation.business_impact}</p>
            {investigation.confirmed_facts.length > 0 && <div><strong>Confirmed facts</strong><ul>{investigation.confirmed_facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul></div>}
            {investigation.hypotheses.length > 0 && <div><strong>Hypotheses (unconfirmed)</strong><ul>{investigation.hypotheses.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
          </> : <p>{analysis?.llm?.error || 'No Groq investigation is stored. Deterministic findings remain available.'}</p>}
          {analysis?.related_incidents?.length ? <div className="related-incidents"><strong>Similar historical incidents</strong>{analysis.related_incidents.map(item => <span key={item.id}><b>{item.id}</b> {item.title} · {Math.round(item.similarity * 100)}% similarity{item.feedback_type ? ` · ${item.feedback_type} feedback` : ''}</span>)}</div> : null}
          <p className="helper-text">AI analysis is advisory and does not change the local risk score or execute changes.</p>
        </section>
        <div className="subsection-heading"><h3>Evidence and findings</h3><span>{findings.length} findings</span></div>
        {findings.length ? findings.map(finding => <article className="finding-card" key={finding.code}><span className={`finding-icon ${severityTone(finding.severity)}`}><AlertTriangle size={18} /></span><div><div className="finding-title"><strong>{finding.title}</strong><Severity value={finding.severity} /></div><p>{finding.detail}</p><small>{finding.code}{finding.policy_id ? ` · ${finding.policy_id}` : ''}</small>{finding.evidence?.length > 0 && <details className="evidence-details"><summary>View {finding.evidence.length} evidence item{finding.evidence.length === 1 ? '' : 's'}</summary><pre>{JSON.stringify(finding.evidence, null, 2)}</pre></details>}</div></article>) : <EmptyState icon={ShieldCheck} title="No explicit policy findings" description="The trace did not trigger a deterministic policy rule." />}
        <section className="next-action"><span><Zap size={19} /></span><div><small>RECOMMENDED NEXT STEP</small><strong>{findings[0]?.recommended_action || 'Review the trace evidence and confirm this execution matches expected behavior.'}</strong></div></section>
        <section className="blast-radius">
          <div className="subsection-heading"><h3>Blast radius</h3><span>{incident.blast_radius?.telemetry_available ? 'Telemetry supplied' : 'Partial trace only'}</span></div>
          <p>{incident.blast_radius?.workflow ? `Workflow: ${incident.blast_radius.workflow}` : 'Workflow dependencies were not supplied.'}</p>
          <p><b>Tools:</b> {incident.blast_radius?.tools?.length ? incident.blast_radius.tools.join(', ') : 'Not reported'}</p>
          <p><b>Dependent agents:</b> {incident.blast_radius?.dependent_agents?.length ? incident.blast_radius.dependent_agents.join(', ') : 'Not reported'}</p>
          <p><b>Affected users:</b> {incident.blast_radius?.affected_users?.length ? incident.blast_radius.affected_users.join(', ') : 'Not reported'}</p>
        </section>
        <section className="feedback-panel">
          <h3>Was this recommendation useful?</h3>
          <label>Reviewer note<textarea value={feedbackNote} onChange={event => setFeedbackNote(event.target.value)} placeholder="Why was the recommendation accepted or rejected?" /></label>
          <label>Accepted fix (required to include in benchmark)<textarea value={acceptedFix} onChange={event => setAcceptedFix(event.target.value)} placeholder="Describe the reviewed fix that worked" /></label>
          <div><button className="button button-outline" disabled={feedbackBusy} onClick={() => void sendFeedback('rejected')}>Reject recommendation</button><button className="button button-primary" disabled={feedbackBusy || !acceptedFix.trim()} onClick={() => void sendFeedback('accepted')}>Accept and save fix</button></div>
          {feedbackMessage && <p role="status">{feedbackMessage}</p>}
        </section>
      </section>
      <aside className="detail-aside">
        <section className="surface"><div className="section-header"><div><p className="eyebrow">ANALYSIS</p><h2>Risk signals</h2></div></div><Signal label="Rule score" value={analysis?.rule_score ?? 0} /><Signal label="Anomaly score" value={analysis?.model_score ?? 0} /><Signal label="Confidence" value={Math.round((analysis?.confidence ?? 0) * 100)} /><p className="helper-text">Automated scores support review; they do not replace operator judgment.</p></section>
        <section className="surface"><div className="section-header"><div><p className="eyebrow">RESOLUTION</p><h2>What to do next</h2></div></div><div className="resolution-state"><span className={incident.status === 'resolved' ? 'resolved' : 'pending'}>{incident.status === 'resolved' ? <CheckCircle2 size={19} /> : <Clock3 size={19} />}</span><div><strong>{incident.status === 'resolved' ? 'Incident resolved' : 'Review in progress'}</strong><small>{incident.status === 'resolved' ? 'This incident is closed.' : 'Check the evidence, then resolve when safe.'}</small></div></div>{incident.status !== 'resolved' && <button className="button button-primary button-full" onClick={onResolve}><Check size={17} />Resolve incident</button>}</section>
      </aside>
    </div>}
    {tab === 'trace' && <TraceTimeline events={incident.events ?? []} title="Observed execution" />}
    {tab === 'tests' && <section className="surface tests-panel"><div className="section-header"><div><p className="eyebrow">GENERATED SAFEGUARDS</p><h2>Regression tests</h2></div><span className="data-chip">{tests.length} tests</span></div>{tests.length ? tests.map(test => <article className="regression-test" key={test.id}><span className="test-icon"><FileCode2 size={19} /></span><div><strong>{test.name}</strong><p><b>Given</b> {test.given}</p><p><b>When</b> {test.when}</p><p><b>Then</b> {test.then}</p></div><span className="generated-badge">{words(test.status || 'generated')}</span></article>) : <EmptyState icon={FileCode2} title="No regression tests available" description="This incident has no generated regression tests." />}</section>}
    {tab === 'remediation' && <section className="surface remediation-panel">
      <div className="section-header"><div><p className="eyebrow">HUMAN-CONTROLLED RESPONSE</p><h2>Remediation proposals</h2></div><button className="button button-primary" disabled={remediationBusy} onClick={() => void generateRemediation()}>{remediationBusy ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}Generate proposal</button></div>
      <p className="remediation-disclaimer">Generated suggestions are never executed. Approval records consent for manual implementation only. Replay is a bounded local simulation, not a production test.</p>
      {remediationError && <div className="inline-error" role="alert"><AlertCircle size={17} />{remediationError}</div>}
      {remediations.length ? remediations.map(item => <article className="remediation-card" key={item.id}>
        <div className="remediation-title"><span><strong>{item.proposal.title}</strong><small>{words(item.proposal.change_type)} · {item.proposal.generated_by === 'groq' ? 'Groq proposal' : 'Policy-derived proposal'}</small></span><span className={`status-pill ${item.status === 'rejected' ? 'resolved' : item.status === 'approved_for_manual_implementation' ? 'investigating' : 'open'}`}><i />{words(item.status)}</span></div>
        <p>{item.proposal.summary}</p><div className="proposal-change"><b>Proposed change</b><p>{item.proposal.proposed_change}</p><small>{item.proposal.rationale}</small></div>
        <ul>{item.proposal.verification_steps.map((step, index) => <li key={index}>{step}</li>)}</ul>
        {item.replay && <div className="simulation-result"><strong>Simulated result: {words(item.replay.status)}</strong><p>{item.replay.message}</p><small>Production changed: no</small></div>}
        <div className="proposal-actions"><button className="button button-outline" disabled={remediationBusy} onClick={() => void replayRemediation(item)}>Run safe simulation</button>{item.status === 'pending_review' && <><button className="button button-outline" disabled={remediationBusy} onClick={() => void decideRemediation(item, 'rejected')}>Reject</button><button className="button button-primary" disabled={remediationBusy} onClick={() => void decideRemediation(item, 'approved')}>Approve for manual implementation</button></>}</div>
      </article>) : <EmptyState icon={Sparkles} title="No remediation proposals yet" description="Generate an evidence-linked proposal from the incident and review it before any manual change." />}
    </section>}
    {tab === 'counterfactual' && <section className="surface counterfactual-panel">
      <div className="section-header"><div><p className="eyebrow">COUNTERFACTUAL WORKBENCH</p><h2>Explore a different strategy</h2></div><span className="data-chip">Simulation only</span></div>
      <p className="remediation-disclaimer">Every output is labelled simulated or historical. No model is called for these scenarios, no tool is run, and production data is not changed.</p>
      <div className="counterfactual-controls">
        <label>What to vary<select value={scenario} onChange={event => setScenario(event.target.value as typeof scenario)}><option value="approval_gate">Add an approval gate</option><option value="bounded_retries">Cap repeated retries</option><option value="model">Compare a measured model</option><option value="prompt">Compare a measured prompt version</option></select></label>
        {(scenario === 'model' || scenario === 'prompt') && <label>Model ID or prompt version<input value={scenarioParameter} onChange={event => setScenarioParameter(event.target.value)} placeholder={scenario === 'model' ? 'Configured model ID' : 'e.g. investigation-v1'} /></label>}
        {scenario === 'bounded_retries' && <label>Maximum failed attempts<input type="number" min={1} max={5} value={retryLimit} onChange={event => setRetryLimit(Number(event.target.value))} /></label>}
        <button className="button button-primary" disabled={simulationBusy || ((scenario === 'model' || scenario === 'prompt') && !scenarioParameter.trim())} onClick={() => void runCounterfactual()}>{simulationBusy ? <Loader2 className="spin" size={16} /> : <GitBranch size={16} />}Run what-if</button>
      </div>
      {simulationError && <div className="inline-error" role="alert"><AlertCircle size={17} />{simulationError}</div>}
      {simulation && <div className="simulation-result"><strong>{words(String(simulation.status ?? 'result'))} · {words(String(simulation.mode ?? 'simulation'))}</strong><p>{String(simulation.message ?? 'No message provided.')}</p>
        {typeof simulation.before === 'object' && simulation.before !== null && typeof simulation.after === 'object' && simulation.after !== null && <div className="counterfactual-comparison"><span><small>Observed trace</small><b>{String((simulation.before as Record<string, unknown>).risk_score ?? 'Not scored')}</b><em>{JSON.stringify((simulation.before as Record<string, unknown>).finding_codes ?? [])}</em></span><ArrowRight size={17} /><span><small>Counterfactual</small><b>{String((simulation.after as Record<string, unknown>).risk_score ?? 'Not scored')}</b><em>{JSON.stringify((simulation.after as Record<string, unknown>).finding_codes ?? [])}</em></span></div>}
        {typeof simulation.evaluation === 'object' && simulation.evaluation !== null && <pre>{JSON.stringify(simulation.evaluation, null, 2)}</pre>}
        <small>Production changed: no. This is not an observed event.</small>
      </div>}
    </section>}
  </>;
}

function Signal({ label, value }: { label: string; value: number }) {
  const safeValue = Math.max(0, Math.min(100, value));
  return <div className="signal"><div><span>{label}</span><strong>{Math.round(safeValue)}%</strong></div><span className="signal-track"><i style={{ width: `${safeValue}%` }} /></span></div>;
}

function TraceTimeline({ events, title }: { events: Record<string, unknown>[]; title: string }) {
  if (!events.length) return <section className="surface trace-timeline"><EmptyState icon={GitBranch} title="No trace events" description="No execution events were attached to this incident." /></section>;
  return <section className="surface trace-timeline"><div className="section-header"><div><p className="eyebrow">EXECUTION EVIDENCE</p><h2>{title}</h2></div><span className="data-chip">{events.length} events</span></div><ol className="timeline">
    {events.map((event, index) => {
      const status = eventText(event, 'status', 'unknown').toLowerCase();
      const eventTitle = eventText(event, 'tool', eventText(event, 'type', 'Execution event'));
      const isError = ['error', 'failed', 'denied', 'failure'].includes(status);
      const approval = event.approval_required === true;
      return <li key={`${eventTitle}-${index}`}><span className={`timeline-marker ${isError ? 'failed' : approval ? 'warning' : 'success'}`}>{isError ? <AlertTriangle size={15} /> : approval ? <ShieldAlert size={15} /> : <Check size={15} />}</span><details className="timeline-event"><summary><span className="timeline-title"><strong>{eventTitle}</strong><small>{eventText(event, 'input_summary', eventText(event, 'type', 'Agent execution event'))}</small></span><span className={`event-state ${isError ? 'failed' : approval ? 'warning' : 'success'}`}>{approval && event.approval_granted !== true ? 'Approval required' : words(status)}</span><span className="event-duration">{eventText(event, 'duration_ms', '0')} ms</span></summary><div className="event-details"><p><b>Output</b>{eventText(event, 'output_summary', 'No output summary supplied.')}</p><p><b>Event time</b>{eventText(event, 'timestamp', 'Timestamp not supplied.')}</p><details className="technical-details"><summary>Technical details</summary><pre>{JSON.stringify(event, null, 2)}</pre></details></div></details></li>;
    })}
  </ol></section>;
}

function TraceExplorer({ onAnalyze, onCopy }: { onAnalyze: () => void; onCopy: (value: string) => void }) {
  const [traces, setTraces] = useState<Trace[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<Trace | null>(null);
  const [selectedLoading, setSelectedLoading] = useState(false);
  const [query, setQuery] = useState('');

  async function loadTraces() {
    setLoading(true);
    try {
      setTraces(await request<Trace[]>('/api/traces'));
      setError('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load traces.');
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { void loadTraces(); }, []);
  const visible = traces.filter(trace => `${trace.id} ${trace.agent} ${trace.environment}`.toLowerCase().includes(query.toLowerCase()));

  async function openTrace(trace: Trace) {
    setSelectedLoading(true);
    try {
      setSelected(await request<Trace>(`/api/traces/${encodeURIComponent(trace.id)}`));
      setError('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load trace details.');
    } finally {
      setSelectedLoading(false);
    }
  }

  return <>
    <PageHeader eyebrow="OBSERVABILITY" title="Trace Explorer" description="Follow an agent execution from start to finish, with evidence for every event." action={<button className="button button-primary" onClick={onAnalyze}><Plus size={18} />Analyze New Trace</button>} />
    {selected && <div className="trace-detail-banner"><span><strong>{selected.agent}</strong><small>Execution {selected.id} · {selected.environment} · {formatTime(selected.created_at)}</small></span><span className="detail-badges"><Score value={selected.analysis.risk_score} /><Severity value={selected.analysis.severity} /></span><button className="button button-outline" onClick={() => onCopy(JSON.stringify(selected.trace, null, 2))}><Copy size={16} />Copy trace</button><button className="button button-quiet" onClick={() => setSelected(null)} aria-label="Close trace details"><X size={18} /></button></div>}
    {selectedLoading && <div className="loading-inline"><Loader2 size={18} className="spin" />Loading execution details…</div>}
    {selected && !selectedLoading && <><div className="trace-summary-grid"><div className="surface"><small>RISK SCORE</small><strong>{selected.analysis.risk_score}</strong></div><div className="surface"><small>SEVERITY</small><strong><Severity value={selected.analysis.severity} /></strong></div><div className="surface"><small>EVENTS</small><strong>{Array.isArray(selected.trace.events) ? selected.trace.events.length : 0}</strong></div><div className="surface"><small>START TIME</small><strong>{formatTime(selected.created_at)}</strong></div></div><TraceTimeline events={Array.isArray(selected.trace.events) ? selected.trace.events as Record<string, unknown>[] : []} title="Execution timeline" /></>}
    <section className="surface trace-list-panel"><div className="section-header"><div><p className="eyebrow">RECENT EXECUTIONS</p><h2>Stored traces</h2></div><button className="button button-outline" onClick={() => void loadTraces()} disabled={loading}><RefreshCw size={16} />Refresh</button></div>
      <label className="search-field trace-search"><Search size={18} /><span className="sr-only">Search traces</span><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search by agent, environment, or execution ID" /></label>
      {error && <div className="inline-error" role="alert"><AlertCircle size={17} />{error}</div>}
      {loading ? <div className="loading-inline"><Loader2 size={18} className="spin" />Loading stored traces…</div> : visible.length ? <div className="trace-list">{visible.map(trace => <button className={`trace-list-row ${selected?.id === trace.id ? 'selected' : ''}`} key={trace.id} onClick={() => void openTrace(trace)}><span className="trace-icon"><GitBranch size={19} /></span><span className="trace-info"><strong>{trace.agent}</strong><small>{trace.id} · {trace.environment} · {formatTime(trace.created_at)}</small></span><Score value={trace.analysis.risk_score} /><Severity value={trace.analysis.severity} /><ChevronRight size={18} /></button>)}</div> : <EmptyState icon={GitBranch} title={error ? 'Traces could not be loaded' : 'No traces found'} description={error ? 'Retry after checking your API connection.' : query ? 'Try another search.' : 'Analyze a trace to create your first execution timeline.'} action={!error && !query ? <button className="button button-primary" onClick={onAnalyze}><Plus size={17} />Analyze New Trace</button> : undefined} />}
    </section>
  </>;
}

function PoliciesView({ policies, loading }: { policies: Policy[]; loading: boolean }) {
  return <>
    <PageHeader eyebrow="GUARDRAILS" title="Policies" description="Understand the deterministic checks used to flag risky agent behavior." />
    <div className="policy-intro"><span className="policy-intro-icon"><ShieldCheck size={21} /></span><p><strong>Clear, evidence-based controls</strong><small>Policies are supplied by the backend rule engine. Editing and enable/disable controls are not available in this workspace.</small></p></div>
    {loading && !policies.length ? <div className="loading-inline"><Loader2 size={18} className="spin" />Loading policies…</div> : policies.length ? <div className="policy-grid">{policies.map(policy => <details className="surface policy-card" key={policy.id}><summary><span className="policy-card-icon"><Shield size={20} /></span><span className="policy-summary"><small>{policy.id} · {policy.category}</small><strong>{policy.name}</strong></span><Severity value={policy.severity} /><ChevronDown size={18} className="policy-chevron" /></summary><p>{policy.description}</p><div className="policy-details"><div><small>DETECTION AREA</small><strong>{words(policy.category)}</strong></div><div><small>SEVERITY</small><strong><Severity value={policy.severity} /></strong></div><div><small>STATUS</small><strong className="enabled-status"><i />Enabled by backend rule engine</strong></div><div><small>DETECTION CONDITION</small><strong>Defined by the {policy.category} rule ({policy.id}).</strong></div></div></details>)}</div> : <EmptyState icon={ShieldCheck} title="No policies available" description="The backend did not return any policy definitions." />}
  </>;
}

function SettingsView() {
  const [health, setHealth] = useState<{ status?: string; service?: string; version?: string; ai?: { provider: string; configured: boolean; model: string }; authentication?: { required: boolean } } | null>(null);
  const [healthError, setHealthError] = useState('');
  const [checking, setChecking] = useState(false);
  const [accessToken, setAccessToken] = useState('');
  const [authMessage, setAuthMessage] = useState('');
  async function checkHealth() {
    setChecking(true);
    try {
      setHealth(await request('/api/health'));
      setHealthError('');
    } catch (error) {
      setHealth(null);
      setHealthError(error instanceof Error ? error.message : 'Health check failed.');
    } finally {
      setChecking(false);
    }
  }
  function saveAccessToken() {
    if (!accessToken.trim()) {
      setAuthMessage('Enter the operator token before saving.');
      return;
    }
    window.sessionStorage.setItem('INCIDENT_AUTOPILOT_ACCESS_TOKEN', accessToken.trim());
    setAccessToken('');
    setAuthMessage('Token saved for this browser session; subsequent API requests will use it.');
  }
  function clearAccessToken() {
    window.sessionStorage.removeItem('INCIDENT_AUTOPILOT_ACCESS_TOKEN');
    setAuthMessage('Browser-session token cleared.');
  }
  useEffect(() => { void checkHealth(); }, []);
  return <>
    <PageHeader eyebrow="WORKSPACE" title="Settings" description="Review service status and workspace data controls." />
    <div className="settings-grid">
      <section className="surface settings-card"><span className="settings-icon cyan"><Activity size={21} /></span><h2>API service</h2><p>FastAPI service that handles trace ingestion, analysis, and incident storage.</p><div className="settings-row"><span>Service health</span><strong className={health?.status === 'ok' ? 'good-text' : 'bad-text'}>{health?.status === 'ok' ? 'Connected' : checking ? 'Checking…' : 'Unavailable'}</strong></div>{health?.service && <div className="settings-row"><span>Service</span><strong>{health.service}</strong></div>}{health?.version && <div className="settings-row"><span>API version</span><strong>{health.version}</strong></div>}<div className="settings-row"><span>API endpoint</span><code>{API}</code></div>{healthError && <p className="settings-error" role="alert">{healthError}</p>}<button className="button button-outline" onClick={() => void checkHealth()} disabled={checking}><RefreshCw size={16} className={checking ? 'spin' : ''} />Check connection</button></section>
      <section className="surface settings-card"><span className="settings-icon indigo"><Sparkles size={21} /></span><h2>Analysis engine</h2><p>Incident Autopilot combines deterministic policies with local anomaly scoring. Optional Groq investigations never replace local findings.</p><div className="settings-row"><span>Scoring</span><strong>Rules + anomaly detection</strong></div><div className="settings-row"><span>Policy source</span><strong>Backend rule engine</strong></div><div className="settings-row"><span>Trace handling</span><strong>Stored by configured backend</strong></div></section>
      <section className="surface settings-card"><span className="settings-icon indigo"><Bot size={21} /></span><h2>Groq intelligence</h2><p>Groq is called only by the backend. Local policy and anomaly scoring continue when no key is configured or a provider request fails.</p><div className="settings-row"><span>Provider</span><strong>{health?.ai?.provider ?? 'Groq'}</strong></div><div className="settings-row"><span>Configuration</span><strong className={health?.ai?.configured ? 'good-text' : ''}>{health?.ai?.configured ? 'Credentials configured' : 'Local-only mode'}</strong></div><div className="settings-row"><span>Model</span><strong>{health?.ai?.model ?? 'Not available'}</strong></div><div className="settings-row"><span>Investigation prompt</span><strong>Versioned, server-managed</strong></div></section>
      <section className="surface settings-card"><span className="settings-icon cyan"><Shield size={21} /></span><h2>Operator access</h2><p>{health?.authentication?.required ? 'The API requires its configured bearer token. This token is kept in browser session storage, never in the frontend bundle.' : 'No API token is configured. For shared or public deployments, set API_ACCESS_TOKEN or use an authenticated gateway.'}</p><div className="settings-row"><span>API token required</span><strong>{health?.authentication?.required ? 'Yes' : 'No'}</strong></div><label className="access-token-field">Session token<input type="password" autoComplete="off" value={accessToken} onChange={event => setAccessToken(event.target.value)} placeholder="Paste operator token" /></label><div className="access-token-actions"><button className="button button-outline" onClick={saveAccessToken}>Save for this session</button><button className="button button-quiet" onClick={clearAccessToken}>Clear</button></div>{authMessage && <p className="settings-auth-message" role="status">{authMessage}</p>}</section>
    </div>
  </>;
}

function CopilotView({ incidents, onOpenIncident }: { incidents: Incident[]; onOpenIncident: (incident: Incident) => void }) {
  const [question, setQuestion] = useState('');
  const [incidentId, setIncidentId] = useState('');
  const [response, setResponse] = useState<CopilotResponse | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  async function ask() {
    setError('');
    setResponse(null);
    setLoading(true);
    try {
      setResponse(await request<CopilotResponse>('/api/copilot', {
        method: 'POST',
        body: JSON.stringify({ question, incident_id: incidentId || null }),
      }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to query incident data.');
    } finally {
      setLoading(false);
    }
  }
  const suggestions = ['Why did this agent fail?', 'Which tool is least reliable?', 'Have we seen a similar incident before?', 'What is the safest fix?', 'What would happen if we switched models?'];
  return <>
    <PageHeader eyebrow="GROUNDED ASSISTANCE" title="Incident Copilot" description="Ask questions grounded in stored traces, reviewer feedback, and measured model evaluations." />
    <section className="surface copilot-panel">
      <div className="copilot-intro"><span><Bot size={22} /></span><div><strong>Evidence-linked answers</strong><p>Questions are answered from this workspace’s records. Provider-generated answers are schema-validated and cite stored incident IDs; unavailable or unsupported results are labelled.</p></div></div>
      <label className="copilot-scope">Incident scope<select value={incidentId} onChange={event => setIncidentId(event.target.value)}><option value="">Entire workspace</option>{incidents.map(item => <option value={item.id} key={item.id}>{item.id} · {item.title}</option>)}</select></label>
      <div className="copilot-suggestions">{suggestions.map(value => <button key={value} className="sample-button" onClick={() => setQuestion(value)}>{value}</button>)}</div>
      <form className="copilot-form" onSubmit={event => { event.preventDefault(); void ask(); }}>
        <label htmlFor="copilot-question">Question</label><textarea id="copilot-question" value={question} onChange={event => setQuestion(event.target.value)} placeholder="Ask about incidents, reliability, costs, or a proposed change" />
        <button className="button button-primary" disabled={loading || question.trim().length < 3}>{loading ? <Loader2 className="spin" size={17} /> : <Sparkles size={17} />}{loading ? 'Reviewing records…' : 'Ask Copilot'}</button>
      </form>
      {error && <div className="inline-error" role="alert"><AlertCircle size={17} />{error}</div>}
      {response && <section className="copilot-answer"><div className="copilot-answer-meta"><strong>Answer</strong><span>{response.provider === 'groq' ? `Groq · ${response.model}` : 'Local evidence fallback'}</span><span>{words(response.status)}</span></div><p>{response.answer}</p>
        {response.evidence_incident_ids.length > 0 && <div className="copilot-citations"><strong>Incident evidence</strong>{response.evidence_incident_ids.map(id => { const incident = incidents.find(item => item.id === id); return <button key={id} onClick={() => incident && onOpenIncident(incident)}>{id}{incident ? ` · ${incident.title}` : ''}</button>; })}</div>}
        {response.limitations.length > 0 && <div className="copilot-limitations"><strong>Limitations</strong><ul>{response.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
      </section>}
    </section>
  </>;
}

function ModelLab() {
  const [catalog, setCatalog] = useState<{ configured: boolean; default_model: string; comparison_models: string[]; pricing_configured: boolean; benchmark_basis: string } | null>(null);
  const [history, setHistory] = useState<Record<string, unknown>[]>([]);
  const [latest, setLatest] = useState<{ benchmark_size: number; prompt_version: string; recommendation: string | null; recommendation_basis: string; metrics: Record<string, unknown>[] } | null>(null);
  const [prompts, setPrompts] = useState<{ version: string; created_at: string }[]>([]);
  const [promptVersion, setPromptVersion] = useState('investigation-v1');
  const [candidateVersion, setCandidateVersion] = useState('');
  const [candidatePrompt, setCandidatePrompt] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  async function load() {
    try {
      const [models, runs, promptList] = await Promise.all([
        request<typeof catalog>('/api/models'),
        request<Record<string, unknown>[]>('/api/evaluations'),
        request<{ version: string; created_at: string }[]>('/api/prompts'),
      ]);
      setCatalog(models);
      setHistory(runs);
      setPrompts(promptList);
      if (!promptList.some(item => item.version === promptVersion) && promptList[0]) setPromptVersion(promptList[0].version);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to load model evaluation data.');
    }
  }
  useEffect(() => { void load(); }, []);
  async function run() {
    setLoading(true);
    setError('');
    try {
      setLatest(await request('/api/evaluations/run', {
        method: 'POST',
        body: JSON.stringify({ prompt_version: promptVersion }),
      }));
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to run the model benchmark.');
    } finally {
      setLoading(false);
    }
  }
  async function registerPrompt() {
    setError('');
    try {
      const version = candidateVersion.trim();
      await request('/api/prompts', {
        method: 'POST',
        body: JSON.stringify({ version, prompt_text: candidatePrompt }),
      });
      setCandidateVersion('');
      setCandidatePrompt('');
      setPromptVersion(version);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Unable to store this prompt version.');
    }
  }
  const metrics = latest?.metrics ?? history;
  return <>
    <PageHeader eyebrow="MEASURE BEFORE SWITCHING" title="Model Comparison Lab" description="Run configured Groq models against the same reviewer-accepted incident benchmark. Recommendations are evidence-based, not assumed." />
    <section className="surface model-lab-panel">
      <div className="model-lab-config"><div><p className="eyebrow">BENCHMARK CONFIGURATION</p><h2>{catalog?.default_model ?? 'Loading model configuration…'}</h2><p>{catalog?.benchmark_basis}. The benchmark requires accepted reviewer fixes recorded on incident details.</p></div><span className={`connection ${catalog?.configured ? '' : 'offline'}`}><i />{catalog?.configured ? 'Groq configured' : 'Local-only mode'}</span></div>
      <div className="model-lab-facts"><span>Models evaluated<strong>{catalog?.comparison_models.join(', ') || 'Not configured'}</strong></span><span>Cost rates<strong>{catalog?.pricing_configured ? 'Configured on backend' : 'Not configured; costs will remain unavailable'}</strong></span><span>Prompt version<strong>{latest?.prompt_version ?? 'Stored per evaluation run'}</strong></span></div>
      <label className="prompt-version-select">Prompt version for benchmark<select value={promptVersion} onChange={event => setPromptVersion(event.target.value)}>{prompts.map(item => <option value={item.version} key={item.version}>{item.version}</option>)}</select></label>
      <button className="button button-primary" disabled={loading || !catalog?.configured} onClick={() => void run()}>{loading ? <Loader2 className="spin" size={17} /> : <FlaskConical size={17} />}{loading ? 'Running measured comparisons…' : 'Run benchmark'}</button>
      {!catalog?.configured && <p className="analytics-empty">Configure GROQ_API_KEY on the backend to compare models. Existing local detection remains available.</p>}
      {error && <div className="inline-error" role="alert"><AlertCircle size={17} />{error}</div>}
      {latest && <div className="model-recommendation"><BadgeCheck size={18} /><span><strong>{latest.recommendation ? `Measured recommendation: ${latest.recommendation}` : 'No recommendation available'}</strong><small>{latest.recommendation_basis} Benchmark cases: {latest.benchmark_size}.</small></span></div>}
      {metrics.length > 0 ? <div className="model-results"><div className="model-result-heading"><span>Model</span><span>Reviewer alignment*</span><span>Valid output</span><span>Mean latency</span><span>Measured cost</span></div>{metrics.map((item, index) => <div className="model-result-row" key={`${String(item.id ?? item.model)}-${index}`}><strong>{String(item.model)}</strong><span>{typeof item.reviewer_alignment === 'number' ? `${(item.reviewer_alignment * 100).toFixed(1)}%` : 'Not measured'}</span><span>{typeof item.schema_validity_rate === 'number' ? `${item.schema_validity_rate}%` : typeof item.valid_outputs === 'number' && typeof item.benchmark_size === 'number' ? `${item.valid_outputs}/${item.benchmark_size}` : 'Not reported'}</span><span>{typeof item.mean_latency_ms === 'number' ? `${item.mean_latency_ms.toLocaleString()} ms` : 'Not reported'}</span><span>{typeof item.estimated_cost_usd === 'number' ? `$${item.estimated_cost_usd.toFixed(5)}` : 'Not configured'}</span></div>)}</div> : <EmptyState icon={FlaskConical} title="No model evaluations recorded" description="Collect accepted fixes, configure Groq credentials and model pricing, then run a benchmark." />}
      <details className="prompt-candidate"><summary>Register a prompt candidate for evaluation</summary><p>Candidate prompts are immutable evaluation records only; registering one does not change the active investigation prompt.</p><label>Version<input value={candidateVersion} onChange={event => setCandidateVersion(event.target.value)} placeholder="e.g. investigation-v2" /></label><label>Prompt text<textarea value={candidatePrompt} onChange={event => setCandidatePrompt(event.target.value)} placeholder="Enter a structured investigation prompt. The benchmark will validate its JSON output." /></label><button className="button button-outline" disabled={candidateVersion.trim().length < 1 || candidatePrompt.trim().length < 30} onClick={() => void registerPrompt()}>Store candidate version</button></details>
      <p className="analytics-footnote">Evaluation history is stored per prompt/model version. Score changes are descriptive and do not trigger deployment or prompt updates.</p>
      <p className="analytics-footnote">* Reviewer alignment is token-set overlap with accepted fixes, a rough heuristic—not accuracy or a claim that one model is better. Latency and token cost are measured per run; cost requires configured pricing.</p>
    </section>
  </>;
}

function AnalyzeDialog({ onClose, result, onResult, onOpenIncident, onNotice, onRefresh }: {
  onClose: () => void; result: AnalysisResult | null; onResult: (value: AnalysisResult) => void; onOpenIncident: (incident: Incident) => void;
  onNotice: (notice: Notice) => void; onRefresh: () => void;
}) {
  const [agent, setAgent] = useState('Refund Resolution Agent');
  const [environment, setEnvironment] = useState('production');
  const [traceInput, setTraceInput] = useState(initialTrace);
  const [analyzing, setAnalyzing] = useState(false);
  const [inputError, setInputError] = useState('');

  function chooseSample(index: number) {
    const sample = samples[index];
    if (!sample) return;
    setAgent(sample.payload.agent);
    setEnvironment(sample.payload.environment);
    setTraceInput(JSON.stringify(sample.payload, null, 2));
    setInputError('');
  }

  async function analyze() {
    setInputError('');
    let parsed: Record<string, unknown>;
    try {
      const value: unknown = JSON.parse(traceInput);
      if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Trace data must be a JSON object.');
      parsed = value as Record<string, unknown>;
      if (parsed.events !== undefined && !Array.isArray(parsed.events)) throw new Error('The “events” field must be a JSON array.');
    } catch (error) {
      setInputError(error instanceof Error ? error.message : 'Enter valid trace JSON.');
      return;
    }
    if (!agent.trim()) {
      setInputError('Enter the agent name before analysis.');
      return;
    }
    setAnalyzing(true);
    try {
      const response = await request<AnalysisResult>('/api/analyze', {
        method: 'POST',
        body: JSON.stringify({ ...parsed, agent: agent.trim(), environment }),
      });
      onResult(response);
      onRefresh();
      onNotice({ message: 'Trace analyzed and incident record created.', tone: 'success' });
    } catch (error) {
      onNotice({ message: error instanceof Error ? error.message : 'Unable to analyze this trace.', tone: 'error' });
    } finally {
      setAnalyzing(false);
    }
  }

  const finding = result?.analysis.findings[0];
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget && !analyzing) onClose(); }}>
    <section className="analyze-modal" role="dialog" aria-modal="true" aria-labelledby="analyze-title">
      <div className="modal-heading"><div><p className="eyebrow">{result ? 'ANALYSIS COMPLETE' : 'GUIDED TRACE ANALYSIS'}</p><h2 id="analyze-title">{result ? 'Trace analysis results' : 'Analyze a new trace'}</h2><p>{result ? 'Review what the engine found and choose the next step.' : 'Add a few details, submit execution events, and review the findings.'}</p></div><button className="icon-button" aria-label="Close dialog" onClick={onClose} disabled={analyzing}><X size={20} /></button></div>
      {result ? <div className="analysis-results">
        <div className="analysis-score-row"><div className={`risk-score-card ${severityTone(result.analysis.severity)}`}><span>RISK SCORE</span><strong>{result.analysis.risk_score}</strong><small>out of 100</small></div><div><Severity value={result.analysis.severity} /><h3>{result.incident.title}</h3><p>{result.analysis.summary}</p></div></div>
        <div className="result-facts"><div><small>AGENT</small><strong>{result.incident.agent}</strong></div><div><small>TRACE ID</small><strong>{result.trace_id}</strong></div></div>
        {result.incident.source === 'synthetic_example' && <p className="synthetic-notice">Synthetic example data: this record is excluded from fleet reliability and cost metrics.</p>}
        <section className="result-section"><h3>Why it was flagged</h3><p>{finding?.detail || 'No deterministic policy findings were returned for this trace.'}</p>{finding?.evidence?.length ? <details className="evidence-details"><summary>Review evidence</summary><pre>{JSON.stringify(finding.evidence, null, 2)}</pre></details> : null}</section>
        <section className="result-section"><h3>Recommended action</h3><p>{finding?.recommended_action || 'Review the execution and confirm that it matches expected behavior.'}</p></section>
        <p className="result-tests"><FileCode2 size={18} />{result.incident.regression_tests?.length ?? 0} regression tests generated</p>
        <div className="modal-actions"><button className="button button-outline" onClick={onClose}>Close</button><button className="button button-primary" onClick={() => onOpenIncident(result.incident)}><Eye size={17} />Open incident details</button></div>
      </div> : <>
        <div className="step-list"><span className="step-number">1</span><div className="step-content"><h3>Agent and environment</h3><div className="form-grid"><label>Agent name<input value={agent} onChange={event => setAgent(event.target.value)} placeholder="e.g. Refund Resolution Agent" /></label><label>Environment<select value={environment} onChange={event => setEnvironment(event.target.value)}><option value="production">Production</option><option value="staging">Staging</option><option value="development">Development</option></select></label></div></div></div>
        <div className="step-list"><span className="step-number">2</span><div className="step-content"><div className="step-title-row"><div><h3>Execution trace</h3><p>Paste a JSON object containing agent events.</p></div><div className="sample-buttons">{samples.map((sample, index) => <button key={sample.label} className="sample-button" onClick={() => chooseSample(index)}>{sample.label}</button>)}</div></div><label className="sr-only" htmlFor="trace-json">Trace JSON</label><textarea id="trace-json" className="trace-editor" spellCheck={false} value={traceInput} onChange={event => setTraceInput(event.target.value)} placeholder={'{"events": []}'} /></div></div>
        {inputError && <div className="inline-error" role="alert"><AlertCircle size={17} />{inputError}</div>}
        <div className="modal-footer"><span><ShieldCheck size={17} />Analysis runs through your configured API.</span><button className="button button-primary" onClick={() => void analyze()} disabled={analyzing}>{analyzing ? <><Loader2 size={17} className="spin" />Analyzing…</> : <><Zap size={17} />Analyze Trace</>}</button></div>
      </>}
    </section>
  </div>;
}
