"""Evaluate the complete local reasoning pipeline on the organizer fixtures."""

import argparse
import json
from pathlib import Path

from app.llm import offline
from app.orchestrator import run_claim
from app.reasoning_policy import load_thresholds
from EvidenceStore.evidence_store import validate_evidence_store


def evaluate():
    root = Path(__file__).resolve().parents[1] / "data" / "synthetic-dataset"
    expected = json.loads((root / "expected-results.json").read_text(encoding="utf-8"))
    results = []
    with offline():
        for row in expected:
            claim_id = row["claim_id"]
            result = run_claim(root / "claims.json", claim_id=claim_id, local_reasoning=True)
            store = {**result.store.model_dump(mode="json"), **result.reasoning}
            validate_evidence_store(store)
            actual = store["final_decision"]
            audit = store["consistency"]
            expected_decision = row["coverage_decision"]
            if expected_decision == "undetermined":
                expected_decision = row["route"]
            results.append({"claim_id": claim_id, "expected": expected_decision, "actual": actual["decision"],
                            "conformity_score": actual["conformity_score"], "risk_score": actual["risk_score"],
                            "cr_sufficiency": actual["cr_sufficiency"], "fa_sufficiency": actual["fa_sufficiency"],
                            "sufficiency_counts": audit["sufficiency_counts"],
                            "critical_pairs": len(audit["critical_contradictions"]), "analysis_valid": audit["analysis_valid"],
                            "reason_codes": actual["reason_codes"], "compensation": actual["compensation"],
                            "clause_ids": actual["clause_ids"],
                            "required_citations_match": set(row["required_citations"]) <= set(actual["clause_ids"])})
    return {"thresholds": vars(load_thresholds()), "cases": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the evaluation to a JSON file.")
    args = parser.parse_args()
    report = json.dumps(evaluate(), ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report + "\n", encoding="utf-8")
    else:
        print(report)
