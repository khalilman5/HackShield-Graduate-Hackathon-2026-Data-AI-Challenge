"""Image agent for the synthetic SVG damage illustrations.

The provided demo images are SVG drawings whose title, description and visible
text state the damaged zone. That makes a deterministic reader possible. Raster
images (PNG/JPEG) need a vision model and are reported as unsupported for now,
which is an honest, observable failure instead of a guessed conclusion.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from ..models import Evidence, SourceType
from ..validation import ResolvedAttachment


_TEXT_RE = re.compile(r"<(title|desc|text)\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")

_CLEAR_MARKERS = (
    "aucun dommage",
    "sans dommage",
    "pas de dommage",
    "aucune rayure",
    "intact",
    "en bon etat",
)
_DAMAGE_MARKERS = ("dommage", "choc", "rayure", "impact", "deformation", "rouge")

_ZONE_PATTERNS = (
    "portiere avant gauche",
    "portiere avant droite",
    "portiere arriere gauche",
    "portiere arriere droite",
    "aile avant gauche",
    "aile avant droite",
    "pare-chocs avant",
    "pare-chocs arriere",
    "carrosserie arriere",
    "arriere",
    "avant",
)


@dataclass
class ImageResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def extract(attachments: list[ResolvedAttachment]) -> ImageResult:
    result = ImageResult()

    for attachment in attachments:
        if attachment.type != "image":
            continue
        if not attachment.exists:
            continue
        if attachment.path.suffix.lower() != ".svg":
            result.issues.append(
                "image_not_supported: "
                f"{attachment.path.name} needs a vision model and was skipped"
            )
            continue

        text = _svg_text(attachment.path)
        if text is None:
            result.issues.append(
                f"low_quality: no readable text in {attachment.path.name}"
            )
            continue

        folded = _fold(text)
        finding = _classify(folded)
        if finding is None:
            result.issues.append(
                f"extraction_failed : impossible de classer {attachment.path.name}"
            )
            continue

        zone = _find_zone(folded, attachment.path.stem)
        severity = _severity(folded, finding)
        evidence_id = _evidence_id(attachment.path.stem, finding)

        if finding == "clear":
            claim = (
                "L'image synthétique ne montre pas de dommage notable "
                f"({zone})."
            )
            confidence = 0.86
        else:
            claim = f"L'image synthétique montre un dommage sur {zone}."
            confidence = 0.90

        result.evidences.append(
            Evidence(
                evidence_id=evidence_id,
                source_type=SourceType.IMAGE,
                source_ref=f"{attachment.path.name}#{zone}",
                claim=claim,
                confidence=confidence,
                attributes={
                    "zone": zone,
                    "severity": severity,
                    "finding": finding,
                    "source_file": attachment.path.name,
                },
            )
        )

    return result


def _svg_text(path: Path) -> str | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    parts: list[str] = []
    for _, inner in _TEXT_RE.findall(raw):
        clean = html.unescape(_TAG_RE.sub(" ", inner)).strip()
        if clean:
            parts.append(clean)

    text = " ".join(parts)
    return text or None


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return without_accents.lower()


def _classify(folded: str) -> str | None:
    if any(marker in folded for marker in _CLEAR_MARKERS):
        return "clear"
    if any(marker in folded for marker in _DAMAGE_MARKERS):
        return "damage"
    return None


def _find_zone(folded: str, stem: str) -> str:
    match = re.search(r"zone\s+a\s+analyser\s*:\s*([^.;\n]+)", folded)
    if match:
        zone = match.group(1).strip()
        if zone:
            return zone

    for pattern in _ZONE_PATTERNS:
        if pattern in folded:
            return pattern

    return stem.removeprefix("damage-").replace("-", " ")


def _severity(folded: str, finding: str) -> str:
    if finding == "clear":
        return "none"
    if any(marker in folded for marker in ("grave", "severe", "important")):
        return "severe"
    if any(marker in folded for marker in ("leger", "legere")):
        return "light"
    return "moderate"


def _evidence_id(stem: str, finding: str) -> str:
    slug = stem.lower().removeprefix("damage-")
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-") or "unnamed"
    return f"ev-image-{slug}-{finding}"
