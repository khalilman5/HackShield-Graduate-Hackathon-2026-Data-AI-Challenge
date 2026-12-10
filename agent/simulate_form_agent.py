"""Simulate the form agent: run this file to write form_output.json."""

import json
from pathlib import Path


def simulate():
    return {
        "policy_id": "POL-2026-001",
        "incident_date": "2026-12-01",
        "incident_type": "glass_damage",
        "estimated_amount_eur": 350,
        "validation_status": "valid",
        "missing_fields": [],
    }


if __name__ == "__main__":
    output = Path(__file__).with_name("form_output.json")
    output.write_text(json.dumps(simulate(), indent=2) + "\n", encoding="utf-8")
    print(f"Created {output}")
