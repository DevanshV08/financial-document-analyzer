from __future__ import annotations
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .logsetup import setup_logging

from .middleware.request_id import RequestIDMiddleware
from loguru import logger

def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="Financial Document Analyzer", version="0.1.0")

    # CORS (dev-open; tighten later)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["x-request-id"],
    )

    # Request ID
    app.add_middleware(RequestIDMiddleware)

    @app.get("/healthz")
    async def healthz(request: Request):
        # log one line with request_id
        logger.bind(request_id=getattr(request.state, "request_id", None)).info("healthz ok")
        return {
            "status": "ok",
            "env": settings.APP_ENV,
            "time": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }

    # Routers will be mounted here in later phases:
    # from .routers import auth, documents, analyses
    # app.include_router(auth.router, prefix="/auth", tags=["auth"])
    # app.include_router(documents.router, prefix="/documents", tags=["documents"])
    # app.include_router(analyses.router, prefix="/analyses", tags=["analyses"])

    return app

# Uvicorn entrypoint
app = create_app()
