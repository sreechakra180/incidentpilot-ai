"""Evaluation on REAL telemetry: the public RCAEval RE1 benchmark (Pham et al., CC-BY-4.0).

RE1 was recorded from microservice systems running on Kubernetes. Each case has an injected fault
(cpu, mem, disk, delay, loss) and a labelled root-cause service. Used here:
  RE1-OB  Online Boutique, 125 cases  - development set: constants in ml/root_cause.py were chosen on it
  RE1-SS  Sock Shop,       125 cases  - held out: scored only with the frozen method

Run from backend/ (downloads nothing unless --download is given):
  python -m app.ml.benchmark --download      # 110 MB from zenodo.org, md5-checked
  python -m app.ml.benchmark                 # rewrites app/ml/benchmark_results.json

What it does NOT show: the faults are injected, not organic outages, and RE1 has no logs, so log
novelty, deployment and Kubernetes evidence are not measured by it.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.core.config import BACKEND_DIR
from app.ml.anomaly_detection import ServiceAnomalyModel
from app.ml.feature_engineering import RAW_FEATURES
from app.ml.root_cause import detect_change, rank_root_causes

DATA_DIR = BACKEND_DIR / "data" / "benchmarks" / "rcaeval"
RESULTS_PATH = Path(__file__).with_name("benchmark_results.json")
SOURCE = "https://zenodo.org/records/14590730"
WINDOW_S = 600  # RCAEval protocol: 10 minutes either side of the fault
SAMPLE_S = 5  # the platform samples every 5 s; the recordings are 1 s
IGNORED = {"PassthroughCluster", "main", "frontend-external", "istio-init", "time"}  # mesh plumbing / load generator
# recorded column suffix -> (platform feature, unit factor)
COLUMNS = {"cpu": ("cpu", 1.0), "mem": ("memory", 1 / 1048576), "load": ("network", 1.0), "workload": ("network", 1.0),
           "latency": ("latency_ms", 1000.0), "latency-90": ("latency_ms", 1000.0), "error": ("error_rate", 1.0)}
# Published architecture of each demo application (what Service.dependencies holds in production).
DATASETS = {
    "RE1-OB": {
        "title": "Online Boutique", "role": "development", "file": "data.csv", "md5": "47cce26ed24140e8974e68f9db2a5e9c",
        "dependencies": {
            "frontend": ["adservice", "cartservice", "checkoutservice", "currencyservice", "productcatalogservice",
                         "recommendationservice", "shippingservice"],
            "checkoutservice": ["cartservice", "currencyservice", "emailservice", "paymentservice",
                                "productcatalogservice", "shippingservice"],
            "cartservice": ["redis"], "recommendationservice": ["productcatalogservice"]}},
    "RE1-SS": {
        "title": "Sock Shop", "role": "held_out", "file": "simple_data.csv", "md5": "d2b15cbd3bb3cf6ec5f3cc65f7fac225",
        "dependencies": {
            "front-end": ["carts", "catalogue", "orders", "user", "session-db"], "carts": ["carts-db"],
            "catalogue": ["catalogue-db"], "user": ["user-db"],
            "orders": ["orders-db", "carts", "payment", "shipping", "user"], "shipping": ["rabbitmq"],
            "queue-master": ["rabbitmq"]}},
}


def download() -> None:
    import httpx

    from app.core.http import tls_verify

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, spec in DATASETS.items():
        path = DATA_DIR / f"{name}.zip"
        if path.exists() and hashlib.md5(path.read_bytes()).hexdigest() == spec["md5"]:
            continue
        digest = hashlib.md5()
        part = path.with_suffix(".part")
        with httpx.stream("GET", f"https://zenodo.org/api/records/14590730/files/{name}.zip/content", timeout=120,
                          follow_redirects=True, verify=tls_verify()) as r, part.open("wb") as fh:
            r.raise_for_status()
            for chunk in r.iter_bytes():
                digest.update(chunk)
                fh.write(chunk)
        if digest.hexdigest() != spec["md5"]:
            part.unlink()
            raise RuntimeError(f"{name}.zip failed its checksum")
        part.replace(path)


def load_cases(name: str):
    """Yield {service, fault, inject, time, series: {svc: {feature: values}}}, read straight from the zip."""
    spec = DATASETS[name]
    with zipfile.ZipFile(DATA_DIR / f"{name}.zip") as z:
        for member in sorted(m for m in z.namelist() if m.endswith("/" + spec["file"])):
            service, fault = member.split("/")[1].rsplit("_", 1)
            inject = float(z.read(member.replace(spec["file"], "inject_time.txt")).split()[0])
            reader = csv.reader(io.TextIOWrapper(z.open(member), "utf8"))
            header = next(reader)
            data = np.array([[float(v) if v not in ("", "nan", "NaN") else np.nan for v in r] for r in reader])
            series: dict[str, dict[str, np.ndarray]] = {}
            for i, col in enumerate(header):
                svc, _, suffix = col.rpartition("_")
                if suffix in COLUMNS and svc and svc not in IGNORED:
                    feature, factor = COLUMNS[suffix]
                    series.setdefault(svc, {})[feature] = data[:, i] * factor
            yield {"service": service, "fault": fault, "inject": inject, "time": data[:, 0], "series": series}


def _windowed(case: dict, onset: float):
    keep = (case["time"] >= onset - WINDOW_S) & (case["time"] < onset + WINDOW_S)
    return case["time"][keep], {s: {f: v[keep] for f, v in m.items()} for s, m in case["series"].items()}


def rank(case: dict, onset: float, dependencies: dict) -> list[str]:
    t, series = _windowed(case, onset)
    # threshold=0: the benchmark needs every service ranked, not only those with a significant change
    changes = {s: {f: c for f, v in m.items() if (c := detect_change(f, t, v, onset, threshold=0))} for s, m in series.items()}
    return [c.service for c in rank_root_causes(changes, dependencies)]


def rank_max_z(case: dict, onset: float) -> list[str]:
    """Baseline for comparison: highest single robust z-score after onset (the BARO scoring rule)."""
    t, series = _windowed(case, onset)
    best = {}
    for s, m in series.items():
        for v in m.values():
            before, after = v[t < onset], v[t >= onset]
            if np.isnan(before).all() or np.isnan(after).all():
                continue
            iqr = np.subtract(*np.nanpercentile(before, [75, 25])) or 1.0
            best[s] = max(best.get(s, -np.inf), float(np.nanmax((after - np.nanmedian(before)) / iqr)))
    return sorted(best, key=lambda s: -best[s])


def _accuracy(positions: list[int]) -> dict:
    p = np.array(positions)
    return {"ac@1": round(float((p < 1).mean()), 3), "ac@3": round(float((p < 3).mean()), 3),
            "avg@5": round(float(np.mean([(p < k).mean() for k in range(1, 6)])), 3), "cases": len(p)}


def _position(ranking: list[str], service: str) -> int:
    return ranking.index(service) if service in ranking else 10 ** 6


def _alarm(flags: np.ndarray, stamps: np.ndarray, need: int = 3, window: int = 5) -> tuple[float, float] | None:
    """The platform's incident rule. Returns (time of the first anomalous sample, time the incident opens)."""
    for i in range(len(flags)):
        lo = max(0, i - window + 1)
        if flags[lo:i + 1].sum() >= need:
            return float(stamps[lo + int(np.argmax(flags[lo:i + 1]))]), float(stamps[i])
    return None


def detect(case: dict) -> dict:
    """Train each service's detector on the first 2/3 of the healthy period; test on the rest and on the fault."""
    t, inject = case["time"][::SAMPLE_S], case["inject"]
    healthy = np.flatnonzero(t < inject)
    train, normal = np.split(healthy, [len(healthy) * 2 // 3])
    faulty = np.flatnonzero((t >= inject) & (t < inject + WINDOW_S))
    false_alarm, first, tp, fn, fp, tn = False, None, 0, 0, 0, 0
    for svc, metrics in case["series"].items():
        cols = {f: v[::SAMPLE_S] for f, v in metrics.items()}

        def rows(idx):
            return ([{f: (None if f not in cols or np.isnan(cols[f][i]) else float(cols[f][i])) for f in RAW_FEATURES} for i in idx],
                    [datetime.fromtimestamp(t[i], tz=timezone.utc) for i in idx])
        model = ServiceAnomalyModel(svc, "historical", datetime.now(timezone.utc), len(train)).fit(*rows(train))
        flags = np.array([d.is_anomaly for d in model.score_batch(*rows(np.concatenate([normal, faulty])))])
        f_norm, f_fault = flags[:len(normal)], flags[len(normal):]
        false_alarm |= _alarm(f_norm, t[normal]) is not None
        hit = _alarm(f_fault, t[faulty])
        if hit and (first is None or hit[1] < first[1]):
            first = hit
        if svc == case["service"]:
            tp, fn, fp, tn = int(f_fault.sum()), int((~f_fault).sum()), int(f_norm.sum()), int((~f_norm).sum())
    return {"false_alarm": false_alarm, "first": first, "counts": (tp, fn, fp, tn)}


def run(name: str) -> dict:
    deps = DATASETS[name]["dependencies"]
    pos: dict[str, list[int]] = {k: [] for k in ("ours", "no_graph", "max_z", "end_to_end")}
    by_fault: dict[str, list[int]] = {}
    delays, false_alarms, counts, n = [], 0, np.zeros(4, dtype=int), 0
    for case in load_cases(name):
        n += 1
        truth = case["service"]
        p = _position(rank(case, case["inject"], deps), truth)
        pos["ours"].append(p)
        by_fault.setdefault(case["fault"], []).append(p)
        pos["no_graph"].append(_position(rank(case, case["inject"], {}), truth))
        pos["max_z"].append(_position(rank_max_z(case, case["inject"]), truth))
        d = detect(case)
        false_alarms += d["false_alarm"]
        counts += d["counts"]
        if d["first"]:
            delays.append(d["first"][1] - case["inject"])
            pos["end_to_end"].append(_position(rank(case, d["first"][0], deps), truth))
        else:
            pos["end_to_end"].append(10 ** 6)  # a missed fault is a missed root cause
    tp, fn, fp, tn = (int(x) for x in counts)
    precision, recall = tp / max(1, tp + fp), tp / max(1, tp + fn)
    return {
        "dataset": name, "system": DATASETS[name]["title"], "role": DATASETS[name]["role"], "cases": n,
        "root_cause": {"known_onset": _accuracy(pos["ours"]), "end_to_end": _accuracy(pos["end_to_end"]),
                       "by_fault": {f: _accuracy(v) for f, v in sorted(by_fault.items())},
                       "baselines": {"without_dependency_graph": _accuracy(pos["no_graph"]),
                                     "max_robust_z": _accuracy(pos["max_z"])}},
        "detection": {"faults_detected": len(delays), "detection_rate": round(len(delays) / n, 3),
                      "median_time_to_detect_s": float(np.median(delays)) if delays else None,
                      "healthy_periods_with_false_alarm": false_alarms, "false_alarm_rate": round(false_alarms / n, 3),
                      "point_level_root_service": {"precision": round(precision, 3), "recall": round(recall, 3),
                                                   "f1": round(2 * precision * recall / max(1e-9, precision + recall), 3),
                                                   "tp": tp, "fp": fp, "tn": tn, "fn": fn}},
    }


def load_results() -> dict | None:
    return json.loads(RESULTS_PATH.read_text(encoding="utf8")) if RESULTS_PATH.exists() else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--download", action="store_true", help="fetch the two archives (110 MB) from zenodo.org first")
    ap.add_argument("--dataset", choices=list(DATASETS), help="score one dataset and print it; results file untouched")
    args = ap.parse_args()
    if args.download:
        download()
    if args.dataset:
        print(json.dumps(run(args.dataset), indent=2))
        return
    out = {"source": SOURCE, "citation": "RCAEval RE1, CC-BY-4.0", "telemetry": "real, recorded from Kubernetes deployments",
           "faults": "injected", "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "results": [run(n) for n in DATASETS]}
    RESULTS_PATH.write_text(json.dumps(out, indent=2) + "\n", encoding="utf8", newline="\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
