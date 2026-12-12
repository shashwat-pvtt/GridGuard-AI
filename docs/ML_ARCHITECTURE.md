# GridGuard AI — Machine Learning Architecture (Phase 3)

## 1. Overview

GridGuard AI's Phase 3 intelligence layer provides three modular ML capabilities designed for consumption by the FastAPI backend and Phase 4 LangGraph diagnostic agents:

1. **Electricity Load Forecasting (`ml_engine/forecasting/`)** — `XGBRegressor` with chronological splits, causal lag/rolling features, and persistence baseline comparison.
2. **Electrical Anomaly Detection (`ml_engine/anomaly_detection/`)** — `IsolationForest` fitted strictly on normal baseline telemetry with `SimpleImputer` + `StandardScaler`.
3. **Transformer Health / DGA Evidence (`ml_engine/transformer_health/`)** — Responsible health-evidence assessor that abstains (`diagnosis_uncertain = true`, `status = "INSUFFICIENT_DGA_DATA"`) when dissolved gas measurements are absent or training data is insufficient.

All models are orchestrated through `GridGuardPredictionService` in `ml_engine/prediction_service.py`.

---

## 2. Dataset Separation & Scope Integrity

- **UCI Individual Household Electric Power Consumption (`data/processed/uci_household_power_features.csv`):**
  - Used **only** for the household active power demand model (`household_xgboost_forecaster`).
  - Units: kilowatts (kW) at 1-minute resolution (2006–2010).
  - Never represented as measured distribution transformer loading.
- **`TX-001` Simulated Telemetry (PostgreSQL `telemetry` table, `source_type = SIMULATED`, `source_name = gridguard_simulator`):**
  - Used for transformer-specific load forecasting (`tx001_xgboost_forecaster`) and electrical anomaly detection (`tx001_isolation_forest`).
  - Units: apparent power (kVA), per-unit voltage (pu), secondary current (A), temperature (°C), frequency (Hz) for `TX-001` (`rated_capacity_kva = 500.0`).

---

## 3. Feature Engineering & Leakage Controls

### Household Demand Forecasting (`HOUSEHOLD_FEATURE_COLUMNS`)
- Calendar features at target timestamp $t$: `hour`, `day`, `day_of_week`, `month`, `is_weekend`
- Strictly causal past lags ($\le t-1$): `global_active_power_lag_{1,15,60,1440}`, `voltage_lag_{1,15,60,1440}`, `apparent_power_lag_1`, `power_factor_lag_1`, `sub_metering_total_lag_1`
- Strictly causal past rolling statistics (`.shift(1).rolling(...)`): `global_active_power_roll_mean_{15,60}`, `global_active_power_roll_std_{15,60}`
- Contemporaneous readings at $t$ (`Voltage(t)`, `Global_intensity(t)`, `Sub_metering_*(t)`) are excluded from inputs to eliminate target leakage.

### `TX-001` Transformer Load Forecasting (`TX_FEATURE_COLUMNS`)
- Causal lags: `load_kva_lag_{1,2,3,6}`, `load_kva_diff_1`, `voltage_pu_lag_1`, `current_a_lag_1`, `temperature_c_lag_1`, `frequency_hz_lag_1`
- Causal rolling stats: `load_kva_roll_mean_{3,6}`, `load_kva_roll_std_{3,6}`
- Note: 1-day monotonic calendar columns (`hour`, `minute`) were omitted for the 24-hour `TX-001` sequence so trees learn shift-invariant load dynamics rather than overfitting to training-window hours.
- Minimum history requirement: `TX_MIN_HISTORY_STEPS = 6` readings; shorter histories raise `InsufficientHistoryError`.

### Electrical Anomaly Detection (`ANOMALY_FEATURE_COLUMNS`)
- Raw readings: `load_kva`, `voltage_pu`, `current_a`, `temperature_c`, `frequency_hz`
- Engineered features: `load_percentage = (load_kva / rated_capacity_kva) * 100`, `voltage_deviation_pu = |voltage_pu - 1.0|`, `frequency_deviation_hz = |frequency_hz - 50.0|`
- Pipeline: `SimpleImputer(strategy="median")` + `StandardScaler()` fitted exclusively on the `NORMAL` training subset.

---

## 4. Artifact Layout

- `models/forecasting/` — Saved XGBoost JSON models, `StandardScaler` `.joblib` files, feature configs, metadata, and evaluation JSONs
- `models/anomaly_detection/` — Saved `IsolationForest` `.joblib`, preprocessing pipeline `.joblib`, threshold config, feature config, metadata, and evaluation JSON
- `models/transformer_health/` — DGA dataset assessment JSON and abstention policy metadata
- `docs/plots/` — Actual vs predicted plots, residual distributions, baseline comparisons, and confusion matrix PNGs

---

## 5. Local vs Kaggle Execution

- **Local CPU Execution:** `python -m ml_engine.train_all` reads `TX-001` telemetry directly from PostgreSQL (`gridguard_db`) and UCI features from `data/processed/`.
- **Kaggle Notebook Execution:** `notebooks/kaggle_experiments/gridguard_phase3_training.ipynb` loads the exported CSVs from `/kaggle/input/gridguard-phase2-processed/` (no PostgreSQL required) and invokes the same `ml_engine` training functions on CPU.
