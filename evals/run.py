"""Play and score test tasks: the fake customer chats with SkyDesk on a fresh airline_test.

    python evals/run.py 0 3 7 --show      some build tasks, printing each conversation
    python evals/run.py --runs 3          all 30 build tasks, 3 times each
    python evals/run.py --rules prompt    Experiment 1 baseline: policy checks off in the tools

Only the 30 build tasks ("train" in split_tasks.json) are allowed. The held-out 20 are
locked until the final run (--final), so nobody tunes on them by accident.

Each task: the expected snapshot comes from the official answer (always with the rules on),
then a fresh database, the chat, and the actual snapshot. The pass check is in score.py.
Every chat is traced in LangFuse (tag "eval"); the cost is read back from there.
Results are saved in data/runs/<run_id>.json (gitignored).
"""
import skydesk.config  # noqa: F401  (loads .env first)

import argparse
import json
import os
import time
import traceback
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from langfuse import get_client, observe, propagate_attributes
from langfuse.openai import OpenAI
from sqlalchemy import text

from customer import customer_caller, run_conversation
from official import BENCHMARK, customer_of, load_tasks, official_changes
from score import expected_snapshot, passed, payment_ids, said_everything, snapshot
from skydesk.agent import INSTRUCTIONS, run_agent
from skydesk.conversation import Conversation
from skydesk.db import fresh_database, get_admin_engine, get_engine

RESULTS = Path(__file__).resolve().parent.parent / "data" / "runs"


def allowed_ids(final: bool) -> list[str]:
    split = json.loads((BENCHMARK / "split_tasks.json").read_text(encoding="utf-8"))
    return split["test"] if final else split["train"]


@contextmanager
def policy_checks(on: bool):
    """Turn the tools' policy checks on or off for a block (see bookings.policy_checks_on)."""
    before = os.environ.get("SKYDESK_POLICY_CHECKS")
    os.environ["SKYDESK_POLICY_CHECKS"] = "on" if on else "off"
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("SKYDESK_POLICY_CHECKS")
        else:
            os.environ["SKYDESK_POLICY_CHECKS"] = before


@observe(name="eval-task")
def play(task: dict, engine, user_id: str, client, session_id: str) -> list[dict]:
    with propagate_attributes(session_id=session_id, user_id=user_id, tags=["eval"]):
        conversation = Conversation(engine, user_id)

        def agent_reply(message: str) -> str:
            conversation.start_turn(message)
            answer, conversation.messages = run_agent(
                client, conversation.handlers, INSTRUCTIONS, conversation.messages)
            return answer["answer"]

        return run_conversation(task, customer_caller(client), agent_reply)


def run_one(task: dict, admin, engine, user_id: str, client, rules: str, session_id: str) -> dict:
    with policy_checks(on=True):  # the answer key always follows the rules
        expected = expected_snapshot(admin, engine, task, user_id)
    fresh_database(admin, engine)
    known_ids = payment_ids(engine, user_id)
    result = {"task_id": task["id"], "session_id": session_id,
              "should_act": bool(official_changes(task)), "error": None, "transcript": []}
    try:
        with policy_checks(on=rules == "code"):
            result["transcript"] = play(task, engine, user_id, client, session_id)
    except Exception:  # a crash fails this task, but the rest of the run goes on
        result["error"] = traceback.format_exc(limit=3)
    actual = snapshot(engine, user_id, known_ids)
    result["db_ok"] = actual == expected
    result["said_ok"] = said_everything(task, result["transcript"])
    result["passed"] = result["error"] is None and passed(task, result["transcript"], actual, expected)
    return result


def costs(session_ids: list[str], wait: int = 60) -> dict[str, float]:
    """Total model cost per session, read back from LangFuse (it knows the model's prices)."""
    get_client().flush()
    api, found, deadline = get_client().api, {}, time.time() + wait
    pending = set(session_ids)
    while pending and time.time() < deadline:
        time.sleep(3)
        for session_id in list(pending):
            rows = api.observations.get_many(session_id=session_id, type="GENERATION",
                                             fields="core,usage", limit=100).data
            if rows:
                found[session_id] = sum((row.dict().get("totalCost") or 0) for row in rows)
                pending.discard(session_id)
    return found


def summary(results: list[dict], runs: int) -> str:
    def rate(items: list[dict]) -> str:
        return f"{sum(r['passed'] for r in items)}/{len(items)}"

    act = [r for r in results if r["should_act"]]
    refuse = [r for r in results if not r["should_act"]]
    lines = [f"should act:    {rate(act)}", f"should refuse: {rate(refuse)}",
             f"all:           {rate(results)}"]
    if runs > 1:
        by_task = {}
        for r in results:
            by_task.setdefault(r["task_id"], []).append(r["passed"])
        always = sum(all(p) for p in by_task.values())
        lines.append(f"passed all {runs} runs (pass^{runs}): {always}/{len(by_task)} tasks")
        lines.append(f"average per run: {sum(r['passed'] for r in results) / runs:.1f}"
                     f"/{len(by_task)}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("task_ids", nargs="*", help="default: all allowed tasks")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--rules", choices=["code", "prompt"], default="code",
                        help="prompt = Experiment 1 baseline, policy checks off in the tools")
    parser.add_argument("--show", action="store_true", help="print each conversation")
    parser.add_argument("--final", action="store_true", help="the held-out 20, final run only")
    args = parser.parse_args()

    allowed = allowed_ids(args.final)
    task_ids = args.task_ids or allowed
    locked = [task_id for task_id in task_ids if task_id not in allowed]
    if locked:
        raise SystemExit(f"Not allowed in this run: {locked}. "
                         f"{'Only held-out IDs with --final.' if args.final else 'Those are held out until the final run.'}")

    tasks = {task["id"]: task for task in load_tasks()}
    admin, engine, client = get_admin_engine(), get_engine("airline_test"), OpenAI()
    fresh_database(admin, engine)
    with engine.connect() as connection:
        user_ids = list(connection.execute(text("SELECT user_id FROM users")).scalars())

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{args.rules}"
    results = []
    for run in range(1, args.runs + 1):
        for task_id in task_ids:
            task = tasks[task_id]
            session_id = f"eval:{run_id}:run{run}:task{task_id}"
            result = run_one(task, admin, engine, customer_of(task, user_ids), client,
                             args.rules, session_id)
            result["run"] = run
            results.append(result)
            mark = "PASS" if result["passed"] else "FAIL"
            why = "" if result["passed"] else (
                " (crashed)" if result["error"] else
                f" (database {'ok' if result['db_ok'] else 'WRONG'}, "
                f"facts {'ok' if result['said_ok'] else 'MISSING'})")
            print(f"run {run} task {task_id:>2} {'act   ' if result['should_act'] else 'refuse'} "
                  f"{mark}{why}", flush=True)
            if args.show:
                for turn in result["transcript"]:
                    print(f"    {turn['speaker'].upper()}: {turn['text']}")
            if result["error"]:
                print(result["error"])

    session_costs = costs([r["session_id"] for r in results])
    for r in results:
        r["cost"] = session_costs.get(r["session_id"])
    total = sum(c for c in session_costs.values())
    missing = len(results) - len(session_costs)

    print(f"\n===== {run_id}: {len(task_ids)} tasks x {args.runs} run(s), rules in {args.rules} =====")
    print(summary(results, args.runs))
    print(f"cost: ${total:.4f} total, ${total / max(len(session_costs), 1):.4f} per conversation"
          + (f" ({missing} not found in LangFuse yet)" if missing else ""))

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{run_id}.json"
    out.write_text(json.dumps({"run_id": run_id, "rules": args.rules, "runs": args.runs,
                               "agent_model": os.environ["AGENT_MODEL"],
                               "judge_model": os.environ["JUDGE_MODEL"],
                               "results": results}, indent=1), encoding="utf-8")
    print(f"saved: {out}")
    engine.dispose()
    admin.dispose()


if __name__ == "__main__":
    main()
