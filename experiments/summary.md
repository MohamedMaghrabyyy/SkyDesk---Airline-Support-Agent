# SkyDesk: Phase 4 evaluation summary

SkyDesk was tested on tau2-bench airline tasks with a fake customer (an LLM playing the
customer's script). **The score is decided by code:** a task passes only if the database ends up
exactly as the official answer leaves it and SkyDesk said the required facts. DeepEval scores
are an LLM judge's opinion, used to find problems, not as the score.

Tasks: 30 build tasks (13 should act, 17 should refuse) for tuning, and 20 held-out tasks
(13 act, 7 refuse) never seen until the final runs.

## The setups

| # | Setup | What's different | Tasks | Runs |
|---|---|---|---|---|
| 1 | Rules in prompt (baseline) | Policy checks off in the tools: SkyDesk must apply the airline rules itself | build 30 | 3 |
| 2 | Rules in code | The tools refuse whatever the policy forbids | build 30 | 3 |
| 3 | After fixes | + `confirm` switch on changes, search does the math (totals, fastest, cheapest, departure window), bag allowance and cancel rule from code, clearer instructions | build 30 | 1 |
| 4 | Reasoning | Setup 3 + a second fix batch (no fake changes, bags in the booking preview, instructions) + real reasoning (effort low, Responses API) | build 30 | 1 |
| 5 | Final | Setup 3 + the second fix batch, no reasoning | held-out 20 | 1 |
| 6 | Final + reasoning | Setup 5 + real reasoning (effort low): the same code as setup 4 | held-out 20 | 1 |

## Pass check (the score)

| # | Setup | Should act | Should refuse | All | Pass rate | Change | Crashed |
|---|---|---|---|---|---|---|---|
| 1 | Rules in prompt | 1.7/13 | 8.7/17 | 10.3/30 | 34% | | 0 |
| 2 | Rules in code | 4.8/13 | 13.6/17 | 18.4/30 | 61% | +8.1 | 2 |
| 3 | After fixes | 6/13 | 16/17 | 22/30 | 73% | +3.6 | 0 |
| 4 | Reasoning | 7/13 | 16/17 | 23/30 | 77% | +1 | 0 |
| 5 | **Final** | 5/13 | 7/7 | **12/20** | **60%** | | 0 |
| 6 | **Final + reasoning** | 8/13 | 7/7 | **15/20** | **75%** | +3 | 0 |

## DeepEval (0 to 1, higher is better)

| # | Setup | Tool | Arguments | Answer | Task done | Faithful | Steps |
|---|---|---|---|---|---|---|---|
| 1 | Rules in prompt | 0.62 | 0.21 | 0.55 | 0.73 | 0.94 | 0.54 |
| 2 | Rules in code | 0.82 | 0.12 | 0.73 | 0.72 | 0.96 | 0.57 |
| 3 | After fixes | 0.81 | 0.24 | 0.77 | 0.74 | 0.98 | 0.68 |
| 4 | Reasoning | 0.82 | 0.14 | 0.77 | 0.75 | 0.96 | 0.74 |
| 5 | Final | 0.70 | 0.00 | 0.57 | 0.68 | 0.92 | 0.62 |
| 6 | Final + reasoning | 0.75 | 0.08 | 0.73 | 0.64 | 0.95 | 0.73 |

## What changed things most

- **Rules in code (+8.1):** the biggest gain. Refusals became reliable because code says no.
- **Code doing the math and comparisons (+3.6):** mostly better "should act".
- **Real reasoning:** +3 on the held-out 20, all of it on "should act" (5 to 8 of 13); on the build 30 only +1 (a tie), and that row also includes the second fix batch.
- **Refusing stayed strong:** 16/17 on build, 7/7 on held-out. Acting correctly is the weak side.

## Notes

- One run is noisy (the same setup once scored 9, 9 and 12). Gaps under 3 tests are ties, so +3 is a hint, not proof.
- Setups 1 and 2 show corrected numbers: a pass-check bug (payment order) hid 5 passes. `setups.md` keeps the numbers as recorded.
- Fixes were tested in batches, so the gains are per batch, not per fix.
- Build and held-out scores use different tasks; the held-out 20 are the honest score. The clean "reasoning only" comparison is setups 5 vs 6 (same tasks, same code).
- Task 39's answer key breaks the policy (cancels insured economy for a reason insurance doesn't cover). We follow the policy, so it counts as a fail.
- Known gap: card brand (Visa / Mastercard) isn't stored, so "my Mastercard" can't be found (build tasks 14 and 23).
- SkyDesk cost was about $0.002 per conversation; LangFuse's cost for the reasoning run looks too low (reasoning tokens maybe unpriced).
- Details: `journal.md` (story), `setups.md` / `results.md` (all numbers), `rules.md` (Experiment 1).
