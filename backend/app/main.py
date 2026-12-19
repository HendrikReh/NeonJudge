"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from .config import settings
from .db.database import SessionLocal, get_db, init_db
from .runners.orchestrator import mark_interrupted_runs
from .routers import analytics, benchmarks, experiments, export, judges, matches, prompts, reviews, taxonomy
from .seed_demo import seed_demo_workspace


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Runs a stopped server left queued/running cannot finish on their own: mark them resumable.
    with SessionLocal() as db:
        mark_interrupted_runs(db)
    yield


app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(matches.router)
app.include_router(benchmarks.router)
app.include_router(experiments.router)
app.include_router(taxonomy.router)
app.include_router(reviews.router)
app.include_router(analytics.router)
app.include_router(judges.router)
app.include_router(export.router)
app.include_router(prompts.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": settings.app_name, "methodology": "hamel-evals-faq"}


@app.post("/api/seed-demo")
async def seed_demo(db: Session = Depends(get_db)):
    return await seed_demo_workspace(db)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.backend_host, port=settings.backend_port, reload=True)
