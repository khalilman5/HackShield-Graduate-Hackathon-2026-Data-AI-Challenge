"""Audio agent: whichever transcript we can honestly obtain.

The preferred path is Groq's speech model when ``GROQ_API_KEY`` is configured.
A sidecar transcript next to the recording is accepted as a fallback, because the
hackathon allows one. When neither exists the agent reports ``low_quality`` and
stops. It never invents what a caller said: a guessed transcript would be the
worst possible evidence to cite.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from ..models import Evidence, SourceType
from ..validation import ResolvedAttachment
from . import text as text_agent

AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".webm"}
WHISPER_MODEL = os.getenv("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo")

NO_BACKEND = (
    "low_quality: aucun modèle de transcription n'est inclus ; "
    "un transcript est requis pour {name}"
)
LLM_FAILED = (
    "low_quality: la transcription de {name} a échoué ({reason}) ; "
    "un transcript est requis"
)


@dataclass
class AudioResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    transcribed: list[str] = field(default_factory=list)


def transcribe(path: Path) -> str | None:
    """Transcribe one clip with Groq, or return None when that is not possible.

    Returning None is the honest answer: the caller then reports a missing
    transcript instead of inventing one.
    """
    from ..llm import network_enabled
    if not network_enabled():
        return None
    from ..capabilities import _groq_key
    key = _groq_key()
    if not key or key == "YOUR_API_KEY_HERE":
        return None
    if not Path(path).is_file():
        return None
    try:
        from groq import Groq
    except ImportError:
        return None

    try:
        client = Groq(api_key=key, timeout=120.0)
        with Path(path).open("rb") as handle:
            result = client.audio.transcriptions.create(
                file=(Path(path).name, handle.read()),
                model=WHISPER_MODEL,
                response_format="json",
                temperature=0,
            )
    except Exception:  # noqa: BLE001 - caller records the failure as low_quality
        return None
    text = getattr(result, "text", None)
    if text is None and isinstance(result, dict):
        text = result.get("text")
    return text.strip() if isinstance(text, str) and text.strip() else None


def find_transcript(path: Path) -> Path | None:
    """Locate a sidecar transcript such as ``call.wav.txt`` or ``call.txt``."""
    candidates = [
        path.with_suffix(path.suffix + ".txt"),
        path.with_suffix(".txt"),
        path.with_suffix(".md"),
    ]
    for candidate in candidates:
        if candidate.exists() and candidate != path:
            return candidate
    return None


def extract(attachments: list[ResolvedAttachment]) -> AudioResult:
    result = AudioResult()

    for attachment in attachments:
        path = attachment.path
        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        if not attachment.exists:
            continue

        transcript_path = find_transcript(path)
        transcript = None
        if transcript_path is not None:
            transcript = text_agent.read_text(transcript_path)
        if transcript is None:
            transcript = transcribe(path)

        if transcript is None or not transcript.strip():
            result.issues.append(NO_BACKEND.format(name=path.name))
            continue

        result.transcribed.append(path.name)
        result.evidences.append(
            Evidence(
                evidence_id=f"ev-audio-{_slug(path.stem)}-transcript",
                source_type=SourceType.AUDIO,
                source_ref=f"{transcript_path.name if transcript_path else path.name}#transcript",
                claim=(
                    "Transcription de l'enregistrement du déclarant : "
                    f"{transcript.strip()[:280]}"
                ),
                confidence=0.80,
                attributes={
                    "transcript_source": (
                        transcript_path.name if transcript_path else "speech_model"
                    ),
                    "language": "und",
                },
            )
        )

    return result


def _slug(value: str) -> str:
    import re

    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "unnamed"
