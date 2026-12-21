"""Statistical root-cause ranking. No failure signatures, no text patterns.

Input is what was measured: per-service metric series, the time the incident started, and the service
dependency graph. The method:

1. `detect_change`: robust shift of each metric after onset, in units of its own pre-incident spread
   (median / IQR), plus the time at which the metric left its normal band.
2. `rank_root_causes`: blame flows down the dependency graph. A caller whose latency or errors moved
   together with a dependency is (partly) explained by that dependency, so its symptom score is
   discounted; resource changes (cpu, memory, disk, connections) are local and never discounted.
   Scores are compared on a log scale: a caller often sees a fault far more strongly than the callee
   that has it (e.g. packet loss), so magnitude alone must not decide.

The same functions run in production (agents/rca_agent.py) and in the benchmark
(ml/benchmark.py), so the published numbers measure the code that investigates incidents.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

SYMPTOM_FEATURES = {"latency_ms", "error_rate", "network"}  # travel from a dependency to its callers
CALLER_DRIVEN_FEATURES = {"db_connections"}  # opened by callers, so a caller's surge explains the database's
MIN_BASELINE = 8  # samples needed on each side of the onset before a change is asserted
MIN_AFTER = 3
CHANGE_THRESHOLD = 3.0  # robust z below this is ordinary variation
REL_FLOOR = 0.05  # spread is never taken to be tighter than 5% of the typical value ...
# ... nor tighter than these absolute amounts, in each feature's own unit
ABS_FLOOR = {"cpu": 1.0, "memory": 1.0, "disk": 0.5, "network": 1.0, "latency_ms": 2.0, "error_rate": 0.2, "db_connections": 1.0}


@dataclass
class MetricChange:
    feature: str
    score: float  # robust z-score of the shift
    direction: str  # up | down
    baseline: float
    current: float
    onset: float  # epoch seconds when the metric left its normal band

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Candidate:
    service: str
    score: float  # log-scaled shift left over after the dependencies' share is removed
    feature: str  # metric that drives the ranking
    driver: str  # best mechanistic explanation: the service's own resource change if it has one
    explained_by: list[str] = field(default_factory=list)  # dependencies that account for part of the symptoms


def detect_change(feature: str, ts, values, onset: float, abs_floor: float | None = None,
                  threshold: float = CHANGE_THRESHOLD) -> MetricChange | None:
    """Compare a metric before and after `onset`. None when there is too little data or no real shift."""
    t, v = np.asarray(ts, dtype=float), np.asarray(values, dtype=float)
    ok = ~np.isnan(v)
    t, v = t[ok], v[ok]
    before, after = v[t < onset], v[t >= onset]
    if len(before) < MIN_BASELINE or len(after) < MIN_AFTER:
        return None
    med = float(np.median(before))
    q75, q25 = np.percentile(before, [75, 25])
    floor = ABS_FLOOR.get(feature, 1e-9) if abs_floor is None else abs_floor
    spread = max(float(q75 - q25), REL_FLOOR * abs(med), floor)
    cur = float(np.median(after))
    score = abs(cur - med) / spread
    if score < threshold:
        return None
    sign = 1 if cur > med else -1
    out = np.flatnonzero((v - med) * sign / spread >= threshold)
    out = out[t[out] >= onset]
    return MetricChange(feature, round(score, 2), "up" if sign > 0 else "down", round(med, 4), round(cur, 4),
                        float(t[out[0]]) if len(out) else onset)


def rank_root_causes(changes: dict[str, dict[str, MetricChange]], dependencies: dict[str, list[str]]) -> list[Candidate]:
    """Rank services by the change that the rest of the system does NOT explain."""
    strength = {s: max((c.score for c in ch.values()), default=0.0) for s, ch in changes.items()}
    out = []
    for svc, ch in changes.items():
        if not ch:
            continue
        deps = [d for d in _downstream(svc, dependencies) if strength.get(d, 0) >= CHANGE_THRESHOLD]
        inherited = max((strength[d] for d in deps), default=0.0)
        residuals = {}
        for f, c in ch.items():
            explained = 0.0
            if f in SYMPTOM_FEATURES:
                explained = inherited
            elif f in CALLER_DRIVEN_FEATURES:
                explained = max((changes[s][f].score for s, ds in dependencies.items()
                                 if svc in ds and f in changes.get(s, {})), default=0.0)
            discount = CHANGE_THRESHOLD / (CHANGE_THRESHOLD + explained) if explained >= CHANGE_THRESHOLD else 1.0
            residuals[f] = float(np.log1p(c.score)) * discount
        top = max(residuals, key=residuals.get)
        own = [f for f in ch if f not in SYMPTOM_FEATURES and ch[f].direction == "up" and ch[f].score >= CHANGE_THRESHOLD]
        out.append(Candidate(svc, round(residuals[top], 3), top, max(own, key=residuals.get) if own else top,
                             sorted(deps, key=lambda d: -strength[d]) if top in SYMPTOM_FEATURES else []))
    return sorted(out, key=lambda c: -c.score)


def _downstream(svc: str, dependencies: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    stack = list(dependencies.get(svc, []))
    while stack:
        d = stack.pop()
        if d not in seen and d != svc:
            seen.add(d)
            stack.extend(dependencies.get(d, []))
    return seen
