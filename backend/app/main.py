"""FastAPI entrypoint for StrideForge API and Companion Web UI."""

from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .config import get_build_info
from .database import backup_database, get_session_factory, init_db
from .engines.intervals_icu import pull_from_intervals
from .models import AthleteProfile
from .routers import activities, adaptations, auth, dashboard, integrations, plans

logger = logging.getLogger(__name__)

_WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_NO_CACHE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}
_NO_CACHE_PATHS = {"/", "/styles.css", "/sw.js", "/manifest.json"}


async def run_auto_pull_if_due() -> bool:
    """Pull recent Intervals.icu activities/wellness when the configured interval has elapsed."""
    factory = get_session_factory()
    with factory() as db:
        profile = db.get(AthleteProfile, "default")
        if not profile or not profile.intervals_api_key.strip():
            return False
        interval_min = int(getattr(profile, "intervals_auto_pull_minutes", 60) or 0)
        if interval_min <= 0:
            return False

        due = True
        if profile.last_intervals_sync_at:
            try:
                last_dt = datetime.fromisoformat(profile.last_intervals_sync_at.replace("Z", "+00:00"))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                due = (datetime.now(timezone.utc) - last_dt).total_seconds() >= interval_min * 60
            except ValueError:
                due = True
        if not due:
            return False

        await pull_from_intervals(db, profile, lookback_days=14)
        return True


async def _intervals_auto_pull_loop() -> None:
    """Periodically pull completed workouts & wellness metrics from Intervals.icu."""
    await asyncio.sleep(60)
    while True:
        try:
            await run_auto_pull_if_due()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Background Intervals.icu auto-pull skipped/failed: %s", exc)
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    backup_database()
    bg_task: asyncio.Task[None] | None = None
    if os.environ.get("DISABLE_BACKGROUND_SYNC", "").strip().lower() not in {"1", "true", "yes"}:
        bg_task = asyncio.create_task(_intervals_auto_pull_loop())
    try:
        yield
    finally:
        if bg_task is not None:
            bg_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await bg_task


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
