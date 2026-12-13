from __future__ import annotations

from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_docker_files_and_ignore_rules():
    backend_dockerfile = (PROJECT_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    frontend_dockerfile = (PROJECT_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    nginx_conf = (PROJECT_ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    root_dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")
    frontend_dockerignore = (PROJECT_ROOT / "frontend" / ".dockerignore").read_text(encoding="utf-8")
    docker_env_example = (PROJECT_ROOT / ".env.docker.example").read_text(encoding="utf-8")
    prod_reqs = (PROJECT_ROOT / "requirements-prod.txt").read_text(encoding="utf-8")

    # Backend Dockerfile checks
    assert "FROM python:3.12" in backend_dockerfile
    assert "USER gridguard" in backend_dockerfile
    assert "requirements-prod.txt" in backend_dockerfile
    assert "models ./models" in backend_dockerfile
    assert "database ./database" in backend_dockerfile
    assert "alembic.ini" in backend_dockerfile
    assert "uvicorn backend.main:app --host 0.0.0.0" in backend_dockerfile
    assert "HEALTHCHECK" in backend_dockerfile
    assert "COPY .env" not in backend_dockerfile

    # Frontend multi-stage Dockerfile & Nginx SPA routing
    assert "AS builder" in frontend_dockerfile
    assert "ARG VITE_API_BASE_URL" in frontend_dockerfile
    assert "nginx-unprivileged" in frontend_dockerfile
    assert "EXPOSE 8080" in frontend_dockerfile
    assert "try_files $uri $uri/ /index.html;" in nginx_conf

    # Ignore rules protect secrets and caches while keeping models and migrations
    for pattern in (".env", ".venv/", "__pycache__/", ".git", "node_modules/", "data/", "notebooks/", "tests/"):
        assert pattern in root_dockerignore
    assert "models/" not in root_dockerignore
    assert "database/" not in root_dockerignore
    assert "node_modules/" in frontend_dockerignore
    assert ".env" in frontend_dockerignore

    # Required runtime dependencies preserved, dev-only pytest omitted
    for pkg in ("fastapi==", "SQLAlchemy==", "alembic==", "langgraph==", "langchain-google-genai==", "xgboost==", "scikit-learn=="):
        assert pkg in prod_reqs
    assert "pytest==" not in prod_reqs

    # Required placeholders present in .env.docker.example with no live credentials
    for var in (
        "DATABASE_URL=",
        "ALEMBIC_DATABASE_URL=",
        "GRIDGUARD_ADMIN_USERNAME=",
        "GRIDGUARD_ADMIN_PASSWORD=",
        "JWT_SECRET_KEY=",
        "GEMINI_API_KEY=",
        "GEMINI_MODEL=",
        "WELLKNOWN_API_KEY=",
        "WELLKNOWN_BASE_URL=",
        "CORS_ALLOWED_ORIGINS=",
        "PORT=",
        "VITE_API_BASE_URL=",
    ):
        assert var in docker_env_example
    assert "AIza" not in docker_env_example


def test_docker_compose_structure():
    compose_data = yaml.safe_load((PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose_data["services"]
    assert set(services.keys()) == {"backend", "frontend"}

    backend = services["backend"]
    assert backend["build"]["context"] == "."
    assert backend["build"]["dockerfile"] == "backend/Dockerfile"
    assert "host.docker.internal:host-gateway" in backend["extra_hosts"]
    assert "healthcheck" in backend
    assert backend["restart"] == "unless-stopped"
    # Ensure env_file values are not clobbered by empty environment defaults
    assert "DATABASE_URL" not in backend.get("environment", {})
    assert "JWT_SECRET_KEY" not in backend.get("environment", {})

    frontend = services["frontend"]
    assert frontend["build"]["context"] == "./frontend"
    assert "8080:8080" in frontend["ports"]
    assert "backend" in frontend["depends_on"]
    assert "healthcheck" in frontend
