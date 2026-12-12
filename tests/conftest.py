import json
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlencode

import anyio
import pytest
from sqlalchemy.orm import Session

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

    def __init__(self, asgi_app: Any) -> None:
        self.app = asgi_app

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

        body_bytes = b""
        req_headers: list[tuple[bytes, bytes]] = []
        if headers:
            for key, val in headers.items():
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
def client(db_session: Session):
    """Provide an API test client wired to the rolled-back test DB session."""

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield ASGITestClient(app)
    finally:
        app.dependency_overrides.clear()
