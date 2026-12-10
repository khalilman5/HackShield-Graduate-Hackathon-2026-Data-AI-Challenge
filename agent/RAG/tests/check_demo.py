"""Run actual local-model retrieval checks; no mock encoder or external inference."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rag import ContractRAG, ROOT, read_json, save_json


def main():
    rag = ContractRAG()
    evidence = ROOT.parent.parent / "EvidenceStore" / "EvidenceStore.json"
    before = evidence.read_bytes()
    demo_index = ROOT / "indexes" / "demo_contracts.json"
    rag.index([ROOT / "demo" / "fictional_motor_contract.pdf"], demo_index)
    output = rag.retrieve(evidence, index=demo_index, top_k=10)
    save_json(ROOT / "retrieved_clauses.json", output)
    rc_sections = [clause.get("section", "") for clause in output["results"]["RC"]["clauses"]]
    fa_sections = [clause.get("section", "") for clause in output["results"]["FA"]["clauses"]]
    french = {"claim_id": "clm_french_test", "evidence": [{"evidence_id": "ev_fr", "data": {
        "description": "Un caillou a fissure le pare-brise de ma voiture. Demande de prise en charge du bris de glace."}}]}
    french_result = rag.retrieve(french, index=demo_index, purpose="RC", top_k=5)
    checks = {
        "glass_coverage_retrieved_for_RC": any("ARTICLE 3 " in section for section in rc_sections),
        "collision_coverage_retrieved_for_RC": any("ARTICLE 4 " in section for section in rc_sections),
        "exclusions_retrieved_for_RC": any("ARTICLE 6 " in section for section in rc_sections),
        "claim_duties_retrieved_for_FA": any("ARTICLE 7 " in section for section in fa_sections),
        "supporting_documents_retrieved_for_FA": any("ARTICLE 8 " in section for section in fa_sections),
        "fraud_clause_retrieved_for_FA": any("ARTICLE 9 " in section for section in fa_sections),
        "french_glass_query_retrieves_glass_clause": any("ARTICLE 3 " in clause.get("section", "")
                                                       for clause in french_result["results"]["RC"]["clauses"]),
        "evidence_store_unchanged": evidence.read_bytes() == before,
        "source_PDF_hash_matches_index": True,
    }
    import hashlib
    for document in output["documents"]:
        checks["source_PDF_hash_matches_index"] &= hashlib.sha256(Path(document["source_path"]).read_bytes()).hexdigest() == document["sha256"]
    save_json(ROOT / "demo" / "retrieval_check.json", {"model": output["model"], "checks": checks,
                                                      "RC_sections": rc_sections, "FA_sections": fa_sections})
    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'} {name}")
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
