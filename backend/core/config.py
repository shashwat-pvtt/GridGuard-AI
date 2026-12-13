from __future__ import annotations

import logging
import os
import re
import secrets
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlparse

from dotenv import load_dotenv

ALLOWED_ENVIRONMENTS = frozenset({"development", "production"})
ALLOWED_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
DEFAULT_DEV_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"

# Ephemeral process-local secret used only when ENVIRONMENT=development and JWT_SECRET_KEY is unset.
_DEV_EPHEMERAL_JWT_SECRET = secrets.token_urlsafe(48)

_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.=]+", re.IGNORECASE)
_PG_URI_CRED_PATTERN = re.compile(r"(postgresql(?:\+\w+)?://[^:\s/]+:)([^@\s]+)(@)")


def _parse_bool(raw: Optional[str], *, default: bool = False) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(
    raw: Optional[str],
    *,
    name: str,
    default: int,
    minimum: int,
    maximum: Optional[int] = None,
) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid integer.") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}.")
    return value


def parse_cors_origins(raw_origins: Optional[str], *, environment: str) -> tuple[str, ...]:
    """Parse comma-separated CORS origins and forbid wildcards in production."""
    if raw_origins is None:
        raw_origins = DEFAULT_DEV_CORS_ORIGINS if environment == "development" else ""

    origins: list[str] = []
    for entry in raw_origins.split(","):
        cleaned = entry.strip().rstrip("/")
        if not cleaned:
            continue
        if cleaned == "*" and environment == "production":
            raise ValueError("Wildcard '*' is forbidden in CORS_ALLOWED_ORIGINS when ENVIRONMENT=production.")
        if cleaned not in origins:
            origins.append(cleaned)
    return tuple(origins)


def extract_database_name(database_url: Optional[str]) -> str:
    """Safely extract configured PostgreSQL database name without exposing credentials."""
    if not database_url:
        return "unknown"
    try:
        parsed = urlparse(database_url.strip())
        db_name = parsed.path.lstrip("/").split("/")[0].strip()
        return db_name or "unknown"
    except Exception:
        return "unknown"


@dataclass(frozen=True)
class AppSettings:
    """Centralized GridGuard AI runtime and production security configuration."""

    environment: str = "development"
    port: int = 8000
    cors_allowed_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    cors_allow_credentials: bool = False
    jwt_secret_key: str = field(default="", repr=False)
    jwt_secret_configured: bool = False
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    admin_username: str = ""
    admin_password: str = field(default="", repr=False)
    admin_password_hash: str = field(default="", repr=False)
    admin_credentials_configured: bool = False
    log_level: str = "INFO"
    database_url_configured: bool = False
    database_name: str = "unknown"
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle: int = 300
    db_pool_timeout: int = 30
    db_ssl_mode: Optional[str] = None
    login_rate_limit_max_attempts: int = 5
    login_rate_limit_window_seconds: int = 60
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_configured: bool = False

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def docs_enabled(self) -> bool:
        return not self.is_production


def get_settings(*, reload_env: bool = False) -> AppSettings:
    """Load and validate centralized settings from environment variables."""
    load_dotenv(override=reload_env)

    raw_env = os.getenv("ENVIRONMENT", "development").strip().lower() or "development"
    if raw_env not in ALLOWED_ENVIRONMENTS:
        raise ValueError(
            f"Unsupported ENVIRONMENT '{raw_env}'. Expected one of: {sorted(ALLOWED_ENVIRONMENTS)}."
        )

    port = _parse_int(os.getenv("PORT"), name="PORT", default=8000, minimum=1, maximum=65535)
    cors_origins = parse_cors_origins(os.getenv("CORS_ALLOWED_ORIGINS"), environment=raw_env)
    cors_allow_credentials = _parse_bool(os.getenv("CORS_ALLOW_CREDENTIALS"), default=False)
    if cors_allow_credentials and "*" in cors_origins:
        raise ValueError("CORS_ALLOW_CREDENTIALS=true cannot be combined with wildcard '*' origin.")

    raw_jwt_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    jwt_secret_configured = bool(raw_jwt_secret)
    jwt_secret_key = raw_jwt_secret if jwt_secret_configured else (
        _DEV_EPHEMERAL_JWT_SECRET if raw_env == "development" else ""
    )

    jwt_expire_minutes = _parse_int(
        os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES"),
        name="JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
        default=60,
        minimum=1,
        maximum=10080,
    )

    admin_username = os.getenv("GRIDGUARD_ADMIN_USERNAME", "").strip()
    admin_password = os.getenv("GRIDGUARD_ADMIN_PASSWORD", "")
    admin_password_hash = os.getenv("GRIDGUARD_ADMIN_PASSWORD_HASH", "").strip()
    admin_credentials_configured = bool(admin_username and (admin_password or admin_password_hash))

    log_level = (os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper()
    if log_level not in ALLOWED_LOG_LEVELS:
        raise ValueError(
            f"Unsupported LOG_LEVEL '{log_level}'. Expected one of: {sorted(ALLOWED_LOG_LEVELS)}."
        )

    database_url = os.getenv("DATABASE_URL", "").strip()
    db_pool_size = _parse_int(os.getenv("DB_POOL_SIZE"), name="DB_POOL_SIZE", default=5, minimum=1, maximum=100)
    db_max_overflow = _parse_int(
        os.getenv("DB_MAX_OVERFLOW"), name="DB_MAX_OVERFLOW", default=10, minimum=0, maximum=100
    )
    db_pool_recycle = _parse_int(
        os.getenv("DB_POOL_RECYCLE"), name="DB_POOL_RECYCLE", default=300, minimum=30, maximum=86400
    )
    db_pool_timeout = _parse_int(
        os.getenv("DB_POOL_TIMEOUT"), name="DB_POOL_TIMEOUT", default=30, minimum=1, maximum=300
    )
    raw_ssl_mode = os.getenv("DB_SSL_MODE", "").strip()
    db_ssl_mode = raw_ssl_mode or None

    rate_limit_attempts = _parse_int(
        os.getenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS"),
        name="LOGIN_RATE_LIMIT_MAX_ATTEMPTS",
        default=5,
        minimum=1,
        maximum=1000,
    )
    rate_limit_window = _parse_int(
        os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS"),
        name="LOGIN_RATE_LIMIT_WINDOW_SECONDS",
        default=60,
        minimum=1,
        maximum=86400,
    )
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    gemini_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())

    return AppSettings(
        environment=raw_env,
        port=port,
        cors_allowed_origins=cors_origins,
        cors_allow_credentials=cors_allow_credentials,
        jwt_secret_key=jwt_secret_key,
        jwt_secret_configured=jwt_secret_configured,
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=jwt_expire_minutes,
        admin_username=admin_username,
        admin_password=admin_password,
        admin_password_hash=admin_password_hash,
        admin_credentials_configured=admin_credentials_configured,
        log_level=log_level,
        database_url_configured=bool(database_url),
        database_name=extract_database_name(database_url),
        db_pool_size=db_pool_size,
        db_max_overflow=db_max_overflow,
        db_pool_recycle=db_pool_recycle,
        db_pool_timeout=db_pool_timeout,
        db_ssl_mode=db_ssl_mode,
        login_rate_limit_max_attempts=rate_limit_attempts,
        login_rate_limit_window_seconds=rate_limit_window,
        gemini_model=gemini_model,
        gemini_configured=gemini_configured,
    )


def validate_production_settings(settings: AppSettings) -> None:
    """Validate mandatory security requirements when running with ENVIRONMENT=production."""
    if not settings.is_production:
        return

    missing_or_invalid: list[str] = []
    if not settings.jwt_secret_configured or len(settings.jwt_secret_key) < 32:
        missing_or_invalid.append("JWT_SECRET_KEY (must be set and at least 32 characters)")
    if not settings.admin_credentials_configured:
        missing_or_invalid.append(
            "GRIDGUARD_ADMIN_USERNAME and GRIDGUARD_ADMIN_PASSWORD (or GRIDGUARD_ADMIN_PASSWORD_HASH)"
        )
    if not settings.cors_allowed_origins:
        missing_or_invalid.append("CORS_ALLOWED_ORIGINS (must specify explicit allowed origin(s))")
    if "*" in settings.cors_allowed_origins:
        missing_or_invalid.append("CORS_ALLOWED_ORIGINS (wildcard '*' forbidden in production)")

    if missing_or_invalid:
        raise RuntimeError(
            "Invalid production configuration: " + "; ".join(missing_or_invalid)
        )


def redact_secrets(text: object) -> str:
    """Redact credentials, API keys, JWT secrets, and bearer tokens from text."""
    redacted = str(text)
    secret_env_vars = (
        "DATABASE_URL",
        "ALEMBIC_DATABASE_URL",
        "GEMINI_API_KEY",
        "WELLKNOWN_API_KEY",
        "SANDCOVERY_API_KEY",
        "JWT_SECRET_KEY",
        "GRIDGUARD_ADMIN_PASSWORD",
        "GRIDGUARD_ADMIN_PASSWORD_HASH",
    )
    for env_var in secret_env_vars:
        secret = os.getenv(env_var, "").strip()
        if secret and secret in redacted:
            redacted = redacted.replace(secret, "[REDACTED]")

    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url:
        try:
            parsed = urlparse(db_url)
            if parsed.password and parsed.password in redacted:
                redacted = redacted.replace(parsed.password, "[REDACTED]")
        except Exception:
            pass

    redacted = _PG_URI_CRED_PATTERN.sub(r"\1[REDACTED]\3", redacted)
    redacted = _BEARER_PATTERN.sub(r"\1[REDACTED]", redacted)
    return redacted


class SecretRedactionFilter(logging.Filter):
    """Logging filter that strips secrets from log messages and arguments."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            formatted_msg = record.getMessage()
            sanitized = redact_secrets(formatted_msg)
            record.msg = sanitized
            record.args = ()
            if record.exc_info and record.exc_info[1] is not None:
                # Preserve exception type/trace handling safely; redact exception message text if rendered.
                pass
        except Exception:
            record.msg = redact_secrets(record.msg)
            record.args = ()
        return True


def configure_logging(log_level: Optional[str] = None) -> None:
    """Configure root logging level and attach SecretRedactionFilter to handlers."""
    resolved_level = (log_level or get_settings().log_level).upper()
    if resolved_level not in ALLOWED_LOG_LEVELS:
        resolved_level = "INFO"

    numeric_level = getattr(logging, resolved_level, logging.INFO)
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        logging.basicConfig(
            level=numeric_level,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    else:
        root_logger.setLevel(numeric_level)

    for handler in root_logger.handlers:
        if not any(isinstance(f, SecretRedactionFilter) for f in handler.filters):
            handler.addFilter(SecretRedactionFilter())
