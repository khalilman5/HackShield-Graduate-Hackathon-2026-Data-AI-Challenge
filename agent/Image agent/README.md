# ClaimLens Image Agent

Copy this folder into your repository and install it in your project's Python 3.11 or 3.12 environment. The trained `claimlens_best.pt` checkpoint is included.

From the repository root, run the following in PowerShell.

```powershell
python -m pip install ".\agent\Image agent"
python -m image_agent ".\car_photo.jpg"
```

The command uses the CPU by default. Add `--device 0` to use the first GPU with a CUDA-enabled PyTorch installation.

Use `--all --output detections.json` to save every retained prediction. Boxes require at least 60% confidence. If the model proposes only one class above its candidate threshold (25% by default), a below-60% prediction can be retained as a class label with `report_box: false` and no coordinates. Without `--all`, the command returns the best retained prediction or `null`.

```json
{
  "damage_type_CV": "broken glass",
  "confidence_of_image": 0.79,
  "box_xyxy_pixels": [504, 84, 1631, 2149],
  "report_box": true
}
```

The confidence applies to the damage detection. The box is `[left, top, right, bottom]` in image pixels.

To call the detector from repository code, create one instance and reuse it across images.

```python
from image_agent import DamageDetector

detector = DamageDetector()
detection = detector.predict_image("car_photo.jpg")
```
