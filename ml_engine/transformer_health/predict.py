from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from ml_engine.config import HEALTH_MODELS_DIR
from ml_engine.transformer_health.evaluate import REQUIRED_DGA_GASES


class TransformerHealthAssessor:
    """Responsible DGA health-evidence evaluator that abstains when DGA evidence is absent."""

    def __init__(self, models_dir: Path = HEALTH_MODELS_DIR) -> None:
        self.models_dir = Path(models_dir)
        self.policy_path = self.models_dir / "health_policy_metadata.json"
        self.policy: dict[str, Any] = {}
        if self.policy_path.exists():
            self.policy = json.loads(self.policy_path.read_text(encoding="utf-8"))

    def assess(
        self,
        dga_measurements: Optional[dict[str, Optional[float]]] = None,
    ) -> dict[str, Any]:
        """Evaluate transformer oil/DGA health evidence without fabricating fault diagnoses."""
        if not dga_measurements:
            return {
                "status": "INSUFFICIENT_DGA_DATA",
                "diagnosis_uncertain": True,
                "reason": (
                    "No dissolved gas analysis (DGA) oil measurements are available for this transformer; "
                    "fault classification is withheld."
                ),
                "missing_gases": list(REQUIRED_DGA_GASES),
            }

        missing_gases = [
            gas
            for gas in REQUIRED_DGA_GASES
            if dga_measurements.get(gas) is None
        ]
        if missing_gases:
            return {
                "status": "INSUFFICIENT_DGA_DATA",
                "diagnosis_uncertain": True,
                "reason": f"Incomplete DGA gas profile; missing {missing_gases}.",
                "missing_gases": missing_gases,
            }

        # Even if gases are passed manually, no validated DGA classifier is deployed
        return {
            "status": "INSUFFICIENT_DGA_DATA",
            "diagnosis_uncertain": True,
            "reason": (
                "DGA laboratory readings were supplied, but no validated multi-class DGA model "
                "is deployed due to insufficient labeled training data; specialist review recommended."
            ),
            "missing_gases": [],
        }
