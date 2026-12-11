"""FastAPI application entrypoint with CORS, OAuth session, request IDs, and routers."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from docflow.api.routes import (
    analytics,
    auth,
    connectors,
    documents,
    extractions,
    ops,
    search_ask,
    webhooks_keys,
)
from docflow.core.config import Settings, get_settings
from docflow.core.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the DocFlow FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg)

    app = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        description="Multi-tenant AI document processing SaaS with human review and hybrid RAG",
    )

    allowed_origins = list(
        {
            cfg.frontend_url,
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        }
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SessionMiddleware, secret_key=cfg.session_secret_key)

    @app.middleware("http")
    async def request_id_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=req_id, path=request.url.path)
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    app.include_router(ops.router)
    app.include_router(auth.router)
    app.include_router(auth.me_router)
    app.include_router(documents.router)
    app.include_router(extractions.router)
    app.include_router(search_ask.router)
    app.include_router(webhooks_keys.router)
    app.include_router(analytics.router)
    app.include_router(connectors.router)

    return app


app = create_app()
