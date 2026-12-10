"""Play test tasks: the fake customer chats with SkyDesk on a fresh airline_test.

Run:  python evals/run.py 0          (one or more build-task IDs)

Only the 30 build tasks ("train" in split_tasks.json) are allowed. The held-out 20 are
locked until the final run (--final), so nobody tunes on them by accident.
Every run is traced in LangFuse, tagged "eval".
"""
import skydesk.config  # noqa: F401  (loads .env first)

import argparse
import json
from datetime import datetime

from langfuse import get_client, observe, propagate_attributes
from langfuse.openai import OpenAI
from sqlalchemy import text

from customer import customer_caller, run_conversation
from official import BENCHMARK, customer_of, load_tasks
from skydesk.agent import INSTRUCTIONS, run_agent
from skydesk.conversation import Conversation
from skydesk.db import fresh_database, get_admin_engine, get_engine


def allowed_ids(final: bool) -> list[str]:
    split = json.loads((BENCHMARK / "split_tasks.json").read_text(encoding="utf-8"))
    return split["test"] if final else split["train"]


@observe(name="eval-task")
def play(task: dict, engine, user_id: str, client) -> tuple[list[dict], Conversation]:
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    with propagate_attributes(session_id=f"eval:{task['id']}:{run_id}", user_id=user_id,
                              tags=["eval"]):
        conversation = Conversation(engine, user_id)

        def agent_reply(message: str) -> str:
            conversation.start_turn(message)
            answer, conversation.messages = run_agent(
                client, conversation.handlers, INSTRUCTIONS, conversation.messages)
            return answer["answer"]

        transcript = run_conversation(task, customer_caller(client), agent_reply)
        return transcript, conversation


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("task_ids", nargs="+")
    parser.add_argument("--final", action="store_true", help="the held-out 20, final run only")
    args = parser.parse_args()

    allowed = allowed_ids(args.final)
    locked = [task_id for task_id in args.task_ids if task_id not in allowed]
    if locked:
        raise SystemExit(f"Not allowed in this run: {locked}. "
                         f"{'Only held-out IDs with --final.' if args.final else 'Those are held out until the final run.'}")

    tasks = {task["id"]: task for task in load_tasks()}
    admin, engine, client = get_admin_engine(), get_engine("airline_test"), OpenAI()
    fresh_database(admin, engine)
    with engine.connect() as connection:
        user_ids = list(connection.execute(text("SELECT user_id FROM users")).scalars())

    for task_id in args.task_ids:
        task = tasks[task_id]
        fresh_database(admin, engine)
        transcript, _ = play(task, engine, customer_of(task, user_ids), client)
        print(f"\n===== task {task_id} =====")
        for turn in transcript:
            print(f"{turn['speaker'].upper()}: {turn['text']}\n")

    get_client().flush()
    engine.dispose()
    admin.dispose()


if __name__ == "__main__":
    main()
