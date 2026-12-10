from pathlib import Path
from typing import TypedDict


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
    damage_type: str
    confidence_of_image: float
    box_xyxy_pixels: list[int]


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
        """Return all detections in descending confidence order."""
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
                "damage_type": DAMAGE_LABELS.get(label, label),
                "confidence_of_image": round(box.conf.item(), 3),
                "box_xyxy_pixels": box.xyxy[0].round().int().tolist(),
            })
        return detections
