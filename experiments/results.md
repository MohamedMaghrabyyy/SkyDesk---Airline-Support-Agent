# Eval results

One row per run of `evals/run.py` (added automatically). Scored by code: the database must match the official answer and required facts must be said. Each row is one repetition; average the repetitions of a setup, and treat gaps under 3 tests as ties.

The DeepEval columns are the judge model's average opinion (0 to 1), for finding problems, not the score: tool = tool correctness, args = argument correctness, answer = answer correctness, done = task completion, faithful = faithfulness, steps = step efficiency. Cost = SkyDesk + fake customer; judge cost is separate.

| Run | Setup | Agent / customer model | Should act | Should refuse | All | Cost | tool | args | answer | done | faithful | steps | Judge cost | LangFuse |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
