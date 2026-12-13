import os
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.core.config import extract_database_name, get_settings

load_dotenv()

_MANAGED_SSL_HOST_SUFFIXES = (".neon.tech", ".supabase.co", ".supabase.com")


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URL scheme for SQLAlchemy 2.x compatibility."""
    cleaned = raw_url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://") :]
    return cleaned


def build_connect_args(
    database_url: str,
    *,
    ssl_mode: Optional[str] = None,
) -> dict[str, Any]:
    """Resolve driver connect_args with managed PostgreSQL (Neon/Supabase) SSL and pooling support."""
    settings = get_settings()
    resolved_ssl_mode = ssl_mode if ssl_mode is not None else settings.db_ssl_mode

    parsed = urlparse(database_url)
    query_params = parse_qs(parsed.query)
    hostname = (parsed.hostname or "").lower()
    is_managed_cloud = any(hostname.endswith(suffix) for suffix in _MANAGED_SSL_HOST_SUFFIXES)

    connect_args: dict[str, Any] = {}
    if "sslmode" not in query_params:
        if resolved_ssl_mode:
            connect_args["sslmode"] = resolved_ssl_mode
        elif is_managed_cloud:
            connect_args["sslmode"] = "require"

    if is_managed_cloud:
        connect_args["connect_timeout"] = 15
        connect_args["keepalives"] = 1
        connect_args["keepalives_idle"] = 30
        connect_args["keepalives_interval"] = 10
        connect_args["keepalives_count"] = 5
        if "-pooler" in hostname:
            # PgBouncer transaction pooling on Neon conflicts with psycopg3 implicit prepared statements.
            connect_args["prepare_threshold"] = None

    return connect_args


def build_engine_kwargs(
    database_url: str,
    *,
    pool_size: Optional[int] = None,
    max_overflow: Optional[int] = None,
    pool_recycle: Optional[int] = None,
    pool_timeout: Optional[int] = None,
    ssl_mode: Optional[str] = None,
) -> dict[str, Any]:
    """Build SQLAlchemy create_engine options with pooling and optional managed SSL."""
    settings = get_settings()
    resolved_pool_size = pool_size if pool_size is not None else settings.db_pool_size
    resolved_max_overflow = (
        max_overflow if max_overflow is not None else settings.db_max_overflow
    )
    resolved_pool_recycle = (
        pool_recycle if pool_recycle is not None else settings.db_pool_recycle
    )
    resolved_pool_timeout = (
        pool_timeout if pool_timeout is not None else settings.db_pool_timeout
    )

    kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "pool_size": resolved_pool_size,
        "max_overflow": resolved_max_overflow,
        "pool_recycle": resolved_pool_recycle,
        "pool_timeout": resolved_pool_timeout,
    }

    connect_args = build_connect_args(database_url, ssl_mode=ssl_mode)
    if connect_args:
        kwargs["connect_args"] = connect_args

    return kwargs


_RAW_DATABASE_URL = os.getenv("DATABASE_URL")
if not _RAW_DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing from .env")

DATABASE_URL = normalize_database_url(_RAW_DATABASE_URL)


def get_configured_database_name() -> str:
    """Return the configured PostgreSQL database name without exposing credentials."""
    return extract_database_name(os.getenv("DATABASE_URL") or DATABASE_URL)


engine = create_engine(
    DATABASE_URL,
    **build_engine_kwargs(DATABASE_URL),
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_connection():
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT version()")
        ).scalar()
