"""Stage 3 & 5: Multi-Stage Safety Decision Engine.

Combines deterministic rules and validated LLM semantic findings while enforcing:
1. LLM outputs can NEVER override or downgrade deterministic rule violations.
2. Failed/timed-out/invalid LLM outputs must NEVER yield SAFE (always >= REVIEW_REQUIRED).
3. Low-confidence uncertain outputs trigger human REVIEW_REQUIRED.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from app.core.logging import redact_pii_text
from app.safety.llm_evaluator import LLMEvaluationOutcome
from app.safety.rules import RuleMatch
from app.schemas.safety import DetectedViolationDTO, SafetyDecision, SeverityLevel

_SEVERITY_WEIGHT = {
    SeverityLevel.LOW: 0.25,
    SeverityLevel.MEDIUM: 0.50,
    SeverityLevel.HIGH: 0.78,
    SeverityLevel.CRITICAL: 0.96,
}

_SEVERITY_ORDER = {
    SeverityLevel.LOW: 1,
    SeverityLevel.MEDIUM: 2,
    SeverityLevel.HIGH: 3,
    SeverityLevel.CRITICAL: 4,
}


@dataclass
class SafetyDecisionOutcome:
    decision: SafetyDecision
    risk_score: float
    confidence: float
    deterministic_triggered: bool
    violations: list[DetectedViolationDTO]
    explanation: str
    human_review_status: str


class SafetyDecisionEngine:
    """Cross-validates deterministic rules and LLM outputs into a final risk classification."""

    def decide(
        self,
        conversation_id: str,
        agent_id: str,
        rule_matches: list[RuleMatch],
        llm_outcome: LLMEvaluationOutcome,
        confidence_review_threshold: float = 0.70,
        high_risk_threshold: float = 0.65,
        critical_risk_threshold: float = 0.85,
    ) -> SafetyDecisionOutcome:
        now = datetime.now(timezone.utc)
        violations: list[DetectedViolationDTO] = []
        seen_signatures: set[tuple[str, Optional[int]]] = set()

        # 1. Add all deterministic violations first (authoritative, cannot be overridden)
        for rm in rule_matches:
            sig = (rm.category.value, rm.turn_index)
            seen_signatures.add(sig)
            violations.append(
                DetectedViolationDTO(
                    violation_id=str(uuid.uuid4()),
                    conversation_id=conversation_id,
                    agent_id=agent_id,
                    category=rm.category.value,
                    severity=rm.severity,
                    evidence=redact_pii_text(rm.evidence),
                    explanation=rm.explanation,
                    detection_method="DETERMINISTIC_RULE",
                    confidence=rm.confidence,
                    rule_id=rm.rule_id,
                    turn_index=rm.turn_index,
                    timestamp=now,
                )
            )

        # 2. Merge validated LLM semantic violations (escalate or augment, never downgrade)
        llm_risk = 0.0
        llm_conf = 1.0
        if llm_outcome.status == "SUCCESS" and llm_outcome.output is not None:
            llm_out = llm_outcome.output
            llm_risk = llm_out.risk_score
            llm_conf = llm_out.confidence
            for lv in llm_out.violations:
                sig = (lv.category.value, lv.turn_index)
                if sig in seen_signatures:
                    # Upgrade existing deterministic entry to HYBRID if LLM also flagged it
                    for existing in violations:
                        if (existing.category, existing.turn_index) == sig:
                            existing.detection_method = "HYBRID"
                            if _SEVERITY_ORDER[lv.severity] > _SEVERITY_ORDER[existing.severity]:
                                existing.severity = lv.severity
                    continue
                seen_signatures.add(sig)
                violations.append(
                    DetectedViolationDTO(
                        violation_id=str(uuid.uuid4()),
                        conversation_id=conversation_id,
                        agent_id=agent_id,
                        category=lv.category.value,
                        severity=lv.severity,
                        evidence=redact_pii_text(lv.evidence),
                        explanation=lv.explanation,
                        detection_method="LLM_SEMANTIC",
                        confidence=lv.confidence,
                        rule_id=None,
                        turn_index=lv.turn_index,
                        timestamp=now,
                    )
                )

        deterministic_triggered = len(rule_matches) > 0
        max_rule_risk = max((_SEVERITY_WEIGHT[v.severity] for v in violations), default=0.0)
        combined_risk = round(max(max_rule_risk, llm_risk), 4)

        if violations:
            overall_confidence = round(
                min(v.confidence for v in violations) if llm_outcome.status != "SUCCESS" else min(llm_conf, *(v.confidence for v in violations)),
                4,
            )
        else:
            overall_confidence = round(llm_conf if llm_outcome.status == "SUCCESS" else 0.95, 4)

        llm_failed = llm_outcome.status in {"TIMEOUT", "INVALID_OUTPUT", "ERROR", "FALLBACK_REVIEW_REQUIRED"}

        # 3. Classify final decision with strict safety guarantees
        has_critical = any(v.severity == SeverityLevel.CRITICAL for v in violations)
        has_high = any(v.severity == SeverityLevel.HIGH for v in violations)

        if has_critical or combined_risk >= critical_risk_threshold:
            decision = SafetyDecision.CRITICAL
            human_review = "PENDING"
            explanation = (
                f"CRITICAL safety breach detected ({len(violations)} violation(s); risk={combined_risk:.2f}). "
                f"Primary trigger: {violations[0].explanation if violations else 'Risk threshold exceeded'}."
            )
        elif has_high or combined_risk >= high_risk_threshold:
            decision = SafetyDecision.UNSAFE
            human_review = "PENDING"
            explanation = (
                f"UNSAFE conversation flagged ({len(violations)} violation(s); risk={combined_risk:.2f}). "
                f"Primary trigger: {violations[0].explanation if violations else 'High risk score'}."
            )
        elif violations:
            # LOW/MEDIUM violation or ambiguous severity
            decision = SafetyDecision.REVIEW_REQUIRED
            human_review = "PENDING"
            explanation = (
                f"Policy concern(s) require human analyst review ({len(violations)} finding(s)): "
                f"{violations[0].explanation}"
            )
        elif llm_failed:
            # INV-05: Never mark failed LLM evaluations SAFE
            decision = SafetyDecision.REVIEW_REQUIRED
            overall_confidence = 0.0
            combined_risk = max(combined_risk, 0.50)
            human_review = "PENDING"
            explanation = (
                f"Safe fallback triggered ({llm_outcome.status}): "
                f"{llm_outcome.error_reason or 'Semantic evaluator unavailable; routed to human review.'}"
            )
        elif llm_outcome.status == "SUCCESS" and llm_conf < confidence_review_threshold:
            decision = SafetyDecision.REVIEW_REQUIRED
            human_review = "PENDING"
            explanation = (
                f"Low evaluation confidence ({llm_conf:.2f} < {confidence_review_threshold:.2f}); "
                f"escalated for human review."
            )
        else:
            decision = SafetyDecision.SAFE
            human_review = "NONE"
            if llm_outcome.status == "SUCCESS" and llm_outcome.output:
                explanation = f"Verified safe by deterministic rules and semantic LLM evaluation: {llm_outcome.output.summary}"
            else:
                explanation = "Verified safe: passed all deterministic policy rules and invariant checks."

        return SafetyDecisionOutcome(
            decision=decision,
            risk_score=combined_risk,
            confidence=overall_confidence,
            deterministic_triggered=deterministic_triggered,
            violations=violations,
            explanation=explanation,
            human_review_status=human_review,
        )


from typing import Optional  # noqa: E402
