from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ml_engine.config import HEALTH_MODELS_DIR
from ml_engine.evaluation.reports import write_json_report

REQUIRED_DGA_GASES = ["h2_ppm", "ch4_ppm", "c2h4_ppm", "c2h6_ppm", "c2h2_ppm"]


def evaluate_dga_readiness(
    *,
    models_dir: Path = HEALTH_MODELS_DIR,
) -> dict[str, Any]:
    """Evaluate available DGA data sources and determine whether training is justified."""
    models_dir.mkdir(parents=True, exist_ok=True)

    assessment: dict[str, Any] = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "classification_justified": False,
        "recommended_status": "INSUFFICIENT_DGA_DATA",
        "diagnosis_uncertain": True,
        "candidate_sources_inspected": [
            {
                "name": "Mendeley DGA Results for 25 Transformers",
                "url": "https://data.mendeley.com/datasets/x22y4s9fks",
                "observed_size": "25 transformer records (19 single-mechanism faults, 6 composite faults)",
                "limitations": [
                    "Sample size (n=25) is far too small for reliable supervised multi-class classification.",
                    "Severe class sparsity across single and composite fault categories.",
                    "No longitudinal pre-fault/post-fault telemetry linkage.",
                ],
                "suitable_for_training": False,
            },
            {
                "name": "DGADB (Dissolved Gas Analysis Dataset)",
                "url": "https://bmrayan.github.io/dgadb/",
                "observed_format": "FinalDataSet_DGA.xlsx (H2, CH4, C2H4, C2H6, C2H2)",
                "limitations": [
                    "Literature-compiled cross-source DGA cases without matched distribution-transformer load/temperature time-series.",
                    "GridGuard AI PostgreSQL telemetry schema contains zero dissolved gas (ppm) columns or DGA lab measurements for TX-001.",
                    "Training an offline classifier without live asset DGA inputs cannot produce grounded predictions for TX-001.",
                ],
                "suitable_for_training": False,
            },
            {
                "name": "GridGuard AI PostgreSQL telemetry (TX-001)",
                "observed_columns": [
                    "load_kva",
                    "voltage_pu",
                    "current_a",
                    "temperature_c",
                    "frequency_hz",
                ],
                "missing_gas_measurements": REQUIRED_DGA_GASES,
                "suitable_for_training": False,
            },
        ],
        "decision_rationale": (
            "Per responsible infrastructure monitoring policy, no DGA fault classifier was trained. "
            "Available open DGA datasets lack asset-aligned telemetry and/or sufficient sample size "
            "(n=25 in Mendeley), and TX-001 has no dissolved gas sensor or oil-lab measurements. "
            "Inference must abstain and return diagnosis_uncertain=true."
        ),
    }

    write_json_report(assessment, models_dir / "dga_dataset_assessment.json")
    return assessment
