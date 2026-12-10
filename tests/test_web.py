"""The review portal renders for every claim and stays read only."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.web import app

client = TestClient(app)


def test_health_lists_the_claims():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["claims"] >= 14


def test_queue_lists_every_claim():
    page = client.get("/")
    assert page.status_code == 200
    for claim_id in ("CLM-SYN-001", "CLM-HOL-001"):
        assert claim_id in page.text


def test_claim_page_shows_decision_route_and_citation():
    page = client.get("/claim/CLM-SYN-001")
    assert page.status_code == 200
    text = page.text
    assert "covered" in text
    assert "Automatic" in text
    assert "C-01" in text
    assert "C-05" in text
    assert "1 550 EUR" in text
    assert "not a proof of fraud" not in text  # French disclaimer, see next assert
    assert "pas une preuve de fraude" in text


def test_claim_page_shows_evidence_rows_with_ids():
    page = client.get("/claim/CLM-SYN-001")
    assert 'id="ev-pdf-estimate-amount"' in page.text
    assert 'id="ev-form-incident-date"' in page.text


def test_fraud_case_page_warns_and_does_not_accuse():
    page = client.get("/claim/CLM-SYN-003")
    text = page.text
    assert "Fraud review" in text
    assert "pas une preuve de fraude" in text
    # The portal must never state a fraud verdict as a decision.
    assert ">fraude<" not in text.replace("de fraude", "")


def test_decision_api_matches_the_cli():
    from app.orchestrator import run_claim
    from app.web import SYNTHETIC

    payload = client.get("/api/decision/CLM-SYN-003").json()
    direct = run_claim(SYNTHETIC, claim_id="CLM-SYN-003").decision
    assert payload["decision"]["decision"] == direct.decision
    assert payload["decision"]["route"] == direct.route


def test_unknown_claim_is_a_404():
    assert client.get("/claim/CLM-NOPE-999").status_code == 404


def test_portal_has_no_write_route():
    paths = {route.path for route in app.routes}
    for path in paths:
        assert not path.startswith("/send")
        assert not path.startswith("/approve")
