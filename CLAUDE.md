# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project state

SkyDesk is an airline support chatbot ("Luna") for a fake airline, built on the tau2-bench airline domain. `docs/design.md` is the full design doc and phased roadmap. **Phases 0–2 are done (setup, data, tools); next is Phase 3 (the agent).** `rules.py`, 5 read-only and 6 write tools in `bookings.py`, `db.py` (engines + `fresh_database`), 47 tests passing, and `evals/official.py` runs all 49 official changes cleanly with amounts matching the answer keys 25/25. `airline_clean` exists as the test snapshot. In place: venv, `pyproject.toml`, packages (`requirements.txt`), `.env` + `src/skydesk/config.py`, Postgres via `docker-compose.yml`, the 9 tables from `sql/schema.sql` filled by `scripts/load_data.py` (counts match the doc), OpenAI tool calling verified with `scripts/test_luna.py`, and the tau2-bench files in `benchmark/`. No agent, API or frontend code yet. The folder layout from section 9 exists (empty folders hold a `.gitkeep`, which can be deleted once a real file is added). `frontend/` and `benchmark/` are created later by their own steps (Vite in Phase 5, data copy in Phase 0 Step 12).

Before building anything, find the current phase in `docs/design.md` section 8 and follow its steps in order. Each step has a **Check** that must pass before moving on. The doc contains the exact code for `rules.py`, the tool schemas, the confirmation guard, the agent loop, auth, the data loader and the eval harness: use it as written rather than redesigning it.

## Stack

Python 3.12, FastAPI, PostgreSQL 17 in Docker, SQLAlchemy engine with raw `text()` queries, dataclasses/dicts (**no Pydantic models**), `pyjwt` + `argon2-cffi` auth, OpenAI Chat Completions with native tool calling (`gpt-6-luna`; the fake customer and DeepEval judge use `JUDGE_MODEL`, also `gpt-6-luna` by the user's choice, to keep costs low), LangFuse tracing, DeepEval, React (Vite) frontend. No RAG, no agent frameworks, no multi-agent.

## Commands (once Phase 0 is set up)

```bash
source .venv/Scripts/activate                 # every new terminal (Git Bash; PowerShell: .venv\Scripts\Activate.ps1)
                                              # shell state doesn't persist between Claude's tool calls: call .venv/Scripts/python.exe directly
pip install -e .                              # src/ layout, package is `skydesk`
docker compose up -d                          # start Postgres
docker compose exec -T db psql -U skydesk -d airline < sql/schema.sql
python scripts/load_data.py                   # TRUNCATE + reload benchmark/db.json; safe to rerun
python evals/official.py                      # run every official answer through the tools on fresh airline_test copies
docker compose exec db createdb -U skydesk -T airline airline_clean   # snapshot for tests (dropdb first)
uvicorn skydesk.api:app --reload              # API, docs at http://localhost:8000/docs
pytest                                        # unit tests
pytest tests/test_rules.py::test_name         # single test
```

`docker compose down -v` deletes all data: only use it to start over after a schema change, then reload and re-snapshot `airline_clean`.

## Architecture: the invariants that span files

- **Luna talks and chooses; code checks rules and does all math.** Policy checks live in `src/skydesk/rules.py` (pure functions, no DB, no LLM) and in the tool functions in `bookings.py`. Prices, refunds, bag fees and payment splits are always computed in code. A disallowed action raises `ValueError("<plain reason>")`; `run_tool` turns that into `{"error": ...}` that Luna explains to the customer.
- **Fixed clock:** inside the app it is always `2024-05-15 15:00` (`rules.NOW`). Never use the real current time for business logic.
- **Customer identity comes only from the JWT.** `make_tools(engine, user_id, confirmations)` binds `user_id` into the tool handlers; Luna never sees or picks it. Another customer's booking/payment method must look like "not found". Conversations are keyed by `(user_id, conversation_id)`.
- **Confirmation guard** (`Confirmations` in 6.2): the six write tools (`book_flights`, `change_flights`, `add_bags`, `change_passengers`, `cancel_reservation`, `send_certificate`) return a preview first and only execute on an identical call in the turn right after the customer's next message. The key is the action plus `json.dumps(arguments, sort_keys=True)`. Keep this wrapper out of the plain `bookings.py` functions so tests and `evals/official.py` can call them directly.
- **Every write is one DB transaction** (`transaction(engine, save)` in `bookings.py`). Payments are append-only: refunds are new negative rows. `reservation_flights.price` stores what was paid; unchanged flights in the same cabin keep their old price when a booking changes. Cancel refunds don't change balances (policy: refunds arrive in 5 to 7 business days; the answer keys depend on it), but price-difference refunds from `change_flights` go back to the gift card at once, like tau2-bench; a certificate used for booking is deleted (leftover is lost); seats are taken on booking/change and given back on cancel/change.
- **Previews via `save=False`:** each write tool also takes `save` (not in the tool schemas, so Luna never sets it). `save=False` runs every check and calculation, then rolls back: that's the preview the confirmation guard shows. `add_certificate(connection, user_id, amount)` is the low-level helper `evals/official.py` needs, because the official `send_certificate` answers give `user_id` + `amount`, not our `reservation_id` + `problem`.
- **Luna's model call** always uses `reasoning_effort="none"` (tool calling needs it) and `response_format=ANSWER_FORMAT`, whose `analysis` field comes before `answer` as a cheap stand-in for reasoning. The loop caps at `MAX_TOOL_ROUNDS = 10`, with tools off on the last round.
- **Three databases:** `airline` (the app), `airline_clean` (only ever copied, never connected to), `airline_test` (recreated from `airline_clean` per eval test via `CREATE DATABASE ... TEMPLATE`; run tests one at a time).
- **Tool signature:** every tool in `bookings.py` is `tool(engine, user_id, ...)`. The engine comes first so tests and evals can point it at `airline_test`; `make_tools` binds both, so Luna passes only the rest. Lookups go through `find_reservation`, which filters by `user_id`. Tools return JSON-friendly values via `plain()` (Decimal → number, dates → ISO text).
- **pytest uses `airline_test`:** the `engine` fixture in `tests/conftest.py` recreates it from `airline_clean` for every test (`DROP ... WITH (FORCE)`, ~1s), so Postgres must be running and `airline_clean` must exist. Don't run pytest while an eval is using `airline_test`.
- **`DATABASE_URL` uses `127.0.0.1`, not `localhost`:** on Windows `localhost` tries IPv6 first and every new connection waits ~2s.
- **Settings come from `.env`** (gitignored; `.env.example` is the committed template with empty secrets). Every entry point (app, scripts, evals) does `import skydesk.config` first, which runs `load_dotenv()`; then read values with `os.environ`.
- Benchmark files live in `benchmark/` (committed, MIT, keep `LICENSE`); `data/` is gitignored.

## Evaluation rules

- The pass/fail score is decided by code: DB snapshot equals the one produced by the official actions, and required facts appear in the agent's replies. DeepEval metrics are diagnostics only.
- Always report "should act" and "should refuse" separately; a refuse-everything agent passes most refuse cases.
- Tune only on the 30 tasks in `split_tasks.json`'s build split (the file calls it `"train"`; the held-out 20 are `"test"`, and `"base"` is all 50). **Never look at or run the held-out 20 until the final run.** Rerun all 30 after any prompt or tool change, 3 runs per setup, and treat gaps under 3 tests as ties. No test-specific fixes.
- If an official answer fails to run through the tools in `evals/official.py`, the tool is wrong, not the answer.

## Keeping this file current

After creating or adding files or folders, update this file in the same step: fix the "Project state" section as phases are completed, update commands that changed or were added, and add any new cross-file invariant to "Architecture". Mention new files only when they change how the project works. Don't list every file, since the tree is easy to see.

## Working rules from the design doc

`benchmark/policy.md` and the official answers win over `docs/design.md`: the design doc was drafted in chat and can be wrong. When they conflict, follow the policy, fix the doc, and tell the user. Build one thing at a time and test it before wiring it in. If code can check something, don't ask an LLM to. New ideas wait until v1 is live. The user must be able to explain the rules, agent loop, confirmations and login themselves, so explain those parts when writing them.
