"""Analytics endpoints for Executive Dashboard, Violation Analytics, and Agent Health."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TokenPayload, get_current_user
from app.database.session import get_async_db
from app.monitoring.metrics import metrics_collector
from app.services.analytics import (
    get_agent_health,
    get_executive_summary,
    get_violation_analytics,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])


@router.get("/executive")
async def executive_dashboard(
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    summary = await get_executive_summary(db)
    snap = metrics_collector.snapshot()
    summary["processing_throughput_rps"] = snap.rps
    summary["api_p95_latency_ms"] = snap.api_p95_ms
    return summary


@router.get("/violations")
async def violation_analytics(
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    return await get_violation_analytics(db)


@router.get("/agents")
async def agent_health(
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    return {"agents": await get_agent_health(db)}
