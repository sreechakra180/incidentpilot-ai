"""SQLAlchemy engine / session management."""
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    if url.startswith("sqlite"):
        db_path = url.replace("sqlite:///", "", 1)
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20, pool_timeout=10)


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _ensure_columns() -> None:
    """Safely add newly introduced columns on existing SQLite/Postgres tables."""
    from sqlalchemy import inspect as sa_inspect

    insp = sa_inspect(engine)
    existing_tables = set(insp.get_table_names())
    additions: dict[str, list[tuple[str, str]]] = {
        "users": [
            ("email", "VARCHAR(256)"),
            ("is_active", "BOOLEAN DEFAULT 1"),
            ("email_verified", "BOOLEAN DEFAULT 0"),
            ("is_super_admin", "BOOLEAN DEFAULT 0"),
            ("verification_token_hash", "VARCHAR(128)"),
            ("reset_token_hash", "VARCHAR(128)"),
            ("reset_expires_at", "DATETIME"),
        ],
        "services": [("organization_id", "INTEGER"), ("project_id", "INTEGER")],
        "deployments": [
            ("organization_id", "INTEGER"),
            ("project_id", "INTEGER"),
            ("commit_sha", "VARCHAR(64)"),
            ("branch", "VARCHAR(128)"),
            ("environment", "VARCHAR(32) DEFAULT 'production'"),
        ],
        "incidents": [("organization_id", "INTEGER"), ("project_id", "INTEGER")],
        "audit_logs": [("organization_id", "INTEGER"), ("project_id", "INTEGER")],
        "integrations": [("secret_encrypted", "TEXT"), ("state", "JSON")],
        "agent_registrations": [("revoked_at", "DATETIME")],
        "users": [("onboarding_completed", "BOOLEAN DEFAULT 0")],
    }
    with engine.begin() as conn:
        for table, cols in additions.items():
            if table not in existing_tables:
                continue
            present = {c["name"] for c in insp.get_columns(table)}
            for name, col_type in cols:
                if name not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {col_type}"))


def _seed_default_tenant() -> None:
    from sqlalchemy import select
    from app.database.models import Organization, Project

    with session_scope() as db:
        org = db.scalar(select(Organization).where(Organization.slug == "demo"))
        if not org:
            org = Organization(name="IncidentPilot Demo", slug="demo", plan="enterprise")
            db.add(org)
            db.flush()
        proj = db.scalar(select(Project).where(Project.organization_id == org.id, Project.slug == "default"))
        if not proj:
            db.add(Project(organization_id=org.id, name="Demo Platform", slug="default", environment="demo",
                           remediation_mode="enabled"))


def init_db() -> None:
    from app.database import models  # noqa: F401  (register models)

    s = get_settings()
    if s.environment != "production":
        Base.metadata.create_all(bind=engine)
        _ensure_columns()
    if s.demo_mode:
        _seed_default_tenant()


def check_db() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
