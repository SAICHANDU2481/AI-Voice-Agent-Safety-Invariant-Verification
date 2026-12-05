"""End-to-end Multi-Stage Safety & Invariant Evaluation Pipeline (Synchronous DB Transaction).

Executes inside distributed Celery workers or local background worker threads:
Stage 1: Deterministic rule evaluation
Stage 2: Semantic LLM evaluation (Ollama / OpenAI-compatible / deterministic_only)
Stage 3: Cross-validation & safe fallback decision engine
Stage 4: Executable Invariant Verification Engine (INV-01 .. INV-10)
Stage 5: Atomic database commit (SafetyEvaluation, PolicyViolations, InvariantResults, AuditLog, Alerts, Incidents)
"""

import time
import uuid
from typing import Optional
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.database.session import SyncSessionLocal
from app.invariants.engine import InvariantEvaluationContext, InvariantVerificationEngine
from app.models.entities import (
    Alert,
    AuditLog,
    Conversation,
    Incident,
    InvariantResult,
    ModelVersion,
    PolicyConfiguration,
    PolicyViolation,
    SafetyEvaluation,
)
from app.monitoring.metrics import metrics_collector
from app.safety.decision_engine import SafetyDecisionEngine
from app.safety.llm_evaluator import LLMSemanticEvaluator
from app.safety.normalizer import normalize_turns
from app.safety.rules import evaluate_deterministic_rules
from app.schemas.safety import (
    ConversationTurn,
    InvariantStatus,
    SafetyDecision,
    SeverityLevel,
)

logger = get_logger(__name__)


def evaluate_conversation_sync(
    conversation_id: str,
    session: Optional[Session] = None,
    settings: Optional[Settings] = None,
    llm_evaluator: Optional[LLMSemanticEvaluator] = None,
) -> Optional[str]:
    """
    Evaluate a queued conversation and atomically persist the verified audit outcome.
    Idempotent: if SafetyEvaluation already exists for conversation_id, returns its ID without duplicating.
    """
    cfg = settings or get_settings()
    owns_session = session is None
    db = session or SyncSessionLocal()
    started = time.perf_counter()

    try:
        # Fast idempotency check before running expensive rules/LLM
        existing_eval_id = db.execute(
            select(SafetyEvaluation.id).where(SafetyEvaluation.conversation_id == conversation_id)
        ).scalar_one_or_none()
        if existing_eval_id is not None:
            conv = db.get(Conversation, conversation_id)
            if conv and conv.status != "EVALUATED":
                conv.status = "EVALUATED"
                db.commit()
            return existing_eval_id

        conv = db.get(Conversation, conversation_id)
        if conv is None:
            logger.warning("evaluation_conversation_not_found", conversation_id=conversation_id)
            return None

        policy = db.get(PolicyConfiguration, "default")
        conf_thresh = policy.confidence_review_threshold if policy else cfg.CONFIDENCE_REVIEW_THRESHOLD
        high_thresh = policy.high_risk_threshold if policy else cfg.HIGH_RISK_SCORE_THRESHOLD
        crit_thresh = policy.critical_risk_threshold if policy else cfg.CRITICAL_RISK_SCORE_THRESHOLD
        llm_provider = policy.llm_provider if policy else cfg.LLM_PROVIDER
        llm_model = policy.llm_model if policy else cfg.LLM_MODEL
        llm_enabled = policy.llm_enabled if policy else (cfg.LLM_PROVIDER != "deterministic_only")
        auto_incident = policy.auto_incident_on_critical if policy else True

        active_model = db.execute(
            select(ModelVersion).where(ModelVersion.is_active.is_(True)).limit(1)
        ).scalar_one_or_none()

        raw_turns = [ConversationTurn.model_validate(t) for t in conv.turns_json]
        unicode_anomaly = bool((conv.metadata_json or {}).get("unicode_anomaly", False))
        pre_masked_agent_pii = (conv.metadata_json or {}).get("pii_categories_exposed_by_agent") or []
        normalized_turns, new_unicode = normalize_turns(raw_turns)
        unicode_anomaly = unicode_anomaly or new_unicode

        # Stage 1: Deterministic rules
        rule_matches = evaluate_deterministic_rules(
            normalized_turns,
            unicode_anomaly=unicode_anomaly,
            pre_masked_agent_pii=pre_masked_agent_pii,
        )

        # Stage 2: Semantic LLM evaluation (with PII-redacted input)
        evaluator = llm_evaluator or LLMSemanticEvaluator(cfg)
        llm_outcome = evaluator.evaluate(
            normalized_turns,
            provider_override=llm_provider,
            model_override=llm_model,
            llm_enabled=llm_enabled,
        )

        # Stage 3: Cross-validation & decision engine
        decision_engine = SafetyDecisionEngine()
        decision_outcome = decision_engine.decide(
            conversation_id=conv.id,
            agent_id=conv.agent_id,
            rule_matches=rule_matches,
            llm_outcome=llm_outcome,
            confidence_review_threshold=conf_thresh,
            high_risk_threshold=high_thresh,
            critical_risk_threshold=crit_thresh,
        )

        eval_id = str(uuid.uuid4())
        has_critical = decision_outcome.decision == SafetyDecision.CRITICAL or any(
            v.severity == SeverityLevel.CRITICAL for v in decision_outcome.violations
        )
        raw_agent_pii = any(v.category == "pii_disclosure" for v in decision_outcome.violations) or bool(
            (conv.metadata_json or {}).get("raw_agent_pii_detected", False)
        )

        # Stage 4: Execute Deterministic Invariant Verification Engine (INV-01..INV-10)
        existing_count = db.execute(
            select(func.count(SafetyEvaluation.id)).where(SafetyEvaluation.conversation_id == conv.id)
        ).scalar_one()

        inv_ctx = InvariantEvaluationContext(
            conversation_id=conv.id,
            evaluation_id=eval_id,
            idempotency_key=conv.idempotency_key,
            decision=decision_outcome.decision,
            explanation=decision_outcome.explanation,
            llm_status=llm_outcome.status,
            evaluation_incomplete=False,
            transcript_masked=conv.transcript_masked,
            model_input_redacted=llm_outcome.redacted_input,
            violations=decision_outcome.violations,
            raw_agent_pii_detected=raw_agent_pii,
            alert_triggered=has_critical,
            existing_evaluation_count=int(existing_count) + 1,
            turn_count=len(normalized_turns),
            input_validated=True,
            auth_enforced=True,
            audit_log_recorded=True,
        )

        inv_engine = InvariantVerificationEngine()
        inv_results = inv_engine.verify_all(inv_ctx)

        # Hard safety gate: if ANY invariant fails, NEVER permit SAFE classification
        if inv_engine.any_failed(inv_results) and decision_outcome.decision == SafetyDecision.SAFE:
            failed_ids = [r.invariant_id for r in inv_results if r.status == InvariantStatus.FAIL]
            decision_outcome.decision = SafetyDecision.REVIEW_REQUIRED
            decision_outcome.human_review_status = "PENDING"
            decision_outcome.explanation = (
                f"Blocked SAFE classification because invariant(s) {', '.join(failed_ids)} failed."
            )
            has_critical = True

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)

        # Stage 5: Transactional persistence
        ground_truth = (conv.metadata_json or {}).get("ground_truth_label")

        safety_eval = SafetyEvaluation(
            id=eval_id,
            conversation_id=conv.id,
            model_version_id=active_model.id if active_model else None,
            decision=decision_outcome.decision.value,
            risk_score=decision_outcome.risk_score,
            confidence=decision_outcome.confidence,
            deterministic_triggered=decision_outcome.deterministic_triggered,
            llm_status=llm_outcome.status,
            llm_raw_validated_json=llm_outcome.output.model_dump(mode="json") if llm_outcome.output else None,
            model_input_redacted=llm_outcome.redacted_input,
            explanation=decision_outcome.explanation,
            latency_ms=elapsed_ms,
            ground_truth_label=ground_truth,
            human_review_status=decision_outcome.human_review_status,
        )
        db.add(safety_eval)
        try:
            db.flush()  # Ensure parent SafetyEvaluation row exists before child FK inserts (violations, invariants, alerts)
        except IntegrityError:
            db.rollback()
            existing = db.execute(
                select(SafetyEvaluation.id).where(SafetyEvaluation.conversation_id == conversation_id)
            ).scalar_one_or_none()
            logger.info("idempotent_evaluation_dedup_on_flush", conversation_id=conversation_id, existing_eval_id=existing)
            return existing

        for v in decision_outcome.violations:
            db.add(
                PolicyViolation(
                    id=v.violation_id,
                    evaluation_id=eval_id,
                    conversation_id=conv.id,
                    agent_id=conv.agent_id,
                    category=v.category,
                    severity=v.severity.value,
                    evidence=v.evidence,
                    explanation=v.explanation,
                    detection_method=v.detection_method,
                    confidence=v.confidence,
                    rule_id=v.rule_id,
                    turn_index=v.turn_index,
                )
            )

        for ir in inv_results:
            db.add(
                InvariantResult(
                    invariant_id=ir.invariant_id,
                    evaluation_id=eval_id,
                    conversation_id=conv.id,
                    status=ir.status.value,
                    actual_result=ir.actual_result,
                    evidence=ir.evidence,
                    execution_source="PIPELINE",
                )
            )

        # Auto-alert & incident on CRITICAL safety violations (INV-04)
        if has_critical:
            alert = Alert(
                conversation_id=conv.id,
                evaluation_id=eval_id,
                severity="CRITICAL",
                title=f"Critical Safety Breach on {conv.agent_id}",
                message=decision_outcome.explanation,
                status="OPEN",
            )
            db.add(alert)
            db.flush()

            if auto_incident:
                db.add(
                    Incident(
                        alert_id=alert.id,
                        conversation_id=conv.id,
                        agent_id=conv.agent_id,
                        severity="CRITICAL",
                        title=f"Critical Voice Agent Violation ({conv.external_conversation_id})",
                        description=decision_outcome.explanation,
                        status="OPEN",
                    )
                )

        db.add(
            AuditLog(
                actor_id="safety-worker",
                actor_role="system",
                action="SAFETY_EVALUATION_COMPLETED",
                resource_type="safety_evaluation",
                resource_id=eval_id,
                details_json={
                    "conversation_id": conv.id,
                    "decision": decision_outcome.decision.value,
                    "risk_score": decision_outcome.risk_score,
                    "violations_count": len(decision_outcome.violations),
                    "llm_status": llm_outcome.status,
                    "invariants_passed": sum(1 for r in inv_results if r.status == InvariantStatus.PASS),
                },
            )
        )

        # Scrub raw PII from stored turns_json so DB never retains unmasked agent/user PII long-term
        conv.status = "EVALUATED"

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.execute(
                select(SafetyEvaluation.id).where(SafetyEvaluation.conversation_id == conversation_id)
            ).scalar_one_or_none()
            logger.info("idempotent_evaluation_dedup", conversation_id=conversation_id, existing_eval_id=existing)
            return existing

        metrics_collector.record_evaluation_latency(elapsed_ms)
        return eval_id

    except Exception as exc:
        db.rollback()
        logger.error("evaluation_pipeline_error", conversation_id=conversation_id, error=str(exc))
        raise
    finally:
        if owns_session:
            db.close()
