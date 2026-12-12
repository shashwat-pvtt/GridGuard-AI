from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
DOCS_DIR = PROJECT_ROOT / "docs"

UCI_DATASET_PAGE_URL = (
    "https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption"
)
UCI_DATASET_ZIP_URL = (
    "https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip"
)
RAW_ZIP_PATH = RAW_DATA_DIR / "individual+household+electric+power+consumption.zip"
RAW_TXT_PATH = RAW_DATA_DIR / "household_power_consumption.txt"
RAW_METADATA_PATH = RAW_DATA_DIR / "dataset_metadata.json"

CLEANED_UCI_CSV_PATH = PROCESSED_DATA_DIR / "uci_household_power_cleaned.csv"
FEATURE_UCI_CSV_PATH = PROCESSED_DATA_DIR / "uci_household_power_features.csv"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "uci_dataset_metadata.json"
DATA_QUALITY_REPORT_PATH = DOCS_DIR / "uci_data_quality_report.md"

SIMULATED_TELEMETRY_CSV_PATH = PROCESSED_DATA_DIR / "tx001_simulated_telemetry.csv"
VALIDATION_REPORT_PATH = PROCESSED_DATA_DIR / "telemetry_validation_report.json"

DEFAULT_ASSET_CODE = "TX-001"
DEFAULT_SOURCE_TYPE = "SIMULATED"
DEFAULT_SOURCE_NAME = "gridguard_simulator"
DEFAULT_RANDOM_SEED = 42
