export const API = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set('Content-Type', 'application/json');
  const accessToken = typeof window === 'undefined' ? null : window.sessionStorage.getItem('INCIDENT_AUTOPILOT_ACCESS_TOKEN');
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  const response = await fetch(`${API.replace(/\/$/, '')}${path}`, {
    ...init,
    headers,
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body: { detail?: unknown } = await response.json();
      if (typeof body.detail === 'string') message = body.detail;
      else if (Array.isArray(body.detail)) {
        message = body.detail.map(item => {
          if (item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string') return item.msg;
          return 'Invalid request';
        }).join('; ');
      }
    } catch {
      message = `Request failed (${response.status})`;
    }
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

export type Finding = {
  code: string;
  policy_id: string;
  severity: string;
  title: string;
  detail: string;
  evidence: Record<string, unknown>[];
  recommended_action: string;
};
export type RegressionTest = { id: string; name: string; given: string; when: string; then: string; status: string };
export type Analysis = {
  risk_score: number;
  severity: string;
  rule_score: number;
  model_score: number;
  confidence: number;
  findings: Finding[];
  root_cause: string;
  summary: string;
  features: Record<string, number>;
  related_incidents?: { id: string; title: string; similarity: number; feedback_type?: string | null; accepted_fix?: string | null }[];
  llm?: {
    status: string;
    provider: string;
    model?: string;
    prompt_version?: string;
    error?: string;
    investigation?: {
      root_cause: string;
      origin: string;
      severity: string;
      confidence: number;
      business_impact: string;
      engineer_explanation: string;
      reviewer_explanation: string;
      confirmed_facts: string[];
      hypotheses: string[];
      supporting_evidence: { event_index: number; explanation: string }[];
      remediation_steps: string[];
    } | null;
  };
};
export type Incident = {
  id: string;
  source?: string;
  title: string;
  summary: string;
  severity: string;
  score: number;
  status: string;
  root_cause: string;
  agent: string;
  environment: string;
  trace_id: string;
  created_at: string;
  analysis: Analysis;
  events: Record<string, unknown>[];
  regression_tests: RegressionTest[];
  blast_radius?: {
    workflow?: string | null;
    tools: string[];
    dependent_agents: string[];
    affected_users: string[];
    telemetry_available: boolean;
  };
};
export type Policy = { id: string; name: string; category: string; severity: string; description: string };
export type Dashboard = {
  totals: { total: number; open: number; critical: number; avg_score: number | null; low_risk: number; medium_risk: number; high_risk: number };
  trace_count: number;
  incidents: Incident[];
  policies: Policy[];
  analytics?: Analytics;
};
export type Trace = {
  id: string;
  source?: string;
  agent: string;
  environment: string;
  created_at: string;
  trace: Record<string, unknown>;
  analysis: Analysis;
};

export type Analytics = {
  trace_count: number;
  call_count: number;
  failure_count: number;
  success_rate: number | null;
  mean_latency_ms: number | null;
  cost_coverage: number;
  model_pricing_configured: boolean;
  agents: {
    name: string;
    traces: number;
    calls: number;
    failures: number;
    success_rate: number | null;
    mean_latency_ms: number | null;
    reliability_score: number | null;
    score_components: Record<string, number | null>;
  }[];
  tools: { name: string; calls: number; failures: number; reliability: number | null; mean_latency_ms: number | null }[];
  workflows: { name: string; traces: number; calls: number; failures: number; failure_rate: number | null; cost_usd: number | null }[];
  models: {
    name: string;
    calls: number;
    failures: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number | null;
    mean_latency_ms: number | null;
    failure_rate: number | null;
    reviewer_alignment: number | null;
  }[];
  cost_by_agent: { name: string; cost_usd: number | null; calls: number; input_tokens: number; output_tokens: number; cost_coverage: number }[];
  cost_by_workflow: { name: string; cost_usd: number | null; calls: number; input_tokens: number; output_tokens: number; cost_coverage: number }[];
  cost_by_incident: { incident_id: string; title: string; agent: string; cost_usd: number | null }[];
  cost_trends: { date: string; traces: number; failures: number; cost_usd: number | null }[];
  correlations: { pattern: string; count: number; severity: string; incidents: { id: string; title: string; agent: string }[]; tools: { name: string; incidents: number }[] }[];
  prompt_regressions: { model: string; prompt_version: string; previous_validity_rate: number | null; latest_validity_rate: number | null; validity_delta: number | null; alignment_delta: number | null; regression_detected: boolean }[];
  remediation_effectiveness: { strategy: string; accepted: number; rejected: number; review_count: number; acceptance_rate: number }[];
  cheaper_comparable_models: { model: string; baseline_model: string; reviewer_alignment: number; baseline_alignment: number; cost_per_call_usd: number; baseline_cost_per_call_usd: number; potential_savings_percent: number }[];
  cost_note: string;
  metrics_note: string;
};

export type Remediation = {
  id: string;
  incident_id: string;
  proposal: {
    title: string;
    summary: string;
    change_type: string;
    proposed_change: string;
    rationale: string;
    verification_steps: string[];
    approval_required: boolean;
    generated_by?: string;
    fallback_reason?: string;
  };
  status: string;
  decision_note?: string | null;
  replay?: {
    mode: string;
    status: string;
    passed: boolean | null;
    message: string;
    production_changed: false;
  } | null;
  created_at: string;
};

export type CopilotResponse = {
  answer: string;
  evidence_incident_ids: string[];
  limitations: string[];
  provider: string;
  model?: string;
  status: string;
};
