"""SIMULATED telemetry for demo services, with fault injection.

Everything produced here is labelled `is_simulated=True` downstream. The simulator is the
"production environment" that the AI on-call engineer watches and remediates in demo mode.
"""
from __future__ import annotations

import math
import random
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

FEATURES = ["cpu", "memory", "disk", "network", "latency_ms", "error_rate", "db_connections"]
_CAPS = {"cpu": 100.0, "memory": 100.0, "disk": 100.0, "error_rate": 100.0}


@dataclass
class ServiceProfile:
    name: str
    display_name: str
    kind: str
    version: str
    replicas: int
    dependencies: list[str]
    config: dict
    baseline: dict[str, tuple[float, float]]  # feature -> (mean, std)


PROFILES: dict[str, ServiceProfile] = {
    p.name: p
    for p in [
        ServiceProfile(
            "api-gateway", "API Gateway", "api", "5.2.0", 3, ["orders-service", "payments-service"],
            {"runtime": "NGINX 1.27", "worker_threads": 256},
            {"cpu": (35, 4), "memory": (45, 3), "disk": (30, 0.4), "network": (120, 15),
             "latency_ms": (45, 6), "error_rate": (0.3, 0.12), "db_connections": (0, 0)},
        ),
        ServiceProfile(
            "orders-service", "Orders Service", "api", "2.4.0", 2, ["postgres-primary", "redis-cache"],
            {"runtime": "Python 3.12 / SQLAlchemy 2.0", "pool_size": 20, "max_overflow": 10, "pool_timeout_s": 30},
            {"cpu": (40, 5), "memory": (55, 3), "disk": (35, 0.4), "network": (80, 10),
             "latency_ms": (120, 15), "error_rate": (0.5, 0.18), "db_connections": (8, 2)},
        ),
        ServiceProfile(
            "payments-service", "Payments Service", "api", "3.0.4", 2, ["postgres-primary"],
            {"runtime": "Python 3.12 / FastAPI", "pool_size": 10, "max_overflow": 5, "heap_limit_mb": 2048},
            {"cpu": (30, 4), "memory": (50, 3), "disk": (32, 0.4), "network": (60, 8),
             "latency_ms": (90, 10), "error_rate": (0.4, 0.15), "db_connections": (5, 1.5)},
        ),
        ServiceProfile(
            "postgres-primary", "PostgreSQL Primary", "database", "16.4", 1, [],
            {"runtime": "PostgreSQL 16", "max_connections": 100, "superuser_reserved_connections": 3},
            {"cpu": (25, 4), "memory": (60, 2), "disk": (55, 0.3), "network": (40, 6),
             "latency_ms": (4, 1), "error_rate": (0.05, 0.03), "db_connections": (35, 5)},
        ),
        ServiceProfile(
            "redis-cache", "Redis Cache", "cache", "7.2.5", 1, [],
            {"runtime": "Redis 7.2", "maxmemory_mb": 1024},
            {"cpu": (15, 3), "memory": (40, 2), "disk": (10, 0.2), "network": (90, 12),
             "latency_ms": (1, 0.3), "error_rate": (0.02, 0.01), "db_connections": (0, 0)},
        ),
    ]
}


@dataclass
class ScenarioDef:
    key: str
    title: str
    description: str
    primary_service: str
    # service -> feature -> peak value at full intensity
    effects: dict[str, dict[str, float]]
    # service -> list of (level, message) emitted while active
    logs: dict[str, list[tuple[str, str]]]
    resolved_by: list[str]  # allow-listed action types that clear it
    deployment: dict | None = None  # deployment that precedes the fault


SCENARIOS: dict[str, ScenarioDef] = {
    s.key: s
    for s in [
        ScenarioDef(
            key="db_pool_exhaustion",
            title="PostgreSQL connection pool exhaustion",
            description="A new orders-service release leaks DB sessions; the pool and PostgreSQL connection slots fill up.",
            primary_service="orders-service",
            effects={
                "orders-service": {"db_connections": 30, "latency_ms": 2600, "error_rate": 14, "cpu": 55},
                "postgres-primary": {"db_connections": 99, "cpu": 48, "latency_ms": 22},
                "api-gateway": {"latency_ms": 900, "error_rate": 6},
            },
            logs={
                "orders-service": [
                    ("ERROR", "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached, connection timed out, timeout 30.00"),
                    ("ERROR", "GET /api/orders 503 - could not acquire database connection within 30s"),
                    ("WARN", "Slow request: POST /api/orders took 2843ms"),
                ],
                "postgres-primary": [
                    ("FATAL", "sorry, too many clients already"),
                    ("FATAL", "remaining connection slots are reserved for non-replication superuser connections"),
                ],
                "api-gateway": [("WARN", "upstream orders-service responded 503 (connection timed out)")],
            },
            resolved_by=["rollback_deployment", "restart_service"],
            deployment={"service": "orders-service", "version": "2.4.1",
                        "summary": "Refactor order repository: sessions opened per batch export job (async workers)"},
        ),
        ScenarioDef(
            key="memory_leak",
            title="Memory leak in payments-service",
            description="Heap usage grows steadily until workers are OOM-killed.",
            primary_service="payments-service",
            effects={"payments-service": {"memory": 97, "latency_ms": 650, "error_rate": 4.5, "cpu": 52}},
            logs={"payments-service": [
                ("WARN", "GC overhead high: heap usage at 93% of 2048MB limit"),
                ("ERROR", "Worker pid=412 was killed: OOMKilled (exit code 137)"),
                ("WARN", "Slow request: POST /v1/charge took 1210ms"),
            ]},
            resolved_by=["restart_service"],
        ),
        ScenarioDef(
            key="cpu_saturation",
            title="CPU saturation on api-gateway",
            description="Traffic surge saturates gateway workers; requests queue up.",
            primary_service="api-gateway",
            effects={"api-gateway": {"cpu": 97, "latency_ms": 1100, "error_rate": 3.5, "network": 260}},
            logs={"api-gateway": [
                ("WARN", "worker thread pool saturated (256/256 busy), queueing requests"),
                ("ERROR", "upstream request timeout after 1000ms"),
            ]},
            resolved_by=["scale_service"],
        ),
        ScenarioDef(
            key="rack_thermal_throttling",
            title="CPU thermal throttling on hosts in Server Rack 04",
            description="Software-side symptom of the rack_overheating physical scenario: hosts in rack-04 throttle CPU.",
            primary_service="payments-service",
            effects={"payments-service": {"latency_ms": 420, "cpu": 78, "error_rate": 2.5}},
            logs={"payments-service": [
                ("WARN", "CPU thermal throttling detected on host dc1-r04-n2 (package temperature 96C)"),
                ("WARN", "Slow request: POST /v1/charge took 640ms"),
            ]},
            resolved_by=[],  # cleared only when physical cooling is restored
        ),
        ScenarioDef(
            key="bad_deployment",
            title="Error spike after payments-service deployment",
            description="Release 3.1.0 introduces a null-handling regression in the charge handler.",
            primary_service="payments-service",
            effects={"payments-service": {"error_rate": 23, "latency_ms": 320},
                     "api-gateway": {"error_rate": 5}},
            logs={"payments-service": [
                ("ERROR", "POST /v1/charge 500 Internal Server Error - AttributeError: 'NoneType' object has no attribute 'currency'"),
                ("ERROR", "Unhandled exception in charge handler (release 3.1.0)"),
            ]},
            resolved_by=["rollback_deployment"],
            deployment={"service": "payments-service", "version": "3.1.0",
                        "summary": "Upgrade payment provider SDK to v5 and refactor charge handler"},
        ),
    ]
}

_INFO_LOGS = [
    "GET /health 200 2ms",
    "request served route={route} status=200",
    "cache hit ratio=0.94",
    "background job completed in {ms}ms",
]


@dataclass
class ActiveScenario:
    definition: ScenarioDef
    started_tick: int
    intensity: float = 0.0


@dataclass
class ServiceState:
    profile: ServiceProfile
    version: str
    replicas: int
    previous_versions: list[str] = field(default_factory=list)


def diurnal_factor(ts: datetime) -> float:
    hour = ts.hour + ts.minute / 60
    return 1.0 + 0.12 * math.sin(2 * math.pi * (hour - 6) / 24)


def generate_sample(profile: ServiceProfile, ts: datetime, rng: random.Random,
                    effects: dict[str, float] | None = None, intensity: float = 0.0,
                    replica_factor: float = 1.0) -> dict[str, float]:
    """Pure function: one telemetry sample for a service at time ts."""
    d = diurnal_factor(ts)
    sample: dict[str, float] = {}
    for feat in FEATURES:
        mean, std = profile.baseline[feat]
        if feat in ("cpu", "network", "latency_ms"):
            mean *= d
        if feat == "cpu":
            mean *= replica_factor
        value = rng.gauss(mean, std) if std > 0 else mean
        if effects and feat in effects:
            value = value + intensity * (effects[feat] - mean)
            value += rng.gauss(0, max(std, abs(effects[feat]) * 0.02))
        value = max(0.0, value)
        if feat in _CAPS:
            value = min(_CAPS[feat], value)
        sample[feat] = round(value, 3)
    return sample


class TelemetrySimulator:
    """Thread-safe in-memory simulator of the demo environment."""

    RAMP_TICKS = 3

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.lock = threading.RLock()
        self.tick_count = 0
        self.services = {n: ServiceState(p, p.version, p.replicas) for n, p in PROFILES.items()}
        self.active: dict[str, ActiveScenario] = {}
        self.pending_events: list[dict] = []  # deployments etc. for the persistence layer

    # ---------- fault injection ----------
    def inject(self, key: str) -> ScenarioDef:
        if key not in SCENARIOS:
            raise KeyError(key)
        with self.lock:
            sd = SCENARIOS[key]
            if sd.deployment:
                st = self.services[sd.deployment["service"]]
                st.previous_versions.append(st.version)
                prev, st.version = st.version, sd.deployment["version"]
                self.pending_events.append({"type": "deployment", "service": st.profile.name,
                                            "version": st.version, "previous_version": prev,
                                            "summary": sd.deployment["summary"]})
            self.active[key] = ActiveScenario(sd, self.tick_count)
            return sd

    def clear(self, key: str | None = None) -> list[str]:
        with self.lock:
            keys = [key] if key else list(self.active)
            for k in keys:
                self.active.pop(k, None)
            return keys

    def reset(self) -> None:
        with self.lock:
            self.active.clear()
            self.services = {n: ServiceState(p, p.version, p.replicas) for n, p in PROFILES.items()}

    # ---------- remediation hooks (only allow-listed actions call these) ----------
    def _resolve(self, service: str, action_type: str) -> list[str]:
        resolved = []
        for k, sc in list(self.active.items()):
            d = sc.definition
            target = d.deployment["service"] if (action_type == "rollback_deployment" and d.deployment) else d.primary_service
            if action_type in d.resolved_by and target == service:
                self.active.pop(k)
                resolved.append(k)
        return resolved

    def restart_service(self, service: str) -> dict:
        with self.lock:
            resolved = self._resolve(service, "restart_service")
            return {"service": service, "restarted": True, "resolved_scenarios": resolved}

    def scale_service(self, service: str, replicas: int) -> dict:
        with self.lock:
            st = self.services[service]
            before, st.replicas = st.replicas, replicas
            resolved = self._resolve(service, "scale_service") if replicas > before else []
            return {"service": service, "replicas_before": before, "replicas_after": replicas,
                    "resolved_scenarios": resolved}

    def rollback_deployment(self, service: str) -> dict:
        with self.lock:
            st = self.services[service]
            if not st.previous_versions:
                return {"service": service, "rolled_back": False, "reason": "no previous version recorded"}
            bad, st.version = st.version, st.previous_versions.pop()
            resolved = self._resolve(service, "rollback_deployment")
            return {"service": service, "rolled_back": True, "from_version": bad, "to_version": st.version,
                    "resolved_scenarios": resolved}

    # ---------- telemetry ----------
    def step(self, now: datetime | None = None) -> list[dict]:
        """Advance one tick. Returns [{service, sample, logs:[(level,msg)]}]."""
        now = now or datetime.now(timezone.utc)
        with self.lock:
            self.tick_count += 1
            for sc in self.active.values():
                elapsed = self.tick_count - sc.started_tick
                sc.intensity = min(1.0, elapsed / self.RAMP_TICKS)
            out = []
            for name, st in self.services.items():
                effects: dict[str, float] = {}
                intensity = 0.0
                logs: list[tuple[str, str]] = []
                for sc in self.active.values():
                    eff = sc.definition.effects.get(name)
                    if eff:
                        effects.update(eff)
                        intensity = max(intensity, sc.intensity)
                        for level, msg in sc.definition.logs.get(name, []):
                            if self.rng.random() < 0.35 + 0.6 * sc.intensity:
                                logs.append((level, msg))
                replica_factor = st.profile.replicas / max(1, st.replicas)
                sample = generate_sample(st.profile, now, self.rng, effects or None, intensity, replica_factor)
                if self.rng.random() < 0.5:
                    tmpl = self.rng.choice(_INFO_LOGS)
                    logs.append(("INFO", tmpl.format(route="/api/" + name.split("-")[0], ms=self.rng.randint(20, 400))))
                out.append({"service": name, "sample": sample, "logs": logs})
            return out

    def drain_events(self) -> list[dict]:
        with self.lock:
            ev, self.pending_events = self.pending_events, []
            return ev

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "tick": self.tick_count,
                "active_scenarios": [
                    {"key": k, "title": s.definition.title, "primary_service": s.definition.primary_service,
                     "intensity": round(s.intensity, 2)} for k, s in self.active.items()
                ],
                "services": {n: {"version": s.version, "replicas": s.replicas} for n, s in self.services.items()},
            }


def generate_labeled_dataset(service: str, n_normal: int, n_anomalous: int, seed: int,
                             start: datetime | None = None) -> tuple[list[dict], list[datetime], list[int]]:
    """Labelled synthetic dataset for one service (label 1 = fault injected)."""
    from datetime import timedelta

    rng = random.Random(seed)
    profile = PROFILES[service]
    start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
    faults = [s for s in SCENARIOS.values() if service in s.effects]
    rows, stamps, labels = [], [], []
    total = n_normal + n_anomalous
    anomalous_idx = set(rng.sample(range(total), n_anomalous)) if faults else set()
    for i in range(total):
        ts = start + timedelta(seconds=i * (86400 / max(1, total)))
        if i in anomalous_idx:
            sc = rng.choice(faults)
            rows.append(generate_sample(profile, ts, rng, sc.effects[service], rng.uniform(0.4, 1.0)))
            labels.append(1)
        else:
            rows.append(generate_sample(profile, ts, rng))
            labels.append(0)
        stamps.append(ts)
    return rows, stamps, labels
