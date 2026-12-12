# GridGuard AI — Phase 3 Model Evaluation Report

All metrics below were produced by executing `ml_engine` training and evaluation pipelines against the processed UCI dataset (`uci_household_power_features.csv`) and PostgreSQL `TX-001` telemetry (`288` simulated rows).

---

## 1. Model 1A — Household Demand Forecasting (UCI Dataset)

- **Algorithm:** `XGBRegressor` (`tree_method="hist"`, `random_state=42`)
- **Dataset Scope:** Household active power demand in **kW** (1-minute resolution, 2006–2010). *Not* distribution transformer loading.
- **Chronological Split Sizes:**
  - Train: `1,434,066` (`2006-12-17T17:25:00` to `2009-09-14T00:02:00`)
  - Validation: `307,300` (`2009-09-14T00:03:00` to `2010-04-18T21:38:00`)
  - Test: `307,301` (`2010-04-18T21:39:00` to `2010-11-26T21:02:00`)
- **Best Hyperparameters (selected on validation RMSE):** `n_estimators=300`, `max_depth=6`, `learning_rate=0.08`, `subsample=0.9`, `colsample_bytree=0.9`

### Test Set Comparison

| Model | MAE (kW) | RMSE (kW) | R² |
| --- | ---: | ---: | ---: |
| Persistence Baseline ($\hat{y}_t = y_{t-1}$) | `0.072135` | `0.220903` | `0.934286` |
| **XGBoost (`household_xgboost_forecaster`)** | `0.078967` | `0.207356` | `0.942099` |

- **Error Analysis (Test):** Mean residual `-0.003116 kW`, Residual Std `0.207333 kW`, 95th percentile abs error `0.382138 kW`, Max abs error `3.670913 kW`.
- **Plots:** `docs/plots/household_actual_vs_predicted.png`, `docs/plots/household_residual_distribution.png`, `docs/plots/household_forecast_comparison.png`.

---

## 2. Model 1B — `TX-001` Transformer Load Forecasting

- **Algorithm:** `XGBRegressor` (`random_state=42`)
- **Dataset Scope:** `288` simulated telemetry records for `TX-001` (`rated_capacity_kva = 500.0`, `source_type = SIMULATED`, `source_name = gridguard_simulator`).
- **Chronological Split Sizes (after 6-step lag warm-up):** Train `197` | Validation `42` | Test `43`
- **Best Hyperparameters:** `n_estimators=200`, `max_depth=4`, `learning_rate=0.05`, `subsample=0.9`, `colsample_bytree=0.9`

### Test Set Comparison

| Model | MAE (kVA) | RMSE (kVA) | R² |
| --- | ---: | ---: | ---: |
| Persistence Baseline ($\hat{y}_t = y_{t-1}$) | `6.397372` | `16.115713` | `0.779367` |
| XGBoost (`tx001_xgboost_forecaster`) | `14.959082` | `22.896620` | `0.554638` |

- **Error Analysis & Observation:** Mean residual `12.489186 kVA`, Residual Std `19.190504 kVA`, Max abs error `89.818824 kVA` (occurring at the single-step synthetic jump from `VOLTAGE_ANOMALY` ~425 kVA into `COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY` ~525 kVA). Because the training split has only 197 rows across a single 24-hour simulation and `0.93 pu` + `525 kVA` occurs together for the first time in the test tail, 1-step persistence reacts faster to abrupt regime jumps while XGBoost outperforms on multi-year cyclical patterns (as shown on the 2.04M-row UCI dataset).
- **Plots:** `docs/plots/tx001_actual_vs_predicted.png`, `docs/plots/tx001_residual_distribution.png`, `docs/plots/tx001_forecast_comparison.png`.

---

## 3. Model 2 — `TX-001` Electrical Anomaly Detection

- **Algorithm:** `IsolationForest` (`n_estimators=200`, `random_state=42`, `contamination=0.01`) with `SimpleImputer(median)` + `StandardScaler`
- **Training Strategy:** Fitted strictly on `55` chronological `NORMAL` baseline rows; `contamination=0.01` selected on `13` held-out `NORMAL` validation rows (`val_false_positive_rate = 0.0769`); evaluated on `220` held-out rows (`18` `NORMAL` + `202` non-normal scenario rows).

### Held-Out Binary Metrics (`NORMAL` vs `OVERLOAD` / `VOLTAGE_ANOMALY` / `COMBINED`)

| Metric | Value |
| --- | ---: |
| Precision | `0.991150` |
| Recall | `0.965517` |
| F1-score | `0.978166` |
| True Negatives / False Positives | `17` / `1` |
| True Positives / False Negatives | `112` / `4` |

### Scenario-Level Evaluation (All 6 Held-Out Scenarios)

| Scenario | Eval Rows | Flagged | Flagged Rate | Mean Decision Score | Mean Load % | Min Voltage (pu) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `NORMAL` | 18 | 1 | `5.56%` | `+0.092719` | `84.11%` | `0.9923` |
| `GRADUAL_LOAD_INCREASE` | 43 | 37 | `86.05%` | `-0.035654` | `90.93%` | `0.9893` |
| `PEAK_LOAD` | 43 | 43 | `100.00%` | `-0.061297` | `97.92%` | `0.9803` |
| `OVERLOAD` | 43 | 43 | `100.00%` | `-0.066376` | `104.91%` | `0.9750` |
| `VOLTAGE_ANOMALY` | 36 | 32 | `88.89%` | `-0.031051` | `85.06%` | `0.9209` |
| `COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY` | 37 | 37 | `100.00%` | `-0.060481` | `105.11%` | `0.9242` |

- **Confusion Matrix Plot:** `docs/plots/anomaly_confusion_matrix.png`.
- **Caveat:** Isolation Forest detects statistical outliers relative to normal operating telemetry; it does not diagnose physical fault root causes, and synthetic evaluation does not imply real-world SCADA generalization.

---

## 4. Model 3 — Transformer Health / DGA Assessment

- **Result:** `classification_justified = false`, `status = "INSUFFICIENT_DGA_DATA"`, `diagnosis_uncertain = true`.
- **Basis:** Inspected Mendeley `x22y4s9fks` (`n=25` transformers, too small for supervised fault classification), DGADB (`bmrayan.github.io/dgadb/`, literature compilation lacking matched load/temperature time-series), and GridGuard PostgreSQL `telemetry` (zero dissolved gas measurements for `TX-001`). Saved assessment in `models/transformer_health/dga_dataset_assessment.json`.
