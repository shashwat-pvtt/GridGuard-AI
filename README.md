# GridGuard AI

Intelligent Grid Monitoring & Predictive Infrastructure Platform.

## Objective

Monitor electricity grid infrastructure, forecast demand, detect anomalies, investigate transformer risks and support human operators through coordinated AI agents.

## Technology Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.x, Pydantic v2, Alembic, Uvicorn
- **Data Engineering:** Pandas, NumPy
- **Machine Learning:** Scikit-learn, XGBoost, Joblib, Matplotlib
- **Multi-Agent Intelligence:** LangGraph, LangChain Google GenAI (Gemini API)
- **External Service Discovery:** Wellknown API v1 (`httpx` async client + zero-trust `ToolRegistry`)
- **Database:** PostgreSQL (`gridguard_db`, port `5433`, user `gridguard_app`)
- **Testing:** Pytest
- **Planned Modules (Phases 5B+):** Sandcovery Ephemeral Sandbox Execution, React Operator Dashboard

## Project Status

- **Phase 1:** Backend API layer (schemas, CRUD services, REST routers, error handling, and Pytest suite) is complete.
- **Phase 2:** Data engineering pipeline (UCI dataset acquisition, leakage-safe preprocessing/features, deterministic `TX-001` simulator, validation, and PostgreSQL batch ingestion) is complete.
- **Phase 3:** ML intelligence layer (XGBoost load forecasting, Isolation Forest electrical anomaly detection, responsible DGA health abstention, evaluation plots/reports, and `GridGuardPredictionService`) is complete.
- **Phase 4:** Multi-agent intelligence layer (LangGraph orchestrator, specialist agents, Gemini reasoning with deterministic safety rules, observability logs, and `/api/v1/agents` endpoints) is complete.
- **Phase 5A:** Wellknown external service discovery (`backend/integrations/wellknown_client.py`, `discovery_service.py`, zero-trust `tool_registry.py`, `/api/v1/discovery/*` endpoints) and Sandcovery readiness audit are complete.

## Core Modules

- `backend/database/` — SQLAlchemy 2.x models and session management (`get_db`, `test_connection`)
- `backend/schemas/` — Pydantic v2 request/response validation schemas with JSONB safety checks
- `backend/services/` — Reusable database CRUD services and domain exceptions
- `backend/tools/` — Domain tools wrapping PostgreSQL services and `ml_engine` inference
- `backend/agents/` — LangGraph workflow orchestrator, Gemini LLM config, and specialist agents
- `backend/api/` — Modular FastAPI routers with OpenAPI tags and pagination
- `data_engine/` — Dataset acquisition, preprocessing, feature engineering, telemetry simulator, validator, and PostgreSQL ingestion CLI
- `ml_engine/` — Forecasting (`XGBRegressor`), anomaly detection (`IsolationForest`), DGA health-evidence handler, evaluation utilities, and `GridGuardPredictionService`
- `models/` — Saved model artifacts, scalers, feature configs, metadata, and evaluation reports
- `notebooks/kaggle_experiments/` — Kaggle/local experimentation notebooks
- `tests/` — Pytest suite covering Phase 1 API, Phase 2 data pipeline, Phase 3 ML training/inference, and Phase 4 multi-agent orchestration

## Backend Setup

1. **Activate the virtual environment** (Windows PowerShell):

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install dependencies** (if setting up a fresh environment):

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. **Configure environment variables**:

   Copy `.env.example` to `.env` and populate `DATABASE_URL` (for PostgreSQL on port `5433`, database `gridguard_db`) without committing `.env` to Git.

4. **Start the FastAPI backend**:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
   ```

5. **Interactive API documentation**:
   - Swagger UI: `http://127.0.0.1:8000/docs`
   - ReDoc: `http://127.0.0.1:8000/redoc`
   - OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## Running Tests

Run the Pytest suite against PostgreSQL (tests use savepoint transaction rollbacks so existing database records are never modified or deleted):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Phase 2 Data Engineering Pipeline

Full documentation is available in `docs/DATA_PIPELINE.md`.

```powershell
# Acquire UCI household power dataset (supports --manual-path fallback)
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step download

# Clean data, engineer leakage-safe features, and write quality report
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step preprocess

# Generate deterministic simulated telemetry for TX-001
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step simulate

# Validate generated telemetry and produce JSON report
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step validate

# Dry-run PostgreSQL ingestion
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step ingest --dry-run

# Live PostgreSQL batch ingestion (duplicate-safe)
.\.venv\Scripts\python.exe -m data_engine.run_pipeline --step ingest
```

**Pipeline Outputs:**
- `data/raw/` — Original UCI dataset and `dataset_metadata.json`
- `data/processed/` — Cleaned & feature CSVs, simulated `TX-001` telemetry CSV, validation report JSON, and dataset metadata JSON
- `docs/uci_data_quality_report.md` — Missing-value, invalid-value, and chronological split report

## Phase 3 Machine Learning Intelligence

Detailed documentation: `docs/ML_ARCHITECTURE.md`, `docs/MODEL_EVALUATION.md`, `docs/MODEL_LIMITATIONS.md`, and `docs/KAGGLE_WORKFLOW.md`.

```powershell
# Train & evaluate all Phase 3 models locally on CPU and test inference
.\.venv\Scripts\python.exe -m ml_engine.train_all

# Import & validate model bundles exported from Kaggle Notebooks
.\.venv\Scripts\python.exe -m ml_engine.import_kaggle_artifacts --source path\to\gridguard_forecasting_kaggle_export.zip path\to\gridguard_anomaly_kaggle_export.zip

# Run unified inference on live PostgreSQL TX-001 telemetry
.\.venv\Scripts\python.exe -c "import json; from ml_engine.prediction_service import GridGuardPredictionService; print(json.dumps(GridGuardPredictionService().predict_for_asset_from_db(), indent=2))"
```

## Phase 4 Multi-Agent Intelligence (LangGraph + Gemini)

### Architecture & Agent Responsibilities

1. **Forecasting Agent (`backend/agents/forecasting_agent.py`):** Retrieves transformer context, invokes `TransformerLoadForecaster`, computes loading percentage and overload flags, and surfaces saved evaluation limitations (noting `tx001_xgboost_forecaster` underperformed persistence on the 288-row synthetic test set).
2. **Anomaly Detection Agent (`backend/agents/anomaly_agent.py`):** Invokes `ElectricalAnomalyDetector`, separates `IsolationForest` statistical outlier findings from deterministic threshold rules (`OVERLOAD`, `UNDERVOLTAGE`, etc.), and explains findings using Gemini with deterministic fallback.
3. **Transformer Health Agent (`backend/agents/health_agent.py`):** Invokes `TransformerHealthAssessor`, inspects DGA oil availability, and reports `INSUFFICIENT_DGA_DATA` (`diagnosis_uncertain=true`) whenever DGA readings are absent.
4. **Investigation Agent (`backend/agents/investigation_agent.py`):** Computes deterministic risk priority (`LOW`, `NORMAL`, `MEDIUM`, `HIGH`, `CRITICAL`), correlates specialist evidence using Gemini (or deterministic fallback), enumerates missing evidence, and emits strictly non-autonomous human inspection actions.

### LangGraph Workflow (`backend/agents/orchestrator.py`)

`START -> validate_input -> plan_investigation -> [conditional: forecasting_agent, anomaly_agent, transformer_health_agent] -> aggregate_evidence -> investigation_agent -> generate_structured_report -> END`

- Conditionally routes only the specialist agents required by the operator query (logging others as `SKIPPED`).
- Preserves partial results when an individual specialist fails (`status = REQUIRES_REVIEW`).
- Persists `investigations` and `agent_execution_logs` rows in PostgreSQL without exposing credentials.

- **Kaggle-Trained Artifacts & Provenance (see `docs/KAGGLE_WORKFLOW.md`):**
  - Phase 4 `forecasting_agent` loads the Kaggle-trained `TX-001` forecasting model (`models/forecasting/tx001_xgboost_forecaster.json`).
  - Phase 4 `anomaly_agent` loads the Kaggle-trained Isolation Forest (`models/anomaly_detection/isolation_forest_model.joblib`).
  - `household_xgboost_forecaster.json` is retained as an offline benchmark artifact and is not loaded by Phase 4.
  - Transformer health uses a responsible abstention policy (`INSUFFICIENT_DGA_DATA`, `diagnosis_uncertain=true`) due to insufficient DGA data.
  - Kaggle artifacts were serialized with `scikit-learn 1.6.1`, while the local `.venv` runs `scikit-learn 1.10.0`; cross-version compatibility is not guaranteed for future exports, so always validate new exports with `ml_engine.import_kaggle_artifacts`.

### Gemini Configuration

Set in root `.env` (never commit `.env`):
```env
GEMINI_API_KEY=<your-gemini-api-key>
GEMINI_MODEL=gemini-2.5-flash
```

### Multi-Agent API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/agents/health` | Gemini config, LangGraph, ML artifact, and DB readiness check |
| `POST` | `/api/v1/agents/investigate` | Execute LangGraph investigation and persist report + execution logs |
| `GET` | `/api/v1/agents/investigations/{investigation_id}` | Retrieve persisted structured investigation report and logs |

**Example Request (`POST /api/v1/agents/investigate`):**
```json
{
  "asset_code": "TX-001",
  "query": "Investigate overload risk, voltage anomalies, and health evidence for TX-001.",
  "history_limit": 24
}
```

**Example Response (abbreviated):**
```json
{
  "investigation_id": 1,
  "transformer_id": 1,
  "asset_code": "TX-001",
  "risk_priority": "CRITICAL",
  "diagnosis_uncertain": true,
  "forecasting_findings": {
    "status": "SUCCESS",
    "predicted_load_kva": 500.459,
    "rated_capacity_kva": 500.0,
    "loading_percentage": 100.09,
    "overload_predicted": true
  },
  "anomaly_findings": {
    "status": "SUCCESS",
    "anomaly_detected": true,
    "deterministic_rule_conditions": ["OVERLOAD", "UNDERVOLTAGE"]
  },
  "transformer_health_findings": {
    "status": "INSUFFICIENT_DGA_DATA",
    "diagnosis_uncertain": true
  }
}
```

## Phase 5A External Service Discovery (Wellknown)

Detailed documentation and Sandcovery Phase 5B readiness audit: `docs/WELLKNOWN_AND_SANDCOVERY.md`.

- **Wellknown Discovery Role:** Queries Wellknown API v1 (`/search`, `/resolve`, `/stats`) to discover external agents, MCP servers, and tools while separating publisher `declared`, taxonomy `derived`, and probe `observed` metadata.
- **Zero-Trust Approval (`backend/services/tool_registry.py`):** Discovered tools are never automatically trusted or executed (`UNTRUSTED_DISCOVERY_ONLY`, `executable_permitted=false`). Execution requires explicit allowlisting, human approval (`human_approved_by`), HTTPS endpoint validation, and passes a hard safety block prohibiting physical grid equipment control.
- **Environment Variables:** Set `WELLKNOWN_API_KEY` (optional for reads; increases limit from 30 to 120 req/min) and `WELLKNOWN_BASE_URL=https://wellknown.network/api/v1` in `.env` (see `.env.example`).
- **Endpoints:**
  - `GET /api/v1/discovery/search`
  - `POST /api/v1/discovery/resolve`
  - `GET /api/v1/discovery/health`

## API Endpoints

### System

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health check |
| `GET` | `/db-check` | PostgreSQL connectivity and version check |

### Feeders

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/feeders` | List feeders (`status`, `search`, `limit`, `offset`) |
| `GET` | `/api/feeders/{feeder_id}` | Get feeder by ID |
| `POST` | `/api/feeders` | Create a new feeder |
| `PATCH` | `/api/feeders/{feeder_id}` | Partially update a feeder |

### Transformers

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/transformers` | List transformers (`feeder_id`, `status`, `search`, `limit`, `offset`) |
| `GET` | `/api/transformers/{transformer_id}` | Get transformer by ID |
| `POST` | `/api/transformers` | Create a new transformer |
| `PATCH` | `/api/transformers/{transformer_id}` | Partially update a transformer |

### Telemetry

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/transformers/{transformer_id}/telemetry` | List telemetry for a transformer (`source_type`, `start_time`, `end_time`, `limit`, `offset`) |
| `POST` | `/api/transformers/{transformer_id}/telemetry` | Ingest telemetry for a transformer |
| `POST` | `/api/telemetry` | Ingest telemetry with `transformer_id` in request body |
| `GET` | `/api/telemetry/{telemetry_id}` | Get a single telemetry record by ID |

### Model Predictions

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/transformers/{transformer_id}/predictions` | List predictions for a transformer (`prediction_type`, `model_name`, `anomaly_detected`, `limit`, `offset`) |
| `POST` | `/api/transformers/{transformer_id}/predictions` | Store a prediction for a transformer |
| `POST` | `/api/predictions` | Store a prediction with `transformer_id` in request body |
| `GET` | `/api/predictions/{prediction_id}` | Get a single prediction by ID |

### Investigations & Agent Execution Logs

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/investigations` | List investigations (`transformer_id`, `status`, `priority`, `trigger_type`, `diagnosis_uncertain`, `limit`, `offset`) |
| `GET` | `/api/investigations/{investigation_id}` | Get investigation by ID |
| `POST` | `/api/investigations` | Create a new investigation |
| `PATCH` | `/api/investigations/{investigation_id}` | Partially update an investigation |
| `GET` | `/api/investigations/{investigation_id}/logs` | List agent execution logs for an investigation (`agent_name`, `execution_status`, `limit`, `offset`) |
| `POST` | `/api/investigations/{investigation_id}/logs` | Append an agent execution log for an investigation |
