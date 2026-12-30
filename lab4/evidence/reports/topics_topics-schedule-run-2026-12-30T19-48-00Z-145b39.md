# Corpus topic report topics-schedule-run-2026-12-30T19-48-00Z-145b39

- Run: `topics-schedule-run-2026-12-30T19:48:00Z`
- Corpus frozen at (UTC): 2026-12-30 19:48:02
- Status: complete
- Coverage: 64 of 64 documents assigned to topics

## Topics

### 1. Agent execution loop

The core ReAct pattern where a model call chooses an action and a tool call returns an observation, plus the structured tool result envelopes that make failures observations rather than exceptions.

Documents:
- [agents/react_loop.md](../agents/react_loop.md) (`c856b72b-0a23-4427-8fbc-deab78bd8930`)
- [agents/tool_calling.md](../agents/tool_calling.md) (`b7d77a6b-7b6f-4fe9-add8-6fe8e33fe03f`)

L2 evidence:
- [agents/react_loop.md lines 10-10](../agents/react_loop.md) fragment `3ae1c39ed254f1404e559583b75cad974c975062`: "A ReAct agent alternates between a model call that chooses an action and a tool call that returns an observation."

### 2. Context and state management

Mechanisms that keep agent context within bounds and preserve run state: compaction replaces old messages with a summary, and a checkpointer stores graph state per thread so a stopped run can resume.

Documents:
- [agents/context_compaction.md](../agents/context_compaction.md) (`0433c7e6-05c9-48ca-9bd3-f992d014fa0a`)
- [agents/checkpointing.md](../agents/checkpointing.md) (`dc6d08fa-6bb6-4730-9a11-19fab1629752`)

L2 evidence:
- [agents/context_compaction.md lines 10-10](../agents/context_compaction.md) fragment `b720077bb8d3afb0910b53e15f3287b767b744d2`: "A checkpointer stores the graph state per thread, which lets a stopped run continue from its last completed step."

### 3. Run control and delegation

Guardrails that stop a run when it exceeds its step, token or time allowance and record the reason, and subagents that run in their own context and return a short report instead of their whole history.

Documents:
- [agents/guardrails.md](../agents/guardrails.md) (`0b75438f-5775-4f0e-9d39-a9f2f49ae4d9`)
- [agents/subagents.md](../agents/subagents.md) (`75dbe787-aaf4-4efb-b2aa-76788825e83d`)

L2 evidence:
- [agents/guardrails.md lines 6-6](../agents/guardrails.md) fragment `6bb3cc9fe2eadfc8cf8f7f67ce10a04de557f3cc`: "Guardrails stop a run when it exceeds its step, token or time allowance and record the reason."

### 4. Cooking and food preparation

Practical home-cooking guidance: a sourdough bread schedule, basic knife skills and blade care (two near-identical notes), menu planning for a weekend dinner, and a step-by-step recipe for classic beef borscht with beets, cabbage and potatoes.

Documents:
- [baking/sourdough_bread_guide.md](../baking/sourdough_bread_guide.md) (`411a858c-35b8-4366-a68a-026244ca20f0`)
- [cooking/copy_of_knife_skills.txt](../cooking/copy_of_knife_skills.txt) (`d53ea38c-c651-49a1-b235-46d7c201ccc4`)
- [cooking/knife_skills.txt](../cooking/knife_skills.txt) (`eb89e58b-923a-47a3-82e3-1dbb71868209`)
- [cooking/team_b_notes.md](../cooking/team_b_notes.md) (`a3d54daa-090f-4db1-a358-209bbd194872`)
- [stews/borscht_recipe.txt](../stews/borscht_recipe.txt) (`6c45ec14-5e38-419a-a951-f92c7a139a9d`)

L2 evidence:
- [baking/sourdough_bread_guide.md lines 5-12](../baking/sourdough_bread_guide.md) fragment `cac4e71d759a656e7b08f9162bac9ae8e1deb953`: "## Basic schedule 1. Feed the starter 8 hours before mixing. 2. Mix 500 g flour, 350 g water, 100 g active starter and 10 g salt. 3. Fold the dough every 30 minutes during a 4-hour bulk fermentation. 4. Shape, then proof in the fridge overn"
- [stews/borscht_recipe.txt lines 1-11](../stews/borscht_recipe.txt) fragment `32a8a4eae9043eab5cfaceb09ccae34b10410f7a`: "Borscht recipe Ingredients: 2 beets, 300 g cabbage, 3 potatoes, 1 carrot, 1 onion, 2 tbsp tomato paste, 500 g beef brisket, garlic, a bay leaf, sour cream for serving. Method: 1. Simmer a stock from the brisket for about 1.5 hours. 2. Sauté"

### 5. Astronomy: exoplanet detection

Explains the transit method for detecting exoplanets via periodic dips in a star's brightness, what it reveals, and its limitations.

Documents:
- [astronomy/exoplanet_transit_method.md](../astronomy/exoplanet_transit_method.md) (`6002a4a1-47de-4597-83d1-3f03b7751d28`)

L2 evidence:
- [astronomy/exoplanet_transit_method.md lines 3-4](../astronomy/exoplanet_transit_method.md) fragment `44452c8b13334af0bed65ba81ae1093aa78a955d`: "## Principle When a planet passes in front of its star, the measured brightness of the star drops slightly. Repeated dips with the same period reveal an orbiting planet and give its orbital period."

### 6. Databases: PostgreSQL indexing

Overview of PostgreSQL index types (B-tree, partial, covering) and the maintenance cost of indexes.

Documents:
- [databases/postgres_indexing_basics.md](../databases/postgres_indexing_basics.md) (`dfe662e0-3d74-45ea-8c1f-08ce797c319f`)

L2 evidence:
- [databases/postgres_indexing_basics.md lines 3-4](../databases/postgres_indexing_basics.md) fragment `030cc0b1c7956e2af901a328f06c7fbc7c4d6dac`: "## B-tree indexes The default index type supports equality and range queries and keeps data sorted. Most primary keys and foreign keys rely on it."

### 7. Elasticsearch search and relevance

How Elasticsearch scores full-text queries with BM25 and how text fields are analyzed into tokens versus keyword fields.

Documents:
- [elasticsearch/bm25_scoring.md](../elasticsearch/bm25_scoring.md) (`966e6e96-539a-46c8-b148-34ed30c9c262`)

L2 evidence:
- [elasticsearch/bm25_scoring.md lines 7-7](../elasticsearch/bm25_scoring.md) fragment `d42020e929c4ba3dd8de4a959f5d0494048696eb`: "Scores for full-text queries come from BM25, which rewards rare terms and penalizes very long fields."

### 8. Elasticsearch indexing and data ingestion

How bulk requests group many index operations into one round trip to reduce per-request overhead.

Documents:
- [elasticsearch/bulk_indexing.md](../elasticsearch/bulk_indexing.md) (`08385770-763f-48a0-8741-bd710fa2da64`)

L2 evidence:
- [elasticsearch/bulk_indexing.md lines 7-7](../elasticsearch/bulk_indexing.md) fragment `884e9d8f29bb58b4c53ccaf9f30a38475f0499d0`: "Bulk requests group many index operations into one round trip, which reduces per-request overhead."

### 9. Elasticsearch vector search and field mapping

Dense vector (kNN) search with fixed-length embeddings and index mappings that declare or guess each field's type.

Documents:
- [elasticsearch/dense_vector_knn.md](../elasticsearch/dense_vector_knn.md) (`7ea9d2c5-411d-4c91-a8ce-d33fc77f6e7b`)
- [elasticsearch/index_mappings.md](../elasticsearch/index_mappings.md) (`5476bf48-a026-409e-a4e9-dc47e9c70463`)

L2 evidence:
- [elasticsearch/dense_vector_knn.md lines 5-11](../elasticsearch/dense_vector_knn.md) fragment `99b7da2a04940af31877385b97000fd9eebc7f0f`: "## 1. Overview Each index is split into primary shards, and every primary can have one or more replicas on other nodes. Bulk requests group many index operations into one round trip, which reduces per-request overhead. Snapshots copy segmen"
- [elasticsearch/index_mappings.md lines 6-6](../elasticsearch/index_mappings.md) fragment `d72067f93f974944b8d1b0fd62ba099f0585cbba`: "A dense_vector field stores one fixed-length embedding per document and needs its dimension declared in advance."

### 10. Elasticsearch cluster sharding and durability

Shard allocation with primary shards and replicas, and snapshots that copy segment files to a repository for restore.

Documents:
- [elasticsearch/shard_allocation.md](../elasticsearch/shard_allocation.md) (`338a7159-40f5-4f48-b06b-1f3195a6e409`)
- [elasticsearch/snapshot_restore.md](../elasticsearch/snapshot_restore.md) (`b4bd3a92-3f16-494a-b9e0-6522707b3176`)

L2 evidence:
- [elasticsearch/snapshot_restore.md lines 8-8](../elasticsearch/snapshot_restore.md) fragment `ae386671b9559c367f05954da70953fc5195be5e`: "Each index is split into primary shards, and every primary can have one or more replicas on other nodes."
- [elasticsearch/shard_allocation.md lines 8-8](../elasticsearch/shard_allocation.md) fragment `7bfadd95303950d78f1d36760a1716c4622af015`: "Bulk requests group many index operations into one round trip, which reduces per-request overhead."

### 11. Volcano monitoring

Methods volcanologists use to monitor active volcanoes, including seismic signals, ground deformation, gas emissions and color-coded alert levels.

Documents:
- [geology/volcano_monitoring.md](../geology/volcano_monitoring.md) (`fd3d872e-134f-47f2-a762-087cfe424d75`)

L2 evidence:
- [geology/volcano_monitoring.md lines 6-7](../geology/volcano_monitoring.md) fragment `974907fab7e0922c12b509dccd94cd2a30b5f9b8`: "## Ground deformation and gas Tiltmeters and satellite radar measure how the ground swells as magma accumulates. Gas sensors record sulfur dioxide and carbon dioxide emissions, and a sudden rise in the sulfur dioxide flux is a warning sign."

### 12. Machine learning fundamentals

Core ML concepts: the Transformer architecture, gradient descent and its variants, and overfitting with regularization remedies.

Documents:
- [machine_learning/attention_is_all_you_need_summary.md](../machine_learning/attention_is_all_you_need_summary.md) (`af39f6e6-21a4-4b4d-aab3-3513bd31984b`)
- [machine_learning/gradient_descent_basics.txt](../machine_learning/gradient_descent_basics.txt) (`cc490c9d-59de-4e42-a815-f561d6f67827`)
- [machine_learning/overfitting_and_regularization.md](../machine_learning/overfitting_and_regularization.md) (`a6a93366-9e94-4b3e-b934-6c8ee34bc1aa`)

L2 evidence:
- [machine_learning/attention_is_all_you_need_summary.md lines 5-8](../machine_learning/attention_is_all_you_need_summary.md) fragment `5bffcfa8fa48f414e74094b365ea27a58b8ccb2f`: "## Key ideas - Multi-head attention lets the model look at several relationships at once. - Positional encodings inject word order, because attention itself is order-agnostic. - Training is parallel across the sequence, which makes it much"
- [machine_learning/gradient_descent_basics.txt lines 1-8](../machine_learning/gradient_descent_basics.txt) fragment `3774781a2390881a269f758ee03182f78d2863e3`: "Gradient descent — basics Gradient descent is an iterative method for minimizing a loss function. At every step the parameters move against the gradient: w = w - lr * grad. Important notes: 1. A learning rate that is too large makes trainin"
- [machine_learning/overfitting_and_regularization.md lines 5-11](../machine_learning/overfitting_and_regularization.md) fragment `e39b2541278e573a311450f6045560354b352b7c`: "## Common remedies - L2 weight decay penalizes large weights. - Dropout randomly disables neurons during training. - Early stopping halts training when the validation loss stops improving. - More data and data augmentation usually help more"

### 13. ML project practice and training logs

Applied ML work: a distributed training log recording per-worker loss and gradient norms, and meeting notes proposing a neural-network recipe recommender.

Documents:
- [machine_learning/long_report.md](../machine_learning/long_report.md) (`6d6eb191-9471-4190-840c-83f803679c2e`)
- [machine_learning/meeting notes 2026.md](../machine_learning/meeting notes 2026.md) (`c5c80505-4b31-4ca4-b984-54e1b191f9e0`)

L2 evidence:
- [machine_learning/meeting notes 2026.md lines 1-5](../machine_learning/meeting notes 2026.md) fragment `1595e2f4c1acfa1a60a62e1c2bb732b61a09136e`: "# Weekly sync, 14 December Idea: build a recipe recommender. Use a small neural network to predict whether a user will like a dish from its ingredients, then suggest a weekly menu. Open question: is this a machine learning project or a cook"
- [machine_learning/long_report.md lines 1-20](../machine_learning/long_report.md) fragment `1bd259b00dfd16fceb32788ed30e7f2c3bcfe749`: "# Distributed training report Synthetic log used to test head, tail, grep and line-range reads. [0001] worker=1 step=50 loss=2.3810 grad_norm=1.05 [0002] worker=2 step=100 loss=2.2727 grad_norm=1.10 [0003] worker=3 step=150 loss=2.1739 grad"

### 14. Machine learning hyperparameter search

Team A's notes on hyperparameter search for a classifier, comparing random and grid search and recording the best run's settings and validation F1.

Documents:
- [machine_learning/team_a_notes.md](../machine_learning/team_a_notes.md) (`881c607d-e285-4447-9522-b6203a24cb57`)

L2 evidence:
- [machine_learning/team_a_notes.md lines 1-6](../machine_learning/team_a_notes.md) fragment `fe502793a3775ae07545f781221e864874922fac`: "# Team A notes Hyperparameter search for the classifier: - Random search over learning rate (1e-5 to 1e-2, log scale) beat grid search with the same budget. - Best run: learning rate 3e-4, batch size 64, weight decay 0.01, validation F1 0.8"

### 15. Observability references

Short observability references covering alerting rules, log pipelines, metrics basics and tracing spans, each with overview, design, configuration, failure modes, operations and limits sections.

Documents:
- [observability/alerting_rules.md](../observability/alerting_rules.md) (`bb212137-e31a-4847-be90-8c39978c5104`)
- [observability/log_pipelines.md](../observability/log_pipelines.md) (`a51ac845-aec9-4ca3-8532-e8e38d3fd588`)
- [observability/metrics_basics.md](../observability/metrics_basics.md) (`3d50321f-8404-4d45-a3ea-0aabfac5c1e5`)
- [observability/tracing_spans.md](../observability/tracing_spans.md) (`e8af1da0-820e-46ab-8297-29b6620e7ddd`)

L2 evidence:
- [observability/alerting_rules.md lines 5-12](../observability/alerting_rules.md) fragment `efbb386468b7a30b17079ac149b8dd52797b6606`: "## 1. Overview Dashboards show trends, while alerts demand a decision within a known time. Sampling keeps a fraction of traces to limit cost while still showing slow requests. A log pipeline parses, enriches and forwards events to storage i"

### 16. Docker image layers

Reference on how Docker image layers work, how the build cache is reused, and how to keep images small.

Documents:
- [operations/docker_image_layers.md](../operations/docker_image_layers.md) (`84681961-8f9c-410d-8359-79fd0d783aa0`)

L2 evidence:
- [operations/docker_image_layers.md lines 3-4](../operations/docker_image_layers.md) fragment `ab50eb51c3b080118f1ae557c70c4efcab0d2401`: "## How layers work Every instruction in a Dockerfile that changes the filesystem creates a read-only layer. Layers are content-addressed and shared between images, which saves disk space and download time."

### 17. Git branching strategies

Compares trunk-based development and GitFlow and gives guidance on choosing a branching strategy based on deployment cadence.

Documents:
- [operations/git_branching_strategies.md](../operations/git_branching_strategies.md) (`7c906088-5f4d-4d87-a80b-6640ec244b2f`)

L2 evidence:
- [operations/git_branching_strategies.md lines 9-10](../operations/git_branching_strategies.md) fragment `09db4bca7bf1fca123e197b1b04892596e2d3648`: "## Choosing a strategy Teams that deploy continuously usually prefer trunk-based development. Teams that ship versioned packages often keep release branches for maintenance."

### 18. Kubernetes probes

Reference on Kubernetes liveness, readiness and startup probes and what each does for a container or pod.

Documents:
- [operations/kubernetes_probes.md](../operations/kubernetes_probes.md) (`7b9e4507-8396-43c8-a273-7cfe949fc62e`)

L2 evidence:
- [operations/kubernetes_probes.md lines 6-7](../operations/kubernetes_probes.md) fragment `19959957dbd71e1417b1a8a1466daa8c7987febf`: "## Readiness probe A pod that fails its readiness probe is removed from service endpoints but keeps running. This protects users during warm-up and temporary overload."

### 19. API rate limiting algorithms

Overview of fixed window, sliding window and token bucket rate limiting algorithms and their trade-offs.

Documents:
- [operations/rate_limiting_algorithms.md](../operations/rate_limiting_algorithms.md) (`7110c9b5-2152-4e29-ae4b-39034cc8c1f1`)

L2 evidence:
- [operations/rate_limiting_algorithms.md lines 9-10](../operations/rate_limiting_algorithms.md) fragment `52e17afdbf5471a0f50638db3213f49dd7202ea2`: "## Token bucket Tokens are added at a constant rate and each request consumes one. The bucket size defines the allowed burst, so this algorithm suits APIs with spiky traffic."

### 20. Redis caching patterns

Overview of Redis caching strategies: cache-aside, write-through, and eviction/expiry behaviour with trade-offs.

Documents:
- [operations/redis_caching_patterns.md](../operations/redis_caching_patterns.md) (`85b9d8d3-5862-4416-9d1d-65f3bd6581b3`)

L2 evidence:
- [operations/redis_caching_patterns.md lines 9-10](../operations/redis_caching_patterns.md) fragment `bdf9384d1757ae035cee390ded3cd1cf5bc319a9`: "## Eviction and expiry Redis can evict least recently used keys when memory is full. Short expiry times limit staleness but increase the load on the database."

### 21. Elasticsearch operations runbooks

Operations runbooks for Elasticsearch incidents: disk high-watermark handling and safe node restart, with capacity checks, verification and escalation.

Documents:
- [operations/runbooks/runbook_01_disk_watermark.md](../operations/runbooks/runbook_01_disk_watermark.md) (`1aac984f-f712-4bbd-8ade-288c22ab0bb3`)
- [operations/runbooks/runbook_02_node_restart.md](../operations/runbooks/runbook_02_node_restart.md) (`52d2e1ad-ddaf-4734-a16f-a6fc889c5d46`)

L2 evidence:
- [operations/runbooks/runbook_01_disk_watermark.md lines 32-39](../operations/runbooks/runbook_01_disk_watermark.md) fragment `25055fc57b050f2f68d21d4595b185d644644545`: "## 4. Failure modes Capacity checks compare free disk space, heap usage and the size of the largest index. Every runbook ends with a short note describing what was done and what remains open. After a change, the on-call engineer verifies th"
- [operations/runbooks/runbook_02_node_restart.md lines 33-40](../operations/runbooks/runbook_02_node_restart.md) fragment `fa15df8aab915f130a694e73d1a3b184c4f59f3b`: "## 4. Failure modes After a change, the on-call engineer verifies the health endpoint and the document count. The first step of every runbook is to record the time of the alert and the name of the affected component. Backups are verified by"

### 22. Elasticsearch cluster incident runbooks

Operations runbooks for Elasticsearch cluster incidents (unassigned shards, slow queries, heap pressure, snapshot failure), each covering alert recording, capacity checks of free disk, heap and largest index, restart rules tied to checkpoints, backup verification and escalation to the platform owner after thirty minutes.

Documents:
- [operations/runbooks/runbook_03_shard_unassigned.md](../operations/runbooks/runbook_03_shard_unassigned.md) (`941ff090-340b-4d8e-8100-a16e10517bc3`)
- [operations/runbooks/runbook_04_slow_queries.md](../operations/runbooks/runbook_04_slow_queries.md) (`4a4c5d02-9d07-49db-981b-c89461137054`)
- [operations/runbooks/runbook_05_heap_pressure.md](../operations/runbooks/runbook_05_heap_pressure.md) (`fb06353c-7431-4aa9-b5cc-dffa9bf9578c`)
- [operations/runbooks/runbook_06_snapshot_failure.md](../operations/runbooks/runbook_06_snapshot_failure.md) (`b854771f-363a-4a42-b0ce-dca873b7f19f`)

L2 evidence:
- [operations/runbooks/runbook_03_shard_unassigned.md lines 35-35](../operations/runbooks/runbook_03_shard_unassigned.md) fragment `79df0d35c487a2f5d6133215ee9d06ae4c4d26c2`: "Disk usage above the high watermark makes Elasticsearch stop allocating new shards to the node."
- [operations/runbooks/runbook_04_slow_queries.md lines 34-34](../operations/runbooks/runbook_04_slow_queries.md) fragment `732eb58828c33347c17335a848d687a425be9e57`: "After a change, the on-call engineer verifies the health endpoint and the document count."
- [operations/runbooks/runbook_06_snapshot_failure.md lines 38-38](../operations/runbooks/runbook_06_snapshot_failure.md) fragment `5198e38c12747f8b1a5a173b855235a3754ea1bd`: "Backups are verified by restoring them into a scratch cluster at least once a month."

### 23. Task and checkpoint lifecycle runbooks

Operations runbooks for checkpoint lock and stuck-task incidents, where a restart is allowed only after the current checkpoint is written and the task state is paused, with capacity checks, post-change verification and escalation after thirty minutes.

Documents:
- [operations/runbooks/runbook_07_checkpoint_lock.md](../operations/runbooks/runbook_07_checkpoint_lock.md) (`30c771a9-77fe-458d-87d5-efb7b94208c0`)
- [operations/runbooks/runbook_08_stuck_task.md](../operations/runbooks/runbook_08_stuck_task.md) (`26a45c0a-a66b-4e75-b06a-ccf00d8ab6a2`)

L2 evidence:
- [operations/runbooks/runbook_07_checkpoint_lock.md lines 35-35](../operations/runbooks/runbook_07_checkpoint_lock.md) fragment `bd695eee05f3096096f45be2ef38eef059ca5dad`: "A restart is allowed only after the current checkpoint has been written and the task state is paused."
- [operations/runbooks/runbook_08_stuck_task.md lines 34-34](../operations/runbooks/runbook_08_stuck_task.md) fragment `694f7349a28f1e77008dff40ec3c189a2c0e6a39`: "Escalation goes to the platform owner when the incident lasts longer than thirty minutes."

### 24. Indexing pipeline incident runbooks

Operations runbooks for indexing-pipeline incidents (token budget, MCP disconnect, embedding drift, index rebuild), each covering alert recording, capacity checks, checkpoint-tied restart rules, post-change verification and escalation to the platform owner after thirty minutes.

Documents:
- [operations/runbooks/runbook_09_token_budget.md](../operations/runbooks/runbook_09_token_budget.md) (`42bb460c-3109-470a-9984-f163c763105d`)
- [operations/runbooks/runbook_10_mcp_disconnect.md](../operations/runbooks/runbook_10_mcp_disconnect.md) (`7b5b1731-c735-44bf-8015-e8d1f110251c`)
- [operations/runbooks/runbook_11_embedding_drift.md](../operations/runbooks/runbook_11_embedding_drift.md) (`77d13433-a2f7-40c1-95f9-2fd830a2c205`)
- [operations/runbooks/runbook_12_index_rebuild.md](../operations/runbooks/runbook_12_index_rebuild.md) (`2fed616e-5a3f-4ff1-b6c7-0ac3b44ec977`)

L2 evidence:
- [operations/runbooks/runbook_09_token_budget.md lines 32-39](../operations/runbooks/runbook_09_token_budget.md) fragment `a87a5f76c5131f972b19d50d7dad5541cca280b0`: "## 4. Failure modes Disk usage above the high watermark makes Elasticsearch stop allocating new shards to the node. Capacity checks compare free disk space, heap usage and the size of the largest index. A restart is allowed only after the c"

### 25. Personal monthly budget

A personal finance note laying out monthly income, fixed expenses, a 20 percent savings target and the 50/30/20 rule of thumb with quarterly subscription review.

Documents:
- [personal_finance/monthly_budget.md](../personal_finance/monthly_budget.md) (`ef92bc41-f106-4796-858d-96c635af9e78`)

L2 evidence:
- [personal_finance/monthly_budget.md lines 1-5](../personal_finance/monthly_budget.md) fragment `2e293faa7ef5c9713e05459c45496d9064295324`: "# Monthly budget Income: 3000. Rent: 1100. Groceries: 400. Transport: 120. Savings target: 20 percent of income. Rule of thumb: 50 percent needs, 30 percent wants, 20 percent savings. Review subscriptions every quarter and cancel unused one"

### 26. Retrieval chunking and hybrid search

Reference notes on how documents are split into position-tracked fragments, how overlapping chunks protect facts at boundaries, and how hybrid search combines grep, full-text and vector similarity with reranking.

Documents:
- [retrieval/chunking_strategies.md](../retrieval/chunking_strategies.md) (`0491986e-5190-4658-ac55-a4522097049f`)

L2 evidence:
- [retrieval/chunking_strategies.md lines 5-12](../retrieval/chunking_strategies.md) fragment `05bfb5ed7ccad447bbee9c9ef61106efb00dcd05`: "## 1. Overview Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence. Overlapping chunks reduce the chance that a fact is cut in half at a chunk boundary. Rewriting a question int"

### 27. Hybrid retrieval pipeline

Notes on building a hybrid search pipeline that combines literal grep, ranked full-text and vector similarity, covering the e5 embedding model, query rewriting, reranking, fragment-based evidence tracking and recall-at-k evaluation.

Documents:
- [retrieval/embeddings_e5.md](../retrieval/embeddings_e5.md) (`6ba315d4-73f6-454c-8f05-9970d726e8ba`)
- [retrieval/evaluation_metrics.md](../retrieval/evaluation_metrics.md) (`9470ee96-dc83-4c5c-a17b-c0c926aecbcc`)
- [retrieval/hybrid_ranking.md](../retrieval/hybrid_ranking.md) (`482f89c3-d2e3-4539-a4cf-6a6a8da74125`)
- [retrieval/query_rewriting.md](../retrieval/query_rewriting.md) (`71e79085-e19f-4254-a49b-8c6d58a474bd`)
- [retrieval/reranking.md](../retrieval/reranking.md) (`b1d6a44b-3a37-4d0b-a531-fcf87be3ecef`)

L2 evidence:
- [retrieval/hybrid_ranking.md lines 9-10](../retrieval/hybrid_ranking.md) fragment `79cb255ef6a1c148afa9add27c6a439ebb112a49`: "Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence. The multilingual e5 model expects the prefixes query: and passage: in front of the text it embeds."

### 28. Agent access control and security

Security controls for agent access, including least-privilege tool grants, workspace-root path confinement, blocking outbound requests to private addresses, secret redaction from traces and full audit logging of tool calls.

Documents:
- [security/access_control.md](../security/access_control.md) (`05a5950e-a2a8-422e-b125-d47d7becaf75`)

L2 evidence:
- [security/access_control.md lines 10-11](../security/access_control.md) fragment `7cdbb4a9be19e200f0518f22ff3cbe06657cba0f`: "Least privilege means that each agent receives only the tools its task requires. Paths are resolved against the workspace root, and parent references or symlinks that leave it are rejected."

### 29. Agent security controls

Security reference documents covering agent protections: audit logging of tool calls, path traversal prevention, prompt injection defense, sandboxing and secrets handling. Each restates the shared controls (least privilege, path confinement, network blocking, secret redaction, audit logging).

Documents:
- [security/audit_logging.md](../security/audit_logging.md) (`e2cdd268-66b6-4667-92e2-a2c9c745e40e`)
- [security/path_traversal.md](../security/path_traversal.md) (`72685223-4b74-4270-80b9-d719ad5e4a02`)
- [security/prompt_injection.md](../security/prompt_injection.md) (`4e3b2285-989a-45e2-b094-3b66a811c6bc`)
- [security/sandboxing.md](../security/sandboxing.md) (`112b481f-d474-4927-ab3d-9a037b53ce5d`)
- [security/secrets_handling.md](../security/secrets_handling.md) (`cdd6e39e-90df-48f6-b965-4acac6f80ed6`)

L2 evidence:
- [security/audit_logging.md lines 5-12](../security/audit_logging.md) fragment `2d09b5f6d3d86452242c4ba80d420d3a7bbe2b5c`: "## 1. Overview Paths are resolved against the workspace root, and parent references or symlinks that leave it are rejected. Outbound web requests to private network addresses are blocked unless explicitly allowed. Text fetched from a docume"

### 30. City trip itineraries

Day-by-day travel plans for short city trips, covering Lisbon (Alfama, Sintra, LX Factory) and Kyoto (temples, gardens, Nara day trip) with logistics tips.

Documents:
- [travel/lisbon_weekend.md](../travel/lisbon_weekend.md) (`d93f5a7f-27b2-4ff1-9317-6178cc61811c`)
- [travel/trip_to_kyoto_plan.md](../travel/trip_to_kyoto_plan.md) (`c62553d5-2b8d-45db-943a-47aacc19e99d`)

L2 evidence:
- [travel/lisbon_weekend.md lines 3-5](../travel/lisbon_weekend.md) fragment `d4fc66b1f6c0ee4837db82cf49024d0f8b737e69`: "Friday: arrive, tram 28 through Alfama, pastel de nata at Pasteis de Belem. Saturday: Sintra day trip, Pena Palace and the Moorish Castle. Sunday: LX Factory market, sunset at the Miradouro da Senhora do Monte."
- [travel/trip_to_kyoto_plan.md lines 6-9](../travel/trip_to_kyoto_plan.md) fragment `d51030920d00446cdf27f91b62972e1e20200055`: "- Day 1: Fushimi Inari shrine at sunrise, then Nishiki Market for lunch. - Day 2: Arashiyama bamboo grove and the Tenryu-ji garden. - Day 3: Kinkaku-ji and Ryoan-ji, evening walk in Gion. - Day 4: Day trip to Nara to see the deer and Todai-"

### 31. Travel preparation and packing

A general pre-trip packing checklist of documents, electronics and essentials, with a tip on packing cubes.

Documents:
- [travel/packing_checklist.md](../travel/packing_checklist.md) (`0e447716-a552-4aae-a9f8-528d3045f5bb`)

L2 evidence:
- [travel/packing_checklist.md lines 3-4](../travel/packing_checklist.md) fragment `2c16a13dc5f314c8c97bf122a1255aca995c4d41`: "- [ ] Passport and a photocopy stored separately - [ ] Travel insurance policy number"

### 32. Long-distance journey diary

A personal diary of a Trans-Siberian Railway journey from Moscow to Vladivostok, with day-by-day entries and a closing lesson on what to bring.

Documents:
- [travel/transsib_diary.txt](../travel/transsib_diary.txt) (`69488469-bab7-4d48-995c-a46f819e3c66`)

L2 evidence:
- [travel/transsib_diary.txt lines 3-3](../travel/transsib_diary.txt) fragment `612b6621465ecb3aa589586ab64ebe3d9d04f682`: "Day 1. Moscow to Kazan. The train left in the evening; four of us share the compartment. The attendant brought tea in glass holders."
