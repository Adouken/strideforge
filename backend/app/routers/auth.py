"""Authentication endpoints for Web UI session login/logout."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status

from ..auth import (
    check_login_rate_limit,
    clear_login_failures,
    clear_session_cookie,
    is_request_authenticated,
    record_login_failure,
    set_session_cookie,
    verify_passphrase,
)
from ..schemas import AuthStatusResponse, LoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return fwd or (request.client.host if request.client else "unknown")


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(request: Request) -> AuthStatusResponse:
    return AuthStatusResponse(authenticated=is_request_authenticated(request))


@router.post("/login", response_model=AuthStatusResponse)
def login(payload: LoginRequest, request: Request, response: Response) -> AuthStatusResponse:
    client_ip = _client_ip(request)
    check_login_rate_limit(client_ip)
    if not verify_passphrase(payload.passphrase):
        record_login_failure(client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid passphrase",
        )
    clear_login_failures(client_ip)
    set_session_cookie(response, request)
    return AuthStatusResponse(authenticated=True)


@router.post("/logout", response_model=AuthStatusResponse)
def logout(response: Response) -> AuthStatusResponse:
    clear_session_cookie(response)
    return AuthStatusResponse(authenticated=False)
