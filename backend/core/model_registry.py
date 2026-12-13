from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Optional

from backend.core.config import redact_secrets
from ml_engine.anomaly_detection.predict import ElectricalAnomalyDetector
from ml_engine.config import ANOMALY_MODELS_DIR, FORECASTING_MODELS_DIR
from ml_engine.forecasting.predict import TransformerLoadForecaster

logger = logging.getLogger(__name__)


class MLModelRegistry:
    """Thread-safe singleton cache for forecasting and anomaly detection models."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._forecaster: Optional[TransformerLoadForecaster] = None
        self._anomaly_detector: Optional[ElectricalAnomalyDetector] = None
        self._forecaster_error: Optional[str] = None
        self._anomaly_error: Optional[str] = None
        self._initialized: bool = False

    def initialize(
        self,
        *,
        forecasting_dir: Path = FORECASTING_MODELS_DIR,
        anomaly_dir: Path = ANOMALY_MODELS_DIR,
    ) -> dict[str, bool]:
        """Preload default ML artifacts once at FastAPI lifespan startup."""
        with self._lock:
            self._forecaster_error = None
            self._anomaly_error = None

            if self._forecaster is None:
                try:
                    self._forecaster = TransformerLoadForecaster(models_dir=forecasting_dir)
                    logger.info("Cached TransformerLoadForecaster at startup.")
                except Exception as exc:
                    self._forecaster = None
                    self._forecaster_error = redact_secrets(f"{type(exc).__name__}: {exc}")
                    logger.warning("Failed to preload forecasting model: %s", self._forecaster_error)

            if self._anomaly_detector is None:
                try:
                    self._anomaly_detector = ElectricalAnomalyDetector(models_dir=anomaly_dir)
                    logger.info("Cached ElectricalAnomalyDetector at startup.")
                except Exception as exc:
                    self._anomaly_detector = None
                    self._anomaly_error = redact_secrets(f"{type(exc).__name__}: {exc}")
                    logger.warning("Failed to preload anomaly model: %s", self._anomaly_error)

            self._initialized = True
            return {
                "forecasting_model_loaded": self._forecaster is not None,
                "anomaly_model_loaded": self._anomaly_detector is not None,
            }

    def get_forecaster(
        self,
        *,
        models_dir: Path = FORECASTING_MODELS_DIR,
    ) -> TransformerLoadForecaster:
        """Return cached forecaster for default models_dir, or load custom models_dir directly."""
        if Path(models_dir).resolve() != FORECASTING_MODELS_DIR.resolve():
            return TransformerLoadForecaster(models_dir=models_dir)

        with self._lock:
            if self._forecaster is None:
                self._forecaster = TransformerLoadForecaster(models_dir=models_dir)
                self._forecaster_error = None
            return self._forecaster

    def get_anomaly_detector(
        self,
        *,
        models_dir: Path = ANOMALY_MODELS_DIR,
    ) -> ElectricalAnomalyDetector:
        """Return cached anomaly detector for default models_dir, or load custom models_dir directly."""
        if Path(models_dir).resolve() != ANOMALY_MODELS_DIR.resolve():
            return ElectricalAnomalyDetector(models_dir=models_dir)

        with self._lock:
            if self._anomaly_detector is None:
                self._anomaly_detector = ElectricalAnomalyDetector(models_dir=models_dir)
                self._anomaly_error = None
            return self._anomaly_detector

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "initialized": self._initialized,
                "forecasting_cached": self._forecaster is not None,
                "anomaly_cached": self._anomaly_detector is not None,
                "forecasting_error": self._forecaster_error,
                "anomaly_error": self._anomaly_error,
            }

    def clear(self) -> None:
        with self._lock:
            self._forecaster = None
            self._anomaly_detector = None
            self._forecaster_error = None
            self._anomaly_error = None
            self._initialized = False


ML_MODEL_REGISTRY = MLModelRegistry()
