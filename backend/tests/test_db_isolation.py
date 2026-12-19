"""Regression test for NeonJudge-zl4: pytest and app lifespan must never touch the real DB."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.db import database
from app.main import app


def test_app_lifespan_uses_isolated_temp_database():
    real_db = (Path(__file__).resolve().parent.parent / "data" / "neonjudge.db").resolve()
    assert settings.db_path.resolve() != real_db
    assert Path(str(database.engine.url.database)).resolve() != real_db
    assert "neonjudge-pytest-" in str(settings.db_path.resolve())

    # Running full lifespan (init_db + mark_interrupted_runs) writes only to the temp DB
    with TestClient(app) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
    assert settings.db_path.exists()
