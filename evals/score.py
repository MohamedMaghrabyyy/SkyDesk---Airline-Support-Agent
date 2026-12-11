"""The pass check (design doc 7.2 and Phase 4, Step 2). Code decides, not an LLM.

A task passes if both are true:
1. The database is right: the customer's snapshot after the chat equals the snapshot after
   running the official answer on a fresh database.
2. It said what it had to: every fact in communicate_info appears in SkyDesk's replies.

Run:  python evals/score.py     (a free self-check on the 30 build tasks, no model calls)
"""
import skydesk.config  # noqa: F401  (loads .env first)

import json

from sqlalchemy import text

from official import apply_change, official_changes
from skydesk.bookings import plain
from skydesk.db import fresh_database

# ---------- 2. said what it had to ----------


def said_everything(task: dict, transcript: list[dict]) -> bool:
    spoken = " ".join(turn["text"] for turn in transcript if turn["speaker"] == "Agent")
    spoken = spoken.lower().replace(",", "")  # "$1,628" counts as "1628"
    return all(fact.lower() in spoken for fact in task["evaluation_criteria"]["communicate_info"])


# ---------- 1. the database is right ----------


def payment_ids(engine, user_id: str) -> set[str]:
    """The customer's payment method IDs: take this on the fresh database, before any change."""
    with engine.connect() as connection:
        return set(connection.execute(
            text("SELECT payment_id FROM payment_methods WHERE user_id = :uid"), {"uid": user_id}
        ).scalars())


def snapshot(engine, user_id: str, known_ids: set[str]) -> dict:
    """The customer's payment methods and bookings, without anything random.

    Booking IDs are left out (new ones are random). A payment method that wasn't in
    known_ids (a new certificate, whose ID is random too) is shown as "new".
    """
    def pid(payment_id: str) -> str:
        return payment_id if payment_id in known_ids else "new"

    with engine.connect() as connection:
        def rows(query: str, **params) -> list[dict]:
            return [dict(row) for row in connection.execute(text(query), params).mappings()]

        methods = [
            {**method, "payment_id": pid(method["payment_id"])}
            for method in rows("SELECT payment_id, source, balance, last_four FROM payment_methods "
                               "WHERE user_id = :uid", uid=user_id)
        ]
        bookings = []
        for booking in rows("SELECT * FROM reservations WHERE user_id = :uid", uid=user_id):
            rid = booking.pop("reservation_id")
            booking.pop("user_id")
            booking["flights"] = rows("SELECT flight_number, date, price FROM reservation_flights "
                                      "WHERE reservation_id = :rid ORDER BY position", rid=rid)
            booking["passengers"] = rows("SELECT first_name, last_name, dob FROM passengers "
                                         "WHERE reservation_id = :rid ORDER BY position", rid=rid)
            # Payments are compared as a set, not a list: the order SkyDesk named the cards in
            # doesn't matter, only how much was taken from (or refunded to) each one.
            booking["payments"] = sorted(
                ({**payment, "payment_id": pid(payment["payment_id"])}
                 for payment in rows("SELECT payment_id, amount FROM payments "
                                     "WHERE reservation_id = :rid", rid=rid)),
                key=lambda payment: (payment["payment_id"], payment["amount"]),
            )
            bookings.append(booking)

    def in_order(items: list[dict]) -> list[dict]:
        return sorted(plain(items), key=lambda item: json.dumps(item, sort_keys=True))

    return {"payment_methods": in_order(methods), "bookings": in_order(bookings)}


def expected_snapshot(admin, engine, task: dict, user_id: str) -> dict:
    """Fresh database, run the official answer, take a snapshot."""
    fresh_database(admin, engine)
    known_ids = payment_ids(engine, user_id)
    for name, args in official_changes(task):
        apply_change(engine, user_id, name, args)
    return snapshot(engine, user_id, known_ids)


def passed(task: dict, transcript: list[dict], actual: dict, expected: dict) -> bool:
    return actual == expected and said_everything(task, transcript)


# ---------- self-check: free, no model calls ----------


def self_check() -> None:
    from run import allowed_ids
    from official import customer_of, load_tasks
    from skydesk.db import get_admin_engine, get_engine

    agent = lambda text: {"speaker": "Agent", "text": text}  # noqa: E731
    task = {"evaluation_criteria": {"communicate_info": ["1628"]}}
    assert said_everything(task, [agent("The total is $1,628.")])
    assert not said_everything(task, [agent("The total is $1,629.")])
    assert not said_everything(task, [{"speaker": "Customer", "text": "Is it 1628?"}])
    print("said_everything: ok")

    tasks = {task["id"]: task for task in load_tasks()}
    admin, engine = get_admin_engine(), get_engine("airline_test")
    fresh_database(admin, engine)
    with engine.connect() as connection:
        user_ids = list(connection.execute(text("SELECT user_id FROM users")).scalars())

    problems, act = [], 0
    for task_id in allowed_ids(final=False):
        task = tasks[task_id]
        user_id = customer_of(task, user_ids)
        fresh_database(admin, engine)
        untouched = snapshot(engine, user_id, payment_ids(engine, user_id))
        first = expected_snapshot(admin, engine, task, user_id)
        second = expected_snapshot(admin, engine, task, user_id)
        should_act = bool(official_changes(task))
        act += should_act
        if first != second:
            problems.append(f"task {task_id}: two official runs differ (something random leaked)")
        if should_act and first == untouched:
            problems.append(f"task {task_id}: the official changes don't show in the snapshot")
        if not should_act and first != untouched:
            problems.append(f"task {task_id}: nothing should change, but the snapshot did")
    print(f"snapshots: {len(allowed_ids(final=False))} build tasks, {act} should act, "
          f"{len(allowed_ids(final=False)) - act} should refuse")
    print("\n".join(problems) if problems else "snapshots: ok")
    engine.dispose()
    admin.dispose()


if __name__ == "__main__":
    self_check()
