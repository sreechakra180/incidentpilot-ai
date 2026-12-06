"""Anomaly detection tests on SYNTHETIC labelled simulator data."""
from datetime import datetime, timezone

import pytest

from app.ml.anomaly_detection import ModelRegistry
from app.ml.evaluation import evaluate
from app.monitoring.simulator import PROFILES, generate_labeled_dataset, generate_sample


@pytest.fixture(scope="module")
def registry(tmp_path_factory):
    reg = ModelRegistry(str(tmp_path_factory.mktemp("models")))
    for name in ("orders-service", "payments-service"):
        reg.train_simulated_baseline(name)
    return reg


def test_flags_injected_fault(registry):
    m = registry.get("orders-service")
    now = datetime.now(timezone.utc)
    bad = {**generate_sample(PROFILES["orders-service"], now, __import__("random").Random(1)),
           "latency_ms": 4000.0, "error_rate": 35.0, "db_connections": 30.0}
    det = m.score_batch([bad], [now])[0]
    assert det.is_anomaly
    top = sorted(det.contributions, key=lambda k: -abs(det.contributions[k]))[:3]
    assert {"latency_ms", "error_rate"} & set(top)


def test_low_false_positive_rate_on_normal(registry):
    import random

    m = registry.get("payments-service")
    rng = random.Random(99)
    now = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)
    dets = m.score_batch([generate_sample(PROFILES["payments-service"], now, rng) for _ in range(500)], [now] * 500)
    assert sum(d.is_anomaly for d in dets) / 500 < 0.03


def test_evaluation_reports_synthetic_dataset(registry):
    rows, stamps, labels = generate_labeled_dataset("orders-service", 300, 30, seed=5)
    res = evaluate(registry.get("orders-service"), rows, stamps, labels)
    assert res["dataset"] == "synthetic_labelled_simulator"
    assert 0 <= res["precision"] <= 1 and 0 <= res["recall"] <= 1
    assert res["recall"] >= 0.8  # measured on synthetic data only


def test_registry_persists_and_loads(registry, tmp_path):
    reg2 = ModelRegistry(str(registry.dir))
    assert reg2.load("orders-service") is not None


def test_train_rejects_tiny_dataset(registry):
    with pytest.raises(ValueError):
        registry.train("x", [{"cpu": 1.0}] * 5, [datetime.now(timezone.utc)] * 5, "historical")


def test_physical_detector_flags_overheat():
    from app.services.physical_service import PhysicalCollector

    pc = PhysicalCollector()
    from app.monitoring.physical_simulator import ASSETS

    pc._train("rack-04", ASSETS["rack-04"])
    th = {"temperature": [20, 25], "humidity": [40, 60], "vibration": [None, 2.8]}
    hot = pc.detect("rack-04", {"temperature": 38.0, "humidity": 41.0, "vibration": 0.8}, th)
    ok = pc.detect("rack-04", {"temperature": 22.4, "humidity": 47.0, "vibration": 0.8}, th)
    assert any(d["metric"] == "temperature" and d["severity"] in ("high", "critical") for d in hot)
    assert ok == []
