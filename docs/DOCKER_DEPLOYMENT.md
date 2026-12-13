# Docker Deployment Guide (GridGuard AI)

This guide documents running the containerized GridGuard AI stack (`backend` + `frontend`) against an external PostgreSQL database.

## 1. Local Windows PostgreSQL (`host.docker.internal:5433`)

Docker Compose does **not** provision or alter your local PostgreSQL database. To connect the `backend` container to your existing Windows PostgreSQL 19 instance on port `5433`:

1. Copy `.env.docker.example` to `.env.docker`.
2. Set `DATABASE_URL` in `.env.docker` using `host.docker.internal`:
   ```env
   DATABASE_URL=postgresql://gridguard_app:<PASSWORD>@host.docker.internal:5433/gridguard_db
   ```
3. Ensure host PostgreSQL accepts connections from Docker Desktop's virtual bridge:
   - `postgresql.conf`: `listen_addresses = 'localhost,127.0.0.1'` updated as needed (for example `'*'` on a firewalled local workstation) so Docker NAT connections can reach port `5433`.
   - `pg_hba.conf`: allow `gridguard_app` connections from the local Docker subnet (`scram-sha-256`).
4. Set `CORS_ALLOWED_ORIGINS=http://localhost:8080,http://127.0.0.1:8080` and `VITE_API_BASE_URL=http://localhost:8000` so browser requests from the Nginx UI on port `8080` reach the backend on port `8000`.

## 2. Start and Stop Commands

```powershell
# Start detached (passing --env-file ensures build args like VITE_API_BASE_URL are loaded too)
docker compose --env-file .env.docker up --build -d

# Inspect status and logs
docker compose ps
docker compose logs -f backend

# Stop containers (preserves external database data)
docker compose down
```

## 3. Manual One-Time Migration / Seeding Inside Container

Migrations and database seeding never execute automatically on container startup. When targeting a fresh PostgreSQL instance, run them explicitly:

```powershell
docker compose exec backend alembic upgrade head
docker compose exec backend python -m backend.database.seed
```
