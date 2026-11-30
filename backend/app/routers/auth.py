"""Authentication endpoints for Web UI session login/logout."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status

from ..auth import (
    clear_session_cookie,
    is_request_authenticated,
    set_session_cookie,
    verify_passphrase,
)
from ..schemas import AuthStatusResponse, LoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(request: Request) -> AuthStatusResponse:
    return AuthStatusResponse(authenticated=is_request_authenticated(request))


@router.post("/login", response_model=AuthStatusResponse)
def login(payload: LoginRequest, request: Request, response: Response) -> AuthStatusResponse:
    if not verify_passphrase(payload.passphrase):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid passphrase",
        )
    set_session_cookie(response, request)
    return AuthStatusResponse(authenticated=True)


@router.post("/logout", response_model=AuthStatusResponse)
def logout(response: Response) -> AuthStatusResponse:
    clear_session_cookie(response)
    return AuthStatusResponse(authenticated=False)
