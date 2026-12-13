from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """Admin authentication credentials payload."""

    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class TokenResponse(BaseModel):
    """Issued bearer access token response (never returns secrets or passwords)."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(..., ge=1)
    expires_at: datetime
    username: str


class LogoutResponse(BaseModel):
    """Confirmation of access token revocation."""

    status: Literal["logged_out"] = "logged_out"
    message: str


class AdminUserResponse(BaseModel):
    """Current authenticated administrator identity."""

    username: str
    role: Literal["admin"] = "admin"
    authenticated: bool = True
