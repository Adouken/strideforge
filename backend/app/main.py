"""FastAPI entrypoint for StrideForge API and Companion Web UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .config import get_build_info
from .database import backup_database, init_db
from .routers import activities, adaptations, auth, dashboard, integrations, plans

_WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}
_NO_CACHE_PATHS = {"/", "/styles.css", "/sw.js", "/manifest.json"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    backup_database()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="StrideForge API",
        version="1.0.0",
        description="Self-hosted adaptive running coach & Apple Watch companion.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def no_cache_web_shell(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path in _NO_CACHE_PATHS or path.startswith("/js/"):
            for k, v in _NO_CACHE_HEADERS.items():
                response.headers[k] = v
        return response

    app.include_router(auth.router)
    app.include_router(dashboard.router)
    app.include_router(plans.router)
    app.include_router(activities.router)
    app.include_router(adaptations.router)
    app.include_router(integrations.router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "strideforge", **get_build_info()}

    @app.get("/api/v1/version")
    def version_info() -> dict[str, str]:
        return get_build_info()

    if _WEB_DIR.exists():
        app.mount("/js", StaticFiles(directory=str(_WEB_DIR / "js")), name="web-js")

        @app.get("/styles.css")
        def web_css():
            return FileResponse(_WEB_DIR / "styles.css", media_type="text/css", headers=_NO_CACHE_HEADERS)

        @app.get("/manifest.json")
        def web_manifest():
            return FileResponse(
                _WEB_DIR / "manifest.json", media_type="application/manifest+json", headers=_NO_CACHE_HEADERS
            )

        @app.get("/sw.js")
        def web_sw():
            return FileResponse(_WEB_DIR / "sw.js", media_type="application/javascript", headers=_NO_CACHE_HEADERS)

        @app.get("/icon.svg")
        def web_icon():
            return FileResponse(_WEB_DIR / "icon.svg", media_type="image/svg+xml")

        @app.get("/apple-touch-icon.png")
        def web_apple_touch_icon():
            return FileResponse(_WEB_DIR / "apple-touch-icon.png", media_type="image/png")

        @app.get("/icon-192.png")
        def web_icon_192():
            return FileResponse(_WEB_DIR / "icon-192.png", media_type="image/png")

        @app.get("/icon-512.png")
        def web_icon_512():
            return FileResponse(_WEB_DIR / "icon-512.png", media_type="image/png")

        @app.get("/")
        def web_index():
            info = get_build_info()
            html = (_WEB_DIR / "index.html").read_text(encoding="utf-8")
            html = html.replace("__ASSET_V__", info["asset_v"]).replace("__VERSION_LABEL__", info["label"])
            return HTMLResponse(html, headers=_NO_CACHE_HEADERS)

    return app


app = create_app()
