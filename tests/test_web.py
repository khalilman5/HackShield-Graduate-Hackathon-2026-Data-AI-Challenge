"""The single-page app shell, its assets, and its audit language."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import app

client = TestClient(app)


def test_app_shell_is_served_at_the_root():
    page = client.get("/")
    assert page.status_code == 200
    assert "VeriClaim" in page.text
    assert "EvidenceStore" in page.text
    assert 'data-theme="light"' in page.text
    for view in ("intake", "cases", "results"):
        assert f'id="view-{view}"' in page.text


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
