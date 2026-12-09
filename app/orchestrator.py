"""Deterministic coordinator for the VeriClaim extraction pipeline.

The coordinator is code, as ARCHITECTURE.md requires. Agents only transform
inputs into evidence; they never decide which control step runs next.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .agents import contract, document, form, image
from .citations import CitationReport, validate_citations
from .loader import load_claims, load_policies, resolve_policy
from .models import (
    Consistency,
    ConsistencyStatus,
    Evidence,
    EvidenceStore,
    FraudAssessment,
    SourceType,
)
from .validation import ClaimInputError, ValidationResult, validate_claim


@dataclass
class PipelineResult:
    store: EvidenceStore
    validation: ValidationResult
    issues: list[str] = field(default_factory=list)
    citations: CitationReport = field(default_factory=CitationReport)


def run_claim(
    claim_path: Path,
    policies_path: Path | None = None,
    claim_id: str | None = None,
    policy_document: Path | None = None,
    citations: list[str] | None = None,
) -> PipelineResult:
    """Run the extraction pipeline on one claim from a JSON file."""
    claim_path = Path(claim_path).resolve()
    claims = load_claims(claim_path)

    if claim_id is not None:
        selected = [claim for claim in claims if claim.claim_id == claim_id]
        if not selected:
            available = ", ".join(claim.claim_id for claim in claims)
            raise ValueError(
                f"claim_id {claim_id!r} not found; available: {available}"
            )
        claim = selected[0]
    elif len(claims) == 1:
        claim = claims[0]
    else:
        available = ", ".join(claim.claim_id for claim in claims)
        raise ValueError(
            "file contains multiple claims; pass claim_id. "
            f"Available: {available}"
        )

    policies_file = (
        Path(policies_path).resolve()
        if policies_path is not None
        else _default_policies_path(claim_path)
    )
    policy = resolve_policy(claim, load_policies(policies_file))
    validation = validate_claim(claim, claim_path, policy)
    if not validation.ok:
        raise ClaimInputError(validation.errors)

    form_evidences = form.extract(claim, policy)
    document_result = document.extract(validation.attachments)
    image_result = image.extract(validation.attachments)

    has_image = any(item.type == "image" for item in validation.attachments)
    has_document = any(item.type in {"pdf", "document"} for item in validation.attachments)

    contract_result = contract.extract(
        claim,
        policy,
        has_image=has_image,
        has_document=has_document,
        inconsistent=False,
        policy_document=policy_document,
    )

    evidences: list[Evidence] = [
        *form_evidences,
        *document_result.evidences,
        *image_result.evidences,
        *contract_result.evidences,
    ]
    consistency_status, consistency_issues = _consistency(evidences)

    store = EvidenceStore(
        claim_id=claim.claim_id,
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=Consistency(
            status=consistency_status,
            issues=consistency_issues,
        ),
    )

    cited = citations if citations is not None else [
        item.clause_id for item in contract_result.retrievals
    ]
    citation_report = validate_citations(cited, contract_result.clauses, store)

    return PipelineResult(
        store=store,
        validation=validation,
        issues=[
            *document_result.issues,
            *image_result.issues,
            *contract_result.issues,
        ],
        citations=citation_report,
    )


def _default_policies_path(claim_path: Path) -> Path | None:
    sibling = claim_path.parent / "policies.json"
    if sibling.exists():
        return sibling

    repo_root = Path(__file__).resolve().parents[1]
    fallback = repo_root / "data" / "synthetic-dataset" / "policies.json"
    return fallback if fallback.exists() else None


def _consistency(evidences: list[Evidence]) -> tuple[ConsistencyStatus, list[str]]:
    has_form = any(item.source_type == SourceType.FORM for item in evidences)
    has_image = any(item.source_type == SourceType.IMAGE for item in evidences)
    has_document = any(item.source_type == SourceType.PDF for item in evidences)

    issues: list[str] = []
    if not has_form:
        issues.append("Form evidence is missing.")
    if not has_image:
        issues.append("No usable image evidence.")
    if not has_document:
        issues.append("No usable repair document evidence.")

    if issues:
        return ConsistencyStatus.AMBIGUOUS, issues
    return ConsistencyStatus.CONSISTENT, []
