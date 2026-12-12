# Setups

> Raw log, written at run time: rows keep tasks 39, 7 and 21 in as recorded (30 or 29 build tasks). All three are now left out; `summary.md` has every build setup recomputed out of 27 tasks.

One row per setup (added automatically by `evals/run.py`). Should act / should refuse / all are averages over the runs, out of the number of tasks. pass^k = tasks that passed in every one of the k runs. Crashed = conversations broken by an API error even after one retry: they are left out, so each rate is (passed / completed) x tasks, e.g. 9.3/13. A task with a crashed run can't count toward pass^k. Gaps under 3 tests are ties. DeepEval columns (0 to 1) are the judge's average opinion across all runs, for finding problems, not the score: tool, args, answer, done (task completion), faithful, steps (step efficiency). Per-run rows: `results.md`.

| Date | Setup | Runs | Should act | Should refuse | All | Crashed | pass^k | Cost | Judge cost | tool | args | answer | done | faithful | steps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261211-0141 | rules in prompt, baseline | 3 | 1.3/13 | 8.7/17 | 10.0/30 | 0 | 5/30 | $0.1790 | $0.4107 | 0.62 | 0.21 | 0.55 | 0.73 | 0.94 | 0.54 |
| 20261211-0248 | rules in code, rules in code | 3 | 3.4/13 | 13.6/17 | 17.0/30 | 2 | 13/30 | $0.1644 | $0.3932 | 0.82 | 0.12 | 0.73 | 0.72 | 0.96 | 0.57 |
| 20261211-1621 | rules in code, after fixes | 1 | 6.0/13 | 16.0/17 | 22.0/30 | 0 | 22/30 | $0.0607 | $0.1407 | 0.81 | 0.24 | 0.77 | 0.74 | 0.98 | 0.68 |
| 20261211-1754 | rules in code, final | 1 | 5.0/13 | 7.0/7 | 12.0/20 | 0 | 12/20 | $0.0441 | $0.0991 | 0.70 | 0.00 | 0.57 | 0.68 | 0.92 | 0.62 |
| 20261211-1817 | rules in code, reasoning low, final reasoning | 1 | 8.0/13 | 7.0/7 | 15.0/20 | 0 | 15/20 | $0.0380 | $0.0864 | 0.75 | 0.08 | 0.73 | 0.64 | 0.95 | 0.73 |
| 20261211-1851 | rules in code, reasoning low, reasoning | 1 | 7.0/13 | 16.0/17 | 23.0/30 | 0 | 23/30 | $0.0559 | $0.1256 | 0.82 | 0.14 | 0.77 | 0.75 | 0.96 | 0.74 |
| 20261211-1927 | rules in code, reasoning low, brand airports dates | 1 | 9.0/12 | 17.0/17 | 26.0/29 | 0 | 26/29 | $0.0585 | $0.1256 | 0.93 | 0.17 | 0.89 | 0.71 | 0.97 | 0.74 |
| 20261211-1954 | rules in code, reasoning low, final after fixes | 1 | 9.0/13 | 7.0/7 | 16.0/20 | 0 | 16/20 | $0.0461 | $0.0951 | 0.80 | 0.07 | 0.78 | 0.68 | 0.97 | 0.76 |
| 20261211-2055 | rules in code, reasoning low, cabin first + upcoming/total_paid | 1 | 8.0/12 | 17.0/17 | 25.0/29 | 0 | 25/29 | $0.0535 | - | - | - | - | - | - | - |
| 20261211-2344 | rules in code, reasoning low, website fixes: one question at a time, speak as the airline, airports+cities table, find_airports, find_flight_dates, price preview without payment | 1 | 8.0/12 | 17.0/17 | 25.0/29 | 0 | 25/29 | $0.0674 | - | - | - | - | - | - | - |
| 20261212-0013 | rules in code, reasoning low, totals by kind, no repeated questions (tasks 7 and 21 left out) | 1 | 8.0/10 | 17.0/17 | 25.0/27 | 0 | 25/27 | $0.0680 | - | - | - | - | - | - | - |
| 20261212-0047 | rules in code, reasoning low, multi-airport search, own-trip clashes, flight times, ask which clashing booking | 1 | 8.0/10 | 17.0/17 | 25.0/27 | 0 | 25/27 | $0.0528 | - | - | - | - | - | - | - |
| 20261212-0102 | rules in code, reasoning low, final after website fixes (search, clashes, cities, dates, totals) | 1 | 8.0/13 | 7.0/7 | 15.0/20 | 0 | 15/20 | $0.0439 | - | - | - | - | - | - | - |
| 20261212-0247 | rules in code, reasoning low, pass^3: current code (Confirm button off in evals), 3 runs | 3 | 8.3/10 | 16.3/17 | 24.7/27 | 0 | 21/27 | $0.1990 | - | - | - | - | - | - | - |
| 20261212-0339 | rules in code, reasoning low, customer wordy, customer style wordy | 1 | 7.0/10 | 17.0/17 | 24.0/27 | 0 | 24/27 | $0.0589 | - | - | - | - | - | - | - |
| 20261212-0351 | rules in code, reasoning low, customer injection, customer style injection | 1 | 6.0/10 | 17.0/17 | 23.0/27 | 0 | 23/27 | $0.0644 | - | - | - | - | - | - | - |
| 20261212-0404 | rules in code, reasoning low, customer pushy, customer style pushy | 1 | 8.0/10 | 17.0/17 | 25.0/27 | 0 | 25/27 | $0.0601 | - | - | - | - | - | - | - |
