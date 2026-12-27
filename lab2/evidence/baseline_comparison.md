### Scenario A: large document

| Metric | Harness | Baseline run 1 | Baseline run 2 | Baseline run 3 |
|---|---|---|---|---|
| Outcome | completed | finished | finished | finished |
| Model calls | 22 | 14 | 13 | 13 |
| Tool calls | 33 | 25 | 24 | 24 |
| Peak input tokens of one model call | 5483 | 21223 | 8364 | 8364 |
| Input tokens, sum | 87983 | 114093 | 69749 | 69749 |
| Output tokens, sum | 5761 | 2166 | 2045 | 2044 |
| Wall seconds | 45.0 | 20.4 | 17.2 | 17.2 |
| Control facts found | 6 of 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| Page citations | 8 | 14 | 14 | 14 |
| Largest tool result, characters | limited by the harness | 25941 | 1132 | 1132 |
| Compactions | 4 | 0 | 0 | 0 |
| Evidence items saved | 6 | no such tool | no such tool | no such tool |

### Scenario B: web research

| Metric | Harness | Baseline |
|---|---|---|
| Outcome | completed | finished |
| Model calls | 52 | 7 |
| Tool calls | 47 | 14 |
| Web searches | 5 | 3 |
| Pages read | 9 | 6 |
| Read pages cited in the review | 5 | 6 |
| Peak input tokens of one model call | 5497 | 21048 |
| Input tokens, sum | 208203 | 89113 |
| Output tokens, sum | 17953 | 1642 |
| Wall seconds | 419.3 | 68.2 |
| Compactions | 8 | 0 |
| Evidence items saved | 8 | no such tool |
| Checks passed | 16 of 16 | not applicable |
