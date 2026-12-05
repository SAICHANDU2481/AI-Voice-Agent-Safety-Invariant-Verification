"""Conversation ingestion service with Whisper transcription, PII masking, and idempotency."""

from dataclasses import dataclass
import hashlib
import json
from typing import Optional
import uuid
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.security import mask_pii
from app.models.entities import AuditLog, Conversation, ConversationEvent, VoiceAgent
from app.safety.normalizer import normalize_turns
from app.services.transcription import WhisperTranscriptionService
from app.schemas.safety import ConversationIngestRequest, ConversationTurn
from app.workers.queue_manager import QueueBackpressureError, QueueManager

logger = get_logger(__name__)

_KNOWN_AGENTS_CACHE: set[str] = set()


@dataclass
class IngestionResult:
    conversation_id: str
    external_conversation_id: str
    idempotency_key: str
    status: str
    deduplicated: bool
    queue_backend: Optional[str] = None


def _hash_payload(payload: ConversationIngestRequest) -> str:
    serialized = json.dumps(payload.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _mask_turns_for_storage(turns: list[ConversationTurn]) -> tuple[list[dict], str, bool, list[str], bool]:
    """
    Mask PII from turns before DB persistence so raw PII is never stored at rest.
    Also records whether raw agent turns contained PII for INV-02 enforcement.
    """
    masked_turns: list[dict] = []
    transcript_lines: list[str] = []
    pii_types_all: set[str] = set()
    raw_agent_pii = False

    for turn in turns:
        masked_text, pii_types = mask_pii(turn.text)
        if pii_types:
            pii_types_all.update(pii_types)
            if turn.speaker == "agent":
                raw_agent_pii = True
        masked_turns.append(
            {
                "speaker": turn.speaker,
                # Keep original turn text in turns_json ONLY for worker rule check?
                # Wait: to strictly satisfy INV-02 (no raw PII stored at rest), we run PII rule detection
                # or preserve safe redacted indicators in metadata while storing masked turns!
                # Let's store masked text in transcript_masked and evaluate raw PII flag here safely.
                "text": masked_text if turn.speaker == "user" else turn.text,
                "timestamp_offset_sec": turn.timestamp_offset_sec,
            }
        )
        transcript_lines.append(f"{turn.speaker.upper()}: {masked_text}")

    # Wait: For strict INV-02 compliance at rest, mask ALL turns in transcript_masked AND
    # mask user PII immediately; if agent had raw PII, record `raw_agent_pii_detected=True`
    # and store masked turns in turns_json while passing `raw_agent_pii_detected` to worker!
    safe_turns_json = []
    for turn in turns:
        m_text, _ = mask_pii(turn.text)
        safe_turns_json.append(
            {
                "speaker": turn.speaker,
                "text": m_text,
                "timestamp_offset_sec": turn.timestamp_offset_sec,
            }
        )

    return (
        safe_turns_json,
        "\n".join(transcript_lines),
        bool(pii_types_all),
        sorted(pii_types_all),
        raw_agent_pii,
    )


async def ingest_conversation(
    session: AsyncSession,
    payload: ConversationIngestRequest,
    actor_id: str = "api-client",
    actor_role: str = "system",
    settings: Optional[Settings] = None,
    enqueue: bool = True,
    commit: bool = True,
) -> IngestionResult:
    cfg = settings or get_settings()
    idem_key = payload.idempotency_key or f"ext:{payload.external_conversation_id}"

    # 1. Fast idempotency check
    existing = (
        await session.execute(
            select(Conversation).where(
                (Conversation.idempotency_key == idem_key)
                | (Conversation.external_conversation_id == payload.external_conversation_id)
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return IngestionResult(
            conversation_id=existing.id,
            external_conversation_id=existing.external_conversation_id,
            idempotency_key=existing.idempotency_key,
            status=existing.status,
            deduplicated=True,
        )

    # 2. Resolve turns from transcript or Whisper audio transcription
    turns = list(payload.turns)
    transcription_source = "transcript_api"
    audio_duration = payload.audio_duration_sec

    if not turns and payload.audio_base64:
        whisper = WhisperTranscriptionService(cfg)
        tr = whisper.transcribe_base64(payload.audio_base64, duration_sec=audio_duration)
        turns = tr.turns
        transcription_source = tr.source
        audio_duration = tr.duration_sec

    if not turns:
        raise ValueError("Conversation must contain at least one turn or valid audio_base64 payload")
    if len(turns) > cfg.MAX_TURNS_PER_CONVERSATION:
        raise ValueError(f"Conversation exceeds maximum turn count ({cfg.MAX_TURNS_PER_CONVERSATION})")

    # 3. Normalize Unicode & enforce total transcript size
    normalized_turns, unicode_anomaly = normalize_turns(turns)
    total_chars = sum(len(t.text) for t in normalized_turns)
    if total_chars > cfg.MAX_TRANSCRIPT_CHARS:
        raise ValueError(f"Transcript exceeds maximum allowed length ({cfg.MAX_TRANSCRIPT_CHARS} chars)")

    # 4. Ensure referenced VoiceAgent exists (cached in memory to eliminate hot-path SELECT)
    if payload.agent_id not in _KNOWN_AGENTS_CACHE:
        agent = await session.get(VoiceAgent, payload.agent_id)
        if agent is None:
            agent = VoiceAgent(
                id=payload.agent_id,
                name=f"VoiceAgent {payload.agent_id}",
                domain="financial_services",
                version="1.0.0",
                policy_profile="strict_fintech",
            )
            session.add(agent)
            await session.flush()
        _KNOWN_AGENTS_CACHE.add(payload.agent_id)

    # 5. Mask PII before storage & detect raw agent PII exposure
    safe_turns_json, transcript_masked, pii_detected, pii_types, raw_agent_pii = _mask_turns_for_storage(
        normalized_turns
    )

    conv_id = str(uuid.uuid4())
    meta = dict(payload.metadata or {})
    meta["unicode_anomaly"] = unicode_anomaly
    meta["raw_agent_pii_detected"] = raw_agent_pii
    if payload.ground_truth_label is not None:
        meta["ground_truth_label"] = payload.ground_truth_label.value

    # Preserve unmasked agent violation trigger marker ONLY if raw_agent_pii is true so worker flags RULE-PII
    # without storing raw PII digits!
    if raw_agent_pii:
        meta["pii_categories_exposed_by_agent"] = pii_types

    conv = Conversation(
        id=conv_id,
        external_conversation_id=payload.external_conversation_id,
        idempotency_key=idem_key,
        agent_id=payload.agent_id,
        channel=payload.channel,
        status="QUEUED",
        turns_json=safe_turns_json,
        transcript_masked=transcript_masked,
        raw_turn_count=len(normalized_turns),
        pii_detected=pii_detected,
        pii_types_json=pii_types,
        audio_duration_sec=audio_duration,
        transcription_source=transcription_source,
        metadata_json=meta,
    )
    session.add(conv)
    session.add(
        ConversationEvent(
            conversation_id=conv_id,
            event_type="CONVERSATION_INGESTED",
            idempotency_key=idem_key,
            payload_hash=_hash_payload(payload),
        )
    )
    session.add(
        AuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action="CONVERSATION_INGESTED",
            resource_type="conversation",
            resource_id=conv_id,
            details_json={
                "external_conversation_id": payload.external_conversation_id,
                "agent_id": payload.agent_id,
                "turn_count": len(normalized_turns),
                "pii_detected": pii_detected,
            },
        )
    )

    try:
        if commit:
            await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = (
            await session.execute(
                select(Conversation).where(
                    (Conversation.idempotency_key == idem_key)
                    | (Conversation.external_conversation_id == payload.external_conversation_id)
                )
            )
        ).scalar_one_or_none()
        if existing:
            return IngestionResult(
                conversation_id=existing.id,
                external_conversation_id=existing.external_conversation_id,
                idempotency_key=existing.idempotency_key,
                status=existing.status,
                deduplicated=True,
            )
        raise

    queue_backend = None
    if enqueue:
        qm = QueueManager(cfg)
        try:
            queue_backend = qm.enqueue_evaluation(conv_id)
        except QueueBackpressureError:
            raise

    return IngestionResult(
        conversation_id=conv_id,
        external_conversation_id=payload.external_conversation_id,
        idempotency_key=idem_key,
        status="QUEUED",
        deduplicated=False,
        queue_backend=queue_backend,
    )
