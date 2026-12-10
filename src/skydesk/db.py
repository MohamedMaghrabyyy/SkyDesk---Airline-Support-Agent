"""Database connections.

airline       the app
airline_clean the master copy: never connected to, only copied
airline_test  a throwaway copy of airline_clean for tests and evals
"""
import skydesk.config  # noqa: F401  (loads .env first)

import os

from sqlalchemy import create_engine, make_url, text

URL = make_url(os.environ["DATABASE_URL"])


def get_engine(database: str = "airline"):
    return create_engine(URL.set(database=database))


def get_admin_engine():
    """Connects to Postgres's built-in 'postgres' database, to create and drop the others."""
    return create_engine(URL.set(database="postgres"), isolation_level="AUTOCOMMIT")


def fresh_database(admin_engine, test_engine) -> None:
    test_engine.dispose()
    with admin_engine.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS airline_test WITH (FORCE)"))
        connection.execute(text("CREATE DATABASE airline_test TEMPLATE airline_clean"))
