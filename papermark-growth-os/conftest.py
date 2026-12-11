import os

# Tests never touch the real database from .env: empty DATABASE_URL = JSON-file mode. test_db.py opts in to
# TEST_DATABASE_URL (a throwaway database) on its own.
os.environ["DATABASE_URL"] = ""

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _llm_gateway_state(tmp_path):
    """Fresh AI cache, rate limits and budgets per test; usage log in a temp dir."""
    import llm_gateway

    llm_gateway.reset(tmp_path / "llm_usage.jsonl")
