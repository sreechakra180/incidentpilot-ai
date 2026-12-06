"""Process-wide singletons (kept in one place to avoid import cycles)."""
from app.core.config import get_settings
from app.ml.anomaly_detection import ModelRegistry
from app.monitoring.simulator import TelemetrySimulator

model_registry = ModelRegistry(get_settings().model_dir)
simulator = TelemetrySimulator()
