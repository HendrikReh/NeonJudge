"""A judge run must not hold the SQLite write lock while it waits for judge calls (GitHub #39)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, get_db, make_engine
from app.db.models import LLMJudgeRun, ResponseReview
from app.main import app
from app.runners import registry
from app.runners.base import LLMCallResult


def test_other_writers_are_not_blocked_while_judge_calls_are_pending(tmp_path, monkeypatch):
    # The production engine setup: WAL, busy_timeout and all.
    eng = make_engine(f"sqlite:///{tmp_path / 'judge_lock.db'}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        sess_id = client.post("/api/seed-demo").json()["session_id"]
        with TestSession() as db:
            review_id = db.query(ResponseReview.id).order_by(ResponseReview.id).first()[0]

        concurrent_writes: list[str] = []

        async def slow_judge_call(**kwargs):
            # While the judge call is in flight, a reviewer saves a verdict from another session.
            with TestSession() as other:
                other.execute(text("PRAGMA busy_timeout=200"))
                try:
                    other.execute(
                        text("UPDATE response_reviews SET verdict='pass' WHERE id=:id"), {"id": review_id}
                    )
                    other.commit()
                    concurrent_writes.append("ok")
                except Exception as exc:  # noqa: BLE001 - the failure itself is the assertion
                    other.rollback()
                    concurrent_writes.append(type(exc).__name__)
            return LLMCallResult(
                response_text='{"verdict": "PASS", "reasoning": "ok"}', latency_ms=5, tokens_per_sec=1.0, cost_usd=0.0
            )

        monkeypatch.setattr(registry, "call_openai_compatible", slow_judge_call)

        res = client.post(
            "/api/judges/run",
            json={"session_id": sess_id, "judge_provider": "omlx", "judge_model_id": "m", "labeled_only": False},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "completed"

        assert concurrent_writes and set(concurrent_writes) == {"ok"}
        with TestSession() as db:
            assert db.get(ResponseReview, review_id).verdict == "pass"
            run = db.query(LLMJudgeRun).one()
            assert run.status == "completed"
            assert len(run.verdicts) == len(concurrent_writes)
    finally:
        app.dependency_overrides.pop(get_db, None)
        eng.dispose()
