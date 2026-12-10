# ClaimLens Image Agent

Copy this folder into your repository and install it in your project's Python 3.11 or 3.12 environment. The trained `claimlens_best.pt` checkpoint is included.

From the repository root, run the following in PowerShell.

```powershell
python -m pip install ".\agent\Image agent"
python -m image_agent ".\car_photo.jpg"
```

The command uses the CPU by default. Add `--device 0` to use the first GPU with a CUDA-enabled PyTorch installation.

The default output is one JSON object for the highest-confidence detection. If nothing meets the confidence threshold, it returns `null`. Add `--all` to return an array with every detection, including `[]` when there are none. The default threshold is `0.25`.

```json
{
  "damage_type": "broken glass",
  "confidence_of_image": 0.541,
  "box_xyxy_pixels": [504, 84, 1631, 2149]
}
```

The confidence applies to the damage detection. The box is `[left, top, right, bottom]` in image pixels.

To call the detector from repository code, create one instance and reuse it across images.

```python
from image_agent import DamageDetector

detector = DamageDetector()
detection = detector.predict_image("car_photo.jpg")
```
