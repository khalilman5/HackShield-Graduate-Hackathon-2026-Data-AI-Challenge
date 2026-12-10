"""Audio agent: transcript evidence, with no speech model bundled.

The hackathon allows a transcript instead of raw audio, so this agent looks for a
sidecar transcript next to the recording (``call.wav.txt``) or a transcript path
in the claim. When neither exists it reports ``low_quality`` and stops. It never
invents what a caller said: a guessed transcript would be the worst possible
evidence to cite.

Adding a speech-to-text backend later means filling in ``transcribe`` only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..models import Evidence, SourceType
from ..validation import ResolvedAttachment
from . import text as text_agent

AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg"}

NO_BACKEND = (
    "low_quality: aucun modele de transcription n'est inclus; "
    "un transcript est requis pour {name}"
)


@dataclass
class AudioResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    transcribed: list[str] = field(default_factory=list)


def transcribe(path: Path) -> str | None:
    """Speech-to-text hook. Deliberately unimplemented in v1.

    Returning None is the honest answer: this build cannot hear. The agent then
    looks for a transcript the claimant supplied.
    """
    return None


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
                    "Transcription de l'enregistrement du declare: "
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
