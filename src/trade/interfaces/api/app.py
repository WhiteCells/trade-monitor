"""FastAPI application factory.

The API is read-only: market data, signals, health and (optionally) account
snapshots. Order placement stays in the CLI, behind an explicit confirmation.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from trade import __version__
from trade.application.services.account_service import AccountService
from trade.application.services.c2c_service import C2CService
from trade.application.services.collector_manager import CollectorManager
from trade.application.services.instrument_catalog import InstrumentCatalog
from trade.application.services.market_service import MarketService
from trade.application.services.settings_service import SettingsService
from trade.infrastructure.config import AppConfig
from trade.infrastructure.logging import configure_logging
from trade.infrastructure.okx_client import OkxClient
from trade.interfaces.api.routers import account as account_routes
from trade.interfaces.api.routers import admin as admin_routes
from trade.interfaces.api.routers import c2c as c2c_routes
from trade.interfaces.api.routers import data as data_routes
from trade.interfaces.api.routers import market as market_routes
from trade.interfaces.api.routers import stream as stream_routes
from trade.interfaces.api.routers import system as system_routes

logger = logging.getLogger("trade.api")
PROJECT_ROOT = Path(__file__).resolve().parents[4]


def _resolve_static_dir(static_dir: Path | None) -> Path:
    if static_dir is not None:
        return Path(static_dir)
    return PROJECT_ROOT / "frontend" / "dist"


def create_app(
    config: AppConfig | None = None,
    *,
    start_collector: bool = False,
    static_dir: Path | None = None,
    market: MarketService | None = None,
    account: AccountService | None = None,
    instrument_catalog: InstrumentCatalog | None = None,
    c2c: C2CService | None = None,
) -> FastAPI:
    config = config or AppConfig.load()
    configure_logging(config.logs)
    dist = _resolve_static_dir(static_dir)
    collector = CollectorManager(config, enabled=start_collector)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        logger.info("API starting: data_root=%s collector=%s", config.data.root, start_collector)
        # Apply admin-page overrides before the first collection cycle.
        effective = settings.config
        if (effective.market.instruments, effective.market.bars, effective.data.interval_seconds) != (
                config.market.instruments, config.market.bars, config.data.interval_seconds):
            # SettingsService already built the collector from the stored
            # overrides; rebuild it here with the same, validated snapshot.
            collector.apply(effective)
            market_service.reset_caches(effective)
            application.state.config = effective
            logger.info("runtime overrides applied: %s x %s @ %.1fs", len(effective.instrument_universe()),
                        len(effective.market.bars), effective.data.interval_seconds)
        collector.start()
        try:
            yield
        finally:
            collector.stop()
            logger.info("API stopped")

    application = FastAPI(
        title="Trade Platform API",
        version=__version__,
        description="OKX market data, multi-timeframe analytics and trend signals.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    market_service = market or MarketService(config)
    application.state.config = config
    application.state.market = market_service
    application.state.account = account or AccountService(config)
    application.state.catalog = instrument_catalog or InstrumentCatalog(OkxClient(config.okx))
    application.state.c2c = c2c or C2CService(config.okx)
    application.state.collector = collector
    # Settings owns the effective configuration: it layers admin-page overrides
    # on top of the file configuration and can hot-apply them.
    settings = SettingsService(config, collector=collector, market=market_service)
    application.state.settings = settings
    application.state.market = market_service
    application.state.started_at = time.time()

    if config.server.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(config.server.cors_origins),
            allow_methods=["GET", "OPTIONS"],
            allow_headers=["*"],
            allow_credentials=False,
            max_age=600,
        )

    @application.middleware("http")
    async def observability(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid4().hex[:12]
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled error request_id=%s path=%s", request_id, request.url.path)
            raise
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; font-src 'self' data:"
        )
        if request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if elapsed_ms > 1000:
            logger.warning("slow request request_id=%s path=%s %.0fms",
                           request_id, request.url.path, elapsed_ms)
        return response

    @application.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception("unhandled exception path=%s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "internal server error", "request_id": request_id},
        )

    api_prefix = "/api/v1"
    for router in (system_routes.router, market_routes.router,
                   data_routes.router, account_routes.router, admin_routes.router,
                   stream_routes.router, c2c_routes.router):
        application.include_router(router, prefix=api_prefix)

    assets = dist / "assets"
    if assets.is_dir():
        application.mount("/assets", StaticFiles(directory=assets), name="assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/") or full_path in {"docs", "redoc", "openapi.json"}:
            return JSONResponse(status_code=404, content={"detail": "not found"})
        index = dist / "index.html"
        if not index.is_file():
            return JSONResponse(
                status_code=404,
                content={"detail": "frontend not built; run npm run build in frontend/",
                         "time": datetime.now(UTC).isoformat(timespec="seconds")},
            )
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist.resolve())
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "not found"})
        if full_path and candidate.is_file():
            # 入口 HTML 必须始终协商缓存；否则用户刷新后仍可能拿到旧页面，
            # 继续加载旧的 hashed 资源（表现为旧 UI 框架残留）。
            headers = {"Cache-Control": "no-cache"} if candidate.suffix.lower() == ".html" else None
            return FileResponse(candidate, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    logger.info("static frontend: %s (%s)", dist, "present" if (dist / "index.html").is_file() else "not built")
    return application


def app_factory() -> FastAPI:
    """Uvicorn factory entry point used by process managers."""
    return create_app(start_collector=True)
