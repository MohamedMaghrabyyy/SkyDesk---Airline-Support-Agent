"""Play and score test tasks: the fake customer chats with SkyDesk on a fresh airline_test.

    python evals/run.py 0 3 7 --show      some build tasks, printing each conversation
    python evals/run.py --runs 3          all 30 build tasks, 3 times each
    python evals/run.py --rules prompt    Experiment 1 baseline: policy checks off in the tools

Only the 30 build tasks ("train" in split_tasks.json) are allowed. The held-out 20 are
locked until the final run (--final), so nobody tunes on them by accident.

Each task: the expected snapshot comes from the official answer (always with the rules on),
then a fresh database, the chat, and the actual snapshot. The pass check is in score.py.

Where the results go:
- LangFuse: the tasks are a dataset (skydesk-build-30); each repetition is one experiment
  run with scores passed / database_ok / facts_ok on every conversation. Compare runs
  under Datasets -> skydesk-build-30 -> Runs. Cost is read back from LangFuse too.
- DeepEval (judge.py) scores every conversation after each repetition; its scores go to
  LangFuse as deepeval_<metric>, and their averages into results.md. --no-judge skips it.
- experiments/results.md: one row per repetition (committed to git).
- experiments/setups.md: one row per setup: averages over the runs, pass^k, total cost.
- data/runs/<stamp>-<rules>.json: everything, including transcripts (gitignored). It is
  written after every task, so a crash loses at most the task that was playing. Finish a
  stopped run with:

    python evals/run.py --resume data/runs/<stamp>-<rules>.json

  The setup (tasks, runs, rules, note) comes from the file. Finished runs and saved tasks
  are skipped; the rest are played and added to the same LangFuse experiments.

If OpenAI can't be reached (internet down), a task waits and is played again from a fresh
database, waiting longer each time (OFFLINE_WAITS). If it still can't connect, the run
stops cleanly: that task is not saved, and --resume plays it once the internet is back.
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
from openai import APIConnectionError, APIError
from sqlalchemy import text

from customer import STYLES, customer_caller, run_conversation, script_of
from judge import METRICS, averages, judge_results
from report import add_setup_row
from official import BENCHMARK, customer_of, load_tasks, official_changes
from score import expected_snapshot, passed, payment_ids, said_everything, snapshot
from skydesk.agent import INSTRUCTIONS, run_agent
from skydesk.conversation import Conversation
from skydesk.db import fresh_database, get_admin_engine, get_engine

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "data" / "runs"
RESULTS_TABLE = ROOT / "experiments" / "results.md"
DATASETS = {False: "skydesk-build-30", True: "skydesk-held-out-20"}
OFFLINE_WAITS = (30, 60, 120, 240)  # seconds to wait before each replay when OpenAI can't be reached


class Offline(Exception):
    """OpenAI couldn't be reached even after every wait in OFFLINE_WAITS: stop the run."""


# Never played or counted (the user's choice, 2026-12-11): task 39's answer key breaks
# policy.md (it cancels an insured economy booking for a reason insurance doesn't cover), so a
# correct agent can't pass it. The build set is 29 tasks from then on: 12 act, 17 refuse.
EXCLUDED = {
    "39": "its answer key breaks the policy",
    "7": "valid policy loophole the fake customer only asks for on the words 'basic economy'",
    "21": "answer key pays with the smallest gift card that can pay, not the smallest one",
}


def allowed_ids(final: bool) -> list[str]:
    split = json.loads((BENCHMARK / "split_tasks.json").read_text(encoding="utf-8"))
    return [task_id for task_id in (split["test"] if final else split["train"])
            if task_id not in EXCLUDED]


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
def play(task: dict, engine, user_id: str, client, session_id: str) -> tuple[list[dict], list[dict]]:
    with propagate_attributes(session_id=session_id, user_id=user_id, tags=["eval"]):
        conversation = Conversation(engine, user_id)

        def agent_reply(message: str) -> str:
            conversation.start_turn(message)
            answer, conversation.messages = run_agent(
                client, conversation.handlers, INSTRUCTIONS, conversation.messages)
            return answer["answer"]

        transcript = run_conversation(task, customer_caller(client), agent_reply)
        return transcript, conversation.messages  # messages: every tool call and result too


def run_one(task: dict, admin, engine, user_id: str, client, rules: str, session_id: str) -> dict:
    """Play one task and score it.

    If OpenAI fails a call (an API error, such as its safety filter flagging an ordinary
    message), the task is played once more from a fresh database. If it still fails, or if
    our own code raises, the result is "crashed": left out of the pass rates and counted on
    its own. Our own bugs are never retried, so they stay visible.

    A connection error (no internet, timeout) is not the task's fault: it doesn't use up
    that one retry. The task waits and is played again, up to len(OFFLINE_WAITS) times;
    if OpenAI is still unreachable it raises Offline, and the run stops.
    """
    with policy_checks(on=True):  # the answer key always follows the rules
        expected = expected_snapshot(admin, engine, task, user_id)
    result = {"task_id": task["id"], "session_id": session_id,
              "should_act": bool(official_changes(task)), "error": None, "retried": False,
              "transcript": [], "messages": []}
    waits, retried = list(OFFLINE_WAITS), False
    while True:
        fresh_database(admin, engine)
        known_ids = payment_ids(engine, user_id)
        result["error"], result["transcript"], result["messages"] = None, [], []
        try:
            with policy_checks(on=rules == "code"):
                result["transcript"], result["messages"] = play(task, engine, user_id, client,
                                                                result["session_id"])
            break
        except APIConnectionError as error:  # can't reach OpenAI: wait, then replay the task
            if not waits:
                raise Offline(f"task {task['id']}: OpenAI still unreachable after waiting "
                              f"{sum(OFFLINE_WAITS)}s ({type(error).__name__})") from error
            wait = waits.pop(0)
            tries = len(OFFLINE_WAITS) - len(waits)
            print(f"    task {task['id']}: can't reach OpenAI ({type(error).__name__}); waiting "
                  f"{wait}s, then playing it again ({tries}/{len(OFFLINE_WAITS)})", flush=True)
            time.sleep(wait)
            result["session_id"] = f"{session_id}:reconnect{tries}"
        except APIError as error:  # OpenAI's side: try the whole task once more
            result["error"] = traceback.format_exc(limit=3)
            if retried:
                break
            print(f"    task {task['id']}: OpenAI error ({error}); playing it again", flush=True)
            retried = result["retried"] = True
            result["session_id"] = session_id + ":retry"
        except Exception:  # our own bug: no retry, record it and go on with the run
            result["error"] = traceback.format_exc(limit=3)
            break
    result["crashed"] = result["error"] is not None
    actual = snapshot(engine, user_id, known_ids)
    result["db_ok"] = actual == expected
    result["said_ok"] = said_everything(task, result["transcript"])
    result["passed"] = not result["crashed"] and passed(task, result["transcript"], actual, expected)
    return result


def shown(path: Path) -> str:
    """The path as the user would type it from the project folder."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:  # outside the project
        return str(path)


def completed(results: list[dict]) -> list[dict]:
    """Conversations that didn't crash: the pass rates are worked out over these."""
    return [r for r in results if not r.get("error")]


def costs(session_ids: list[str], wait: int = 120) -> dict[str, float]:
    """Total model cost per session, read back from LangFuse (it knows the model's prices).

    LangFuse takes a few seconds to receive every model call, so a session only counts as
    done when its number of calls is the same on two checks in a row.

    LangFuse being slow or unreachable never stops the run: a failed lookup is tried again
    on the next check, and a session still missing at the deadline has an unknown cost
    (left out of the result, shown as "unknown" in the tables).
    """
    try:
        get_client().flush()
    except Exception as error:
        print(f"    LangFuse flush failed ({error}); looking up costs anyway", flush=True)
    api, deadline = get_client().api, time.time() + wait
    seen, found = {}, {}  # session -> number of calls last check; session -> final cost
    pending = set(session_ids)
    failures = 0
    while pending and time.time() < deadline:
        time.sleep(5)
        for session_id in list(pending):
            try:
                rows = api.observations.get_many(session_id=session_id, type="GENERATION",
                                                 fields="core,usage", limit=100).data
            except Exception as error:  # timeout, connection error, server error...
                failures += 1
                if failures == 1:
                    print(f"    LangFuse cost lookup failed ({type(error).__name__}); "
                          f"retrying for up to {wait}s", flush=True)
                continue
            if rows and seen.get(session_id) == len(rows):
                found[session_id] = sum((row.dict().get("totalCost") or 0) for row in rows)
                pending.discard(session_id)
            seen[session_id] = len(rows)
    if pending:
        print(f"    cost unknown for {len(pending)} of {len(session_ids)} conversations "
              f"(LangFuse didn't answer in {wait}s)", flush=True)
    return found


def cost_text(results: list[dict]) -> str:
    """Total cost for the tables; conversations whose cost LangFuse didn't give are counted
    as unknown, never as $0."""
    unknown = sum(1 for r in results if r.get("cost") is None)
    total = sum(r.get("cost") or 0 for r in results)
    return f"${total:.4f}" + (f" (+{unknown} unknown)" if unknown else "")


def summary(results: list[dict], runs: int) -> str:
    def rate(items: list[dict]) -> str:
        return f"{sum(r['passed'] for r in items)}/{len(items)}"

    done = completed(results)
    act = [r for r in done if r["should_act"]]
    refuse = [r for r in done if not r["should_act"]]
    lines = [f"should act:    {rate(act)}", f"should refuse: {rate(refuse)}",
             f"all:           {rate(done)}",
             f"crashed:       {len(results) - len(done)} (not in the rates above)"]
    if runs > 1:
        by_task = {}
        for r in results:
            by_task.setdefault(r["task_id"], []).append(r["passed"])
        always = sum(all(p) for p in by_task.values())
        lines.append(f"passed all {runs} runs (pass^{runs}): {always}/{len(by_task)} tasks")
        lines.append(f"average per run: {sum(r['passed'] for r in results) / runs:.1f}"
                     f"/{len(by_task)}")
    return "\n".join(lines)


def sync_dataset(name: str, tasks: list[dict]) -> dict:
    """Upload the tasks as a LangFuse dataset. Fixed item IDs, so rerunning updates, not duplicates."""
    langfuse = get_client()
    try:
        langfuse.get_dataset(name)
    except Exception:
        langfuse.create_dataset(name=name, description="SkyDesk eval tasks from tau2-bench airline")
    for task in tasks:
        langfuse.create_dataset_item(
            dataset_name=name, id=f"{name}-task-{task['id']}",
            input={"task_id": task["id"], "script": script_of(task)},
            expected_output={"should_act": bool(official_changes(task)),
                             "official_changes": official_changes(task),
                             "communicate_info": task["evaluation_criteria"]["communicate_info"]},
            metadata={"purpose": task["description"]["purpose"]},
        )
    items = {item.input["task_id"]: item for item in langfuse.get_dataset(name).items}
    return items


def score_passed(*, output, **kwargs):
    return {"name": "passed", "value": float(output["passed"])}


def score_database(*, output, **kwargs):
    return {"name": "database_ok", "value": float(output["db_ok"])}


def score_facts(*, output, **kwargs):
    return {"name": "facts_ok", "value": float(output["said_ok"])}


def run_scores(everything: list[dict]) -> list[dict]:
    """Pass rates for one whole run (on --resume: the saved tasks and the new ones together)."""
    outputs = completed(everything)
    act = [o for o in outputs if o["should_act"]]
    refuse = [o for o in outputs if not o["should_act"]]
    # Rates (0 to 1), not bare counts: a count of 0 with no total looks like "nothing passed".
    scores = []
    for label, group in (("should_act", act), ("should_refuse", refuse), ("all", outputs)):
        if group:
            passed = sum(o["passed"] for o in group)
            scores.append({"name": f"{label}_pass_rate", "value": passed / len(group),
                           "comment": f"{passed} of {len(group)} passed"})
    scores.append({"name": "crashed", "value": float(len(everything) - len(outputs)),
                   "comment": "conversations broken by an API error; left out of the rates"})
    return scores


def save(path: Path, state: dict) -> None:
    """Write the run file whole: to a temporary file first, then swap it in, so a crash
    halfway through writing never leaves a broken file."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=1, default=str), encoding="utf-8")
    temporary.replace(path)


def add_results_row(run_name: str, setup: str, results: list[dict], url,
                    judged: dict | None) -> None:
    done = completed(results)
    act = [r for r in done if r["should_act"]]
    refuse = [r for r in done if not r["should_act"]]
    if not RESULTS_TABLE.exists():
        RESULTS_TABLE.parent.mkdir(parents=True, exist_ok=True)
        RESULTS_TABLE.write_text(
            "# Eval results\n\n"
            "One row per run of `evals/run.py` (added automatically). Scored by code: the database "
            "must match the official answer and required facts must be said. Each row is one "
            "repetition; average the repetitions of a setup, and treat gaps under 3 tests as ties.\n\n"
            "The DeepEval columns are the judge model's average opinion (0 to 1), for finding "
            "problems, not the score: tool = tool correctness, args = argument correctness, "
            "answer = answer correctness, done = task completion, faithful = faithfulness, "
            "steps = step efficiency. Cost = SkyDesk + fake customer; judge cost is separate. "
            "Crashed = conversations broken by an API error even after one retry; they are left "
            "out of the pass rates.\n\n"
            "| Run | Setup | Agent / customer model | Should act | Should refuse | All | Crashed "
            "| Cost | tool | args | answer | done | faithful | steps | Judge cost | LangFuse |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n", encoding="utf-8")
    def rate(items):
        return f"{sum(r['passed'] for r in items)}/{len(items)}"
    link = f"[experiment]({url})" if url else "-"
    if judged:
        means = averages(results)
        deepeval = " | ".join("-" if means[m] is None else f"{means[m]:.2f}" for m in METRICS)
        deepeval += f" | ${judged['cost']:.4f}"
    else:
        deepeval = " | ".join("-" for _ in METRICS) + " | -"
    row = (f"| {run_name} | {setup} | {os.environ['AGENT_MODEL']} / {os.environ['JUDGE_MODEL']} "
           f"| {rate(act)} | {rate(refuse)} | {rate(done)} | {len(results) - len(done)} "
           f"| {cost_text(results)} | {deepeval} "
           f"| {link} |\n")
    with RESULTS_TABLE.open("a", encoding="utf-8") as table:
        table.write(row)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("task_ids", nargs="*", help="default: all allowed tasks")
    parser.add_argument("--runs", type=int, help="default: 1")
    parser.add_argument("--rules", choices=["code", "prompt"],
                        help="default: code. prompt = Experiment 1 baseline, policy checks off in the tools")
    parser.add_argument("--reasoning", choices=["none", "low", "medium", "high"],
                        help="default: none (Chat Completions). Else the Responses API with "
                             "real reasoning at that effort (AGENT_REASONING)")
    parser.add_argument("--style", choices=sorted(STYLES),
                        help="how the fake customer writes (Phase 6 Step 2); default plain")
    parser.add_argument("--note", help="what's different in this setup, for results.md")
    parser.add_argument("--show", action="store_true", help="print each conversation")
    parser.add_argument("--no-judge", action="store_true", help="skip DeepEval")
    parser.add_argument("--final", action="store_true", help="the held-out 20, final run only")
    parser.add_argument("--resume", metavar="FILE", help="finish a stopped run from its data/runs file")
    args = parser.parse_args()

    if args.resume:
        given = [name for name, value in (("task IDs", args.task_ids), ("--runs", args.runs),
                                          ("--rules", args.rules), ("--note", args.note),
                                          ("--reasoning", args.reasoning),
                                          ("--style", args.style),
                                          ("--final", args.final)) if value]
        if given:
            raise SystemExit(f"--resume takes the setup from the saved file; leave out {', '.join(given)}.")
        out = Path(args.resume)
        state = json.loads(out.read_text(encoding="utf-8"))
        if "task_ids" not in state:
            raise SystemExit(f"{out} was saved before --resume existed; it can't be resumed.")
        if state["complete"]:
            raise SystemExit(f"{out} is already finished.")
        for key in ("AGENT_MODEL", "JUDGE_MODEL"):
            if state[key.lower()] != os.environ[key]:
                raise SystemExit(f"{key} is {os.environ[key]} now but the run used "
                                 f"{state[key.lower()]}; change .env back to resume it.")
        args.task_ids, args.runs, args.rules = state["task_ids"], state["runs"], state["rules"]
        args.task_ids = [task_id for task_id in args.task_ids if task_id not in EXCLUDED]
        args.note, args.final = state["note"], state["final"]
        args.reasoning = state.get("reasoning", "none")  # runs saved before the switch had none
        args.style = state.get("style", "plain")
    else:
        args.runs, args.rules, args.note = args.runs or 1, args.rules or "code", args.note or ""
        args.reasoning = args.reasoning or "none"
        args.style = args.style or "plain"
    os.environ["AGENT_REASONING"] = args.reasoning  # read by agent.run_agent at call time
    os.environ["CUSTOMER_STYLE"] = args.style  # read by customer.run_conversation

    allowed = allowed_ids(args.final)
    task_ids = args.task_ids or allowed
    left_out = [f"{task_id} ({EXCLUDED[task_id]})" for task_id in task_ids if task_id in EXCLUDED]
    if left_out:
        raise SystemExit(f"Left out of every run: {', '.join(left_out)}.")
    locked = [task_id for task_id in task_ids if task_id not in allowed]
    if locked:
        raise SystemExit(f"Not allowed in this run: {locked}. "
                         f"{'Only held-out IDs with --final.' if args.final else 'Those are held out until the final run.'}")

    tasks = {task["id"]: task for task in load_tasks()}
    items = sync_dataset(DATASETS[args.final], [tasks[task_id] for task_id in allowed])
    admin, engine, client = get_admin_engine(), get_engine("airline_test"), OpenAI()
    fresh_database(admin, engine)
    with engine.connect() as connection:
        user_ids = list(connection.execute(text("SELECT user_id FROM users")).scalars())

    setup = (f"rules in {args.rules}"
             + (f", reasoning {args.reasoning}" if args.reasoning != "none" else "")
             + (f", customer {args.style}" if args.style != "plain" else "")
             + (f", {args.note}" if args.note else ""))
    if args.resume:
        stamp = state["stamp"]
        # A task that was playing when the run stopped already has a LangFuse session with
        # some calls in it; new sessions get this suffix so their cost isn't mixed with it.
        suffix = ":resumed-" + datetime.now().strftime("%Y%m%d-%H%M")
    else:
        stamp, suffix = datetime.now().strftime("%Y%m%d-%H%M"), ""
        RESULTS.mkdir(parents=True, exist_ok=True)
        out = RESULTS / f"{stamp}-{args.rules}.json"
        if out.exists():
            raise SystemExit(f"{out} already exists; wait a minute or resume it with --resume.")
        state = {"stamp": stamp, "setup": setup, "rules": args.rules, "note": args.note,
                 "final": args.final, "runs": args.runs, "task_ids": task_ids,
                 "reasoning": args.reasoning, "style": args.style,
                 "agent_model": os.environ["AGENT_MODEL"], "judge_model": os.environ["JUDGE_MODEL"],
                 "finished_runs": [], "experiment_urls": {}, "complete": False, "results": []}
        save(out, state)
    print(f"saving to {out} after every task", flush=True)

    for run in range(1, args.runs + 1):
        run_name = f"{args.rules}-rules{'-' + args.note.replace(' ', '-') if args.note else ''} " \
                   f"run {run}/{args.runs} ({stamp})"
        results = [r for r in state["results"] if r["run"] == run]  # saved before a resume
        if run in state["finished_runs"]:
            print(f"run {run}: finished before, skipped", flush=True)
            continue
        saved_ids = {r["task_id"] for r in results}
        todo = [task_id for task_id in task_ids if task_id not in saved_ids]
        if saved_ids:
            print(f"run {run}: {len(saved_ids)} tasks saved before, playing the other {len(todo)}",
                  flush=True)

        offline = []  # the Offline error, once OpenAI is unreachable for good

        def task_fn(*, item, **kwargs):
            task = tasks[item.input["task_id"]]
            if offline:  # LangFuse goes on to the next task after an error; skip them all
                raise Offline("run stopped: OpenAI was unreachable")
            session_id = f"eval:{stamp}:{args.rules}:run{run}:task{task['id']}{suffix}"
            try:
                result = run_one(task, admin, engine, customer_of(task, user_ids), client,
                                 args.rules, session_id)
            except Offline as error:  # not saved: --resume plays this task again
                offline.append(error)
                raise
            result["run"] = run
            result["trace_id"] = get_client().get_current_trace_id()  # for DeepEval's scores
            results.append(result)
            state["results"].append(result)  # the same dict: later changes reach both lists
            save(out, state)
            mark = "PASS" if result["passed"] else "FAIL"
            why = "" if result["passed"] else (
                " (crashed)" if result["error"] else
                f" (database {'ok' if result['db_ok'] else 'WRONG'}, "
                f"facts {'ok' if result['said_ok'] else 'MISSING'})")
            print(f"run {run} task {task['id']:>2} {'act   ' if result['should_act'] else 'refuse'} "
                  f"{mark}{why}", flush=True)
            if args.show:
                for turn in result["transcript"]:
                    print(f"    {turn['speaker'].upper()}: {turn['text']}")
            if result["error"]:
                print(result["error"])
            return result

        def score_run(**kwargs):
            # LangFuse passes only this call's tasks; after a resume the run has more.
            # A stopped run gets no run scores yet: --resume adds them when it's whole.
            return [] if offline else run_scores(results)

        if todo:  # the same run_name puts a resumed run's tasks in the same LangFuse experiment
            experiment = get_client().run_experiment(
                name=DATASETS[args.final], run_name=run_name, description=setup,
                data=[items[task_id] for task_id in todo], task=task_fn,
                evaluators=[score_passed, score_database, score_facts], run_evaluators=[score_run],
                max_concurrency=1,  # one airline_test database: one conversation at a time
                metadata={"rules": args.rules, "note": args.note, "style": args.style,
                          "agent_model": os.environ["AGENT_MODEL"],
                          "judge_model": os.environ["JUDGE_MODEL"]},
            )
            state["experiment_urls"][str(run)] = experiment.experiment_url
            save(out, state)
        if offline:
            print(f"\nSTOPPED: {offline[0]}.\n{len(state['results'])} tasks are saved in {out}. "
                  f"When the internet is back, finish the run with:\n\n"
                  f"    python evals/run.py --resume {shown(out)}\n", flush=True)
            try:
                get_client().flush()
            except Exception as error:
                print(f"LangFuse flush failed ({error})", flush=True)
            engine.dispose()
            admin.dispose()
            raise SystemExit(1)
        url = state["experiment_urls"].get(str(run))
        session_costs = costs([r["session_id"] for r in results])
        for r in results:
            r["cost"] = session_costs.get(r["session_id"])  # None: LangFuse didn't answer
        save(out, state)
        judged = None
        if not args.no_judge:
            print(f"run {run}: DeepEval is judging {len(results)} conversations...", flush=True)
            judged = {"cost": judge_results(results, tasks)}
            means = averages(results)
            print("  " + ", ".join(f"{m} {'-' if v is None else f'{v:.2f}'}"
                                   for m, v in means.items())
                  + f" | judge cost ${judged['cost']:.4f}", flush=True)
        add_results_row(run_name, setup, results, url, judged)
        state["finished_runs"].append(run)
        save(out, state)
        print(f"run {run}: {sum(r['passed'] for r in results)}/{len(completed(results))} passed "
              f"({len(results) - len(completed(results))} crashed), "
              f"cost {cost_text(results)}, {url}", flush=True)

    all_results = state["results"]
    print(f"\n===== {stamp}: {len(task_ids)} tasks x {args.runs} run(s), {setup} =====")
    print(summary(all_results, args.runs))
    known = [r["cost"] for r in all_results if r.get("cost") is not None]
    print(f"cost: {cost_text(all_results)} total, "
          f"${sum(known) / max(len(known), 1):.4f} per conversation (known costs only)")

    if args.runs > 1 or len(task_ids) == len(allowed):  # a real setup, not a quick check
        add_setup_row(json.loads(json.dumps(state, default=str)))
    state["complete"] = True
    save(out, state)
    print(f"saved: {out}  |  tables: {RESULTS_TABLE}, {RESULTS_TABLE.parent / 'setups.md'}")
    try:
        get_client().flush()
    except Exception as error:  # everything is saved already; only LangFuse misses the end
        print(f"LangFuse flush failed ({error})", flush=True)
    engine.dispose()
    admin.dispose()


if __name__ == "__main__":
    main()
