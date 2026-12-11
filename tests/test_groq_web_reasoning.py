from fastapi.testclient import TestClient
from app import api, groq_reasoning
from app.agents import arbiter
from EvidenceStore.evidence_store import validate_evidence_store


def test_upload_uses_groq_analysis_and_local_arbitration(monkeypatch):
    stages = []
    clause = {
        "clause_id": "retrieved-c02", "contract_clause_id": "C-02",
        "quote": "Mechanical failure is excluded.", "document": "auto-policy-synthetic.md", "page": 1,
    }

    class Retriever:
        def retrieve(self, evidence_store, *, purpose, top_k):
            assert purpose == "both"
            stages.append("rag")
            return {"claim_id": evidence_store["claim_id"]}

    def reason(store, retrieval):
        assert "contract_reasoning" not in store
        stages.append("cr")
        seen_retrieval.append(retrieval)
        return {"coverage_status": "covered", "summary": "Contract assessment", "applicable_clauses": [clause]}

    def fraud(store, retrieval):
        assert retrieval is seen_retrieval[0]
        stages.append("fa")
        return {"status": "no_indicators_found", "summary": "Fraud assessment", "risk_fraud": 0,
                "indicators": [], "applicable_clauses": [], "checks_needed": []}

    def audit(store):
        assert store["contract_reasoning"]["summary"] == "Contract assessment"
        assert store["fraud"]["summary"] == "Fraud assessment"
        stages.append("audit")
        return {"status": "inconsistent", "summary": "Coverage reasoning needs correction", "issues": [
            {"type": "unsupported_fact", "source": "contract_reasoning", "explanation": "Unsupported assertion",
             "evidence_ids": ["ev-form-incident-description"], "clause_ids": ["retrieved-c02"],
             "recommended_action": "Recheck the evidence."}]}

    decide_locally = arbiter.decide

    def decide(*args):
        stages.append("local_arbiter")
        return decide_locally(*args)

    seen_retrieval = []
    agents = {"contract_reasoner.py": {"assess_contract": reason}, "fraud_agent.py": {"assess_fraud": fraud},
              "coherence_auditor.py": {"audit_coherence": audit}}
    monkeypatch.setattr(arbiter, "decide", decide)
    monkeypatch.setattr(api, "network_enabled", lambda: True)
    monkeypatch.setattr(groq_reasoning, "_retriever", Retriever)
    monkeypatch.setattr(groq_reasoning, "_component", lambda path: agents[path.split("/")[-1]])
    response = _upload()
    assert response.status_code == 201, response.text
    body = response.json()
    assert stages == ["rag", "cr", "fa", "audit", "local_arbiter"]
    assert body["analysis"]["reasoning_engine"] == "groq"
    assert body["analysis"]["decision_engine"] == "deterministic_rules"
    assert body["decision"]["route"] == "human_review"
    assert body["decision"]["eligible_amount_eur"] is None
    assert any(row["evidence_id"] == "ev-contract-c-02" for row in body["evidence_store"]["evidences"])
    assert body["evidence_store"]["consistency"]["status"] == "inconsistent"
    assert body["decision"]["citations"] == ["ev-form-incident-description", "C-02"]
    assert "coherence auditor flagged" in body["report_display"]["decision"]["explanation"]
    validate_evidence_store(body["evidence_store"])


def test_failed_reasoning_yields_review_and_visible_error(monkeypatch):
    monkeypatch.setattr(api, "network_enabled", lambda: True)
    def unavailable():
        raise ValueError("RAG model missing")
    monkeypatch.setattr(groq_reasoning, "_retriever", unavailable)
    response = _upload()
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["decision"]["route"] == "human_review"
    assert "RAG model missing" in body["analysis"]["reasoning_error"]
    assert body["decision"]["eligible_amount_eur"] is None


def _upload():
    return TestClient(api.app).post("/api/claims", data={"incident_date": "2026-11-17",
        "description": "My car struck a post while parking.", "incident_type": "collision", "estimated_amount_eur": "1850"})
