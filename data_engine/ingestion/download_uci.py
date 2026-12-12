from __future__ import annotations

import hashlib
import json
import logging
import shutil
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from data_engine.config import (
    RAW_DATA_DIR,
    RAW_METADATA_PATH,
    RAW_TXT_PATH,
    RAW_ZIP_PATH,
    UCI_DATASET_PAGE_URL,
    UCI_DATASET_ZIP_URL,
)

logger = logging.getLogger(__name__)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inspect_raw_txt(txt_path: Path) -> tuple[int, list[str]]:
    """Count data rows (excluding header) and extract column names without modifying file."""
    with txt_path.open("r", encoding="utf-8", errors="replace") as handle:
        header_line = handle.readline().strip()
        if not header_line:
            raise ValueError(f"Raw dataset file is empty: {txt_path}")
        columns = [col.strip() for col in header_line.split(";")]
        row_count = sum(1 for line in handle if line.strip())
    return row_count, columns


def _extract_zip_to_raw(zip_path: Path, target_txt_path: Path) -> Path:
    """Extract the UCI dataset text file from zip_path into target_txt_path."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        txt_members = [name for name in zf.namelist() if name.lower().endswith(".txt")]
        if not txt_members:
            raise ValueError(f"No .txt file found inside archive: {zip_path}")
        member_name = txt_members[0]
        target_txt_path.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(member_name, "r") as src, target_txt_path.open("wb") as dst:
            shutil.copyfileobj(src, dst)
    return target_txt_path


def acquire_uci_dataset(
    *,
    raw_dir: Path = RAW_DATA_DIR,
    zip_url: str = UCI_DATASET_ZIP_URL,
    manual_path: Optional[Path] = None,
    force_download: bool = False,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Acquire the UCI Individual Household Electric Power Consumption dataset.

    Saves original files under `raw_dir` without modifying raw content, supports a
    manual local file fallback (`manual_path` pointing to a `.zip` or `.txt`), and
    writes `dataset_metadata.json`.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    zip_path = raw_dir / RAW_ZIP_PATH.name
    txt_path = raw_dir / RAW_TXT_PATH.name
    metadata_path = raw_dir / RAW_METADATA_PATH.name

    acquisition_method = "existing_raw_file"

    if manual_path is not None:
        manual_file = Path(manual_path)
        if not manual_file.exists():
            raise FileNotFoundError(
                f"Manual fallback dataset path does not exist: {manual_file}"
            )
        if manual_file.suffix.lower() == ".zip":
            if manual_file.resolve() != zip_path.resolve():
                shutil.copy2(manual_file, zip_path)
            _extract_zip_to_raw(zip_path, txt_path)
            acquisition_method = "manual_zip_fallback"
        elif manual_file.suffix.lower() == ".txt":
            if manual_file.resolve() != txt_path.resolve():
                shutil.copy2(manual_file, txt_path)
            acquisition_method = "manual_txt_fallback"
        else:
            raise ValueError(
                f"Unsupported manual file extension '{manual_file.suffix}'. Expected .zip or .txt."
            )
    elif force_download or not txt_path.exists():
        try:
            logger.info("Downloading UCI dataset from %s", zip_url)
            req = urllib.request.Request(
                zip_url,
                headers={"User-Agent": "GridGuard-AI/1.0 (Data Engineering Pipeline)"},
            )
            with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
                with zip_path.open("wb") as out_file:
                    shutil.copyfileobj(response, out_file)
            _extract_zip_to_raw(zip_path, txt_path)
            acquisition_method = "programmatic_download"
        except (urllib.error.URLError, TimeoutError, OSError, zipfile.BadZipFile) as exc:
            raise RuntimeError(
                "Failed to download UCI Individual Household Electric Power Consumption "
                f"dataset from {zip_url}: {exc}. "
                f"Manual fallback: download the archive from {UCI_DATASET_PAGE_URL} and "
                f"re-run with --manual-path <path-to-zip-or-txt> (or place "
                f"'{txt_path.name}' under '{raw_dir}')."
            ) from exc
    elif zip_path.exists() and not txt_path.exists():
        _extract_zip_to_raw(zip_path, txt_path)
        acquisition_method = "extracted_existing_zip"

    row_count, columns = _inspect_raw_txt(txt_path)
    downloaded_at = datetime.now(timezone.utc).isoformat()

    metadata: dict[str, Any] = {
        "dataset_name": "UCI Individual Household Electric Power Consumption",
        "source_page_url": UCI_DATASET_PAGE_URL,
        "download_url": zip_url,
        "acquisition_method": acquisition_method,
        "acquired_at_utc": downloaded_at,
        "raw_txt_path": str(txt_path),
        "raw_zip_path": str(zip_path) if zip_path.exists() else None,
        "raw_txt_size_bytes": txt_path.stat().st_size,
        "raw_txt_sha256": _sha256_file(txt_path),
        "row_count": row_count,
        "column_count": len(columns),
        "columns": columns,
        "limitations": (
            "Household-level electricity consumption measurements (minute resolution, "
            "2006-2010). Not direct distribution transformer telemetry and must never "
            "be represented as real transformer sensor readings."
        ),
    }

    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    logger.info(
        "Dataset ready at %s (%s rows, %s columns)",
        txt_path,
        row_count,
        len(columns),
    )
    return metadata
