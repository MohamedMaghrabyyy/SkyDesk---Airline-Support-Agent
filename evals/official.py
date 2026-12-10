"""Run the official answers through our tools.

For every task in benchmark/tasks.json: start from a fresh airline_test, find the task's
customer, and run the answer key's write actions through bookings.py. If one fails, the
tool is wrong, not the answer.

Only the answer-key actions run here. Nobody reads the conversation scripts.

Run: python evals/official.py
"""
import skydesk.config  # noqa: F401  (loads .env first)

import json
from pathlib import Path

from sqlalchemy import text

from skydesk import bookings
from skydesk.db import fresh_database, get_admin_engine, get_engine

BENCHMARK = Path(__file__).resolve().parent.parent / "benchmark"

WRITE_TOOLS = {
    "book_reservation": "book_flights",
    "update_reservation_flights": "change_flights",
    "update_reservation_baggages": "add_bags",
    "update_reservation_passengers": "change_passengers",
    "cancel_reservation": "cancel_reservation",
    "send_certificate": "send_certificate",
}


def official_changes(task: dict) -> list[tuple[str, dict]]:
    changes = []
    for action in task["evaluation_criteria"]["actions"]:
        if action["name"] not in WRITE_TOOLS:
            continue
        args = dict(action["arguments"])
        if action["name"] == "book_reservation":
            args = {
                "origin": args["origin"],
                "destination": args["destination"],
                "trip_type": args["flight_type"],
                "cabin": args["cabin"],
                "flights": args["flights"],
                "passengers": args["passengers"],
                "payment_ids": [payment["payment_id"] for payment in args["payment_methods"]],
                "total_bags": args["total_baggages"],
                "insurance": args["insurance"] == "yes",
            }
        elif action["name"] == "update_reservation_baggages":
            args["total_bags"] = args.pop("total_baggages")
            args.pop("nonfree_baggages")
        elif action["name"] == "cancel_reservation":
            args["reason"] = "health"
        changes.append((WRITE_TOOLS[action["name"]], args))
    return changes


def customer_of(task: dict, user_ids: list[str]) -> str:
    script = str(task["user_scenario"])
    return next(user_id for user_id in user_ids if user_id in script)


def apply_change(engine, user_id: str, name: str, args: dict) -> dict:
    """Run one official change through our tool, with the customer filled in.

    The official send_certificate answers give (user_id, amount), not our
    (reservation_id, problem), so those go straight to the low-level helper.
    """
    if name == "send_certificate":
        with engine.begin() as connection:
            payment_id = bookings.add_certificate(connection, args["user_id"], args["amount"])
        return {"certificate_id": payment_id, "amount": args["amount"]}
    return getattr(bookings, name)(engine, user_id, **args)


def load_tasks() -> list[dict]:
    return json.loads((BENCHMARK / "tasks.json").read_text(encoding="utf-8"))


def main() -> None:
    tasks = load_tasks()
    admin, engine = get_admin_engine(), get_engine("airline_test")
    fresh_database(admin, engine)
    with engine.connect() as connection:
        user_ids = list(connection.execute(text("SELECT user_id FROM users")).scalars())

    failures, total_changes = [], 0
    for task in tasks:
        changes = official_changes(task)
        if not changes:
            continue  # nothing to change: the right answer is to leave everything alone
        fresh_database(admin, engine)
        user_id = customer_of(task, user_ids)
        for name, args in changes:
            total_changes += 1
            try:
                apply_change(engine, user_id, name, args)
            except ValueError as error:
                failures.append((task["id"], name, str(error)))
                break

    with_changes = sum(1 for task in tasks if official_changes(task))
    print(f"{len(tasks)} tasks, {with_changes} with changes, {total_changes} changes run")
    for task_id, name, error in failures:
        print(f"  FAIL task {task_id}: {name}: {error}")
    print("All official answers ran cleanly." if not failures else f"{len(failures)} failed.")
    engine.dispose()
    admin.dispose()


if __name__ == "__main__":
    main()
