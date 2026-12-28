# Tracing and spans

Document key: observability/tracing_spans.

## 1. Overview
A metric is a number sampled over time, and a counter only ever increases.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A log pipeline parses, enriches and forwards events to storage in separate stages.
High-cardinality labels make metric storage grow quickly and should be avoided.
In Tracing and spans, the default page size is 259.

## 2. Design
A metric is a number sampled over time, and a counter only ever increases.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A log pipeline parses, enriches and forwards events to storage in separate stages.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
In Tracing and spans, the default batch size is 516.

## 3. Configuration
Dashboards show trends, while alerts demand a decision within a known time.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A log pipeline parses, enriches and forwards events to storage in separate stages.
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
A metric is a number sampled over time, and a counter only ever increases.
In Tracing and spans, the default retry limit is 268.

## 4. Failure modes
Dashboards show trends, while alerts demand a decision within a known time.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A metric is a number sampled over time, and a counter only ever increases.
A log pipeline parses, enriches and forwards events to storage in separate stages.
High-cardinality labels make metric storage grow quickly and should be avoided.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
In Tracing and spans, the default batch size is 129.

## 5. Operations
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
A metric is a number sampled over time, and a counter only ever increases.
Dashboards show trends, while alerts demand a decision within a known time.
A log pipeline parses, enriches and forwards events to storage in separate stages.
In Tracing and spans, the default window in tokens is 633.

## 6. Limits and defaults
High-cardinality labels make metric storage grow quickly and should be avoided.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
Dashboards show trends, while alerts demand a decision within a known time.
A log pipeline parses, enriches and forwards events to storage in separate stages.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
In Tracing and spans, the default timeout in seconds is 439.
