"""Deterministic regressions; these tests do not measure LLM decision accuracy."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from EvidenceStore import evidence_store as es
from tests.synthetic_intake import DATASET, build_synthetic_store, load_claim
from app.observability import collect, stage


def fixture(claim_id="CLM-SYN-001", removed=False):
    return build_synthetic_store(load_claim(claim_id), vars(es), remove_attachment=removed)


def approve(store):
    store["contract_reasoning"] = {"confidence": .8, "applicable_clauses": [
        {"clause_id": "cl-deductible", "contract_clause_id": "C-05"}]}
    es.merge_analysis(store, "final_decision", {"decision": "approve", "summary": "Test double approval.",
        "reasons": [{"reason": "Test double", "sources": ["contract_reasoning"],
                     "evidence_ids": [store["evidences"][0]["evidence_id"]], "clause_ids": ["cl-deductible"]}],
        "required_actions": []})
    return store


class SubmissionTests(unittest.TestCase):
    def test_all_four_official_claims_have_valid_policy_and_schema(self):
        for identifier in ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]:
            with self.subTest(claim=identifier):
                store = fixture(identifier)
                es.validate_evidence_store(store)
                self.assertEqual(store["claim_id"], identifier)
                self.assertEqual(len([ev for ev in store["evidences"] if ev["source_type"] == "contract"]), 1)
                self.assertNotIn("processing_errors", store)

    def test_accepted_claim_deductible_is_1850_minus_300(self):
        store = es.finalize_settlement(approve(fixture()))
        self.assertEqual(store["final_decision"]["eligible_amount_eur"], 1550)
        es.validate_evidence_store(store)

    def test_missing_repair_document_cannot_be_approved(self):
        store = es.finalize_settlement(approve(fixture("CLM-SYN-002")))
        self.assertEqual(store["final_decision"]["route"], "human_review")
        self.assertNotIn("eligible_amount_eur", store["final_decision"])

    def test_removed_attachment_persists_error_and_forces_review(self):
        store = es.finalize_settlement(approve(fixture(removed=True)))
        self.assertTrue(store["processing_errors"])
        self.assertEqual(store["final_decision"]["decision"], "human_review")

    def test_timing_and_amount_mismatch_prevents_approval(self):
        store = es.finalize_settlement(approve(fixture("CLM-SYN-003")))
        self.assertEqual(store["final_decision"]["decision"], "human_review")

    def test_mechanical_failure_cannot_use_collision_settlement(self):
        store = es.finalize_settlement(approve(fixture("CLM-SYN-004")))
        self.assertEqual(store["final_decision"]["decision"], "human_review")

    def test_expired_policy_prevents_approval(self):
        store = approve(fixture())
        next(ev for ev in store["evidences"] if ev["source_type"] == "contract")["attributes"]["effective_to"] = "2025-12-31"
        self.assertEqual(es.finalize_settlement(store)["final_decision"]["decision"], "human_review")

    def test_negative_deductible_cannot_increase_payment(self):
        store = approve(fixture())
        next(ev for ev in store["evidences"] if ev["source_type"] == "contract")["attributes"]["deductible_eur"] = -1
        self.assertEqual(es.finalize_settlement(store)["final_decision"]["decision"], "human_review")

    def test_invented_evidence_and_clause_ids_are_rejected(self):
        for field in ["evidence_ids", "clause_ids"]:
            store = approve(fixture())
            store["final_decision"]["reasons"][0][field] = ["ev-does-not-exist"]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Unknown"):
                es.validate_evidence_store(store)

    def test_legacy_store_migration_preserves_citation_links(self):
        old = {"claim_id": "legacy", "evidence": [{"evidence_id": "ev_old", "source_ref": "photo.jpg", "data": {"damage_type": "glass"}}]}
        converted = es.to_schema_store(old)
        es.validate_evidence_store(converted)
        self.assertEqual(converted["evidences"][0]["evidence_id"], "ev-old")
        self.assertEqual(old["evidence"][0]["evidence_id"], "ev_old")

    def test_failed_stage_is_observable_without_claim_text(self):
        metrics = {}
        with self.assertRaises(ValueError), collect(metrics), stage("test"):
            raise ValueError("invalid response")
        self.assertEqual(metrics["stages"][0]["status"], "failed")
        self.assertNotIn("invalid response", json.dumps(metrics))


if __name__ == "__main__":
    unittest.main()
