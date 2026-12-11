# Eval results

One row per run of `evals/run.py` (added automatically). Scored by code: the database must match the official answer and required facts must be said. Each row is one repetition; average the repetitions of a setup, and treat gaps under 3 tests as ties.

The DeepEval columns are the judge model's average opinion (0 to 1), for finding problems, not the score: tool = tool correctness, args = argument correctness, answer = answer correctness, done = task completion, faithful = faithfulness, steps = step efficiency. Cost = SkyDesk + fake customer; judge cost is separate. Crashed = conversations broken by an API error even after one retry; they are left out of the pass rates.

| Run | Setup | Agent / customer model | Should act | Should refuse | All | Crashed | Cost | tool | args | answer | done | faithful | steps | Judge cost | LangFuse |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| prompt-rules-baseline run 1/3 (20261211-0141) | rules in prompt, baseline | gpt-6-luna / gpt-6-luna | 2/13 | 7/17 | 9/30 | 0 | $0.0654 | 0.60 | 0.24 | 0.54 | 0.75 | 0.93 | 0.53 | $0.1415 | [experiment](https://us.cloud.langfuse.com/project/cmxgw3xqs04q9ad0jmbh4n50r/experiments/results?baseline=37b6df68a5c6a872) |
| prompt-rules-baseline run 2/3 (20261211-0141) | rules in prompt, baseline | gpt-6-luna / gpt-6-luna | 1/13 | 8/17 | 9/30 | 0 | $0.0578 | 0.59 | 0.18 | 0.55 | 0.69 | 0.92 | 0.59 | $0.1355 | [experiment](https://us.cloud.langfuse.com/project/cmxgw3xqs04q9ad0jmbh4n50r/experiments/results?baseline=b7fa2265f33786e6) |
| prompt-rules-baseline run 3/3 (20261211-0141) | rules in prompt, baseline | gpt-6-luna / gpt-6-luna | 1/13 | 11/17 | 12/30 | 0 | $0.0559 | 0.66 | 0.21 | 0.56 | 0.75 | 0.96 | 0.51 | $0.1337 | [experiment](https://us.cloud.langfuse.com/project/cmxgw3xqs04q9ad0jmbh4n50r/experiments/results?baseline=bfe49de7d6c0a2df) |
