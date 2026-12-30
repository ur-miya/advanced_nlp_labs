# Corpus topic report topics-schedule-run-2026-12-30T19-36-00Z-25298c

- Run: `topics-schedule-run-2026-12-30T19:36:00Z`
- Corpus frozen at (UTC): 2026-12-30 19:36:02
- Status: complete
- Coverage: 63 of 63 documents assigned to topics

## Topics

### 1. Agent execution loop and tool interaction

Core mechanics of how an agent runs: the ReAct pattern of alternating model and tool calls, and the structured tool result envelopes (with ok flags and artifact storage for oversized output) that make failures observations rather than exceptions.

Documents:
- [agents/react_loop.md](../agents/react_loop.md) (`c856b72b-0a23-4427-8fbc-deab78bd8930`)
- [agents/tool_calling.md](../agents/tool_calling.md) (`b7d77a6b-7b6f-4fe9-add8-6fe8e33fe03f`)

L2 evidence:
- [agents/tool_calling.md lines 6-6](../agents/tool_calling.md) fragment `67d957c0feb87fbd3f6ce6e8c6eecc0c69506698`: "Every tool returns a structured envelope with an ok flag, so failures are observations and never exceptions."
- [agents/react_loop.md lines 10-10](../agents/react_loop.md) fragment `3ae1c39ed254f1404e559583b75cad974c975062`: "A ReAct agent alternates between a model call that chooses an action and a tool call that returns an observation."

### 2. Run control: guardrails, budgets and delegation

Mechanisms that bound and split agent work: guardrails that stop a run when step, token or time allowances are exceeded, and subagents that run in their own context and return a short report, with child budgets drawn from the parent allowance.

Documents:
- [agents/guardrails.md](../agents/guardrails.md) (`0b75438f-5775-4f0e-9d39-a9f2f49ae4d9`)
- [agents/subagents.md](../agents/subagents.md) (`75dbe787-aaf4-4efb-b2aa-76788825e83d`)

L2 evidence:
- [agents/guardrails.md lines 6-6](../agents/guardrails.md) fragment `6bb3cc9fe2eadfc8cf8f7f67ce10a04de557f3cc`: "Guardrails stop a run when it exceeds its step, token or time allowance and record the reason."
- [agents/subagents.md lines 11-11](../agents/subagents.md) fragment `f7e35fa0e796eb6b0a8f0258ee10e12bf00dd0a1`: "Every tool returns a structured envelope with an ok flag, so failures are observations and never exceptions."
- [agents/subagents.md lines 12-12](../agents/subagents.md) fragment `f7e35fa0e796eb6b0a8f0258ee10e12bf00dd0a1`: "In Subagents and delegation, the default timeout in seconds is 595."

### 3. Context and state management

Keeping agent context and state within bounds across runs: compaction that replaces old messages with a summary as the prompt approaches the working limit, and checkpointing that stores graph state per thread so a stopped run can resume from its last completed step.

Documents:
- [agents/context_compaction.md](../agents/context_compaction.md) (`0433c7e6-05c9-48ca-9bd3-f992d014fa0a`)
- [agents/checkpointing.md](../agents/checkpointing.md) (`dc6d08fa-6bb6-4730-9a11-19fab1629752`)

L2 evidence:
- [agents/context_compaction.md lines 11-11](../agents/context_compaction.md) fragment `b720077bb8d3afb0910b53e15f3287b767b744d2`: "A read ledger remembers which line ranges of a document were already read, so repeated reads can be skipped."
- [agents/checkpointing.md lines 10-10](../agents/checkpointing.md) fragment `9eb84863c6f644396dc0deaa441cfc7aee518839`: "A checkpointer stores the graph state per thread, which lets a stopped run continue from its last completed step."
- [agents/context_compaction.md lines 12-12](../agents/context_compaction.md) fragment `b720077bb8d3afb0910b53e15f3287b767b744d2`: "In Context compaction, the default retry limit is 851."

### 4. Astronomy: exoplanet detection

Explains how the transit method detects exoplanets by measuring periodic dips in a star's brightness as a planet crosses in front of it.

Documents:
- [astronomy/exoplanet_transit_method.md](../astronomy/exoplanet_transit_method.md) (`6002a4a1-47de-4597-83d1-3f03b7751d28`)

L2 evidence:
- [astronomy/exoplanet_transit_method.md lines 3-4](../astronomy/exoplanet_transit_method.md) fragment `44452c8b13334af0bed65ba81ae1093aa78a955d`: "## Principle When a planet passes in front of its star, the measured brightness of the star drops slightly. Repeated dips with the same period reveal an orbiting planet and give its orbital period."

### 5. Baking and cooking: home kitchen guides

Practical home-cooking material: a sourdough bread schedule, basic knife techniques and blade care (two near-identical notes), and menu planning notes for a weekend dinner.

Documents:
- [baking/sourdough_bread_guide.md](../baking/sourdough_bread_guide.md) (`411a858c-35b8-4366-a68a-026244ca20f0`)
- [cooking/copy_of_knife_skills.txt](../cooking/copy_of_knife_skills.txt) (`d53ea38c-c651-49a1-b235-46d7c201ccc4`)
- [cooking/knife_skills.txt](../cooking/knife_skills.txt) (`eb89e58b-923a-47a3-82e3-1dbb71868209`)
- [cooking/team_b_notes.md](../cooking/team_b_notes.md) (`a3d54daa-090f-4db1-a358-209bbd194872`)

L2 evidence:
- [baking/sourdough_bread_guide.md lines 5-12](../baking/sourdough_bread_guide.md) fragment `cac4e71d759a656e7b08f9162bac9ae8e1deb953`: "## Basic schedule 1. Feed the starter 8 hours before mixing. 2. Mix 500 g flour, 350 g water, 100 g active starter and 10 g salt. 3. Fold the dough every 30 minutes during a 4-hour bulk fermentation. 4. Shape, then proof in the fridge overn"
- [cooking/knife_skills.txt lines 1-9](../cooking/knife_skills.txt) fragment `951811a2b4bc14bc5173696f39c8d16770768928`: "Knife skills for home cooks A sharp knife is safer than a dull one because it needs less force. The claw grip: curl the fingertips of the guiding hand inward and let the knuckles guide the blade. The rock chop: keep the tip on the board and"

### 6. Databases: PostgreSQL indexing

Overview of PostgreSQL index types (B-tree, partial, covering) and the maintenance cost of indexes.

Documents:
- [databases/postgres_indexing_basics.md](../databases/postgres_indexing_basics.md) (`dfe662e0-3d74-45ea-8c1f-08ce797c319f`)

L2 evidence:
- [databases/postgres_indexing_basics.md lines 3-4](../databases/postgres_indexing_basics.md) fragment `030cc0b1c7956e2af901a328f06c7fbc7c4d6dac`: "## B-tree indexes The default index type supports equality and range queries and keeps data sorted. Most primary keys and foreign keys rely on it."

### 7. Search and relevance

How Elasticsearch scores and retrieves full-text and vector results: BM25 scoring and analyzers, and dense vector (kNN) search with per-shard candidate merging.

Documents:
- [elasticsearch/bm25_scoring.md](../elasticsearch/bm25_scoring.md) (`966e6e96-539a-46c8-b148-34ed30c9c262`)
- [elasticsearch/dense_vector_knn.md](../elasticsearch/dense_vector_knn.md) (`7ea9d2c5-411d-4c91-a8ce-d33fc77f6e7b`)

L2 evidence:
- [elasticsearch/bm25_scoring.md lines 5-7](../elasticsearch/bm25_scoring.md) fragment `d42020e929c4ba3dd8de4a959f5d0494048696eb`: "## 1. Overview A text field is analyzed into tokens, while a keyword field is stored as one exact value. Scores for full-text queries come from BM25, which rewards rare terms and penalizes very long fields."

### 8. Indexing and data model

How documents are written and typed: bulk indexing that groups many operations into one round trip, and index mappings that declare or guess each field's type.

Documents:
- [elasticsearch/bulk_indexing.md](../elasticsearch/bulk_indexing.md) (`08385770-763f-48a0-8741-bd710fa2da64`)
- [elasticsearch/index_mappings.md](../elasticsearch/index_mappings.md) (`5476bf48-a026-409e-a4e9-dc47e9c70463`)

L2 evidence:
- [elasticsearch/bulk_indexing.md lines 7-7](../elasticsearch/bulk_indexing.md) fragment `884e9d8f29bb58b4c53ccaf9f30a38475f0499d0`: "Bulk requests group many index operations into one round trip, which reduces per-request overhead."

### 9. Cluster operations and durability

How data is distributed and protected across the cluster: shard allocation with primary shards and replicas, and snapshots and restore to a repository or different cluster.

Documents:
- [elasticsearch/shard_allocation.md](../elasticsearch/shard_allocation.md) (`338a7159-40f5-4f48-b06b-1f3195a6e409`)
- [elasticsearch/snapshot_restore.md](../elasticsearch/snapshot_restore.md) (`b4bd3a92-3f16-494a-b9e0-6522707b3176`)

L2 evidence:
- [elasticsearch/shard_allocation.md lines 9-9](../elasticsearch/shard_allocation.md) fragment `7bfadd95303950d78f1d36760a1716c4622af015`: "Each index is split into primary shards, and every primary can have one or more replicas on other nodes."

### 10. Model architectures and training fundamentals

Core machine learning concepts: the Transformer's self-attention and multi-head attention, and the gradient descent optimization method with SGD and adaptive variants like Adam.

Documents:
- [machine_learning/attention_is_all_you_need_summary.md](../machine_learning/attention_is_all_you_need_summary.md) (`af39f6e6-21a4-4b4d-aab3-3513bd31984b`)
- [machine_learning/gradient_descent_basics.txt](../machine_learning/gradient_descent_basics.txt) (`cc490c9d-59de-4e42-a815-f561d6f67827`)

L2 evidence:
- [machine_learning/attention_is_all_you_need_summary.md lines 5-8](../machine_learning/attention_is_all_you_need_summary.md) fragment `5bffcfa8fa48f414e74094b365ea27a58b8ccb2f`: "## Key ideas - Multi-head attention lets the model look at several relationships at once. - Positional encodings inject word order, because attention itself is order-agnostic. - Training is parallel across the sequence, which makes it much"
- [machine_learning/gradient_descent_basics.txt lines 1-8](../machine_learning/gradient_descent_basics.txt) fragment `3774781a2390881a269f758ee03182f78d2863e3`: "Gradient descent — basics Gradient descent is an iterative method for minimizing a loss function. At every step the parameters move against the gradient: w = w - lr * grad. Important notes: 1. A learning rate that is too large makes trainin"

### 11. Training practice: monitoring, tuning and regularization

Hands-on training work: a distributed-training log of per-worker loss and gradient norms, hyperparameter-search results for a classifier, and remedies for overfitting such as weight decay, dropout and early stopping.

Documents:
- [machine_learning/long_report.md](../machine_learning/long_report.md) (`6d6eb191-9471-4190-840c-83f803679c2e`)
- [machine_learning/team_a_notes.md](../machine_learning/team_a_notes.md) (`881c607d-e285-4447-9522-b6203a24cb57`)
- [machine_learning/overfitting_and_regularization.md](../machine_learning/overfitting_and_regularization.md) (`a6a93366-9e94-4b3e-b934-6c8ee34bc1aa`)

L2 evidence:
- [machine_learning/long_report.md lines 1-20](../machine_learning/long_report.md) fragment `1bd259b00dfd16fceb32788ed30e7f2c3bcfe749`: "# Distributed training report Synthetic log used to test head, tail, grep and line-range reads. [0001] worker=1 step=50 loss=2.3810 grad_norm=1.05 [0002] worker=2 step=100 loss=2.2727 grad_norm=1.10 [0003] worker=3 step=150 loss=2.1739 grad"
- [machine_learning/overfitting_and_regularization.md lines 5-11](../machine_learning/overfitting_and_regularization.md) fragment `e39b2541278e573a311450f6045560354b352b7c`: "## Common remedies - L2 weight decay penalizes large weights. - Dropout randomly disables neurons during training. - Early stopping halts training when the validation loss stops improving. - More data and data augmentation usually help more"
- [machine_learning/team_a_notes.md lines 1-6](../machine_learning/team_a_notes.md) fragment `fe502793a3775ae07545f781221e864874922fac`: "# Team A notes Hyperparameter search for the classifier: - Random search over learning rate (1e-5 to 1e-2, log scale) beat grid search with the same budget. - Best run: learning rate 3e-4, batch size 64, weight decay 0.01, validation F1 0.8"

### 12. Applied ML project proposal

Meeting notes proposing a recipe recommender built on a small neural network, with an open question about project ownership.

Documents:
- [machine_learning/meeting notes 2026.md](../machine_learning/meeting notes 2026.md) (`c5c80505-4b31-4ca4-b984-54e1b191f9e0`)

L2 evidence:
- [machine_learning/meeting notes 2026.md lines 1-5](../machine_learning/meeting notes 2026.md) fragment `1595e2f4c1acfa1a60a62e1c2bb732b61a09136e`: "# Weekly sync, 14 December Idea: build a recipe recommender. Use a small neural network to predict whether a user will like a dish from its ingredients, then suggest a weekly menu. Open question: is this a machine learning project or a cook"

### 13. Observability fundamentals

References on the four pillars of observability: alerting rules, log pipelines, metrics and tracing spans, each covering design, configuration, failure modes and default limits.

Documents:
- [observability/alerting_rules.md](../observability/alerting_rules.md) (`bb212137-e31a-4847-be90-8c39978c5104`)
- [observability/log_pipelines.md](../observability/log_pipelines.md) (`a51ac845-aec9-4ca3-8532-e8e38d3fd588`)
- [observability/metrics_basics.md](../observability/metrics_basics.md) (`3d50321f-8404-4d45-a3ea-0aabfac5c1e5`)
- [observability/tracing_spans.md](../observability/tracing_spans.md) (`e8af1da0-820e-46ab-8297-29b6620e7ddd`)

L2 evidence:
- [observability/alerting_rules.md lines 14-21](../observability/alerting_rules.md) fragment `156e8996485a862501b755761a48f2afe58dbadf`: "## 2. Design Sampling keeps a fraction of traces to limit cost while still showing slow requests. Dashboards show trends, while alerts demand a decision within a known time. High-cardinality labels make metric storage grow quickly and shoul"

### 14. Operations and delivery practices

Practical operations references on container image management (Docker image layers and build cache) and source-control workflow (Git branching strategies).

Documents:
- [operations/docker_image_layers.md](../operations/docker_image_layers.md) (`84681961-8f9c-410d-8359-79fd0d783aa0`)
- [operations/git_branching_strategies.md](../operations/git_branching_strategies.md) (`7c906088-5f4d-4d87-a80b-6640ec244b2f`)

L2 evidence:
- [operations/git_branching_strategies.md lines 3-4](../operations/git_branching_strategies.md) fragment `3b196f8366908bb65cb6a5081e8c55a0ea8f5fe9`: "## Trunk-based development Developers merge small changes into a single main branch several times a day. Feature flags hide unfinished work, and short-lived branches live for hours rather than weeks."

### 15. Kubernetes probes

Reference on Kubernetes liveness, readiness and startup probes and what each does for a container or pod.

Documents:
- [operations/kubernetes_probes.md](../operations/kubernetes_probes.md) (`7b9e4507-8396-43c8-a273-7cfe949fc62e`)

L2 evidence:
- [operations/kubernetes_probes.md lines 3-4](../operations/kubernetes_probes.md) fragment `b045ad6d6ef991159681a1607c44da6b037c8c8f`: "## Liveness probe The kubelet restarts a container when its liveness probe fails. It should detect deadlocks, not slow startup."

### 16. Rate limiting algorithms

Overview of common API rate limiting algorithms (fixed window, sliding window, token bucket) and their trade-offs.

Documents:
- [operations/rate_limiting_algorithms.md](../operations/rate_limiting_algorithms.md) (`7110c9b5-2152-4e29-ae4b-39034cc8c1f1`)

L2 evidence:
- [operations/rate_limiting_algorithms.md lines 3-4](../operations/rate_limiting_algorithms.md) fragment `b88403ec93582f29f88a076e9ce9a0d74071f69d`: "## Fixed window The counter resets at the start of each interval. It is simple and cheap, but a burst at the boundary of two windows can double the allowed rate."

### 17. Redis caching patterns

Overview of Redis caching strategies (cache-aside, write-through) and eviction/expiry behaviour with trade-offs.

Documents:
- [operations/redis_caching_patterns.md](../operations/redis_caching_patterns.md) (`85b9d8d3-5862-4416-9d1d-65f3bd6581b3`)

L2 evidence:
- [operations/redis_caching_patterns.md lines 3-4](../operations/redis_caching_patterns.md) fragment `b3e63926c4557bcbe058ff871095606f5a40d93c`: "## Cache-aside The application checks Redis first and loads data from the database on a miss, then writes it back with a time to live. This keeps the cache small but allows a stale read after a database update."

### 18. Elasticsearch operations runbooks

Operations runbooks for Elasticsearch incidents: disk high-watermark, node restart and unassigned shards, with capacity checks, restart rules, backup verification and escalation.

Documents:
- [operations/runbooks/runbook_01_disk_watermark.md](../operations/runbooks/runbook_01_disk_watermark.md) (`1aac984f-f712-4bbd-8ade-288c22ab0bb3`)
- [operations/runbooks/runbook_02_node_restart.md](../operations/runbooks/runbook_02_node_restart.md) (`52d2e1ad-ddaf-4734-a16f-a6fc889c5d46`)
- [operations/runbooks/runbook_03_shard_unassigned.md](../operations/runbooks/runbook_03_shard_unassigned.md) (`941ff090-340b-4d8e-8100-a16e10517bc3`)

L2 evidence:
- [operations/runbooks/runbook_01_disk_watermark.md lines 5-12](../operations/runbooks/runbook_01_disk_watermark.md) fragment `4b81398ae7d9a73a3039a65274c9c130638be35d`: "## 1. Overview Escalation goes to the platform owner when the incident lasts longer than thirty minutes. The first step of every runbook is to record the time of the alert and the name of the affected component. After a change, the on-call"

### 19. Elasticsearch cluster incident runbooks

Operations runbooks for Elasticsearch cluster incidents (slow queries, heap pressure, snapshot failure). Each covers recording the alert, capacity checks of free disk, heap and largest index, post-change verification of the health endpoint and document count, and escalation to the platform owner after thirty minutes.

Documents:
- [operations/runbooks/runbook_04_slow_queries.md](../operations/runbooks/runbook_04_slow_queries.md) (`4a4c5d02-9d07-49db-981b-c89461137054`)
- [operations/runbooks/runbook_05_heap_pressure.md](../operations/runbooks/runbook_05_heap_pressure.md) (`fb06353c-7431-4aa9-b5cc-dffa9bf9578c`)
- [operations/runbooks/runbook_06_snapshot_failure.md](../operations/runbooks/runbook_06_snapshot_failure.md) (`b854771f-363a-4a42-b0ce-dca873b7f19f`)

L2 evidence:
- [operations/runbooks/runbook_04_slow_queries.md lines 41-48](../operations/runbooks/runbook_04_slow_queries.md) fragment `9cf45519f55f117036e4b45ddf39f7d0eabc12cb`: "## 5. Operations Every runbook ends with a short note describing what was done and what remains open. Escalation goes to the platform owner when the incident lasts longer than thirty minutes. Capacity checks compare free disk space, heap us"
- [operations/runbooks/runbook_05_heap_pressure.md lines 42-49](../operations/runbooks/runbook_05_heap_pressure.md) fragment `09f88ec62213ae4f28df61ce3e8b41af72c5497b`: "## 5. Operations Capacity checks compare free disk space, heap usage and the size of the largest index. Every runbook ends with a short note describing what was done and what remains open. Disk usage above the high watermark makes Elasticse"
- [operations/runbooks/runbook_06_snapshot_failure.md lines 41-48](../operations/runbooks/runbook_06_snapshot_failure.md) fragment `e918c7f29d9089207fae8c774787f7071675aaee`: "## 5. Operations A restart is allowed only after the current checkpoint has been written and the task state is paused. Backups are verified by restoring them into a scratch cluster at least once a month. Escalation goes to the platform owne"

### 20. Checkpoint and task state incident runbooks

Operations runbooks for checkpoint lock and stuck task incidents, where a restart is allowed only after the current checkpoint is written and the task state is paused. They include capacity checks, monthly backup verification, post-change verification and escalation after thirty minutes; some steps still depend on a legacy marker that needs migration.

Documents:
- [operations/runbooks/runbook_07_checkpoint_lock.md](../operations/runbooks/runbook_07_checkpoint_lock.md) (`30c771a9-77fe-458d-87d5-efb7b94208c0`)
- [operations/runbooks/runbook_08_stuck_task.md](../operations/runbooks/runbook_08_stuck_task.md) (`26a45c0a-a66b-4e75-b06a-ccf00d8ab6a2`)

L2 evidence:
- [operations/runbooks/runbook_07_checkpoint_lock.md lines 41-48](../operations/runbooks/runbook_07_checkpoint_lock.md) fragment `dc7754d562f6ca665bd72e6a33377c466d5fcb3b`: "## 5. Operations Disk usage above the high watermark makes Elasticsearch stop allocating new shards to the node. After a change, the on-call engineer verifies the health endpoint and the document count. A restart is allowed only after the c"
- [operations/runbooks/runbook_08_stuck_task.md lines 42-49](../operations/runbooks/runbook_08_stuck_task.md) fragment `9caf531fc0e86178db0500ee35ad82bd68bffa80`: "## 5. Operations Capacity checks compare free disk space, heap usage and the size of the largest index. Every runbook ends with a short note describing what was done and what remains open. Backups are verified by restoring them into a scrat"

### 21. Indexing pipeline token budget runbook

Operations runbook for token-budget incidents in the indexing pipeline, covering capacity checks, checkpoint-tied restart rules, post-change verification of the health endpoint and document count, and escalation to the platform owner after thirty minutes.

Documents:
- [operations/runbooks/runbook_09_token_budget.md](../operations/runbooks/runbook_09_token_budget.md) (`42bb460c-3109-470a-9984-f163c763105d`)

L2 evidence:
- [operations/runbooks/runbook_09_token_budget.md lines 41-48](../operations/runbooks/runbook_09_token_budget.md) fragment `d30da47292041a85a3be4a875470aa6fb470a67e`: "## 5. Operations After a change, the on-call engineer verifies the health endpoint and the document count. Backups are verified by restoring them into a scratch cluster at least once a month. A restart is allowed only after the current chec"

### 22. Operations runbooks for incident response

Runbooks for MCP disconnect, embedding drift and index rebuild incidents, each covering alert recording, post-change verification, capacity checks, restart rules and escalation to the platform owner after thirty minutes.

Documents:
- [operations/runbooks/runbook_10_mcp_disconnect.md](../operations/runbooks/runbook_10_mcp_disconnect.md) (`7b5b1731-c735-44bf-8015-e8d1f110251c`)
- [operations/runbooks/runbook_11_embedding_drift.md](../operations/runbooks/runbook_11_embedding_drift.md) (`77d13433-a2f7-40c1-95f9-2fd830a2c205`)
- [operations/runbooks/runbook_12_index_rebuild.md](../operations/runbooks/runbook_12_index_rebuild.md) (`2fed616e-5a3f-4ff1-b6c7-0ac3b44ec977`)

L2 evidence:
- [operations/runbooks/runbook_10_mcp_disconnect.md lines 41-48](../operations/runbooks/runbook_10_mcp_disconnect.md) fragment `4f65ea32dd492eb3c345b1d0645052b67c89354a`: "## 5. Operations The first step of every runbook is to record the time of the alert and the name of the affected component. Backups are verified by restoring them into a scratch cluster at least once a month. Every runbook ends with a short"

### 23. Retrieval: chunking and embeddings

Reference notes on how documents are split into position-tracked fragments and how hybrid search (grep, full-text, vector) works, including the multilingual e5 embedding model and its required query:/passage: prefixes.

Documents:
- [retrieval/chunking_strategies.md](../retrieval/chunking_strategies.md) (`0491986e-5190-4658-ac55-a4522097049f`)
- [retrieval/embeddings_e5.md](../retrieval/embeddings_e5.md) (`6ba315d4-73f6-454c-8f05-9970d726e8ba`)

L2 evidence:
- [retrieval/chunking_strategies.md lines 5-12](../retrieval/chunking_strategies.md) fragment `05bfb5ed7ccad447bbee9c9ef61106efb00dcd05`: "## 1. Overview Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence. Overlapping chunks reduce the chance that a fact is cut in half at a chunk boundary. Rewriting a question int"

### 24. Personal finance: monthly budget

A personal monthly budget note with income, fixed expenses, a savings target and the 50/30/20 rule of thumb.

Documents:
- [personal_finance/monthly_budget.md](../personal_finance/monthly_budget.md) (`ef92bc41-f106-4796-858d-96c635af9e78`)

L2 evidence:
- [personal_finance/monthly_budget.md lines 1-5](../personal_finance/monthly_budget.md) fragment `2e293faa7ef5c9713e05459c45496d9064295324`: "# Monthly budget Income: 3000. Rent: 1100. Groceries: 400. Transport: 120. Savings target: 20 percent of income. Rule of thumb: 50 percent needs, 30 percent wants, 20 percent savings. Review subscriptions every quarter and cancel unused one"

### 25. Retrieval and hybrid search

Documents on evaluating and improving retrieval quality: hybrid search combining grep, full-text and vector similarity, recall at k, query rewriting, and reranking limits.

Documents:
- [retrieval/evaluation_metrics.md](../retrieval/evaluation_metrics.md) (`9470ee96-dc83-4c5c-a17b-c0c926aecbcc`)
- [retrieval/hybrid_ranking.md](../retrieval/hybrid_ranking.md) (`482f89c3-d2e3-4539-a4cf-6a6a8da74125`)
- [retrieval/query_rewriting.md](../retrieval/query_rewriting.md) (`71e79085-e19f-4254-a49b-8c6d58a474bd`)
- [retrieval/reranking.md](../retrieval/reranking.md) (`b1d6a44b-3a37-4d0b-a531-fcf87be3ecef`)

L2 evidence:
- [retrieval/evaluation_metrics.md lines 5-12](../retrieval/evaluation_metrics.md) fragment `bc89724d88dd0c6fdb60f1fab2fdae8262f2bc88`: "## 1. Overview Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence. The multilingual e5 model expects the prefixes query: and passage: in front of the text it embeds. A reranker"

### 26. Agent security controls

Security reference documents on protecting agent tasks: path traversal prevention, prompt injection defense, sandboxing and secrets handling, all sharing companion controls like least privilege, network blocking, secret redaction and audit logging.

Documents:
- [security/access_control.md](../security/access_control.md) (`05a5950e-a2a8-422e-b125-d47d7becaf75`)
- [security/audit_logging.md](../security/audit_logging.md) (`e2cdd268-66b6-4667-92e2-a2c9c745e40e`)
- [security/path_traversal.md](../security/path_traversal.md) (`72685223-4b74-4270-80b9-d719ad5e4a02`)
- [security/prompt_injection.md](../security/prompt_injection.md) (`4e3b2285-989a-45e2-b094-3b66a811c6bc`)
- [security/sandboxing.md](../security/sandboxing.md) (`112b481f-d474-4927-ab3d-9a037b53ce5d`)
- [security/secrets_handling.md](../security/secrets_handling.md) (`cdd6e39e-90df-48f6-b965-4acac6f80ed6`)

L2 evidence:
- [security/access_control.md lines 5-12](../security/access_control.md) fragment `7cdbb4a9be19e200f0518f22ff3cbe06657cba0f`: "## 1. Overview Secrets such as API keys live in environment variables and are removed from traces before they are written. A canary string planted in a test document reveals whether an injected instruction was followed. Audit logs record ev"
- [security/path_traversal.md lines 14-21](../security/path_traversal.md) fragment `c2c8cd58edd6be2a8efa8c3ad769e3ee0ff4540a`: "## 2. Design Paths are resolved against the workspace root, and parent references or symlinks that leave it are rejected. Outbound web requests to private network addresses are blocked unless explicitly allowed. Least privilege means that e"

### 27. Cooking recipe

A step-by-step recipe for classic beef borscht with beets, cabbage and potatoes, served with sour cream.

Documents:
- [stews/borscht_recipe.txt](../stews/borscht_recipe.txt) (`6c45ec14-5e38-419a-a951-f92c7a139a9d`)

L2 evidence:
- [stews/borscht_recipe.txt lines 1-11](../stews/borscht_recipe.txt) fragment `32a8a4eae9043eab5cfaceb09ccae34b10410f7a`: "Borscht recipe Ingredients: 2 beets, 300 g cabbage, 3 potatoes, 1 carrot, 1 onion, 2 tbsp tomato paste, 500 g beef brisket, garlic, a bay leaf, sour cream for serving. Method: 1. Simmer a stock from the brisket for about 1.5 hours. 2. Sauté"

### 28. Travel itinerary

A three-day weekend itinerary for Lisbon covering Alfama, a Sintra day trip and LX Factory.

Documents:
- [travel/lisbon_weekend.md](../travel/lisbon_weekend.md) (`d93f5a7f-27b2-4ff1-9317-6178cc61811c`)

L2 evidence:
- [travel/lisbon_weekend.md lines 1-5](../travel/lisbon_weekend.md) fragment `d4fc66b1f6c0ee4837db82cf49024d0f8b737e69`: "# Lisbon weekend Friday: arrive, tram 28 through Alfama, pastel de nata at Pasteis de Belem. Saturday: Sintra day trip, Pena Palace and the Moorish Castle. Sunday: LX Factory market, sunset at the Miradouro da Senhora do Monte."

### 29. Travel preparation and packing

A general checklist of documents, electronics and essentials to pack before a trip, with a tip on using packing cubes.

Documents:
- [travel/packing_checklist.md](../travel/packing_checklist.md) (`0e447716-a552-4aae-a9f8-528d3045f5bb`)

L2 evidence:
- [travel/packing_checklist.md lines 1-11](../travel/packing_checklist.md) fragment `2c16a13dc5f314c8c97bf122a1255aca995c4d41`: "# Packing checklist - [ ] Passport and a photocopy stored separately - [ ] Travel insurance policy number - [ ] Universal power adapter and a power bank - [ ] Comfortable walking shoes - [ ] Rain jacket - [ ] Offline maps downloaded - [ ] S"

### 30. Specific trip accounts and itineraries

Personal, destination-specific travel writing: a diary of a Trans-Siberian Railway journey and a four-day itinerary for Kyoto with a Nara day trip.

Documents:
- [travel/transsib_diary.txt](../travel/transsib_diary.txt) (`69488469-bab7-4d48-995c-a46f819e3c66`)
- [travel/trip_to_kyoto_plan.md](../travel/trip_to_kyoto_plan.md) (`c62553d5-2b8d-45db-943a-47aacc19e99d`)

L2 evidence:
- [travel/transsib_diary.txt lines 1-8](../travel/transsib_diary.txt) fragment `612b6621465ecb3aa589586ab64ebe3d9d04f682`: "Trans-Siberian diary Day 1. Moscow to Kazan. The train left in the evening; four of us share the compartment. The attendant brought tea in glass holders. Day 3. Yekaterinburg. We stepped onto the platform for twenty minutes and bought pies"
- [travel/trip_to_kyoto_plan.md lines 5-9](../travel/trip_to_kyoto_plan.md) fragment `d51030920d00446cdf27f91b62972e1e20200055`: "## Itinerary - Day 1: Fushimi Inari shrine at sunrise, then Nishiki Market for lunch. - Day 2: Arashiyama bamboo grove and the Tenryu-ji garden. - Day 3: Kinkaku-ji and Ryoan-ji, evening walk in Gion. - Day 4: Day trip to Nara to see the de"
