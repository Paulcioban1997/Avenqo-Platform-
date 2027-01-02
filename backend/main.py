from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import PlainTextResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.api.router import api_router
from backend.app.config.settings import get_settings
from backend.app.core.exception_handlers import register_exception_handlers
from backend.app.core.logging import configure_logging
from backend.app.database import create_database_tables
from backend.app.middlewares.request_id import RequestIDMiddleware
from backend.app.middlewares.security_headers import SecurityHeadersMiddleware
from backend.app.services.artifact_storage_health import artifact_storage_health


FIRST_PARTY_WEB_ORIGINS = {
    "https://avenqo.ca",
    "https://www.avenqo.ca",
}
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prépare les ressources persistantes de l'application."""

    settings = get_settings()
    from backend.app.core.runtime_limits import apply_http_sync_thread_limit, effective_http_sync_thread_limit

    thread_limit = effective_http_sync_thread_limit(
        settings.http_sync_thread_limit,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        database_url=settings.database_url,
    )
    apply_http_sync_thread_limit(thread_limit)
    storage_status = artifact_storage_health.check(Path(settings.artifact_root))
    if storage_status.status != "ok":
        logger.error("Application starting with degraded artifact storage")
    is_production = settings.environment.lower() in {"production", "prod"}
    skip_create_all = os.getenv("AVENQO_SKIP_CREATE_ALL", "").strip().lower() in {"1", "true", "yes"}
    if not is_production and not skip_create_all:
        # Dev/test uniquement : filet de sécurité pratique. En production, le
        # schéma doit être géré exclusivement par `alembic upgrade head`
        # exécuté comme étape de déploiement explicite — voir
        # docs/production-deployment.md § Migrations.
        create_database_tables()
    import asyncio
    task=None;backup_task=None;reconciliation_task=None;health_probe_task=None;stop=asyncio.Event()
    if settings.voice_commercial_enabled and settings.voice_provisioning_worker_enabled:
        from backend.app.services.voice_provisioning_worker import loop
        task=asyncio.create_task(loop(settings,stop))
    if getattr(settings, "backup_scheduled_enabled", False):
        from backend.app.services.scheduled_backup_worker import backup_loop
        backup_task=asyncio.create_task(backup_loop(settings,stop))
    if settings.platform_reconciliation_enabled:
        if settings.environment.lower() != "sandbox":
            raise RuntimeError("Platform reconciliation worker is restricted to Sandbox")
        from backend.app.services.platform_reconciliation_worker import reconciliation_loop
        reconciliation_task=asyncio.create_task(reconciliation_loop(settings,stop))
    if settings.platform_health_probe_enabled:
        from backend.app.database.session import SessionLocal
        from backend.app.services.platform_health_monitor import health_probe_loop
        health_probe_task=asyncio.create_task(health_probe_loop(settings,stop,SessionLocal))
    market_stream_enabled = settings.environment.lower() in {"sandbox", "development", "dev"}
    if market_stream_enabled:
        from backend.app.services.market_stream import start_market_stream
        try:
            start_market_stream()
        except Exception:
            logging.getLogger(__name__).exception("Market stream could not start; backend continues without it")
    try:
        yield
    finally:
        if market_stream_enabled:
            from backend.app.services.market_stream import stop_market_stream
            try:
                await asyncio.to_thread(stop_market_stream)
            except Exception:
                logging.getLogger(__name__).exception("Market stream stop failed")
        stop.set()
        if task:
            try:await asyncio.wait_for(task,timeout=20)
            except asyncio.TimeoutError:task.cancel()
        if backup_task:
            try:await asyncio.wait_for(backup_task,timeout=10)
            except (asyncio.TimeoutError, asyncio.CancelledError):backup_task.cancel()
        if health_probe_task:
            try:await asyncio.wait_for(health_probe_task,timeout=10)
            except (asyncio.TimeoutError, asyncio.CancelledError):health_probe_task.cancel()
        if reconciliation_task:
            try:await asyncio.wait_for(reconciliation_task,timeout=20)
            except (asyncio.TimeoutError, asyncio.CancelledError):reconciliation_task.cancel()


def create_application() -> FastAPI:
    """Crée et configure l'instance de l'application FastAPI."""
    settings = get_settings()
    configure_logging(settings.log_level)
    is_production = settings.environment.lower() in {"production", "prod"}

    app = FastAPI(
        title=settings.app_title,
        description=settings.app_description,
        version=settings.app_version,
        lifespan=lifespan,
        swagger_ui_parameters={"persistAuthorization": True},
        # En production, aucun endpoint de debug/documentation interactif n'est exposé
        # publiquement (voir docs/production-deployment.md § Production config).
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )

    # CORS : en développement, Flutter Web choisit un port localhost aléatoire à
    # chaque lancement — on autorise donc localhost/127.0.0.1 sur n'importe quel
    # port via une regex. Les environnements non-production (ex. sandbox/staging)
    # doivent aussi pouvoir déclarer explicitement des origines distantes via
    # CORS_ORIGINS. En production, on conserve CORS_ORIGINS mais on ajoute
    # systématiquement les deux origines first-party Avenqo.
    cors_kwargs: dict[str, Any] = {
        "allow_credentials": True,
        "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        "allow_headers": [
            "Authorization",
            "Content-Type",
            "Accept-Language",
            "X-Request-ID",
            "Stripe-Signature",
            "X-Requested-With",
            "X-CSRF-Token",
        ],
        "expose_headers": [
            "Content-Disposition",
            "Content-Type",
            "Content-Length",
            "X-Request-ID",
        ],
    }
    if is_production:
        cors_kwargs["allow_origins"] = sorted(set(settings.cors_origins) | FIRST_PARTY_WEB_ORIGINS)
    else:
        cors_kwargs["allow_origins"] = settings.cors_origins
        cors_kwargs["allow_origin_regex"] = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    app.add_middleware(CORSMiddleware, **cors_kwargs)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(SecurityHeadersMiddleware, force_https=is_production)
    app.add_middleware(RequestIDMiddleware)

    register_exception_handlers(app)
    from backend.app.routers.health import router as health_router
    from backend.app.routers.security_admin import router as security_admin_router
    app.include_router(health_router)
    app.include_router(security_admin_router, prefix="/api/v1")
    app.include_router(api_router)

    @app.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
    async def robots_txt() -> PlainTextResponse:
        # This host is an API, not a public website. Publish only crawl policy.
        return PlainTextResponse(
            "User-agent: *\nDisallow: /\n",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/", tags=["root"])
    async def root() -> dict[str, str]:
        return {
            "application": settings.app_name,
            "status": "online",
            "version": settings.app_version,
            "documentation": "/docs" if not is_production else "unavailable",
        }

    return app


app = create_application()
