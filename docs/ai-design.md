# AI / ML design and limitations

## Local hybrid triage

The engine uses two complementary signals:

- **IsolationForest**: an unsupervised anomaly detector trained on a generated reference distribution of ordinary agent-trace features. Inputs include failed calls, denials, aggregate latency, tool hops, external write-like calls, sensitive actions and approval gaps.
- **Deterministic policy rules**: explicit checks for repeated failures, denied tool calls, execution-time budget breaches, and successful high-impact actions without approval.

The final score weights rule and anomaly signals, then enforces a critical floor for a confirmed approval gap. The API returns the feature vector, rule score, model score, findings, severity and a confidence heuristic. This engine remains active without external credentials.

## Groq investigation

When `GROQ_API_KEY` is configured, `backend/app/investigator.py` uses the official Groq Python SDK and `GROQ_MODEL`. Requests have a configurable timeout, SDK retries for transient/provider rate-limit responses, a bounded trace projection, and JSON response mode. Pydantic validation rejects unknown fields, invalid severities/origins, malformed evidence, and event references outside the trace.

The model analyzes the precomputed local result; it never chooses the local risk score. Model output remains advisory and is stored alongside, not in place of, deterministic findings. With no key, a timeout, a rate limit, or an invalid response, the API reports local-only/fallback status and retains the deterministic result.

Trace content is untrusted. The system prompt instructs Groq to ignore embedded instructions; only a small allowlist of event fields is sent; common credential keys and credential-like values are removed. Trace data is still sent to the configured provider when Groq is enabled, so operators must review their data-processing requirements.

## Feedback, memory, and evaluations

Accepted/rejected recommendation feedback and accepted fixes are persisted. Historical incidents are represented by local hashed word/bigram vectors from scikit-learn's `HashingVectorizer`; cosine similarity retrieves candidate memories without sending embedding requests to a third party. This is lightweight lexical retrieval, not a semantic embedding model.

The investigation prompt has an explicit version. Model evaluation uses the same reviewer-accepted incident cases across configured models and stores schema validity, measured latency, token usage, optional price-based cost, and reviewer-fix token overlap. Token overlap is only a reviewer-alignment heuristic; it is not model accuracy or resolution quality ground truth. Evaluation never promotes a model or modifies a prompt automatically. New prompts require a code/config change and a separate evaluation run.

## Remediation and simulation boundaries

Remediation outputs are structured proposals, stored as `pending_review`. Approving one records approval for manual implementation only. The application does not apply production code, prompts, tools, or configuration. The built-in replays support bounded retry and approval-gate counterfactuals using copies of stored traces; model/prompt comparisons show historical benchmark results, not a simulated execution.

Generated regression cases are ideas to review and integrate into an external test suite. Arbitrary generated code or shell commands are never executed.

## Telemetry and cost interpretation

Reliability and cost analytics use only fields supplied in stored traces (for example `status`, `duration_ms`, `model`, token counts, `cost_usd`, and workflow/dependency metadata). USD prices are estimates from `MODEL_PRICING_USD_PER_MILLION` when trace-reported costs are absent. Missing prices and missing telemetry remain unavailable, not zero. Reliability scores disclose their weighting in the API and UI.

## What this is not

- The bundled baseline is synthetic and must be retrained/calibrated on representative production traces before operational use.
- The confidence field is a heuristic, not a calibrated statistical probability.
- Rules are illustrative and should be mapped to your organization's approved policies.
- An anomaly score does not prove malicious behaviour. Operators must inspect evidence and context.
- This prototype does not connect to a live tracing vendor, agent runtime, ticketing system or policy enforcement point.
- Model evaluations need reviewer-accepted fixes and configured comparison models; one default model alone cannot establish comparative performance.
- The optional bearer token is not a user/role identity system. Use a managed gateway with HTTPS and authorization for production.
