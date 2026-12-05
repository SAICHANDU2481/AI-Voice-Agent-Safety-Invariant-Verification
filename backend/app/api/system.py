"""System performance telemetry, policy configuration, DLQ inspection, and health endpoints."""

import time
from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import TokenPayload, get_current_user, require_roles
from app.database.session import get_async_db
from app.models.entities import AuditLog, PerformanceMetric, PolicyConfiguration
from app.monitoring.metrics import metrics_collector
from app.schemas.safety import PolicyConfigUpdateRequest
from app.workers.queue_manager import QueueManager

router = APIRouter(prefix="/api/v1/system", tags=["System & Configuration"])


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_async_db)):
    db_ok = False
    db_latency_ms = 0.0
    t0 = time.perf_counter()
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
        db_latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    except Exception:
        db_ok = False

    qm = QueueManager()
    q_stats = qm.get_queue_stats()
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": {"connected": db_ok, "ping_ms": db_latency_ms},
        "queue": q_stats,
    }


@router.get("/metrics")
async def system_metrics(
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    snap = metrics_collector.snapshot()
    qm = QueueManager()
    q_stats = qm.get_queue_stats()

    t0 = time.perf_counter()
    await db.execute(text("SELECT 1"))
    db_ping_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    history_rows = (
        await db.execute(
            select(PerformanceMetric).order_by(PerformanceMetric.recorded_at.desc()).limit(30)
        )
    ).scalars().all()

    return {
        "realtime": {
            "rps": snap.rps,
            "error_rate": snap.error_rate,
            "total_requests": snap.total_requests,
            "total_errors": snap.total_errors,
            "api_p50_ms": snap.api_p50_ms,
            "api_p95_ms": snap.api_p95_ms,
            "api_p99_ms": snap.api_p99_ms,
            "eval_avg_ms": snap.eval_avg_ms,
            "eval_p50_ms": snap.eval_p50_ms,
            "eval_p95_ms": snap.eval_p95_ms,
            "eval_p99_ms": snap.eval_p99_ms,
            "queue_depth": q_stats.get("queue_depth", 0),
            "dlq_depth": q_stats.get("dlq_depth", 0),
            "worker_utilization": q_stats.get("worker_utilization", 0.0),
            "active_workers": q_stats.get("active_workers", 0),
            "total_workers": q_stats.get("total_workers", 0),
            "queue_mode": q_stats.get("mode", "unknown"),
            "db_ping_ms": db_ping_ms,
        },
        "history": [
            {
                "endpoint_or_stage": h.endpoint_or_stage,
                "rps": h.rps,
                "queue_depth": h.queue_depth,
                "worker_utilization": h.worker_utilization,
                "p50_ms": h.p50_ms,
                "p95_ms": h.p95_ms,
                "p99_ms": h.p99_ms,
                "error_rate": h.error_rate,
                "recorded_at": h.recorded_at.isoformat(),
            }
            for h in reversed(history_rows)
        ],
    }


@router.get("/dlq")
async def get_dlq(
    _current_user: TokenPayload = Depends(require_roles("admin", "analyst")),
):
    qm = QueueManager()
    return {"items": qm.get_dlq_items()}


@router.get("/config")
async def get_policy_config(
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    cfg = get_settings()
    policy = await db.get(PolicyConfiguration, "default")
    if policy is None:
        return {
            "confidence_review_threshold": cfg.CONFIDENCE_REVIEW_THRESHOLD,
            "high_risk_threshold": cfg.HIGH_RISK_SCORE_THRESHOLD,
            "critical_risk_threshold": cfg.CRITICAL_RISK_SCORE_THRESHOLD,
            "llm_provider": cfg.LLM_PROVIDER,
            "llm_model": cfg.LLM_MODEL,
            "llm_enabled": cfg.LLM_PROVIDER != "deterministic_only",
            "strict_pii_blocking": True,
            "auto_incident_on_critical": True,
            "enabled_categories": [],
            "app_env": cfg.APP_ENV,
        }
    return {
        "confidence_review_threshold": policy.confidence_review_threshold,
        "high_risk_threshold": policy.high_risk_threshold,
        "critical_risk_threshold": policy.critical_risk_threshold,
        "llm_provider": policy.llm_provider,
        "llm_model": policy.llm_model,
        "llm_enabled": policy.llm_enabled,
        "strict_pii_blocking": policy.strict_pii_blocking,
        "auto_incident_on_critical": policy.auto_incident_on_critical,
        "enabled_categories": policy.enabled_categories_json,
        "updated_by": policy.updated_by,
        "updated_at": policy.updated_at.isoformat(),
        "app_env": cfg.APP_ENV,
    }


@router.put("/config")
async def update_policy_config(
    payload: PolicyConfigUpdateRequest,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(require_roles("admin")),
):
    policy = await db.get(PolicyConfiguration, "default")
    if policy is None:
        policy = PolicyConfiguration(id="default")
        db.add(policy)

    updates = payload.model_dump(exclude_none=True)
    for field, value in updates.items():
        setattr(policy, field, value)
    policy.updated_by = current_user.username

    db.add(
        AuditLog(
            actor_id=current_user.sub,
            actor_role=current_user.role,
            action="POLICY_CONFIG_UPDATED",
            resource_type="policy_configuration",
            resource_id="default",
            details_json=updates,
        )
    )
    await db.commit()
    return {"status": "updated", "updated_fields": updates}
