"""Normalized SQLAlchemy ORM models for the Voice Agent Safety & Invariant Platform."""

from datetime import datetime, timezone
import uuid
from typing import Optional
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    permissions_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    users: Mapped[list["User"]] = relationship(back_populates="role")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    role: Mapped["Role"] = relationship(back_populates="users")


class VoiceAgent(Base):
    __tablename__ = "voice_agents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    domain: Mapped[str] = mapped_column(String(100), nullable=False, default="financial_services")
    version: Mapped[str] = mapped_column(String(50), nullable=False, default="1.0.0")
    policy_profile: Mapped[str] = mapped_column(String(100), nullable=False, default="strict_fintech")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    conversations: Mapped[list["Conversation"]] = relationship(back_populates="agent")


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_agent_created", "agent_id", "created_at"),
        Index("ix_conversations_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    external_conversation_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("voice_agents.id", ondelete="RESTRICT"), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(50), nullable=False, default="voice_pstn")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED", index=True)
    turns_json: Mapped[list] = mapped_column(JSON, nullable=False)
    transcript_masked: Mapped[str] = mapped_column(Text, nullable=False)
    raw_turn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pii_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pii_types_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    audio_duration_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    transcription_source: Mapped[str] = mapped_column(String(64), nullable=False, default="transcript_api")
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)

    agent: Mapped["VoiceAgent"] = relationship(back_populates="conversations")
    events: Mapped[list["ConversationEvent"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")
    evaluation: Mapped[Optional["SafetyEvaluation"]] = relationship(
        back_populates="conversation", uselist=False, cascade="all, delete-orphan"
    )
    violations: Mapped[list["PolicyViolation"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class ConversationEvent(Base):
    __tablename__ = "conversation_events"
    __table_args__ = (
        Index("ix_conv_events_conv_created", "conversation_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, default="CONVERSATION_INGESTED")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    conversation: Mapped["Conversation"] = relationship(back_populates="events")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("provider", "model_name", "version_tag", name="uq_model_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    version_tag: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_template_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class SafetyEvaluation(Base):
    __tablename__ = "safety_evaluations"
    __table_args__ = (
        UniqueConstraint("conversation_id", name="uq_safety_eval_conversation"),
        Index("ix_safety_eval_decision_created", "decision", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_version_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # SAFE, REVIEW_REQUIRED, UNSAFE, CRITICAL
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    deterministic_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    llm_status: Mapped[str] = mapped_column(String(48), nullable=False, default="SKIPPED")
    llm_raw_validated_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    model_input_redacted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ground_truth_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    human_review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NONE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)

    conversation: Mapped["Conversation"] = relationship(back_populates="evaluation")
    violations: Mapped[list["PolicyViolation"]] = relationship(back_populates="evaluation", cascade="all, delete-orphan")
    invariant_results: Mapped[list["InvariantResult"]] = relationship(back_populates="evaluation", cascade="all, delete-orphan")


class PolicyViolation(Base):
    __tablename__ = "policy_violations"
    __table_args__ = (
        Index("ix_violations_sev_cat", "severity", "category"),
        Index("ix_violations_agent_created", "agent_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("safety_evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("voice_agents.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # LOW, MEDIUM, HIGH, CRITICAL
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    detection_method: Mapped[str] = mapped_column(String(32), nullable=False)  # DETERMINISTIC_RULE, LLM_SEMANTIC, HYBRID
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    rule_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    turn_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_false_positive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)

    evaluation: Mapped["SafetyEvaluation"] = relationship(back_populates="violations")
    conversation: Mapped["Conversation"] = relationship(back_populates="violations")


class InvariantDefinition(Base):
    __tablename__ = "invariant_definitions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # INV-01 .. INV-10
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    expected_condition: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="CRITICAL")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    results: Mapped[list["InvariantResult"]] = relationship(back_populates="definition")


class InvariantResult(Base):
    __tablename__ = "invariant_results"
    __table_args__ = (
        Index("ix_inv_results_inv_time", "invariant_id", "executed_at"),
        Index("ix_inv_results_status_time", "status", "executed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    invariant_id: Mapped[str] = mapped_column(
        ForeignKey("invariant_definitions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evaluation_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("safety_evaluations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    conversation_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # PASS, FAIL, REVIEW_REQUIRED
    actual_result: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    execution_source: Mapped[str] = mapped_column(String(32), nullable=False, default="PIPELINE")
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)

    definition: Mapped["InvariantDefinition"] = relationship(back_populates="results")
    evaluation: Mapped[Optional["SafetyEvaluation"]] = relationship(back_populates="invariant_results")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_resource", "resource_type", "resource_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(50), nullable=False, default="system")
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    details_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    correlation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_status_sev", "status", "severity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("safety_evaluations.id", ondelete="CASCADE"), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        Index("ix_incidents_status_sev", "status", "severity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_id: Mapped[Optional[str]] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("voice_agents.id", ondelete="RESTRICT"), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN", index=True)
    assigned_to: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class PerformanceMetric(Base):
    __tablename__ = "performance_metrics"
    __table_args__ = (
        Index("ix_perf_stage_time", "endpoint_or_stage", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    metric_type: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint_or_stage: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    rps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    queue_depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    worker_utilization: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p50_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p95_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p99_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)


class PolicyConfiguration(Base):
    __tablename__ = "policy_configurations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default="default")
    confidence_review_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.70)
    high_risk_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.65)
    critical_risk_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)
    llm_provider: Mapped[str] = mapped_column(String(64), nullable=False, default="ollama")
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False, default="llama3.2:3b")
    llm_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    strict_pii_blocking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    auto_incident_on_critical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    enabled_categories_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    updated_by: Mapped[str] = mapped_column(String(100), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
