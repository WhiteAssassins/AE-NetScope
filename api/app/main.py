import asyncio
import logging
import sys
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse

from app.api.router import api_router
from app.core.config import settings
from app.core.version import project_version
from app.db.session import SessionLocal
from app.middleware.client_ip import ClientIpMiddleware
from app.middleware.maintenance_mode import maintenance_mode_middleware
from app.middleware.request_limits import RequestSizeLimitMiddleware
from app.middleware.security_headers import security_headers_middleware
from app.services import embedded_mcp, search_indexing
from app.services.data_protection import (
    DataDecryptionError,
    migrate_sensitive_fields_to_primary_key,
)
from app.services.maintenance import (
    purge_expired_records,
    reconcile_interrupted_updates,
    run_periodic_cleanup,
)
from app.services.mfa import migrate_totp_secrets_to_primary_key
from app.services.setup import initial_setup_required

logger = logging.getLogger(__name__)


async def announce_pending_initial_setup() -> None:
    """Print the derived setup token while the first administrator is missing."""
    if not settings.initial_setup_token_is_derived:
        return
    try:
        async with SessionLocal() as session:
            pending = await initial_setup_required(session)
    except Exception as exc:
        logger.warning("Could not check whether initial setup is pending: %s", exc)
        return
    if pending:
        # Printed, not logged: application logging is not configured to show INFO.
        print(
            "AE NetScope initial setup is pending. Enter this one-time setup token on the "
            f"setup screen: {settings.effective_initial_setup_token}",
            file=sys.stderr,
            flush=True,
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    security_errors = settings.runtime_security_errors()
    if security_errors:
        raise RuntimeError("Unsafe runtime configuration: " + " ".join(security_errors))
    if settings.app_env == "production" and not settings.effective_session_cookie_secure:
        logger.warning(
            "SESSION_COOKIE_SECURE is disabled in production. This is supported for "
            "HTTP-only managed deployments, but HTTPS should be enabled whenever available."
        )
    if not settings.backup_encryption_key:
        logger.warning(
            "BACKUP_ENCRYPTION_KEY is not set; backups use a domain-separated key derived "
            "from MFA_ENCRYPTION_KEY or SESSION_SECRET."
        )
    if not settings.data_encryption_key:
        logger.warning(
            "DATA_ENCRYPTION_KEY is not set; sensitive inventory fields use a "
            "domain-separated key derived from MFA_ENCRYPTION_KEY or SESSION_SECRET."
        )
    derived_keys = settings.encryption_keys_derived_from_session_secret
    if derived_keys and settings.app_env not in {"local", "test"}:
        logger.warning(
            "%s fall back to SESSION_SECRET. Changing SESSION_SECRET will make encrypted "
            "data, authenticator secrets and backups unreadable unless the old value is "
            "added to the matching *_DECRYPTION_FALLBACK_KEYS. Set dedicated keys.",
            ", ".join(derived_keys),
        )
    async with SessionLocal() as session:
        await migrate_totp_secrets_to_primary_key(session)
        await migrate_sensitive_fields_to_primary_key(session)
        await session.commit()
    await announce_pending_initial_setup()
    try:
        async with SessionLocal() as session:
            await purge_expired_records(session)
            await reconcile_interrupted_updates(session)
            await session.commit()
    except Exception as exc:
        logger.warning("Database retention cleanup failed: %s", exc.__class__.__name__)
    cleanup_task = asyncio.create_task(run_periodic_cleanup())
    try:
        async with embedded_mcp.run_embedded_mcp(_app):
            yield
    finally:
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup_task


def create_app() -> FastAPI:
    expose_api_docs = settings.app_env in {"local", "test"}
    app = FastAPI(
        title=settings.app_name,
        version=project_version(),
        docs_url="/docs" if expose_api_docs else None,
        openapi_url="/openapi.json" if expose_api_docs else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(embedded_mcp.EmbeddedMcpMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "X-CSRF-Token"],
        expose_headers=["Retry-After"],
        max_age=600,
    )
    app.add_middleware(RequestSizeLimitMiddleware)
    app.middleware("http")(maintenance_mode_middleware)
    app.middleware("http")(security_headers_middleware)
    # Outermost, so the client address is known before any other middleware runs.
    app.add_middleware(ClientIpMiddleware)

    app.include_router(api_router, prefix="/api")

    @app.exception_handler(DataDecryptionError)
    async def protected_data_unavailable(_request, exc: DataDecryptionError) -> JSONResponse:
        # A missing fallback key after a rotation is a configuration problem the
        # administrator can fix, not an unexplained server error.
        logger.error("Protected data could not be decrypted: %s", exc)
        return JSONResponse(
            {
                "detail": {
                    "code": "protected_data_unavailable",
                    "message": (
                        "Protected data cannot be decrypted with the configured keys. Add "
                        "the previous key to DATA_DECRYPTION_FALLBACK_KEYS and restart."
                    ),
                }
            },
            status_code=503,
        )

    @app.get("/robots.txt", include_in_schema=False)
    async def robots_txt() -> PlainTextResponse:
        allowed = await search_indexing.is_search_engine_indexing_allowed()
        directive = "Allow: /" if allowed else "Disallow: /"
        return PlainTextResponse(
            f"User-agent: *\n{directive}\n",
            headers={"Cache-Control": "public, max-age=30"},
        )

    mount_static_web(app)
    return app


def mount_static_web(app: FastAPI) -> None:
    if not settings.app_web_dist_dir:
        return

    static_dir = settings.app_web_dist_dir
    index_file = f"{static_dir.rstrip('/')}/index.html"

    app.mount("/assets", StaticFiles(directory=f"{static_dir.rstrip('/')}/assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    async def spa_fallback(path: str) -> HTMLResponse | JSONResponse:
        # Unknown API and MCP paths are API errors, not pages of the web interface.
        if path == "api" or path.startswith(("api/", "mcp/")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        html = Path(index_file).read_text(encoding="utf-8")
        if await search_indexing.is_search_engine_indexing_allowed():
            html = html.replace(
                'content="noindex, nofollow, noarchive"',
                'content="index, follow"',
                1,
            )
        return HTMLResponse(html)


app = create_app()
