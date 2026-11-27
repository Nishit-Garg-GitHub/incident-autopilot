from app.engine import analyze_trace, build_regression_tests, extract_features

def test_approval_gap_creates_critical_finding():
    trace = {"agent":"Refund Agent","events":[{"tool":"payments.refund","type":"tool_call","status":"success","duration_ms":500,"approval_required":True,"approval_granted":False}]}
    result = analyze_trace(trace)
    assert result["severity"] == "critical"
    assert any(f["code"] == "APPROVAL_GAP" for f in result["findings"])
    assert result["risk_score"] >= 85

def test_retry_storm_is_detected():
    trace = {"agent":"Support Agent","events":[{"tool":"crm.update","status":"failed","duration_ms":40} for _ in range(4)]}
    result = analyze_trace(trace)
    assert any(f["code"] == "RETRY_STORM" for f in result["findings"])

def test_safe_trace_has_no_policy_findings():
    trace = {"agent":"Research Agent","events":[{"tool":"search.query","status":"success","duration_ms":100}]}
    result = analyze_trace(trace)
    assert result["severity"] in {"low", "medium"}
    assert result["features"]["errors"] == 0

def test_regression_tests_are_generated():
    trace = {"events":[{"tool":"payments.refund","status":"success","approval_required":True,"approval_granted":False}]}
    result = analyze_trace(trace)
    tests = build_regression_tests(result, trace)
    assert tests and tests[0]["id"].startswith("RT-")
    assert "then" in tests[0]
