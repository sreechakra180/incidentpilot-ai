"""Cleaning + normalisation. Fitted on baseline (normal) data only."""
from __future__ import annotations

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from app.ml.feature_engineering import RAW_FEATURES


class Preprocessor:
    """Median imputation of missing values, then standard scaling.

    Raw-feature means/stds are kept so detections can be explained as per-feature z-scores.
    """

    MIN_STD = {"cpu": 1.0, "memory": 1.0, "disk": 0.5, "network": 2.0,
               "latency_ms": 1.0, "error_rate": 0.1, "db_connections": 1.0}

    def __init__(self):
        self.imputer = SimpleImputer(strategy="median", keep_empty_features=True)
        self.scaler = StandardScaler()
        self.raw_mean: np.ndarray | None = None
        self.raw_std: np.ndarray | None = None

    def fit(self, X: np.ndarray) -> "Preprocessor":
        Xi = self.imputer.fit_transform(X)
        self.scaler.fit(Xi)
        raw = Xi[:, : len(RAW_FEATURES)]
        self.raw_mean = raw.mean(axis=0)
        floors = np.array([self.MIN_STD[f] for f in RAW_FEATURES])
        self.raw_std = np.maximum(raw.std(axis=0), floors)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        return self.scaler.transform(self.imputer.transform(X))

    def zscores(self, X: np.ndarray) -> np.ndarray:
        raw = self.imputer.transform(X)[:, : len(RAW_FEATURES)]
        return (raw - self.raw_mean) / self.raw_std
