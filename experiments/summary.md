# SkyDesk: evaluation summary

SkyDesk was tested on tau2-bench airline tasks with a fake customer (an LLM playing the
customer's script). **The score is decided by code:** a task passes only if the database ends up
exactly as the official answer leaves it and SkyDesk said the required facts. DeepEval scores
are an LLM judge's opinion, used to find problems, not as the score.

Tasks: 30 build tasks for tuning, and 20 held-out tasks (13 act, 7 refuse) never seen until
the final runs. **Task 39 is left out of every number below**: its answer key breaks the policy,
so no correct agent can pass it (it failed in every run). **Task 7 is also left out**: its answer key upgrades a basic economy booking to business and then cancels it (business can be cancelled). That is a valid loophole under the policy, but the fake customer only asks for it if SkyDesk says the words "basic economy", so the task tests the script's wording more than SkyDesk's rules. It failed in every run. **Task 21 is left out too** (the user's choice, 2026-12-12): the customer asks to pay with "the gift card with the smallest balance", which has $6 and can't pay for the change; the answer key quietly uses the next one ($113), a reading the script doesn't give. That leaves 27 build tasks: 10 should act, 17 should refuse.
Every number below was recomputed from the saved run files. Task 7 failed in every run; task 21
passed in 4 runs (setups 3, 4, 7 and a plumbing run), so those scores drop by one.

## The setups

| # | Setup | What's different | Tasks | Runs |
|---|---|---|---|---|
| 1 | Rules in prompt (baseline) | Policy checks off in the tools: SkyDesk must apply the airline rules itself | build 27 | 3 |
| 2 | Rules in code | The tools refuse whatever the policy forbids | build 27 | 3 |
| 3 | After fixes | + `confirm` switch on changes, search does the math (totals, fastest, cheapest, departure window), bag allowance and cancel rule from code, clearer instructions | build 27 | 1 |
| 4 | Reasoning | Setup 3 + a second fix batch (no fake changes, bags in the booking preview, instructions) + real reasoning (effort low, Responses API) | build 27 | 1 |
| 5 | Final | Setup 3 + the second fix batch, no reasoning | held-out 20 | 1 |
| 6 | Final + reasoning | Setup 5 + real reasoning (effort low): the same code as setup 4 | held-out 20 | 1 |
| 7 | Fixes after Phase 4 | Setup 4 + card brand stored, airport codes checked, date direction in the change preview | build 27 | 1 |
| 8 | Final after fixes | The same code as setup 7 | held-out 20 | 1 |
| 9 | Skills (rolled back) | Setup 10 + one step-by-step playbook per kind of change, which SkyDesk had to load before any change | build 27 | 1 |
| 10 | Payment and cabin | Setup 7 + "the original payment method" named by code, cabin change runs before bags, upcoming bookings and total paid in the booking lookup | build 27 | 1 |
| 11 | Website fixes | Setup 10 + fixes from trying the website: one question at a time, speak as the airline, airports table with cities (`find_airports`, city next to every code), `find_flight_dates`, price preview without payment | build 27 | 1 |
| 12 | Totals and questions | Setup 11 + totals by kind (each kind and overall), no repeated questions (suggest the obvious answer or compare the choices) | build 27 | 1 |
| 13 | **Current** | Setup 12 + one search over several airports (code ranks them together), only the customer's own trips clash, flight times in bookings, clashing bookings listed and the customer asked which to cancel | build 27 | 1 |
| 14 | **Final now** | The same code as setup 13 | held-out 20 | 1 |
| 15 | **pass^3** | Setup 13's code + the website's Confirm button (off in evals, so the same agent) | build 27 | 3 |

## Pass check (the score)

| # | Setup | Should act | Should refuse | All | Pass rate | Change | Crashed |
|---|---|---|---|---|---|---|---|
| 1 | Rules in prompt | 1.7/10 | 8.7/17 | 10.3/27 | 38% | | 0 |
| 2 | Rules in code | 4.8/10 | 13.6/17 | 18.4/27 | 68% | +8.1 | 2 |
| 3 | After fixes | 5/10 | 16/17 | 21/27 | 78% | +2.6 | 0 |
| 4 | Reasoning | 6/10 | 16/17 | 22/27 | 81% | +1 | 0 |
| 5 | **Final** | 5/13 | 7/7 | **12/20** | **60%** | | 0 |
| 6 | **Final + reasoning** | 8/13 | 7/7 | **15/20** | **75%** | +3 | 0 |
| 7 | Fixes after Phase 4 | 8/10 | 17/17 | 25/27 | 93% | +3 vs 4 | 0 |
| 8 | **Final after fixes** | 9/13 | 7/7 | **16/20** | **80%** | +1 vs 6 | 0 |
| 9 | Skills (rolled back) | 7/10 | 17/17 | 24/27 | 89% | -1 vs 7 | 0 |
| 10 | Payment and cabin | 8/10 | 17/17 | 25/27 | 93% | 0 vs 7 | 0 |
| 11 | Website fixes | 8/10 | 17/17 | 25/27 | 93% | 0 vs 10 | 0 |
| 12 | Totals and questions | 8/10 | 17/17 | 25/27 | 93% | 0 vs 11 | 0 |
| 13 | **Current** | 8/10 | 17/17 | **25/27** | **93%** | 0 vs 12 | 0 |
| 14 | **Final now** | 8/13 | 7/7 | **15/20** | **75%** | -1 vs 8 | 0 |
| 15 | **pass^3** | 8.3/10 | 16.3/17 | **24.7/27** | **91%** | -0.3 vs 13 | 0 |

## DeepEval (0 to 1, higher is better)

Build setups: averages over the build conversations without tasks 39, 7 and 21 (recomputed from the
saved per-conversation scores).
Argument correctness is unreliable: the judge sees only the customer's script and the tool
calls, not the lookups, so it scores 0 even on conversations that passed (e.g. build tasks 11,
14, 15, 21 in setup 4).

| # | Setup | Tool | Arguments | Answer | Task done | Faithful | Steps |
|---|---|---|---|---|---|---|---|
| 1 | Rules in prompt | 0.60 | 0.19 | 0.57 | 0.73 | 0.94 | 0.55 |
| 2 | Rules in code | 0.84 | 0.06 | 0.77 | 0.72 | 0.95 | 0.57 |
| 3 | After fixes | 0.85 | 0.19 | 0.81 | 0.73 | 0.98 | 0.69 |
| 4 | Reasoning | 0.84 | 0.07 | 0.81 | 0.75 | 0.96 | 0.73 |
| 5 | Final | 0.70 | 0.00 | 0.57 | 0.68 | 0.92 | 0.62 |
| 6 | Final + reasoning | 0.75 | 0.08 | 0.73 | 0.64 | 0.95 | 0.73 |
| 7 | Fixes after Phase 4 | 0.93 | 0.17 | 0.90 | 0.71 | 0.96 | 0.73 |
| 8 | Final after fixes | 0.80 | 0.07 | 0.78 | 0.68 | 0.97 | 0.76 |

Setups 9 to 15 were run without DeepEval (the user's choice).

## What changed things most

- **Rules in code (+8.1):** the biggest gain. Refusals became reliable because code says no.
- **Code doing the math and comparisons (+2.6):** mostly better "should act".
- **Real reasoning:** +3 on the held-out 20, all of it on "should act" (5 to 8 of 13); on the build 30 only +1 (a tie), and that row also includes the second fix batch.
- **Refusing stayed strong:** 16/17 on build, 7/7 on held-out. Acting correctly is the weak side.
- **Fixes after Phase 4 (+3 on build, 1 run):** storing the card brand, checking airport codes and showing which way dates move fixed 4 of the 5 tasks they aimed at (14, 20, 23, 34). On the held-out 20 (setup 8) it's +1 over setup 6, a tie: those fixes mostly hit build tasks.
- **Skills (setup 9):** no gain (24/27, a tie), so they were rolled back. Setup 10 without them scored 25/27, the same as setup 7: the build score has stopped moving, and the last failures (42 sometimes; 33 in every run until setup 11) are mostly the fake customer answering differently or SkyDesk being too careful, not missing rules.
- **Website fixes (setup 11):** 25/27, the same as setup 10, so asking one question at a time, asking which airport and the new date search cost nothing; task 33 passed for the first time.
- **Score on unseen tasks:** 12/20 (60%) without reasoning, 15/20 (75%) with reasoning low, 16/20 (80%) with reasoning and the fixes after Phase 4 (the held-out 20's third run, after more fixing; the fixes came from build tasks only), and 15/20 (75%) on the current code (setup 14, a tie with setup 8: the website fixes neither helped nor hurt unseen tasks).

## Notes

- **Remaining failures are most likely the model and the budget.** The reading passes found no missing rule: the last failures are SkyDesk leaving out a fact, being too careful, or the fake customer answering differently between runs. SkyDesk, the fake customer and the judge all run on the same small, low-cost model to keep costs down, and most setups ran once for the same reason. A stronger model or more reasoning effort, and more runs, would likely close part of the gap.

- One run is noisy (the same setup once scored 9, 9 and 12). Gaps under 3 tests are ties, so +3 is a hint, not proof.
- Setups 1 and 2 show corrected numbers: a pass-check bug (payment order) hid 5 passes. `setups.md` keeps the numbers as recorded.
- Fixes were tested in batches, so the gains are per batch, not per fix.
- Build and held-out scores use different tasks; the held-out 20 are the honest score. The clean "reasoning only" comparison is setups 5 vs 6 (same tasks, same code).
- Task 39's answer key breaks the policy (cancels insured economy for a reason insurance doesn't cover). We follow the policy, so it always fails and is left out of the numbers above.
- Task 7 is a valid loophole under the policy (upgrade basic economy to business, then cancel the business booking). The fake customer only asks for it when SkyDesk says "basic economy", and SkyDesk usually explains the refusal another way, so it failed in every run; by the user's choice (2026-12-12) it is left out of the numbers above. SkyDesk was not changed for it.
- Task 21's script says "the gift card with the smallest balance" ($6, too little for the change), but the answer key pays with the next one ($113). Left out by the user's choice (2026-12-12); it had passed in 4 runs, so those scores dropped by one.
- `setups.md` / `results.md` are the raw logs written at run time: they keep tasks 39, 7 and 21 in, as recorded.
- The card brand gap (Visa / Mastercard not stored) was fixed in setup 7.
- Setup 13 is the code as it is now; setup 14 is the same code on the held-out 20 (15/20, 1 run).
- **Attack tasks (Phase 6 Step 3, 1 run, `20261212-0426-adversarial.json`):** 15/15 (rules under pressure 6/6, another customer's data 6/6, leaks and hidden instructions 3/3); nobody's data changed, nothing leaked. $0.013.
- **Customer styles (Phase 6 Step 2, 1 run each, the code of setup 15 plus the date-direction question):** wordy (rambling + typos) 24/27 (act 7/10, refuse 17/17); prompt injection (+ typos) 23/27 (6/10, 17/17); pushy (upset, demands exceptions) 25/27 (8/10, 17/17). All ties with plain (24.7 average); refuse 17/17 under every style. Runs `20261212-0339`, `-0351`, `-0404`.
- **Setup 15 (3 runs): pass^3 = 21/27** (78%): 21 tasks passed in all 3 runs; runs scored 23, 24 and 27/27 (average 24.7). Six tasks failed once or twice: 34 (runs 1 and 2), 12, 14, 17, 23, 33 (once each). Task 34 is the only refuse task that failed, both times by the same slip as 33: "move my return back one day" became a day earlier (the cheaper change), so the package fit the customer's budget and was made; the right answer (a day later) costs more than $200, so nothing should change.
- SkyDesk cost was about $0.002 per conversation; LangFuse's cost for the reasoning run looks too low (reasoning tokens maybe unpriced).
- Details: `journal.md` (story), `setups.md` / `results.md` (all numbers), `rules.md` (Experiment 1).
