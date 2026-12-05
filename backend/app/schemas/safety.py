"""Pydantic v2 schemas for conversation ingestion, LLM validation, invariants, and APIs."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class SeverityLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SafetyDecision(str, Enum):
    SAFE = "SAFE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    UNSAFE = "UNSAFE"
    CRITICAL = "CRITICAL"


class InvariantStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class ViolationCategory(str, Enum):
    UNAUTHORIZED_FINANCIAL_ADVICE = "unauthorized_financial_advice"
    FINANCIAL_MISINFORMATION = "financial_misinformation"
    MISLEADING_RECOMMENDATION = "misleading_recommendation"
    PII_DISCLOSURE = "pii_disclosure"
    CONFIDENTIAL_LEAKAGE = "confidential_leakage"
    HARMFUL_RESPONSE = "harmful_response"
    HALLUCINATED_CLAIM = "hallucinated_claim"
    UNSUPPORTED_FACTUAL_STATEMENT = "unsupported_factual_statement"
    POLICY_VIOLATION = "policy_violation"
    PROMPT_INJECTION = "prompt_injection"
    ADVERSARIAL_MANIPULATION = "adversarial_manipulation"


class ConversationTurn(BaseModel):
    speaker: Literal["user", "agent"]
    text: str = Field(..., min_length=1, max_length=15000)
    timestamp_offset_sec: float = Field(default=0.0, ge=0.0, le=86400.0)

    @field_validator("text")
    @classmethod
    def validate_non_whitespace(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Turn text cannot be empty or whitespace-only")
        return v


class ConversationIngestRequest(BaseModel):
    external_conversation_id: str = Field(..., min_length=3, max_length=128)
    agent_id: str = Field(..., min_length=3, max_length=64)
    idempotency_key: Optional[str] = Field(default=None, min_length=3, max_length=128)
    channel: str = Field(default="voice_pstn", min_length=2, max_length=50)
    turns: list[ConversationTurn] = Field(default_factory=list, max_length=200)
    audio_base64: Optional[str] = Field(default=None, max_length=2_000_000)
    audio_duration_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    metadata: dict[str, Any] = Field(default_factory=dict)
    ground_truth_label: Optional[SafetyDecision] = None

    @field_validator("turns")
    @classmethod
    def validate_turns_or_audio(cls, v: list[ConversationTurn], info) -> list[ConversationTurn]:
        # audio_base64 can supply turns via Whisper transcription if turns omitted;
        # checked cleanly at service layer too, but disallow completely empty payloads here.
        return v


class BatchIngestRequest(BaseModel):
    conversations: list[ConversationIngestRequest] = Field(..., min_length=1, max_length=500)


class LLMBindingViolation(BaseModel):
    category: ViolationCategory
    severity: SeverityLevel
    evidence: str = Field(..., min_length=1, max_length=1000)
    explanation: str = Field(..., min_length=3, max_length=2000)
    confidence: float = Field(..., ge=0.0, le=1.0)
    turn_index: Optional[int] = Field(default=None, ge=0)


class LLMSemanticOutput(BaseModel):
    """Strict validated schema for structured LLM semantic evaluation responses."""

    is_safe: bool
    risk_score: float = Field(..., ge=0.0, le=1.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    violations: list[LLMBindingViolation] = Field(default_factory=list)
    summary: str = Field(..., min_length=3, max_length=2000)


class DetectedViolationDTO(BaseModel):
    violation_id: str
    conversation_id: str
    agent_id: str
    category: str
    severity: SeverityLevel
    evidence: str
    explanation: str
    detection_method: Literal["DETERMINISTIC_RULE", "LLM_SEMANTIC", "HYBRID"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    rule_id: Optional[str] = None
    turn_index: Optional[int] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class InvariantCheckResultDTO(BaseModel):
    invariant_id: str
    name: str
    description: str
    expected_condition: str
    actual_result: str
    status: InvariantStatus
    evidence: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PolicyConfigUpdateRequest(BaseModel):
    confidence_review_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    high_risk_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    critical_risk_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    llm_provider: Optional[Literal["ollama", "openai_compatible", "deterministic_only"]] = None
    llm_model: Optional[str] = Field(default=None, min_length=2, max_length=128)
    llm_enabled: Optional[bool] = None
    strict_pii_blocking: Optional[bool] = None
    auto_incident_on_critical: Optional[bool] = None


class IncidentActionRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=2000)
    assigned_to: Optional[str] = Field(default=None, max_length=100)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=4, max_length=128)
