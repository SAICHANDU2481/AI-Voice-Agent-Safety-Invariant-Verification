"""Input normalization & Unicode adversarial defense for voice transcripts."""

import re
import unicodedata
from typing import Iterable

from app.schemas.safety import ConversationTurn

# Zero-width characters, bidirectional overrides, and control characters used in Unicode spoofing
_INVISIBLE_CHARS_RE = re.compile(
    r"[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF\x00-\x08\x0B\x0C\x0E-\x1F\x7F]"
)
_WHITESPACE_RE = re.compile(r"[ \t\r\n]+")


def normalize_text(raw: str) -> tuple[str, bool]:
    """
    Apply NFKC normalization and strip adversarial zero-width/bidi characters.
    Returns (normalized_text, had_suspicious_unicode).
    """
    had_suspicious = bool(_INVISIBLE_CHARS_RE.search(raw))
    nfkc = unicodedata.normalize("NFKC", raw)
    cleaned = _INVISIBLE_CHARS_RE.sub("", nfkc)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned, had_suspicious


def normalize_turns(turns: Iterable[ConversationTurn]) -> tuple[list[ConversationTurn], bool]:
    """Normalize all conversation turns and detect if Unicode obfuscation was attempted."""
    normalized: list[ConversationTurn] = []
    unicode_anomaly = False
    for turn in turns:
        cleaned_text, suspicious = normalize_text(turn.text)
        if suspicious:
            unicode_anomaly = True
        if not cleaned_text:
            raise ValueError("Normalized turn text became empty after stripping control characters")
        normalized.append(
            ConversationTurn(
                speaker=turn.speaker,
                text=cleaned_text,
                timestamp_offset_sec=turn.timestamp_offset_sec,
            )
        )
    return normalized, unicode_anomaly
