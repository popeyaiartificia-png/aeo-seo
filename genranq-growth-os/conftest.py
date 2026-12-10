import os

# Tests never touch the real database from .env: empty DATABASE_URL = JSON-file mode. test_db.py opts in to
# TEST_DATABASE_URL (a throwaway database) on its own.
os.environ["DATABASE_URL"] = ""
