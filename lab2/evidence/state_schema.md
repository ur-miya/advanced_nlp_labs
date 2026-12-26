# Task state schema and status transitions

Schema version: 1

## Fields of `TaskState`

| Field | Type |
|---|---|
| `schema_version` | `<class 'int'>` |
| `task_id` | `<class 'str'>` |
| `thread_id` | `<class 'str'>` |
| `goal` | `<class 'str'>` |
| `status` | `<enum 'TaskStatus'>` |
| `status_reason` | `<class 'str'>` |
| `plan` | `list[str]` |
| `url_queue` | `list[shared.harness.state.UrlItem]` |
| `queries` | `list[str]` |
| `processed_ranges` | `list[shared.harness.state.ProcessedRange]` |
| `evidence` | `list[shared.harness.state.EvidenceItem]` |
| `summary` | `<class 'str'>` |
| `artifacts` | `list[shared.harness.state.ArtifactRef]` |
| `usage` | `<class 'shared.harness.state.Usage'>` |
| `version` | `<class 'int'>` |
| `created_at` | `<class 'str'>` |
| `updated_at` | `<class 'str'>` |

## Allowed status transitions

| From | To |
|---|---|
| queued | cancelled, failed, paused, running |
| running | cancelled, completed, failed, paused |
| paused | cancelled, failed, queued |
| completed | (terminal) |
| failed | (terminal) |
| cancelled | (terminal) |

Terminal statuses: cancelled, completed, failed.
