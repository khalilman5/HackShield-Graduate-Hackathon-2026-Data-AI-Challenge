"""The bridge from real readers to the typed evidence contract.

Tests the PDF-fact and image-detection adapters against the current
``app.adapters`` API: evidence ids, source quotes, confidence, and how missing
facts are reported as issues rather than invented values.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.adapters import (
    collect,
    from_image_detections,
    from_pdf_facts,
    parse_amount,
    parse_date,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _pdf_facts() -> dict:
    return json.loads((FIXTURES / "pdf_facts_sample.json").read_text(encoding="utf-8"))


def _detection() -> dict:
    return json.loads(
        (FIXTURES / "image_detection_sample.json").read_text(encoding="utf-8")
    )


def _evidence_by_id(evidences) -> dict:
    return {item.evidence_id: item for item in evidences}


def test_pdf_accident_date_is_iso_and_quoted():
    result = from_pdf_facts(_pdf_facts(), source_name="accident.pdf")
    by_id = _evidence_by_id(result.evidences)

    assert "ev-pdf-accident-date" in by_id
    assert by_id["ev-pdf-accident-date"].attributes["incident_date"] == "2026-12-07"
    assert "7 December 2026" in by_id["ev-pdf-accident-date"].attributes["source_quote"]
    assert 0.0 < by_id["ev-pdf-accident-date"].confidence <= 1.0


def test_pdf_collision_description_is_carried():
    result = from_pdf_facts(_pdf_facts(), source_name="accident.pdf")
    by_id = _evidence_by_id(result.evidences)

    assert "ev-pdf-description" in by_id
    assert "struck the rear" in by_id["ev-pdf-description"].claim.lower()


def test_pdf_location_is_carried():
    result = from_pdf_facts(_pdf_facts(), source_name="accident.pdf")
    by_id = _evidence_by_id(result.evidences)

    assert "ev-pdf-location" in by_id
    assert "Oujda" in by_id["ev-pdf-location"].claim


def test_pdf_estimate_is_used_when_the_document_carries_one():
    facts = {
        "estimate_amount": {"value": "1 850,00 EUR", "source_quote": "Montant total TTC: 1 850,00 EUR"},
        "estimate_date": {"value": "9 December 2026", "source_quote": "Devis etabli le 9 December 2026."},
    }
    result = from_pdf_facts(facts, source_name="estimate.pdf")
    by_id = _evidence_by_id(result.evidences)

    assert by_id["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850.0
    assert by_id["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-12-09"


def test_missing_amount_without_expectation_is_not_an_issue():
    result = from_pdf_facts({"accident_date": {"value": "7 December 2026", "source_quote": "x"}})

    assert not any(item.evidence_id == "ev-pdf-estimate-amount" for item in result.evidences)
    assert not any("amount" in issue for issue in result.issues)


def test_missing_amount_with_expectation_is_an_issue():
    result = from_pdf_facts(
        {"accident_date": {"value": "7 December 2026", "source_quote": "x"}},
        expect_estimate=True,
    )

    assert any("aucun montant de devis trouvé" in issue for issue in result.issues)


def test_missing_accident_date_with_expectation_is_an_issue():
    result = from_pdf_facts({}, expect_accident=True)

    assert any("aucune date de sinistre trouvée" in issue for issue in result.issues)


def test_detection_becomes_a_damage_row_with_its_confidence():
    result = from_image_detections(_detection(), source_name="photo.jpg")
    evidence = result.evidences[0]

    assert evidence.source_type.value == "image"
    assert evidence.attributes["finding"] == "unconfirmed_prediction"
    assert evidence.attributes["damage_type_CV"] == "broken glass"
    assert "box_xyxy_pixels" not in evidence.attributes
    assert evidence.confidence == 0.541


def test_low_confidence_detection_is_reported_as_clear():
    result = from_image_detections(
        {"damage_type": "dent", "confidence_of_image": 0.10, "box_xyxy_pixels": [0, 0, 1, 1]},
        source_name="dark.jpg",
    )

    assert result.evidences[0].attributes["finding"] == "clear"
    assert result.evidences[0].attributes["severity"] == "none"


def test_amount_parser_handles_french_and_english_formats():
    assert parse_amount("1 850,50 EUR") == 1850.50
    assert parse_amount("EUR 300") == 300.0
    assert parse_amount("no figure here") is None


def test_date_parser_handles_both_languages():
    assert parse_date("Le 8 decembre 2026 a 14h30") == "2026-12-08"
    assert parse_date("7 December 2026") == "2026-12-07"
    assert parse_date("2026-11-17") == "2026-11-17"
    assert parse_date("no date") is None
