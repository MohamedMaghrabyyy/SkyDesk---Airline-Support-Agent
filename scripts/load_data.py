"""Load benchmark/db.json into Postgres.

Empties all 9 tables first, so it's safe to run again for a clean start.
Run: python scripts/load_data.py
"""
import skydesk.config  # noqa: F401  (loads .env first)

import json
import os
from pathlib import Path

from argon2 import PasswordHasher
from sqlalchemy import create_engine, text

DB_JSON = Path(__file__).resolve().parent.parent / "benchmark" / "db.json"


def build_rows(db: dict, password_hash: str) -> dict[str, list[dict]]:
    rows = {name: [] for name in [
        "users", "payment_methods", "flights", "flight_dates", "seats",
        "reservations", "reservation_flights", "passengers", "payments",
    ]}
    for user in db["users"].values():
        rows["users"].append({
            "user_id": user["user_id"],
            **user["name"],
            "email": user["email"].lower(),
            "dob": user["dob"],
            "membership": user["membership"],
            "saved_passengers": user["saved_passengers"],
            "password_hash": password_hash,
        })
        for method in user["payment_methods"].values():
            rows["payment_methods"].append({
                "payment_id": method["id"],
                "user_id": user["user_id"],
                "source": method["source"],
                "balance": method.get("amount"),
                "last_four": method.get("last_four"),
                "brand": method.get("brand"),
            })
    for number, flight in db["flights"].items():
        arrival = flight["scheduled_arrival_time_est"]
        rows["flights"].append({
            "flight_number": number,
            "origin": flight["origin"],
            "destination": flight["destination"],
            "departs_at": flight["scheduled_departure_time_est"],
            "arrives_at": arrival.removesuffix("+1"),
            "arrives_next_day": arrival.endswith("+1"),
        })
        for date, day in flight["dates"].items():
            rows["flight_dates"].append(
                {"flight_number": number, "date": date, "status": day["status"]}
            )
            for cabin, price in day.get("prices", {}).items():
                rows["seats"].append({
                    "flight_number": number, "date": date, "cabin": cabin,
                    "available": day["available_seats"][cabin], "price": price,
                })
    for booking in db["reservations"].values():
        key = {"reservation_id": booking["reservation_id"]}
        rows["reservations"].append({
            **key,
            "user_id": booking["user_id"],
            "origin": booking["origin"],
            "destination": booking["destination"],
            "trip_type": booking["flight_type"],
            "cabin": booking["cabin"],
            "insurance": booking["insurance"] == "yes",
            "total_bags": booking["total_baggages"],
            "paid_bags": booking["nonfree_baggages"],
            "status": "active",
            "created_at": booking["created_at"],
        })
        for position, flight in enumerate(booking["flights"], start=1):
            rows["reservation_flights"].append({
                **key, "position": position, "flight_number": flight["flight_number"],
                "date": flight["date"], "price": flight["price"],
            })
        for position, person in enumerate(booking["passengers"], start=1):
            rows["passengers"].append({**key, "position": position, **person})
        for position, payment in enumerate(booking["payment_history"], start=1):
            rows["payments"].append({**key, "position": position, **payment})
    return rows


def load(engine, rows: dict[str, list[dict]]) -> None:
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {', '.join(rows)} CASCADE"))
        for table, items in rows.items():
            connection.execute(
                text(
                    f"INSERT INTO {table} SELECT * "
                    f"FROM json_populate_recordset(CAST(NULL AS {table}), CAST(:items AS json))"
                ),
                {"items": json.dumps(items)},
            )


def main() -> None:
    db = json.loads(DB_JSON.read_text(encoding="utf-8"))
    # Every demo customer gets the same password. Hashing is slow on purpose, so do it once.
    password_hash = PasswordHasher().hash(os.environ["DEMO_PASSWORD"])
    rows = build_rows(db, password_hash)
    engine = create_engine(os.environ["DATABASE_URL"])
    load(engine, rows)
    with engine.connect() as connection:
        for table in rows:
            count = connection.execute(text(f"SELECT count(*) FROM {table}")).scalar()
            print(f"{table:20} {count:>6}")


if __name__ == "__main__":
    main()
