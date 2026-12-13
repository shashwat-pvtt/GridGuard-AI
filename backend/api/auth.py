from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.core.config import get_settings
from backend.core.security import (
    LOGIN_RATE_LIMITER,
    TOKEN_REVOCATION_STORE,
    AuthenticatedAdmin,
    create_access_token,
    get_client_identifier,
    require_admin,
    verify_admin_credentials,
)
from backend.schemas.auth import (
    AdminUserResponse,
    LoginRequest,
    LogoutResponse,
    TokenResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Admin login",
    description="Authenticate the configured single-admin account and issue a signed, expiring JWT access token.",
)
def login(payload: LoginRequest, request: Request) -> TokenResponse:
    settings = get_settings()
    if not settings.admin_credentials_configured or not settings.jwt_secret_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Administrator authentication is not configured.",
        )

    client_key = get_client_identifier(request)
    allowed, retry_after = LOGIN_RATE_LIMITER.check_allowed(
        client_key,
        max_attempts=settings.login_rate_limit_max_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    if not verify_admin_credentials(payload.username, payload.password, settings=settings):
        LOGIN_RATE_LIMITER.record_failure(
            client_key,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    LOGIN_RATE_LIMITER.reset(client_key)
    token, expires_in, expires_at = create_access_token(
        subject=settings.admin_username,
        settings=settings,
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        expires_at=expires_at,
        username=settings.admin_username,
    )


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Admin logout",
    description="Revoke the active JWT access token so it can no longer be used.",
)
def logout(admin: AuthenticatedAdmin = Depends(require_admin)) -> LogoutResponse:
    TOKEN_REVOCATION_STORE.revoke(admin.token_id, float(admin.expires_at))
    return LogoutResponse(
        status="logged_out",
        message="Session token revoked.",
    )


@router.get(
    "/me",
    response_model=AdminUserResponse,
    summary="Current authenticated admin",
    description="Return the authenticated administrator identity.",
)
def get_current_admin(
    admin: AuthenticatedAdmin = Depends(require_admin),
) -> AdminUserResponse:
    return AdminUserResponse(
        username=admin.username,
        role="admin",
        authenticated=True,
    )
