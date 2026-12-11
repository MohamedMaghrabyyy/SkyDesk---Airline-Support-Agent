"""Shared test setup: a fresh copy of airline_clean, called airline_test, for every test.

pytest runs this automatically. Tests that ask for `engine` get a connection to a brand-new
airline_test, so a test that cancels a booking can't affect the next one, and nothing can
ever change airline (the app) or airline_clean (the master).
"""
import os

import pytest

# No LangFuse traces from tests: they would fill the dashboard with fake-model runs.
# Set before anything creates the LangFuse client; load_dotenv() never overrides it.
os.environ["LANGFUSE_TRACING_ENABLED"] = "false"
# The scripted fake models speak Chat Completions; tests that need the Responses API set it.
os.environ["AGENT_REASONING"] = "none"

from skydesk.db import fresh_database, get_admin_engine, get_engine


@pytest.fixture(scope="session")
def admin():
    admin_engine = get_admin_engine()
    yield admin_engine
    admin_engine.dispose()


@pytest.fixture
def engine(admin):
    test_engine = get_engine("airline_test")
    fresh_database(admin, test_engine)
    yield test_engine
    test_engine.dispose()
