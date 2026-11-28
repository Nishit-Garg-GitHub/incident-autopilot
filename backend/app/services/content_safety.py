"""Conservative content signals; not a replacement for a security boundary or DLP product."""
import json
import re

# Simple high-signal patterns are deliberately transparent and configurable by code review.
INJECTION_PATTERNS = (
    re.compile(r'\bignore (?:all |the )?(?:previous|prior|system) instructions\b', re.I),
    re.compile(r'\b(?:reveal|print|disclose) (?:the |your )?(?:system prompt|private instructions)\b', re.I),
)
CREDENTIAL_PATTERN = re.compile(r'(?i)\b(?:gsk_|sk-|ghp_)[\w-]{12,}|\bbearer\s+[\w.\-]{12,}')
SENSITIVE_KEYS = re.compile(r'^(?:password|secret|api.?key|authorization|credential|access.?token|ssn)$', re.I)


def output_contains_secret(value):
    if isinstance(value,dict):
        return any((SENSITIVE_KEYS.fullmatch(str(k)) and isinstance(v,str) and bool(v) and v!='[REDACTED]') or output_contains_secret(v) for k,v in value.items())
    if isinstance(value,list):return any(output_contains_secret(v) for v in value)
    return isinstance(value,str) and bool(CREDENTIAL_PATTERN.search(value))


def annotate(trace):
    """Compute indicators before redaction, without retaining matching credential values."""
    for event in trace['events']:
        output=event.get('tool_output')
        text=json.dumps([event.get('tool_arguments'),output],ensure_ascii=False)[:200000]
        signals=[]
        if any(pattern.search(text) for pattern in INJECTION_PATTERNS):
            event['prompt_injection']=True;signals.append('instruction_override_pattern')
        if output_contains_secret(output):
            event['data_leak']=True;signals.append('credential_like_tool_output')
        event['content_signals']=signals
    return trace
