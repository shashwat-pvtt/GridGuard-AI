from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.core.config import AppSettings, get_settings

_bearer_scheme = HTTPBearer(auto_error=False)


class TokenVerificationError(Exception):
    """Raised when an access token is invalid, expired, or revoked."""

    def __init__(self, detail: str, *, status_code: int = status.HTTP_401_UNAUTHORIZED) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True)
class AuthenticatedAdmin:
    """Verified single-admin principal extracted from an access token."""

    username: str
    role: str
    token_id: str
    issued_at: int
    expires_at: int


class TokenRevocationStore:
    """Thread-safe in-memory JTI denylist for revocable JWT logout sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revoked_expiries: dict[str, float] = {}

    def revoke(self, jti: str, expires_at: float) -> None:
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            if expires_at > now:
                self._revoked_expiries[jti] = expires_at

    def is_revoked(self, jti: str) -> bool:
        now = time.time()
        with self._lock:
            self._prune_locked(now)
            expiry = self._revoked_expiries.get(jti)
            return expiry is not None and expiry > now

    def clear(self) -> None:
        with self._lock:
            self._revoked_expiries.clear()

    def _prune_locked(self, now: float) -> None:
        expired = [key for key, exp in self._revoked_expiries.items() if exp <= now]
        for key in expired:
            del self._revoked_expiries[key]


class LoginRateLimiter:
    """Sliding-window in-memory rate limiter for failed login attempts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def check_allowed(
        self,
        key: str,
        *,
        max_attempts: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for the given client key."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._attempts[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            return True, 0

    def record_failure(self, key: str, *, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._attempts[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            bucket.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


TOKEN_REVOCATION_STORE = TokenRevocationStore()
LOGIN_RATE_LIMITER = LoginRateLimiter()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def hash_password_pbkdf2(password: str, *, iterations: int = 200_000) -> str:
    """Create a salted PBKDF2-HMAC-SHA256 hash string suitable for GRIDGUARD_ADMIN_PASSWORD_HASH."""
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return f"pbkdf2_sha256${iterations}${salt}${derived}"


def _verify_pbkdf2_hash(password: str, encoded_hash: str) -> bool:
    parts = encoded_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
    except ValueError:
        return False
    if iterations < 10_000:
        return False
    salt = parts[2]
    expected_hex = parts[3]
    derived_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(derived_hex, expected_hex)


def _constant_time_equal(left: str, right: str) -> bool:
    left_digest = hashlib.sha256(left.encode("utf-8")).digest()
    right_digest = hashlib.sha256(right.encode("utf-8")).digest()
    return hmac.compare_digest(left_digest, right_digest)


def verify_admin_credentials(
    username: str,
    password: str,
    *,
    settings: Optional[AppSettings] = None,
) -> bool:
    """Verify submitted username and password against configured admin credentials."""
    cfg = settings or get_settings()
    if not cfg.admin_credentials_configured:
        return False

    username_ok = _constant_time_equal(username.strip(), cfg.admin_username)
    if cfg.admin_password_hash:
        password_ok = _verify_pbkdf2_hash(password, cfg.admin_password_hash)
    elif cfg.admin_password:
        password_ok = _constant_time_equal(password, cfg.admin_password)
    else:
        password_ok = False
    return bool(username_ok and password_ok)


def create_access_token(
    *,
    subject: str,
    settings: Optional[AppSettings] = None,
    expires_delta_seconds: Optional[int] = None,
) -> tuple[str, int, datetime]:
    """Mint a signed HS256 JWT access token with expiry and unique JTI."""
    cfg = settings or get_settings()
    if not cfg.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    now_ts = int(time.time())
    ttl_seconds = (
        int(expires_delta_seconds)
        if expires_delta_seconds is not None
        else int(cfg.jwt_access_token_expire_minutes) * 60
    )
    exp_ts = now_ts + ttl_seconds
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": subject,
        "role": "admin",
        "iat": now_ts,
        "exp": exp_ts,
        "jti": uuid.uuid4().hex,
    }

    encoded_header = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    encoded_payload = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
    signature = hmac.new(
        cfg.jwt_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    token = f"{encoded_header}.{encoded_payload}.{_b64url_encode(signature)}"
    expires_at_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc)
    return token, max(0, ttl_seconds), expires_at_dt


def decode_access_token(
    token: str,
    *,
    settings: Optional[AppSettings] = None,
    revocation_store: TokenRevocationStore = TOKEN_REVOCATION_STORE,
) -> AuthenticatedAdmin:
    """Validate HS256 JWT signature, expiry, claims, and revocation status."""
    cfg = settings or get_settings()
    if not cfg.jwt_secret_key:
        raise TokenVerificationError(
            "Authentication verification key is not configured.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    segments = token.split(".")
    if len(segments) != 3 or not all(segments):
        raise TokenVerificationError("Invalid access token format.")

    encoded_header, encoded_payload, encoded_sig = segments
    try:
        header = json.loads(_b64url_decode(encoded_header).decode("utf-8"))
        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
        provided_sig = _b64url_decode(encoded_sig)
    except Exception as exc:
        raise TokenVerificationError("Malformed access token.") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise TokenVerificationError("Unsupported token signing algorithm.")

    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
    expected_sig = hmac.new(
        cfg.jwt_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise TokenVerificationError("Invalid token signature.")

    if not isinstance(payload, dict):
        raise TokenVerificationError("Invalid token claims.")

    exp = payload.get("exp")
    iat = payload.get("iat")
    sub = payload.get("sub")
    role = payload.get("role")
    jti = payload.get("jti")

    if not isinstance(exp, int) or not isinstance(iat, int) or not isinstance(sub, str) or not isinstance(jti, str):
        raise TokenVerificationError("Token missing required claims.")

    if int(time.time()) >= exp:
        raise TokenVerificationError("Access token has expired.")

    if revocation_store.is_revoked(jti):
        raise TokenVerificationError("Access token has been revoked.")

    if role != "admin" or not cfg.admin_username or not _constant_time_equal(sub, cfg.admin_username):
        raise TokenVerificationError(
            "Insufficient permissions for requested resource.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return AuthenticatedAdmin(
        username=sub,
        role=role,
        token_id=jti,
        issued_at=iat,
        expires_at=exp,
    )


def get_client_identifier(request: Request) -> str:
    """Resolve best-effort client identifier for login rate limiting."""
    forwarded_for = request.headers.get("x-forwarded-for", "").strip()
    if forwarded_for:
        first_hop = forwarded_for.split(",")[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def require_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthenticatedAdmin:
    """FastAPI dependency enforcing valid admin Bearer JWT authentication."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return decode_access_token(credentials.credentials)
    except TokenVerificationError as exc:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == status.HTTP_401_UNAUTHORIZED else None
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=headers,
        ) from exc
