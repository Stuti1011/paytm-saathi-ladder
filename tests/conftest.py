"""Shared test setup: every test starts with empty in-memory caches, so a classification cached by one test can
never hide an AI failure in another (the order of tests must not matter)."""
import os

os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = ""
import pytest  # noqa: E402

import app as m  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_caches():
    m.CLASSIFY_CACHE.clear()
    m.LAST_STATEMENT.clear()
    yield
    m.CLASSIFY_CACHE.clear()
    m.LAST_STATEMENT.clear()
