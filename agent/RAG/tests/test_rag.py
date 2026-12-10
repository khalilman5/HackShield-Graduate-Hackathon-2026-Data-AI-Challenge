"""Deterministic checks for retrieval boundaries and source integrity."""

import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rag


class WordTokenizer:
    def __call__(self, text, **kwargs):
        return {"offset_mapping": [(match.start(), match.end()) for match in re.finditer(r"\S+", text)]}

    def encode(self, text):
        return list(range(len(text.split()) + 2))


class FixtureEncoder:
    identity = {"model_id": "fixture", "revision": "unit-tests"}
    tokenizer = WordTokenizer()

    def encode(self, texts, kind):
        result = np.zeros((len(texts), 384), dtype="float32")
        for index, text in enumerate(texts):
            result[index, 0] = 1
        return result


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.pdf = self.root / "contract.pdf"
        self.pdf.write_bytes(b"fictional test input")
        self.index = self.root / "index.json"
        self.rag = rag.ContractRAG(encoder=FixtureEncoder())
        self.store = {"claim_id": "clm_test", "evidence": [
            {"evidence_id": "ev_photo", "data": {"damage_type": "broken glass", "confidence_of_image": 0.541,
                                                 "box_xyxy_pixels": [503, 84, 1631, 2149]}},
            {"evidence_id": "ev_report", "data": {"injuries_reported": False}},
        ]}
        self.page = "ARTICLE 3 - Glass cover\nAccidental broken glass is covered.\n\nARTICLE 9 - Fraud\nFabricated invoices require investigation."

    def build(self, pdfs=None):
        with patch.object(rag, "read_contract", return_value={"pages": [
            {"page_number": 1, "status": "ok", "text": self.page}]}):
            return self.rag.index(pdfs or [self.pdf], self.index)

    def test_exact_source_quotes_and_long_clause_coverage(self):
        text = "ARTICLE 3 - Glass\n" + " ".join(f"word{i}" for i in range(1000))
        pieces = list(rag.chunk_page(text, WordTokenizer(), max_tokens=100, overlap=15))
        self.assertGreater(len(pieces), 1)
        self.assertTrue(pieces[1]["is_continuation"])
        for piece in pieces:
            self.assertEqual(piece["quote"], text[piece["char_start"]:piece["char_end"]])
            self.assertLessEqual(len(piece["quote"].split()), 100)
        self.assertTrue(any("word999" in piece["quote"] for piece in pieces))

    def test_queries_preserve_false_and_skip_boxes_scores_and_quotes(self):
        queries = rag.evidence_queries(self.store, "RC", WordTokenizer())
        combined = " ".join(query["text"] for query in queries)
        self.assertIn("broken glass", combined)
        self.assertIn("False", combined)
        self.assertNotIn("0.541", combined)
        self.assertNotIn("1631", combined)

    def test_long_evidence_facts_are_split_without_losing_tail(self):
        self.store["evidence"][0]["data"] = {"transcript": " ".join(f"fact{i}" for i in range(1400))}
        queries = rag.evidence_queries(self.store, "FA", WordTokenizer())
        self.assertTrue(any("fact1399" in query["text"] for query in queries))
        self.assertTrue(all(len(query["text"].split()) < 440 for query in queries))

    def test_shared_results_keep_evidence_and_stable_clause_ids(self):
        self.build()
        before = json.dumps(self.store, sort_keys=True)
        result = self.rag.retrieve(self.store, self.index, top_k=2)
        self.assertEqual(set(result["results"]), {"RC", "FA"})
        self.assertEqual(before, json.dumps(self.store, sort_keys=True))
        clauses = result["results"]["RC"]["clauses"]
        self.assertEqual(len(clauses), 2)
        self.assertTrue(all(clause["quote"] in self.page for clause in clauses))
        ids = [chunk["clause_id"] for chunk in rag.read_json(self.index)["chunks"]]
        self.build()
        self.assertEqual(ids, [chunk["clause_id"] for chunk in rag.read_json(self.index)["chunks"]])

    def test_corrupted_source_quote_is_rejected(self):
        self.build()
        data = rag.read_json(self.index)
        data["chunks"][0]["quote"] = "Invented coverage"
        rag.save_json(self.index, data)
        with self.assertRaisesRegex(ValueError, "source page"):
            self.rag.retrieve(self.store, self.index)

    def test_changed_model_is_rejected(self):
        self.build()
        data = rag.read_json(self.index)
        data["model"]["revision"] = "other-model"
        rag.save_json(self.index, data)
        with self.assertRaisesRegex(ValueError, "model changed"):
            self.rag.retrieve(self.store, self.index)

    def test_multiple_contracts_require_explicit_selection(self):
        other = self.root / "other.pdf"
        other.write_bytes(b"different contract")
        self.build([self.pdf, other])
        with self.assertRaisesRegex(ValueError, "multiple documents"):
            self.rag.retrieve(self.store, self.index)
        document_id = "doc_" + hashlib.sha256(self.pdf.read_bytes()).hexdigest()[:20]
        result = self.rag.retrieve(self.store, self.index, document_ids=[document_id])
        self.assertEqual(len(result["documents"]), 1)

    def test_unreadable_pdf_does_not_replace_existing_index(self):
        self.build()
        original = self.index.read_bytes()
        with patch.object(rag, "read_contract", return_value={"pages": [
            {"page_number": 1, "status": "ocr_failed", "text": ""}]}):
            with self.assertRaisesRegex(ValueError, "No readable text"):
                self.rag.index([self.pdf], self.index)
        self.assertEqual(self.index.read_bytes(), original)

    def test_partial_ocr_warning_survives_retrieval(self):
        with patch.object(rag, "read_contract", return_value={"pages": [
            {"page_number": 1, "status": "image_ocr_failed", "text": self.page}]}):
            self.rag.index([self.pdf], self.index)
        result = self.rag.retrieve(self.store, self.index)
        self.assertEqual(result["warnings"][0]["status"], "image_ocr_failed")

    def test_bm25_ranks_discriminative_terms_in_small_corpus(self):
        scores = rag.bm25_scores(["Glass breakage and windscreen damage", "Fabricated repair invoice"], "windscreen")
        self.assertGreater(scores[0], scores[1])

    def test_invalid_evidence_is_rejected(self):
        for store in [{}, {"claim_id": "x", "evidence": []},
                      {"claim_id": "x", "evidence": [{"evidence_id": "", "data": {}}]}]:
            with self.assertRaises(ValueError):
                rag.evidence_queries(store, "RC", WordTokenizer())


    def test_repeated_damage_queries_do_not_crowd_out_exclusions(self):
        self.page += "\n\nARTICLE 6 - General exclusions\nGeneral exclusions from motor insurance cover include preexisting damage."
        self.store["evidence"] = [{"evidence_id": f"ev_{i}", "data": {"damage": "broken glass windscreen"}} for i in range(15)]
        self.build()
        result = self.rag.retrieve(self.store, self.index, purpose="RC", top_k=2)
        self.assertTrue(any("ARTICLE 6" in clause.get("section", "") for clause in result["results"]["RC"]["clauses"]))

    def test_no_semantic_candidates_returns_no_results_without_nulls(self):
        self.build()
        with patch.object(self.rag.encoder, "encode", side_effect=lambda texts, kind: -FixtureEncoder().encode(texts, kind)):
            result = self.rag.retrieve(self.store, self.index)
        self.assertEqual(result["results"]["RC"]["status"], "no_results")
        self.assertEqual(result["results"]["RC"]["clauses"], [])
        self.assertNotIn(": null", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
