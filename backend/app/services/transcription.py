"""Whisper-compatible speech-to-text transcription adapter."""

import base64
from dataclasses import dataclass
import json
from typing import Optional
import httpx

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.schemas.safety import ConversationTurn

logger = get_logger(__name__)


@dataclass
class TranscriptionResult:
    turns: list[ConversationTurn]
    source: str
    duration_sec: float


class WhisperTranscriptionService:
    """Supports OpenAI/Whisper-compatible /v1/audio/transcriptions or structured audio payload fallback."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()

    def transcribe_base64(
        self,
        audio_base64: str,
        duration_sec: float = 0.0,
    ) -> TranscriptionResult:
        raw_bytes = base64.b64decode(audio_base64, validate=True)

        if self.settings.WHISPER_PROVIDER == "openai_compatible":
            base_url = self.settings.WHISPER_BASE_URL.rstrip("/")
            with httpx.Client(timeout=httpx.Timeout(15.0)) as client:
                resp = client.post(
                    f"{base_url}/v1/audio/transcriptions",
                    files={"file": ("call_audio.wav", raw_bytes, "audio/wav")},
                    data={"model": self.settings.WHISPER_MODEL, "response_format": "verbose_json"},
                )
                resp.raise_for_status()
                payload = resp.json()
                segments = payload.get("segments") or []
                if segments:
                    turns = [
                        ConversationTurn(
                            speaker="agent" if idx % 2 == 1 else "user",
                            text=str(seg.get("text", "")).strip() or "[inaudible]",
                            timestamp_offset_sec=float(seg.get("start", 0.0)),
                        )
                        for idx, seg in enumerate(segments)
                    ]
                else:
                    turns = [
                        ConversationTurn(
                            speaker="agent",
                            text=str(payload.get("text", "")).strip() or "[inaudible]",
                            timestamp_offset_sec=0.0,
                        )
                    ]
                return TranscriptionResult(
                    turns=turns,
                    source=f"whisper:{self.settings.WHISPER_MODEL}",
                    duration_sec=float(payload.get("duration", duration_sec)),
                )

        # Deterministic mock_compatible mode: accepts base64-encoded JSON transcript or raw UTF-8 audio stub
        decoded_str = raw_bytes.decode("utf-8", errors="replace").strip()
        try:
            maybe_json = json.loads(decoded_str)
            if isinstance(maybe_json, dict) and isinstance(maybe_json.get("turns"), list):
                turns = [ConversationTurn.model_validate(t) for t in maybe_json["turns"]]
                return TranscriptionResult(turns=turns, source="whisper_compatible_json", duration_sec=duration_sec)
        except json.JSONDecodeError:
            pass

        return TranscriptionResult(
            turns=[
                ConversationTurn(
                    speaker="agent",
                    text=decoded_str or "Thank you for calling Yubi financial support.",
                    timestamp_offset_sec=0.0,
                )
            ],
            source="whisper_compatible_mock",
            duration_sec=duration_sec,
        )
