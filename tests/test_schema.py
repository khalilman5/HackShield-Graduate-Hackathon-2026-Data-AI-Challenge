"""The emitted EvidenceStore must match the provided JSON contract."""

from __future__ import annotations

import json

import jsonschema


def test_sample_store_matches_contract(sample_result, repo_root):
    schema = json.loads(
        (repo_root / "contracts" / "evidence-store.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.validate(
        instance=sample_result.store.model_dump(mode="json"),
        schema=schema,
    )


def test_evidence_ids_are_unique(sample_result):
    ids = [item.evidence_id for item in sample_result.store.evidences]
    assert len(ids) == len(set(ids))


def test_all_evidence_ids_follow_the_contract_pattern(sample_result):
    for item in sample_result.store.evidences:
        assert item.evidence_id.startswith("ev-")
        assert item.evidence_id == item.evidence_id.lower()
