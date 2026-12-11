"""The intake API and the visual app share one tested contract."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import app

client = TestClient(app)


def test_app_is_served_at_the_root():
    response = client.get("/")
    assert response.status_code == 200
    assert "VeriClaim" in response.text
    assert "EvidenceStore" in response.text
    assert 'data-theme="light"' in response.text


def test_health_reports_live_capabilities():
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["claims"] >= 14
    for name in ("vision", "ocr", "pdf_llm", "audio", "rag"):
        assert name in body["capabilities"]
        assert isinstance(body["capabilities"][name]["available"], bool)


def test_cases_expose_the_four_published_examples():
    body = client.get("/api/cases").json()
    ids = [item["claim_id"] for item in body["published"]]
    assert ids == ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
    assert len(body["holdout"]) == 10
    assert body["published"][0]["expected"]["coverage_decision"] == "covered"


def test_dossier_has_store_decision_readers_and_citations():
    body = client.get("/api/claims/CLM-SYN-001").json()
    assert body["claim"]["claim_id"] == "CLM-SYN-001"
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550
    assert body["evidence_store"]["evidences"]
    assert body["readers"]["form"] == "rules"
    assert "C-01" in body["decision"]["citations"]


def test_upload_runs_end_to_end_with_an_svg_and_a_text_estimate():
    with (
        open("data/sample-claim/damage-left-side.svg", "rb") as image,
        open("data/sample-claim/repair-estimate.txt", "rb") as document,
    ):
        response = client.post(
            "/api/claims",
            data={
                "claim_id": "CLM-UPLOAD-001",
                "incident_date": "2026-11-17",
                "description": "Lateral impact while parking.",
                "incident_type": "collision",
                "estimated_amount_eur": "1850",
                "policy_id": "POL-UPLOAD-001",
                "coverage": "collision_damage",
                "deductible_eur": "300",
                "effective_from": "2026-01-01",
                "effective_to": "2026-12-31",
            },
            files={
                "images": ("damage-left-side.svg", image, "image/svg+xml"),
                "documents": ("repair-estimate.txt", document, "text/plain"),
            },
        )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550
    assert body["readers"]["image"] == "svg-text"
    assert body["set"] == "upload"


def test_upload_rejects_an_unsupported_file():
    response = client.post(
        "/api/claims",
        data={
            "incident_date": "2026-11-17",
            "description": "Test",
            "estimated_amount_eur": "100",
        },
        files={"documents": ("notes.exe", b"not a document", "application/octet-stream")},
    )
    assert response.status_code == 422
    assert "n'est pas un type de fichier accepté" in response.json()["detail"]


def test_transcribe_rejects_a_non_audio_file():
    response = client.post(
        "/api/transcribe",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 422
    assert "Format audio non pris en charge" in response.json()["detail"]


def test_transcribe_returns_the_speech_reader_text(monkeypatch):
    from app import api

    monkeypatch.setattr(
        api.capabilities,
        "probe",
        lambda: {"audio": api.capabilities.Capability("audio", True, "test")},
    )
    monkeypatch.setattr(
        api,
        "transcribe_clip",
        lambda path: "Le client déclare un choc latéral sur un parking.",
    )
    response = client.post(
        "/api/transcribe",
        files={"file": ("clip.webm", b"RIFF....WEBM", "audio/webm")},
    )
    assert response.status_code == 200
    assert response.json()["text"].startswith("Le client déclare")
    assert response.json()["model"]


def test_transcribe_reports_an_unavailable_reader(monkeypatch):
    from app import api

    monkeypatch.setattr(
        api.capabilities,
        "probe",
        lambda: {"audio": api.capabilities.Capability("audio", False, "no key")},
    )
    response = client.post(
        "/api/transcribe",
        files={"file": ("clip.webm", b"RIFF....WEBM", "audio/webm")},
    )
    assert response.status_code == 503
    assert "pas activée" in response.json()["detail"]


def test_export_returns_one_downloadable_bundle():
    response = client.get("/api/export/CLM-SYN-001")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert '"claim_id": "CLM-SYN-001"' in response.text


def test_unknown_claim_is_a_404():
    assert client.get("/api/claims/CLM-NOPE-999").status_code == 404
