"""Cyberwave Physical AI integration (digital twins, telemetry, simulated robot inspection)."""
from app.integrations.cyberwave.client import (  # noqa: F401
    CyberwaveAuthError,
    CyberwaveError,
    CyberwaveNotConfigured,
    SafetyViolation,
    cyberwave,
)
