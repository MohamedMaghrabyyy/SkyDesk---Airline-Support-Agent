"""Fresh database for the browser tests: airline_e2e, copied from airline_clean.

Run before the test API starts (playwright.config.ts does it), so every test run starts from
the same data and never touches the app database (airline).
"""
import skydesk.config  # noqa: F401  (loads .env first)

from sqlalchemy import text

from skydesk.db import get_admin_engine

if __name__ == "__main__":
    admin = get_admin_engine()
    with admin.connect() as connection:
        connection.execute(text("DROP DATABASE IF EXISTS airline_e2e WITH (FORCE)"))
        connection.execute(text("CREATE DATABASE airline_e2e TEMPLATE airline_clean"))
    print("airline_e2e is ready (a fresh copy of airline_clean)")
