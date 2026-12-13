import json
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlencode

import anyio
import pytest
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import (
    LOGIN_RATE_LIMITER,
    TOKEN_REVOCATION_STORE,
    create_access_token,
)
from backend.database.session import engine, get_db
from backend.main import app


@dataclass
class ASGIResponse:
    """Minimal HTTP response wrapper compatible with FastAPI TestClient assertions."""

    status_code: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


class ASGITestClient:
    """Lightweight in-process ASGI client that executes FastAPI without external HTTP deps."""

    def __init__(
        self,
        asgi_app: Any,
        *,
        default_headers: Optional[dict[str, str]] = None,
    ) -> None:
        self.app = asgi_app
        self.default_headers = dict(default_headers or {})

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Any = None,
        raw_body: Optional[bytes] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ASGIResponse:
        query_string = b""
        if params:
            filtered = {k: v for k, v in params.items() if v is not None}
            query_string = urlencode(filtered, doseq=True).encode("ascii")

        merged_headers = dict(self.default_headers)
        if headers:
            merged_headers.update(headers)

        body_bytes = b""
        req_headers: list[tuple[bytes, bytes]] = []
        for key, val in merged_headers.items():
            req_headers.append((key.lower().encode("latin-1"), val.encode("latin-1")))

        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            req_headers.append((b"content-type", b"application/json"))
        elif raw_body is not None:
            body_bytes = raw_body

        req_headers.append((b"content-length", str(len(body_bytes)).encode("ascii")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string,
            "root_path": "",
            "headers": req_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        response_status = 500
        response_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def _call_app() -> None:
            nonlocal response_status, response_headers
            sent_request = False

            async def receive() -> dict[str, Any]:
                nonlocal sent_request
                if not sent_request:
                    sent_request = True
                    return {
                        "type": "http.request",
                        "body": body_bytes,
                        "more_body": False,
                    }
                return {"type": "http.disconnect"}

            async def send(message: dict[str, Any]) -> None:
                nonlocal response_status, response_headers
                if message["type"] == "http.response.start":
                    response_status = message["status"]
                    response_headers = {
                        k.decode("latin-1").lower(): v.decode("latin-1")
                        for k, v in message.get("headers", [])
                    }
                elif message["type"] == "http.response.body":
                    chunks.append(message.get("body", b""))

            await self.app(scope, receive, send)

        anyio.run(_call_app)
        return ASGIResponse(
            status_code=response_status,
            headers=response_headers,
            body=b"".join(chunks),
        )

    def get(
        self,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ASGIResponse:
        return self.request("GET", path, params=params, headers=headers)

    def post(
        self,
        path: str,
        *,
        json: Any = None,
        params: Optional[dict[str, Any]] = None,
        content: Optional[bytes] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ASGIResponse:
        return self.request(
            "POST",
            path,
            params=params,
            json_body=json,
            raw_body=content,
            headers=headers,
        )

    def patch(
        self,
        path: str,
        *,
        json: Any = None,
        params: Optional[dict[str, Any]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ASGIResponse:
        return self.request(
            "PATCH",
            path,
            params=params,
            json_body=json,
            headers=headers,
        )


@pytest.fixture()
def db_session():
    """Provide a savepoint-isolated SQLAlchemy session rolled back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def admin_auth_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Configure deterministic test admin auth environment without touching .env."""
    username = "test-gridguard-admin"
    password = "test-admin-password-value"
    jwt_secret = "test-jwt-secret-key-at-least-32-characters-long"
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_secret)
    monkeypatch.setenv("GRIDGUARD_ADMIN_USERNAME", username)
    monkeypatch.setenv("GRIDGUARD_ADMIN_PASSWORD", password)
    monkeypatch.delenv("GRIDGUARD_ADMIN_PASSWORD_HASH", raising=False)
    TOKEN_REVOCATION_STORE.clear()
    LOGIN_RATE_LIMITER.clear()
    yield {
        "username": username,
        "password": password,
        "jwt_secret": jwt_secret,
    }
    TOKEN_REVOCATION_STORE.clear()
    LOGIN_RATE_LIMITER.clear()


@pytest.fixture()
def client(db_session: Session, admin_auth_env: dict[str, str]):
    """Provide an authenticated API test client wired to the rolled-back test DB session."""

    def override_get_db():
        yield db_session

    token, _, _ = create_access_token(
        subject=admin_auth_env["username"],
        settings=get_settings(),
    )
    app.dependency_overrides[get_db] = override_get_db
    try:
        yield ASGITestClient(
            app,
            default_headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def unauthenticated_client(db_session: Session, admin_auth_env: dict[str, str]):
    """Provide an unauthenticated API test client wired to the rolled-back test DB session."""

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield ASGITestClient(app)
    finally:
        app.dependency_overrides.clear()
