"""FastAPI application factory.

Owner: api segment.
This module wires the HTTP layer only.
No business logic — all domain work is delegated to segment services.

Route groups:
    /health                — liveness + readiness probes
    /dashboard             — static dashboard shell (wave 3 UI)
    /dashboard/css/        — dashboard stylesheets
    /dashboard/js/         — dashboard scripts
    /static/               — other static assets
    /api/v1/market         — quote, OHLCV
    /api/v1/thesis         — thesis CRUD + review
    /api/v1/watchlist      — watchlist management
    /api/v1/briefing       — on-demand brief generation
    /api/v1/readmodel      — dashboard, thesis timeline (wave 3)
    /api/v1/decisions      — log, list, evaluate, replay trade decisions
    /api/v1/lessons        — list persisted AI lessons from Decision Replay loop
    /api/v1/memory         — investor memory snapshot + pattern refresh (wave 9b)
    /api/v1/portfolio      — buy/sell quick-trade actions (wave 11)
    /api/v1/today-loop     — daily investor intelligence summary (single-call loop)
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from src.api.auth import is_authenticated, require_api_access
from src.api.auth import router as auth_router
from src.api.errors import unhandled_exception_handler
from src.api.observability import request_context_middleware
from src.api.routes.board import router as board_router
from src.api.routes.briefing import router as briefing_router
from src.api.routes.decisions import router as decisions_router
from src.api.routes.derivatives import router as derivatives_router
from src.api.routes.health import router as health_router
from src.api.routes.market import router as market_router
from src.api.routes.memory import router as memory_router
from src.api.routes.plans import router as plans_router
from src.api.routes.portfolio import router as portfolio_router
from src.api.routes.pretrade import router as pretrade_router
from src.api.routes.readmodel import router as readmodel_router
from src.api.routes.rrg import router as rrg_router
from src.api.routes.thesis import router as thesis_router
from src.api.routes.today_loop import router as today_loop_router
from src.api.routes.v2_screens import router as v2_screens_router
from src.api.routes.v2_shell import router as v2_shell_router
from src.api.routes.watchlist import router as watchlist_router
from src.api.security_headers import (
    build_csp,
    inline_script_hashes,
    make_security_headers_middleware,
)
from src.platform.bootstrap import bootstrap, shutdown
from src.platform.config import settings
from src.platform.logging import get_logger

logger = get_logger(__name__)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_DASHBOARD_DIR = _STATIC_DIR / "dashboard"
_DASHBOARD_HTML = _DASHBOARD_DIR / "index.html"
_LOGIN_HTML = _DASHBOARD_DIR / "login.html"
_APP_DIR = _STATIC_DIR / "app"
_APP_HTML = _APP_DIR / "index.html"

# Inline SVG favicon — no file needed, no 404.
_FAVICON_SVG = (
    b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
    b"<text y='.9em' font-size='90'>\xf0\x9f\x93\x88</text></svg>"
)

# Cache-Control values
# - HTML entry point: no-store so Cloudflare/browser always fetches fresh.
#   This is the anchor of the cache busting strategy: when index.html is fresh,
#   the JS/CSS ?v= query strings change per deploy, forcing sub-resource refetch.
# - JS / CSS: no-cache + must-revalidate — browser revalidates every request
#   via ETag/Last-Modified. 304 if unchanged (no body sent).
# - Everything else (images, fonts): 10-minute cache — safe default.
_CACHE_NO_STORE = "no-store, no-cache, must-revalidate"
_CACHE_MUST_REVALIDATE = "no-cache, must-revalidate"
_CACHE_SHORT = "public, max-age=600"


class _CacheBustedStaticFiles(StaticFiles):
    """StaticFiles with explicit Cache-Control headers.

    - JS / CSS / HTML: ``no-cache, must-revalidate`` — browser revalidates
      every request via ETag/Last-Modified. If unchanged, server returns 304.
      This ensures stale JS/CSS/HTML is never served after a deploy.
    - Everything else: 10-minute cache — safe default for images/fonts.
    """

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        async def _send_with_cache_header(message: Any) -> None:
            if message["type"] == "http.response.start":
                path: str = scope.get("path", "")
                if path.endswith((".js", ".css", ".html")):
                    cache_value = _CACHE_MUST_REVALIDATE.encode()
                else:
                    cache_value = _CACHE_SHORT.encode()
                headers = list(message.get("headers", []))
                headers = [(k, v) for k, v in headers if k.lower() != b"cache-control"]
                headers.append((b"cache-control", cache_value))
                message = {**message, "headers": headers}
            await send(message)

        await super().__call__(scope, receive, _send_with_cache_header)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Run startup/shutdown logic around the app lifetime."""
    await bootstrap()
    logger.info("api.startup", env=settings.environment)
    try:
        yield
    finally:
        await shutdown()
        logger.info("api.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="stock-agent",
        version="0.1.0",
        description="AI-native stock analysis platform for HOSE, HNX, UPCoM.",
        docs_url="/docs" if settings.environment != "production" else None,
        openapi_url="/openapi.json" if settings.environment != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
        # Disable automatic trailing-slash redirect so POST/PUT/PATCH requests
        # with a body are never silently redirected (307 drops the body in most clients).
        redirect_slashes=False,
    )

    csp = build_csp(inline_script_hashes(_DASHBOARD_HTML, _LOGIN_HTML, _APP_HTML))
    app.middleware("http")(make_security_headers_middleware(csp))
    app.middleware("http")(request_context_middleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Favicon — inline SVG, never 404.
    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        return Response(
            content=_FAVICON_SVG,
            media_type="image/svg+xml",
            headers={"cache-control": "public, max-age=86400"},
        )

    # Mount generic static assets (non-dashboard).
    if _STATIC_DIR.exists():
        app.mount("/static", _CacheBustedStaticFiles(directory=_STATIC_DIR), name="static")

    # Serve dashboard HTML with no-store cache header so index.html is always
    # fresh. This explicit route is registered BEFORE the /dashboard asset mount
    # so FastAPI matches it first for the exact path GET /dashboard.
    # New UI (design-system/stock-agent, Giai đoạn 2+). Runs alongside /dashboard until
    # every screen has migrated; same login cookie.
    @app.get("/app", include_in_schema=False, response_model=None)
    async def serve_app(request: Request) -> FileResponse | RedirectResponse:
        if not is_authenticated(request):
            return RedirectResponse("/dashboard/login", status_code=303)
        return FileResponse(_APP_HTML, headers={"cache-control": _CACHE_NO_STORE})

    if _APP_DIR.exists():
        app.mount(
            "/app", _CacheBustedStaticFiles(directory=_APP_DIR, html=False), name="app-assets"
        )

    @app.get("/dashboard/login", include_in_schema=False)
    async def serve_login() -> FileResponse:
        return FileResponse(_LOGIN_HTML, headers={"cache-control": _CACHE_NO_STORE})

    @app.get("/dashboard", include_in_schema=False, response_model=None)
    async def serve_dashboard(request: Request) -> FileResponse | RedirectResponse:
        """Serve static dashboard shell with no-store cache header.

        no-store prevents Cloudflare and the browser from caching index.html.
        This is the anchor: fresh HTML means the browser sees updated JS ?v= URLs
        on every deploy, so stale sub-resources are never silently reused.

        HTML is at src/api/static/dashboard/index.html.
        CSS/JS sub-resources are served by the /dashboard StaticFiles mount below.
        API data is fetched client-side from /api/v1/readmodel/dashboard/{user_id}/...
        """
        if not is_authenticated(request):
            return RedirectResponse("/dashboard/login", status_code=303)
        return FileResponse(
            _DASHBOARD_HTML,
            headers={"cache-control": _CACHE_NO_STORE},
        )

    # Mount dashboard assets at /dashboard so that relative paths in index.html
    # (css/variables.css, js/main.js, …) resolve correctly.
    #
    # Why html=False: the explicit @app.get("/dashboard") route above owns
    # index.html serving (with no-store). html=False prevents StaticFiles from
    # intercepting GET /dashboard and serving the file with the wrong cache header.
    #
    # Mount order: registered AFTER the explicit route. FastAPI's router checks
    # exact routes before mounts, so GET /dashboard → FileResponse (no-store);
    # GET /dashboard/css/variables.css → StaticFiles (must-revalidate).
    if _DASHBOARD_DIR.exists():
        app.mount(
            "/dashboard",
            _CacheBustedStaticFiles(directory=_DASHBOARD_DIR, html=False),
            name="dashboard-assets",
        )

    # Register API routers — order matters for OpenAPI grouping
    app.include_router(health_router)
    app.include_router(auth_router)
    protected = [Depends(require_api_access)]
    app.include_router(market_router, prefix="/api/v1", dependencies=protected)
    app.include_router(
        board_router, prefix="/api/v1", dependencies=protected
    )  # Danh mục & Watchlist + tiền lệ
    app.include_router(plans_router, prefix="/api/v1", dependencies=protected)  # Kế hoạch nắm giữ
    app.include_router(thesis_router, prefix="/api/v1", dependencies=protected)
    app.include_router(watchlist_router, prefix="/api/v1", dependencies=protected)
    app.include_router(briefing_router, prefix="/api/v1", dependencies=protected)
    app.include_router(readmodel_router, prefix="/api/v1", dependencies=protected)
    app.include_router(decisions_router, prefix="/api/v1", dependencies=protected)
    app.include_router(memory_router, prefix="/api/v1", dependencies=protected)  # Wave 9b
    app.include_router(
        portfolio_router, prefix="/api/v1", dependencies=protected
    )  # Wave 11 — Quick Trade
    app.include_router(
        today_loop_router, prefix="/api/v1", dependencies=protected
    )  # Daily investor loop
    app.include_router(rrg_router, prefix="/api/v1", dependencies=protected)  # RRG chart
    app.include_router(
        pretrade_router, prefix="/api/v1", dependencies=protected
    )  # P1b — kiểm tra AI trước lệnh
    app.include_router(derivatives_router, prefix="/api/v1", dependencies=protected)  # HĐTL VN30

    # /api/v2 — screen-level reads for the new UI (/app); envelope + error contract in dto/v2.
    app.include_router(v2_shell_router, prefix="/api/v2", dependencies=protected)
    app.include_router(v2_screens_router, prefix="/api/v2", dependencies=protected)

    app.add_exception_handler(Exception, unhandled_exception_handler)

    return app


# ASGI entry point: uvicorn src.api.app:app
app = create_app()
