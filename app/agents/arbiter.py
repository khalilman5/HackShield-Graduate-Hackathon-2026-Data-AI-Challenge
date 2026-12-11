"""Blind arbiter: the only component that picks a decision.

Its input surface is a single object, the EvidenceStore. It has no path, no file
handle and no access to a claim folder, so `ARCHITECTURE.md` rule 2 holds by
construction rather than by convention: run it with the attachments deleted and
it still decides the same way.

Three outcomes, and only three:

- ``covered`` with an eligible amount,
- ``not_covered`` when a clause excludes the event,
- ``undetermined`` routed to human review or fraud review.

A high fraud score routes to fraud review. It never becomes an accusation, and
no branch here can output "fraud".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..citations import CitationReport, validate_citations
from ..contracts import Clause
from ..models import ConsistencyStatus, EvidenceStore
from .consistency import INCONSISTENT, AuditResult
from .fraud import LEVEL_HIGH, FraudResult

DECISION_COVERED = "covered"
DECISION_NOT_COVERED = "not_covered"
DECISION_UNDETERMINED = "undetermined"

ROUTE_AUTOMATIC = "automatic"
ROUTE_HUMAN = "human_review"
ROUTE_FRAUD = "fraud_review"

# Confidence is a reported number, not a probability learned from data. It is
# built from observable checks so it can be explained line by line.
CONFIDENCE_BASE = 0.55
CONFIDENCE_PER_MODALITY = 0.10
CONFIDENCE_CONSISTENT = 0.10
CONFIDENCE_CITATION_VALID = 0.05
CONFIDENCE_MAX = 0.95


@dataclass
class Decision:
    claim_id: str
    decision: str
    route: str
    fraud_score: float | None
    fraud_signals: list[str]
    fraud_level: str
    eligible_amount_eur: float | None
    citations: list[str]
    confidence: float | None
    needs_human_review: bool
    explanation: str
    citation_report: CitationReport = field(default_factory=CitationReport)
    amounts: dict[str, float] = field(default_factory=dict)
    evidence_gaps: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "decision": self.decision,
            "route": self.route,
            "fraud_score": self.fraud_score,
            "fraud_signals": self.fraud_signals,
            "fraud_risk": self.fraud_level,
            "eligible_amount_eur": self.eligible_amount_eur,
            "citations": self.citations,
            "confidence": self.confidence,
            "needs_human_review": self.needs_human_review,
            "explanation": self.explanation,
            "evidence_gaps": self.evidence_gaps,
        }


def _evidence(store: EvidenceStore, evidence_id: str):
    for item in store.evidences:
        if item.evidence_id == evidence_id:
            return item
    return None


def _clause_ids(store: EvidenceStore) -> set[str]:
    return {
        item.attributes["clause_id"]
        for item in store.evidences
        if item.source_type.value == "contract"
        and isinstance(item.attributes.get("clause_id"), str)
    }


def _evidence_ids(store: EvidenceStore) -> set[str]:
    return {item.evidence_id for item in store.evidences}


def _incident_evidence_id(store: EvidenceStore) -> str:
    if _evidence(store, "ev-form-incident-date") is not None:
        return "ev-form-incident-date"
    if _evidence(store, "ev-pdf-accident-date") is not None:
        return "ev-pdf-accident-date"
    return "ev-form-incident-date"


def _description_evidence_id(store: EvidenceStore) -> str:
    if _evidence(store, "ev-form-incident-description") is not None:
        return "ev-form-incident-description"
    if _evidence(store, "ev-pdf-description") is not None:
        return "ev-pdf-description"
    return "ev-form-incident-description"


def _policy(store: EvidenceStore) -> dict:
    item = _evidence(store, "ev-form-policy")
    return item.attributes if item is not None else {}


def _amount(store: EvidenceStore, evidence_id: str, key: str) -> float | None:
    item = _evidence(store, evidence_id)
    if item is None:
        return None
    value = item.attributes.get(key)
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _modalities(store: EvidenceStore) -> set[str]:
    return {
        item.source_type.value
        for item in store.evidences
        if item.source_type.value in {"form", "image", "pdf"}
    }


def _incident_type(store: EvidenceStore) -> str:
    item = _evidence(store, "ev-form-incident-type")
    if item is None:
        return ""
    value = item.attributes.get("incident_type")
    return value.lower() if isinstance(value, str) else ""


def decide(
    store: EvidenceStore,
    audit: AuditResult,
    fraud: FraudResult,
    clauses: dict[str, Clause],
) -> Decision:
    """Choose one outcome from the store alone."""
    policy = _policy(store)
    coverage = [item.lower() for item in policy.get("coverage") or []]
    deductible = policy.get("deductible_eur")
    deductible = float(deductible) if isinstance(deductible, (int, float)) else 0.0

    estimate = _amount(store, "ev-pdf-estimate-amount", "amount_eur")
    declared = _amount(store, "ev-form-declared-amount", "declared_amount_eur")

    cited: list[str] = []
    explanation = ""
    decision = DECISION_UNDETERMINED
    route = ROUTE_HUMAN
    eligible: float | None = None

    # The exclusion clause only excludes the event it describes. Retrieving C-02
    # for some other reason is not enough: the declared incident must be a
    # mechanical failure.
    excluded = "C-02" in _clause_ids(store) and _incident_type(store) in {
        "mechanical_failure",
        "mechanical",
        "panne",
    }

    outside_window = any(
        finding.code == "incident_outside_policy_window" for finding in audit.findings
    )
    no_collision_cover = "collision_damage" not in coverage

    if excluded:
        decision = DECISION_NOT_COVERED
        route = ROUTE_AUTOMATIC
        cited = ["ev-form-incident-type", "C-02"]
        explanation = (
            "Sinistre déclaré comme panne mécanique sans collision. La clause C-02 "
            "exclut la panne mécanique de la garantie collision_damage, donc le "
            "dossier n'est pas couvert."
        )
    elif outside_window:
        decision = DECISION_NOT_COVERED
        route = ROUTE_AUTOMATIC
        cited = [_incident_evidence_id(store), "ev-form-policy", "C-01"]
        explanation = (
            "La date du sinistre sort de la période de validité de la police. "
            "La clause C-01 ne couvre un dommage collision que si le sinistre "
            "survient pendant la période de couverture. C'est une réponse "
            "administrative, pas un signal de fraude."
        )
    elif no_collision_cover:
        decision = DECISION_NOT_COVERED
        route = ROUTE_AUTOMATIC
        cited = ["ev-form-policy", "C-01"]
        listed = ", ".join(coverage) if coverage else "aucune"
        explanation = (
            f"La police ne couvre pas collision_damage (garanties : {listed}). "
            "La clause C-01 ne s'applique donc pas et le dommage collision n'est "
            "pas couvert."
        )
    elif fraud.level == LEVEL_HIGH or audit.consistency.status == ConsistencyStatus.INCONSISTENT:
        decision = DECISION_UNDETERMINED
        route = ROUTE_FRAUD
        cited = [
            *[
                evidence_id
                for finding in audit.contradictions
                for evidence_id in finding.evidence_ids
            ],
            "C-01",
            "C-04",
        ]
        explanation = (
            "Contradictions matérielles entre le montant déclaré, le devis et la "
            "date du sinistre. La clause C-04 impose une revue fraude. Aucune "
            "accusation n'est portée : ce sont des signaux à vérifier par un humain."
        )
    elif audit.gaps:
        decision = DECISION_UNDETERMINED
        route = ROUTE_HUMAN
        cited = [_description_evidence_id(store), "C-03"]
        missing = "; ".join(item.message for item in audit.gaps)
        explanation = (
            "Pièce essentielle manquante ou inexploitable: "
            f"{missing} La clause C-03 demande une revue humaine. Une preuve "
            "manquante ne prouve pas une fraude."
        )
    elif estimate is not None:
        decision = DECISION_COVERED
        route = ROUTE_AUTOMATIC
        eligible = max(0.0, estimate - deductible)
        cited = [
            _incident_evidence_id(store),
            "ev-pdf-estimate-amount",
            "C-01",
            "C-05",
        ]
        explanation = (
            "Collision couverte par la garantie collision_damage et survenue dans "
            f"la période de couverture. Le montant éligible est le devis de "
            f"{estimate:.0f} EUR moins la franchise de {deductible:.0f} EUR, "
            f"soit {eligible:.0f} EUR."
        )
    else:
        explanation = (
            "Le montant réparable n'est pas établi par une pièce exploitable. "
            "Revue humaine nécessaire."
        )

    # Coverage a human must confirm is never an automatic answer.
    needs_human_review = route != ROUTE_AUTOMATIC

    citations = [item for item in dict.fromkeys(cited) if item]
    report = validate_citations(citations, clauses, store)

    # Missing evidence is not a citation failure; it is a gap the reviewer must
    # see. Keep the decision honest instead of hiding the absent row.
    evidence_gaps = [
        item
        for item in citations
        if item not in clauses and item not in _evidence_ids(store)
    ]

    # A citation that does not resolve is a hard stop, per EVALUATOR_GUIDE.md.
    if not report.valid:
        decision = DECISION_UNDETERMINED
        route = ROUTE_HUMAN
        needs_human_review = True
        eligible = None
        explanation = (
            f"Citation invalide détectée : {report.explain()}. La sortie est "
            "rejetée et transmise à une revue humaine plutôt que publiée."
        )

    confidence = _confidence(store, audit, report)

    amounts: dict[str, float] = {}
    if estimate is not None:
        amounts["estimate_eur"] = estimate
    if declared is not None:
        amounts["declared_eur"] = declared
    if deductible:
        amounts["deductible_eur"] = deductible
    if eligible is not None:
        amounts["eligible_eur"] = eligible

    return Decision(
        claim_id=store.claim_id,
        decision=decision,
        route=route,
        fraud_score=fraud.assessment.score,
        fraud_signals=list(fraud.assessment.signals),
        fraud_level=fraud.level,
        eligible_amount_eur=eligible,
        citations=[item.clause_id for item in report.accepted],
        confidence=confidence,
        needs_human_review=needs_human_review,
        explanation=explanation,
        citation_report=report,
        amounts=amounts,
        evidence_gaps=evidence_gaps,
    )


def _confidence(
    store: EvidenceStore,
    audit: AuditResult,
    report: CitationReport,
) -> float:
    score = CONFIDENCE_BASE
    score += CONFIDENCE_PER_MODALITY * len(_modalities(store))
    if audit.consistency.status == ConsistencyStatus.CONSISTENT:
        score += CONFIDENCE_CONSISTENT
    if report.valid:
        score += CONFIDENCE_CITATION_VALID
    return round(min(CONFIDENCE_MAX, score), 2)
