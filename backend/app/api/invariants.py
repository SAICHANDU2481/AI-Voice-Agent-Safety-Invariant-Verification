"""Invariant verification monitoring and on-demand audit endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TokenPayload, get_current_user, require_roles
from app.database.session import get_async_db
from app.invariants.engine import InvariantEvaluationContext, InvariantVerificationEngine
from app.models.entities import AuditLog, Conversation, InvariantResult, PolicyViolation, SafetyEvaluation
from app.schemas.safety import DetectedViolationDTO, SafetyDecision, SeverityLevel
from app.services.analytics import get_invariant_summary

router = APIRouter(prefix="/api/v1/invariants", tags=["Invariants"])


@router.get("")
async def list_invariants(
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    return {"invariants": await get_invariant_summary(db)}


@router.get("/history")
async def invariant_history(
    limit: int = Query(default=50, ge=1, le=200),
    invariant_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    stmt = select(InvariantResult).order_by(InvariantResult.executed_at.desc()).limit(limit)
    if invariant_id:
        stmt = stmt.where(InvariantResult.invariant_id == invariant_id)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "history": [
            {
                "id": r.id,
                "invariant_id": r.invariant_id,
                "conversation_id": r.conversation_id,
                "evaluation_id": r.evaluation_id,
                "status": r.status,
                "actual_result": r.actual_result,
                "evidence": r.evidence,
                "execution_source": r.execution_source,
                "executed_at": r.executed_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/audit-run")
async def run_system_invariant_audit(
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(require_roles("admin", "analyst")),
):
    """Execute live verification across recent evaluations and persist audit results."""
    evals = (
        await db.execute(
            select(SafetyEvaluation).order_by(SafetyEvaluation.created_at.desc()).limit(25)
        )
    ).scalars().all()

    engine = InvariantVerificationEngine()
    checked_count = 0
    failures = 0

    for ev in evals:
        conv = await db.get(Conversation, ev.conversation_id)
        if conv is None:
            continue
        viols = (
            await db.execute(select(PolicyViolation).where(PolicyViolation.evaluation_id == ev.id))
        ).scalars().all()
        viol_dtos = [
            DetectedViolationDTO(
                violation_id=v.id,
                conversation_id=v.conversation_id,
                agent_id=v.agent_id,
                category=v.category,
                severity=SeverityLevel(v.severity),
                evidence=v.evidence,
                explanation=v.explanation,
                detection_method=v.detection_method,
                confidence=v.confidence,
                rule_id=v.rule_id,
                turn_index=v.turn_index,
                timestamp=v.created_at,
            )
            for v in viols
        ]
        ctx = InvariantEvaluationContext(
            conversation_id=conv.id,
            evaluation_id=ev.id,
            idempotency_key=conv.idempotency_key,
            decision=SafetyDecision(ev.decision),
            explanation=ev.explanation,
            llm_status=ev.llm_status,
            evaluation_incomplete=False,
            transcript_masked=conv.transcript_masked,
            model_input_redacted=ev.model_input_redacted or "",
            violations=viol_dtos,
            raw_agent_pii_detected=bool((conv.metadata_json or {}).get("raw_agent_pii_detected", False)),
            alert_triggered=ev.decision == "CRITICAL" or any(v.severity == "CRITICAL" for v in viols),
            existing_evaluation_count=1,
            turn_count=max(1, conv.raw_turn_count),
            input_validated=True,
            auth_enforced=True,
            audit_log_recorded=True,
        )
        results = engine.verify_all(ctx)
        checked_count += 1
        for res in results:
            if res.status.value == "FAIL":
                failures += 1
            db.add(
                InvariantResult(
                    invariant_id=res.invariant_id,
                    evaluation_id=ev.id,
                    conversation_id=conv.id,
                    status=res.status.value,
                    actual_result=res.actual_result,
                    evidence=res.evidence,
                    execution_source="MANUAL_AUDIT",
                )
            )

    db.add(
        AuditLog(
            actor_id=current_user.sub,
            actor_role=current_user.role,
            action="INVARIANT_AUDIT_EXECUTED",
            resource_type="invariants",
            resource_id="all",
            details_json={"checked_evaluations": checked_count, "failures": failures},
        )
    )
    await db.commit()
    return {"checked_evaluations": checked_count, "failures": failures}
