from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Transformer
from backend.database.session import SessionLocal
from data_engine.config import (
    DEFAULT_ASSET_CODE,
    DEFAULT_RANDOM_SEED,
    DEFAULT_SOURCE_NAME,
    DEFAULT_SOURCE_TYPE,
    SIMULATED_TELEMETRY_CSV_PATH,
)

logger = logging.getLogger(__name__)

DEFAULT_SIMULATION_START = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class TransformerSpec:
    transformer_id: int
    asset_code: str
    rated_capacity_kva: float
    secondary_voltage_kv: float


def resolve_transformer_spec(
    asset_code: str = DEFAULT_ASSET_CODE,
    db: Optional[Session] = None,
) -> TransformerSpec:
    """Look up transformer metadata in PostgreSQL by asset_code."""
    owns_session = db is None
    session = SessionLocal() if owns_session else db
    try:
        transformer = session.execute(
            select(Transformer).where(Transformer.asset_code == asset_code)
        ).scalar_one_or_none()
        if transformer is None:
            raise LookupError(
                f"Transformer with asset_code '{asset_code}' not found in PostgreSQL."
            )
        secondary_kv = (
            float(transformer.secondary_voltage_kv)
            if transformer.secondary_voltage_kv is not None
            else 0.43
        )
        return TransformerSpec(
            transformer_id=int(transformer.transformer_id),
            asset_code=str(transformer.asset_code),
            rated_capacity_kva=float(transformer.rated_capacity_kva),
            secondary_voltage_kv=secondary_kv,
        )
    finally:
        if owns_session:
            session.close()


def _build_scenario_plan(total_steps: int) -> list[str]:
    """Partition total_steps cleanly across all six grid operating scenarios."""
    if total_steps < 6:
        raise ValueError("total_steps must be at least 6 to cover all required scenarios.")

    weights = [
        ("NORMAL", 0.30),
        ("GRADUAL_LOAD_INCREASE", 0.15),
        ("PEAK_LOAD", 0.15),
        ("OVERLOAD", 0.15),
        ("VOLTAGE_ANOMALY", 0.125),
        ("COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY", 0.125),
    ]
    counts: list[tuple[str, int]] = []
    allocated = 0
    for idx, (label, weight) in enumerate(weights):
        if idx == len(weights) - 1:
            count = total_steps - allocated
        else:
            count = max(1, int(round(total_steps * weight)))
            remaining_scenarios = len(weights) - idx - 1
            count = min(count, total_steps - allocated - remaining_scenarios)
        counts.append((label, count))
        allocated += count

    labels: list[str] = []
    for label, count in counts:
        labels.extend([label] * count)
    return labels


def simulate_transformer_telemetry(
    *,
    asset_code: str = DEFAULT_ASSET_CODE,
    transformer_spec: Optional[TransformerSpec] = None,
    duration_hours: int = 24,
    interval_minutes: int = 5,
    seed: int = DEFAULT_RANDOM_SEED,
    start_time: datetime = DEFAULT_SIMULATION_START,
    output_csv_path: Optional[Path] = SIMULATED_TELEMETRY_CSV_PATH,
    db: Optional[Session] = None,
) -> pd.DataFrame:
    """Generate deterministic, physically plausible simulated telemetry for TX-001."""
    if duration_hours <= 0:
        raise ValueError("duration_hours must be positive.")
    if interval_minutes <= 0:
        raise ValueError("interval_minutes must be positive.")

    spec = (
        transformer_spec
        if transformer_spec is not None
        else resolve_transformer_spec(asset_code=asset_code, db=db)
    )
    total_steps = (duration_hours * 60) // interval_minutes
    if total_steps < 6:
        raise ValueError(
            "duration_hours and interval_minutes must yield at least 6 telemetry steps."
        )

    rng = np.random.default_rng(seed)
    scenarios = _build_scenario_plan(total_steps)

    # Identify segment indices for smooth ramps
    gradual_indices = [
        i for i, label in enumerate(scenarios) if label == "GRADUAL_LOAD_INCREASE"
    ]
    gradual_start = gradual_indices[0]
    gradual_len = max(1, len(gradual_indices) - 1)

    rated_kva = spec.rated_capacity_kva
    normal_load_target = 0.84 * rated_kva  # 420 kVA for 500 kVA transformer
    overload_target = 1.05 * rated_kva     # 525 kVA (105% demonstration forecast)
    peak_load_target = 0.98 * rated_kva    # 490 kVA near rated capacity

    records: list[dict[str, Any]] = []
    current_temp_c = 61.5  # Realistic initial steady-state oil/winding temp near 420 kVA

    for step in range(total_steps):
        ts = start_time + timedelta(minutes=step * interval_minutes)
        scenario = scenarios[step]

        # Ambient diurnal swing (26°C - 33°C)
        hour_frac = ts.hour + ts.minute / 60.0
        ambient_c = 29.5 + 3.5 * math.sin(2.0 * math.pi * (hour_frac - 9.0) / 24.0)

        if scenario == "NORMAL":
            base_load = normal_load_target + float(rng.normal(0.0, 5.5))
            base_voltage_pu = 1.000 + float(rng.normal(0.0, 0.003))
        elif scenario == "GRADUAL_LOAD_INCREASE":
            progress = (step - gradual_start) / gradual_len
            base_load = (
                normal_load_target
                + progress * (peak_load_target - normal_load_target)
                + float(rng.normal(0.0, 3.0))
            )
            base_voltage_pu = 0.998 - 0.008 * progress + float(rng.normal(0.0, 0.002))
        elif scenario == "PEAK_LOAD":
            base_load = peak_load_target + float(rng.normal(0.0, 4.5))
            base_voltage_pu = 0.988 + float(rng.normal(0.0, 0.003))
        elif scenario == "OVERLOAD":
            base_load = overload_target + float(rng.normal(0.0, 4.0))
            base_voltage_pu = 0.983 + float(rng.normal(0.0, 0.003))
        elif scenario == "VOLTAGE_ANOMALY":
            base_load = normal_load_target + 5.0 + float(rng.normal(0.0, 4.0))
            base_voltage_pu = 0.930 + float(rng.normal(0.0, 0.0025))
        else:  # COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY
            base_load = overload_target + float(rng.normal(0.0, 4.0))
            base_voltage_pu = 0.930 + float(rng.normal(0.0, 0.0025))

        load_kva = max(10.0, round(base_load, 3))
        voltage_pu = round(float(np.clip(base_voltage_pu, 0.85, 1.10)), 4)

        # Three-phase current on secondary LV side: I = S_kVA / (sqrt(3) * V_LL_kV * V_pu)
        current_a = round(
            load_kva / (math.sqrt(3.0) * spec.secondary_voltage_kv * voltage_pu),
            3,
        )

        # Steady-state oil/winding temp driven by loading ratio^1.6 and copper I^2 loss proxy
        loading_ratio = load_kva / rated_kva
        voltage_stress_factor = (1.0 / voltage_pu) ** 2
        steady_temp_c = (
            ambient_c
            + 42.0 * (loading_ratio ** 1.6) * (0.85 + 0.15 * voltage_stress_factor)
        )
        # First-order thermal inertia smoothing
        alpha = 0.22
        current_temp_c = (
            current_temp_c
            + alpha * (steady_temp_c - current_temp_c)
            + float(rng.normal(0.0, 0.15))
        )
        temperature_c = round(current_temp_c, 3)

        # Grid frequency stays tightly regulated around 50 Hz
        freq_shift = -0.015 if "OVERLOAD" in scenario else 0.0
        frequency_hz = round(
            float(np.clip(50.0 + freq_shift + rng.normal(0.0, 0.018), 49.80, 50.20)),
            4,
        )

        records.append(
            {
                "transformer_id": spec.transformer_id,
                "asset_code": spec.asset_code,
                "recorded_at": ts.isoformat(),
                "load_kva": load_kva,
                "voltage_pu": voltage_pu,
                "current_a": current_a,
                "temperature_c": temperature_c,
                "frequency_hz": frequency_hz,
                "source_type": DEFAULT_SOURCE_TYPE,
                "source_name": DEFAULT_SOURCE_NAME,
                "scenario_label": scenario,
            }
        )

    df = pd.DataFrame(records)
    if output_csv_path is not None:
        output_csv_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_csv_path, index=False)
        logger.info(
            "Saved %d simulated telemetry rows for %s to %s",
            len(df),
            spec.asset_code,
            output_csv_path,
        )
    return df
