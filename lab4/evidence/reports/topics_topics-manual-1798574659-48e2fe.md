# Corpus topic report topics-manual-1798574659-48e2fe

- Run: `topics-manual-1798574659`
- Corpus frozen at (UTC): 2026-12-29 20:04:21
- Status: PARTIAL
- Coverage: 6 of 62 documents assigned to topics

## Topics

### 1. Home cooking and baking

Practical kitchen guides: a sourdough bread schedule, basic knife skills and blade care (original and a copy), and menu planning notes for a weekend dinner.

Documents:
- [baking/sourdough_bread_guide.md](../baking/sourdough_bread_guide.md) (`411a858c-35b8-4366-a68a-026244ca20f0`)
- [cooking/copy_of_knife_skills.txt](../cooking/copy_of_knife_skills.txt) (`d53ea38c-c651-49a1-b235-46d7c201ccc4`)
- [cooking/knife_skills.txt](../cooking/knife_skills.txt) (`eb89e58b-923a-47a3-82e3-1dbb71868209`)
- [cooking/team_b_notes.md](../cooking/team_b_notes.md) (`a3d54daa-090f-4db1-a358-209bbd194872`)

L2 evidence:
- [baking/sourdough_bread_guide.md lines 5-12](../baking/sourdough_bread_guide.md) fragment `cac4e71d759a656e7b08f9162bac9ae8e1deb953`: "## Basic schedule 1. Feed the starter 8 hours before mixing. 2. Mix 500 g flour, 350 g water, 100 g active starter and 10 g salt. 3. Fold the dough every 30 minutes during a 4-hour bulk fermentation. 4. Shape, then proof in the fridge overn"
- [cooking/knife_skills.txt lines 1-9](../cooking/knife_skills.txt) fragment `951811a2b4bc14bc5173696f39c8d16770768928`: "Knife skills for home cooks A sharp knife is safer than a dull one because it needs less force. The claw grip: curl the fingertips of the guiding hand inward and let the knuckles guide the blade. The rock chop: keep the tip on the board and"
- [cooking/team_b_notes.md lines 1-7](../cooking/team_b_notes.md) fragment `c5124f0344611c59c72f2866cbd4886f0ef7fe8d`: "# Team B notes Menu planning for the weekend dinner: - Starter: roasted tomato soup with basil. - Main: mushroom risotto, stir the rice slowly and add the stock ladle by ladle. - Dessert: lemon tart, bake the crust blind for 15 minutes. - T"

### 2. Database and search engine internals

Reference notes on data infrastructure: PostgreSQL index types (B-tree, partial, covering) and their maintenance cost, and Elasticsearch BM25 scoring with analyzers and field mappings.

Documents:
- [databases/postgres_indexing_basics.md](../databases/postgres_indexing_basics.md) (`dfe662e0-3d74-45ea-8c1f-08ce797c319f`)
- [elasticsearch/bm25_scoring.md](../elasticsearch/bm25_scoring.md) (`966e6e96-539a-46c8-b148-34ed30c9c262`)

L2 evidence:
- [databases/postgres_indexing_basics.md lines 3-4](../databases/postgres_indexing_basics.md) fragment `030cc0b1c7956e2af901a328f06c7fbc7c4d6dac`: "## B-tree indexes The default index type supports equality and range queries and keeps data sorted. Most primary keys and foreign keys rely on it."
- [elasticsearch/bm25_scoring.md lines 5-12](../elasticsearch/bm25_scoring.md) fragment `d42020e929c4ba3dd8de4a959f5d0494048696eb`: "## 1. Overview A text field is analyzed into tokens, while a keyword field is stored as one exact value. Scores for full-text queries come from BM25, which rewards rare terms and penalizes very long fields. A dense_vector field stores one f"

## Not covered

- agents/checkpointing.md (`dc6d08fa-6bb6-4730-9a11-19fab1629752`): no topic assigned
- agents/context_compaction.md (`0433c7e6-05c9-48ca-9bd3-f992d014fa0a`): no topic assigned
- agents/guardrails.md (`0b75438f-5775-4f0e-9d39-a9f2f49ae4d9`): no topic assigned
- agents/react_loop.md (`c856b72b-0a23-4427-8fbc-deab78bd8930`): no topic assigned
- agents/subagents.md (`75dbe787-aaf4-4efb-b2aa-76788825e83d`): no topic assigned
- agents/tool_calling.md (`b7d77a6b-7b6f-4fe9-add8-6fe8e33fe03f`): no topic assigned
- elasticsearch/bulk_indexing.md (`08385770-763f-48a0-8741-bd710fa2da64`): no topic assigned
- elasticsearch/dense_vector_knn.md (`7ea9d2c5-411d-4c91-a8ce-d33fc77f6e7b`): no topic assigned
- elasticsearch/index_mappings.md (`5476bf48-a026-409e-a4e9-dc47e9c70463`): no topic assigned
- elasticsearch/shard_allocation.md (`338a7159-40f5-4f48-b06b-1f3195a6e409`): no topic assigned
- elasticsearch/snapshot_restore.md (`b4bd3a92-3f16-494a-b9e0-6522707b3176`): no topic assigned
- machine_learning/attention_is_all_you_need_summary.md (`af39f6e6-21a4-4b4d-aab3-3513bd31984b`): no topic assigned
- machine_learning/gradient_descent_basics.txt (`cc490c9d-59de-4e42-a815-f561d6f67827`): no topic assigned
- machine_learning/long_report.md (`6d6eb191-9471-4190-840c-83f803679c2e`): no topic assigned
- machine_learning/meeting notes 2026.md (`c5c80505-4b31-4ca4-b984-54e1b191f9e0`): no topic assigned
- machine_learning/overfitting_and_regularization.md (`a6a93366-9e94-4b3e-b934-6c8ee34bc1aa`): no topic assigned
- machine_learning/team_a_notes.md (`881c607d-e285-4447-9522-b6203a24cb57`): no topic assigned
- observability/alerting_rules.md (`bb212137-e31a-4847-be90-8c39978c5104`): no topic assigned
- observability/log_pipelines.md (`a51ac845-aec9-4ca3-8532-e8e38d3fd588`): no topic assigned
- observability/metrics_basics.md (`3d50321f-8404-4d45-a3ea-0aabfac5c1e5`): no topic assigned
- observability/tracing_spans.md (`e8af1da0-820e-46ab-8297-29b6620e7ddd`): no topic assigned
- operations/docker_image_layers.md (`84681961-8f9c-410d-8359-79fd0d783aa0`): no topic assigned
- operations/git_branching_strategies.md (`7c906088-5f4d-4d87-a80b-6640ec244b2f`): no topic assigned
- operations/kubernetes_probes.md (`7b9e4507-8396-43c8-a273-7cfe949fc62e`): no topic assigned
- operations/rate_limiting_algorithms.md (`7110c9b5-2152-4e29-ae4b-39034cc8c1f1`): no topic assigned
- operations/redis_caching_patterns.md (`85b9d8d3-5862-4416-9d1d-65f3bd6581b3`): no topic assigned
- operations/runbooks/runbook_01_disk_watermark.md (`1aac984f-f712-4bbd-8ade-288c22ab0bb3`): no topic assigned
- operations/runbooks/runbook_02_node_restart.md (`52d2e1ad-ddaf-4734-a16f-a6fc889c5d46`): no topic assigned
- operations/runbooks/runbook_03_shard_unassigned.md (`941ff090-340b-4d8e-8100-a16e10517bc3`): no topic assigned
- operations/runbooks/runbook_04_slow_queries.md (`4a4c5d02-9d07-49db-981b-c89461137054`): no topic assigned
- operations/runbooks/runbook_05_heap_pressure.md (`fb06353c-7431-4aa9-b5cc-dffa9bf9578c`): no topic assigned
- operations/runbooks/runbook_06_snapshot_failure.md (`b854771f-363a-4a42-b0ce-dca873b7f19f`): no topic assigned
- operations/runbooks/runbook_07_checkpoint_lock.md (`30c771a9-77fe-458d-87d5-efb7b94208c0`): no topic assigned
- operations/runbooks/runbook_08_stuck_task.md (`26a45c0a-a66b-4e75-b06a-ccf00d8ab6a2`): no topic assigned
- operations/runbooks/runbook_09_token_budget.md (`42bb460c-3109-470a-9984-f163c763105d`): no topic assigned
- operations/runbooks/runbook_10_mcp_disconnect.md (`7b5b1731-c735-44bf-8015-e8d1f110251c`): no topic assigned
- operations/runbooks/runbook_11_embedding_drift.md (`77d13433-a2f7-40c1-95f9-2fd830a2c205`): no topic assigned
- operations/runbooks/runbook_12_index_rebuild.md (`2fed616e-5a3f-4ff1-b6c7-0ac3b44ec977`): no topic assigned
- personal_finance/monthly_budget.md (`ef92bc41-f106-4796-858d-96c635af9e78`): no topic assigned
- retrieval/chunking_strategies.md (`0491986e-5190-4658-ac55-a4522097049f`): no topic assigned
- retrieval/embeddings_e5.md (`6ba315d4-73f6-454c-8f05-9970d726e8ba`): no topic assigned
- retrieval/evaluation_metrics.md (`9470ee96-dc83-4c5c-a17b-c0c926aecbcc`): no topic assigned
- retrieval/hybrid_ranking.md (`482f89c3-d2e3-4539-a4cf-6a6a8da74125`): no topic assigned
- retrieval/query_rewriting.md (`71e79085-e19f-4254-a49b-8c6d58a474bd`): no topic assigned
- retrieval/reranking.md (`b1d6a44b-3a37-4d0b-a531-fcf87be3ecef`): no topic assigned
- security/access_control.md (`05a5950e-a2a8-422e-b125-d47d7becaf75`): no topic assigned
- security/audit_logging.md (`e2cdd268-66b6-4667-92e2-a2c9c745e40e`): no topic assigned
- security/path_traversal.md (`72685223-4b74-4270-80b9-d719ad5e4a02`): no topic assigned
- security/prompt_injection.md (`4e3b2285-989a-45e2-b094-3b66a811c6bc`): no topic assigned
- security/sandboxing.md (`112b481f-d474-4927-ab3d-9a037b53ce5d`): no topic assigned
- security/secrets_handling.md (`cdd6e39e-90df-48f6-b965-4acac6f80ed6`): no topic assigned
- stews/borscht_recipe.txt (`6c45ec14-5e38-419a-a951-f92c7a139a9d`): no topic assigned
- travel/lisbon_weekend.md (`d93f5a7f-27b2-4ff1-9317-6178cc61811c`): no topic assigned
- travel/packing_checklist.md (`0e447716-a552-4aae-a9f8-528d3045f5bb`): no topic assigned
- travel/transsib_diary.txt (`69488469-bab7-4d48-995c-a46f819e3c66`): no topic assigned
- travel/trip_to_kyoto_plan.md (`c62553d5-2b8d-45db-943a-47aacc19e99d`): no topic assigned
- part 0: analysis failed or incomplete
- part 2: analysis failed or incomplete
- part 3: analysis failed or incomplete
- part 4: analysis failed or incomplete
- part 5: analysis failed or incomplete
- part 6: analysis failed or incomplete
- part 7: analysis failed or incomplete
- part 8: analysis failed or incomplete
- part 9: analysis failed or incomplete
- part 10: analysis failed or incomplete
- merge answer is not valid JSON; drafts were merged by identical title
- part 0: model_unavailable: OpenAIConnectionError: Connection error.
- part 2: model_unavailable: OpenAIConnectionError: Connection error.
- part 3: model_unavailable: OpenAITimeoutError: Request timed out.
- part 4: model_unavailable: OpenAITimeoutError: Request timed out.
- part 5: model_unavailable: OpenAITimeoutError: Request timed out.
- part 6: model_unavailable: OpenAITimeoutError: Request timed out.
- part 7: model_unavailable: OpenAITimeoutError: Request timed out.
- part 8: model_unavailable: OpenAITimeoutError: Request timed out.
- part 9: model_unavailable: OpenAITimeoutError: Request timed out.
- part 10: model_unavailable: OpenAITimeoutError: Request timed out.
