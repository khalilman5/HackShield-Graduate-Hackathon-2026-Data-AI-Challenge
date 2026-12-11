"""The single-page app shell, its assets, and its audit language."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.api import app

client = TestClient(app)


@pytest.mark.parametrize(
    ("estimate", "expected"),
    [
        ("Zone: portiere avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18", "covered"),
        ("Montant total TTC: 1850 EUR", "human_review"),
        (None, "human_review"),
    ],
)
def test_no_photo_claim_needs_a_dated_estimate_identifying_damage(estimate, expected, stub_local_nli):
    files = {"documents": ("repair-estimate.txt", estimate, "text/plain")} if estimate else {}
    response = client.post("/api/claims", data={
        "incident_date": "2026-11-17",
        "description": "A parking collision damaged my left front door.",
        "incident_type": "collision",
        "estimated_amount_eur": "1850",
    }, files=files)

    assert response.status_code == 201
    body = response.json()
    assert body["photos"] == []
    assert body["decision"]["decision"] == expected
    if expected == "covered":
        assert body["decision"]["eligible_amount_eur"] == 1550
        assert "ev-pdf-estimate-amount" in body["decision"]["citations"]
    else:
        assert body["decision"]["route"] == "human_review"
        assert "C-03" in body["decision"]["citations"]


def test_app_shell_is_served_at_the_root():
    page = client.get("/")
    assert page.status_code == 200
    assert "VeriClaim" in page.text
    assert "EvidenceStore" in page.text
    assert 'data-theme="light"' in page.text
    for view in ("intake", "cases", "results", "metrics"):
        assert f'id="view-{view}"' in page.text
    assert 'role="tab" data-view="metrics"' in page.text
    assert "Organizer evaluation criteria" not in page.text
    assert 'data-agent="audio"' not in page.text
    assert "#i-audio" not in page.text
    assert 'data-accept="audio/*"' not in page.text


def test_metrics_exposes_scoped_model_benchmarks():
    response = client.get("/api/metrics")
    assert response.status_code == 200
    report = response.json()
    assert report["cv"]["images"] > 0
    assert report["ocr"]["fields_correct"] <= report["ocr"]["fields_total"]
    assert 0 <= report["rag"]["recall_at_3"] <= report["rag"]["recall_at_12"] <= 1
    assert report["cr"]["matched"] <= report["cr"]["checked"]
    referrals = report["fa"]
    assert sum(referrals[category] for category in ("tp", "fp", "fn", "tn")) == len(report["cases"])
    assert {row["claim_id"] for row in report["cases"]} == {
        "CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004",
    }


def test_static_assets_are_served_from_the_same_app():
    css = client.get("/static/app.css")
    js = client.get("/static/app.js")
    assert css.status_code == 200
    assert js.status_code == 200
    assert ":root" in css.text
    assert '[data-theme="light"]' in css.text
    assert "/api/cases" in js.text


def test_case_library_carries_the_organiser_expectation():
    published = client.get("/api/cases").json()["published"]
    assert len(published) == 4
    first = published[0]
    assert first["expected"]["coverage_decision"] == "covered"
    assert first["expected"]["required_citations"] == ["C-01", "C-05"]
    assert {"C-01", "C-05"}.issubset(set(first["citations"]))


def test_dossier_keeps_the_verdict_auditable():
    body = client.get("/api/claims/CLM-SYN-001").json()
    text = body["decision"]["explanation"]
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["route"] == "automatic"
    assert body["decision"]["eligible_amount_eur"] == 1550
    assert "1550 EUR" in text
    assert {"C-01", "C-05"}.issubset(set(body["decision"]["citations"]))
    assert body["citation_report"]["valid"] is True


def test_fraud_review_warns_and_never_states_a_fraud_verdict():
    body = client.get("/api/claims/CLM-SYN-003").json()
    assert body["decision"]["decision"] == "undetermined"
    assert body["decision"]["route"] == "fraud_review"
    assert body["decision"]["fraud_risk"] == "high"
    assert any("pas une preuve de fraude" in item for item in body["decision"]["fraud_signals"])
    assert body["decision"]["decision"] != "fraud"


def test_the_app_has_no_write_or_send_route():
    paths = {route.path for route in app.routes}
    for path in paths:
        assert not path.startswith("/send")
        assert not path.startswith("/approve")
    assert "/api/claims" in paths
