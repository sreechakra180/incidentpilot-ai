"""ORM models. Timestamps are timezone-aware UTC."""
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(256), unique=True, index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(32), default="operator")  # legacy default; org role lives on OrganizationMember
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    password_hash: Mapped[str | None] = mapped_column(String(256), nullable=True)
    verification_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reset_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RefreshToken(TimestampMixin, Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    family_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_jti: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Organization(TimestampMixin, Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    plan: Mapped[str] = mapped_column(String(32), default="free")
    settings: Mapped[dict] = mapped_column(JSON, default=dict)


class OrganizationMember(TimestampMixin, Base):
    __tablename__ = "organization_members"
    __table_args__ = (Index("ix_org_member_unique", "organization_id", "user_id", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # super_admin | org_admin | sre_engineer | developer | viewer
    role: Mapped[str] = mapped_column(String(32), default="sre_engineer")
    organization: Mapped[Organization] = relationship()
    user: Mapped[User] = relationship()


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (Index("ix_project_org_slug", "organization_id", "slug", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    slug: Mapped[str] = mapped_column(String(64), index=True)
    environment: Mapped[str] = mapped_column(String(32), default="production")
    remediation_mode: Mapped[str] = mapped_column(String(16), default="read_only")  # read_only | enabled
    organization: Mapped[Organization] = relationship()


class Integration(TimestampMixin, Base):
    __tablename__ = "integrations"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # prometheus | loki | elasticsearch | kubernetes | opentelemetry | github
    name: Mapped[str] = mapped_column(String(128))
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # URL, query templates, etc. (never plaintext secrets)
    secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)  # core/crypto.py; never returned by the API
    state: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # polling cursors
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, default=30)
    last_status: Mapped[str] = mapped_column(String(32), default="unverified")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    project: Mapped[Project] = relationship()


class IngestionToken(TimestampMixin, Base):
    __tablename__ = "ingestion_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    token_prefix: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    project: Mapped[Project] = relationship()


class ConnectedApplication(TimestampMixin, Base):
    __tablename__ = "connected_applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    # local_agent | public_url | github_repo
    connection_type: Mapped[str] = mapped_column(String(32), index=True)
    environment: Mapped[str] = mapped_column(String(32), default="production")
    runtime: Mapped[str] = mapped_column(String(64), default="python")
    health_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    check_interval_seconds: Mapped[int] = mapped_column(Integer, default=30)
    repo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="pending")  # pending | connected | degraded | down
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    project: Mapped[Project] = relationship()


class AgentEnrollmentToken(TimestampMixin, Base):
    __tablename__ = "agent_enrollment_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    token_prefix: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    application_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentRegistration(TimestampMixin, Base):
    __tablename__ = "agent_registrations"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("connected_applications.id", ondelete="SET NULL"), nullable=True)
    agent_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    hostname: Mapped[str] = mapped_column(String(128))
    os_platform: Mapped[str] = mapped_column(String(64))
    agent_version: Mapped[str] = mapped_column(String(32), default="0.1.0")
    status: Mapped[str] = mapped_column(String(16), default="online")  # online | offline | revoked
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    monitored_processes: Mapped[list] = mapped_column(JSON, default=list)
    monitored_log_paths: Mapped[list] = mapped_column(JSON, default=list)


class Service(TimestampMixin, Base):
    __tablename__ = "services"
    __table_args__ = (Index("ix_service_project_name", "project_id", "name", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(64), index=True)
    display_name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32))  # api | database | cache | platform | facility
    environment: Mapped[str] = mapped_column(String(32), default="demo")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    replicas: Mapped[int] = mapped_column(Integer, default=2)
    status: Mapped[str] = mapped_column(String(16), default="healthy")  # healthy | degraded | down
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    dependencies: Mapped[list] = mapped_column(JSON, default=list)


class MetricSample(Base):
    __tablename__ = "metric_samples"
    __table_args__ = (Index("ix_metric_service_ts", "service_id", "timestamp"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    cpu: Mapped[float | None] = mapped_column(Float)
    memory: Mapped[float | None] = mapped_column(Float)
    disk: Mapped[float | None] = mapped_column(Float)
    network: Mapped[float | None] = mapped_column(Float)  # Mbps
    latency_ms: Mapped[float | None] = mapped_column(Float)
    error_rate: Mapped[float | None] = mapped_column(Float)  # percent
    db_connections: Mapped[float | None] = mapped_column(Float)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    service: Mapped[Service] = relationship()


class LogRecord(Base):
    __tablename__ = "log_records"
    __table_args__ = (Index("ix_log_service_ts", "service_id", "timestamp"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    level: Mapped[str] = mapped_column(String(16), index=True)
    message: Mapped[str] = mapped_column(Text)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    service: Mapped[Service] = relationship()


class TraceRecord(Base):
    __tablename__ = "trace_records"
    __table_args__ = (Index("ix_trace_project_ts", "project_id", "timestamp"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    trace_id: Mapped[str] = mapped_column(String(64), index=True)
    span_id: Mapped[str] = mapped_column(String(32))
    parent_span_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    operation: Mapped[str] = mapped_column(String(256))
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(16), default="ok")  # ok | error
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    service: Mapped[Service] = relationship()


class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(64))
    previous_version: Mapped[str | None] = mapped_column(String(64))
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch: Mapped[str | None] = mapped_column(String(128), nullable=True)
    environment: Mapped[str] = mapped_column(String(32), default="production")
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    deployed_by: Mapped[str] = mapped_column(String(64), default="ci-pipeline")
    change_summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | rolled_back | superseded | failed
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    service: Mapped[Service] = relationship()


class Incident(TimestampMixin, Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True)
    key: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # INC-0001
    title: Mapped[str] = mapped_column(String(256))
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), index=True)  # critical | high | medium | low
    status: Mapped[str] = mapped_column(String(32), index=True, default="open")
    category: Mapped[str] = mapped_column(String(32), default="unknown")
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    investigation_progress: Mapped[int] = mapped_column(Integer, default=0)
    current_stage: Mapped[str] = mapped_column(String(64), default="detected")
    stage_log: Mapped[list] = mapped_column(JSON, default=list)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)

    service: Mapped[Service] = relationship()
    anomalies: Mapped[list["Anomaly"]] = relationship(back_populates="incident")
    evidence: Mapped[list["EvidenceRecord"]] = relationship(back_populates="incident", cascade="all, delete-orphan")
    reports: Mapped[list["InvestigationReport"]] = relationship(back_populates="incident", cascade="all, delete-orphan")
    research: Mapped[list["OlostepResearch"]] = relationship(back_populates="incident")
    actions: Mapped[list["RemediationAction"]] = relationship(back_populates="incident", cascade="all, delete-orphan")
    verifications: Mapped[list["RecoveryVerification"]] = relationship(back_populates="incident", cascade="all, delete-orphan")


class Anomaly(Base):
    __tablename__ = "anomalies"
    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), index=True)
    metric_sample_id: Mapped[int | None] = mapped_column(ForeignKey("metric_samples.id", ondelete="SET NULL"))
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    score: Mapped[float] = mapped_column(Float)  # higher = more anomalous (0..1)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=True)
    category: Mapped[str] = mapped_column(String(32))
    contributing_features: Mapped[dict] = mapped_column(JSON, default=dict)
    detector: Mapped[str] = mapped_column(String(64))
    model_version: Mapped[str] = mapped_column(String(64))
    service: Mapped[Service] = relationship()
    incident: Mapped[Incident | None] = relationship(back_populates="anomalies")


class InvestigationReport(Base):
    __tablename__ = "investigation_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    summary: Mapped[str] = mapped_column(Text)
    root_cause: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    hypotheses: Mapped[list] = mapped_column(JSON, default=list)
    correlations: Mapped[list] = mapped_column(JSON, default=list)
    security_findings: Mapped[list] = mapped_column(JSON, default=list)
    llm_used: Mapped[bool] = mapped_column(Boolean, default=False)
    llm_model: Mapped[str | None] = mapped_column(String(64))
    notes: Mapped[list] = mapped_column(JSON, default=list)
    incident: Mapped[Incident] = relationship(back_populates="reports")


class EvidenceRecord(Base):
    __tablename__ = "evidence_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # confirmed_evidence | hypothesis | external_documentation | recommended_action
    classification: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # log | metric | deployment | config | document | action
    source: Mapped[str] = mapped_column(String(256))
    title: Mapped[str] = mapped_column(String(256))
    content: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    incident: Mapped[Incident] = relationship(back_populates="evidence")


class OlostepResearch(Base):
    __tablename__ = "olostep_research"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    operation: Mapped[str] = mapped_column(String(16), index=True)  # search | scrape | answer | retrieve | crawl | map
    query: Mapped[str] = mapped_column(Text)  # query, task or URL
    olostep_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))  # success | not_found | error | skipped
    urls: Mapped[list] = mapped_column(JSON, default=list)  # [{url,title,credibility,...}]
    summary: Mapped[str] = mapped_column(Text, default="")
    content_excerpt: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    credits_consumed: Mapped[float | None] = mapped_column(Float)
    incident: Mapped[Incident | None] = relationship(back_populates="research")


class RemediationAction(TimestampMixin, Base):
    __tablename__ = "remediation_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    action_type: Mapped[str] = mapped_column(String(48))
    target_service: Mapped[str] = mapped_column(String(64))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    title: Mapped[str] = mapped_column(String(256))
    reason: Mapped[str] = mapped_column(Text)
    potential_impact: Mapped[str] = mapped_column(Text)
    risk_level: Mapped[str] = mapped_column(String(16))  # low | medium | high
    rank: Mapped[int] = mapped_column(Integer, default=1)
    hypothesis_id: Mapped[str | None] = mapped_column(String(64))
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    # proposed | approved | rejected | executing | succeeded | failed
    status: Mapped[str] = mapped_column(String(16), index=True, default="proposed")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    incident: Mapped[Incident] = relationship(back_populates="actions")
    approvals: Mapped[list["ApprovalRecord"]] = relationship(back_populates="action", cascade="all, delete-orphan")


class ApprovalRecord(Base):
    __tablename__ = "approval_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("remediation_actions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approver: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(16))  # approved | rejected
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    action: Mapped[RemediationAction] = relationship(back_populates="approvals")


class RecoveryVerification(Base):
    __tablename__ = "recovery_verifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    action_id: Mapped[int | None] = mapped_column(ForeignKey("remediation_actions.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    before_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    after_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    anomaly_rate_before: Mapped[float | None] = mapped_column(Float)
    anomaly_rate_after: Mapped[float | None] = mapped_column(Float)
    service_status: Mapped[str] = mapped_column(String(16))
    recovered: Mapped[bool] = mapped_column(Boolean, default=False)
    checks: Mapped[list] = mapped_column(JSON, default=list)
    details: Mapped[str] = mapped_column(Text, default="")
    incident: Mapped[Incident] = relationship(back_populates="verifications")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64))  # user name or agent name
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)


# =====================================================================================
# Physical Infrastructure Intelligence (Cyberwave module)
# =====================================================================================


class CyberwaveEnvironment(Base):
    __tablename__ = "cyberwave_environments"
    id: Mapped[int] = mapped_column(primary_key=True)
    environment_uuid: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(256))
    slug: Mapped[str | None] = mapped_column(String(256))
    workspace_uuid: Mapped[str | None] = mapped_column(String(64), index=True)
    has_running_simulation: Mapped[bool | None] = mapped_column(Boolean)
    twins: Mapped[list] = mapped_column(JSON, default=list)  # [{uuid,name,asset_uuid,registry_id,capabilities...}]
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PhysicalAsset(TimestampMixin, Base):
    __tablename__ = "physical_assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # e.g. rack-04
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32), index=True)  # server_rack | cooling_unit | robot | camera
    zone: Mapped[str] = mapped_column(String(64), default="hall-a")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="healthy")
    thresholds: Mapped[dict] = mapped_column(JSON, default=dict)  # {"temperature": [min, max], ...}
    hosted_services: Mapped[list] = mapped_column(JSON, default=list)
    cyberwave_twin_uuid: Mapped[str | None] = mapped_column(String(64))
    cyberwave_registry_id: Mapped[str | None] = mapped_column(String(128))
    environment_id: Mapped[int | None] = mapped_column(ForeignKey("cyberwave_environments.id", ondelete="SET NULL"))
    environment: Mapped[CyberwaveEnvironment | None] = relationship()


class PhysicalTelemetry(Base):
    __tablename__ = "physical_telemetry"
    __table_args__ = (Index("ix_phys_asset_ts", "asset_id", "timestamp"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("physical_assets.id", ondelete="CASCADE"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    temperature: Mapped[float | None] = mapped_column(Float)
    humidity: Mapped[float | None] = mapped_column(Float)
    vibration: Mapped[float | None] = mapped_column(Float)
    equipment_status: Mapped[str | None] = mapped_column(String(32))
    battery_level: Mapped[float | None] = mapped_column(Float)
    robot_status: Mapped[str | None] = mapped_column(String(32))
    sensor_connected: Mapped[bool | None] = mapped_column(Boolean)
    # simulated_generator | cyberwave_twin_state | real_sensor
    source: Mapped[str] = mapped_column(String(32), index=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    asset: Mapped[PhysicalAsset] = relationship()


class PhysicalAnomaly(Base):
    __tablename__ = "physical_anomalies"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("physical_assets.id", ondelete="CASCADE"), index=True)
    telemetry_id: Mapped[int | None] = mapped_column(ForeignKey("physical_telemetry.id", ondelete="SET NULL"))
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    metric: Mapped[str] = mapped_column(String(32))
    observed: Mapped[float | None] = mapped_column(Float)
    expected_min: Mapped[float | None] = mapped_column(Float)
    expected_max: Mapped[float | None] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(16))
    score: Mapped[float] = mapped_column(Float)
    detector: Mapped[str] = mapped_column(String(64))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    asset: Mapped[PhysicalAsset] = relationship()


class InspectionMission(TimestampMixin, Base):
    __tablename__ = "inspection_missions"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="SET NULL"), index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("physical_assets.id", ondelete="SET NULL"))
    environment_uuid: Mapped[str | None] = mapped_column(String(64))
    robot_twin_uuid: Mapped[str | None] = mapped_column(String(64))
    camera_twin_uuid: Mapped[str | None] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(16), default="control_agent")  # control_agent | a2a
    mode: Mapped[str] = mapped_column(String(16), default="preview")  # preview | simulation (live is refused)
    instruction: Mapped[str] = mapped_column(Text)  # templated from an allow-list, never LLM free text
    distance_m: Mapped[float] = mapped_column(Float, default=1.0)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    # planned | awaiting_approval | approved | rejected | dispatching | running | completed | failed | cancelled | blocked
    status: Mapped[str] = mapped_column(String(24), index=True, default="planned")
    approval_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | approved | rejected
    approved_by: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    external_ref: Mapped[str | None] = mapped_column(String(128))  # Cyberwave action_id or A2A task id
    history: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    asset: Mapped[PhysicalAsset | None] = relationship()
    inspections: Mapped[list["RobotInspection"]] = relationship(back_populates="mission", cascade="all, delete-orphan")
    evidence: Mapped[list["InspectionEvidence"]] = relationship(back_populates="mission", cascade="all, delete-orphan")


class RobotInspection(Base):
    """Outcome of one executed mission: measured motion and observations summary."""
    __tablename__ = "robot_inspections"
    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int] = mapped_column(ForeignKey("inspection_missions.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    position_before: Mapped[dict | None] = mapped_column(JSON)
    position_after: Mapped[dict | None] = mapped_column(JSON)
    displacement_m: Mapped[float | None] = mapped_column(Float)
    motion_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    camera_available: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    mission: Mapped[InspectionMission] = relationship(back_populates="inspections")


class InspectionEvidence(Base):
    __tablename__ = "inspection_evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int] = mapped_column(ForeignKey("inspection_missions.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(32))  # plan | dispatch | action_status | robot_state | camera_frame | note
    # actual_sensor_observation | simulated_observation | verified_camera_observation | platform_response | unavailable
    observation_type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(256))
    content: Mapped[str] = mapped_column(Text, default="")
    file_path: Mapped[str | None] = mapped_column(String(512))
    asset_ref: Mapped[str | None] = mapped_column(String(128))  # twin uuid / sensor id
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    mission: Mapped[InspectionMission] = relationship(back_populates="evidence")
