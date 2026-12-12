from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
UCI_FEATURES_CSV_PATH = DATA_PROCESSED_DIR / "uci_household_power_features.csv"
SIMULATED_TELEMETRY_CSV_PATH = DATA_PROCESSED_DIR / "tx001_simulated_telemetry.csv"

MODELS_DIR = PROJECT_ROOT / "models"
FORECASTING_MODELS_DIR = MODELS_DIR / "forecasting"
ANOMALY_MODELS_DIR = MODELS_DIR / "anomaly_detection"
HEALTH_MODELS_DIR = MODELS_DIR / "transformer_health"

DOCS_DIR = PROJECT_ROOT / "docs"
PLOTS_DIR = DOCS_DIR / "plots"

DEFAULT_SEED = 42
DEFAULT_ASSET_CODE = "TX-001"
DEFAULT_RATED_CAPACITY_KVA = 500.0
