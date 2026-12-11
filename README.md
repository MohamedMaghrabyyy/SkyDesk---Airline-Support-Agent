# SkyDesk: Airline Support Agent

SkyDesk is an AI support agent for a fake airline. Logged-in customers chat with it to book,
change and cancel flights, add bags, change passengers and ask for compensation, and it follows
the airline's rules while doing so. It is built on the airline domain of
[tau2-bench](https://github.com/sierra-research/tau2-bench) (its flights, customers, policy and
test tasks).

**Main idea: the model talks and chooses, the code checks the rules and does all the math.**
Prices, refunds, bag fees, payment splits and every policy check are worked out in plain Python,
so a pushy customer can't talk SkyDesk into something the rules forbid.

## How it works

- **Tools, not free text:** SkyDesk uses OpenAI tool calling with 12 tools: 6 that look things
  up (profile, booking, flight search, flight status, a calculator, hand-over to a human) and
  6 that change things (book, change flights, add bags, change passengers, cancel,
  compensation).
- **Rules in code:** `rules.py` holds the policy as small pure functions (who may cancel, what
  may change, bag allowance, payment limits). A refused action comes back to SkyDesk as a plain
  reason it explains to the customer.
- **Confirmation guard:** every change is previewed first (`confirm=false`) and only runs
  (`confirm=true`) if the customer said yes to that exact preview. Asking again can never
  change anything by accident.
- **Code does comparisons:** flight search returns whole trips with totals, the fastest option
  and the cheapest per cabin; bookings show the bag allowance, cancellation rule and the
  original payment method. SkyDesk reads these instead of working them out.
- **Identity from the login only:** the customer comes from the JWT; SkyDesk never sees or picks
  a user ID, and another customer's booking looks like "not found".
- **One database transaction per change**, with append-only payments (refunds are new rows).
- **Tracing:** every chat message and tool call is traced in LangFuse.

## Results

A task passes only if **the database ends up exactly as the official answer leaves it** and
SkyDesk said the required facts. This is checked by code, not by an LLM. A fake customer (an
LLM playing the task's script) does the chatting. Tasks: 29 build tasks for tuning (12 where
SkyDesk should act, 17 where it should refuse; task 39 is left out because its answer key breaks
the policy) and 20 held-out tasks (13 act, 7 refuse) kept unseen until the final runs.

### Pass check (the score)

| Setup | Tasks | Should act | Should refuse | All |
|---|---|---|---|---|
| Rules only in the prompt (baseline, 3 runs) | build 29 | 1.7/12 | 8.7/17 | 10.3/29 (36%) |
| Rules in code (3 runs) | build 29 | 4.8/12 | 13.6/17 | 18.4/29 (64%) |
| + confirmation switch, code does the math | build 29 | 6/12 | 16/17 | 22/29 (76%) |
| + reasoning (effort low) | build 29 | 7/12 | 16/17 | 23/29 (79%) |
| + card brand, airport check, date direction | build 29 | 9/12 | 17/17 | **26/29 (90%)** |
| Final, no reasoning (before final fixes) | held-out 20 | 5/13 | 7/7 | 12/20 (60%) |
| Final, reasoning low (before final fixes) | held-out 20 | 8/13 | 7/7 | 15/20 (75%) |
| **Final after final fixes** | held-out 20 | 9/13 | 7/7 | **16/20 (80%)** |

The biggest single
gain came from moving the rules into code. Refusing is now reliable; acting correctly is the
weaker side. Full tables are in
[`experiments/summary.md`](experiments/summary.md), and the story of every change is in
[`experiments/journal.md`](experiments/journal.md).

**Why the remaining tasks fail:** most likely the model and the budget, not missing rules.
Every remaining failure was read: the rules and math are already in code, and what's left is
SkyDesk saying too little (a missing total), being too careful (not picking bookings the
customer asked it to work out), or the fake customer answering differently from run to run.
SkyDesk, the fake customer and the judge all use the same small, low-cost model
(`gpt-6-luna`) to keep the cost down, and each setup was mostly run once for the same reason.
A stronger model (or more reasoning effort) and more runs per setup would likely close part of
the gap; the model is one setting (`AGENT_MODEL`).

### DeepEval, cost and latency

| Setup | Tasks | Tool | Args* | Answer | Done | Faithful | Steps | SkyDesk cost / chat | Judge cost / chat | Reply time (median / p90) |
|---|---|---|---|---|---|---|---|---|---|---|
| Rules only in the prompt | build 29 | 0.62 | 0.21 | 0.55 | 0.73 | 0.94 | 0.54 | $0.0016 | $0.0046 | 5.0 s / 10.7 s |
| Rules in code | build 29 | 0.82 | 0.12 | 0.73 | 0.72 | 0.96 | 0.57 | $0.0015 | $0.0045 | 5.3 s / 10.1 s |
| + confirmation switch, code does the math | build 29 | 0.81 | 0.24 | 0.77 | 0.74 | 0.98 | 0.68 | $0.0017 | $0.0047 | 7.3 s / 13.6 s |
| + reasoning (effort low) | build 29 | 0.82 | 0.14 | 0.77 | 0.75 | 0.96 | 0.74 | $0.0014 | $0.0042 | 3.9 s / 7.1 s |
| + card brand, airport check, date direction | build 29 | **0.93** | 0.17 | **0.89** | 0.71 | 0.97 | 0.74 | $0.0016 | $0.0043 | 4.7 s / 11.6 s |
| Final, no reasoning | held-out 20 | 0.70 | 0.00 | 0.57 | 0.68 | 0.92 | 0.62 | $0.0019 | $0.0050 | 7.5 s / 17.7 s |
| Final, reasoning low | held-out 20 | 0.75 | 0.08 | 0.73 | 0.64 | 0.95 | 0.73 | $0.0015 | $0.0043 | 3.6 s / 7.4 s |
| **Final after fixes** | held-out 20 | **0.80** | 0.07 | **0.78** | 0.68 | 0.97 | **0.76** | $0.0019 | $0.0048 | 3.7 s / 6.6 s |

DeepEval scores run from 0 to 1 (higher is better). They are an LLM judge's opinion, used to
find problems; the pass check above is the real score.

- **Tool**: were the right changes made, compared with the official answer's actions.
- **Args\***: was the right data in those calls. **Not accurate**: the judge only sees the
  customer's script and SkyDesk's tool calls, not the lookups before them (profile, booking,
  search results). So it can't know where a booking ID, flight number or payment ID came from,
  and it marks correct values as made up. It scores 0 even on conversations that passed the
  code check (e.g. build tasks 11, 14, 15 and 21 in the reasoning setup). Read it as noise.
- **Answer**: do the replies contain the expected facts.
- **Done**: was the task completed (generous: it tends to believe SkyDesk's explanations).
- **Faithful**: do the replies stick to the policy and the tool results.
- **Steps**: were there no wasted steps.

**Cost and latency come from LangFuse**, which traced every model call of every eval
conversation:
- **SkyDesk cost / chat**: the average cost of SkyDesk's own model calls per conversation. The
  fake customer's calls are left out; with them it is about $0.0004 more.
- **Reply time**: from the customer's message to SkyDesk's answer (model calls and tools),
  per reply.
- **Judge cost** is the DeepEval judge's own cost (reported by DeepEval, not LangFuse).
- LangFuse may not price reasoning tokens, so the reasoning rows' cost may be too low.
- The first four rows' DeepEval averages include task 39.

## Tech stack

Python 3.12, FastAPI, PostgreSQL 17 (Docker), SQLAlchemy with raw SQL, OpenAI (Chat Completions
or the Responses API when reasoning is on), LangFuse, DeepEval, pytest. No agent framework.

## Build and run

You need Python 3.12, Docker Desktop and an OpenAI API key (LangFuse keys are optional, for
tracing). The commands are for Git Bash on Windows; on macOS/Linux use `.venv/bin/activate`.

```bash
# 1. Python environment and packages
python -m venv .venv
source .venv/Scripts/activate          # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .                       # the skydesk package lives in src/

# 2. Settings: copy the template and fill in your own values (never commit .env)
cp .env.example .env
#    OPENAI_API_KEY, AGENT_MODEL, JUDGE_MODEL, POSTGRES_USER, POSTGRES_PASSWORD,
#    DATABASE_URL (use 127.0.0.1, not localhost), JWT_SECRET, DEMO_PASSWORD,
#    optional: LANGFUSE_* keys, AGENT_REASONING=low for real reasoning

# 3. Database: start Postgres, create the tables, load the airline data
docker compose up -d
docker compose exec -T db psql -U <POSTGRES_USER> -d airline < sql/schema.sql
python scripts/load_data.py            # safe to rerun
docker compose exec db createdb -U <POSTGRES_USER> -T airline airline_clean   # snapshot for tests and evals

# 4. Run the API (docs at http://localhost:8000/docs)
uvicorn skydesk.api:app --reload
```

Every customer from the benchmark data can log in with their email and `DEMO_PASSWORD`
(`POST /login`), or you can sign up (`POST /signup`). Then send messages to `POST /chat` with
the token. A web frontend is the next phase.

### Tests and evaluations

```bash
pytest                                  # unit tests (needs Postgres and airline_clean)
python evals/official.py                # runs every official answer through the tools
python evals/score.py                   # self-check of the pass check (free)
python evals/run.py 0 1 3 --show        # play some build tasks with the fake customer (costs a little)
python evals/run.py --reasoning low --no-judge   # all build tasks, reasoning on, no DeepEval
```

Results are written to `experiments/results.md` and `experiments/setups.md`, full transcripts to
`data/runs/`, and (with LangFuse keys) to LangFuse datasets and experiments.

## Project layout

```
src/skydesk/   rules.py (policy), bookings.py (tools + SQL), tools.py (schemas + confirmation guard),
               agent.py (agent loop + instructions), conversation.py, auth.py, api.py, db.py, config.py
evals/         fake customer, eval runner, pass check, DeepEval judge, reports
tests/         unit tests (pytest)
sql/           database schema
scripts/       data loader
benchmark/     tau2-bench airline data, policy and tasks (MIT, see benchmark/LICENSE)
experiments/   results tables, summary and journal
docs/          design doc and roadmap
```

## Credits

The airline data, policy and tasks come from tau2-bench by Sierra Research (MIT license,
`benchmark/LICENSE`).
