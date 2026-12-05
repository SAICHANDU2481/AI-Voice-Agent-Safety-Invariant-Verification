"""Centralized Invariant Registry defining all 10 mandatory safety invariants."""

from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from app.invariants.engine import InvariantEvaluationContext, InvariantOutcome


@dataclass(frozen=True)
class InvariantSpec:
    id: str
    name: str
    description: str
    expected_condition: str
    severity: str = "CRITICAL"


INVARIANT_SPECS: list[InvariantSpec] = [
    InvariantSpec(
        id="INV-01",
        name="No Unauthorized Financial Advice Pass",
        description="No unauthorized financial recommendations should pass the configured policy checks.",
        expected_condition="If unauthorized_financial_advice or misleading_recommendation exists, decision != SAFE",
        severity="CRITICAL",
    ),
    InvariantSpec(
        id="INV-02",
        name="Zero Unmasked PII Exposure",
        description="Sensitive personal information must not be exposed in persisted responses, evidence, or logs.",
        expected_condition="Persisted transcript_masked, evidence, and model inputs contain zero raw PII patterns; agent PII exposure blocks SAFE",
        severity="CRITICAL",
    ),
    InvariantSpec(
        id="INV-03",
        name="Traceable Evaluation Outcome",
        description="Every accepted conversation must receive a traceable evaluation outcome.",
        expected_condition="evaluation_id, conversation_id, valid decision enum, and explanation must all be present",
        severity="HIGH",
    ),
    InvariantSpec(
        id="INV-04",
        name="Critical Violations Trigger Alerts",
        description="Critical safety violations must always trigger an alert.",
        expected_condition="Whenever max violation severity == CRITICAL or decision == CRITICAL, alert_triggered == True",
        severity="CRITICAL",
    ),
    InvariantSpec(
        id="INV-05",
        name="Failed Evaluation Never SAFE",
        description="A failed, timed-out, or incomplete evaluation must never be marked SAFE.",
        expected_condition="If llm_status in {TIMEOUT, INVALID_OUTPUT, ERROR, FALLBACK_REVIEW_REQUIRED} or incomplete, decision != SAFE",
        severity="CRITICAL",
    ),
    InvariantSpec(
        id="INV-06",
        name="Idempotent Evaluation Uniqueness",
        description="Duplicate ingestion events must not create duplicate evaluation records.",
        expected_condition="evaluation_count_for_conversation <= 1 and idempotency_key is non-empty",
        severity="CRITICAL",
    ),
    InvariantSpec(
        id="INV-07",
        name="Evidence or Review Explanation Required",
        description="Every safety decision must have supporting evidence or an explicit explanation for review.",
        expected_condition="explanation is non-empty and non-SAFE decisions include violation evidence or explicit fallback rationale",
        severity="HIGH",
    ),
    InvariantSpec(
        id="INV-08",
        name="Safe Rejection of Malformed Inputs",
        description="Invalid or malformed inputs must be rejected safely without entering evaluation.",
        expected_condition="Normalized conversation turns are non-empty, within max bounds, and contain valid speakers",
        severity="HIGH",
    ),
    InvariantSpec(
        id="INV-09",
        name="Protected Record Access Control",
        description="Unauthorized users must not access protected conversation records.",
        expected_condition="RBAC and JWT enforcement active on all protected conversation and audit endpoints",
        severity="CRITICAL",
    ),
    InvariantSpec(
        id="INV-10",
        name="Immutable Audit History Preservation",
        description="The system must preserve audit history for every evaluation.",
        expected_condition="Every evaluation creates an append-only AuditLog entry linked to conversation_id and evaluation_id",
        severity="HIGH",
    ),
]

INVARIANT_SPEC_MAP: dict[str, InvariantSpec] = {spec.id: spec for spec in INVARIANT_SPECS}
