# Log pipelines

Document key: observability/log_pipelines.

## 1. Overview
High-cardinality labels make metric storage grow quickly and should be avoided.
Dashboards show trends, while alerts demand a decision within a known time.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A log pipeline parses, enriches and forwards events to storage in separate stages.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
In Log pipelines, the default timeout in seconds is 359.

## 2. Design
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A log pipeline parses, enriches and forwards events to storage in separate stages.
A metric is a number sampled over time, and a counter only ever increases.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
High-cardinality labels make metric storage grow quickly and should be avoided.
In Log pipelines, the default window in tokens is 49.

## 3. Configuration
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
Dashboards show trends, while alerts demand a decision within a known time.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
High-cardinality labels make metric storage grow quickly and should be avoided.
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
A log pipeline parses, enriches and forwards events to storage in separate stages.
In Log pipelines, the default timeout in seconds is 464.

## 4. Failure modes
A metric is a number sampled over time, and a counter only ever increases.
High-cardinality labels make metric storage grow quickly and should be avoided.
A log pipeline parses, enriches and forwards events to storage in separate stages.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
In Log pipelines, the default window in tokens is 186.

## 5. Operations
An alert should fire on a symptom that a person must act on, not on every internal fluctuation.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
A metric is a number sampled over time, and a counter only ever increases.
Structured logs carry fields such as level, component and task_id, so they can be filtered without parsing prose.
A log pipeline parses, enriches and forwards events to storage in separate stages.
Dashboards show trends, while alerts demand a decision within a known time.
In Log pipelines, the default window in tokens is 64.

## 6. Limits and defaults
A log pipeline parses, enriches and forwards events to storage in separate stages.
Sampling keeps a fraction of traces to limit cost while still showing slow requests.
A trace is a tree of spans, and each span records the start time, the duration and the parent span.
High-cardinality labels make metric storage grow quickly and should be avoided.
A metric is a number sampled over time, and a counter only ever increases.
Dashboards show trends, while alerts demand a decision within a known time.
In Log pipelines, the default timeout in seconds is 282.
