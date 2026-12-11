"""Print the evidence and decision from the active pipeline for a demo claim.

Run: ``python scripts/trace.py`` or ``python scripts/trace.py CLM-SYN-003``

The trace uses the same orchestrator as the web app. Demo runs are offline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.llm import offline
from app.orchestrator import run_claim
from app.validation import ClaimInputError


CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


def rule(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def main(argv: list[str]) -> int:
    claim_id = argv[1] if len(argv) > 1 else "CLM-SYN-001"

    try:
        with offline():
            result = run_claim(CLAIMS, claim_id=claim_id)
    except (ClaimInputError, ValueError) as error:
        print(f"Cannot trace claim: {error}", file=sys.stderr)
        return 2

    rule(f"Claim {claim_id} and readers")
    for modality, reader in result.readers.items():
        print(f"{modality}: {reader}")
    for issue in result.issues:
        print(f"Issue: {issue}")

    rule("EvidenceStore and retrieved clauses")
    for item in result.store.evidences:
        print(f"{item.evidence_id:<34} {item.source_type.value:<8} {item.claim}")
        if item.attributes.get("why"):
            print(f"    {item.attributes['why']}")

    rule(f"Evidence audit: {result.store.consistency.status.value}")
    for finding in result.audit_findings:
        print(f"[{finding.kind}/{finding.code}] {finding.message}")
        print(f"    evidence: {', '.join(finding.evidence_ids)}")

    rule("Fraud assessment")
    print(json.dumps(result.store.fraud.model_dump(mode="json"), ensure_ascii=True, indent=2))

    rule("Citation validation")
    for check in result.citations.checks:
        mark = "accepted" if check.accepted else "rejected"
        print(f"{check.clause_id:<30} {mark}  {check.detail}")

    rule("Blind arbiter decision")
    print(json.dumps(result.decision.as_dict(), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
