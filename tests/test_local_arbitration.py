from copy import deepcopy
from statistics import mean

import pytest

from app import groq_reasoning as reasoning
from app.agents.contract import default_policy_document
from app.contracts import load_clauses
from app.orchestrator import run_claim
from app.reasoning_policy import Thresholds, load_thresholds
from EvidenceStore.evidence_store import validate_evidence_store

from .conftest import SYNTHETIC_CLAIMS


@pytest.fixture
def pipeline(stub_local_nli):
    registry = load_clauses(default_policy_document())
    cr = reasoning._component(reasoning.CONTRACT_REASONER)
    fa = reasoning._component(reasoning.FRAUD_AGGREGATOR)
    audit = reasoning._component(reasoning.COHERENCE_AUDITOR)["audit_coherence"]
    arbitrate = reasoning._component(reasoning.BLIND_ARBITER)["arbitrate"]

    def initial(claim_id="CLM-SYN-001"):
        store = run_claim(SYNTHETIC_CLAIMS, claim_id=claim_id).store.model_dump(mode="json")
        store["evidences"] = [row for row in store["evidences"] if row["source_type"] != "contract"]
        return store

    def analyze(store):
        retrieval = reasoning._retriever().retrieve(store, purpose="RC", top_k=12)
        store["contract_reasoning"] = cr["assess_contract"](store, retrieval)
        store["fraud"] = fa["assess_fraud"](store)
        return store

    def decide(store, **options):
        store["consistency"] = audit(store, clauses=registry, **options)
        store["final_decision"] = arbitrate(store, clauses=registry, thresholds=options.get("thresholds"))
        return store["consistency"], store["final_decision"]

    return initial, analyze, decide


@pytest.mark.parametrize(("deductible", "limit", "expected"), [
    (300.0, None, 1550.0), (2000.0, None, 0.0), (300.15, 1500.10, 1500.10),
    (300.15, None, 1549.85),
])
def test_covered_compensation_uses_decimal_verified_amount_and_policy_limit(pipeline, deductible, limit, expected):
    initial, analyze, decide = pipeline
    store = initial()
    policy = next(row for row in store["evidences"] if row["evidence_id"] == "ev-form-policy")
    policy["attributes"].update(deductible_eur=deductible, limit_eur=limit)
    analyze(store)
    audit, result = decide(store)

    assert audit["analysis_valid"]
    assert result["decision"] == "covered"
    assert result["compensation"] == {"repair_amount": 1850, "deductible": deductible,
                                      "final_amount": expected, "currency": "EUR"}
    assert "ev-pdf-estimate-amount" in result["evidence_ids"]
    assert {"C-01", "C-03", "C-05"} <= set(result["clause_ids"])
    assert decide(store) == (audit, result)


@pytest.mark.parametrize(("field", "bad", "reference_type"), [
    ("evidence_ids", ["ev-unknown"], "evidence"),
    ("clause_id", "C-99", "clause"),
    ("condition_id", "C-01-unknown", "condition"),
])
def test_invalid_references_block_automatic_decisions(pipeline, field, bad, reference_type):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    store["contract_reasoning"]["assessments"][0][field] = bad
    audit, result = decide(store)
    assert not audit["analysis_valid"]
    assert reference_type in {entry["reference_type"] for entry in audit["invalid_references"]}
    assert result["decision"] == "human_review"
    assert result["compensation"] is None
    assert result["reason_codes"] == ["INVALID_ANALYSIS"]


@pytest.mark.parametrize(("section", "score", "code"), [
    ("contract_reasoning", "conformity_score", "INCORRECT_CONFORMITY_AVERAGE"),
    ("fraud", "risk_score", "INCORRECT_RISK_AVERAGE"),
])
def test_incorrect_average_blocks_decisions_and_is_not_replaced(pipeline, section, score, code):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    store[section][score] = 0.50
    audit, result = decide(store)
    assert not audit["analysis_valid"]
    assert audit[score] is None
    assert code in {item["code"] for item in audit["validation_errors"]}
    assert result["decision"] == "human_review"


def test_audit_keeps_original_evidence_and_detects_duplicates(pipeline):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    snapshot = deepcopy(store["evidences"])
    store["evidences"][0]["claim"] = "A later edit."
    comparisons = store["fraud"]["comparisons"]
    comparisons.append(deepcopy(comparisons[0]))
    comparisons[-1]["evidence_ids"].reverse()
    assessments = store["contract_reasoning"]["assessments"]
    assessments.append(deepcopy(assessments[0]))
    audit, result = decide(store, original_evidence=snapshot)
    assert {item["code"] for item in audit["validation_errors"]} >= {
        "ORIGINAL_EVIDENCE_MODIFIED", "DUPLICATE_ASSESSMENT", "DUPLICATE_COMPARISON",
    }
    assert store["evidences"][0]["claim"] == "A later edit."
    assert result["decision"] == "human_review"


def test_claimant_amount_does_not_replace_documented_repair_amount(pipeline):
    initial, analyze, decide = pipeline
    store = initial()
    store["evidences"] = [row for row in store["evidences"] if row["evidence_id"] != "ev-pdf-estimate-amount"]
    audit, result = decide(analyze(store))
    assert audit["analysis_valid"]
    assert "MISSING_DOCUMENTED_REPAIR_AMOUNT" in {item["code"] for item in audit["missing_essential_evidence"]}
    assert result["decision"] == "human_review"
    assert result["compensation"] is None


def test_unscored_pairs_are_valid_but_cannot_support_an_approval(pipeline):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    for row in store["fraud"]["comparisons"]:
        row.update(status="insufficient", contradiction_score=None, risk_score=None)
    store["fraud"]["risk_score"] = None
    audit, result = decide(store)
    assert audit["analysis_valid"]
    assert audit["risk_score"] is None
    assert result["decision"] == "human_review"
    assert result["reason_codes"] == ["REQUIRED_SCORE_UNAVAILABLE", "INSUFFICIENT_INDEPENDENT_COMPARISONS"]


def test_invented_score_in_insufficient_comparison_is_invalid(pipeline):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    row = next(row for row in store["fraud"]["comparisons"] if row["status"] == "insufficient")
    row["contradiction_score"] = 0
    audit, result = decide(store)
    assert not audit["analysis_valid"]
    assert result["decision"] == "human_review"


def test_mechanical_exclusion_retains_unrelated_fraud_signals(pipeline):
    initial, analyze, decide = pipeline
    conflict = analyze(initial("CLM-SYN-004"))
    audit, result = decide(conflict)
    assert audit["analysis_valid"]
    assert audit["applicable_exclusions"][0]["clause_id"] == "C-02"
    assert audit["critical_contradictions"]
    assert result["decision"] == "not_covered"
    assert result["compensation"]["final_amount"] == 0
    assert result["conformity_score"] == conflict["contract_reasoning"]["conformity_score"]
    assert result["risk_score"] == conflict["fraud"]["risk_score"]
    assert all(set(row["evidence_ids"]) <= set(result["evidence_ids"]) for row in audit["critical_contradictions"])
    assert {"C-02", "C-04"} <= set(result["clause_ids"])

    clean = initial("CLM-SYN-004")
    clean["evidences"] = [row for row in clean["evidences"] if row["source_type"] != "pdf"]
    audit, result = decide(analyze(clean))
    assert audit["analysis_valid"]
    assert not audit["critical_contradictions"]
    assert result["decision"] == "not_covered"
    assert result["compensation"]["final_amount"] == 0


def test_collision_account_can_undermine_mechanical_exclusion(pipeline):
    initial, analyze, decide = pipeline
    store = initial("CLM-SYN-004")
    store["evidences"].append({
        "evidence_id": "ev-witness-collision", "source_type": "pdf", "source_ref": "witness.pdf",
        "claim": "A vehicle collided with a parked car.", "confidence": 1.0,
        "attributes": {"collision_description": "A vehicle collided with a parked car."},
    })
    analyze(store)
    comparisons = store["fraud"]["comparisons"]
    witness_pair = {"ev-form-incident-description", "ev-witness-collision"}
    comparison = next(row for row in comparisons if set(row["evidence_ids"]) == witness_pair)
    comparison.update(status="assessed", contradiction_score=0.95, risk_score=0.90)
    store["fraud"]["risk_score"] = mean(row["risk_score"] for row in comparisons if row["status"] == "assessed")
    audit, result = decide(store)

    assert audit["analysis_valid"], audit["validation_errors"]
    assert audit["applicable_exclusions"]
    assert result["decision"] == "fraud_review"
    assert result["compensation"] is None
    assert "EXCLUSION_PENDING_INVESTIGATION" in result["reason_codes"]


def test_exclusion_without_an_individual_assessment_requires_review(pipeline):
    initial, analyze, decide = pipeline
    store = initial("CLM-SYN-004")
    store["evidences"] = [row for row in store["evidences"] if row["source_type"] != "pdf"]
    analyze(store)
    assessments = store["contract_reasoning"]["assessments"]
    exclusion = next(row for row in assessments if row["condition_id"] == "C-02-no-mechanical-exclusion")
    exclusion.update(status="insufficient", conformity_score=None)
    store["contract_reasoning"]["conformity_score"] = mean(
        row["conformity_score"] for row in assessments if row["status"] == "assessed"
    )
    audit, result = decide(store)
    assert audit["analysis_valid"], audit["validation_errors"]
    assert audit["applicable_exclusions"]
    assert result["decision"] == "human_review"
    assert result["compensation"] is None


def test_low_conformity_without_a_confirmed_violation_requires_review(pipeline):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    assessments = store["contract_reasoning"]["assessments"]
    for row in assessments:
        if row["condition_id"] in {"C-01-collision", "C-01-damage-consistency"}:
            row["conformity_score"] = 0.0
    store["contract_reasoning"]["conformity_score"] = mean(
        row["conformity_score"] for row in assessments if row["status"] == "assessed"
    )
    audit, result = decide(store)

    assert audit["analysis_valid"], audit["validation_errors"]
    assert audit["conformity_score"] < load_thresholds().conformity_acceptance
    assert not audit["violated_mandatory_conditions"] and not audit["applicable_exclusions"]
    assert result["decision"] == "human_review"


def test_configured_aggregate_threshold_applies_with_high_conformity(pipeline):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    for row in store["fraud"]["comparisons"]:
        row.update(status="assessed", contradiction_score=0.75, risk_score=0.75)
    store["fraud"]["risk_score"] = 0.75
    thresholds = load_thresholds()
    audit, result = decide(store, thresholds=thresholds)
    assert audit["analysis_valid"] and audit["conformity_score"] > 0.95
    assert not audit["critical_contradictions"]
    assert result["decision"] == "fraud_review"
    assert result["reason_codes"] == ["RISK_ABOVE_THRESHOLD"]
    relaxed = Thresholds(**{**vars(thresholds), "risk_review": 0.78})
    assert decide(store, thresholds=relaxed)[1]["decision"] == "covered"


def test_redundant_amount_pairs_cannot_fill_distinct_evidence_requirements(pipeline):
    initial, analyze, decide = pipeline
    store = initial()
    duplicate = deepcopy(next(row for row in store["evidences"] if row["evidence_id"] == "ev-pdf-estimate-amount"))
    duplicate["evidence_id"] = "ev-pdf-copy-amount"
    store["evidences"].append(duplicate)
    analyze(store)
    amount_pairs = (
        {"ev-form-declared-amount", "ev-pdf-estimate-amount"},
        {"ev-form-declared-amount", "ev-pdf-copy-amount"},
    )
    for pair in store["fraud"]["comparisons"]:
        amount = set(pair["evidence_ids"]) in amount_pairs
        pair.update(status="assessed" if amount else "insufficient",
                    risk_score=0 if amount else None, contradiction_score=0 if amount else None)
    store["fraud"]["risk_score"] = 0
    audit, result = decide(store)

    assert audit["analysis_valid"]
    assert audit["cr_sufficiency"] == 1
    assert audit["sufficiency_counts"]["valid_independent_comparisons"] == 1
    assert audit["fa_sufficiency"] == pytest.approx(1 / 3)
    assert result["conformity_score"] >= 0.85 and result["risk_score"] == 0
    assert result["decision"] == "human_review"
    assert result["reason_codes"] == ["INSUFFICIENT_INDEPENDENT_COMPARISONS"]


def test_repair_checks_require_different_sources_to_count_as_independent(pipeline):
    initial, analyze, decide = pipeline
    store = initial()
    for row in store["evidences"]:
        row["source_ref"] = "same.txt#" + row["evidence_id"]
    audit, result = decide(analyze(store))

    assert audit["analysis_valid"]
    assert audit["fa_sufficiency"] == 0
    assert result["decision"] == "human_review"


def test_mechanical_exclusion_has_no_required_settlement_comparisons(pipeline):
    initial, analyze, decide = pipeline
    audit, result = decide(analyze(initial("CLM-SYN-004")))
    assert audit["sufficiency_counts"]["expected_relevant_comparisons"] == 0
    assert audit["fa_sufficiency"] is None
    assert audit["cr_sufficiency"] == 1
    assert result["decision"] == "not_covered"


def test_rejected_claim_report_keeps_every_critical_fraud_signal(stub_local_nli):
    output = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-004", local_reasoning=True)
    audit = output.reasoning["consistency"]

    assert output.decision.decision == "not_covered"
    assert output.decision.fraud_score == output.reasoning["fraud"]["risk_score"]
    assert output.decision.fraud_level == "high"
    assert len(output.decision.fraud_signals) == len(audit["critical_contradictions"]) > 0
    for finding in audit["critical_contradictions"]:
        assert any(all(identifier in signal for identifier in finding["evidence_ids"])
                   for signal in output.decision.fraud_signals)


def test_unknown_incident_type_leaves_comparison_denominator_unknown(pipeline):
    initial, analyze, decide = pipeline
    store = initial()
    store["evidences"] = [row for row in store["evidences"] if row["evidence_id"] != "ev-form-incident-type"]
    audit, result = decide(analyze(store))
    assert audit["sufficiency_counts"]["expected_relevant_comparisons"] is None
    assert result["fa_sufficiency"] is None
    assert result["decision"] == "human_review"


def test_raw_contradiction_triggers_review_even_with_lower_net_score(pipeline):
    initial, analyze, decide = pipeline
    store = analyze(initial())
    chosen = {"ev-form-incident-description", "ev-pdf-estimate-zone"}
    for row in store["fraud"]["comparisons"]:
        selected = set(row["evidence_ids"]) == chosen
        row.update(status="assessed" if selected else "insufficient",
                   risk_score=0.66 if selected else None, contradiction_score=0.82 if selected else None)
    store["fraud"]["risk_score"] = 0.66
    audit, result = decide(store)
    assert result["risk_score"] == 0.66
    assert audit["fa_sufficiency"] == pytest.approx(1 / 3)
    assert audit["critical_contradictions"][0]["contradiction_score"] == 0.82
    assert result["decision"] == "fraud_review"


def test_sufficiency_ratios_and_final_copy_are_checked(stub_local_nli):
    output = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", local_reasoning=True)
    store = {**output.store.model_dump(mode="json"), **output.reasoning}
    validate_evidence_store(store)
    store["consistency"]["fa_sufficiency"] = 0
    with pytest.raises(ValueError, match="audited count ratio"):
        validate_evidence_store(store)
    store["consistency"]["fa_sufficiency"] = 1
    store["final_decision"]["cr_sufficiency"] = 0
    with pytest.raises(ValueError, match="must agree with the audit"):
        validate_evidence_store(store)


def test_public_dossier_schema_accepts_the_complete_local_chain(stub_local_nli):
    output = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001", local_reasoning=True)
    store = {**output.store.model_dump(mode="json"), **output.reasoning}
    validate_evidence_store(store)
    store["final_decision"]["compensation"] = None
    from jsonschema import ValidationError

    with pytest.raises(ValidationError):
        validate_evidence_store(store)
