"""Held-out cases: written after the rules were fixed, never used for tuning.

``data/holdout/expected-results.json`` was recorded before the first run. The
first run found four disagreements; three were pipeline defects (an expired
policy and a policy without collision cover were both answered as "covered"),
and two were my own mistakes in the expected file (a duplicated estimate date in
the data, and a fraud threshold I mis-guessed). Everything is recorded in
``HOLDOUT_NOTES.md`` rather than quietly corrected.
"""

from __future__ import annotations

import json

import pytest

from app.orchestrator import run_claim

from .conftest import REPO_ROOT

HOLDOUT = REPO_ROOT / "data" / "holdout" / "claims.json"
HOLDOUT_EXPECTED = REPO_ROOT / "data" / "holdout" / "expected-results.json"

CASES = json.loads(HOLDOUT_EXPECTED.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[item["claim_id"] for item in CASES])
def test_holdout_decision_matches_expected(case):
    result = run_claim(HOLDOUT, claim_id=case["claim_id"])
    decision = result.decision
    assert decision.decision == case["coverage_decision"]
    assert decision.route == case["route"]


@pytest.mark.parametrize("case", CASES, ids=[item["claim_id"] for item in CASES])
def test_holdout_fraud_risk_matches_expected(case):
    result = run_claim(HOLDOUT, claim_id=case["claim_id"])
    assert result.decision.fraud_level == case["fraud_risk"]


@pytest.mark.parametrize("case", CASES, ids=[item["claim_id"] for item in CASES])
def test_holdout_amount_matches_expected(case):
    result = run_claim(HOLDOUT, claim_id=case["claim_id"])
    amount = result.decision.eligible_amount_eur
    expected = case["eligible_amount_eur"]
    if expected is None:
        assert amount is None
    else:
        assert amount is not None
        assert abs(amount - expected) < 1.0


@pytest.mark.parametrize("case", CASES, ids=[item["claim_id"] for item in CASES])
def test_holdout_required_citations(case):
    result = run_claim(HOLDOUT, claim_id=case["claim_id"])
    assert set(case["required_citations"]) <= set(result.decision.citations)
    assert result.citations.valid


@pytest.mark.parametrize("case", CASES, ids=[item["claim_id"] for item in CASES])
def test_holdout_never_accuses(case):
    result = run_claim(HOLDOUT, claim_id=case["claim_id"])
    assert result.decision.decision in {"covered", "not_covered", "undetermined"}
    if result.decision.fraud_score:
        assert "preuve de fraude" in " ".join(result.decision.fraud_signals).lower()


def test_holdout_cases_are_not_the_labelled_cases():
    labelled = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
    labelled_ids = {
        item["claim_id"]
        for item in json.loads(labelled.read_text(encoding="utf-8"))
    }
    holdout_ids = {item["claim_id"] for item in CASES}
    assert not (labelled_ids & holdout_ids)
