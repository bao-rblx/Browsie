"""Relational persistence (9 tables), connection pooling, additive migrations and repositories.

No page text, image bytes or full URLs are ever stored.
"""
from __future__ import annotations

import hashlib
import logging
import time
from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, create_engine, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import QueuePool, StaticPool

from .config import settings
from .domain.default_rules import DEFAULT_RULES, RULESET_VERSION
from .domain.models import (
    AdminUser,
    AllowlistEntry,
    AuditEvent,
    DetectionRecord,
    Feedback,
    FeedbackStatus,
    Label,
    Role,
    Rule,
    RuleCategory,
    RuleSet,
    SourceType,
)
from .domain.security import hash_password

log = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class UserRow(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), default=Role.ANALYST.value)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[float] = mapped_column(Float, default=0.0)
    last_login_at: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class SessionRow(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[float] = mapped_column(Float)
    ip: Mapped[str] = mapped_column(String(64), default="")


class RuleRow(Base):
    __tablename__ = "rules"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    pattern: Mapped[str] = mapped_column(Text)
    weight: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(32))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    version: Mapped[str] = mapped_column(String(32), default=RULESET_VERSION)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class AllowlistRow(Base):
    __tablename__ = "allowlist_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    domain: Mapped[str] = mapped_column(String(253), unique=True, index=True)
    reason: Mapped[str] = mapped_column(String(255), default="")
    created_by: Mapped[str] = mapped_column(String(32), default="admin")
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class DetectionLog(Base):
    __tablename__ = "detection_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[float] = mapped_column(Float, default=time.time, index=True)
    source_type: Mapped[str] = mapped_column(String(8))
    label: Mapped[str] = mapped_column(String(16), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    url_hash: Mapped[str] = mapped_column(String(64), default="")
    llm_called: Mapped[bool] = mapped_column(Boolean, default=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    model_version: Mapped[str] = mapped_column(String(64), default="")


class FeedbackRow(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    detection_id: Mapped[int] = mapped_column(Integer, ForeignKey("detection_logs.id", ondelete="CASCADE"), index=True)
    reported_label: Mapped[str] = mapped_column(String(16))
    suggested_label: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(16), default=FeedbackStatus.OPEN.value, index=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class AuditRow(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(128))
    detail: Mapped[str] = mapped_column(String(500), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[float] = mapped_column(Float, default=time.time, index=True)


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    config: Mapped[str] = mapped_column(String(16))
    sample_id: Mapped[str] = mapped_column(String(64))
    predicted_label: Mapped[str] = mapped_column(String(16))
    true_label: Mapped[str] = mapped_column(String(16))
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    ruleset_version: Mapped[str] = mapped_column(String(32), default="")
    prompt_version: Mapped[str] = mapped_column(String(32), default="")
    model_version: Mapped[str] = mapped_column(String(64), default="")
    timestamp: Mapped[float] = mapped_column(Float, default=time.time)


class SystemStateRow(Base):
    __tablename__ = "system_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


def _build_engine():
    db_url = settings.database_url
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    if db_url.startswith("postgresql"):
        return create_engine(
            db_url,
            poolclass=QueuePool,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
            pool_pre_ping=True,
            echo=False,
        )
    if ":memory:" in db_url:
        return create_engine(db_url, connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False)
    return create_engine(db_url, connect_args={"check_same_thread": False}, echo=False)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Explicit transaction boundary: commits on success, rolls back on any error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "rules": [
        ("description", "VARCHAR(255) DEFAULT ''"),
        ("updated_at", "FLOAT DEFAULT 0.0"),
    ],
    "evaluation_results": [
        ("latency_ms", "FLOAT DEFAULT 0.0"),
        ("ruleset_version", "VARCHAR(32) DEFAULT ''"),
        ("prompt_version", "VARCHAR(32) DEFAULT ''"),
        ("model_version", "VARCHAR(64) DEFAULT ''"),
        ("timestamp", "FLOAT DEFAULT 0.0"),
    ],
    "users": [
        ("last_login_at", "FLOAT"),
    ],
}


def _run_migrations(eng) -> None:
    """Additive migrations so existing SQLite/Postgres databases keep working after updates."""
    insp = inspect(eng)
    existing_tables = set(insp.get_table_names())
    with eng.begin() as conn:
        for table, columns in _MIGRATIONS.items():
            if table not in existing_tables:
                continue
            present = {c["name"] for c in insp.get_columns(table)}
            for col_name, col_ddl in columns:
                if col_name not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}"))


def check_db_health() -> dict:
    """Verifies database connectivity using an active connection from the pool."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        pool = engine.pool
        return {
            "status": "connected",
            "dialect": engine.dialect.name,
            "pool_size": getattr(pool, "size", lambda: 1)(),
            "checked_in": getattr(pool, "checkedin", lambda: 0)(),
            "checked_out": getattr(pool, "checkedout", lambda: 0)(),
        }
    except Exception as exc:
        return {
            "status": "error",
            "dialect": engine.dialect.name,
            "error": str(exc),
        }


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _run_migrations(engine)
    now = time.time()
    with session_scope() as session:
        if session.query(RuleRow).count() == 0:
            for r in DEFAULT_RULES:
                session.add(
                    RuleRow(
                        id=r.id,
                        pattern=r.pattern,
                        weight=r.weight,
                        category=r.category.value,
                        enabled=r.enabled,
                        description=r.description,
                        version=RULESET_VERSION,
                        updated_at=now,
                    )
                )
        if session.get(SystemStateRow, "ruleset_version") is None:
            session.add(SystemStateRow(key="ruleset_version", value=RULESET_VERSION))
        if session.get(SystemStateRow, "schema_version") is None:
            session.add(SystemStateRow(key="schema_version", value="2"))
        if session.query(UserRow).count() == 0:
            session.add(
                UserRow(
                    username=settings.admin_username.lower(),
                    display_name=settings.admin_display_name,
                    role=Role.ADMIN.value,
                    active=True,
                    password_hash=hash_password(settings.admin_password),
                )
            )


def hash_domain(domain: str) -> str:
    return hashlib.sha256(domain.lower().encode()).hexdigest() if domain else ""


# ---------------- mappers ----------------

def _to_user(row: UserRow) -> AdminUser:
    return AdminUser(
        id=row.id,
        username=row.username,
        display_name=row.display_name,
        role=Role(row.role),
        active=bool(row.active),
        password_hash=row.password_hash,
        failed_attempts=int(row.failed_attempts or 0),
        locked_until=float(row.locked_until or 0.0),
        last_login_at=row.last_login_at,
    )


def _to_detection(row: DetectionLog) -> DetectionRecord:
    return DetectionRecord(
        id=row.id,
        timestamp=row.timestamp,
        source_type=SourceType(row.source_type),
        label=Label(row.label),
        confidence=row.confidence,
        site_hash=row.url_hash,
        llm_called=bool(row.llm_called),
        cache_hit=bool(row.cache_hit),
        latency_ms=row.latency_ms,
        model_version=row.model_version,
    )


def _to_feedback(row: FeedbackRow) -> Feedback:
    return Feedback(
        id=row.id,
        detection_id=row.detection_id,
        reported_label=Label(row.reported_label),
        suggested_label=Label(row.suggested_label),
        note=row.note,
        status=FeedbackStatus(row.status),
        created_at=row.created_at,
    )


def _to_audit(row: AuditRow) -> AuditEvent:
    return AuditEvent(
        id=row.id,
        actor=row.actor,
        action=row.action,
        target=row.target,
        detail=row.detail,
        ip=row.ip,
        created_at=row.created_at,
    )


# ---------------- rules & system state ----------------

def get_ruleset_version() -> str:
    with SessionLocal() as session:
        row = session.get(SystemStateRow, "ruleset_version")
        return row.value if row else RULESET_VERSION


def _bump_version(ver: str) -> str:
    parts = (ver or "1.0.0").split(".")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{parts[1]}.{int(parts[2]) + 1}"
    return "1.0.1"


def bump_ruleset_version(session: Session) -> str:
    row = session.get(SystemStateRow, "ruleset_version")
    current = row.value if row else RULESET_VERSION
    nxt = _bump_version(current)
    if row is None:
        session.add(SystemStateRow(key="ruleset_version", value=nxt))
    else:
        row.value = nxt
    return nxt


def load_ruleset(include_disabled: bool = False) -> RuleSet:
    with SessionLocal() as session:
        stmt = select(RuleRow) if include_disabled else select(RuleRow).where(RuleRow.enabled.is_(True))
        rows = session.scalars(stmt.order_by(RuleRow.category, RuleRow.id)).all()
        ver_row = session.get(SystemStateRow, "ruleset_version")
        version = ver_row.value if ver_row else RULESET_VERSION
    rules = [
        Rule(
            id=r.id,
            pattern=r.pattern,
            weight=r.weight,
            category=RuleCategory(r.category),
            enabled=bool(r.enabled),
            description=r.description or "",
        )
        for r in rows
    ]
    return RuleSet(id="database", name="Browsie (database)", version=version, rules=rules)


def list_rule_rows() -> list[dict]:
    with SessionLocal() as session:
        rows = session.scalars(select(RuleRow).order_by(RuleRow.category, RuleRow.id)).all()
        return [
            {
                "id": r.id,
                "pattern": r.pattern,
                "weight": r.weight,
                "category": r.category,
                "enabled": bool(r.enabled),
                "description": r.description or "",
                "version": r.version,
                "updatedAt": r.updated_at,
            }
            for r in rows
        ]


def upsert_rule(
    rule_id: str,
    pattern: str,
    weight: float,
    category: RuleCategory,
    enabled: bool = True,
    description: str = "",
    *,
    actor: str = "admin",
    ip: str = "",
) -> tuple[str, bool]:
    """Create or update a rule, bump ruleset version, and write an audit event in one transaction."""
    with session_scope() as session:
        row = session.get(RuleRow, rule_id)
        created = row is None
        version = bump_ruleset_version(session)
        now = time.time()
        if row is None:
            session.add(
                RuleRow(
                    id=rule_id,
                    pattern=pattern,
                    weight=weight,
                    category=category.value,
                    enabled=enabled,
                    description=description,
                    version=version,
                    updated_at=now,
                )
            )
        else:
            row.pattern = pattern
            row.weight = weight
            row.category = category.value
            row.enabled = enabled
            row.description = description
            row.version = version
            row.updated_at = now
        action = "rule.create" if created else "rule.update"
        session.add(
            AuditRow(
                actor=actor,
                action=action,
                target=rule_id,
                detail=f"{category.value} w={weight:.2f} enabled={enabled} version={version}",
                ip=ip,
                created_at=now,
            )
        )
        return version, created


def set_rule_enabled(rule_id: str, enabled: bool, *, actor: str = "admin", ip: str = "") -> Optional[str]:
    with session_scope() as session:
        row = session.get(RuleRow, rule_id)
        if row is None:
            return None
        version = bump_ruleset_version(session)
        row.enabled = enabled
        row.version = version
        row.updated_at = time.time()
        session.add(
            AuditRow(
                actor=actor,
                action="rule.toggle",
                target=rule_id,
                detail=f"enabled={enabled} version={version}",
                ip=ip,
            )
        )
        return version


def delete_rule(rule_id: str, *, actor: str = "admin", ip: str = "") -> Optional[str]:
    with session_scope() as session:
        row = session.get(RuleRow, rule_id)
        if row is None:
            return None
        version = bump_ruleset_version(session)
        session.delete(row)
        session.add(
            AuditRow(
                actor=actor,
                action="rule.delete",
                target=rule_id,
                detail=f"version={version}",
                ip=ip,
            )
        )
        return version


# ---------------- global allowlist ----------------

def list_allowlist() -> list[dict]:
    with SessionLocal() as session:
        rows = session.scalars(select(AllowlistRow).order_by(AllowlistRow.domain)).all()
        return [
            {
                "id": r.id,
                "domain": r.domain,
                "reason": r.reason,
                "createdBy": r.created_by,
                "createdAt": r.created_at,
            }
            for r in rows
        ]


def load_allowlist_entries() -> list[AllowlistEntry]:
    out: list[AllowlistEntry] = []
    for item in list_allowlist():
        try:
            out.append(AllowlistEntry(item["domain"], added_at=item["createdAt"], reason=item["reason"]))
        except ValueError:
            pass
    return out


def add_allowlist_entry(domain: str, reason: str, *, actor: str, ip: str = "") -> Optional[dict]:
    with session_scope() as session:
        existing = session.scalar(select(AllowlistRow).where(AllowlistRow.domain == domain))
        if existing is not None:
            return None
        now = time.time()
        row = AllowlistRow(domain=domain, reason=reason, created_by=actor, created_at=now)
        session.add(row)
        session.flush()
        session.add(
            AuditRow(
                actor=actor,
                action="allowlist.add",
                target=domain,
                detail=reason[:500],
                ip=ip,
                created_at=now,
            )
        )
        return {"id": row.id, "domain": row.domain, "reason": row.reason, "createdBy": actor, "createdAt": now}


def remove_allowlist_entry(entry_id: int, *, actor: str, ip: str = "") -> Optional[str]:
    with session_scope() as session:
        row = session.get(AllowlistRow, entry_id)
        if row is None:
            return None
        domain = row.domain
        session.delete(row)
        session.add(AuditRow(actor=actor, action="allowlist.remove", target=domain, detail="", ip=ip))
        return domain


# ---------------- detections & feedback ----------------

def add_detection(
    source_type: SourceType,
    label: Label,
    confidence: float,
    domain: str,
    llm_called: bool,
    cache_hit: bool,
    latency_ms: float,
    model_version: str,
) -> Optional[int]:
    try:
        with session_scope() as session:
            row = DetectionLog(
                timestamp=time.time(),
                source_type=source_type.value,
                label=label.value,
                confidence=confidence,
                url_hash=hash_domain(domain),
                llm_called=llm_called,
                cache_hit=cache_hit,
                latency_ms=latency_ms,
                model_version=model_version,
            )
            session.add(row)
            session.flush()
            return row.id
    except Exception as exc:
        log.warning("detection log failed: %s", exc)
        return None


def get_detection(detection_id: int) -> Optional[DetectionRecord]:
    with SessionLocal() as session:
        row = session.get(DetectionLog, detection_id)
        return _to_detection(row) if row else None


def list_detections(label: Optional[str] = None, limit: int = 200) -> list[DetectionRecord]:
    limit = max(1, min(limit, 200))
    with SessionLocal() as session:
        stmt = select(DetectionLog).order_by(DetectionLog.timestamp.desc(), DetectionLog.id.desc())
        if label and label != "ALL":
            stmt = stmt.where(DetectionLog.label == label)
        rows = session.scalars(stmt.limit(limit)).all()
        return [_to_detection(r) for r in rows]


def has_open_feedback(detection_id: int) -> bool:
    with SessionLocal() as session:
        row = session.scalar(
            select(FeedbackRow.id).where(
                FeedbackRow.detection_id == detection_id,
                FeedbackRow.status == FeedbackStatus.OPEN.value,
            )
        )
        return row is not None


def add_feedback(detection_id: int, reported_label: Label, suggested_label: Label, note: str = "") -> Feedback:
    # Validate domain invariants before hitting DB
    Feedback(0, detection_id, reported_label, suggested_label, note)
    with session_scope() as session:
        row = FeedbackRow(
            detection_id=detection_id,
            reported_label=reported_label.value,
            suggested_label=suggested_label.value,
            note=(note or "").strip()[:500],
            status=FeedbackStatus.OPEN.value,
            created_at=time.time(),
        )
        session.add(row)
        session.flush()
        return _to_feedback(row)


def list_feedback(status: Optional[str] = None, limit: int = 200) -> list[Feedback]:
    limit = max(1, min(limit, 200))
    with SessionLocal() as session:
        stmt = select(FeedbackRow).order_by(FeedbackRow.created_at.desc(), FeedbackRow.id.desc())
        if status and status != "ALL":
            stmt = stmt.where(FeedbackRow.status == status)
        rows = session.scalars(stmt.limit(limit)).all()
        return [_to_feedback(r) for r in rows]


def count_open_feedback() -> int:
    with SessionLocal() as session:
        return session.query(FeedbackRow).filter(FeedbackRow.status == FeedbackStatus.OPEN.value).count()


def update_feedback_status(
    feedback_id: int,
    status: FeedbackStatus,
    *,
    actor: str,
    ip: str = "",
) -> Optional[Feedback]:
    with session_scope() as session:
        row = session.get(FeedbackRow, feedback_id)
        if row is None:
            return None
        row.status = status.value
        session.add(
            AuditRow(
                actor=actor,
                action=f"feedback.{status.value.lower()}",
                target=str(feedback_id),
                detail=f"detection={row.detection_id}",
                ip=ip,
            )
        )
        session.flush()
        return _to_feedback(row)


# ---------------- users, sessions, audit ----------------

def get_user_by_username(username: str) -> Optional[AdminUser]:
    with SessionLocal() as session:
        row = session.scalar(select(UserRow).where(UserRow.username == username.strip().lower()))
        return _to_user(row) if row else None


def get_user_by_id(user_id: int) -> Optional[AdminUser]:
    with SessionLocal() as session:
        row = session.get(UserRow, user_id)
        return _to_user(row) if row else None


def list_users() -> list[AdminUser]:
    with SessionLocal() as session:
        rows = session.scalars(select(UserRow).order_by(UserRow.id)).all()
        return [_to_user(r) for r in rows]


def create_user(
    username: str,
    display_name: str,
    password_hash: str,
    role: Role,
    *,
    actor: str,
    ip: str = "",
) -> Optional[AdminUser]:
    with session_scope() as session:
        existing = session.scalar(select(UserRow).where(UserRow.username == username))
        if existing is not None:
            return None
        row = UserRow(
            username=username,
            display_name=display_name,
            role=role.value,
            active=True,
            password_hash=password_hash,
        )
        session.add(row)
        session.flush()
        session.add(
            AuditRow(
                actor=actor,
                action="user.create",
                target=username,
                detail=f"role={role.value}",
                ip=ip,
            )
        )
        return _to_user(row)


def update_user_lockout(user_id: int, failed_attempts: int, locked_until: float, last_login_at: Optional[float] = None) -> None:
    with session_scope() as session:
        row = session.get(UserRow, user_id)
        if row is None:
            return
        row.failed_attempts = failed_attempts
        row.locked_until = locked_until
        if last_login_at is not None:
            row.last_login_at = last_login_at


def update_user_account(
    user_id: int,
    *,
    display_name: Optional[str] = None,
    role: Optional[Role] = None,
    active: Optional[bool] = None,
    password_hash: Optional[str] = None,
    actor: str,
    ip: str = "",
) -> Optional[AdminUser]:
    with session_scope() as session:
        row = session.get(UserRow, user_id)
        if row is None:
            return None
        changes: list[str] = []
        if display_name is not None:
            row.display_name = display_name
            changes.append("display_name")
        if role is not None:
            row.role = role.value
            changes.append(f"role={role.value}")
        if active is not None:
            row.active = active
            changes.append(f"active={active}")
            if not active:
                session.query(SessionRow).filter(SessionRow.user_id == user_id).delete()
        if password_hash is not None:
            row.password_hash = password_hash
            row.failed_attempts = 0
            row.locked_until = 0.0
            changes.append("password_reset")
        session.add(
            AuditRow(
                actor=actor,
                action="user.update",
                target=row.username,
                detail=" ".join(changes) or "no-op",
                ip=ip,
            )
        )
        session.flush()
        return _to_user(row)


def create_session(token_hash: str, user_id: int, expires_at: float, ip: str = "") -> None:
    with session_scope() as session:
        session.add(SessionRow(token_hash=token_hash, user_id=user_id, expires_at=expires_at, ip=ip))


def get_session_with_user(token_hash: str, now: float) -> Optional[AdminUser]:
    with session_scope() as session:
        row = session.get(SessionRow, token_hash)
        if row is None:
            return None
        if row.expires_at <= now:
            session.delete(row)
            return None
        user = session.get(UserRow, row.user_id)
        if user is None or not user.active:
            return None
        return _to_user(user)


def delete_session(token_hash: str) -> None:
    with session_scope() as session:
        row = session.get(SessionRow, token_hash)
        if row is not None:
            session.delete(row)


def add_audit(actor: str, action: str, target: str, detail: str = "", ip: str = "") -> None:
    with session_scope() as session:
        session.add(AuditRow(actor=actor, action=action, target=target, detail=detail[:500], ip=ip))


def list_audit(limit: int = 200) -> list[AuditEvent]:
    limit = max(1, min(limit, 200))
    with SessionLocal() as session:
        rows = session.scalars(select(AuditRow).order_by(AuditRow.created_at.desc(), AuditRow.id.desc()).limit(limit)).all()
        return [_to_audit(r) for r in rows]


# ---------------- statistics ----------------

def compute_stats(window_hours: int = 24 * 30, now: Optional[float] = None) -> dict:
    now = now if now is not None else time.time()
    cutoff = now - max(1, window_hours) * 3600
    with SessionLocal() as session:
        rows = session.scalars(
            select(DetectionLog).where(DetectionLog.timestamp >= cutoff).order_by(DetectionLog.timestamp.desc())
        ).all()
        open_fb = session.query(FeedbackRow).filter(FeedbackRow.status == FeedbackStatus.OPEN.value).count()
        rules_count = session.query(RuleRow).filter(RuleRow.enabled.is_(True)).count()
        allowlist_count = session.query(AllowlistRow).count()

    total = len(rows)
    by_label = {lbl.value: 0 for lbl in Label}
    by_source = {SourceType.TEXT.value: 0, SourceType.IMAGE.value: 0}
    latencies: list[float] = []
    llm_calls = 0
    cache_hits = 0
    for r in rows:
        by_label[r.label] = by_label.get(r.label, 0) + 1
        by_source[r.source_type] = by_source.get(r.source_type, 0) + 1
        latencies.append(float(r.latency_ms or 0.0))
        if r.llm_called:
            llm_calls += 1
        if r.cache_hit:
            cache_hits += 1

    flagged = by_label["SPAM"] + by_label["FAKE_NEWS"] + by_label["GAMBLING_AD"]
    lat_sorted = sorted(latencies)
    p50 = lat_sorted[int(round(0.5 * (len(lat_sorted) - 1)))] if lat_sorted else 0.0
    p95 = lat_sorted[int(round(0.95 * (len(lat_sorted) - 1)))] if lat_sorted else 0.0

    return {
        "windowHours": window_hours,
        "total": total,
        "flagged": flagged,
        "flaggedPct": round((flagged / total) * 100, 1) if total else 0.0,
        "byLabel": by_label,
        "bySource": by_source,
        "llmCalls": llm_calls,
        "cacheHits": cache_hits,
        "latencyP50Ms": round(p50, 1),
        "latencyP95Ms": round(p95, 1),
        "openFeedback": open_fb,
        "activeRules": rules_count,
        "allowlistCount": allowlist_count,
    }
