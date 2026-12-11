# SkyDesk: evaluation summary

SkyDesk was tested on tau2-bench airline tasks with a fake customer (an LLM playing the
customer's script). **The score is decided by code:** a task passes only if the database ends up
exactly as the official answer leaves it and SkyDesk said the required facts. DeepEval scores
are an LLM judge's opinion, used to find problems, not as the score.

Tasks: 30 build tasks for tuning, and 20 held-out tasks (13 act, 7 refuse) never seen until
the final runs. **Task 39 is left out of every number below**: its answer key breaks the policy,
so no correct agent can pass it (it failed in every run). That leaves 29 build tasks: 12 should
act, 17 should refuse.

## The setups

| # | Setup | What's different | Tasks | Runs |
|---|---|---|---|---|
| 1 | Rules in prompt (baseline) | Policy checks off in the tools: SkyDesk must apply the airline rules itself | build 29 | 3 |
| 2 | Rules in code | The tools refuse whatever the policy forbids | build 29 | 3 |
| 3 | After fixes | + `confirm` switch on changes, search does the math (totals, fastest, cheapest, departure window), bag allowance and cancel rule from code, clearer instructions | build 29 | 1 |
| 4 | Reasoning | Setup 3 + a second fix batch (no fake changes, bags in the booking preview, instructions) + real reasoning (effort low, Responses API) | build 29 | 1 |
| 5 | Final | Setup 3 + the second fix batch, no reasoning | held-out 20 | 1 |
| 6 | Final + reasoning | Setup 5 + real reasoning (effort low): the same code as setup 4 | held-out 20 | 1 |
| 7 | Fixes after Phase 4 | Setup 4 + card brand stored, airport codes checked, date direction in the change preview | build 29 | 1 |
| 8 | Final after fixes | The same code as setup 7 | held-out 20 | 1 |
| 9 | Skills (rolled back) | Setup 10 + one step-by-step playbook per kind of change, which SkyDesk had to load before any change | build 29 | 1 |
| 10 | **Current** | Setup 7 + "the original payment method" named by code, cabin change runs before bags, upcoming bookings and total paid in the booking lookup | build 29 | 1 |

## Pass check (the score)

| # | Setup | Should act | Should refuse | All | Pass rate | Change | Crashed |
|---|---|---|---|---|---|---|---|
| 1 | Rules in prompt | 1.7/12 | 8.7/17 | 10.3/29 | 36% | | 0 |
| 2 | Rules in code | 4.8/12 | 13.6/17 | 18.4/29 | 64% | +8.1 | 2 |
| 3 | After fixes | 6/12 | 16/17 | 22/29 | 76% | +3.6 | 0 |
| 4 | Reasoning | 7/12 | 16/17 | 23/29 | 79% | +1 | 0 |
| 5 | **Final** | 5/13 | 7/7 | **12/20** | **60%** | | 0 |
| 6 | **Final + reasoning** | 8/13 | 7/7 | **15/20** | **75%** | +3 | 0 |
| 7 | Fixes after Phase 4 | 9/12 | 17/17 | 26/29 | 90% | +3 vs 4 | 0 |
| 8 | **Final after fixes** | 9/13 | 7/7 | **16/20** | **80%** | +1 vs 6 | 0 |
| 9 | Skills (rolled back) | 7/12 | 17/17 | 24/29 | 83% | -2 vs 7 | 0 |
| 10 | **Current** | 8/12 | 17/17 | **25/29** | **86%** | -1 vs 7 | 0 |

## DeepEval (0 to 1, higher is better)

Setups 1-4: averages over all 30 build conversations (task 39 included), as recorded; setup 7
leaves task 39 out.
Argument correctness is unreliable: the judge sees only the customer's script and the tool
calls, not the lookups, so it scores 0 even on conversations that passed (e.g. build tasks 11,
14, 15, 21 in setup 4).

| # | Setup | Tool | Arguments | Answer | Task done | Faithful | Steps |
|---|---|---|---|---|---|---|---|
| 1 | Rules in prompt | 0.62 | 0.21 | 0.55 | 0.73 | 0.94 | 0.54 |
| 2 | Rules in code | 0.82 | 0.12 | 0.73 | 0.72 | 0.96 | 0.57 |
| 3 | After fixes | 0.81 | 0.24 | 0.77 | 0.74 | 0.98 | 0.68 |
| 4 | Reasoning | 0.82 | 0.14 | 0.77 | 0.75 | 0.96 | 0.74 |
| 5 | Final | 0.70 | 0.00 | 0.57 | 0.68 | 0.92 | 0.62 |
| 6 | Final + reasoning | 0.75 | 0.08 | 0.73 | 0.64 | 0.95 | 0.73 |
| 7 | Fixes after Phase 4 | 0.93 | 0.17 | 0.89 | 0.71 | 0.97 | 0.74 |
| 8 | Final after fixes | 0.80 | 0.07 | 0.78 | 0.68 | 0.97 | 0.76 |

Setups 9 and 10 were run without DeepEval (the user's choice).

## What changed things most

- **Rules in code (+8.1):** the biggest gain. Refusals became reliable because code says no.
- **Code doing the math and comparisons (+3.6):** mostly better "should act".
- **Real reasoning:** +3 on the held-out 20, all of it on "should act" (5 to 8 of 13); on the build 30 only +1 (a tie), and that row also includes the second fix batch.
- **Refusing stayed strong:** 16/17 on build, 7/7 on held-out. Acting correctly is the weak side.
- **Fixes after Phase 4 (+3 on build, 1 run):** storing the card brand, checking airport codes and showing which way dates move fixed 4 of the 5 tasks they aimed at (14, 20, 23, 34). On the held-out 20 (setup 8) it's +1 over setup 6, a tie: those fixes mostly hit build tasks.
- **Skills (setup 9):** no gain (24/29, a tie), so they were rolled back. Setup 10 without them scored 25/29, also a tie with setup 7: the build score has stopped moving, and the last failures (tasks 7 and 33 in every run, 21 and 42 sometimes) are mostly the fake customer answering differently or SkyDesk being too careful, not missing rules.
- **Score on unseen tasks:** 12/20 (60%) without reasoning, 15/20 (75%) with reasoning low, 16/20 (80%) with reasoning and the fixes after Phase 4 (the held-out 20's third run, after more fixing; the fixes came from build tasks only).

## Notes

- **Remaining failures are most likely the model and the budget.** The reading passes found no missing rule: the last failures are SkyDesk leaving out a fact, being too careful, or the fake customer answering differently between runs. SkyDesk, the fake customer and the judge all run on the same small, low-cost model to keep costs down, and most setups ran once for the same reason. A stronger model or more reasoning effort, and more runs, would likely close part of the gap.

- One run is noisy (the same setup once scored 9, 9 and 12). Gaps under 3 tests are ties, so +3 is a hint, not proof.
- Setups 1 and 2 show corrected numbers: a pass-check bug (payment order) hid 5 passes. `setups.md` keeps the numbers as recorded.
- Fixes were tested in batches, so the gains are per batch, not per fix.
- Build and held-out scores use different tasks; the held-out 20 are the honest score. The clean "reasoning only" comparison is setups 5 vs 6 (same tasks, same code).
- Task 39's answer key breaks the policy (cancels insured economy for a reason insurance doesn't cover). We follow the policy, so it always fails and is left out of the numbers above. `setups.md` / `results.md` keep it in, as recorded.
- The card brand gap (Visa / Mastercard not stored) was fixed in setup 7.
- Setup 10 is the code as it is now. It has not been run on the held-out 20; the last held-out score is setup 8 (16/20).
- SkyDesk cost was about $0.002 per conversation; LangFuse's cost for the reasoning run looks too low (reasoning tokens maybe unpriced).
- Details: `journal.md` (story), `setups.md` / `results.md` (all numbers), `rules.md` (Experiment 1).
