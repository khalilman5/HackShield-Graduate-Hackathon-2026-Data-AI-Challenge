"""Simulate the image agent: run this file to write image_output.json."""

import json
from pathlib import Path


def simulate():
    return {
        "damage_type": "broken glass",
        "damaged_part": "windshield",
        "confidence_of_image": 0.88,
        "box_xyxy_pixels": [120, 80, 620, 400],
    }


if __name__ == "__main__":
    output = Path(__file__).with_name("image_output.json")
    output.write_text(json.dumps(simulate(), indent=2) + "\n", encoding="utf-8")
    print(f"Created {output}")
