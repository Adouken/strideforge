"""Runtime configuration for StrideForge backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_BACKEND_ROOT / ".env", override=False)

APP_VERSION = "1.0.0"


def get_build_info() -> dict[str, str]:
    """Return runtime app version and short Git SHA for API & UI cache busting."""
    version = os.environ.get("STRIDEFORGE_VERSION", APP_VERSION).strip() or APP_VERSION
    raw_sha = os.environ.get("STRIDEFORGE_GIT_SHA", "dev").strip() or "dev"
    git_sha = raw_sha[:7]
    return {
        "version": version,
        "git_sha": git_sha,
        "label": f"v{version} ({git_sha})",
        "asset_v": f"{version}-{git_sha}",
    }


@dataclass(frozen=True)
class Settings:
    """Immutable snapshot of current environment configuration."""

    app_passphrase: str
    api_token: str
    session_secret: str
    health_encryption_key: str
    data_dir: Path
    port: int
    tz: str
    intervals_athlete_id: str
    intervals_api_key: str
    ai_provider: str
    gemini_api_key: str
    openai_api_key: str
    ai_model: str

    @property
    def db_path(self) -> Path:
        return self.data_dir / "strideforge.db"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def vault_salt_path(self) -> Path:
        return self.data_dir / ".vault_salt"

    @property
    def using_dedicated_encryption_key(self) -> bool:
        return bool(self.health_encryption_key)

    @property
    def effective_encryption_secret(self) -> str:
        return self.health_encryption_key or self.app_passphrase

    @property
    def ai_enabled(self) -> bool:
        if self.ai_provider == "openai":
            return bool(self.openai_api_key)
        return bool(self.gemini_api_key or self.openai_api_key)


def get_settings() -> Settings:
    """Read configuration dynamically from environment variables."""
    raw_data_dir = os.environ.get("DATA_DIR", "").strip()
    if raw_data_dir:
        data_dir = Path(raw_data_dir).expanduser().resolve()
    else:
        data_dir = (_PROJECT_ROOT / "data").resolve()

    passphrase = os.environ.get("APP_PASSPHRASE", "strideforge-dev")
    api_token = os.environ.get("API_TOKEN", "strideforge-dev-token")
    session_secret = os.environ.get("SESSION_SECRET", "strideforge-dev-session-secret")
    health_encryption_key = os.environ.get("HEALTH_ENCRYPTION_KEY", "").strip()
    port = int(os.environ.get("PORT", "8090"))
    tz = os.environ.get("TZ", "Europe/London")

    intervals_athlete_id = os.environ.get("INTERVALS_ATHLETE_ID", "0").strip() or "0"
    intervals_api_key = os.environ.get("INTERVALS_API_KEY", "").strip()

    ai_provider = (os.environ.get("AI_PROVIDER", "gemini").strip() or "gemini").lower()
    if ai_provider not in {"gemini", "openai"}:
        ai_provider = "gemini"

    return Settings(
        app_passphrase=passphrase,
        api_token=api_token,
        session_secret=session_secret,
        health_encryption_key=health_encryption_key,
        data_dir=data_dir,
        port=port,
        tz=tz,
        intervals_athlete_id=intervals_athlete_id,
        intervals_api_key=intervals_api_key,
        ai_provider=ai_provider,
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        openai_api_key=os.environ.get("OPENAI_API_KEY", "").strip(),
        ai_model=os.environ.get("AI_MODEL", "").strip(),
    )
