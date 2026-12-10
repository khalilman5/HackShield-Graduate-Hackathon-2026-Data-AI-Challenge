"""Simulate the PDF agent: run this file to write pdf_output.json."""

import json
from pathlib import Path


def simulate():
    return {
        "accident_date": {
            "value": "2026-12-01",
            "source_quote": "Date of accident: 2026-12-01",
        },
        "accident_time": None,
        "location": None,
        "collision_description": {
            "value": "A stone hit the windshield.",
            "source_quote": "A stone hit the windshield.",
        },
        "striking_parties": [{"value": "A stone", "source_quote": "A stone hit the windshield."}],
        "struck_parties": [{"value": "the windshield", "source_quote": "A stone hit the windshield."}],
        "people_involved": [],
        "vehicles_involved": [{"value": "Renault Clio", "source_quote": "Vehicle: Renault Clio"}],
        "damaged_parts": [{"value": "windshield", "source_quote": "Damaged part: windshield"}],
        "injuries": [{"value": "No injuries", "source_quote": "No injuries reported."}],
        "witnesses": [],
        "other_details": [],
        "unverified_fields": [],
    }


if __name__ == "__main__":
    output = Path(__file__).with_name("pdf_output.json")
    output.write_text(json.dumps(simulate(), indent=2) + "\n", encoding="utf-8")
    print(f"Created {output}")
