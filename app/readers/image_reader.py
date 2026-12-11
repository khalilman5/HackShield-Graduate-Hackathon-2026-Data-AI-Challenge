"""Real image reader: SVG illustrations by their text, photos by YOLO.

The synthetic dataset ships SVG drawings, and a raster detector cannot read them
meaningfully. The collaborator's trained model is for photographs. Routing by
file type keeps both honest instead of forcing one model to cover the other.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from functools import lru_cache
from threading import Lock

from ..models import Evidence
from ..validation import ResolvedAttachment
from ..agents import image as svg_agent

RASTER = {".png", ".jpg", ".jpeg", ".webp"}
IMAGE_AGENT_DIR = Path(__file__).resolve().parents[2] / "agent" / "Image agent"
_prediction_lock = Lock()


@lru_cache(maxsize=1)
def _detector():
    if str(IMAGE_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(IMAGE_AGENT_DIR))
    from image_agent.detector import DamageDetector
    return DamageDetector()


@dataclass
class ReaderResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    used: list[str] = field(default_factory=list)


def extract(attachments: list[ResolvedAttachment]) -> ReaderResult:
    """Read every image attachment, one backend per file type."""
    result = ReaderResult()
    photo_index = 0

    for attachment in attachments:
        if attachment.type != "image" or not attachment.exists:
            continue
        suffix = attachment.path.suffix.lower()

        if suffix == ".svg":
            part = svg_agent.extract([attachment])
            result.evidences.extend(part.evidences)
            result.issues.extend(part.issues)
            if part.evidences:
                result.used.append(f"{attachment.path.name}:svg-text")
            continue

        if suffix not in RASTER:
            result.issues.append(
                f"image_not_supported: {attachment.path.name} has no reader"
            )
            continue

        try:
            detections = detect(attachment.path)
        except Exception as exc:  # noqa: BLE001 - missing weights must not crash a claim
            result.issues.append(
                f"vision_unavailable: {attachment.path.name} ({exc})"
            )
            continue

        from ..adapters import from_image_detections

        part = from_image_detections(
            detections,
            source_name=attachment.path.name,
            index=photo_index,
        )
        photo_index += 1
        result.evidences.extend(part.evidences)
        result.issues.extend(part.issues)
        result.used.append(f"{attachment.path.name}:yolo")

    return result


def detect(path: Path) -> list[dict]:
    """Run the collaborator's YOLO checkpoint on one photo."""
    # Use exactly the same upright pixel coordinate space as the report preview.
    from PIL import Image, ImageOps
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix="vericlaim-vision-") as directory:
        normalized = Path(directory) / "upright.png"
        with Image.open(path) as source:
            ImageOps.exif_transpose(source).convert("RGB").save(normalized)
        with _prediction_lock:
            return _detector().predict_all(normalized)
