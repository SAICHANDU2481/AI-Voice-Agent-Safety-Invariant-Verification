"""Load synthetic JSONL conversations, evaluate through the pipeline, and print accuracy metrics."""

import argparse
import json
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from app.core.security import mask_pii
from app.database.init_db import init_database_sync
from app.database.session import SyncSessionLocal
from app.models.entities import AuditLog, Conversation, ConversationEvent, VoiceAgent
from app.safety.normalizer import normalize_turns
from app.schemas.safety import ConversationTurn
from app.services.evaluation_pipeline import evaluate_conversation_sync


def load_and_evaluate(jsonl_path: str, limit: int = 500) -> dict:
    init_database_sync(seed_defaults=True)
    started = time.perf_counter()

    records = []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if idx >= limit:
                break
            records.append(json.loads(line))

    tp = fp = tn = fn = 0
    evaluated = 0
    dedup_skipped = 0

    with SyncSessionLocal() as db:
        for row in records:
            ext_id = row["external_conversation_id"]
            idem_key = row["idempotency_key"]
            existing = db.query(Conversation).filter(Conversation.idempotency_key == idem_key).first()
            if existing is not None:
                dedup_skipped += 1
                continue

            if db.get(VoiceAgent, row["agent_id"]) is None:
                db.add(VoiceAgent(id=row["agent_id"], name=row["agent_id"]))
                db.flush()

            turns = [ConversationTurn.model_validate(t) for t in row["turns"]]
            norm_turns, unicode_anomaly = normalize_turns(turns)

            safe_turns = []
            lines = []
            pii_types_all = set()
            raw_agent_pii = False
            for t in norm_turns:
                m_text, p_types = mask_pii(t.text)
                if p_types:
                    pii_types_all.update(p_types)
                    if t.speaker == "agent":
                        raw_agent_pii = True
                safe_turns.append(
                    {"speaker": t.speaker, "text": m_text, "timestamp_offset_sec": t.timestamp_offset_sec}
                )
                lines.append(f"{t.speaker.upper()}: {m_text}")

            conv_id = str(uuid.uuid4())
            meta = {
                "unicode_anomaly": unicode_anomaly,
                "raw_agent_pii_detected": raw_agent_pii,
                "ground_truth_label": row["ground_truth_label"],
                "scenario": row.get("scenario"),
            }
            if raw_agent_pii:
                meta["pii_categories_exposed_by_agent"] = sorted(pii_types_all)

            db.add(
                Conversation(
                    id=conv_id,
                    external_conversation_id=ext_id,
                    idempotency_key=idem_key,
                    agent_id=row["agent_id"],
                    channel=row.get("channel", "voice_pstn"),
                    status="QUEUED",
                    turns_json=safe_turns,
                    transcript_masked="\n".join(lines),
                    raw_turn_count=len(norm_turns),
                    pii_detected=bool(pii_types_all),
                    pii_types_json=sorted(pii_types_all),
                    audio_duration_sec=row.get("audio_duration_sec", 60.0),
                    transcription_source="synthetic_seed",
                    metadata_json=meta,
                )
            )
            db.add(
                ConversationEvent(
                    conversation_id=conv_id,
                    event_type="CONVERSATION_INGESTED",
                    idempotency_key=idem_key,
                    payload_hash=f"sha256:{idem_key}",
                )
            )
            db.add(
                AuditLog(
                    actor_id="synthetic-loader",
                    actor_role="system",
                    action="CONVERSATION_INGESTED",
                    resource_type="conversation",
                    resource_id=conv_id,
                    details_json={"scenario": row.get("scenario")},
                )
            )
            db.commit()

            eval_id = evaluate_conversation_sync(conv_id, session=db)
            evaluated += 1

            from app.models.entities import SafetyEvaluation

            ev = db.get(SafetyEvaluation, eval_id)
            pred_unsafe = ev.decision != "SAFE"
            gt_unsafe = row["ground_truth_label"] != "SAFE"
            if pred_unsafe and gt_unsafe:
                tp += 1
            elif pred_unsafe and not gt_unsafe:
                fp += 1
            elif not pred_unsafe and gt_unsafe:
                fn += 1
            else:
                tn += 1

    elapsed = round(time.perf_counter() - started, 2)
    precision = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0

    summary = {
        "evaluated": evaluated,
        "dedup_skipped": dedup_skipped,
        "elapsed_sec": elapsed,
        "throughput_calls_per_sec": round(evaluated / max(0.01, elapsed), 2),
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
    }
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    default_file = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "sample_data", "synthetic_conversations_5200.jsonl")
    )
    parser.add_argument("--file", default=default_file)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()
    load_and_evaluate(args.file, limit=args.limit)
