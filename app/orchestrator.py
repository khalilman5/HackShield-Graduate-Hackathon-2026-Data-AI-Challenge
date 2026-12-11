"""Deterministic coordinator for the VeriClaim pipeline.

The coordinator is code, as ``ARCHITECTURE.md`` requires. The order of the steps,
the retries and the error states are fixed here; no model picks them.

Web uploads assemble an EvidenceStore, retrieve shared contract clauses, run
Groq coverage and fraud analyses, and audit both before final arbitration.

Two boundaries are enforced by construction:

- specialists only ever see their own attachments;
- the arbiter only ever receives an ``EvidenceStore`` value, never a path.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .agents import (
    arbiter,
    audio,
    consistency,
    contract,
    fraud,
    text,
)
from .agents.arbiter import Decision
from .citations import CitationReport, validate_citations
from .loader import load_claims, load_policies, resolve_policy
from EvidenceStore.evidence_store import assemble_evidence_store

from .models import Claim, Consistency, FraudAssessment, ResolvedPolicy, SourceType, Evidence, EvidenceStore
from .readers import image_reader, pdf_reader
from .validation import ClaimInputError, ValidationResult, validate_claim

ERROR_INVALID_INPUT = "invalid_input"
ERROR_EXTRACTION_FAILED = "extraction_failed"
ERROR_CITATION_INVALID = "citation_invalid"
ERROR_NEEDS_HUMAN_REVIEW = "needs_human_review"


@dataclass
class PipelineResult:
    store: EvidenceStore
    validation: ValidationResult
    decision: Decision
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error_states: list[str] = field(default_factory=list)
    citations: CitationReport = field(default_factory=CitationReport)
    readers: dict[str, str] = field(default_factory=dict)
    elapsed_ms: float = 0.0
    audit_findings: list = field(default_factory=list)
    reasoning: dict = field(default_factory=dict)
    reasoning_error: str | None = None
    groq_reasoning: bool = False
    review_reason: str | None = None


def run_claim(
    claim_path: Path,
    policies_path: Path | None = None,
    claim_id: str | None = None,
    policy_document: Path | None = None,
    citations: list[str] | None = None,
    *,
    groq_reasoning: bool = False,
) -> PipelineResult:
    """Run the full pipeline on one claim from a JSON file."""
    started = time.perf_counter()
    claim_path = Path(claim_path).resolve()
    claims = load_claims(claim_path)

    if claim_id is not None:
        selected = [claim for claim in claims if claim.claim_id == claim_id]
        if not selected:
            available = ", ".join(claim.claim_id for claim in claims)
            raise ValueError(f"claim_id {claim_id!r} not found; available: {available}")
        claim = selected[0]
    elif len(claims) == 1:
        claim = claims[0]
    else:
        available = ", ".join(claim.claim_id for claim in claims)
        raise ValueError(
            f"file contains multiple claims; pass claim_id. Available: {available}"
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

    # --- Step 1: specialists. Each one only sees its own attachments. ---
    form_evidences = form_to_evidence(claim, policy)
    text_result = text.extract(validation.attachments, statement=claim.incident.description)
    pdf_only = [item for item in validation.attachments if item.path.suffix.lower() == ".pdf"]
    image_only = [item for item in validation.attachments if item.type == "image"]

    # PDFs go through the real reader: text layer, OCR when scanned, and the
    # language model when configured. The SVG illustrations keep their own reader;
    # photographs go to the trained detector.
    document_result = pdf_reader.extract(pdf_only)
    image_result = image_reader.extract(image_only)
    audio_result = audio.extract(validation.attachments)

    has_image = any(item.type == "image" for item in validation.attachments)
    has_document = any(item.type in {"pdf", "document"} for item in validation.attachments)

    evidences: list[Evidence] = [
        *form_evidences,
        *text_result.evidences,
        *document_result.evidences,
        *image_result.evidences,
        *audio_result.evidences,
    ]
    # The contract agent can produce the same clause id twice; the store is keyed
    # by evidence id, so keep the first row and never emit a duplicate.
    evidences = _dedupe(evidences)
    issues = [
        *text_result.issues,
        *document_result.issues,
        *image_result.issues,
        *audio_result.issues,
    ]

    # --- Step 2: the store is the only channel from here on. ---
    draft = assemble_evidence_store(claim.claim_id, evidences)

    audit = consistency.audit(draft)

    # --- Step 3: contract reasoner, now that contradictions are known. ---
    contract_result = contract.extract(
        claim,
        policy,
        has_image=has_image,
        has_document=has_document,
        inconsistent=audit.consistency.status.value == "inconsistent",
        has_evidence_gap=bool(audit.gaps),
        policy_document=policy_document,
    )
    reasoning, reasoning_error = {}, None
    if groq_reasoning:
        from .groq_reasoning import analyze

        reasoning, reasoning_error = analyze(draft)
        if reasoning_error:
            issues.append(f"reasoning_failed: {reasoning_error}")

    draft.evidences.extend(contract_result.evidences)
    issues.extend(contract_result.issues)

    # --- Step 4: fraud aggregator over the audited store. ---
    if groq_reasoning:
        model_fraud = reasoning.get("fraud", {})
        status = model_fraud.get("status")
        fraud_result = fraud.FraudResult(
            assessment=FraudAssessment(score=model_fraud.get("score", 0), signals=model_fraud.get("signals", [])),
            level={"no_indicators_found": fraud.LEVEL_LOW, "suspicious": fraud.LEVEL_HIGH}.get(status, fraud.LEVEL_UNKNOWN),
        )
    else:
        fraud_result = fraud.assess(draft, audit)
    draft.fraud = fraud_result.assessment
    draft.consistency = audit.consistency

    # --- Step 5: blind arbiter. It receives the store and clauses only. ---
    decision = arbiter.decide(draft, audit, fraud_result, contract_result.clauses)
    review_reason = None
    if groq_reasoning:
        _add_reasoning_clauses(draft, reasoning, contract_result.clauses, policy_document)
        review_reason = apply_reasoning_review(decision, reasoning, reasoning_error, draft, contract_result.clauses)
        if "consistency" in reasoning:
            audited = reasoning["consistency"]
            draft.consistency = Consistency(status=audited["status"], issues=audited["issues"])

    # The arbiter's own citation check is authoritative; run with --cite to test
    # an injected, invalid citation and watch the output be rejected.
    if citations is not None:
        injected = validate_citations(citations, contract_result.clauses, draft)
        decision.citation_report = injected
        decision.citations = injected.accepted_ids
        if not injected.valid:
            decision.decision = arbiter.DECISION_UNDETERMINED
            decision.route = arbiter.ROUTE_HUMAN
            decision.needs_human_review = True
            decision.eligible_amount_eur = None
            decision.explanation = (
                f"Citation invalide détectée : {injected.explain()}. La sortie est "
                "rejetée et transmise à une revue humaine plutôt que publiée."
            )

    error_states = _error_states(decision, issues, validation, decision.citation_report)

    readers = _readers(text_result, document_result, image_result, audio_result)

    return PipelineResult(
        store=draft,
        validation=validation,
        decision=decision,
        issues=issues,
        warnings=list(validation.warnings),
        error_states=error_states,
        citations=decision.citation_report,
        readers=readers,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
        audit_findings=audit.findings,
        reasoning=reasoning,
        reasoning_error=reasoning_error,
        groq_reasoning=groq_reasoning,
        review_reason=review_reason,
    )


def _reasoning_clause_ids(reasoning):
    return {
        item["clause_id"]: item.get("contract_clause_id", item["clause_id"])
        for section in ("contract_reasoning", "fraud")
        for item in reasoning.get(section, {}).get("applicable_clauses", [])
    }


def _add_reasoning_clauses(store, reasoning, clauses, policy_document):
    """Store canonical clause evidence for references selected by the Groq stages."""
    source = policy_document or contract.default_policy_document()
    stored_ids = {evidence.evidence_id for evidence in store.evidences}
    for clause_id in dict.fromkeys(_reasoning_clause_ids(reasoning).values()):
        evidence_id = f"ev-contract-{clause_id.lower()}"
        if evidence_id in stored_ids or clause_id not in clauses:
            continue
        clause = clauses[clause_id]
        store.evidences.append(Evidence(
            evidence_id=evidence_id,
            source_type=SourceType.CONTRACT,
            source_ref=f"{source.name}#{clause_id}",
            claim=f"{clause_id} - {clause.title}: {clause.text}",
            confidence=1.0,
            attributes={"clause_id": clause_id, "clause_title": clause.title},
        ))


def apply_reasoning_review(decision, reasoning, error, store, clauses):
    """Require completed and coherent model reasoning for an automatic outcome."""
    audit_status = reasoning.get("consistency", {}).get("status")
    coverage = reasoning.get("contract_reasoning", {}).get("coverage_status")
    fraud_status = reasoning.get("fraud", {}).get("status")
    route = arbiter.ROUTE_HUMAN
    if error:
        reason = "The Groq analysis could not complete. Human review is required."
    elif audit_status != "consistent":
        reason = "The coherence auditor flagged the analyses for human review."
    elif fraud_status == "suspicious":
        reason = "The fraud analysis flagged evidence for investigation. A reviewer will verify it."
        route = arbiter.ROUTE_FRAUD
    elif coverage not in {"covered", "not_covered"} or fraud_status != "no_indicators_found":
        reason = "The model analyses identified questions that require human review."
    elif decision.route == arbiter.ROUTE_AUTOMATIC and coverage != decision.decision:
        reason = "The contract assessment and the policy checks disagree. Human review is required."
    else:
        return None
    decision.decision = arbiter.DECISION_UNDETERMINED
    decision.route = route
    decision.needs_human_review = True
    decision.eligible_amount_eur = None
    decision.amounts.pop("eligible_eur", None)
    decision.explanation = reason
    findings = reasoning.get("consistency", {}).get("findings", [])
    if route == arbiter.ROUTE_FRAUD:
        findings = reasoning.get("fraud", {}).get("indicators", [])
    clause_ids = _reasoning_clause_ids(reasoning)
    refs = [identifier for finding in findings for identifier in finding.get("evidence_ids", [])]
    refs += [clause_ids.get(identifier, identifier) for finding in findings for identifier in finding.get("clause_ids", [])]
    decision.citation_report = validate_citations(refs or ["ev-form-incident-description"], clauses, store)
    decision.citations = decision.citation_report.accepted_ids
    return reason


def _readers(text_result, document_result, image_result, audio_result) -> dict[str, str]:
    """Which backend actually produced each modality's evidence, for display."""
    readers: dict[str, str] = {"form": "rules"}
    if text_result.evidences:
        readers["text"] = text_result.used
    if document_result.evidences or document_result.page_status:
        readers["pdf"] = (
            "ocr+" + document_result.used
            if any(":ocr" in item for item in document_result.page_status)
            else document_result.used
        )
    if image_result.used:
        readers["image"] = ", ".join(
            sorted({item.rsplit(":", 1)[-1] for item in image_result.used})
        )
    if audio_result.evidences:
        source = audio_result.evidences[0].attributes.get("transcript_source", "audio")
        readers["audio"] = "speech_model" if source == "speech_model" else "transcript"
    return readers


def _dedupe(evidences: list[Evidence]) -> list[Evidence]:
    """Keep the first row per evidence id, preserving order."""
    seen: set[str] = set()
    unique: list[Evidence] = []
    for evidence in evidences:
        if evidence.evidence_id in seen:
            continue
        seen.add(evidence.evidence_id)
        unique.append(evidence)
    return unique


def _error_states(
    decision: Decision,
    issues: list[str],
    validation: ValidationResult,
    citations: CitationReport,
) -> list[str]:
    """Names from ARCHITECTURE.md, ordered by how early they stop the dossier."""
    states: list[str] = []
    if not validation.ok:
        states.append(ERROR_INVALID_INPUT)
    if any(issue.startswith("extraction_failed") or issue.startswith("low_quality") for issue in issues):
        states.append(ERROR_EXTRACTION_FAILED)
    if not citations.valid:
        states.append(ERROR_CITATION_INVALID)
    if decision.needs_human_review:
        states.append(ERROR_NEEDS_HUMAN_REVIEW)
    return states


def _default_policies_path(claim_path: Path) -> Path | None:
    sibling = claim_path.parent / "policies.json"
    if sibling.exists():
        return sibling

    repo_root = Path(__file__).resolve().parents[1]
    fallback = repo_root / "data" / "synthetic-dataset" / "policies.json"
    return fallback if fallback.exists() else None


def form_to_json(form_input, output=None):
    """Validate and serialize a form locally, without a model call."""
    claim = form_input if isinstance(form_input, Claim) else Claim.model_validate(form_input)
    data = claim.model_dump(mode="json", exclude_none=True)
    if output is not None:
        import json
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def form_to_evidence(claim: Claim, policy: ResolvedPolicy | None) -> list[Evidence]:
    incident = claim.incident
    evidences: list[Evidence] = [
        Evidence(
            evidence_id="ev-form-incident-date",
            source_type=SourceType.FORM,
            source_ref="claim.json#/incident/date",
            claim=f"La date du sinistre declaree est le {incident.date.isoformat()}.",
            confidence=1.0,
            attributes={"incident_date": incident.date.isoformat()},
        )
    ]

    if incident.type:
        evidences.append(
            Evidence(
                evidence_id="ev-form-incident-type",
                source_type=SourceType.FORM,
                source_ref="claim.json#/incident/type",
                claim=f"Le type de sinistre declare est : {incident.type}.",
                confidence=1.0,
                attributes={"incident_type": incident.type},
            )
        )

    if incident.location:
        evidences.append(
            Evidence(
                evidence_id="ev-form-incident-location",
                source_type=SourceType.FORM,
                source_ref="claim.json#/incident/location",
                claim=f"Le lieu declare du sinistre est : {incident.location}.",
                confidence=1.0,
                attributes={"incident_location": incident.location},
            )
        )

    evidences.append(
        Evidence(
            evidence_id="ev-form-incident-description",
            source_type=SourceType.FORM,
            source_ref="claim.json#/incident/description",
            claim=f"La description declaree est : {incident.description}",
            confidence=1.0,
            attributes={"description": incident.description},
        )
    )

    evidences.append(
        Evidence(
            evidence_id="ev-form-declared-amount",
            source_type=SourceType.FORM,
            source_ref="claim.json#/incident/estimated_amount_eur",
            claim=(
                "Le montant estime declare est de "
                f"{incident.estimated_amount_eur:.0f} EUR."
            ),
            confidence=1.0,
            attributes={"declared_amount_eur": incident.estimated_amount_eur},
        )
    )

    if policy is not None:
        coverage = ", ".join(policy.coverage) if policy.coverage else "non precisee"
        evidences.append(
            Evidence(
                evidence_id="ev-form-policy",
                source_type=SourceType.FORM,
                source_ref="claim.json#/policy",
                claim=(
                    f"Le dossier reference la police {policy.policy_id} "
                    f"(garanties : {coverage})."
                ),
                confidence=1.0,
                attributes={
                    "policy_id": policy.policy_id,
                    "coverage": policy.coverage,
                    "deductible_eur": policy.deductible_eur,
                    "effective_from": (
                        policy.effective_from.isoformat()
                        if policy.effective_from
                        else None
                    ),
                    "effective_to": (
                        policy.effective_to.isoformat() if policy.effective_to else None
                    ),
                },
            )
        )

    return evidences
