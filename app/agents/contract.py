"""Contract agent: retrieve clauses and write them as evidence.

The agent does not decide coverage. It retrieves candidate clauses for the claim
facts, stores each candidate with its retrieval trail, and returns the ranked
ids so the decision layer can cite them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..contracts import (
    Clause,
    Retrieval,
    Topic,
    build_topics,
    load_clauses,
    retrieve,
)
from ..models import Claim, Evidence, ResolvedPolicy, SourceType


@dataclass
class ContractResult:
    evidences: list[Evidence] = field(default_factory=list)
    retrievals: list[Retrieval] = field(default_factory=list)
    clauses: dict[str, Clause] = field(default_factory=dict)
    topics: tuple[Topic, ...] = ()
    issues: list[str] = field(default_factory=list)


def default_policy_document(repo_root: Path | None = None) -> Path:
    root = repo_root or Path(__file__).resolve().parents[2]
    return root / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"


def extract(
    claim: Claim,
    policy: ResolvedPolicy | None,
    *,
    has_image: bool,
    has_document: bool,
    inconsistent: bool = False,
    has_evidence_gap: bool = False,
    policy_document: Path | None = None,
) -> ContractResult:
    result = ContractResult()

    path = policy_document or default_policy_document()
    try:
        clauses = load_clauses(path)
    except Exception as exc:  # noqa: BLE001 - surfaced as an issue, not a crash
        result.issues.append(f"extraction_failed : clauses du contrat indisponibles ({exc})")
        return result

    result.clauses = clauses
    result.topics = build_topics(
        incident_type=claim.incident.type,
        description=claim.incident.description,
        coverage=policy.coverage if policy is not None else [],
        has_image=has_image,
        has_document=has_document,
        inconsistent=inconsistent,
        has_evidence_gap=has_evidence_gap,
        declared_amount_eur=claim.incident.estimated_amount_eur,
    )

    result.retrievals = retrieve(clauses, result.topics)
    if not result.retrievals:
        result.issues.append(
            "extraction_failed : aucune clause de la police ne correspond aux faits déclarés"
        )
        return result

    for retrieval in result.retrievals:
        clause = retrieval.clause
        trail = "; ".join(retrieval.reasons) or "no stated reason"
        result.evidences.append(
            Evidence(
                evidence_id=f"ev-contract-{clause.clause_id.lower()}",
                source_type=SourceType.CONTRACT,
                source_ref=f"{path.name}#{clause.clause_id}",
                claim=f"{clause.clause_id} - {clause.title}: {clause.text}",
                confidence=retrieval.score,
                attributes={
                    "clause_id": clause.clause_id,
                    "clause_title": clause.title,
                    "matched_terms": list(retrieval.matched_terms),
                    "retrieval_reasons": list(retrieval.reasons),
                    "retrieval_score": retrieval.score,
                    "why": trail,
                },
            )
        )

    return result
