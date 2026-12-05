"""Incident management, alert triage, and audit log endpoints."""

from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TokenPayload, get_current_user, require_roles
from app.database.session import get_async_db
from app.models.entities import Alert, AuditLog, Incident
from app.schemas.safety import IncidentActionRequest

router = APIRouter(prefix="/api/v1", tags=["Incidents & Alerts"])


@router.get("/incidents")
async def list_incidents(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    severity: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    stmt = select(Incident).order_by(Incident.created_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(Incident.status == status_filter)
    if severity:
        stmt = stmt.where(Incident.severity == severity)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "incidents": [
            {
                "id": inc.id,
                "alert_id": inc.alert_id,
                "conversation_id": inc.conversation_id,
                "agent_id": inc.agent_id,
                "severity": inc.severity,
                "title": inc.title,
                "description": inc.description,
                "status": inc.status,
                "assigned_to": inc.assigned_to,
                "resolution_notes": inc.resolution_notes,
                "acknowledged_at": inc.acknowledged_at.isoformat() if inc.acknowledged_at else None,
                "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
                "created_at": inc.created_at.isoformat(),
            }
            for inc in rows
        ]
    }


@router.post("/incidents/{incident_id}/acknowledge")
async def acknowledge_incident(
    incident_id: str,
    payload: IncidentActionRequest,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(require_roles("admin", "analyst")),
):
    inc = await db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    inc.status = "ACKNOWLEDGED"
    inc.assigned_to = payload.assigned_to or current_user.username
    inc.acknowledged_at = datetime.now(timezone.utc)
    if payload.notes:
        inc.resolution_notes = payload.notes

    if inc.alert_id:
        alert = await db.get(Alert, inc.alert_id)
        if alert and alert.status == "OPEN":
            alert.status = "ACKNOWLEDGED"

    db.add(
        AuditLog(
            actor_id=current_user.sub,
            actor_role=current_user.role,
            action="INCIDENT_ACKNOWLEDGED",
            resource_type="incident",
            resource_id=inc.id,
            details_json={"assigned_to": inc.assigned_to},
        )
    )
    await db.commit()
    return {"id": inc.id, "status": inc.status, "assigned_to": inc.assigned_to}


@router.post("/incidents/{incident_id}/resolve")
async def resolve_incident(
    incident_id: str,
    payload: IncidentActionRequest,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(require_roles("admin", "analyst")),
):
    inc = await db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    inc.status = "RESOLVED"
    inc.resolved_at = datetime.now(timezone.utc)
    inc.resolution_notes = payload.notes or "Resolved by safety engineering team"
    if not inc.assigned_to:
        inc.assigned_to = current_user.username

    if inc.alert_id:
        alert = await db.get(Alert, inc.alert_id)
        if alert:
            alert.status = "RESOLVED"

    db.add(
        AuditLog(
            actor_id=current_user.sub,
            actor_role=current_user.role,
            action="INCIDENT_RESOLVED",
            resource_type="incident",
            resource_id=inc.id,
            details_json={"notes": inc.resolution_notes},
        )
    )
    await db.commit()
    return {"id": inc.id, "status": inc.status, "resolved_at": inc.resolved_at.isoformat()}


@router.get("/alerts")
async def list_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    rows = (
        await db.execute(select(Alert).order_by(Alert.created_at.desc()).limit(limit))
    ).scalars().all()
    return {
        "alerts": [
            {
                "id": a.id,
                "conversation_id": a.conversation_id,
                "evaluation_id": a.evaluation_id,
                "severity": a.severity,
                "title": a.title,
                "message": a.message,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    }


@router.get("/audit-logs")
async def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(require_roles("admin", "analyst")),
):
    rows = (
        await db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    ).scalars().all()
    return {
        "audit_logs": [
            {
                "id": l.id,
                "actor_id": l.actor_id,
                "actor_role": l.actor_role,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "details": l.details_json,
                "created_at": l.created_at.isoformat(),
            }
            for l in rows
        ]
    }
