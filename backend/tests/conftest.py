"""Pytest configuration: isolate the default SQLite database from the user's real DB."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

# Set DATA_DIR / DB_PATH / RENDERS_DIR BEFORE any `app.*` module is imported, so
# `app.config.settings`, `app.db.database.engine`, `SessionLocal`, and FastAPI's
# `lifespan` (init_db + mark_interrupted_runs) never touch `backend/data/neonjudge.db`.
_TEST_TMP_DIR = Path(tempfile.mkdtemp(prefix="neonjudge-pytest-"))
_TEST_RENDERS_DIR = _TEST_TMP_DIR / "renders"
_TEST_RENDERS_DIR.mkdir(parents=True, exist_ok=True)

os.environ["DATA_DIR"] = str(_TEST_TMP_DIR)
os.environ["DB_PATH"] = str(_TEST_TMP_DIR / "test_lifespan.db")
os.environ["RENDERS_DIR"] = str(_TEST_RENDERS_DIR)


def _cleanup_test_tmp_dir() -> None:
    shutil.rmtree(_TEST_TMP_DIR, ignore_errors=True)


atexit.register(_cleanup_test_tmp_dir)
