from __future__ import annotations

from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def save_actual_vs_predicted_plot(
    y_true: Sequence[float] | np.ndarray,
    y_pred: Sequence[float] | np.ndarray,
    output_path: Path,
    *,
    title: str = "Actual vs Predicted Load",
    ylabel: str = "Load",
    max_points: int = 1000,
) -> Path:
    """Plot a chronological slice of actual vs predicted values and save to PNG."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    y_t = np.asarray(y_true, dtype=float)[:max_points]
    y_p = np.asarray(y_pred, dtype=float)[:max_points]

    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.plot(y_t, label="Actual", linewidth=1.4, color="#1f77b4")
    ax.plot(y_p, label="Predicted", linewidth=1.2, linestyle="--", color="#ff7f0e")
    ax.set_title(title)
    ax.set_xlabel("Chronological Test Sample Index")
    ax.set_ylabel(ylabel)
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path


def save_residual_distribution_plot(
    y_true: Sequence[float] | np.ndarray,
    y_pred: Sequence[float] | np.ndarray,
    output_path: Path,
    *,
    title: str = "Forecast Residual Distribution (Actual - Predicted)",
    xlabel: str = "Residual",
) -> Path:
    """Plot histogram of forecast residuals."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    residuals = np.asarray(y_true, dtype=float) - np.asarray(y_pred, dtype=float)

    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.hist(residuals, bins=60, color="#2ca02c", alpha=0.8, edgecolor="black", linewidth=0.3)
    ax.axvline(0.0, color="#d62728", linestyle="--", linewidth=1.2, label="Zero Error")
    ax.axvline(
        float(np.mean(residuals)),
        color="#1f77b4",
        linestyle=":",
        linewidth=1.2,
        label=f"Mean ({np.mean(residuals):.4f})",
    )
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Frequency")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path


def save_forecast_comparison_plot(
    y_true: Sequence[float] | np.ndarray,
    baseline_pred: Sequence[float] | np.ndarray,
    model_pred: Sequence[float] | np.ndarray,
    output_path: Path,
    *,
    title: str = "Forecast Comparison: Baseline vs XGBoost",
    ylabel: str = "Load",
    max_points: int = 300,
) -> Path:
    """Compare ground truth, persistence baseline, and XGBoost predictions."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    y_t = np.asarray(y_true, dtype=float)[:max_points]
    b_p = np.asarray(baseline_pred, dtype=float)[:max_points]
    m_p = np.asarray(model_pred, dtype=float)[:max_points]

    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.plot(y_t, label="Actual", linewidth=1.6, color="#111111")
    ax.plot(b_p, label="Persistence Baseline", linewidth=1.1, linestyle=":", color="#7f7f7f")
    ax.plot(m_p, label="XGBoost", linewidth=1.3, linestyle="--", color="#d62728")
    ax.set_title(title)
    ax.set_xlabel("Chronological Test Sample Index")
    ax.set_ylabel(ylabel)
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path


def save_confusion_matrix_plot(
    matrix: Sequence[Sequence[int]] | np.ndarray,
    labels: Sequence[str],
    output_path: Path,
    *,
    title: str = "Anomaly Detection Confusion Matrix",
) -> Path:
    """Render and save a 2x2 confusion matrix heatmap."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cm = np.asarray(matrix, dtype=int)

    fig, ax = plt.subplots(figsize=(5.5, 4.8))
    im = ax.imshow(cm, interpolation="nearest", cmap="Blues")
    fig.colorbar(im, ax=ax)

    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels)
    ax.set_yticklabels(labels)
    ax.set_xlabel("Predicted Label")
    ax.set_ylabel("True Label")
    ax.set_title(title)

    thresh = cm.max() / 2.0 if cm.size else 0.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j,
                i,
                f"{cm[i, j]}",
                ha="center",
                va="center",
                color="white" if cm[i, j] > thresh else "black",
                fontsize=12,
                fontweight="bold",
            )

    fig.tight_layout()
    fig.savefig(output_path, dpi=140)
    plt.close(fig)
    return output_path
