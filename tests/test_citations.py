"""Clause retrieval and citation validation.

The retrieval tests pin behaviour that the defence depends on: the right clause
wins for each of the four labelled cases, and an invented citation is rejected
and logged instead of being quietly removed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agents import contract
from app.citations import NOT_IN_STORE, UNKNOWN_CLAUSE, validate_citations
from app.contracts import build_topics, load_clauses, retrieve
from app.loader import load_claims, load_policies, resolve_policy
from app.orchestrator import run_claim

from .conftest import REPO_ROOT, SYNTHETIC_CLAIMS

POLICY_DOCUMENT = (
    REPO_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
)


@pytest.fixture(scope="module")
def clauses():
    return load_clauses(POLICY_DOCUMENT)


def _claim(claim_id: str):
    claims = load_claims(SYNTHETIC_CLAIMS)
    policies = load_policies(SYNTHETIC_CLAIMS.parent / "policies.json")
    claim = next(item for item in claims if item.claim_id == claim_id)
    return claim, resolve_policy(claim, policies)


def test_registry_reads_all_five_clauses(clauses):
    assert sorted(clauses) == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert clauses["C-01"].title == "Collision damage"
    assert "deductible" in clauses["C-05"].text.lower()


def test_missing_policy_file_is_a_registry_error(tmp_path):
    from app.contracts import ClauseRegistryError

    empty = tmp_path / "empty.md"
    empty.write_text("no clauses here", encoding="utf-8")
    with pytest.raises(ClauseRegistryError):
        load_clauses(empty)


@pytest.mark.parametrize(
    ("claim_id", "expected_top"),
    [
        ("CLM-SYN-001", {"C-01", "C-05"}),
        ("CLM-SYN-002", {"C-03"}),
        ("CLM-SYN-003", {"C-01", "C-04"}),
        ("CLM-SYN-004", {"C-02"}),
    ],
)
def test_expected_clause_is_in_the_candidate_set(clauses, claim_id, expected_top):
    claim, policy = _claim(claim_id)
    result = contract.extract(
        claim,
        policy,
        has_image=any(item.type == "image" for item in claim.attachments),
        has_document=any(item.type in {"pdf", "document"} for item in claim.attachments),
        inconsistent=claim_id == "CLM-SYN-003",
    )
    retrieved = {item.clause_id for item in result.retrievals}
    assert expected_top <= retrieved, f"{claim_id} retrieved {retrieved}"


def test_mechanical_failure_ranks_the_exclusion_first(clauses):
    claim, policy = _claim("CLM-SYN-004")
    topics = build_topics(
        incident_type=claim.incident.type,
        description=claim.incident.description,
        coverage=policy.coverage,
        has_image=False,
        has_document=True,
        inconsistent=False,
        declared_amount_eur=claim.incident.estimated_amount_eur,
    )
    assert retrieve(clauses, topics)[0].clause_id == "C-02"


def test_retrieval_is_deterministic(clauses):
    claim, policy = _claim("CLM-SYN-001")
    topics = build_topics(
        incident_type=claim.incident.type,
        description=claim.incident.description,
        coverage=policy.coverage,
        has_image=True,
        has_document=True,
        inconsistent=False,
        declared_amount_eur=1850,
    )
    first = [item.clause_id for item in retrieve(clauses, topics)]
    second = [item.clause_id for item in retrieve(clauses, topics)]
    assert first == second


def test_every_clause_evidence_carries_its_reason(clauses):
    result = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001")
    clause_evidence = [
        item for item in result.store.evidences if item.source_type.value == "contract"
    ]
    assert clause_evidence
    for evidence in clause_evidence:
        assert evidence.attributes["clause_id"].startswith("C-")
        assert evidence.attributes["why"]


def test_retrieved_citations_are_valid():
    result = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001")
    assert result.citations.valid
    assert {"C-01", "C-05"} <= set(result.citations.accepted_ids)


def test_invented_clause_is_rejected_and_logged():
    result = run_claim(
        SYNTHETIC_CLAIMS,
        claim_id="CLM-SYN-001",
        citations=["C-01", "C-99"],
    )
    assert not result.citations.valid
    assert result.citations.error_state == "citation_invalid"
    rejected = [item.clause_id for item in result.citations.rejected]
    assert rejected == ["C-99"]
    logged = result.citations.log()
    assert logged[0]["reason"] == UNKNOWN_CLAUSE
    # The valid citation still stands; the bad one is not silently deleted
    # from the record, it is reported.
    assert "C-01" in result.citations.accepted_ids
    assert "C-99" in result.citations.explain()


def test_evidence_id_is_a_valid_citation():
    result = run_claim(
        SYNTHETIC_CLAIMS,
        claim_id="CLM-SYN-001",
        citations=["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
    )
    assert result.citations.valid, result.citations.explain()
    assert len(result.citations.accepted_ids) == 4


def test_unknown_evidence_id_is_rejected():
    result = run_claim(
        SYNTHETIC_CLAIMS,
        claim_id="CLM-SYN-001",
        citations=["ev-does-not-exist"],
    )
    assert result.citations.error_state == "citation_invalid"
    assert result.citations.rejected[0].reason == UNKNOWN_CLAUSE


def test_citation_without_store_evidence_is_rejected(clauses):
    result = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-004")
    # C-05 exists in the registry but this dossier has no clause evidence for it.
    report = validate_citations(["C-05"], clauses, result.store)
    assert not report.valid
    assert report.rejected[0].reason == NOT_IN_STORE


def test_no_citation_means_no_error_state():
    result = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-004", citations=[])
    assert result.citations.valid
    assert result.citations.accepted_ids == []


def test_cli_exits_with_citation_error(tmp_path):
    from app.cli import main

    out = tmp_path / "store.json"
    code = main(
        [
            str(SYNTHETIC_CLAIMS),
            "--claim-id",
            "CLM-SYN-001",
            "--cite",
            "C-77",
            "--out",
            str(out),
        ]
    )
    assert code == 3
    assert out.exists()
