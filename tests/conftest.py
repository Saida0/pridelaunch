import os
import tempfile

# API tests use a throwaway SQLite database, or an empty PostgreSQL one given in TEST_DATABASE_URL.
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", f"sqlite:///{_tmp.name}")
os.environ["PRIDELAUNCH_SEED"] = "1"
