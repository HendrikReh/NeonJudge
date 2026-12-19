"""SQLite database engine configuration (WAL mode) and session dependency."""

from __future__ import annotations

import json

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ..config import settings


class Base(DeclarativeBase):
    pass


def make_engine(db_url: str | None = None):
    url = db_url or f"sqlite:///{settings.db_path}"
    eng = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

    return eng


engine = make_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    from . import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    compact_stored_candidates(engine)


def compact_stored_candidates(eng) -> int:
    """
    One-off, idempotent: drop the per-candidate `resulting_board` that older versions stored in
    positions.candidates_json (it is rebuilt from `steps` on read). Returns the rows rewritten.
    """
    from ..engine.analysis import compact_candidates
    from ..engine.board import BoardState

    with eng.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT id, board_json, candidates_json FROM positions "
                "WHERE candidates_json LIKE '%\"resulting_board\"%'"
            )
        ).fetchall()
        for pos_id, board_json, raw in rows:
            board = BoardState.from_dict(json.loads(board_json))
            conn.execute(
                text("UPDATE positions SET candidates_json = :c WHERE id = :i"),
                {"c": json.dumps(compact_candidates(board, json.loads(raw))), "i": pos_id},
            )
    return len(rows)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
