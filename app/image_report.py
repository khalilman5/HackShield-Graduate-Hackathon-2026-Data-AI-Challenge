"""Request-scoped photo previews with validated detector boxes; no media storage."""
import base64
from io import BytesIO
import math
from pathlib import Path


def photo_report(attachments, workdir, evidences):
    from PIL import Image, ImageOps
    photos = []
    for attachment in attachments:
        if attachment["type"] != "image":
            continue
        name = attachment["path"]
        report = {"name": attachment["original_name"], "source_ref": name, "detections": []}
        if Path(name).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            report["message"] = "This diagram has no photographic damage coordinates."
            photos.append(report)
            continue
        try:
            with Image.open(Path(workdir) / name) as raw:
                # Match the upright photo used by common detector decoders.
                image = ImageOps.exif_transpose(raw).convert("RGB")
                width, height = image.size
                report.update(width=width, height=height, coordinate_format="[x1, y1, x2, y2], pixels from top-left of upright photo")
                image.thumbnail((1600, 1600))
                buffer = BytesIO()
                image.save(buffer, format="JPEG", quality=85)
                report["preview_url"] = "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
            for evidence in evidences:
                if evidence.source_type.value != "image" or (evidence.source_ref or "").split("#", 1)[0] != name:
                    continue
                attributes = evidence.attributes
                if attributes.get("report_box") is False or evidence.confidence < 0.60:
                    continue
                box = attributes.get("box_xyxy_pixels")
                size = attributes.get("image_size_pixels")
                if size is not None and list(size) != [width, height]:
                    report["message"] = "Detector and preview orientation differ; coordinates cannot be overlaid reliably."
                    continue
                if not isinstance(box, (list, tuple)) or len(box) != 4:
                    continue
                if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in box):
                    continue
                x1, y1, x2, y2 = box
                if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                    continue
                report["detections"].append({"evidence_id": evidence.evidence_id,
                    "damage_type_CV": attributes.get("damage_type_CV") or attributes.get("damage_type", "damage"),
                    "confidence": evidence.confidence, "box_xyxy_pixels": list(box)})
            if not report["detections"]:
                report.setdefault("message", "No reliable damage coordinates are available for this photo.")
        except (OSError, ValueError, Image.DecompressionBombError):
            report["message"] = "Photo preview could not be decoded."
        photos.append(report)
    return photos
