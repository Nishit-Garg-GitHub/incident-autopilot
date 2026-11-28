# INCIDENT AUTOPILOT 2.0
## Complete Repository Transformation & Rebuild Specification

**Project:** Incident Autopilot<br>
**GitHub repository:** https://github.com/Nishit-Garg-GitHub/incident-autopilot<br>
**Product category:** AI Agent Reliability, Observability, Safety and Autonomous Incident Intelligence<br>
**Objective:** Transform the existing project into a technically impressive, production-oriented AI/ML platform suitable for a serious startup product demonstration and presentation to Algen AI's founders.

---

# 1. YOUR ROLE AND EXPECTATIONS

Act as a combined:

- Principal AI/ML Engineer
- Senior Backend Architect
- AI Agent Systems Engineer
- Machine Learning Research Engineer
- Product Designer
- Frontend Architect
- Site Reliability Engineer
- Application Security Engineer

You are responsible for rebuilding and improving the existing repository, not merely proposing ideas or writing a roadmap.

I want you to inspect the complete codebase, understand how everything currently works, identify deficiencies, redesign the architecture where necessary, implement the improvements, run tests, fix errors, and deliver a fully working application.

Do not stop after providing recommendations.

Do not just generate a plan and ask me to implement it.

**Your goal is to make the actual repository work end to end.**

Use the existing project as the starting point. Preserve valuable functionality and existing data structures wherever sensible, but refactor or replace weak implementations when technically justified.

You have permission to make substantial changes to the codebase, add modules, modify the database schema, restructure the frontend, add dependencies, implement new APIs and improve the architecture.

However:
- Never delete useful existing functionality without replacing it.
- Never overwrite existing data or databases without a backup.
- Never expose API keys or secrets.
- Never push commits or deploy publicly without my explicit approval.
- Never claim that an integration or feature works unless it has been tested.

---

# 2. PRODUCT VISION

Transform Incident Autopilot into an intelligent reliability platform for AI agents and multi-agent systems.

Modern AI agents interact with tools, APIs, databases, external services, retrieval systems, other agents and business workflows.

These systems can fail in complicated ways:

- Infinite tool-call loops.
- Hallucinated tool arguments.
- Unauthorized actions.
- Prompt injection.
- Sensitive data exposure.
- Incorrect retrieval.
- Broken agent handoffs.
- Unexpected API failures.
- Excessive token consumption.
- Tool timeouts.
- Repeated transactions.
- Missing human approvals.
- Unexpected changes in agent behaviour.
- Failures that propagate across multiple agents.

Traditional monitoring tools primarily report that something failed.

Incident Autopilot should explain:

1. What happened?
2. Where did the failure originate?
3. Why did it happen?
4. Which agents, tools and services were affected?
5. How serious is the incident?
6. Has this happened before?
7. What is the safest possible correction?
8. What would happen if that correction were applied?
9. Can the system automatically generate a regression test?
10. Has the system learned from this incident?
11. Has the reliability of the agent improved after the correction?

The platform should continuously improve through verified incident feedback and controlled ML retraining.

## Core product proposition

Incident Autopilot should become:

**An AI-powered reliability intelligence system that observes AI agents, detects abnormal behaviour, investigates failures using evidence-grounded reasoning, simulates safer alternatives, recommends corrective actions, and improves its predictive capabilities through verified operational feedback.**

This is the central product direction. All architecture and feature decisions should support it.

---

# 3. FIRST: AUDIT THE ENTIRE EXISTING REPOSITORY

Before changing code, inspect:

- README.md
- VALIDATION.md
- compose.yaml
- .env.example
- .gitignore
- backend/requirements.txt
- backend/app/main.py
- All existing backend modules
- All backend tests
- Database models and migrations
- frontend/package.json
- All frontend components and pages
- API clients
- Existing CSS and design system
- Existing documentation
- Deployment configuration

Existing project characteristics to verify:

- React 19 and TypeScript frontend.
- FastAPI backend.
- SQLite persistence.
- scikit-learn anomaly detection.
- IsolationForest baseline.
- Deterministic policy engine.
- Groq investigation integration.
- HashingVectorizer-based incident retrieval.
- Reviewer feedback.
- Remediation proposals.
- Replay simulation.
- Model evaluation.
- Incident copilot.

Do not assume this list is still accurate. Inspect the actual files.

Create a dependency map and understand every API endpoint and database relationship.

Identify:
- Duplicate functionality.
- Incomplete implementations.
- Mock data.
- Hardcoded values.
- Security weaknesses.
- Incorrect API assumptions.
- Inconsistent data handling.
- Unused dependencies.
- Missing tests.
- Performance bottlenecks.

Preserve existing working capabilities.

Then implement the complete upgrade.

---

# 4. COMPLETE SYSTEM ARCHITECTURE

Build the following interconnected architecture.

## A. Telemetry and ingestion layer

The system must support multiple ways to ingest agent execution data:

1. REST API.
2. Python SDK.
3. OpenTelemetry-compatible ingestion.
4. Webhooks.
5. JSON trace uploads.
6. Sample datasets for demonstrations.
7. Future integrations with agent frameworks.

Every trace should contain structured information where available:

- Trace ID.
- Span ID.
- Parent span ID.
- Agent ID.
- Agent version.
- Workflow ID.
- Session ID.
- Tool name.
- Tool arguments, with sensitive fields removed.
- Tool output, with sensitive fields removed.
- Event timestamp.
- Execution duration.
- Token usage.
- Model identifier.
- Retry count.
- Status.
- Error information.
- Approval state.
- Environment.
- Service dependencies.

Build a consistent internal trace schema.

Support asynchronous ingestion and background processing.

Add:
- Schema validation.
- Idempotency.
- Duplicate event handling.
- Rate limiting.
- Payload-size limits.
- Data retention policies.
- PII and credential redaction.
- Tenant and environment isolation.

Build a Python SDK with simple methods for submitting traces and spans.

Example usage:

    from incident_autopilot import IncidentAutopilot

    client = IncidentAutopilot(
        api_key="YOUR_API_KEY",
        endpoint="http://localhost:8010"
    )

    client.log_trace(
        agent_id="refund-agent",
        workflow_id="refund-workflow",
        events=[...]
    )

Do not expose real credentials in examples.

---

# 5. REAL AI/ML INTELLIGENCE ENGINE

This is one of the most important parts of the rebuild.

I do not want a dashboard that merely calls an LLM and labels the result as machine learning.

Implement actual ML models, measurable evaluation, training pipelines and versioning.

Create a modular ML architecture.

## A. Adaptive anomaly detection

Replace the existing artificial global baseline as the primary model.

Implement an adaptive anomaly detection system.

Use:

- IsolationForest as the unsupervised baseline.
- Local behavioural baselines for each agent.
- Tool-specific behavioural baselines.
- Workflow-specific statistics.
- Time-window-based anomaly detection.
- Behavioural drift detection.
- Configurable thresholds.
- Model version tracking.

Extract meaningful trace features:

1. Average execution latency.
2. Maximum latency.
3. Tool-call frequency.
4. Error frequency.
5. Retry frequency.
6. Approval violations.
7. Sensitive tool usage.
8. External write operations.
9. Token consumption.
10. Tool diversity.
11. Agent handoff frequency.
12. Failed handoffs.
13. Unusual tool sequences.
14. Repeated identical actions.
15. Unexpected workflow termination.
16. Context or payload size anomalies.
17. Execution-time deviations.
18. Cost per workflow.

Use robust feature scaling and appropriate missing-value handling.

An anomaly score must be interpretable.

Show:
- Overall anomaly score.
- Individual feature contributions where supportable.
- Behavioural deviation.
- Baseline comparison.
- Model confidence or limitations.
- Reason the event was flagged.

Do not present an IsolationForest score as a calibrated probability.

## B. Supervised incident classification

Implement a supervised ML pipeline.

The model should predict categories such as:

- Retry storm.
- Tool failure.
- Prompt injection.
- Approval violation.
- Sensitive-data leakage.
- Incorrect agent handoff.
- Retrieval failure.
- Cost anomaly.
- Latency anomaly.
- Unauthorized action.
- Workflow failure.

Use scikit-learn models initially.

Evaluate:
- Random Forest.
- Gradient boosting.
- Logistic Regression as a baseline.
- Other suitable models when justified.

Use XGBoost only if the dependency and dataset justify it.

The classifier must return:
- Predicted category.
- Confidence.
- Supporting feature information.
- Model version.

Do not train on fabricated labels and then present the result as real-world accuracy.

Synthetic datasets are acceptable for development and demonstrations, but clearly label them.

## C. Time-series behavioural intelligence

Implement a time-series analysis module.

Detect:

- Increasing error rates.
- Sudden latency spikes.
- Increasing retry frequency.
- Cost escalation.
- Tool failure trends.
- Gradual behavioural drift.
- Sudden shifts in agent activity.

Provide:
- Rolling baselines.
- Trend analysis.
- Change-point detection where appropriate.
- Historical comparisons.
- Risk forecasts with explicit uncertainty.

Use simple statistically sound approaches first. Do not introduce deep learning without sufficient data.

## D. Model evaluation

Create a proper ML evaluation system.

Metrics:

- Precision.
- Recall.
- F1 score.
- ROC-AUC when appropriate.
- PR-AUC when appropriate.
- False-positive rate.
- False-negative rate.
- Confusion matrix.
- Detection latency.
- Per-agent metrics.
- Per-policy metrics.
- Calibration metrics where applicable.

Use time-based or incident-grouped train/test splits to prevent leakage.

Never allow multiple traces from the same incident to leak into both training and evaluation partitions.

Include:
- Baseline model.
- Candidate model.
- Current production model.
- Model version.
- Dataset version.
- Training date.
- Evaluation results.
- Promotion status.

Build a Model Performance Dashboard.

---

# 6. THE CENTRAL DIFFERENTIATOR: TRUE SELF-LEARNING SYSTEM

This feature is extremely important.

I want a genuine feedback-driven learning architecture.

Do not implement a fake learning animation or simply save feedback and claim that the model learned.

The system must have a real data pipeline, training workflow, evaluation process and model registry.

## A. Learning loop

Implement:

OBSERVE → DETECT → INVESTIGATE → REVIEW → LABEL → TRAIN → EVALUATE → APPROVE → DEPLOY → MONITOR → REPEAT.

### Stage 1: Observe

Collect incoming traces and derive features.

### Stage 2: Detect

Run current production models and deterministic policies.

### Stage 3: Investigate

Use Groq to generate an evidence-grounded investigation.

### Stage 4: Human review

Allow an authorized engineer to:

- Confirm the incident.
- Reject a false positive.
- Correct the incident category.
- Correct the root cause.
- Mark evidence as valid or invalid.
- Accept or reject recommendations.
- Add the actual remediation.
- Record whether the remediation worked.
- Record recurrence or failure after remediation.

### Stage 5: Build trusted training data

Store verified records separately from unreviewed AI-generated suggestions.

Every learning record should contain:

- Original trace.
- Derived feature vector.
- Predicted class.
- Original anomaly score.
- Model version.
- AI investigation.
- Reviewer correction.
- Verified label.
- Remediation.
- Outcome.
- Timestamp.
- Reviewer identity.

Maintain dataset versioning and label provenance.

### Stage 6: Train candidate models

When enough new verified records exist, create a candidate training job.

Support:
- Minimum sample thresholds.
- Class-balance checks.
- Training validation.
- Reproducibility.
- Feature version compatibility.
- Model artifact storage.
- Training logs.

Retrain supervised classifiers using verified labels.

For IsolationForest, use appropriately selected normal-behaviour examples and maintain a separate anomaly evaluation set.

Do not blindly train on all incidents as normal behaviour.

### Stage 7: Evaluate candidate models

Compare candidate against the current production model using a fixed, versioned holdout benchmark.

Promotion must consider:
- Precision.
- Recall.
- False positives.
- False negatives.
- Critical incident recall.
- Performance by agent.
- Performance by environment.
- Model drift.
- Regression in previously successful categories.

Critical safety violations must not become less detectable merely to improve average accuracy.

### Stage 8: Controlled model promotion

Provide two deployment modes:

1. Recommended: candidate model is trained and evaluated automatically, but an authorized human approves production promotion.
2. Optional: automated promotion only when explicit predefined performance and safety gates pass.

Keep rollback to the previous model version.

### Stage 9: Monitor

Compare production model performance against the evaluation benchmark and new reviewed outcomes.

Detect:
- Performance degradation.
- Data drift.
- Feature drift.
- Class imbalance.
- Unexpected false positives.
- Unexpected false negatives.

Provide a model rollback workflow.

## B. Feedback-driven LLM improvement

Separately improve the investigation and retrieval system.

Store:
- Correct root causes.
- Rejected root causes.
- Verified evidence.
- Successful remediations.
- Failed remediations.
- Prompt version.
- Model version.
- Reviewer feedback.

Use these records to improve:
- Incident retrieval.
- Prompt templates.
- Context construction.
- Investigation ranking.
- Recommendation selection.

Do not fine-tune an LLM automatically or claim that the Groq-hosted model changes its weights through API calls.

Groq is an inference provider, not the self-learning training engine.

The application's own ML pipeline is responsible for model training.

## C. Self-learning dashboard

Create a dedicated Learning Center showing:

- Total incidents observed.
- Reviewed incidents.
- Verified training examples.
- Pending labels.
- Candidate training jobs.
- Current model version.
- Previous model version.
- Last successful training.
- Model performance over time.
- Precision improvement.
- Recall improvement.
- False-positive reduction.
- Data drift.
- Candidate vs production comparison.
- Model promotion history.
- Rollback history.

Include a real-time learning activity timeline.

Every displayed metric must come from actual stored data.

Never generate fake percentages to make the system look impressive.

---

# 7. GROQ API INTEGRATION — CRITICAL

Integrate the official Groq API properly.

IMPORTANT: This means GroqCloud and the official Groq Python SDK, not xAI Grok.

Use the official Python package:

    groq

Configure through backend environment variables:

    GROQ_API_KEY=
    GROQ_MODEL=openai/gpt-oss-120b
    GROQ_TIMEOUT_SECONDS=30
    GROQ_MAX_RETRIES=2

Treat the model ID as configurable and validate its availability against the current Groq model catalogue.

Do not hardcode a model that has been deprecated.

Never place the Groq API key in:
- React.
- TypeScript.
- Vite environment variables.
- Public configuration.
- GitHub.
- Browser requests.

All Groq requests must go through the backend.

## A. Groq-powered capabilities

Use Groq for:

1. Root-cause investigation.
2. Evidence-grounded incident explanation.
3. Incident summarisation.
4. Failure classification suggestions.
5. Remediation generation.
6. Historical incident comparison.
7. Natural-language incident copilot.
8. Multi-agent failure investigation.
9. Prompt and tool behaviour analysis.
10. Explanation of model-detected anomalies.
11. Regression test descriptions.
12. Incident report generation.

## B. Structured outputs

Use Groq Structured Outputs with JSON Schema when the selected model supports it.

Prefer strict schema mode on supported models.

Validate responses again using Pydantic.

Define schemas for:

- Investigation.
- Root cause.
- Evidence references.
- Severity.
- Hypotheses.
- Remediation.
- Regression test suggestions.
- Incident classification.
- Copilot responses.

Validate all evidence references against actual trace IDs, span IDs or event indexes.

The LLM must never invent a trace event and present it as verified evidence.

## C. Evidence-grounded investigation

The investigation output should contain:

    {
      "incident_summary": "",
      "severity": "",
      "root_cause": "",
      "root_cause_confidence": 0.0,
      "confirmed_facts": [],
      "hypotheses": [],
      "evidence": [],
      "affected_agents": [],
      "affected_tools": [],
      "business_impact": "",
      "recommended_actions": [],
      "regression_tests": [],
      "uncertainties": []
    }

Distinguish:
- Confirmed facts.
- Probable explanations.
- Unverified hypotheses.
- Missing evidence.

Never allow a language model's confidence statement to be interpreted as a calibrated probability.

## D. Groq reliability

Implement:
- Async calls.
- Timeouts.
- Exponential backoff.
- Rate-limit handling.
- Retry limits.
- Error classification.
- Request tracing.
- Token usage tracking.
- Latency tracking.
- Cost estimates where reliable pricing information exists.
- Provider health monitoring.
- Fallback to local deterministic analysis.

Record which provider and model produced each investigation.

Add a provider configuration page.

Never expose API keys in API responses or frontend logs.

## E. Model comparison

Add a Model Lab that allows evaluation of configured Groq models.

Compare:
- Investigation quality.
- Structured-output validity.
- Evidence accuracy.
- Latency.
- Token usage.
- Estimated cost.
- Reviewer preference.

Use the same fixed incident dataset and evaluation prompts for fair comparisons.

Do not imply that the model with the fastest response is necessarily the most accurate.

---

# 8. CAUSAL ROOT-CAUSE INTELLIGENCE

Create a new causal investigation engine.

Build a graph of:

- Agents.
- Tool calls.
- Services.
- API requests.
- Database interactions.
- Agent handoffs.
- Errors.
- Policy violations.

Use trace parent-child relationships and timestamps.

Detect possible failure propagation.

For example:

Payment Agent → Payment API → Timeout → Retry Loop → Duplicate Transaction Risk.

The system should identify:
- First observed failure.
- Potential originating component.
- Downstream failures.
- Dependent agents.
- Evidence supporting the relationship.
- Alternative hypotheses.

Do not claim causality solely from correlation.

Show a visual causal graph.

Allow engineers to inspect every node and its evidence.

---

# 9. AGENT BLAST-RADIUS INTELLIGENCE

Build a dependency graph for the entire agent ecosystem.

Show:
- Agent-to-agent dependencies.
- Tool dependencies.
- Service dependencies.
- External API dependencies.
- Shared databases.
- Shared memory.
- Shared credentials, represented safely.

When an incident occurs, calculate potential blast radius.

Display:
- Directly affected components.
- Indirectly affected components.
- Critical dependencies.
- Business workflows at risk.
- Number of affected agents.
- Propagation path.

Allow filtering by agent, service, environment and time period.

---

# 10. AGENT DIGITAL TWIN

Build an isolated simulation environment representing the behaviour of an AI agent.

The digital twin should model:
- Available tools.
- Tool permissions.
- Execution sequences.
- Approval requirements.
- Retry limits.
- Timeouts.
- Dependencies.
- Policies.
- Relevant historical behaviour.

Allow engineers to replay a historical trace against the simulated environment.

Compare:
- Original execution.
- Simulated execution.
- Detected failure.
- Expected safer behaviour.
- Execution differences.
- Risk changes.

The simulator must never execute against real production systems by default.

Clearly label simulated outputs as simulated.

---

# 11. WHAT-IF INCIDENT SIMULATOR

Allow users to ask:

- What if the refund tool required human approval?
- What if retries were limited to two?
- What if the retrieval system returned another document?
- What if the agent used another model?
- What if the external API timed out?
- What if a downstream agent failed?
- What if sensitive information was blocked?

Generate alternative scenarios and compare them.

Show:
- Original scenario.
- Modified scenario.
- Predicted outcomes.
- Risk comparison.
- Potential cost.
- Potential latency.
- Policy compliance.

Support controlled counterfactual replay.

Do not present hypothetical outcomes as guaranteed real-world outcomes.

---

# 12. AUTOMATED REGRESSION TEST GENERATION

Convert verified incidents into repeatable tests.

Generate tests for:
- Retry loops.
- Missing approval.
- Prompt injection.
- Unauthorized tool calls.
- Sensitive data leakage.
- Incorrect agent handoffs.
- Retrieval failures.
- Tool timeouts.
- Cost spikes.
- Unexpected execution paths.

Tests should include:
- Original failure conditions.
- Expected safe behaviour.
- Assertions.
- Test inputs.
- Test environment.
- Incident reference.
- Model and prompt version.

Use an isolated sandbox.

Run tests automatically against candidate versions when configured.

Maintain a regression suite.

Show pass/fail history.

Never execute arbitrary generated code on the host or production environment.

---

# 13. AGENT RED-TEAM AND SAFETY LAB

Build an agent security testing module.

Test against:

1. Direct prompt injection.
2. Indirect prompt injection.
3. Malicious tool outputs.
4. Sensitive-data exfiltration.
5. Unauthorized external writes.
6. Missing human approvals.
7. Tool permission escalation.
8. Infinite retries.
9. Excessive API calls.
10. Malicious retrieval documents.
11. Cross-agent instruction injection.
12. Unsafe fallback behaviour.

Create isolated attack simulations.

For each test show:
- Attack scenario.
- Target agent.
- Expected safe response.
- Actual response.
- Vulnerability status.
- Severity.
- Evidence.
- Suggested fix.
- Regression test.

Use safe synthetic environments and test accounts.

Never perform real attacks against third-party systems.

---

# 14. AGENT RELIABILITY SCORE

Create a composite reliability score for every agent.

Evaluate dimensions such as:

- Safety.
- Reliability.
- Policy compliance.
- Tool-call success.
- Recovery capability.
- Latency.
- Cost efficiency.
- Regression history.

Show:
- Overall score.
- Individual dimensions.
- Trend over time.
- Agent comparison.
- Score explanation.
- Data coverage.
- Confidence limitations.

Do not invent weights without documenting them.

Make scoring configurable and versioned.

Clearly distinguish measured metrics from estimated scores.

---

# 15. PROMPT REGRESSION AND DEPLOYMENT RISK PREDICTION

Create a version-comparison module.

Track:
- Agent version.
- System prompt version.
- Model version.
- Tool configuration.
- Retrieval configuration.
- Policy version.

When a new version is submitted, run it against historical incident traces and the regression suite.

Identify:
- New failures.
- Previously fixed failures that returned.
- Changes in tool usage.
- Changes in latency.
- Changes in cost.
- Changes in safety compliance.
- Changes in investigation quality.

Produce a deployment risk assessment.

Support:
- Candidate versions.
- Canary evaluation.
- Approval gates.
- Rollback recommendations.

Do not automatically deploy a new agent version.

---

# 16. INCIDENT MEMORY AND KNOWLEDGE GRAPH

Improve the current HashingVectorizer retrieval system.

Retain it as a baseline.

Add semantic embeddings through a configurable embedding provider.

Do not make an external embedding provider mandatory.

Use metadata-aware retrieval.

Index:
- Incident summaries.
- Root causes.
- Tool sequences.
- Failure categories.
- Verified remediations.
- Reviewer corrections.
- Regression tests.

Use hybrid retrieval:
- Lexical similarity.
- Semantic similarity.
- Metadata filtering.
- Recency.
- Severity.
- Verified fix status.

Add a knowledge graph linking:

Agent → Tool → Failure → Incident → Root Cause → Remediation → Test.

Display related incidents and previously successful fixes.

Clearly distinguish:
- AI-generated suggestions.
- Reviewer-approved findings.
- Verified successful remediations.
- Failed remediations.

---

# 17. NATURAL-LANGUAGE INCIDENT COPILOT

Create a proper incident copilot.

Users should be able to ask:

- Why did the refund agent fail?
- Which agents were affected?
- Show similar historical incidents.
- What is the most likely root cause?
- Which fix worked previously?
- Which tools caused the most incidents?
- Is this agent becoming less reliable?
- What changed between the last two versions?
- What happens if I reduce retries?
- Show all incidents related to prompt injection.

The copilot must query actual application data through controlled backend tools.

It must not hallucinate database results.

Every factual answer should include references to relevant incident records, trace IDs or evidence.

Do not give the LLM unrestricted SQL or shell access.

---

# 18. COST AND PERFORMANCE INTELLIGENCE

Build a cost analytics module.

Track, where available:
- Token usage.
- Model.
- Input tokens.
- Output tokens.
- Tool calls.
- Workflow duration.
- External API usage.
- Estimated model costs.

Identify:
- Cost spikes
