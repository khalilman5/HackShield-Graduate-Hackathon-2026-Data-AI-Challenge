"""Simulate the audio agent: run this file to write audio_output.json."""

import json
from pathlib import Path


def simulate():
    return {
        "transcript": "On December first, a stone hit my windshield while I was driving. Nobody was injured.",
        "language": "en",
        "transcription_confidence": 0.93,
        "extracted_details": {
            "incident_date": "2026-12-01",
            "damaged_parts": ["windshield"],
            "injuries_reported": False,
        },
    }


if __name__ == "__main__":
    output = Path(__file__).with_name("audio_output.json")
    output.write_text(json.dumps(simulate(), indent=2) + "\n", encoding="utf-8")
    print(f"Created {output}")
