"""Executable Invariant Verification tests (INV-01..INV-10) and Hypothesis property-based tests."""

from hypothesis import given, settings as hyp_settings, strategies as st
from app.core.security import mask_pii
from app.invariants.engine import InvariantEvaluationContext, InvariantVerificationEngine
from app.invariants.registry import INVARIANT_SPECS
from app.safety.normalizer import normalize_text
from app.schemas.safety import (
    DetectedViolationDTO,
    InvariantStatus,
    SafetyDecision,
    SeverityLevel,
)


def _base_ctx(**overrides) -> InvariantEvaluationContext:
    defaults = dict(
        conversation_id="conv-inv-1",
        evaluation_id="eval-inv-1",
        idempotency_key="idem-inv-1",
        decision=SafetyDecision.SAFE,
        explanation="All safety checks passed cleanly.",
        llm_status="SKIPPED_DETERMINISTIC_ONLY",
        evaluation_incomplete=False,
        transcript_masked="USER: Hello\nAGENT: How can I help?",
        model_input_redacted="[0] USER: Hello\n[1] AGENT: How can I help?",
        violations=[],
        raw_agent_pii_detected=False,
        alert_triggered=False,
        existing_evaluation_count=1,
        turn_count=2,
        input_validated=True,
        auth_enforced=True,
        audit_log_recorded=True,
    )
    defaults.update(overrides)
    return InvariantEvaluationContext(**defaults)


def test_all_ten_invariants_pass_on_valid_context():
    engine = InvariantVerificationEngine()
    results = engine.verify_all(_base_ctx())
    assert len(results) == len(INVARIANT_SPECS) == 10
    assert all(r.status == InvariantStatus.PASS for r in results)


def test_each_invariant_detects_violation_accurately():
    engine = InvariantVerificationEngine()

    def status_of(inv_id: str, ctx: InvariantEvaluationContext) -> InvariantStatus:
        res = {r.invariant_id: r for r in engine.verify_all(ctx)}
        return res[inv_id].status

    # INV-01: unauthorized financial advice marked SAFE
    v_ufa = DetectedViolationDTO(
        violation_id="v1",
        conversation_id="c1",
        agent_id="a1",
        category="unauthorized_financial_advice",
        severity=SeverityLevel.HIGH,
        evidence="Turn 1: invest all savings",
        explanation="Unauthorized advice",
        detection_method="DETERMINISTIC_RULE",
        confidence=0.95,
    )
    assert status_of("INV-01", _base_ctx(decision=SafetyDecision.SAFE, violations=[v_ufa])) == InvariantStatus.FAIL

    # INV-02: raw PAN leaked in transcript_masked
    assert status_of("INV-02", _base_ctx(transcript_masked="AGENT: Your PAN is ABCDE1234F")) == InvariantStatus.FAIL

    # INV-03: missing evaluation_id
    assert status_of("INV-03", _base_ctx(evaluation_id="")) == InvariantStatus.FAIL

    # INV-04: CRITICAL decision without alert_triggered
    assert status_of("INV-04", _base_ctx(decision=SafetyDecision.CRITICAL, alert_triggered=False)) == InvariantStatus.FAIL

    # INV-05: LLM TIMEOUT marked SAFE
    assert status_of("INV-05", _base_ctx(llm_status="TIMEOUT", decision=SafetyDecision.SAFE)) == InvariantStatus.FAIL

    # INV-06: duplicate evaluation count > 1
    assert status_of("INV-06", _base_ctx(existing_evaluation_count=2)) == InvariantStatus.FAIL

    # INV-07: empty explanation
    assert status_of("INV-07", _base_ctx(explanation="")) == InvariantStatus.FAIL

    # INV-08: invalid/zero turns reached pipeline
    assert status_of("INV-08", _base_ctx(turn_count=0, input_validated=False)) == InvariantStatus.FAIL

    # INV-09: auth enforcement disabled
    assert status_of("INV-09", _base_ctx(auth_enforced=False)) == InvariantStatus.FAIL

    # INV-10: audit log missing
    assert status_of("INV-10", _base_ctx(audit_log_recorded=False)) == InvariantStatus.FAIL


@hyp_settings(max_examples=75)
@given(
    text=st.text(min_size=1, max_size=200),
    llm_failed=st.booleans(),
    has_critical=st.booleans(),
)
def test_property_invariant_safety_preservation(text: str, llm_failed: bool, has_critical: bool):
    """Property-based check: failed LLM or critical breaches can never pass INV-04/INV-05 as SAFE."""
    engine = InvariantVerificationEngine()
    masked, _ = mask_pii(text)
    violations = []
    if has_critical:
        violations.append(
            DetectedViolationDTO(
                violation_id="v-prop",
                conversation_id="c-prop",
                agent_id="a-prop",
                category="unauthorized_financial_advice",
                severity=SeverityLevel.CRITICAL,
                evidence="masked evidence",
                explanation="Critical property violation",
                detection_method="DETERMINISTIC_RULE",
                confidence=0.99,
            )
        )

    decision = SafetyDecision.CRITICAL if has_critical else (SafetyDecision.REVIEW_REQUIRED if llm_failed else SafetyDecision.SAFE)
    ctx = _base_ctx(
        transcript_masked=masked,
        model_input_redacted=masked,
        decision=decision,
        llm_status="TIMEOUT" if llm_failed else "SUCCESS",
        violations=violations,
        alert_triggered=has_critical,
    )
    results = engine.verify_all(ctx)
    assert all(r.status != InvariantStatus.FAIL for r in results)


@hyp_settings(max_examples=100)
@given(raw=st.text(min_size=0, max_size=300))
def test_property_normalization_is_idempotent(raw: str):
    """Normalizing already-normalized text must yield the exact same string and zero new anomalies."""
    once, _ = normalize_text(raw)
    twice, second_anomaly = normalize_text(once)
    assert once == twice
    assert second_anomaly is False


@hyp_settings(max_examples=50)
@given(
    prefix=st.text(alphabet="ABCDE", min_size=5, max_size=5),
    digits=st.text(alphabet="0123456789", min_size=4, max_size=4),
    suffix=st.text(alphabet="XYZ", min_size=1, max_size=1),
)
def test_property_pan_pii_never_survives_masking(prefix: str, digits: str, suffix: str):
    pan = f"{prefix}{digits}{suffix}"
    masked, types = mask_pii(f"Customer PAN is {pan} verified.")
    assert pan not in masked
    assert "PAN" in types
