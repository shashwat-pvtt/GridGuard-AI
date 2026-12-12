from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np


def _to_json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


def write_json_report(payload: dict[str, Any], output_path: Path) -> Path:
    """Serialize an evaluation or metadata dictionary safely to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(_to_json_safe(payload), indent=2),
        encoding="utf-8",
    )
    return output_path
