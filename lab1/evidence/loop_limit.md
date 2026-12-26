# Step limit evidence

A scripted model that always calls `ls` runs with `recursion_limit=10`.

- Turn 1: status `recursion_limit` after 10 graph updates and 5 tool calls (step limit (10) reached).
- Turn 2: status `completed`, answer: 'Yes, I am here. The listing loop was stopped by the step limit.'.
- History after both turns: 5 tool calls and 5 tool results (every call has a result).
- The trace is `lab1/evidence/traces/06_loop_limit.jsonl`.
