"""The data loader refuses a flight or booking at an airport with no city (scripts/airports.json)."""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
spec = importlib.util.spec_from_file_location("load_data", SCRIPTS / "load_data.py")
load_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(load_data)


def test_every_benchmark_airport_has_a_city():
    db = json.loads(load_data.DB_JSON.read_text(encoding="utf-8"))
    airports = json.loads(load_data.AIRPORTS_JSON.read_text(encoding="utf-8"))
    load_data.check_airports(db, airports)  # raises if one is missing
    assert all(airport["city"] for airport in airports)


def test_a_new_airport_without_a_city_stops_the_load():
    db = {"flights": {"HAT999": {"origin": "JFK", "destination": "CAI"}}, "reservations": {}}
    airports = [{"code": "JFK", "city": "New York", "state": "New York", "name": "JFK"}]
    with pytest.raises(SystemExit, match="No city for airport.*CAI"):
        load_data.check_airports(db, airports)
