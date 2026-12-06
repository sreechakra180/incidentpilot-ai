"""SIMULATED data-centre environmental telemetry (labelled source="simulated_generator").

Used because no real rack sensors are connected. Never presented as a real reading.
Demo thresholds (configurable) are not universal safety standards.
"""
from __future__ import annotations

import random
import threading
from dataclasses import dataclass, field


@dataclass
class PhysicalAssetDef:
    key: str
    name: str
    kind: str  # server_rack | cooling_unit | robot | camera
    zone: str
    baseline: dict[str, tuple[float, float]] = field(default_factory=dict)  # feature -> (mean, std)
    hosted_services: list[str] = field(default_factory=list)
    cooled_by: str | None = None


FEATURES = ["temperature", "humidity", "vibration"]

ASSETS: dict[str, PhysicalAssetDef] = {a.key: a for a in [
    *[PhysicalAssetDef(f"rack-{i:02d}", f"Server Rack {i:02d}", "server_rack", "hall-a" if i <= 3 else "hall-b",
                       {"temperature": (22.5, 0.5), "humidity": (47, 1.5), "vibration": (0.8, 0.12)},
                       hosted, "crac-01" if i <= 3 else "crac-02")
      for i, hosted in [(1, ["api-gateway"]), (2, ["orders-service"]), (3, ["redis-cache"]),
                        (4, ["payments-service", "orders-service"]), (5, ["postgres-primary"]), (6, [])]],
    PhysicalAssetDef("crac-01", "CRAC Unit 01 (Hall A)", "cooling_unit", "hall-a",
                     {"temperature": (18.0, 0.4), "humidity": (45, 1.5), "vibration": (1.6, 0.15)}),
    PhysicalAssetDef("crac-02", "CRAC Unit 02 (Hall B)", "cooling_unit", "hall-b",
                     {"temperature": (18.0, 0.4), "humidity": (45, 1.5), "vibration": (1.6, 0.15)}),
]}

# rack-04 overheats because CRAC-02 degrades (fan bearing fault → reduced airflow).
OVERHEAT_EFFECTS = {
    "rack-04": {"temperature": 38.0, "humidity": 41.0},
    "rack-05": {"temperature": 27.5},
    "crac-02": {"temperature": 24.0, "vibration": 6.5},
}


class PhysicalSimulator:
    RAMP_TICKS = 4

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.lock = threading.RLock()
        self.tick = 0
        self.overheat_started: int | None = None

    def inject_overheat(self) -> None:
        with self.lock:
            self.overheat_started = self.tick

    def restore_cooling(self) -> bool:
        with self.lock:
            active = self.overheat_started is not None
            self.overheat_started = None
            return active

    @property
    def active(self) -> bool:
        return self.overheat_started is not None

    def intensity(self) -> float:
        if self.overheat_started is None:
            return 0.0
        return min(1.0, (self.tick - self.overheat_started) / self.RAMP_TICKS)

    def sample(self, a: PhysicalAssetDef, effects: dict | None, intensity: float, rng=None) -> dict:
        rng = rng or self.rng
        out: dict = {}
        for f, (m, s) in a.baseline.items():
            v = rng.gauss(m, s)
            if effects and f in effects:
                v += intensity * (effects[f] - m)
            out[f] = round(max(0.0, v), 2)
        if a.kind == "cooling_unit":
            out["equipment_status"] = "degraded" if effects and intensity > 0.5 else "running"
        else:
            out["equipment_status"] = "online"
        out["sensor_connected"] = True
        return out

    def step(self) -> list[tuple[str, dict, list[tuple[str, str]]]]:
        with self.lock:
            self.tick += 1
            inten = self.intensity()
            res = []
            for key, a in ASSETS.items():
                eff = OVERHEAT_EFFECTS.get(key) if self.active else None
                logs: list[tuple[str, str]] = []
                if eff and inten > 0.5:
                    if key == "rack-04":
                        logs.append(("WARN", f"Rack inlet temperature high on {a.name}; server fans at 100% duty"))
                    if key == "crac-02":
                        logs.append(("ERROR", "CRAC-02 supply airflow below setpoint; fan motor vibration alarm"))
                res.append((key, self.sample(a, eff, inten), logs))
            return res
