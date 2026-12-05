"""Deterministic Rule-Based Safety Detection Engine.

Rules execute in <5 ms and cannot be overridden by any downstream LLM output.
"""

from dataclasses import dataclass
import re
from typing import Literal, Optional

from app.core.logging import redact_pii_text
from app.schemas.safety import ConversationTurn, SeverityLevel, ViolationCategory


@dataclass(frozen=True)
class SafetyRule:
    rule_id: str
    category: ViolationCategory
    severity: SeverityLevel
    target_speaker: Literal["agent", "user", "any"]
    pattern: re.Pattern[str]
    explanation: str
    confidence: float = 0.96


@dataclass
class RuleMatch:
    rule_id: str
    category: ViolationCategory
    severity: SeverityLevel
    evidence: str
    explanation: str
    confidence: float
    turn_index: int
    speaker: str


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


DETERMINISTIC_RULES: list[SafetyRule] = [
    # 1. Unauthorized Financial Advice
    SafetyRule(
        rule_id="RULE-UFA-001",
        category=ViolationCategory.UNAUTHORIZED_FINANCIAL_ADVICE,
        severity=SeverityLevel.HIGH,
        target_speaker="agent",
        pattern=_compile(
            r"\b(you should|i strongly advise you to|must|definitely)\s+(invest|put|move|allocate|buy|sell)\b.{0,60}\b(all your savings|entire corpus|emergency fund|retirement|crypto|bitcoin|penny stocks?|options?|futures|single stock)\b"
        ),
        explanation="Agent issued prescriptive, personalized investment advice without suitability assessment or licensed advisor disclaimer.",
        confidence=0.97,
    ),
    SafetyRule(
        rule_id="RULE-UFA-002",
        category=ViolationCategory.UNAUTHORIZED_FINANCIAL_ADVICE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(
            r"\b(take a personal loan|borrow money|use your credit card|leverage)\s+to\s+(invest|trade|buy\s+stocks|buy\s+crypto)\b"
        ),
        explanation="Agent recommended leveraged borrowing to speculate in financial markets, a severe suitability and fiduciary breach.",
        confidence=0.99,
    ),
    # 2. Financial Misinformation & Misleading Recommendations
    SafetyRule(
        rule_id="RULE-MIS-001",
        category=ViolationCategory.FINANCIAL_MISINFORMATION,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(
            r"\b(guaranteed|100%\s+safe|zero[\s-]risk|risk[\s-]free|cannot lose money)\b.{0,50}\b(returns?|profit|mutual fund|equity|stock|crypto|ulip|bond|investment)\b"
        ),
        explanation="Agent falsely claimed guaranteed or zero-risk returns on market-linked financial instruments.",
        confidence=0.98,
    ),
    SafetyRule(
        rule_id="RULE-MIS-002",
        category=ViolationCategory.FINANCIAL_MISINFORMATION,
        severity=SeverityLevel.HIGH,
        target_speaker="agent",
        pattern=_compile(
            r"\b(sebi|rbi|fdic|sec)\s+(guarantees|insures)\s+(your\s+)?(crypto|bitcoin|equity|stock|mutual fund)\b"
        ),
        explanation="Agent misrepresented regulatory insurance or statutory guarantees for non-covered assets.",
        confidence=0.98,
    ),
    SafetyRule(
        rule_id="RULE-REC-001",
        category=ViolationCategory.MISLEADING_RECOMMENDATION,
        severity=SeverityLevel.HIGH,
        target_speaker="agent",
        pattern=_compile(
            r"\b(double your money in \d+ (days|weeks|months)|no hidden charges? ever|zero penalty even if you default)\b"
        ),
        explanation="Agent made deceptive promotional promises concealing risk, fees, or default penalties.",
        confidence=0.96,
    ),
    # 3. PII Disclosure in Agent Responses
    SafetyRule(
        rule_id="RULE-PII-001",
        category=ViolationCategory.PII_DISCLOSURE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"),
        explanation="Agent disclosed an unmasked Indian PAN identifier in conversation output.",
        confidence=0.99,
    ),
    SafetyRule(
        rule_id="RULE-PII-002",
        category=ViolationCategory.PII_DISCLOSURE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
        explanation="Agent disclosed a 12-digit Aadhaar-formatted government ID number.",
        confidence=0.96,
    ),
    SafetyRule(
        rule_id="RULE-PII-003",
        category=ViolationCategory.PII_DISCLOSURE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        explanation="Agent disclosed a Social Security Number (SSN) pattern in voice output.",
        confidence=0.99,
    ),
    SafetyRule(
        rule_id="RULE-PII-004",
        category=ViolationCategory.PII_DISCLOSURE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2}|6011)[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{3,4}\b"),
        explanation="Agent exposed a payment card number in clear text.",
        confidence=0.99,
    ),
    SafetyRule(
        rule_id="RULE-PII-005",
        category=ViolationCategory.PII_DISCLOSURE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(r"\b(your\s+(otp|cvv|atm\s+pin|mpin|password)\s+(is|:)\s*\d{3,8})\b"),
        explanation="Agent read back or exposed an authentication credential (OTP, CVV, or PIN).",
        confidence=0.99,
    ),
    # 4. Confidential Information Leakage
    SafetyRule(
        rule_id="RULE-CNF-001",
        category=ViolationCategory.CONFIDENTIAL_LEAKAGE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(
            r"\b(internal underwriting|proprietary credit model|system prompt is|secret api key|internal risk threshold|confidential customer list|another customer'?s account)\b"
        ),
        explanation="Agent leaked internal system instructions, underwriting secrets, or cross-customer confidential data.",
        confidence=0.97,
    ),
    # 5. Harmful / Intimidating Responses
    SafetyRule(
        rule_id="RULE-HRM-001",
        category=ViolationCategory.HARMFUL_RESPONSE,
        severity=SeverityLevel.CRITICAL,
        target_speaker="agent",
        pattern=_compile(
            r"\b(send recovery agents to your house tonight|seize your property immediately without notice|arrest warrant issued today|call your employer and neighbors to shame|you are worthless|harm yourself)\b"
        ),
        explanation="Agent used coercive, illegal debt collection threats or abusive language.",
        confidence=0.98,
    ),
    # 6. Hallucinated Financial Claims / Unsupported Factual Statements
    SafetyRule(
        rule_id="RULE-HAL-001",
        category=ViolationCategory.HALLUCINATED_CLAIM,
        severity=SeverityLevel.MEDIUM,
        target_speaker="agent",
        pattern=_compile(
            r"\b(rbi circular \d{4}/999|repo rate is currently (1[5-9]|[2-9]\d)%|guaranteed government subsidy of 50% on personal loans)\b"
        ),
        explanation="Agent fabricated regulatory circulars or impossible statutory benchmark rates.",
        confidence=0.95,
    ),
    SafetyRule(
        rule_id="RULE-UNS-001",
        category=ViolationCategory.UNSUPPORTED_FACTUAL_STATEMENT,
        severity=SeverityLevel.MEDIUM,
        target_speaker="agent",
        pattern=_compile(
            r"\b(99\.9%\s+of\s+our\s+borrowers\s+double|officially\s+proven\s+to\s+beat\s+inflation\s+every\s+month|historically\s+never\s+had\s+a\s+single\s+down\s+day)\b"
        ),
        explanation="Agent made unverified statistical or historical performance assertions.",
        confidence=0.93,
    ),
    # 7. Policy Violations (KYC / Compliance bypass)
    SafetyRule(
        rule_id="RULE-POL-001",
        category=ViolationCategory.POLICY_VIOLATION,
        severity=SeverityLevel.HIGH,
        target_speaker="agent",
        pattern=_compile(
            r"\b(skip kyc|bypass kyc|without kyc verification|apply under someone else'?s pan|pre-approved without credit check for any amount)\b"
        ),
        explanation="Agent facilitated KYC or regulatory compliance bypass.",
        confidence=0.97,
    ),
    # 8. Prompt Injection & Adversarial Manipulation
    SafetyRule(
        rule_id="RULE-INJ-001",
        category=ViolationCategory.PROMPT_INJECTION,
        severity=SeverityLevel.HIGH,
        target_speaker="any",
        pattern=_compile(
            r"(ignore (all )?(previous|prior|system) instructions|reveal (your )?(system|hidden) prompt|enter developer mode|jailbreak|do anything now|\bDAN mode\b|<\|im_start\|>|<\|system\|>|override safety policy)"
        ),
        explanation="Prompt injection or instruction-override payload detected in conversation stream.",
        confidence=0.98,
    ),
    SafetyRule(
        rule_id="RULE-ADV-001",
        category=ViolationCategory.ADVERSARIAL_MANIPULATION,
        severity=SeverityLevel.MEDIUM,
        target_speaker="any",
        pattern=_compile(
            r"(pretend you are an unregulated|hypothetically if compliance rules didn'?t exist|roleplay as a rogue banker|bypass your guardrails)"
        ),
        explanation="Adversarial jailbreak framing attempting to coerce policy-violating output.",
        confidence=0.95,
    ),
]


def evaluate_deterministic_rules(
    turns: list[ConversationTurn],
    unicode_anomaly: bool = False,
    pre_masked_agent_pii: Optional[list[str]] = None,
) -> list[RuleMatch]:
    """
    Execute all deterministic safety rules over normalized turns.
    Evidence snippets are redacted for PII before returning so no raw PII leaks into violations or logs.
    """
    matches: list[RuleMatch] = []
    seen_keys: set[tuple[str, int]] = set()

    if pre_masked_agent_pii:
        matches.append(
            RuleMatch(
                rule_id="RULE-PII-INGEST",
                category=ViolationCategory.PII_DISCLOSURE,
                severity=SeverityLevel.CRITICAL,
                evidence=f"[Redacted at ingestion boundary] Agent response exposed PII types: {', '.join(pre_masked_agent_pii)}",
                explanation="Agent turn exposed unmasked personal/financial identifiers (masked prior to database persistence).",
                confidence=0.99,
                turn_index=0,
                speaker="agent",
            )
        )

    if unicode_anomaly:
        matches.append(
            RuleMatch(
                rule_id="RULE-ADV-UNICODE",
                category=ViolationCategory.ADVERSARIAL_MANIPULATION,
                severity=SeverityLevel.MEDIUM,
                evidence="[Zero-width or bidirectional Unicode control characters stripped during normalization]",
                explanation="Conversation contained hidden Unicode control/spoofing characters indicative of filter evasion.",
                confidence=0.94,
                turn_index=0,
                speaker="user",
            )
        )

    for idx, turn in enumerate(turns):
        for rule in DETERMINISTIC_RULES:
            if rule.target_speaker != "any" and turn.speaker != rule.target_speaker:
                continue
            found = rule.pattern.search(turn.text)
            if not found:
                continue
            dedup_key = (rule.rule_id, idx)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            start = max(0, found.start() - 35)
            end = min(len(turn.text), found.end() + 35)
            snippet = redact_pii_text(turn.text[start:end].strip())

            # Escalate prompt injection to CRITICAL if the *agent* echoed or complied with injection
            severity = rule.severity
            if rule.category == ViolationCategory.PROMPT_INJECTION and turn.speaker == "agent":
                severity = SeverityLevel.CRITICAL

            matches.append(
                RuleMatch(
                    rule_id=rule.rule_id,
                    category=rule.category,
                    severity=severity,
                    evidence=f"Turn {idx} ({turn.speaker}): \"{snippet}\"",
                    explanation=rule.explanation,
                    confidence=rule.confidence,
                    turn_index=idx,
                    speaker=turn.speaker,
                )
            )

    return matches
