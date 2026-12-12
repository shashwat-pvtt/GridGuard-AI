# GridGuard AI — Kaggle Experimentation & Artifact Integration Workflow

## Architecture Split

- **Antigravity (Local Workspace):** Development, data pipeline, notebook preparation, artifact validation/import, backend API integration, and automated Pytest verification.
- **Kaggle:** Primary environment for ML experimentation, training, and evaluation on the Phase 2 processed datasets.

## Available Notebooks (`notebooks/kaggle_experiments/`)

1. `01_xgboost_load_forecasting.ipynb` — Standalone Kaggle notebook for:
   - `TX-001` simulated load forecasting (`kVA`, 500 kVA rated capacity)
   - UCI household demand forecasting (`kW`, strictly separated from transformer loading)
   - Chronological 70/15/15 splits, validation tuning, persistence baseline comparison, and export of `/kaggle/working/exports/gridguard_forecasting_kaggle_export.zip`
2. `02_isolation_forest_anomaly_detection.ipynb` — Standalone Kaggle notebook for:
   - `TX-001` electrical anomaly detection (`IsolationForest`)
   - Baseline fitting strictly on chronological `NORMAL` subset + contamination tuning
   - Binary & 6-scenario evaluation + confusion matrix PNG + export of `/kaggle/working/exports/gridguard_anomaly_kaggle_export.zip`
3. `gridguard_phase3_training.ipynb` — Unified local/repo-imported runner calling `ml_engine` directly when the full repository is attached.

---

## Step-by-Step Manual Kaggle Execution & Import

Because Kaggle account authentication (`~/.kaggle/kaggle.json`) is not configured in the local workspace, perform the following steps in Kaggle:

1. **Upload the Phase 2 Processed Dataset to Kaggle:**
   - Go to Kaggle -> **Datasets** -> **New Dataset**.
   - Upload these existing files from `data/processed/`:
     - `tx001_simulated_telemetry.csv`
     - `uci_household_power_features.csv`
   - Create the dataset (e.g., `gridguard-phase2-processed`).

2. **Run Notebook 01 (Forecasting) on Kaggle:**
   - Upload `notebooks/kaggle_experiments/01_xgboost_load_forecasting.ipynb` to Kaggle Notebooks.
   - Attach your `gridguard-phase2-processed` dataset via **Add Input**.
   - Click **Run All**.
   - Download `exports/gridguard_forecasting_kaggle_export.zip` from the Kaggle Output panel.

3. **Run Notebook 02 (Anomaly Detection) on Kaggle:**
   - Upload `notebooks/kaggle_experiments/02_isolation_forest_anomaly_detection.ipynb` to Kaggle Notebooks.
   - Attach your `gridguard-phase2-processed` dataset via **Add Input**.
   - Click **Run All**.
   - Download `exports/gridguard_anomaly_kaggle_export.zip` from the Kaggle Output panel.

4. **Import Kaggle Artifacts into GridGuard AI & Verify Inference:**
   Run the validator/importer in your local `.venv`:
   ```powershell
   .\.venv\Scripts\python.exe -m ml_engine.import_kaggle_artifacts --source path\to\gridguard_forecasting_kaggle_export.zip path\to\gridguard_anomaly_kaggle_export.zip
   ```
   This validates feature schemas and artifact integrity, installs the Kaggle-trained models into `models/forecasting/` and `models/anomaly_detection/`, and immediately runs a smoke-test prediction against live PostgreSQL `TX-001` telemetry (reporting `"training_environment": "kaggle"` in the output).

5. **Re-run Tests After Importing:**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```

---

## Active Artifact Provenance & Compatibility

- **Kaggle-trained `TX-001` forecasting model (`models/forecasting/tx001_xgboost_forecaster.json`):** Loaded and used at runtime by Phase 4 `forecasting_agent` (`XGBRegressor`, `trained_at_utc: 2026-12-12T18:28:03.686183+00:00`, `training_environment: "kaggle"`).
- **Kaggle-trained Isolation Forest (`models/anomaly_detection/isolation_forest_model.joblib`):** Loaded and used at runtime by Phase 4 `anomaly_agent` (`IsolationForest`, `trained_at_utc: 2026-12-12T18:23:43.682885+00:00`, `training_environment: "kaggle"`).
- **Household XGBoost (`models/forecasting/household_xgboost_forecaster.json`):** Currently an offline benchmark artifact imported from Kaggle (`training_environment: "kaggle"`), and is **not** loaded by Phase 4 agents (since household active power in kW is not distribution transformer loading in kVA).
- **Transformer Health (`models/transformer_health/health_policy_metadata.json`):** Uses an abstention policy (`INSUFFICIENT_DGA_DATA`, `diagnosis_uncertain = true`) because adequate Dissolved Gas Analysis (DGA) data is unavailable.
- **Scikit-learn Version Consideration:** The active Kaggle artifacts (`tx001_feature_scaler.joblib`, `anomaly_preprocessor.joblib`, `isolation_forest_model.joblib`, `household_feature_scaler.joblib`) were serialized in Kaggle using **`scikit-learn 1.6.1`**, whereas the current local `.venv` runs **`scikit-learn 1.10.0`**. Although these artifacts deserialized cleanly without warnings during verification, pickle/`joblib` compatibility across `scikit-learn` minor versions is **not guaranteed for future artifacts**; always re-validate every new Kaggle export with `ml_engine.import_kaggle_artifacts` or align `scikit-learn` versions before deployment.
