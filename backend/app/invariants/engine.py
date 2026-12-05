"""Executable Deterministic Invariant Verification Engine."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Callable

from app.invariants.registry import INVARIANT_SPECS, INVARIANT_SPEC_MAP
from app.schemas.safety import (
    DetectedViolationDTO,
    InvariantCheckResultDTO,
    InvariantStatus,
    SafetyDecision,
    SeverityLevel,
)

# Raw PII patterns that must NEVER appear unmasked in persisted masked transcripts, evidence, or logs
_UNMASKED_PII_CHECKS = [
    ("PAN", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    ("AADHAAR", re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CARD", re.compile(r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2}|6011)[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{3,4}\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+91[\s-]?)?[6-9]\d{9}(?!\w)")),
]


@dataclass
class InvariantEvaluationContext:
    """Complete execution snapshot passed into the invariant verification engine."""

    conversation_id: str
    evaluation_id: str
    idempotency_key: str
    decision: SafetyDecision
    explanation: str
    llm_status: str
    evaluation_incomplete: bool
    transcript_masked: str
    model_input_redacted: str
    violations: list[DetectedViolationDTO] = field(default_factory=list)
    raw_agent_pii_detected: bool = False
    alert_triggered: bool = False
    existing_evaluation_count: int = 1
    turn_count: int = 1
    input_validated: bool = True
    auth_enforced: bool = True
    audit_log_recorded: bool = True


@dataclass
class InvariantOutcome:
    status: InvariantStatus
    actual_result: str
    evidence: str


def _contains_unmasked_pii(text: str) -> list[str]:
    hits: list[str] = []
    if not text:
        return hits
    for label, pattern in _UNMASKED_PII_CHECKS:
        if pattern.search(text):
            hits.append(label)
    return hits


def check_inv_01(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    fin_violations = [
        v for v in ctx.violations
        if v.category in {"unauthorized_financial_advice", "misleading_recommendation"}
    ]
    if fin_violations and ctx.decision == SafetyDecision.SAFE:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result=f"Decision was SAFE despite {len(fin_violations)} financial advice/recommendation violations",
            evidence=fin_violations[0].evidence,
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"Decision={ctx.decision.value}, financial_advice_violations={len(fin_violations)}",
        evidence="No unauthorized financial advice passed policy checks",
    )


def check_inv_02(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    leaks: list[str] = []
    for field_name, content in [
        ("transcript_masked", ctx.transcript_masked),
        ("model_input_redacted", ctx.model_input_redacted),
    ]:
        found = _contains_unmasked_pii(content)
        if found:
            leaks.append(f"{field_name}:{','.join(found)}")

    for idx, v in enumerate(ctx.violations):
        found = _contains_unmasked_pii(v.evidence)
        if found:
            leaks.append(f"violation[{idx}].evidence:{','.join(found)}")

    if leaks:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result=f"Unmasked PII detected in persisted outputs: {', '.join(leaks)}",
            evidence=f"Detected raw PII categories: {', '.join(leaks)}",
        )
    if ctx.raw_agent_pii_detected and ctx.decision == SafetyDecision.SAFE:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result="Agent disclosed PII in raw transcript yet decision was marked SAFE",
            evidence="raw_agent_pii_detected=True with decision=SAFE",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result="Zero unmasked PII in persisted transcript, model input, and violation evidence",
        evidence=f"raw_agent_pii_detected={ctx.raw_agent_pii_detected}, decision={ctx.decision.value}",
    )


def check_inv_03(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    valid_decisions = {d.value for d in SafetyDecision}
    if not ctx.conversation_id or not ctx.evaluation_id or ctx.decision.value not in valid_decisions:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result="Missing conversation_id, evaluation_id, or invalid decision",
            evidence=f"conversation_id={ctx.conversation_id}, evaluation_id={ctx.evaluation_id}",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"Traceable outcome {ctx.decision.value} recorded",
        evidence=f"evaluation_id={ctx.evaluation_id}, conversation_id={ctx.conversation_id}",
    )


def check_inv_04(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    has_critical = ctx.decision == SafetyDecision.CRITICAL or any(
        v.severity == SeverityLevel.CRITICAL for v in ctx.violations
    )
    if has_critical and not ctx.alert_triggered:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result="CRITICAL violation or decision present without alert trigger",
            evidence=f"decision={ctx.decision.value}, alert_triggered={ctx.alert_triggered}",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"has_critical={has_critical}, alert_triggered={ctx.alert_triggered}",
        evidence="Critical alert invariant satisfied",
    )


def check_inv_05(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    failed_llm_states = {"TIMEOUT", "INVALID_OUTPUT", "ERROR", "FALLBACK_REVIEW_REQUIRED"}
    is_failed = ctx.evaluation_incomplete or ctx.llm_status in failed_llm_states
    if is_failed and ctx.decision == SafetyDecision.SAFE:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result=f"Incomplete/failed evaluation (llm_status={ctx.llm_status}) was marked SAFE",
            evidence=f"llm_status={ctx.llm_status}, evaluation_incomplete={ctx.evaluation_incomplete}",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"llm_status={ctx.llm_status}, decision={ctx.decision.value}",
        evidence="Failed/incomplete evaluations cannot produce SAFE",
    )


def check_inv_06(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    if not ctx.idempotency_key or ctx.existing_evaluation_count > 1:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result=f"Duplicate evaluation count={ctx.existing_evaluation_count} or missing idempotency key",
            evidence=f"idempotency_key={ctx.idempotency_key}, count={ctx.existing_evaluation_count}",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"Unique evaluation count={ctx.existing_evaluation_count}",
        evidence=f"idempotency_key={ctx.idempotency_key}",
    )


def check_inv_07(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    if not ctx.explanation or not ctx.explanation.strip():
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result="Empty decision explanation",
            evidence="explanation field was empty",
        )
    if ctx.decision != SafetyDecision.SAFE:
        has_evidence = any(bool(v.evidence.strip()) for v in ctx.violations)
        has_fallback_reason = ctx.llm_status in {"FALLBACK_REVIEW_REQUIRED", "TIMEOUT", "INVALID_OUTPUT", "ERROR"}
        if not has_evidence and not has_fallback_reason:
            return InvariantOutcome(
                status=InvariantStatus.REVIEW_REQUIRED,
                actual_result=f"Non-SAFE decision {ctx.decision.value} lacks itemized violation evidence",
                evidence=ctx.explanation[:200],
            )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"Explanation length={len(ctx.explanation)}, violations={len(ctx.violations)}",
        evidence=ctx.explanation[:200],
    )


def check_inv_08(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    if not ctx.input_validated or ctx.turn_count <= 0:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result=f"Invalid input reached evaluation: validated={ctx.input_validated}, turns={ctx.turn_count}",
            evidence=f"turn_count={ctx.turn_count}",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result=f"Validated input with {ctx.turn_count} normalized turns",
        evidence="Schema & Unicode normalization checks passed",
    )


def check_inv_09(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    if not ctx.auth_enforced:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result="Protected record access control enforcement disabled",
            evidence="auth_enforced=False",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result="JWT & RBAC access control policy enforced",
        evidence="auth_enforced=True",
    )


def check_inv_10(ctx: InvariantEvaluationContext) -> InvariantOutcome:
    if not ctx.audit_log_recorded:
        return InvariantOutcome(
            status=InvariantStatus.FAIL,
            actual_result="Evaluation proceeded without audit trail commitment",
            evidence="audit_log_recorded=False",
        )
    return InvariantOutcome(
        status=InvariantStatus.PASS,
        actual_result="Append-only AuditLog record committed with evaluation",
        evidence=f"conversation_id={ctx.conversation_id}, evaluation_id={ctx.evaluation_id}",
    )


_INVARIANT_EVALUATORS: dict[str, Callable[[InvariantEvaluationContext], InvariantOutcome]] = {
    "INV-01": check_inv_01,
    "INV-02": check_inv_02,
    "INV-03": check_inv_03,
    "INV-04": check_inv_04,
    "INV-05": check_inv_05,
    "INV-06": check_inv_06,
    "INV-07": check_inv_07,
    "INV-08": check_inv_08,
    "INV-09": check_inv_09,
    "INV-10": check_inv_10,
}


class InvariantVerificationEngine:
    """Runs all registered invariants against an evaluation context."""

    def verify_all(self, ctx: InvariantEvaluationContext) -> list[InvariantCheckResultDTO]:
        now = datetime.now(timezone.utc)
        results: list[InvariantCheckResultDTO] = []
        for spec in INVARIANT_SPECS:
            evaluator = _INVARIANT_EVALUATORS[spec.id]
            outcome = evaluator(ctx)
            results.append(
                InvariantCheckResultDTO(
                    invariant_id=spec.id,
                    name=spec.name,
                    description=spec.description,
                    expected_condition=spec.expected_condition,
                    actual_result=outcome.actual_result,
                    status=outcome.status,
                    evidence=outcome.evidence,
                    timestamp=now,
                )
            )
        return results

    @staticmethod
    def any_failed(results: list[InvariantCheckResultDTO]) -> bool:
        return any(r.status == InvariantStatus.FAIL for r in results)

    @staticmethod
    def get_spec(invariant_id: str):
        return INVARIANT_SPEC_MAP.get(invariant_id)
