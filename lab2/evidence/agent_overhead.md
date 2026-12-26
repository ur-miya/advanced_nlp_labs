# Fixed prompt overhead of the harness agent

Counter: tiktoken; server factors from `token_calibration.md` (text x1.2, tool schemas x1.5, request overhead 52).

System prompt: 243 tokens. Pinned task: 238 tokens. Tools: 888 tokens (ls 95, write 196, read_range 216, search_fulltext 190, read_artifact 191).

Answer reserve 1024, safety margin 256.

| Working limit | Prompt limit | Summary cap | Fixed part | Fixed share | Room before compaction |
|---|---|---|---|---|---|
| 4096 | 2816 | 422 | 2468 | 88% | -216 |
| 6144 | 4864 | 729 | 2836 | 58% | 1055 |
| 8192 | 6912 | 1036 | 3205 | 46% | 2324 |

Smallest working limit with a fixed share of at most 45% and room for two page reads (1800 tokens): none of the listed.
