"""Extraction checks on the demo claim."""

from __future__ import annotations


def _by_id(result):
    return {item.evidence_id: item for item in result.store.evidences}


def test_form_fields_are_extracted(sample_result):
    by_id = _by_id(sample_result)
    assert by_id["ev-form-incident-date"].attributes["incident_date"] == "2026-11-17"
    assert by_id["ev-form-declared-amount"].attributes["declared_amount_eur"] == 1850
    assert "stationnement" in by_id["ev-form-incident-description"].attributes[
        "description"
    ]


def test_document_fields_are_extracted(sample_result):
    by_id = _by_id(sample_result)
    assert by_id["ev-pdf-estimate-amount"].attributes["amount_eur"] == 1850
    assert by_id["ev-pdf-estimate-date"].attributes["estimate_date"] == "2026-11-18"
    assert "portiere avant gauche" in by_id["ev-pdf-estimate-zone"].attributes["zone"]


def test_image_findings_are_classified(sample_result):
    by_id = _by_id(sample_result)
    assert by_id["ev-image-left-side-damage"].attributes["finding"] == "damage"
    assert by_id["ev-image-left-side-damage"].attributes["zone"] == (
        "portiere avant gauche"
    )
    assert by_id["ev-image-front-bumper-clear"].attributes["finding"] == "clear"
    assert by_id["ev-image-rear-view-clear"].attributes["finding"] == "clear"


def test_demo_claim_is_consistent(sample_result):
    assert sample_result.store.consistency.status == "consistent"
    assert sample_result.store.consistency.issues == []


def test_no_extraction_issues_on_demo_claim(sample_result):
    assert sample_result.issues == []
