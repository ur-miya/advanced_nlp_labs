# Corpus topic report topics-manual-1798576916-4c5021

- Run: `topics-manual-1798576916`
- Corpus frozen at (UTC): 2026-12-29 20:41:58
- Status: complete
- Coverage: 62 of 62 documents assigned to topics

## Topics

### 1. Agent execution loop and tool calling

Core mechanics of how an agent acts: the ReAct pattern of alternating model and tool calls, and the structured tool result envelopes (with ok flags and artifact storage for oversized output) that make failures observations rather than exceptions.

Documents:
- [agents/react_loop.md](../agents/react_loop.md) (`c856b72b-0a23-4427-8fbc-deab78bd8930`)
- [agents/tool_calling.md](../agents/tool_calling.md) (`b7d77a6b-7b6f-4fe9-add8-6fe8e33fe03f`)

L2 evidence:
- [agents/tool_calling.md lines 6-6](../agents/tool_calling.md) fragment `67d957c0feb87fbd3f6ce6e8c6eecc0c69506698`: "Every tool returns a structured envelope with an ok flag, so failures are observations and never exceptions."
- [agents/react_loop.md lines 10-10](../agents/react_loop.md) fragment `3ae1c39ed254f1404e559583b75cad974c975062`: "A ReAct agent alternates between a model call that chooses an action and a tool call that returns an observation."

### 2. Context management and run state

Mechanisms that keep agent runs within bounds and resumable: context compaction that summarizes old messages near the working limit, and checkpointing that stores graph state per thread so a stopped run can resume from its last completed step.

Documents:
- [agents/context_compaction.md](../agents/context_compaction.md) (`0433c7e6-05c9-48ca-9bd3-f992d014fa0a`)
- [agents/checkpointing.md](../agents/checkpointing.md) (`dc6d08fa-6bb6-4730-9a11-19fab1629752`)

L2 evidence:
- [agents/checkpointing.md lines 10-10](../agents/checkpointing.md) fragment `9eb84863c6f644396dc0deaa441cfc7aee518839`: "A checkpointer stores the graph state per thread, which lets a stopped run continue from its last completed step."
- [agents/context_compaction.md lines 11-11](../agents/context_compaction.md) fragment `b720077bb8d3afb0910b53e15f3287b767b744d2`: "A read ledger remembers which line ranges of a document were already read, so repeated reads can be skipped."

### 3. Run control: guardrails and subagent delegation

Controls over agent runs: guardrails that stop a run when it exceeds its step, token or time allowance and record the reason, and subagents that run in their own context and return a short report, with child budgets drawn from the parent allowance.

Documents:
- [agents/guardrails.md](../agents/guardrails.md) (`0b75438f-5775-4f0e-9d39-a9f2f49ae4d9`)
- [agents/subagents.md](../agents/subagents.md) (`75dbe787-aaf4-4efb-b2aa-76788825e83d`)

L2 evidence:
- [agents/guardrails.md lines 6-6](../agents/guardrails.md) fragment `6bb3cc9fe2eadfc8cf8f7f67ce10a04de557f3cc`: "Guardrails stop a run when it exceeds its step, token or time allowance and record the reason."
- [agents/subagents.md lines 12-12](../agents/subagents.md) fragment `f7e35fa0e796eb6b0a8f0258ee10e12bf00dd0a1`: "In Subagents and delegation, the default timeout in seconds is 595."

### 4. Baking, cooking and recipes for home cooks

Practical home-kitchen material: a sourdough bread schedule, basic knife skills and blade care (including a duplicate copy), a weekend dinner menu plan, and a step-by-step recipe for classic beef borscht with beets, cabbage and potatoes served with sour cream.

Documents:
- [baking/sourdough_bread_guide.md](../baking/sourdough_bread_guide.md) (`411a858c-35b8-4366-a68a-026244ca20f0`)
- [cooking/copy_of_knife_skills.txt](../cooking/copy_of_knife_skills.txt) (`d53ea38c-c651-49a1-b235-46d7c201ccc4`)
- [cooking/knife_skills.txt](../cooking/knife_skills.txt) (`eb89e58b-923a-47a3-82e3-1dbb71868209`)
- [cooking/team_b_notes.md](../cooking/team_b_notes.md) (`a3d54daa-090f-4db1-a358-209bbd194872`)
- [stews/borscht_recipe.txt](../stews/borscht_recipe.txt) (`6c45ec14-5e38-419a-a951-f92c7a139a9d`)

L2 evidence:
- [baking/sourdough_bread_guide.md lines 5-12](../baking/sourdough_bread_guide.md) fragment `cac4e71d759a656e7b08f9162bac9ae8e1deb953`: "## Basic schedule 1. Feed the starter 8 hours before mixing. 2. Mix 500 g flour, 350 g water, 100 g active starter and 10 g salt. 3. Fold the dough every 30 minutes during a 4-hour bulk fermentation. 4. Shape, then proof in the fridge overn"
- [cooking/knife_skills.txt lines 1-9](../cooking/knife_skills.txt) fragment `951811a2b4bc14bc5173696f39c8d16770768928`: "Knife skills for home cooks A sharp knife is safer than a dull one because it needs less force. The claw grip: curl the fingertips of the guiding hand inward and let the knuckles guide the blade. The rock chop: keep the tip on the board and"
- [cooking/team_b_notes.md lines 1-7](../cooking/team_b_notes.md) fragment `c5124f0344611c59c72f2866cbd4886f0ef7fe8d`: "# Team B notes Menu planning for the weekend dinner: - Starter: roasted tomato soup with basil. - Main: mushroom risotto, stir the rice slowly and add the stock ladle by ladle. - Dessert: lemon tart, bake the crust blind for 15 minutes. - T"
- [stews/borscht_recipe.txt lines 1-11](../stews/borscht_recipe.txt) fragment `32a8a4eae9043eab5cfaceb09ccae34b10410f7a`: "Borscht recipe Ingredients: 2 beets, 300 g cabbage, 3 potatoes, 1 carrot, 1 onion, 2 tbsp tomato paste, 500 g beef brisket, garlic, a bay leaf, sour cream for serving. Method: 1. Simmer a stock from the brisket for about 1.5 hours. 2. Sauté"

### 5. Database and search engine internals

Technical reference notes on data storage and retrieval: PostgreSQL index types and their maintenance cost, and Elasticsearch BM25 scoring with analyzers and field mappings.

Documents:
- [databases/postgres_indexing_basics.md](../databases/postgres_indexing_basics.md) (`dfe662e0-3d74-45ea-8c1f-08ce797c319f`)
- [elasticsearch/bm25_scoring.md](../elasticsearch/bm25_scoring.md) (`966e6e96-539a-46c8-b148-34ed30c9c262`)

L2 evidence:
- [databases/postgres_indexing_basics.md lines 3-4](../databases/postgres_indexing_basics.md) fragment `030cc0b1c7956e2af901a328f06c7fbc7c4d6dac`: "## B-tree indexes The default index type supports equality and range queries and keeps data sorted. Most primary keys and foreign keys rely on it."
- [elasticsearch/bm25_scoring.md lines 5-12](../elasticsearch/bm25_scoring.md) fragment `d42020e929c4ba3dd8de4a959f5d0494048696eb`: "## 1. Overview A text field is analyzed into tokens, while a keyword field is stored as one exact value. Scores for full-text queries come from BM25, which rewards rare terms and penalizes very long fields. A dense_vector field stores one f"

### 6. Elasticsearch reference notes

Reference notes on Elasticsearch internals: bulk indexing, dense vector (kNN) search, index mappings, shard allocation, and snapshots/restore. Each covers overview, design, configuration, failure modes, operations and limits, and they cross-reference shared concepts like mappings, refresh, BM25, sharding and snapshots.

Documents:
- [elasticsearch/bulk_indexing.md](../elasticsearch/bulk_indexing.md) (`08385770-763f-48a0-8741-bd710fa2da64`)
- [elasticsearch/dense_vector_knn.md](../elasticsearch/dense_vector_knn.md) (`7ea9d2c5-411d-4c91-a8ce-d33fc77f6e7b`)
- [elasticsearch/index_mappings.md](../elasticsearch/index_mappings.md) (`5476bf48-a026-409e-a4e9-dc47e9c70463`)
- [elasticsearch/shard_allocation.md](../elasticsearch/shard_allocation.md) (`338a7159-40f5-4f48-b06b-1f3195a6e409`)
- [elasticsearch/snapshot_restore.md](../elasticsearch/snapshot_restore.md) (`b4bd3a92-3f16-494a-b9e0-6522707b3176`)

L2 evidence:
- [elasticsearch/bulk_indexing.md lines 5-12](../elasticsearch/bulk_indexing.md) fragment `884e9d8f29bb58b4c53ccaf9f30a38475f0499d0`: "## 1. Overview Mappings declare the type of every field, and a field that is not mapped explicitly is guessed from its first value. Bulk requests group many index operations into one round trip, which reduces per-request overhead. A text fi"

### 7. Transformer / attention model summary

A short summary of the 'Attention Is All You Need' paper explaining self-attention, multi-head attention, positional encodings and parallel training.

Documents:
- [machine_learning/attention_is_all_you_need_summary.md](../machine_learning/attention_is_all_you_need_summary.md) (`af39f6e6-21a4-4b4d-aab3-3513bd31984b`)

L2 evidence:
- [machine_learning/attention_is_all_you_need_summary.md lines 5-8](../machine_learning/attention_is_all_you_need_summary.md) fragment `5bffcfa8fa48f414e74094b365ea27a58b8ccb2f`: "## Key ideas - Multi-head attention lets the model look at several relationships at once. - Positional encodings inject word order, because attention itself is order-agnostic. - Training is parallel across the sequence, which makes it much"

### 8. Machine learning fundamentals: optimization and regularization

Core ML training concepts: the gradient descent update rule with learning-rate, SGD and Adam considerations, and overfitting remedies such as weight decay, dropout and early stopping.

Documents:
- [machine_learning/gradient_descent_basics.txt](../machine_learning/gradient_descent_basics.txt) (`cc490c9d-59de-4e42-a815-f561d6f67827`)
- [machine_learning/overfitting_and_regularization.md](../machine_learning/overfitting_and_regularization.md) (`a6a93366-9e94-4b3e-b934-6c8ee34bc1aa`)

L2 evidence:
- [machine_learning/gradient_descent_basics.txt lines 3-3](../machine_learning/gradient_descent_basics.txt) fragment `3774781a2390881a269f758ee03182f78d2863e3`: "Gradient descent is an iterative method for minimizing a loss function. At every step the parameters move against the gradient: w = w - lr * grad."
- [machine_learning/overfitting_and_regularization.md lines 6-9](../machine_learning/overfitting_and_regularization.md) fragment `e39b2541278e573a311450f6045560354b352b7c`: "- L2 weight decay penalizes large weights. - Dropout randomly disables neurons during training. - Early stopping halts training when the validation loss stops improving. - More data and data augmentation usually help more than any trick."

### 9. Model training practice: hyperparameter search and training logs

Hands-on training artifacts: Team A's hyperparameter-search results for a classifier and a synthetic distributed-training log of per-worker loss and gradient-norm values.

Documents:
- [machine_learning/team_a_notes.md](../machine_learning/team_a_notes.md) (`881c607d-e285-4447-9522-b6203a24cb57`)
- [machine_learning/long_report.md](../machine_learning/long_report.md) (`6d6eb191-9471-4190-840c-83f803679c2e`)

L2 evidence:
- [machine_learning/long_report.md lines 5-5](../machine_learning/long_report.md) fragment `1bd259b00dfd16fceb32788ed30e7f2c3bcfe749`: "[0001] worker=1 step=50 loss=2.3810 grad_norm=1.05"
- [machine_learning/team_a_notes.md lines 5-5](../machine_learning/team_a_notes.md) fragment `fe502793a3775ae07545f781221e864874922fac`: "- Best run: learning rate 3e-4, batch size 64, weight decay 0.01, validation F1 0.87."

### 10. ML project proposal: recipe recommender

Meeting notes proposing a recipe recommender built on a small neural network, with an open question about project ownership.

Documents:
- [machine_learning/meeting notes 2026.md](../machine_learning/meeting notes 2026.md) (`c5c80505-4b31-4ca4-b984-54e1b191f9e0`)

L2 evidence:
- [machine_learning/meeting notes 2026.md lines 3-3](../machine_learning/meeting notes 2026.md) fragment `1595e2f4c1acfa1a60a62e1c2bb732b61a09136e`: "Idea: build a recipe recommender. Use a small neural network to predict whether a user will like a dish from its ingredients, then suggest a weekly menu."

### 11. Observability: alerting rules

Guidance on designing and configuring alerting rules, covering when to alert, thresholds and default configuration limits.

Documents:
- [observability/alerting_rules.md](../observability/alerting_rules.md) (`bb212137-e31a-4847-be90-8c39978c5104`)

L2 evidence:
- [observability/alerting_rules.md lines 11-11](../observability/alerting_rules.md) fragment `efbb386468b7a30b17079ac149b8dd52797b6606`: "An alert should fire on a symptom that a person must act on, not on every internal fluctuation."

### 12. Observability: logs, metrics and tracing

Reference material on the three pillars of observability: how log pipelines parse, enrich and forward events; metrics fundamentals including counters and high-cardinality labels; and distributed tracing with spans and sampling.

Documents:
- [observability/log_pipelines.md](../observability/log_pipelines.md) (`a51ac845-aec9-4ca3-8532-e8e38d3fd588`)
- [observability/metrics_basics.md](../observability/metrics_basics.md) (`3d50321f-8404-4d45-a3ea-0aabfac5c1e5`)
- [observability/tracing_spans.md](../observability/tracing_spans.md) (`e8af1da0-820e-46ab-8297-29b6620e7ddd`)

L2 evidence:
- [observability/log_pipelines.md lines 5-12](../observability/log_pipelines.md) fragment `47ce77f27a3cf9d88d1f3b37ebb977cbe822b902`: "## 1. Overview High-cardinality labels make metric storage grow quickly and should be avoided. Dashboards show trends, while alerts demand a decision within a known time. Sampling keeps a fraction of traces to limit cost while still showing"

### 13. Container and orchestration operations

Operational references for running containers: how Docker image layers and the build cache work, and how Kubernetes liveness, readiness and startup probes manage container and pod health.

Documents:
- [operations/docker_image_layers.md](../operations/docker_image_layers.md) (`84681961-8f9c-410d-8359-79fd0d783aa0`)
- [operations/kubernetes_probes.md](../operations/kubernetes_probes.md) (`7b9e4507-8396-43c8-a273-7cfe949fc62e`)

L2 evidence:
- [operations/docker_image_layers.md lines 3-4](../operations/docker_image_layers.md) fragment `ab50eb51c3b080118f1ae557c70c4efcab0d2401`: "## How layers work Every instruction in a Dockerfile that changes the filesystem creates a read-only layer. Layers are content-addressed and shared between images, which saves disk space and download time."
- [operations/kubernetes_probes.md lines 3-4](../operations/kubernetes_probes.md) fragment `b045ad6d6ef991159681a1607c44da6b037c8c8f`: "## Liveness probe The kubelet restarts a container when its liveness probe fails. It should detect deadlocks, not slow startup."

### 14. Git branching strategies

Comparison of trunk-based development and GitFlow, with guidance on choosing a branching strategy for a team's release model.

Documents:
- [operations/git_branching_strategies.md](../operations/git_branching_strategies.md) (`7c906088-5f4d-4d87-a80b-6640ec244b2f`)

L2 evidence:
- [operations/git_branching_strategies.md lines 3-4](../operations/git_branching_strategies.md) fragment `3b196f8366908bb65cb6a5081e8c55a0ea8f5fe9`: "## Trunk-based development Developers merge small changes into a single main branch several times a day. Feature flags hide unfinished work, and short-lived branches live for hours rather than weeks."

### 15. API traffic control and caching patterns

Reference material on controlling and accelerating API traffic: rate limiting algorithms (fixed window, sliding window, token bucket) and Redis caching strategies (cache-aside, write-through, eviction/expiry), each with their trade-offs.

Documents:
- [operations/rate_limiting_algorithms.md](../operations/rate_limiting_algorithms.md) (`7110c9b5-2152-4e29-ae4b-39034cc8c1f1`)
- [operations/redis_caching_patterns.md](../operations/redis_caching_patterns.md) (`85b9d8d3-5862-4416-9d1d-65f3bd6581b3`)

L2 evidence:
- [operations/rate_limiting_algorithms.md lines 9-10](../operations/rate_limiting_algorithms.md) fragment `52e17afdbf5471a0f50638db3213f49dd7202ea2`: "## Token bucket Tokens are added at a constant rate and each request consumes one. The bucket size defines the allowed burst, so this algorithm suits APIs with spiky traffic."

### 16. Elasticsearch cluster incident runbooks

Operations runbooks for Elasticsearch cluster incidents (disk watermark, node restart, unassigned shards, slow queries, heap pressure, snapshot failure, checkpoint lock), each covering alert recording, capacity checks of free disk, heap and largest index, checkpoint-tied restart rules, verification and escalation to the platform owner after thirty minutes.

Documents:
- [operations/runbooks/runbook_01_disk_watermark.md](../operations/runbooks/runbook_01_disk_watermark.md) (`1aac984f-f712-4bbd-8ade-288c22ab0bb3`)
- [operations/runbooks/runbook_02_node_restart.md](../operations/runbooks/runbook_02_node_restart.md) (`52d2e1ad-ddaf-4734-a16f-a6fc889c5d46`)
- [operations/runbooks/runbook_03_shard_unassigned.md](../operations/runbooks/runbook_03_shard_unassigned.md) (`941ff090-340b-4d8e-8100-a16e10517bc3`)
- [operations/runbooks/runbook_04_slow_queries.md](../operations/runbooks/runbook_04_slow_queries.md) (`4a4c5d02-9d07-49db-981b-c89461137054`)
- [operations/runbooks/runbook_05_heap_pressure.md](../operations/runbooks/runbook_05_heap_pressure.md) (`fb06353c-7431-4aa9-b5cc-dffa9bf9578c`)
- [operations/runbooks/runbook_06_snapshot_failure.md](../operations/runbooks/runbook_06_snapshot_failure.md) (`b854771f-363a-4a42-b0ce-dca873b7f19f`)
- [operations/runbooks/runbook_07_checkpoint_lock.md](../operations/runbooks/runbook_07_checkpoint_lock.md) (`30c771a9-77fe-458d-87d5-efb7b94208c0`)

L2 evidence:
- [operations/runbooks/runbook_01_disk_watermark.md lines 32-39](../operations/runbooks/runbook_01_disk_watermark.md) fragment `25055fc57b050f2f68d21d4595b185d644644545`: "## 4. Failure modes Capacity checks compare free disk space, heap usage and the size of the largest index. Every runbook ends with a short note describing what was done and what remains open. After a change, the on-call engineer verifies th"
- [operations/runbooks/runbook_07_checkpoint_lock.md lines 5-12](../operations/runbooks/runbook_07_checkpoint_lock.md) fragment `237008302c65e5de5ae8397df4b61e9c91907b15`: "## 1. Overview Every runbook ends with a short note describing what was done and what remains open. The first step of every runbook is to record the time of the alert and the name of the affected component. A restart is allowed only after t"
- [operations/runbooks/runbook_06_snapshot_failure.md lines 5-12](../operations/runbooks/runbook_06_snapshot_failure.md) fragment `f40d64b9292661a6f35b6f8384b0d95085609710`: "## 1. Overview After a change, the on-call engineer verifies the health endpoint and the document count. Backups are verified by restoring them into a scratch cluster at least once a month. Every runbook ends with a short note describing wh"
- [operations/runbooks/runbook_05_heap_pressure.md lines 5-13](../operations/runbooks/runbook_05_heap_pressure.md) fragment `9c3bb3393a0579f84a0215aa340bd8091ac97df4`: "## 1. Overview The first step of every runbook is to record the time of the alert and the name of the affected component. A restart is allowed only after the current checkpoint has been written and the task state is paused. Every runbook en"

### 17. Indexing pipeline and MCP incident runbooks

Operations runbooks for indexing-pipeline and MCP connection incidents (stuck task, token budget, MCP disconnect, embedding drift, index rebuild), each covering alert recording, capacity checks, post-change verification of the health endpoint and document count, checkpoint-tied restart rules and escalation after thirty minutes.

Documents:
- [operations/runbooks/runbook_08_stuck_task.md](../operations/runbooks/runbook_08_stuck_task.md) (`26a45c0a-a66b-4e75-b06a-ccf00d8ab6a2`)
- [operations/runbooks/runbook_09_token_budget.md](../operations/runbooks/runbook_09_token_budget.md) (`42bb460c-3109-470a-9984-f163c763105d`)
- [operations/runbooks/runbook_10_mcp_disconnect.md](../operations/runbooks/runbook_10_mcp_disconnect.md) (`7b5b1731-c735-44bf-8015-e8d1f110251c`)
- [operations/runbooks/runbook_11_embedding_drift.md](../operations/runbooks/runbook_11_embedding_drift.md) (`77d13433-a2f7-40c1-95f9-2fd830a2c205`)
- [operations/runbooks/runbook_12_index_rebuild.md](../operations/runbooks/runbook_12_index_rebuild.md) (`2fed616e-5a3f-4ff1-b6c7-0ac3b44ec977`)

L2 evidence:
- [operations/runbooks/runbook_10_mcp_disconnect.md lines 5-12](../operations/runbooks/runbook_10_mcp_disconnect.md) fragment `f0111f9418b6cac2ede38f7d1d01b388a2b112e5`: "## 1. Overview Every runbook ends with a short note describing what was done and what remains open. After a change, the on-call engineer verifies the health endpoint and the document count. Disk usage above the high watermark makes Elastics"
- [operations/runbooks/runbook_08_stuck_task.md lines 5-12](../operations/runbooks/runbook_08_stuck_task.md) fragment `21edf9c338d58a7758c846586205db08a1e1ebb7`: "## 1. Overview Disk usage above the high watermark makes Elasticsearch stop allocating new shards to the node. Escalation goes to the platform owner when the incident lasts longer than thirty minutes. After a change, the on-call engineer ve"
- [operations/runbooks/runbook_09_token_budget.md lines 5-12](../operations/runbooks/runbook_09_token_budget.md) fragment `87d7157527ebf175d394a963b13fb5e967332eb6`: "## 1. Overview A restart is allowed only after the current checkpoint has been written and the task state is paused. Capacity checks compare free disk space, heap usage and the size of the largest index. Escalation goes to the platform owne"
- [operations/runbooks/runbook_11_embedding_drift.md lines 5-12](../operations/runbooks/runbook_11_embedding_drift.md) fragment `5b3e611a8db40d656605dd2a92bb0fec52b510b6`: "## 1. Overview A restart is allowed only after the current checkpoint has been written and the task state is paused. Capacity checks compare free disk space, heap usage and the size of the largest index. Backups are verified by restoring th"

### 18. Hybrid retrieval and ranking pipeline

Reference notes on the retrieval pipeline: position-tracked chunking, the multilingual e5 embedding model with its query:/passage: prefixes, and recall-at-k evaluation, all within a hybrid search combining literal grep, ranked full-text and vector similarity, including query rewriting and reranking of top candidates.

Documents:
- [retrieval/chunking_strategies.md](../retrieval/chunking_strategies.md) (`0491986e-5190-4658-ac55-a4522097049f`)
- [retrieval/embeddings_e5.md](../retrieval/embeddings_e5.md) (`6ba315d4-73f6-454c-8f05-9970d726e8ba`)
- [retrieval/evaluation_metrics.md](../retrieval/evaluation_metrics.md) (`9470ee96-dc83-4c5c-a17b-c0c926aecbcc`)
- [retrieval/hybrid_ranking.md](../retrieval/hybrid_ranking.md) (`482f89c3-d2e3-4539-a4cf-6a6a8da74125`)
- [retrieval/query_rewriting.md](../retrieval/query_rewriting.md) (`71e79085-e19f-4254-a49b-8c6d58a474bd`)
- [retrieval/reranking.md](../retrieval/reranking.md) (`b1d6a44b-3a37-4d0b-a531-fcf87be3ecef`)

L2 evidence:
- [retrieval/chunking_strategies.md lines 5-12](../retrieval/chunking_strategies.md) fragment `05bfb5ed7ccad447bbee9c9ef61106efb00dcd05`: "## 1. Overview Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence. Overlapping chunks reduce the chance that a fact is cut in half at a chunk boundary. Rewriting a question int"
- [retrieval/hybrid_ranking.md lines 9-11](../retrieval/hybrid_ranking.md) fragment `79cb255ef6a1c148afa9add27c6a439ebb112a49`: "Hybrid search combines literal grep, ranked full-text and vector similarity, because each finds different evidence. The multilingual e5 model expects the prefixes query: and passage: in front of the text it embeds. Documents are split into"

### 19. Personal finance budgeting

A personal monthly budget note with income, fixed expenses, a 20 percent savings target and the 50/30/20 rule of thumb.

Documents:
- [personal_finance/monthly_budget.md](../personal_finance/monthly_budget.md) (`ef92bc41-f106-4796-858d-96c635af9e78`)

L2 evidence:
- [personal_finance/monthly_budget.md lines 1-5](../personal_finance/monthly_budget.md) fragment `2e293faa7ef5c9713e05459c45496d9064295324`: "# Monthly budget Income: 3000. Rent: 1100. Groceries: 400. Transport: 120. Savings target: 20 percent of income. Rule of thumb: 50 percent needs, 30 percent wants, 20 percent savings. Review subscriptions every quarter and cancel unused one"

### 20. Agent security controls

Security reference documents on protecting agent tasks: least-privilege tool grants, workspace-root path confinement, blocking outbound requests to private addresses, secret redaction from traces, prompt injection defense with canary-based detection, sandboxing, secrets handling and audit logging of tool calls.

Documents:
- [security/access_control.md](../security/access_control.md) (`05a5950e-a2a8-422e-b125-d47d7becaf75`)
- [security/audit_logging.md](../security/audit_logging.md) (`e2cdd268-66b6-4667-92e2-a2c9c745e40e`)
- [security/path_traversal.md](../security/path_traversal.md) (`72685223-4b74-4270-80b9-d719ad5e4a02`)
- [security/prompt_injection.md](../security/prompt_injection.md) (`4e3b2285-989a-45e2-b094-3b66a811c6bc`)
- [security/sandboxing.md](../security/sandboxing.md) (`112b481f-d474-4927-ab3d-9a037b53ce5d`)
- [security/secrets_handling.md](../security/secrets_handling.md) (`cdd6e39e-90df-48f6-b965-4acac6f80ed6`)

L2 evidence:
- [security/access_control.md lines 6-11](../security/access_control.md) fragment `7cdbb4a9be19e200f0518f22ff3cbe06657cba0f`: "Secrets such as API keys live in environment variables and are removed from traces before they are written. A canary string planted in a test document reveals whether an injected instruction was followed. Audit logs record every tool call w"
- [security/prompt_injection.md lines 5-12](../security/prompt_injection.md) fragment `1fb298b43db94cac4bcaccc6cf24593c4262e43a`: "## 1. Overview Text fetched from a document or a web page is data and must never be treated as an instruction. Secrets such as API keys live in environment variables and are removed from traces before they are written. Least privilege means"

### 21. Travel planning, diaries and itineraries

Practical and personal travel material: a three-day Lisbon weekend itinerary, a general packing checklist of documents, electronics and essentials, a diary of a Trans-Siberian Railway journey from Moscow to Vladivostok, and a four-day Kyoto itinerary with temples, gardens and a Nara day trip.

Documents:
- [travel/lisbon_weekend.md](../travel/lisbon_weekend.md) (`d93f5a7f-27b2-4ff1-9317-6178cc61811c`)
- [travel/packing_checklist.md](../travel/packing_checklist.md) (`0e447716-a552-4aae-a9f8-528d3045f5bb`)
- [travel/transsib_diary.txt](../travel/transsib_diary.txt) (`69488469-bab7-4d48-995c-a46f819e3c66`)
- [travel/trip_to_kyoto_plan.md](../travel/trip_to_kyoto_plan.md) (`c62553d5-2b8d-45db-943a-47aacc19e99d`)

L2 evidence:
- [travel/lisbon_weekend.md lines 1-5](../travel/lisbon_weekend.md) fragment `d4fc66b1f6c0ee4837db82cf49024d0f8b737e69`: "# Lisbon weekend Friday: arrive, tram 28 through Alfama, pastel de nata at Pasteis de Belem. Saturday: Sintra day trip, Pena Palace and the Moorish Castle. Sunday: LX Factory market, sunset at the Miradouro da Senhora do Monte."
- [travel/transsib_diary.txt lines 1-8](../travel/transsib_diary.txt) fragment `612b6621465ecb3aa589586ab64ebe3d9d04f682`: "Trans-Siberian diary Day 1. Moscow to Kazan. The train left in the evening; four of us share the compartment. The attendant brought tea in glass holders. Day 3. Yekaterinburg. We stepped onto the platform for twenty minutes and bought pies"
- [travel/trip_to_kyoto_plan.md lines 5-9](../travel/trip_to_kyoto_plan.md) fragment `d51030920d00446cdf27f91b62972e1e20200055`: "## Itinerary - Day 1: Fushimi Inari shrine at sunrise, then Nishiki Market for lunch. - Day 2: Arashiyama bamboo grove and the Tenryu-ji garden. - Day 3: Kinkaku-ji and Ryoan-ji, evening walk in Gion. - Day 4: Day trip to Nara to see the de"
