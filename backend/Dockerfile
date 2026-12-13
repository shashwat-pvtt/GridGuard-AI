FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# libgomp1 provides OpenMP runtime required by XGBoost on slim Debian images
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system gridguard \
    && useradd --system --gid gridguard --create-home gridguard

COPY requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY --chown=gridguard:gridguard alembic.ini ./
COPY --chown=gridguard:gridguard database ./database
COPY --chown=gridguard:gridguard ml_engine ./ml_engine
COPY --chown=gridguard:gridguard models ./models
COPY --chown=gridguard:gridguard data_engine ./data_engine
COPY --chown=gridguard:gridguard backend ./backend

USER gridguard

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
