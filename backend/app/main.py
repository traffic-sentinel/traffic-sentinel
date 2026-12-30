"""Application entry point:  uvicorn backend.app.main:app"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import ROOT, get_settings
from .database import session_factory
from .routers import council, login, platform, public, ussd
from .security import SECURITY_HEADERS
from .seed import seed_areas
from .sync.runner import BackgroundSync

log = logging.getLogger("traffic_sentinel")


def migrate() -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    command.upgrade(config, "head")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    migrate()
    seed_areas(session_factory())
    sync = BackgroundSync() if get_settings().background_sync else None
    if sync:
        sync.start()
    yield
    if sync:
        sync.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    docs = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.production else {}
    app = FastAPI(title="Traffic Sentinel", version=__version__, lifespan=lifespan, **docs)
    app.add_middleware(CORSMiddleware, allow_origins=settings.origins,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"],
                       allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or int(size) > settings.max_upload_bytes + 10_000:
            response = JSONResponse({"detail": "Request too large."}, 413)
        elif request.method in ("POST", "PATCH") and "content-length" not in request.headers:
            response = JSONResponse({"detail": "Content-Length is required."}, 411)
        else:
            response = await call_next(request)
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.update(SECURITY_HEADERS)
        if settings.production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if "authorization" in request.headers:
            response.headers["Cache-Control"] = "no-store"
        return response

    for router in (public.router, login.router, council.router, platform.router, ussd.router):
        app.include_router(router, prefix="/api/v1")
    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="site")
    return app


app = create_app()
