"""Shared test setup: a fresh copy of airline_clean, called airline_test, for every test.

pytest runs this automatically. Tests that ask for `engine` get a connection to a brand-new
airline_test, so a test that cancels a booking can't affect the next one, and nothing can
ever change airline (the app) or airline_clean (the master).
"""
import skydesk.config  # noqa: F401  (loads .env first)

import os

import pytest
from sqlalchemy import create_engine, make_url, text

URL = make_url(os.environ["DATABASE_URL"])


@pytest.fixture(scope="session")
def admin():
    """Connects to the built-in 'postgres' database, to create and drop the others."""
    admin_engine = create_engine(URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    yield admin_engine
    admin_engine.dispose()


@pytest.fixture
def engine(admin):
    with admin.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS airline_test WITH (FORCE)"))
        connection.execute(text("CREATE DATABASE airline_test TEMPLATE airline_clean"))
    test_engine = create_engine(URL.set(database="airline_test"))
    yield test_engine
    test_engine.dispose()
