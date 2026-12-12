# GridGuard AI — Model Limitations & Responsible AI Safeguards

## 1. Household Demand Proxy vs Transformer Telemetry
- The UCI Individual Household Electric Power Consumption dataset measures single-residence electricity demand in kW (2006–2010), not utility distribution transformer loading in kVA.
- The `household_xgboost_forecaster` evaluates time-series forecasting methodology on real consumption patterns, while `tx001_xgboost_forecaster` operates on `TX-001` kVA telemetry. Neither proves field-calibrated performance on real utility substation transformers.

## 2. Small Synthetic Sample Size for `TX-001`
- The `TX-001` dataset currently consists of **288 deterministic simulated records** (`source_type=SIMULATED`, `source_name=gridguard_simulator`).
- High accuracy or recall on synthetic scenario segments (`NORMAL`, `GRADUAL_LOAD_INCREASE`, `PEAK_LOAD`, `OVERLOAD`, `VOLTAGE_ANOMALY`, `COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY`) **must not** be interpreted as proof of real-world SCADA generalization.
- Continuous retraining and recalibration are required once real utility SCADA/AMI telemetry becomes available.

## 3. Anomaly Detection vs Fault Root-Cause Diagnosis
- `IsolationForest` identifies statistical deviations from normal operating telemetry (e.g., unusual combinations of load %, voltage, current, temperature, and frequency).
- **It does not diagnose physical fault root causes** (such as tap-changer failure, bushing degradation, winding short-circuit, or cooling fan failure).
- Observable condition tags (`OVERLOAD`, `HIGH_LOAD`, `UNDERVOLTAGE`, `OVERVOLTAGE`, `HIGH_TEMPERATURE`, `FREQUENCY_DEVIATION`) are deterministic threshold indicators, not fault classifications.

## 4. Insufficient DGA Data for Transformer Health Classification
- Candidate DGA sources inspected:
  - **Mendeley (`x22y4s9fks`):** Only 25 transformer cases (19 single-mechanism faults, 6 composite faults) — insufficient sample size for reliable supervised multi-class classification.
  - **DGADB (`bmrayan.github.io/dgadb/`):** Literature compilation of 5 dissolved gases (`H2`, `CH4`, `C2H4`, `C2H6`, `C2H2`) without matched load/temperature time-series.
  - **GridGuard AI `telemetry` table:** Contains electrical and temperature readings only — zero dissolved gas (ppm) measurements for `TX-001`.
- Accordingly, GridGuard AI **abstains** from training a DGA classifier and returns `status = "INSUFFICIENT_DGA_DATA"` with `diagnosis_uncertain = true` rather than fabricating health diagnoses.

## 5. Input & History Validation Guards
- Forecasting requires at least **6** consecutive valid telemetry readings (`InsufficientHistoryError` otherwise).
- Inference rejects missing (`NaN`/`None`), non-finite, or physically invalid readings (`load_kva < 0`, `voltage_pu < 0`, `temperature_c <= -273.15`, `frequency_hz <= 0`).
