"""FastAPI app factory. Run with:

    cd backend && uvicorn app.main:app --reload

(provider must already be running: `python candidate/provider/server.py`).
OpenAPI/interactive docs are served free at /docs by FastAPI.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, logs, metrics, runs
from app.config import SETTINGS, Settings
from app.deps import AppState


def create_app(settings: Settings = SETTINGS) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.core = AppState(settings)
        try:
            yield
        finally:
            app.state.core.close()

    app = FastAPI(
        title="Orbital Enrichment Platform — API",
        description="Phase 1: FastAPI wrapper over the Phase 0 enrichment core.",
        lifespan=lifespan,
    )
    # Without this, every fetch() and EventSource call from the Vite dev
    # server (a different origin: 5173 vs 8000) is silently blocked by the
    # browser — curl-based verification never catches this because curl
    # doesn't enforce CORS. Explicit origins, not "*", because "*" plus a
    # credentialed request (cookies) is rejected by browsers anyway, and
    # being explicit is what makes this readable as "the two dev ports the
    # frontend actually runs on," not a blanket policy.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(runs.router, tags=["runs"])
    app.include_router(metrics.router, tags=["metrics"])
    app.include_router(health.router, tags=["health"])
    app.include_router(logs.router, tags=["logs"])
    return app


app = create_app()
