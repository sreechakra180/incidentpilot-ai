"""Feature engineering: raw telemetry features + cyclical time-of-day features."""
from __future__ import annotations

import math
from datetime import datetime

import numpy as np

RAW_FEATURES = ["cpu", "memory", "disk", "network", "latency_ms", "error_rate", "db_connections"]
TIME_FEATURES = ["hour_sin", "hour_cos"]
FEATURE_NAMES = RAW_FEATURES + TIME_FEATURES

FEATURE_CATEGORY = {
    "cpu": "cpu_saturation",
    "memory": "memory_pressure",
    "disk": "disk_pressure",
    "network": "network_anomaly",
    "latency_ms": "latency_degradation",
    "error_rate": "error_rate_spike",
    "db_connections": "database_saturation",
}


def raw_matrix(rows: list[dict]) -> np.ndarray:
    """Rows of dicts -> float matrix; missing values become NaN (handled by preprocessing)."""
    return np.array(
        [[np.nan if r.get(f) is None else float(r[f]) for f in RAW_FEATURES] for r in rows], dtype=float
    )


def time_features(stamps: list[datetime]) -> np.ndarray:
    out = []
    for ts in stamps:
        h = ts.hour + ts.minute / 60
        out.append([math.sin(2 * math.pi * h / 24), math.cos(2 * math.pi * h / 24)])
    return np.array(out, dtype=float).reshape(len(stamps), 2)


def build_features(rows: list[dict], stamps: list[datetime], use_time: bool = True) -> np.ndarray:
    return np.hstack([raw_matrix(rows), time_features(stamps) if use_time else np.zeros((len(rows), len(TIME_FEATURES)))])
