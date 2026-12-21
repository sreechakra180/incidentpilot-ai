"""Process-wide singletons (kept in one place to avoid import cycles)."""
from app.core.config import get_settings
from app.ml.anomaly_detection import ModelRegistry, ServiceAnomalyModel
from app.monitoring.metrics_collector import REAL_SERVICE_NAME
from app.monitoring.simulator import TelemetrySimulator

model_registry = ModelRegistry(get_settings().model_dir)
simulator = TelemetrySimulator()


def model_for(svc) -> ServiceAnomalyModel | None:
    """Model of a service. Only the built-in demo and host services use a model stored under their bare name,
    so a tenant's service is never scored against another project's baseline."""
    built_in = svc.is_simulated or svc.name == REAL_SERVICE_NAME
    return model_registry.get(f"{svc.project_id}:{svc.name}") or (model_registry.get(svc.name) if built_in else None)
