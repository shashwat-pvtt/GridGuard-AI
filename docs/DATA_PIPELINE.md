# GridGuard AI — Phase 2 Data Engineering Pipeline

## 1. Dataset Source & Limitations

- **Dataset:** UCI Individual Household Electric Power Consumption
- **Source URL:** https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption
- **Raw Output Location:** `data/raw/household_power_consumption.txt` (plus original archive `data/raw/individual+household+electric+power+consumption.zip` and `data/raw/dataset_metadata.json`)
- **Manual Fallback:** If programmatic download fails (for example in offline environments), download the archive manually and run:
  ```powershell
  .\.venv\Scripts\python.exe -m data_engine.run_pipeline --step download --manual-path <path-to-zip-or-txt>
  ```
- **Critical Limitation:** This dataset contains **household-level electricity consumption measurements** (1-minute resolution, 2006–2010). It is **not** distribution transformer telemetry and is never labeled or represented as real transformer measurements.

## 2. Preprocessing & Leakage-Safe Feature Engineering

Implemented in `data_engine/preprocessing/preprocess_uci.py`:

1. **Timestamp Parsing & Sorting:** Combines `Date` (`dd/mm/yyyy`) and `Time` (`HH:MM:SS`) into `timestamp` and sorts chronologically.
2. **Duplicate Detection:** Removes duplicate timestamps (`keep="first"`) and records exact counts.
3. **Invalid-Value Checks:** Converts negative active/reactive power, negative current, negative sub-metering, or out-of-range voltage (`<= 0` or `> 400 V`) to `NaN` prior to imputation.
4. **Causal Missing-Value Handling:** Applies forward-fill (`ffill(limit=60)`) using strictly past values (never backward-fill or centered interpolation) and drops remaining extended outage gaps.
5. **Features Generated:**
   - Calendar: `hour`, `day`, `day_of_week`, `month`, `is_weekend`
   - Electrical consumption: `apparent_power_kva`, `power_factor`, `sub_metering_total_wh`, `unmetered_active_energy_wh`
   - Causal lags (`1`, `15`, `60`, `1440` steps) on `Global_active_power` and `Voltage`
   - Causal rolling mean and standard deviation (`15`, `60` steps) computed on `.shift(1)` to eliminate target leakage
6. **Chronological Splitting:** `chronological_split()` enforces `train_max < val_min <= val_max < test_min` (70% / 15% / 15%).

**Outputs:**
- Cleaned dataset: `data/processed/uci_household_power_cleaned.csv`
- Feature dataset: `data/processed/uci_household_power_features.csv`
- Processed metadata JSON: `data/processed/uci_dataset_metadata.json`
- Data quality report: `docs/uci_data_quality_report.md`

## 3. Deterministic Telemetry Simulator (`TX-001`)

Implemented in `data_engine/simulator/telemetry_simulator.py`:

- **Target Asset:** `TX-001` (ID and `500 kVA` rated capacity / `0.43 kV` secondary voltage resolved dynamically from PostgreSQL `transformers` table)
- **Random Seed:** Fixed `seed=42` (`numpy.random.default_rng`)
- **Default Schedule:** 24 hours at 5-minute intervals (288 records) starting `2026-12-01T00:00:00Z`
- **Provenance Labels:** `source_type = "SIMULATED"`, `source_name = "gridguard_simulator"`
- **Physics Coupling:** Three-phase secondary current $I = S / (\sqrt{3} \cdot V_{\text{LL}} \cdot V_{\text{pu}})$, first-order thermal inertia oil/winding temperature driven by $(S / S_{\text{rated}})^{1.6}$ and $I^2$ voltage stress, and grid frequency regulated near `50.00 Hz`.

### Scenario Definitions

| Scenario Label | Behavior |
| --- | --- |
| `NORMAL` | ~420 kVA (84% rated), ~1.00 pu voltage |
| `GRADUAL_LOAD_INCREASE` | Smooth ramp from ~420 kVA toward ~490 kVA |
| `PEAK_LOAD` | High load ~485–498 kVA near 500 kVA capacity, ~0.99 pu |
| `OVERLOAD` | ~525 kVA (105% demonstration overload), ~0.983 pu |
| `VOLTAGE_ANOMALY` | ~425 kVA load with undervoltage sag at `0.93 pu` |
| `COMBINED_OVERLOAD_AND_VOLTAGE_ANOMALY` | Simultaneous ~525 kVA overload and `0.93 pu` undervoltage |

**Output:** `data/processed/tx001_simulated_telemetry.csv`

## 4. Validation & PostgreSQL Ingestion

- **Validation (`data_engine/ingestion/validate_telemetry.py`):** Verifies required columns, null checks, timestamp parsing, duplicate timestamps, `TX-001` DB existence, numeric constraint ranges, source labels, and logs overload/voltage-anomaly diagnostics into `data/processed/telemetry_validation_report.json`.
- **Ingestion (`data_engine/ingestion/ingest_telemetry.py`):** Reads the validated CSV, resolves `transformer_id` from `TX-001`, filters out existing `(transformer_id, recorded_at)` pairs to prevent duplicates, supports `--dry-run`, and batch-inserts via SQLAlchemy with transaction rollback on errors.

## 5. CLI Execution Commands

```powershell
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step download
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step preprocess
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step simulate
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step validate
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step ingest --dry-run
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step ingest
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step all
```
