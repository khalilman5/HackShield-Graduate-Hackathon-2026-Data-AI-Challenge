"""Run the four labelled synthetic cases and print a compact report."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.orchestrator import run_claim
from app.llm import offline  # noqa: E402


CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
CASE_IDS = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]


def main() -> int:
    for claim_id in CASE_IDS:
        with offline():
            result = run_claim(CLAIMS, claim_id=claim_id)
        store = result.store
        print(
            f"{claim_id}: {len(store.evidences)} evidences, "
            f"consistency={store.consistency.status.value}, "
            f"issues={len(store.consistency.issues)}"
        )
        clauses = [
            item.attributes["clause_id"]
            for item in store.evidences
            if item.source_type.value == "contract"
        ]
        print(f"  clauses: {', '.join(clauses) or 'none'}")
        print(f"  citations: {result.citations.explain()}")
        for issue in store.consistency.issues:
            print(f"  consistency: {issue}")
        for issue in result.issues:
            print(f"  extraction: {issue}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
