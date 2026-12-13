from backend.api.agents import router as agents_router
from backend.api.auth import router as auth_router
from backend.api.discovery import router as discovery_router
from backend.api.feeders import router as feeders_router
from backend.api.investigations import router as investigations_router
from backend.api.predictions import router as predictions_router
from backend.api.telemetry import router as telemetry_router
from backend.api.transformers import router as transformers_router

__all__ = [
    "agents_router",
    "auth_router",
    "discovery_router",
    "feeders_router",
    "investigations_router",
    "predictions_router",
    "telemetry_router",
    "transformers_router",
]
