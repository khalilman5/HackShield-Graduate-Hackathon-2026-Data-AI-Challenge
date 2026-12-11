from copy import deepcopy
from itertools import combinations

import pytest

from app.agents import arbiter, fraud
from app.agents.contract import default_policy_document
from app.contracts import load_clauses
from app.groq_reasoning import _component
from app.orchestrator import run_claim
from EvidenceStore.evidence_store import validate_evidence_store

from .conftest import SYNTHETIC_CLAIMS


@pytest.fixture
def agent():
    return _component("Fraud aggrigator/fraud_agent.py")


def _store(*facts):
    return {"claim_id": "test", "evidence": [
        {"evidence_id": f"ev-{i}", "data": data if isinstance(data, dict) else {"claim": data}}
        for i, data in enumerate(facts, 1)
    ]}


def test_all_unique_pairs_both_directions_and_exact_example_mean(agent):
    facts = ("The door is dented.", "La portière est cabossée.", "The vehicle was parked.", "La portière est intacte.")
    store = _store(*facts)
    original = deepcopy(store)
    heads = [(0.02, 0.02), (None, None), (0.85, 0.95), (0.10, None), (0.60, 0.90), (None, None)]
    seen = []

    def infer(batch):
        seen.extend(batch)
        scores = []
        for value in [value for directions in heads for value in directions]:
            if value is None:
                scores.append((0.4, 0.4, 0.2))  # Neutral ties are insufficient.
            else:
                scores.append((1 - value - 0.01, 0.01, value))
        return scores

    result = agent["assess_fraud"](store, inference=infer)
    expected_directions = [direction for a, b in combinations(facts, 2) for direction in [(a, b), (b, a)]]
    assert seen == expected_directions
    assert len(result["comparisons"]) == 6
    assert result["risk_score"] == pytest.approx(0.33)
    assert [row["contradiction_score"] for row in result["comparisons"]] == pytest.approx(
        [0.02, None, 0.90, 0.10, 0.75, None]
    )
    assert [row["risk_score"] for row in result["comparisons"]] == pytest.approx(
        [0.0, None, 0.81, 0.0, 0.51, None]
    )
    assert [row["status"] for row in result["comparisons"]].count("insufficient") == 2
    assert set(result) == {"comparisons", "risk_score"}
    assert store == original


def test_python_compares_only_related_amounts_and_dates(agent):
    store = _store({"declared_amount_eur": 2000}, {"amount_eur": 1850},
                   {"incident_date": "2026-11-17"}, {"estimate_date": "2026-11-18"},
                   {"accident_date": "2026-11-19"}, {"estimated_amount_eur": 9800})
    result = agent["assess_fraud"](store, inference=lambda _: pytest.fail("Structured fields should use Python."))
    pairs = {tuple(item["evidence_ids"]): item["contradiction_score"] for item in result["comparisons"]}
    assert pairs["ev-1", "ev-2"] == 0
    assert pairs["ev-2", "ev-6"] == 1
    assert pairs["ev-1", "ev-6"] is None
    assert pairs["ev-3", "ev-4"] == 0
    assert pairs["ev-3", "ev-5"] == 1
    assert pairs["ev-4", "ev-5"] == 1
    assert pairs["ev-1", "ev-3"] is None

    rules = agent["ComparisonRules"](amount_floor_eur=10000, incident_date_tolerance_days=2,
                                     estimate_date_tolerance_days=1)
    relaxed = agent["assess_fraud"](store, rules=rules)
    assert relaxed["risk_score"] == 0


def test_missing_unrelated_and_inconclusive_evidence_leaves_null_risk(agent):
    store = _store({"finding": "no_detection", "claim": "No damage was detected."},
                   {"claim": "The door is dented."}, {"amount_eur": None}, {})
    result = agent["assess_fraud"](store, inference=lambda _: pytest.fail("Insufficient evidence should not reach NLI."))
    assert len(result["comparisons"]) == 6
    assert all(row["status"] == "insufficient" and row["contradiction_score"] is None for row in result["comparisons"])
    assert result["risk_score"] is None
    assert agent["assess_fraud"](_store()) == {"comparisons": [], "risk_score": None}


def test_duplicate_rows_are_counted_once_and_conflicting_ids_fail(agent):
    store = _store("The door is dented.", "La portière est cabossée.")
    store["evidence"].append(deepcopy(store["evidence"][0]))
    assert len(agent["assess_fraud"](store, inference=lambda _: [(0.9, 0.05, 0.05)] * 2)["comparisons"]) == 1
    store["evidence"][-1]["data"]["claim"] = "The door is intact."
    with pytest.raises(ValueError, match="share evidence ID"):
        agent["assess_fraud"](store)


def test_shared_nli_dispatch_and_failures(agent, monkeypatch):
    store = _store("The car collided.", "Un véhicule est entré en collision.")
    monkeypatch.setattr("app.groq_reasoning.predict_nli", lambda _: [(0.98, 0.01, 0.01)] * 2)
    assert agent["assess_fraud"](store)["risk_score"] == 0
    with pytest.raises(RuntimeError, match="wrong number"):
        agent["assess_fraud"](store, inference=lambda _: [])


def test_serious_pair_survives_low_mean_in_local_routing(agent, stub_local_nli):
    pipeline = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001")
    assessment = agent["assess_fraud"](_store({"declared_amount_eur": 9800}, {"amount_eur": 1850},
                                             "a", "b", "c", "d"),
                                       inference=lambda batch: [(0.99, 0.005, 0.005)] * len(batch))
    assert assessment["risk_score"] < 0.2
    assert fraud.from_comparisons(assessment).level == "high"
    assert len(fraud.serious_comparisons(assessment)) == 1
    assert pipeline.decision.decision == arbiter.DECISION_COVERED
    store = pipeline.store.model_dump(mode="json")
    store["evidences"] = [row for row in store["evidences"] if row["source_type"] != "contract"]
    from app.groq_reasoning import analyze

    for row in store["evidences"]:
        if row["evidence_id"] == "ev-form-declared-amount":
            row["attributes"]["declared_amount_eur"] = 9800
    from app.models import EvidenceStore
    result, _ = analyze(EvidenceStore.model_validate(store), load_clauses(default_policy_document()))
    assert result["fraud"]["risk_score"] < 0.2
    decision = result["final_decision"]
    assert decision["decision"] == "fraud_review"
    assert decision["compensation"] is None
    assert "C-04" in decision["clause_ids"]
    assert {"ev-form-declared-amount", "ev-pdf-estimate-amount"} <= set(decision["evidence_ids"])


def test_schema_rejects_duplicate_pairs_and_incorrect_mean(agent):
    store = {"claim_id": "test", "domain": "auto", "evidences": [
        {"evidence_id": f"ev-{i}", "source_type": "form", "claim": statement, "confidence": 1}
        for i, statement in enumerate(("The car collided.", "The car did not collide."), 1)
    ], "consistency": {"status": "consistent", "issues": []}}
    outcome = agent["assess_fraud"](store, inference=lambda _: [(0.01, 0.01, 0.98)] * 2)
    validate_evidence_store({**store, "fraud": outcome})
    with pytest.raises(ValueError, match="mean"):
        validate_evidence_store({**store, "fraud": {**outcome, "risk_score": 0.2}})
    duplicate = deepcopy(outcome["comparisons"][0])
    duplicate["evidence_ids"].reverse()
    with pytest.raises(ValueError, match="Duplicate"):
        validate_evidence_store({**store, "fraud": {**outcome, "comparisons": [*outcome["comparisons"], duplicate]}})


def test_auditor_selects_only_critical_pairs_without_replacing_the_mean():
    store = _store("The door was damaged.", "The door was dented.", "The door was intact.")
    low = {"evidence_ids": ["ev-1", "ev-2"], "status": "assessed", "contradiction_score": 0.001}
    high = {"evidence_ids": ["ev-1", "ev-3"], "status": "assessed", "contradiction_score": 0.95}
    unscored = {"evidence_ids": ["ev-2", "ev-3"], "status": "insufficient", "contradiction_score": None}
    store["fraud_analysis"] = {"comparisons": [low, high, unscored], "risk_score": 0.4755}
    store["contract_reasoning"] = {"assessments": [], "conformity_score": None}

    auditor = _component("Auditeur de coherence/coherence_auditor.py")
    audit = auditor["audit_coherence"](store)

    assert audit["analysis_valid"]
    assert len(audit["critical_contradictions"]) == 1
    assert audit["critical_contradictions"][0]["evidence_ids"] == high["evidence_ids"]
    assert audit["risk_score"] == 0.4755
    assert store["fraud_analysis"]["comparisons"] == [low, high, unscored]
