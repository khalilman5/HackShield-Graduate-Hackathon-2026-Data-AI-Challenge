from fastapi.testclient import TestClient

from app import api, groq_reasoning
from app.llm import offline
from EvidenceStore.evidence_store import validate_evidence_store


def test_upload_runs_four_local_reasoning_stages_without_a_key(monkeypatch, stub_local_nli):
    stages = []
    for path, entry, name in (
        (groq_reasoning.CONTRACT_REASONER, "assess_contract", "cr"),
        (groq_reasoning.FRAUD_AGGREGATOR, "assess_fraud", "fa"),
        (groq_reasoning.COHERENCE_AUDITOR, "audit_coherence", "audit"),
        (groq_reasoning.BLIND_ARBITER, "arbitrate", "arbiter"),
    ):
        component = groq_reasoning._component(path)

        def tracked(*args, function=component[entry], stage=name, **kwargs):
            stages.append(stage)
            return function(*args, **kwargs)

        monkeypatch.setitem(component, entry, tracked)

    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("The local pipeline must not call Groq.")

    monkeypatch.setattr("app.llm.request_json", forbidden)
    with offline():
        response = _upload(estimate=True)
    assert response.status_code == 201, response.text
    body = response.json()
    assert stages == ["cr", "fa", "audit", "arbiter"]
    assert body["analysis"]["reasoning_engine"] == "local_nli"
    assert body["analysis"]["coherence_auditor"] == "deterministic_rules"
    assert body["analysis"]["provider_calls"] == []
    assert body["decision"]["decision"] == "covered"
    assert body["decision"]["eligible_amount_eur"] == 1550
    assert body["evidence_store"]["final_decision"]["analysis_valid"]
    validate_evidence_store(body["evidence_store"])


def test_local_model_failure_yields_review_and_visible_error(monkeypatch, stub_local_nli):
    def unavailable():
        raise ValueError("RAG model missing")

    monkeypatch.setattr(groq_reasoning, "_retriever", unavailable)
    with offline():
        response = _upload()
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["decision"]["route"] == "human_review"
    assert "RAG model missing" in body["analysis"]["reasoning_error"]
    final = body["evidence_store"]["final_decision"]
    assert not final["analysis_valid"]
    assert final["compensation"] is None
    assert "CR_FAILED" in {item["code"] for item in body["evidence_store"]["consistency"]["validation_errors"]}
    validate_evidence_store(body["evidence_store"])


def _upload(estimate=False):
    files = {
        "documents": ("repair-estimate.txt",
                     "Zone: portiere avant gauche\nMontant total TTC: 1850 EUR\nDate du devis: 2026-11-18",
                     "text/plain"),
    } if estimate else {}
    return TestClient(api.app).post("/api/claims", data={"incident_date": "2026-11-17",
        "description": "A vehicle collided with my left front door.", "incident_type": "collision",
        "estimated_amount_eur": "1850"}, files=files)
