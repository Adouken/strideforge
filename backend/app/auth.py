"""Authentication helpers for Bearer/X-API-Key tokens and HttpOnly session cookies."""

from __future__ import annotations

import hmac
import time
from typing import Optional

from fastapi import HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import get_settings

SESSION_COOKIE_NAME = "strideforge_session"
SESSION_MAX_AGE_SECONDS = 30 * 24 * 60 * 60  # 30 days
_LOGIN_MAX_FAILURES = 5
_LOGIN_WINDOW_SECONDS = 300
_FAILED_LOGINS_BY_IP: dict[str, list[float]] = {}


def reset_login_rate_limits() -> None:
    """Reset in-memory failed login counters (for tests)."""
    _FAILED_LOGINS_BY_IP.clear()


def _prune_attempts(client_ip: str, now: float) -> list[float]:
    cutoff = now - _LOGIN_WINDOW_SECONDS
    attempts = [t for t in _FAILED_LOGINS_BY_IP.get(client_ip, []) if t >= cutoff]
    if attempts:
        _FAILED_LOGINS_BY_IP[client_ip] = attempts
    else:
        _FAILED_LOGINS_BY_IP.pop(client_ip, None)
    return attempts


def check_login_rate_limit(client_ip: str) -> None:
    """Reject login attempts with HTTP 429 after repeated failures."""
    attempts = _prune_attempts(client_ip, time.monotonic())
    if len(attempts) >= _LOGIN_MAX_FAILURES:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed passphrase attempts. Wait 5 minutes before retrying.",
        )


def record_login_failure(client_ip: str) -> None:
    now = time.monotonic()
    attempts = _prune_attempts(client_ip, now)
    attempts.append(now)
    _FAILED_LOGINS_BY_IP[client_ip] = attempts


def clear_login_failures(client_ip: str) -> None:
    _FAILED_LOGINS_BY_IP.pop(client_ip, None)


def _serializer() -> URLSafeTimedSerializer:
    settings = get_settings()
    return URLSafeTimedSerializer(settings.session_secret, salt="strideforge-web-session")


def verify_passphrase(candidate: str) -> bool:
    """Timing-safe comparison against configured APP_PASSPHRASE."""
    expected = get_settings().app_passphrase
    return bool(expected) and hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def verify_api_token(candidate: str) -> bool:
    """Timing-safe comparison against configured API_TOKEN."""
    expected = get_settings().api_token
    return bool(expected) and hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def create_session_cookie_value() -> str:
    """Return a signed session token for web UI authentication."""
    return _serializer().dumps({"authenticated": True})


def verify_session_cookie(token: Optional[str]) -> bool:
    """Validate signed session cookie within max age."""
    if not token:
        return False
    try:
        payload = _serializer().loads(token, max_age=SESSION_MAX_AGE_SECONDS)
        return bool(isinstance(payload, dict) and payload.get("authenticated") is True)
    except (BadSignature, SignatureExpired):
        return False


def set_session_cookie(response: Response, request: Request) -> None:
    """Set signed HttpOnly session cookie on the response."""
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_cookie_value(),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    """Remove session cookie on logout."""
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def is_request_authenticated(request: Request) -> bool:
    """Check Bearer token, X-API-Key header, or valid session cookie."""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if verify_api_token(token):
            return True

    x_api_key = request.headers.get("x-api-key", "").strip()
    if x_api_key and verify_api_token(x_api_key):
        return True

    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if verify_session_cookie(session_cookie):
        return True

    return False


def require_auth(request: Request) -> None:
    """FastAPI dependency protecting API endpoints."""
    if not is_request_authenticated(request):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
