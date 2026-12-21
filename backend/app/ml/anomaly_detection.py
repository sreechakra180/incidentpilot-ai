"""Anomaly detection: Isolation Forest + statistical z-score, per-service models.

`BaseDetector` is the extension point: an LSTM / time-series detector can implement
`fit` / `score` / `threshold` and be plugged into `ServiceAnomalyModel` without other changes.
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from app.ml.feature_engineering import FEATURE_CATEGORY, RAW_FEATURES, build_features
from app.ml.preprocessing import Preprocessor

MIN_SPAN_FOR_TIME_OF_DAY = timedelta(hours=23)


class BaseDetector(ABC):
    name: str

    @abstractmethod
    def fit(self, Xs: np.ndarray, Z: np.ndarray) -> None: ...

    @abstractmethod
    def score(self, Xs: np.ndarray, Z: np.ndarray) -> np.ndarray:
        """Anomaly score, higher = more anomalous."""

    threshold: float


class IsolationForestDetector(BaseDetector):
    name = "isolation_forest"

    def __init__(self, n_estimators: int = 200, quantile: float = 0.995, seed: int = 42):
        self.model = IsolationForest(n_estimators=n_estimators, contamination="auto", random_state=seed)
        self.quantile = quantile
        self.threshold = 0.6

    def fit(self, Xs, Z):
        self.model.fit(Xs)
        train = self.score(Xs, Z)
        # Calibrated on normal data, plus a margin because unseen normal data scores higher than the data the
        # forest was fitted on. The margin was chosen on real telemetry (ml/benchmark.py, development set).
        self.threshold = float(max(np.quantile(train, self.quantile) + 0.07, 0.5))

    def score(self, Xs, Z):
        return -self.model.score_samples(Xs)  # original IF anomaly score in (0, 1]


class ZScoreDetector(BaseDetector):
    """Statistical detector: max absolute z-score across raw features."""

    name = "zscore"

    def __init__(self, threshold: float = 6.0):
        self.threshold = threshold

    def fit(self, Xs, Z):
        pass

    def score(self, Xs, Z):
        return np.abs(Z).max(axis=1)


@dataclass
class Detection:
    score: float  # normalised 0..1 (IF score)
    is_anomaly: bool
    category: str
    contributions: dict[str, float]  # feature -> z-score
    detector_scores: dict[str, float]
    detector: str
    model_version: str


@dataclass
class ServiceAnomalyModel:
    service: str
    source: str  # "simulated_baseline" | "historical"
    trained_at: datetime
    n_samples: int
    pre: Preprocessor = field(default_factory=Preprocessor)
    detectors: list[BaseDetector] = field(default_factory=lambda: [IsolationForestDetector(), ZScoreDetector()])
    uses_time: bool = True  # models saved before this field existed were trained with it on

    @property
    def version(self) -> str:
        return f"{self.service}-{self.source}-{self.trained_at.strftime('%Y%m%d%H%M%S')}"

    def fit(self, rows: list[dict], stamps: list[datetime]) -> "ServiceAnomalyModel":
        stamps = [t if t.tzinfo else t.replace(tzinfo=timezone.utc) for t in stamps]  # SQLite drops the timezone
        # Time of day only means something once a whole day has been seen; with less history every later
        # clock time looks new and raises false alarms.
        self.uses_time = max(stamps) - min(stamps) >= MIN_SPAN_FOR_TIME_OF_DAY
        X = build_features(rows, stamps, self.uses_time)
        self.pre.fit(X)
        Xs, Z = self.pre.transform(X), self.pre.zscores(X)
        for d in self.detectors:
            d.fit(Xs, Z)
        return self

    def score_batch(self, rows: list[dict], stamps: list[datetime]) -> list[Detection]:
        X = build_features(rows, stamps, self.uses_time)
        Xs, Z = self.pre.transform(X), self.pre.zscores(X)
        per = {d.name: d.score(Xs, Z) for d in self.detectors}
        out = []
        for i in range(len(rows)):
            flags = {d.name: bool(per[d.name][i] > d.threshold) for d in self.detectors}
            z = {f: round(float(Z[i, j]), 2) for j, f in enumerate(RAW_FEATURES)}
            top = max(z, key=lambda f: z[f])  # most elevated feature drives the category
            is_anom = any(flags.values())
            out.append(Detection(
                score=round(float(min(1.0, per["isolation_forest"][i])), 4),
                is_anomaly=is_anom,
                category=FEATURE_CATEGORY[top] if is_anom else "normal",
                contributions=dict(sorted(z.items(), key=lambda kv: -abs(kv[1]))),
                detector_scores={k: round(float(v[i]), 4) for k, v in per.items()},
                detector="+".join(f"{d.name}" for d in self.detectors),
                model_version=self.version,
            ))
        return out

    def summary(self) -> dict:
        return {
            "service": self.service, "source": self.source, "trained_at": self.trained_at.isoformat(),
            "n_samples": self.n_samples, "model_version": self.version,
            "detectors": [{"name": d.name, "threshold": round(d.threshold, 4)} for d in self.detectors],
            "baseline": {f: {"mean": round(float(m), 3), "std": round(float(s), 3)}
                         for f, m, s in zip(RAW_FEATURES, self.pre.raw_mean, self.pre.raw_std)},
        }


class ModelRegistry:
    """Holds one fitted model per service; persists with joblib."""

    def __init__(self, model_dir: str):
        self.dir = Path(model_dir)
        self.models: dict[str, ServiceAnomalyModel] = {}
        self.lock = threading.Lock()

    def get(self, service: str) -> ServiceAnomalyModel | None:
        return self.models.get(service) or self.load(service)

    def train(self, service: str, rows: list[dict], stamps: list[datetime], source: str) -> ServiceAnomalyModel:
        if len(rows) < 30:
            raise ValueError(f"need at least 30 samples to train, got {len(rows)}")
        model = ServiceAnomalyModel(service, source, datetime.now(timezone.utc), len(rows)).fit(rows, stamps)
        with self.lock:
            self.models[service] = model
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            safe_name = service.replace(":", "_").replace("/", "_")
            joblib.dump(model, self.dir / f"{safe_name}.joblib")
        except Exception:
            pass
        return model

    def load(self, service: str) -> ServiceAnomalyModel | None:
        safe_name = service.replace(":", "_").replace("/", "_")
        path = self.dir / f"{safe_name}.joblib"
        if path.exists():
            try:
                model = joblib.load(path)
                with self.lock:
                    self.models[service] = model
                return model
            except Exception:
                return None
        return None

    def train_simulated_baseline(self, service: str, n: int = 1440, seed: int = 7) -> ServiceAnomalyModel:
        """Train on SIMULATED normal telemetry spanning 24h (used when no history exists)."""
        import random

        from app.monitoring.simulator import PROFILES, generate_sample

        rng = random.Random(seed)
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        stamps = [start + timedelta(seconds=i * 86400 / n) for i in range(n)]
        rows = [generate_sample(PROFILES[service], ts, rng) for ts in stamps]
        return self.train(service, rows, stamps, "simulated_baseline")
