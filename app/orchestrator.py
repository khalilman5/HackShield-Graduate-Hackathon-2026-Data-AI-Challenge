"""Deterministic coordinator for the VeriClaim pipeline.

The coordinator is code, as ``ARCHITECTURE.md`` requires. The order of the steps,
the retries and the error states are fixed here; no model picks them.

Web uploads assemble an EvidenceStore, run local CR and FA, validate the
results, and make a deterministic decision.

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
from .contracts import ClauseRegistryError, load_clauses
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
    local_reasoning: bool = False
    review_reason: str | None = None


def run_claim(
    claim_path: Path,
    policies_path: Path | None = None,
    claim_id: str | None = None,
    policy_document: Path | None = None,
    citations: list[str] | None = None,
    *,
    local_reasoning: bool = False,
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

    reasoning, reasoning_error = {}, None
    audit_findings = []
    review_reason = None

    if local_reasoning:
        from .groq_reasoning import analyze

        source = policy_document or contract.default_policy_document()
        stage_errors = []
        try:
            clauses = load_clauses(source)
        except ClauseRegistryError as error:
            clauses = {}
            stage_errors.append({"code": "CONTRACT_UNAVAILABLE", "detail": str(error)})
        reasoning, reasoning_error = analyze(draft, clauses, stage_errors=stage_errors)
        _add_contract_evidence(draft, clauses, source)
        decision = _present_local_decision(draft, reasoning, clauses)
        if reasoning_error:
            issues.append(f"reasoning_failed: {reasoning_error}")
        review_reason = decision.explanation if decision.needs_human_review else None
    else:
        # The historical example/evaluation path is kept as a reference baseline.
        audit = consistency.audit(draft)
        contract_result = contract.extract(
            claim, policy, has_image=has_image, has_document=has_document,
            inconsistent=audit.consistency.status.value == "inconsistent",
            has_evidence_gap=bool(audit.gaps), policy_document=policy_document,
        )
        clauses = contract_result.clauses
        draft.evidences.extend(contract_result.evidences)
        issues.extend(contract_result.issues)
        fraud_result = fraud.assess(draft, audit)
        draft.fraud = fraud_result.assessment
        draft.consistency = audit.consistency
        decision = arbiter.decide(draft, audit, fraud_result, clauses)
        audit_findings = audit.findings

    # The arbiter's own citation check is authoritative; run with --cite to test
    # an injected, invalid citation and watch the output be rejected.
    if citations is not None:
        injected = validate_citations(citations, clauses, draft)
        decision.citation_report = injected
        decision.citations = injected.accepted_ids
        if not injected.valid:
            decision.decision = arbiter.ROUTE_HUMAN if local_reasoning else arbiter.DECISION_UNDETERMINED
            decision.route = arbiter.ROUTE_HUMAN
            decision.needs_human_review = True
            decision.eligible_amount_eur = None
            decision.amounts.pop("eligible_eur", None)
            if local_reasoning:
                audit_section = reasoning["consistency"]
                audit_section["analysis_valid"] = False
                audit_section["validation_errors"].append({"code": "INJECTED_CITATIONS_INVALID"})
                final = reasoning["final_decision"]
                final.update(decision="human_review", analysis_valid=False, compensation=None,
                             reason_codes=["INVALID_ANALYSIS"], evidence_ids=[], clause_ids=[],
                             required_actions=["Remove the invalid citations and retry."])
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
        audit_findings=audit_findings,
        reasoning=reasoning,
        reasoning_error=reasoning_error,
        local_reasoning=local_reasoning,
        review_reason=review_reason,
    )


def _add_contract_evidence(store, clauses, source):
    """Keep canonical policy passages available for report references."""
    known = {row.evidence_id for row in store.evidences}
    for clause in clauses.values():
        identifier = f"ev-contract-{clause.clause_id.lower()}"
        if identifier not in known:
            store.evidences.append(Evidence(
                evidence_id=identifier, source_type=SourceType.CONTRACT,
                source_ref=f"{source.name}#{clause.clause_id}",
                claim=f"{clause.clause_id} - {clause.title}: {clause.text}",
                confidence=1.0,
                attributes={"clause_id": clause.clause_id, "clause_title": clause.title},
            ))


def _present_local_decision(store, reasoning, clauses):
    from .groq_reasoning import BLIND_ARBITER, _component

    final = reasoning["final_decision"]
    audit = reasoning["consistency"]
    outcome = final["decision"]
    route = outcome if outcome in {arbiter.ROUTE_HUMAN, arbiter.ROUTE_FRAUD} else arbiter.ROUTE_AUTOMATIC
    report = validate_citations(final["evidence_ids"] + final["clause_ids"], clauses, store)
    compensation = final["compensation"]
    signals = [
        f"Evidence pair {', '.join(row['evidence_ids'])} scored {row['contradiction_score']:.2f} for contradiction."
        for row in audit["critical_contradictions"]
    ]
    risk = final["risk_score"]
    level = fraud.LEVEL_HIGH if route == arbiter.ROUTE_FRAUD or signals else fraud.LEVEL_UNKNOWN if risk is None else fraud.LEVEL_LOW
    store.fraud = FraudAssessment(score=risk, signals=signals)
    store.consistency = Consistency(status="consistent" if audit["analysis_valid"] else "ambiguous", issues=[
        error["code"] for error in audit["validation_errors"]
    ])
    return Decision(
        claim_id=store.claim_id, decision=outcome, route=route, fraud_score=risk, fraud_signals=signals, fraud_level=level,
        eligible_amount_eur=compensation["final_amount"] if compensation is not None else None,
        citations=report.accepted_ids, confidence=None, needs_human_review=route != arbiter.ROUTE_AUTOMATIC,
        explanation=_component(BLIND_ARBITER)["explain"](final), citation_report=report,
        amounts={key: compensation[field] for key, field in (
            ("estimate_eur", "repair_amount"), ("deductible_eur", "deductible"), ("eligible_eur", "final_amount"),
        ) if compensation is not None and compensation[field] is not None},
        evidence_gaps=[item["code"] for item in audit["missing_essential_evidence"]],
    )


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
                    **({"limit_eur": policy.limit_eur} if policy.limit_eur is not None else {}),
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
