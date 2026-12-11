from copy import deepcopy
import json

import pytest

from app.agents import arbiter
from app.groq_reasoning import CONTRACT_REASONER, _component
from app.orchestrator import run_claim
from app.agents.contract import default_policy_document
from app.contracts import load_clauses
from EvidenceStore.evidence_store import validate_evidence_store

from .conftest import SYNTHETIC_CLAIMS


@pytest.fixture
def reasoner():
    return _component(CONTRACT_REASONER)


def _store(claim_id="CLM-SYN-001"):
    result = run_claim(SYNTHETIC_CLAIMS, claim_id=claim_id)
    return result.store.model_dump(mode="json"), result


def _retrieval(store):
    ids = [row["evidence_id"] for row in store["evidences"] if row["source_type"] != "contract"]
    candidates = [{"clause_id": f"chunk-{clause}", "contract_clause_id": clause, "related_evidence_ids": ids}
                  for clause in ("C-01", "C-02", "C-03", "C-05")]
    return {"claim_id": store["claim_id"], "results": {"RC": {"clauses": candidates}}}


def _support(pairs):
    return [(0.95, 0.04, 0.01)] * len(pairs)


@pytest.mark.parametrize("statement", [
    "My car collided with another vehicle and damaged the left front door.",
    "Un autre véhicule a percuté la portière avant gauche de ma voiture.",
])
def test_bilingual_evidence_is_sent_to_one_batch_with_original_ids(reasoner, statement):
    store, _ = _store()
    description = next(row for row in store["evidences"] if row["evidence_id"] == "ev-form-incident-description")
    description["attributes"]["description"] = statement
    batches = []

    def infer(pairs):
        batches.append(pairs)
        return _support(pairs)

    result = reasoner["assess_contract"](store, _retrieval(store), infer)
    assert len(batches) == 1 and len(batches[0]) == 3
    assert (statement, "The incident involved a vehicle collision.") in batches[0]
    by_condition = {row["condition_id"]: row for row in result["assessments"]}
    assert by_condition["C-01-collision"]["conformity_score"] == pytest.approx(0.94)
    assert len(by_condition["C-03-damage-evidence"]["evidence_ids"]) == 3
    assert result["conformity_score"] == pytest.approx((3 * 0.94 + 5) / 8)
    assert reasoner["approval_blockers"](result) == []
    validate_evidence_store({**store, "contract_reasoning": result})


def test_neutral_ties_are_excluded_and_contradiction_scores_are_retained(reasoner):
    store, _ = _store()
    scores = [(0.4, 0.4, 0.2), (0.05, 0.05, 0.9), (0.85, 0.10, 0.05)]
    result = reasoner["assess_contract"](store, _retrieval(store), lambda pairs: scores)
    by_condition = {row["condition_id"]: row for row in result["assessments"]}
    assert by_condition["C-01-collision"]["status"] == "insufficient"
    assert by_condition["C-01-collision"]["conformity_score"] is None
    assert by_condition["C-01-damage-consistency"]["status"] == "assessed"
    assert by_condition["C-01-damage-consistency"]["conformity_score"] == 0
    assert result["conformity_score"] == pytest.approx((5 + 0.80) / 7)


def test_mechanical_exclusion_is_zero_and_irrelevant_conditions_do_not_count(reasoner):
    store, _ = _store("CLM-SYN-004")
    result = reasoner["assess_contract"](store, _retrieval(store), lambda pairs: pytest.fail("unneeded inference"))
    by_condition = {row["condition_id"]: row for row in result["assessments"]}
    assert by_condition["C-02-no-mechanical-exclusion"]["conformity_score"] == 0
    assert by_condition["C-01-collision"]["status"] == "irrelevant"
    assert by_condition["C-01-collision"]["conformity_score"] is None
    assert result["conformity_score"] == 0.5
    assert reasoner["exclusion_established"](result)


def test_missing_mandatory_evidence_keeps_empty_refs_and_null_average(reasoner):
    store = {"claim_id": "empty", "evidence": []}
    result = reasoner["assess_contract"](store, _retrieval({**store, "evidences": []}), _support)
    assert result["conformity_score"] is None
    assert all(item["status"] == "insufficient" and item["conformity_score"] is None and not item["evidence_ids"]
               for item in result["assessments"])
    assert "C-03-damage-evidence" in reasoner["approval_blockers"](result)


def test_repeated_retrieval_and_unrelated_evidence_do_not_change_mean(reasoner):
    store, _ = _store()
    baseline = reasoner["assess_contract"](store, _retrieval(store), _support)
    store["evidences"].append({"evidence_id": "ev-colour", "source_type": "form",
                               "claim": "The car is silver.", "confidence": 1, "attributes": {"colour": "silver"}})
    rag = _retrieval(store)
    rag["results"]["RC"]["clauses"] *= 2
    assert reasoner["assess_contract"](store, rag, _support) == baseline
    broken = deepcopy(baseline)
    broken["assessments"].append(broken["assessments"][0])
    with pytest.raises(ValueError, match="Duplicate contractual assessment"):
        validate_evidence_store({**store, "contract_reasoning": broken})


def test_high_mean_cannot_hide_expired_policy_in_approval(reasoner, stub_local_nli):
    store, pipeline = _store()
    policy = next(row for row in store["evidences"] if row["evidence_id"] == "ev-form-policy")
    policy["attributes"]["effective_to"] = "2026-10-31"
    result = reasoner["assess_contract"](store, _retrieval(store), _support)
    dates = next(row for row in result["assessments"] if row["condition_id"] == "C-01-policy-dates")
    assert dates["conformity_score"] == 0
    assert set(dates["evidence_ids"]) == {"ev-form-incident-date", "ev-form-policy"}
    assert result["conformity_score"] > 0.8
    assert reasoner["approval_blockers"](result) == ["C-01-policy-dates"]
    assert pipeline.decision.decision == arbiter.DECISION_COVERED
    store["contract_reasoning"] = result
    store["fraud"] = _component("Fraud aggrigator/fraud_agent.py")["assess_fraud"](store)
    store["consistency"] = _component("Auditeur de coherence/coherence_auditor.py")["audit_coherence"](store)
    outcome = _component("Arbitre aveugle/blind_arbiter.py")["arbitrate"](store)
    assert outcome["decision"] == "not_covered"
    assert outcome["compensation"]["final_amount"] == 0


def test_bad_model_output_fails_explicitly(reasoner):
    store, _ = _store()
    with pytest.raises(RuntimeError, match="wrong number"):
        reasoner["assess_contract"](store, _retrieval(store), lambda pairs: [])


def test_standalone_update_preserves_other_evidence_store_sections(tmp_path, reasoner):
    store, _ = _store()
    path = tmp_path / "store.json"
    path.write_text(json.dumps(store), encoding="utf-8")
    result = reasoner["run_contract_reasoner"](path, rag_output=_retrieval(store), inference=_support)
    assert json.loads(path.read_text(encoding="utf-8")) == result
    assert {key: value for key, value in result.items() if key != "contract_reasoning"} == store
