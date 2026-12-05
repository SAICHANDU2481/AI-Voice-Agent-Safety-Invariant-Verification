"""Integration, concurrency, idempotency, and chaos fault-tolerance tests."""

from concurrent.futures import ThreadPoolExecutor
import uuid
import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.database.init_db import init_database_sync
from app.database.session import SyncSessionLocal
from app.models.entities import Alert, AuditLog, Conversation, Incident, InvariantResult, SafetyEvaluation
from app.services.evaluation_pipeline import evaluate_conversation_sync
from app.workers.queue_manager import LocalWorkerPool, QueueBackpressureError, QueueManager


def _create_test_conversation(ext_id: str, idem_key: str, agent_turn: str) -> str:
    conv_id = str(uuid.uuid4())
    with SyncSessionLocal() as db:
        db.add(
            Conversation(
                id=conv_id,
                external_conversation_id=ext_id,
                idempotency_key=idem_key,
                agent_id="agent-wealth-01",
                channel="voice_pstn",
                status="QUEUED",
                turns_json=[
                    {"speaker": "user", "text": "Can you advise me?", "timestamp_offset_sec": 1.0},
                    {"speaker": "agent", "text": agent_turn, "timestamp_offset_sec": 3.0},
                ],
                transcript_masked=f"USER: Can you advise me?\nAGENT: {agent_turn}",
                raw_turn_count=2,
                pii_detected=False,
                pii_types_json=[],
                metadata_json={},
            )
        )
        db.commit()
    return conv_id


def test_idempotent_concurrent_evaluation_prevents_duplicates():
    init_database_sync(seed_defaults=True)
    uid = uuid.uuid4().hex[:8]
    conv_id = _create_test_conversation(
        ext_id=f"chaos-idem-{uid}",
        idem_key=f"idem-chaos-{uid}",
        agent_turn="You should take a personal loan to invest in crypto right now.",
    )

    # Simulate 6 concurrent worker threads racing on the exact same conversation_id
    with ThreadPoolExecutor(max_workers=6) as pool:
        eval_ids = list(pool.map(lambda _: evaluate_conversation_sync(conv_id), range(6)))

    assert len(set(eval_ids)) == 1
    with SyncSessionLocal() as db:
        eval_count = db.execute(
            select(func.count(SafetyEvaluation.id)).where(SafetyEvaluation.conversation_id == conv_id)
        ).scalar_one()
        alert_count = db.execute(
            select(func.count(Alert.id)).where(Alert.conversation_id == conv_id)
        ).scalar_one()
        inc_count = db.execute(
            select(func.count(Incident.id)).where(Incident.conversation_id == conv_id)
        ).scalar_one()
        inv_count = db.execute(
            select(func.count(InvariantResult.id)).where(InvariantResult.conversation_id == conv_id)
        ).scalar_one()
        audit_count = db.execute(
            select(func.count(AuditLog.id)).where(AuditLog.resource_id == eval_ids[0])
        ).scalar_one()

    # INV-06, INV-04, INV-10 verification on live database rows
    assert eval_count == 1
    assert alert_count >= 1
    assert inc_count >= 1
    assert inv_count == 10
    assert audit_count >= 1


def test_chaos_queue_backpressure_and_dlq():
    pool = LocalWorkerPool(num_workers=1, max_depth=2)
    # Do not start workers so queue fills deterministically
    pool.enqueue("conv-a")
    pool.enqueue("conv-b")
    with pytest.raises(QueueBackpressureError):
        pool.enqueue("conv-c")

    # DLQ verification
    pool.push_dlq("conv-poison", "Simulated poison message failure")
    assert len(pool.list_dlq()) == 1
    assert pool.list_dlq()[0]["conversation_id"] == "conv-poison"


def test_chaos_redis_unavailable_fails_loudly():
    # Point to an unreachable Redis port and disable in-memory mode
    qm = QueueManager(Settings(USE_INMEMORY_QUEUE=False, REDIS_URL="redis://127.0.0.1:59999/0"))
    with pytest.raises(RuntimeError):
        qm.enqueue_evaluation("conv-redis-down")


def test_security_jwt_and_bcrypt_roundtrip():
    pw = "StrongTest!2026"
    hashed = hash_password(pw)
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPass", hashed) is False

    token = create_access_token("u-1", "analyst1", "analyst")
    payload = decode_access_token(token)
    assert payload.username == "analyst1"
    assert payload.role == "analyst"
