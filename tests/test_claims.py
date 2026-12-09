"""Synthetic claims load in both repository shapes and all four run."""

from __future__ import annotations

import json

import pytest

from app.loader import load_claims, resolve_policy
from app.models import Claim
from app.orchestrator import run_claim

from .conftest import SYNTHETIC_CLAIMS


def test_string_attachments_are_typed():
    claims = load_claims(SYNTHETIC_CLAIMS)
    claim = claims[0]
    assert claim.attachments[0].type == "image"
    assert claim.attachments[1].type == "pdf"


def test_top_level_amount_moves_into_incident():
    data = json.loads(SYNTHETIC_CLAIMS.read_text(encoding="utf-8"))[0]
    claim = Claim.model_validate(data)
    assert claim.incident.estimated_amount_eur == 1850


def test_inline_policy_is_normalised_to_a_list():
    data = json.loads(
        (SYNTHETIC_CLAIMS.parents[1] / "sample-claim" / "claim.json").read_text(
            encoding="utf-8"
        )
    )
    claim = Claim.model_validate(data)
    policy = resolve_policy(claim, {})
    assert policy is not None
    assert policy.coverage == ["dommages collision"]
    assert policy.deductible_eur == 300


@pytest.mark.parametrize(
    "claim_id",
    ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"],
)
def test_all_synthetic_claims_run(claim_id):
    result = run_claim(SYNTHETIC_CLAIMS, claim_id=claim_id)
    assert result.store.claim_id == claim_id
    assert result.store.evidences


def test_synthetic_claim_one_has_both_modalities():
    result = run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-SYN-001")
    source_types = {item.source_type.value for item in result.store.evidences}
    assert "form" in source_types
    assert "image" in source_types
    assert "pdf" in source_types
