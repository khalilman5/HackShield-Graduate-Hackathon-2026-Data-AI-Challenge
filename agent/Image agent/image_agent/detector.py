from pathlib import Path
from typing import NotRequired, TypedDict


DEFAULT_WEIGHTS = Path(__file__).resolve().parent / "weights" / "claimlens_best.pt"
DAMAGE_LABELS = {
    "be_den": "broken light",
    "mat_bo_phan": "missing part",
    "mop_lom": "dent",
    "rach": "tear",
    "thung": "puncture",
    "tray_son": "paint scratch",
    "vo_kinh": "broken glass",
}


class DamageDetection(TypedDict):
    damage_type_CV: str
    confidence_of_image: float
    box_xyxy_pixels: NotRequired[list[int]]
    image_size_pixels: NotRequired[list[int]]
    report_box: NotRequired[bool]


def select_detections(detections: list[DamageDetection]) -> list[DamageDetection]:
    """Keep reliable boxes, or a single-class prediction without coordinates."""
    ranked = sorted(detections, key=lambda item: item["confidence_of_image"], reverse=True)
    reliable = [{**item, "report_box": True} for item in ranked if item["confidence_of_image"] >= 0.60]
    if reliable:
        return reliable
    if len({item["damage_type_CV"] for item in ranked}) == 1:
        best = ranked[0]
        return [{"damage_type_CV": best["damage_type_CV"],
                 "confidence_of_image": best["confidence_of_image"], "report_box": False}]
    return []


class DamageDetector:
    """Load ClaimLens once and reuse it across images."""

    def __init__(self, weights: str | Path = DEFAULT_WEIGHTS, device: str = "cpu"):
        from ultralytics import YOLO

        self._model = YOLO(str(Path(weights).resolve(strict=True)), task="detect")
        self._device = device

    def predict_image(self, image: str | Path, *, confidence: float = 0.25) -> DamageDetection | None:
        """Return the highest-confidence detection, or None if no box passes the threshold."""
        detections = self.predict_all(image, confidence=confidence)
        return detections[0] if detections else None

    def predict_all(self, image: str | Path, *, confidence: float = 0.25) -> list[DamageDetection]:
        """Return retained predictions in descending confidence order."""
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        path = Path(image).resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"Expected an image file: {path}")

        result = self._model.predict(str(path), imgsz=640, conf=confidence,
                                     device=self._device, verbose=False)[0]
        detections = []
        for box in sorted(result.boxes.cpu(), key=lambda entry: entry.conf.item(), reverse=True):
            label = result.names[int(box.cls.item())]
            detections.append({
                "damage_type_CV": DAMAGE_LABELS.get(label, label),
                "confidence_of_image": box.conf.item(),
                "box_xyxy_pixels": box.xyxy[0].round().int().tolist(),
                "image_size_pixels": [int(result.orig_shape[1]), int(result.orig_shape[0])],
            })
        return select_detections(detections)
