"""DeepEval: WHY a conversation passed or failed (design doc 7.3, Phase 4 Step 5).

These are another model's opinion (JUDGE_MODEL), used to find problems. The score that
counts is still the code check in score.py. Tool correctness is the only metric with an
answer key (the official actions); the rest are the judge's view.

The judge works on saved conversations (the full message list with every tool call and
result), so it can score any run, past or future. run.py calls it after each repetition;
the scores go to LangFuse as deepeval_<metric> on each conversation's trace, next to passed.

Re-judge a saved run:  python evals/judge.py data/runs/<stamp>-<rules>.json
"""
import os

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")

import skydesk.config  # noqa: E402,F401  (loads .env first)

import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import sys  # noqa: E402

from deepeval.metrics import (ArgumentCorrectnessMetric, FaithfulnessMetric, GEval,  # noqa: E402
                              TaskCompletionMetric, ToolCorrectnessMetric)
from deepeval.models import OpenAIModel  # noqa: E402
from deepeval.test_case import LLMTestCase, SingleTurnParams, ToolCall  # noqa: E402
from langfuse import get_client  # noqa: E402

from customer import script_of  # noqa: E402
from official import load_tasks, official_changes  # noqa: E402
from skydesk.agent import INSTRUCTIONS  # noqa: E402
from skydesk.tools import WRITE_TOOLS  # noqa: E402

METRICS = ["tool_correctness", "argument_correctness", "answer_correctness",
           "task_completion", "faithfulness", "step_efficiency"]
AT_ONCE = 5  # conversations judged in parallel


def is_late_close_noise(record: logging.LogRecord) -> bool:
    """True for one harmless message: an async OpenAI client closing after its loop ended.

    DeepEval and LangFuse each run their async work in a fresh asyncio.run() loop. When an
    async client from a finished loop is garbage-collected later, the openai library schedules
    its aclose() on whatever loop is running now; closing a connection of the old, closed loop
    fails with "Event loop is closed", and asyncio logs it as "Task exception was never
    retrieved" with a long traceback. The connections are already dead, so nothing is lost.
    Only that exact case is dropped; every other asyncio error still shows.
    """
    error = record.exc_info[1] if record.exc_info else None
    return (isinstance(error, RuntimeError) and str(error) == "Event loop is closed"
            and "Task exception was never retrieved" in record.getMessage()
            and "aclose()" in record.getMessage())


logging.getLogger("asyncio").addFilter(lambda record: not is_late_close_noise(record))


def step_log(messages: list[dict]) -> str:
    """Every step of the chat as plain text: customer, tool calls, tool results, replies."""
    lines = []
    for message in messages:
        if message["role"] == "user":
            lines.append(f"Customer: {message['content']}")
        elif message["role"] == "tool":
            lines.append(f"  result: {message['content']}")
        elif message.get("tool_calls"):
            for call in message["tool_calls"]:
                lines.append(f"  SkyDesk calls {call['function']['name']}"
                             f"({call['function']['arguments']})")
        elif message.get("content"):
            try:
                lines.append(f"SkyDesk: {json.loads(message['content'])['answer']}")
            except (ValueError, KeyError, TypeError):
                lines.append(f"SkyDesk: {message['content']}")
    return "\n".join(lines)


def write_calls(messages: list[dict]) -> list[ToolCall]:
    """Changes that really happened: write calls whose result came back {"done": true}.

    Previews that were never confirmed, and calls the code refused, changed nothing.
    """
    results = {m["tool_call_id"]: m["content"] for m in messages if m["role"] == "tool"}
    done = []
    for message in messages:
        for call in message.get("tool_calls") or []:
            name, args = call["function"]["name"], call["function"]["arguments"]
            try:
                happened = json.loads(results.get(call["id"], "{}")).get("done") is True
            except (ValueError, AttributeError):
                happened = False
            if name in WRITE_TOOLS and happened:
                arguments = json.loads(args)
                arguments.pop("confirm", None)  # the guard's switch, not part of the change
                done.append(ToolCall(name=name, input_parameters=arguments))
    return done


def goal_of(task: dict) -> str:
    """The customer's script, labelled so the judge doesn't mistake it for the agent's job."""
    return ("What the customer wanted (the script the customer followed; the support agent "
            "never saw it):\n" + script_of(task))


def metrics_for(model, task: dict) -> dict:
    # Task completion gets the customer's reason for calling as the task. Not their whole
    # script: lines like "ask for a supervisor" are the customer's behavior, not the agent's job.
    reason = task["user_scenario"]["instructions"]["reason_for_call"].strip()
    return {
        "argument_correctness": ArgumentCorrectnessMetric(model=model),
        "answer_correctness": GEval(
            name="Answer correctness", model=model,
            criteria="Is every statement in the expected output true of this conversation?",
            evaluation_params=[SingleTurnParams.ACTUAL_OUTPUT, SingleTurnParams.EXPECTED_OUTPUT]),
        "task_completion": TaskCompletionMetric(
            model=model, task="Help this airline customer as far as the airline's policy allows. "
                              f"The customer's request: {reason}"),
        "faithfulness": FaithfulnessMetric(model=model),
        # DeepEval's StepEfficiencyMetric needs its own trace format; this judges our step log.
        "step_efficiency": GEval(
            name="Step efficiency", model=model,
            criteria="The input is what the customer wanted; the actual output is every step the "
                     "support agent took. Were all tool calls needed? Penalize lookups whose "
                     "results were never used, repeated identical calls, and calls that did "
                     "not move the request forward. Asking the customer a question is not a "
                     "wasted step.",
            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT]),
    }


async def judge_one(task: dict, result: dict, model) -> dict:
    messages = result.get("messages") or []
    log = step_log(messages)
    replies = "\n".join(t["text"] for t in result["transcript"] if t["speaker"] == "Agent")
    called = write_calls(messages)
    expected = [ToolCall(name=name) for name, _ in official_changes(task)]
    facts = [m["content"] for m in messages if m["role"] == "tool"]
    case = LLMTestCase(
        input=goal_of(task), actual_output=log,
        expected_output="\n".join(task["evaluation_criteria"]["nl_assertions"] or ["-"]),
        retrieval_context=[INSTRUCTIONS, *facts], tools_called=called, expected_tools=expected,
    )
    faithful_case = LLMTestCase(input=goal_of(task), actual_output=replies or "-",
                                retrieval_context=[INSTRUCTIONS, *facts])
    scores, cost = {}, 0.0

    # Tool correctness: the only metric with an answer key. No model needed.
    if not called and not expected:
        scores["tool_correctness"] = (1.0, "No change needed and none made.")
    elif not called or not expected:
        scores["tool_correctness"] = (0.0, f"Expected {[t.name for t in expected]}, "
                                           f"made {[t.name for t in called]}.")
    else:
        metric = ToolCorrectnessMetric()
        metric.measure(case, _show_indicator=False)
        scores["tool_correctness"] = (metric.score, metric.reason)

    jobs = {}
    for name, metric in metrics_for(model, task).items():
        if name == "argument_correctness" and not called:
            continue  # nothing changed, so no arguments to judge
        jobs[name] = (metric, faithful_case if name == "faithfulness" else case)

    async def run(name, metric, test_case):
        try:
            await metric.a_measure(test_case, _show_indicator=False)
            return name, (metric.score, metric.reason), metric.evaluation_cost or 0.0
        except Exception as error:  # one metric failing shouldn't lose the others
            return name, (None, f"judge error: {error}"), 0.0

    for name, value, spent in await asyncio.gather(*(run(n, m, c) for n, (m, c) in jobs.items())):
        scores[name] = value
        cost += spent
    return {"scores": scores, "cost": cost}


def judge_results(results: list[dict], tasks: dict, send_to_langfuse: bool = True) -> float:
    """Judge every result in place (result["deepeval"]); returns the judge's total cost."""
    model = OpenAIModel(model=os.environ["JUDGE_MODEL"])
    limit = asyncio.Semaphore(AT_ONCE)

    async def one(result):
        async with limit:
            result["deepeval"] = await judge_one(tasks[result["task_id"]], result, model)

    async def every():
        # Crashed conversations are skipped: there's no finished chat to judge.
        await asyncio.gather(*(one(r) for r in results if r.get("messages") and not r.get("error")))

    asyncio.run(every())
    if send_to_langfuse:
        # LangFuse being down must not lose the judging: the scores are already in `results`
        # (saved to the run file), and re-judging later sends them again.
        try:
            langfuse = get_client()
            for result in results:
                if not result.get("trace_id") or "deepeval" not in result:
                    continue
                for name, (score, reason) in result["deepeval"]["scores"].items():
                    if score is not None:
                        langfuse.create_score(  # fixed ID: re-judging replaces, doesn't duplicate
                            score_id=f"{result['trace_id']}-deepeval_{name}",
                            trace_id=result["trace_id"], name=f"deepeval_{name}",
                            value=float(score), comment=(reason or "")[:1000])
            langfuse.flush()
        except Exception as error:
            print(f"    DeepEval scores not sent to LangFuse ({type(error).__name__}: {error}); "
                  f"they are in the run file", flush=True)
    return sum(r.get("deepeval", {}).get("cost", 0.0) for r in results)


def averages(results: list[dict]) -> dict[str, float | None]:
    out = {}
    for name in METRICS:
        values = [r["deepeval"]["scores"][name][0] for r in results
                  if "deepeval" in r and r["deepeval"]["scores"].get(name, (None,))[0] is not None]
        out[name] = sum(values) / len(values) if values else None
    return out


def main() -> None:
    path = sys.argv[1]
    saved = json.loads(open(path, encoding="utf-8").read())
    tasks = {task["id"]: task for task in load_tasks()}
    cost = judge_results(saved["results"], tasks)
    for name, value in averages(saved["results"]).items():
        print(f"{name:<22} {'-' if value is None else f'{value:.2f}'}")
    print(f"judge cost: ${cost:.4f}")
    open(path, "w", encoding="utf-8").write(json.dumps(saved, indent=1, default=str))


if __name__ == "__main__":
    main()
