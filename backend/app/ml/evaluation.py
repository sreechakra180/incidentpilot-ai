"""Model evaluation on LABELLED data.

The only labelled data available is synthetic data from the simulator (fault-injected samples
are label 1). Results are reported as such and must not be presented as production accuracy.
"""
from __future__ import annotations

import numpy as np
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score

from app.ml.anomaly_detection import ServiceAnomalyModel


def evaluate(model: ServiceAnomalyModel, rows: list[dict], stamps, labels: list[int]) -> dict:
    y = np.array(labels)
    dets = model.score_batch(rows, stamps)
    pred = np.array([int(d.is_anomaly) for d in dets])
    scores = np.array([d.score for d in dets])
    result = {
        "service": model.service,
        "model_version": model.version,
        "n_samples": int(len(y)),
        "n_positive": int(y.sum()),
        "dataset": "synthetic_labelled_simulator",
    }
    if y.sum() == 0:
        fp = int(pred.sum())
        result.update({"note": "no labelled anomalies for this service; only false-positive rate measurable",
                       "false_positive_rate": round(fp / len(y), 4)})
        return result
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    result.update({
        "precision": round(float(precision_score(y, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y, pred, zero_division=0)), 4),
        "roc_auc_if_score": round(float(roc_auc_score(y, scores)), 4),
        "false_positive_rate": round(float(fp / max(1, fp + tn)), 4),
        "confusion_matrix": {"tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)},
    })
    return result
