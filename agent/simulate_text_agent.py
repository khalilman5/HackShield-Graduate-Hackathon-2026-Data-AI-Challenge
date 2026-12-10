"""Simulate the text agent: run this file to write text_output.json."""

import json
from pathlib import Path


def simulate():
    return {
        "incident_date": "2026-12-01",
        "description": "A stone hit my windshield while I was driving.",
        "vehicle": {"make": "Renault", "model": "Clio"},
        "damaged_parts": ["windshield"],
        "injuries_reported": False,
        "witnesses": [],
        "estimated_cost": None,
    }


if __name__ == "__main__":
    output = Path(__file__).with_name("text_output.json")
    output.write_text(json.dumps(simulate(), indent=2) + "\n", encoding="utf-8")
    print(f"Created {output}")
