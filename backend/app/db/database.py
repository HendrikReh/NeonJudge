"""SQLite database engine configuration (WAL mode) and session dependency."""

from __future__ import annotations

import json

from sqlalchemy import create_engine, event, inspect, text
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
        # WAL makes NORMAL durable across app crashes; background runs and requests write concurrently.
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()

    return eng


engine = make_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    from . import models  # noqa: F401
    had_prompts = inspect(engine).has_table("prompt_templates")
    Base.metadata.create_all(bind=engine)
    add_missing_columns(engine)
    compact_stored_candidates(engine)
    if not had_prompts:
        seed_default_prompt(engine)


def seed_default_prompt(eng) -> None:
    """Store the built-in wording as "Default" v1 once, when the prompt table is first created.
    Not re-seeded later, so a user who deletes it keeps it deleted."""
    from ..prompts.templates import DEFAULT_PROMPT
    from .models import PromptTemplate

    with Session(eng) as db:
        db.add(PromptTemplate(name="Default", version=1, notes="Built-in wording", **DEFAULT_PROMPT.to_dict()))
        db.commit()


# Columns added after a table first shipped: create_all() never alters existing tables.
_ADDED_COLUMNS = {
    "experiment_runs": {"run_error": "TEXT"},
    "llm_responses": {"sample_index": "INTEGER NOT NULL DEFAULT 0", "move_choice_json": "TEXT"},
}


def add_missing_columns(eng) -> list[str]:
    """Idempotent: ALTER TABLE ... ADD COLUMN for columns an older database lacks. Returns those added."""
    added = []
    with eng.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})"))}
            for name, ddl in columns.items():
                if existing and name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    added.append(f"{table}.{name}")
    return added


def compact_stored_candidates(eng) -> int:
    """
    One-off, idempotent repair of positions.candidates_json written by older versions. Drops the
    per-candidate `resulting_board` (rebuilt from `steps` on read) and the NaN, Infinity and huge
    values (`1e+39`) that the first .xg parser misread. Returns the rows rewritten.
    """
    from ..engine.analysis import compact_candidates
    from ..engine.board import BoardState

    with eng.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT id, board_json, candidates_json FROM positions "
                "WHERE candidates_json LIKE '%\"resulting_board\"%' OR candidates_json LIKE '%NaN%' "
                "OR candidates_json LIKE '%Infinity%' OR candidates_json LIKE '%e+%'"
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
