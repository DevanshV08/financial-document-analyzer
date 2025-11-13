from __future__ import annotations

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware


def _noop(*args, **kwargs):
    ...


try:
    from api.logsetup import setup_logging
except Exception:
    try:
        from api.logging import setup_logging
    except Exception:
        setup_logging = _noop

# Optional Request ID middleware
try:
    from api.middleware.request_id import RequestIDMiddleware
except Exception:
    RequestIDMiddleware = None

documents_router = analyses_router = auth_router = crew_router = admin_router = None
try:
    from api.routers import documents
    documents_router = documents.router
except Exception:
    pass

try:
    from api.routers import analyses
    analyses_router = analyses.router
except Exception:
    pass

try:
    from api.routers import auth
    auth_router = auth.router
except Exception:
    pass

try:
    from api.routers.crewai import router as _crew_router
    crew_router = _crew_router
except Exception:
    crew_router = None

try:
    from api.routers import admin as admin
    admin_router = admin.router
except Exception:
    admin_router = None


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="Financial Document Analyzer", version="0.1.0")

    if RequestIDMiddleware is not None:
        app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- meta/health ---
    @app.get("/", tags=["meta"])
    def root():
        return {"status": "ok", "service": "Financial Document Analyzer"}

    @app.get("/healthz", tags=["meta"])
    def healthz():
        return {"status": "ok"}

    if documents_router:
        app.include_router(documents_router, prefix="/documents", tags=["documents"])
    if analyses_router:
        app.include_router(analyses_router, prefix="/analyses", tags=["analyses"])
    if auth_router:
        app.include_router(auth_router, prefix="/auth", tags=["auth"])
    if crew_router:
        # CrewAI endpoints (support both /crew/* and /crewai/* for compatibility)
        app.include_router(crew_router, prefix="/crew", tags=["CrewAI"])
        app.include_router(crew_router, prefix="/crewai", tags=["CrewAI"])
    if admin_router:
        app.include_router(admin_router, prefix="/admin", tags=["Admin"])

    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api.app:create_app", factory=True, host="127.0.0.1", port=8000, log_level="info")
