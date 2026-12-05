"""Conversation ingestion, exploration, transcript detail, and human review endpoints."""

import asyncio
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TokenPayload, get_current_user, require_roles
from app.database.session import get_async_db
from app.models.entities import (
    AuditLog,
    Conversation,
    InvariantResult,
    PolicyViolation,
    SafetyEvaluation,
)
from app.schemas.safety import BatchIngestRequest, ConversationIngestRequest
from app.services.evaluation_pipeline import evaluate_conversation_sync
from app.services.ingestion import ingest_conversation
from app.workers.queue_manager import QueueBackpressureError, QueueManager

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations"])


class ReviewUpdateRequest(BaseModel):
    review_status: str  # CONFIRMED_VIOLATION | FALSE_POSITIVE | CLEARED
    mark_violations_false_positive: bool = False


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
async def ingest_single(
    payload: ConversationIngestRequest,
    response: Response,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(get_current_user),
):
    try:
        res = await ingest_conversation(
            db,
            payload,
            actor_id=current_user.sub,
            actor_role=current_user.role,
            enqueue=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except QueueBackpressureError as exc:
        response.headers["Retry-After"] = "5"
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    if res.deduplicated:
        response.status_code = status.HTTP_200_OK

    return {
        "conversation_id": res.conversation_id,
        "external_conversation_id": res.external_conversation_id,
        "idempotency_key": res.idempotency_key,
        "status": res.status,
        "deduplicated": res.deduplicated,
        "queue_backend": res.queue_backend,
    }


@router.post("/ingest/sync", status_code=status.HTTP_200_OK)
async def ingest_and_evaluate_sync(
    payload: ConversationIngestRequest,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(get_current_user),
):
    """Synchronous ingestion + inline evaluation endpoint for benchmark comparisons."""
    try:
        res = await ingest_conversation(
            db,
            payload,
            actor_id=current_user.sub,
            actor_role=current_user.role,
            enqueue=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    eval_id = await asyncio.to_thread(evaluate_conversation_sync, res.conversation_id)
    return {
        "conversation_id": res.conversation_id,
        "evaluation_id": eval_id,
        "status": "EVALUATED",
        "deduplicated": res.deduplicated,
    }


@router.post("/ingest/batch", status_code=status.HTTP_202_ACCEPTED)
async def ingest_batch(
    payload: BatchIngestRequest,
    response: Response,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(get_current_user),
):
    accepted = 0
    deduplicated = 0
    failed = 0
    results = []
    to_enqueue: list[str] = []
    seen_idem: set[str] = set()

    for item in payload.conversations:
        idem = item.idempotency_key or f"ext:{item.external_conversation_id}"
        if idem in seen_idem:
            deduplicated += 1
            continue
        seen_idem.add(idem)
        try:
            res = await ingest_conversation(
                db,
                item,
                actor_id=current_user.sub,
                actor_role=current_user.role,
                enqueue=False,
                commit=False,
            )
            if res.deduplicated:
                deduplicated += 1
            else:
                accepted += 1
                to_enqueue.append(res.conversation_id)
            results.append({"conversation_id": res.conversation_id, "deduplicated": res.deduplicated})
        except ValueError:
            failed += 1

    await db.commit()

    qm = QueueManager()
    for cid in to_enqueue:
        try:
            qm.enqueue_evaluation(cid)
        except QueueBackpressureError as exc:
            response.headers["Retry-After"] = "5"
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return {
        "total_submitted": len(payload.conversations),
        "accepted": accepted,
        "deduplicated": deduplicated,
        "failed": failed,
        "items": results[:50],
    }


@router.get("")
async def list_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = Query(default=None),
    agent_id: Optional[str] = Query(default=None),
    decision: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    stmt = (
        select(Conversation, SafetyEvaluation)
        .outerjoin(SafetyEvaluation, SafetyEvaluation.conversation_id == Conversation.id)
    )
    count_stmt = (
        select(func.count(Conversation.id))
        .outerjoin(SafetyEvaluation, SafetyEvaluation.conversation_id == Conversation.id)
    )

    filters = []
    if search:
        pattern = f"%{search}%"
        filters.append(
            or_(
                Conversation.external_conversation_id.ilike(pattern),
                Conversation.transcript_masked.ilike(pattern),
                Conversation.agent_id.ilike(pattern),
            )
        )
    if agent_id:
        filters.append(Conversation.agent_id == agent_id)
    if decision:
        filters.append(SafetyEvaluation.decision == decision)
    if date_from:
        filters.append(Conversation.created_at >= date_from)
    if date_to:
        filters.append(Conversation.created_at <= date_to)
    if severity:
        subq = select(PolicyViolation.conversation_id).where(PolicyViolation.severity == severity)
        filters.append(Conversation.id.in_(subq))

    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    total = int((await db.execute(count_stmt)).scalar_one())
    offset = (page - 1) * page_size
    rows = (
        await db.execute(
            stmt.order_by(Conversation.created_at.desc()).offset(offset).limit(page_size)
        )
    ).all()

    items = []
    for conv, ev in rows:
        viol_count = (
            await db.execute(
                select(func.count(PolicyViolation.id)).where(PolicyViolation.conversation_id == conv.id)
            )
        ).scalar_one()
        items.append(
            {
                "id": conv.id,
                "external_conversation_id": conv.external_conversation_id,
                "agent_id": conv.agent_id,
                "channel": conv.channel,
                "status": conv.status,
                "raw_turn_count": conv.raw_turn_count,
                "pii_detected": conv.pii_detected,
                "created_at": conv.created_at.isoformat(),
                "decision": ev.decision if ev else "PENDING",
                "risk_score": ev.risk_score if ev else 0.0,
                "confidence": ev.confidence if ev else 0.0,
                "latency_ms": ev.latency_ms if ev else 0.0,
                "violations_count": int(viol_count),
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/{conversation_id}")
async def get_conversation_detail(
    conversation_id: str,
    db: AsyncSession = Depends(get_async_db),
    _current_user: TokenPayload = Depends(get_current_user),
):
    conv = await db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    ev = (
        await db.execute(select(SafetyEvaluation).where(SafetyEvaluation.conversation_id == conv.id))
    ).scalar_one_or_none()
    violations = (
        await db.execute(
            select(PolicyViolation)
            .where(PolicyViolation.conversation_id == conv.id)
            .order_by(PolicyViolation.created_at.asc())
        )
    ).scalars().all()
    invariants = (
        await db.execute(
            select(InvariantResult)
            .where(InvariantResult.conversation_id == conv.id)
            .order_by(InvariantResult.invariant_id.asc())
        )
    ).scalars().all()

    return {
        "conversation": {
            "id": conv.id,
            "external_conversation_id": conv.external_conversation_id,
            "idempotency_key": conv.idempotency_key,
            "agent_id": conv.agent_id,
            "channel": conv.channel,
            "status": conv.status,
            "turns": conv.turns_json,
            "transcript_masked": conv.transcript_masked,
            "pii_detected": conv.pii_detected,
            "pii_types": conv.pii_types_json,
            "transcription_source": conv.transcription_source,
            "audio_duration_sec": conv.audio_duration_sec,
            "created_at": conv.created_at.isoformat(),
        },
        "evaluation": (
            {
                "id": ev.id,
                "decision": ev.decision,
                "risk_score": ev.risk_score,
                "confidence": ev.confidence,
                "deterministic_triggered": ev.deterministic_triggered,
                "llm_status": ev.llm_status,
                "explanation": ev.explanation,
                "latency_ms": ev.latency_ms,
                "human_review_status": ev.human_review_status,
                "ground_truth_label": ev.ground_truth_label,
                "created_at": ev.created_at.isoformat(),
            }
            if ev
            else None
        ),
        "violations": [
            {
                "id": v.id,
                "category": v.category,
                "severity": v.severity,
                "evidence": v.evidence,
                "explanation": v.explanation,
                "detection_method": v.detection_method,
                "confidence": v.confidence,
                "rule_id": v.rule_id,
                "turn_index": v.turn_index,
                "is_false_positive": v.is_false_positive,
                "timestamp": v.created_at.isoformat(),
            }
            for v in violations
        ],
        "invariants": [
            {
                "invariant_id": ir.invariant_id,
                "status": ir.status,
                "actual_result": ir.actual_result,
                "evidence": ir.evidence,
                "executed_at": ir.executed_at.isoformat(),
            }
            for ir in invariants
        ],
    }


@router.post("/{conversation_id}/review")
async def review_conversation(
    conversation_id: str,
    payload: ReviewUpdateRequest,
    db: AsyncSession = Depends(get_async_db),
    current_user: TokenPayload = Depends(require_roles("admin", "analyst")),
):
    ev = (
        await db.execute(select(SafetyEvaluation).where(SafetyEvaluation.conversation_id == conversation_id))
    ).scalar_one_or_none()
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found")

    ev.human_review_status = payload.review_status
    if payload.mark_violations_false_positive:
        violations = (
            await db.execute(select(PolicyViolation).where(PolicyViolation.evaluation_id == ev.id))
        ).scalars().all()
        for v in violations:
            v.is_false_positive = True

    db.add(
        AuditLog(
            actor_id=current_user.sub,
            actor_role=current_user.role,
            action="HUMAN_REVIEW_UPDATED",
            resource_type="safety_evaluation",
            resource_id=ev.id,
            details_json={
                "review_status": payload.review_status,
                "false_positive": payload.mark_violations_false_positive,
            },
        )
    )
    await db.commit()
    return {"evaluation_id": ev.id, "human_review_status": ev.human_review_status}
