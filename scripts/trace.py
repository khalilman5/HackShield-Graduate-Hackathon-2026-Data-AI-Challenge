"""Trace one claim through every stage and print what each stage saw and wrote.

Run: ``python scripts/trace.py`` or ``python scripts/trace.py CLM-SYN-003``

This is a teaching tool and a demo aid. It prints the actual values, not a
summary, so anyone can follow the chain from a JSON file to a decision.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.agents import arbiter, consistency, contract, document, form, fraud, image, text  # noqa: E402
from app.citations import validate_citations  # noqa: E402
from app.loader import load_claims, load_policies, resolve_policy  # noqa: E402
from app.models import Consistency, ConsistencyStatus, EvidenceStore, FraudAssessment  # noqa: E402
from app.orchestrator import run_claim  # noqa: E402
from app.validation import validate_claim  # noqa: E402

CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


def rule(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


def main(argv: list[str]) -> int:
    claim_id = argv[1] if len(argv) > 1 else "CLM-SYN-001"

    rule(f"STEP 0  Read the claim file: {CLAIMS.name}")
    claims = load_claims(CLAIMS)
    claim = next(item for item in claims if item.claim_id == claim_id)
    print(f"claim_id        : {claim.claim_id}")
    print(f"incident date   : {claim.incident.date}")
    print(f"incident type   : {claim.incident.type}")
    print(f"description     : {claim.incident.description}")
    print(f"declared amount : {claim.incident.estimated_amount_eur} EUR")
    print(f"policy_id       : {claim.policy_id}")
    print("attachments     :")
    for item in claim.attachments:
        print(f"  - [{item.type}] {item.path}")

    rule("STEP 1  Resolve the policy from policies.json")
    policies = load_policies(REPO_ROOT / "data" / "synthetic-dataset" / "policies.json")
    policy = resolve_policy(claim, policies)
    print(f"policy_id       : {policy.policy_id}")
    print(f"coverage        : {policy.coverage}")
    print(f"deductible      : {policy.deductible_eur} EUR")
    print(f"valid from/to   : {policy.effective_from} to {policy.effective_to}")
    print(f"source          : {policy.source}")

    rule("STEP 2  Validate the dossier (does the input make sense?)")
    validation = validate_claim(claim, CLAIMS, policy)
    print(f"ok              : {validation.ok}")
    print(f"errors          : {validation.errors or 'none'}")
    print(f"warnings        : {validation.warnings or 'none'}")
    print("resolved files  :")
    for item in validation.attachments:
        print(f"  - [{item.type}] {item.path.name}  exists={item.exists}")

    rule("STEP 3  Specialists read their own files only")
    form_ev = form.extract(claim, policy)
    text_ev = text.extract(validation.attachments)
    pdf_only = [i for i in validation.attachments if i.path.suffix.lower() == ".pdf"]
    doc_ev = document.extract(pdf_only)
    img_ev = image.extract(validation.attachments)

    print(f"form agent     -> {len(form_ev)} evidence rows")
    print(f"text agent     -> {len(text_ev.evidences)} rows, "
          f"issues={text_ev.issues or 'none'}")
    print(f"pdf agent      -> {len(doc_ev.evidences)} rows, "
          f"issues={doc_ev.issues or 'none'}")
    print(f"image agent    -> {len(img_ev.evidences)} rows, "
          f"issues={img_ev.issues or 'none'}")

    evidences = [*form_ev, *text_ev.evidences, *doc_ev.evidences, *img_ev.evidences]
    rule("STEP 4  Everything is written into the EvidenceStore")
    for item in evidences:
        print(f"{item.evidence_id:<34} {item.source_type.value:<7} "
              f"conf={item.confidence:.2f}")
        print(f"    {item.claim}")

    draft = EvidenceStore(
        claim_id=claim.claim_id,
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=Consistency(status=ConsistencyStatus.CONSISTENT, issues=[]),
    )

    rule("STEP 5  Consistency auditor compares stored facts with each other")
    audit = consistency.audit(draft)
    print(f"status          : {audit.consistency.status.value}")
    if not audit.findings:
        print("findings        : none, nothing contradicts anything")
    for finding in audit.findings:
        print(f"  [{finding.kind}/{finding.code}] {finding.message}")
        print(f"     evidence: {', '.join(finding.evidence_ids) or 'none'}")

    rule("STEP 6  Contract reasoner retrieves clauses, with a printed reason")
    contract_result = contract.extract(
        claim,
        policy,
        has_image=any(i.type == "image" for i in validation.attachments),
        has_document=any(i.type in {"pdf", "document"} for i in validation.attachments),
        inconsistent=audit.consistency.status.value == "inconsistent",
    )
    for topic in contract_result.topics:
        print(f"topic: {topic.name}")
        print(f"   because: {topic.reason}")
    print()
    for retrieval in contract_result.retrievals:
        print(f"{retrieval.clause_id}  score={retrieval.score:.2f}  "
              f"terms={', '.join(retrieval.matched_terms)}")

    draft.evidences.extend(contract_result.evidences)

    rule("STEP 7  Fraud aggregator adds named weights")
    risk = fraud.assess(draft, audit)
    if risk.signals:
        for signal in risk.signals:
            print(f"+{signal.weight:.2f}  {signal.code}: {signal.message}")
    else:
        print("no weighted signal fired")
    print(f"score           : {risk.assessment.score:.2f}")
    print(f"level           : {risk.level}")
    print(f"note            : {risk.disclaimer}")

    draft.fraud = risk.assessment
    draft.consistency = audit.consistency

    rule("STEP 8  Blind arbiter decides. It only sees the store.")
    decision = arbiter.decide(draft, audit, risk, contract_result.clauses)
    print(f"decision        : {decision.decision}")
    print(f"route           : {decision.route}")
    print(f"eligible amount : {decision.eligible_amount_eur}")
    print(f"confidence      : {decision.confidence}")
    print(f"explanation     : {decision.explanation}")

    rule("STEP 9  Citation validator checks every cited id")
    report = validate_citations(decision.citations, contract_result.clauses, draft)
    for check in report.checks:
        mark = "accepted" if check.accepted else "REJECTED"
        print(f"{check.clause_id:<30} {mark}  {check.detail}")

    rule("STEP 10  The output a judge sees")
    final = run_claim(CLAIMS, claim_id=claim_id)
    print(json.dumps(final.decision.as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
