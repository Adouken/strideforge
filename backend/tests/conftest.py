"""Pytest configuration and isolated SQLite/FastAPI fixtures for StrideForge."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import reset_login_rate_limits  # noqa: E402
from app.database import dispose_engines, get_session_factory, init_db  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("APP_PASSPHRASE", "stride-test-pass")
    monkeypatch.setenv("API_TOKEN", "stride-test-token")
    monkeypatch.setenv("SESSION_SECRET", "stride-test-session-secret")
    monkeypatch.setenv("HEALTH_ENCRYPTION_KEY", "stride-test-vault-key-32")
    monkeypatch.setenv("DISABLE_BACKGROUND_SYNC", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")

    reset_login_rate_limits()
    dispose_engines()
    init_db()
    app = create_app()
    with TestClient(app) as tc:
        yield tc
    dispose_engines()
    reset_login_rate_limits()


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer stride-test-token"}


@pytest.fixture()
def x_api_headers() -> dict[str, str]:
    return {"X-API-Key": "stride-test-token"}


@pytest.fixture()
def db_session(client):
    factory = get_session_factory()
    with factory() as session:
        yield session
