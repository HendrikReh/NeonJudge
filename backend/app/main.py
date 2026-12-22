"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError, version

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .config import settings
from .db.database import SessionLocal, get_db, init_db
from .prompts.templates import BOARD_REPS, CHOOSE_MOVE_EXCLUDED_REPS
from .routers import analytics, benchmarks, experiments, export, judges, matches, prompts, reviews, taxonomy
from .runners.http import close_client
from .runners.orchestrator import mark_interrupted_runs
from .runners.registry import SUPPORTED_PROVIDERS
from .seed_demo import seed_demo_workspace


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Runs a stopped server left queued/running cannot finish on their own: mark them resumable.
    with SessionLocal() as db:
        mark_interrupted_runs(db)
    yield
    await close_client()


try:
    APP_VERSION = version("neonjudge-backend")
except PackageNotFoundError:  # running from a source checkout that was never pip-installed
    APP_VERSION = "0.0.0+local"

app = FastAPI(title=settings.app_name, version=APP_VERSION, lifespan=lifespan)

# Only configured origins may call the API from a browser: a wildcard would let any web page
# change provider settings (and so redirect API keys) on this local server. No cookies are used.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def refuse_cross_site_requests(request: Request, call_next):
    """CORS only hides responses: a page can still send GETs and body-less POSTs without a preflight.

    Refuse those before they act, so another site cannot make this server send a stored key out
    (GitHub #38) or change data. Configured CORS origins are allowed; requests without browser
    headers (curl, scripts, trace imports) and same-origin requests through the Vite proxy pass.
    """
    origin = request.headers.get("origin")
    if origin not in settings.cors_origins:
        site = request.headers.get("sec-fetch-site")
        if site in ("cross-site", "same-site") or (site is None and origin is not None):
            return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
    return await call_next(request)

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


@app.get("/api/meta")
def meta():
    """Options and defaults the frontend renders instead of hardcoding them."""
    return {
        "version": APP_VERSION,
        "board_reps": [{"id": rep_id, "label": label} for rep_id, label in BOARD_REPS.items()],
        # Blind move selection must not see the answer: no engine data, no format that draws the target play.
        "choose_move_blocked": sorted({"engine_grounded", *CHOOSE_MOVE_EXCLUDED_REPS}),
        "providers": [*SUPPORTED_PROVIDERS, "mock"],
        "defaults": {
            "model": settings.defaults.model.model_dump(),
            "judge": settings.defaults.judge.model_dump(),
            "judge_run": {
                "provider": settings.judge.default_provider,
                "model_id": settings.judge.default_model_id,
                "few_shot_count": settings.judge.few_shot_count,
            },
            "omlx_base_url": settings.omlx_base_url,
            "mock_models": settings.ui.default_mock_models,
        },
        "ui": {"run_poll_interval_ms": settings.ui.run_poll_interval_ms},
    }


@app.post("/api/seed-demo")
async def seed_demo(db: Session = Depends(get_db)):
    return await seed_demo_workspace(db)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.backend_host, port=settings.backend_port, reload=True)
