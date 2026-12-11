"""Shared test fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.orchestrator import run_claim


REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CLAIM = REPO_ROOT / "data" / "sample-claim" / "claim.json"
SYNTHETIC_CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


@pytest.fixture(autouse=True)
def offline_readers(monkeypatch):
    """Local regressions never send fixtures to a provider or depend on local keys."""
    from app import capabilities
    from app.agents.text import groq_agent
    monkeypatch.setattr(capabilities, "_groq_key", lambda: "")
    monkeypatch.setattr(groq_agent(), "configured", lambda: False)


@pytest.fixture
def stub_local_nli(monkeypatch):
    """Exercise the real web reasoning flow without requiring downloaded weights."""
    from app import groq_reasoning

    class Retriever:
        def retrieve(self, store, *, purpose, top_k):
            assert purpose == "RC"
            related_ids = [row["evidence_id"] for row in store["evidences"]]
            return {"claim_id": store["claim_id"], "results": {"RC": {"clauses": [
                {"clause_id": f"chunk-{clause}", "contract_clause_id": clause, "related_evidence_ids": related_ids}
                for clause in ("C-01", "C-02", "C-03", "C-05")
            ]}}}

    monkeypatch.setattr(groq_reasoning, "_retriever", Retriever)
    cr = groq_reasoning._component(groq_reasoning.CONTRACT_REASONER)
    monkeypatch.setitem(cr["assess_contract"].__globals__, "predict", lambda pairs: [(0.95, 0.04, 0.01)] * len(pairs))
    monkeypatch.setattr(groq_reasoning, "predict_nli", lambda pairs: [(0.98, 0.01, 0.01)] * len(pairs))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def sample_result():
    from app.llm import offline
    with offline():
        return run_claim(SAMPLE_CLAIM)
