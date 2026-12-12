from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ml_engine.config import HEALTH_MODELS_DIR
from ml_engine.evaluation.reports import write_json_report
from ml_engine.transformer_health.evaluate import (
    REQUIRED_DGA_GASES,
    evaluate_dga_readiness,
)

logger = logging.getLogger(__name__)


def train_transformer_health_model(
    *,
    models_dir: Path = HEALTH_MODELS_DIR,
) -> dict[str, Any]:
    """Assess DGA readiness and record abstention policy artifact without fabricating labels."""
    assessment = evaluate_dga_readiness(models_dir=models_dir)
    policy_metadata = {
        "model_name": "transformer_health_dga_evidence",
        "model_version": "1.0.0",
        "training_status": "ABSTAINED_INSUFFICIENT_DGA_DATA",
        "classification_justified": assessment["classification_justified"],
        "default_health_status": "INSUFFICIENT_DGA_DATA",
        "default_diagnosis_uncertain": True,
        "required_dga_gases": REQUIRED_DGA_GASES,
        "evaluated_at_utc": assessment["evaluated_at_utc"],
        "notes": assessment["decision_rationale"],
    }
    write_json_report(policy_metadata, models_dir / "health_policy_metadata.json")
    logger.info("Transformer health assessment recorded: %s", policy_metadata["training_status"])
    return policy_metadata


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    print(json.dumps(train_transformer_health_model(), indent=2))
