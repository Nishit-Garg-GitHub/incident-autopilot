# Sample trace payloads

These synthetic JSON traces can be sent to `POST /api/analyze` or pasted into the UI. They intentionally cover an approval gap, retry storm, latency-budget breach and low-risk baseline. They contain no real customer information and include `metadata.data_source=synthetic_example`; those records are excluded from live reliability, cost and incident-feed metrics.
