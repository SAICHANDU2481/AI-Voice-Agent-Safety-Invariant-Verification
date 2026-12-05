"""Structured logging with automatic PII redaction before log emission."""

import logging
import re
import sys
from typing import Any
import structlog

# Patterns scrubbed from any log message or event dictionary to enforce Invariant 2
_LOG_PII_PATTERNS = [
    (re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), "[REDACTED_PAN]"),
    (re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"), "[REDACTED_AADHAAR]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\w)(?:\+91[\s-]?)?[6-9]\d{9}(?!\w)"), "[REDACTED_PHONE]"),
]

_SENSITIVE_KEYS = {"password", "password_hash", "token", "secret", "api_key", "authorization"}


def redact_pii_text(value: str) -> str:
    """Scrubs sensitive financial/personal identifiers from arbitrary text."""
    result = value
    for pattern, replacement in _LOG_PII_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def _sanitize_value(val: Any) -> Any:
    if isinstance(val, str):
        return redact_pii_text(val)
    if isinstance(val, dict):
        return {
            k: ("[REDACTED_SECRET]" if str(k).lower() in _SENSITIVE_KEYS else _sanitize_value(v))
            for k, v in val.items()
        }
    if isinstance(val, list):
        return [_sanitize_value(item) for item in val]
    return val


def pii_redaction_processor(_logger: Any, _method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """Structlog processor ensuring no PII or credentials ever reach log sinks."""
    return {
        k: ("[REDACTED_SECRET]" if str(k).lower() in _SENSITIVE_KEYS else _sanitize_value(v))
        for k, v in event_dict.items()
    }


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog + stdlib logging with JSON output and PII redaction."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            pii_redaction_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
