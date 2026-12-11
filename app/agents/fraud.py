"""Fraud aggregator: a weighted list of named signals, nothing more.

Every signal has a fixed weight, a plain-language name and the evidence rows that
produced it. The score is the capped sum of the weights, so a judge can add it up
by hand. Two rules are deliberate:

- a missing document is never a fraud signal, because ``C-03`` says missing
  evidence is not fraud;
- the score is a risk indicator. It never proves fraud, and the arbiter is
  forbidden from calling it proof.

Weights are named constants so a review can argue with them instead of guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import EvidenceStore, FraudAssessment
from .consistency import AuditResult, Finding

# Signal weights, each one documented in DECISIONS.md.
WEIGHT_AMOUNT_MISMATCH = 0.35
WEIGHT_ESTIMATE_PREDATES_INCIDENT = 0.30
WEIGHT_INCIDENT_OUTSIDE_POLICY = 0.15
WEIGHT_DAMAGE_ZONE_MISMATCH = 0.15

# Signal code -> weight. Gaps are absent on purpose: they are not fraud signals.
SIGNAL_WEIGHTS: dict[str, float] = {
    "amount_mismatch": WEIGHT_AMOUNT_MISMATCH,
    "estimate_predates_incident": WEIGHT_ESTIMATE_PREDATES_INCIDENT,
    "incident_outside_policy_window": WEIGHT_INCIDENT_OUTSIDE_POLICY,
    "damage_zone_mismatch": WEIGHT_DAMAGE_ZONE_MISMATCH,
}

LOW_MAX = 0.30
MEDIUM_MAX = 0.60

LEVEL_LOW = "low"
LEVEL_MEDIUM = "medium"
LEVEL_HIGH = "high"
LEVEL_UNKNOWN = "unknown"

DISCLAIMER = "Un score de fraude est un signal de risque, pas une preuve de fraude."


@dataclass(frozen=True)
class Signal:
    code: str
    weight: float
    message: str
    evidence_ids: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "weight": self.weight,
            "message": self.message,
            "evidence_ids": list(self.evidence_ids),
        }


@dataclass
class FraudResult:
    assessment: FraudAssessment
    signals: list[Signal] = field(default_factory=list)
    level: str = LEVEL_LOW
    assessable: bool = True
    disclaimer: str = DISCLAIMER


def serious_comparisons(assessment: dict) -> list:
    from ..reasoning_policy import load_thresholds

    cut_off = load_thresholds().critical_contradiction
    return [row for row in assessment.get("comparisons", [])
            if row["status"] == "assessed" and row["contradiction_score"] >= cut_off]


def from_comparisons(assessment: dict) -> FraudResult:
    """Adapt the numerical FA result for local routing and report presentation."""
    mean = assessment.get("risk_score")
    serious = serious_comparisons(assessment)
    level = LEVEL_UNKNOWN if mean is None else LEVEL_HIGH if serious else LEVEL_LOW
    messages = [
        f"Evidence pair {', '.join(row['evidence_ids'])} scored {row['contradiction_score']:.2f} for contradiction."
        for row in serious
    ]
    return FraudResult(assessment=FraudAssessment(score=mean, signals=messages), level=level,
                       assessable=mean is not None)


def _coverage_resolved_by_exclusion(store: EvidenceStore) -> bool:
    """True when a clause already settles coverage without judging amounts."""
    incident = ""
    for evidence in store.evidences:
        if evidence.evidence_id == "ev-form-incident-type":
            value = evidence.attributes.get("incident_type")
            incident = value.lower() if isinstance(value, str) else ""
    if incident not in {"mechanical_failure", "mechanical", "panne"}:
        return False

    for evidence in store.evidences:
        if evidence.source_type.value != "contract":
            continue
        if evidence.attributes.get("clause_id") == "C-02":
            return True
    return False


def assess(store: EvidenceStore, audit: AuditResult) -> FraudResult:
    excluded = _coverage_resolved_by_exclusion(store)

    # When a clause already excludes the event there is no payout to protect, so
    # the financial contradictions are kept as consistency issues but they do not
    # raise a fraud score. Identifying a mechanical failure is not an accusation.
    if excluded:
        return FraudResult(
            assessment=FraudAssessment(
                score=0.0,
                signals=[
                    "Dossier déjà exclu par la clause C-02 : aucun enjeu financier.",
                    DISCLAIMER,
                ],
            ),
            signals=[],
            level=LEVEL_LOW,
            assessable=True,
            disclaimer=DISCLAIMER,
        )

    signals = [
        Signal(
            code=finding.code,
            weight=SIGNAL_WEIGHTS[finding.code],
            message=finding.message,
            evidence_ids=finding.evidence_ids,
        )
        for finding in audit.contradictions
        if finding.code in SIGNAL_WEIGHTS
    ]

    score = min(1.0, round(sum(item.weight for item in signals), 4))

    # Can this dossier be judged for fraud at all? Cross-checking amounts needs a
    # financial document. Without one, and while coverage is still open, the honest
    # answer is "unknown", not "low".
    has_document = any(
        evidence.source_type.value == "pdf" for evidence in store.evidences
    )
    assessable = has_document

    if not assessable:
        level = LEVEL_UNKNOWN
    elif score >= MEDIUM_MAX:
        level = LEVEL_HIGH
    elif score >= LOW_MAX:
        level = LEVEL_MEDIUM
    else:
        level = LEVEL_LOW

    messages = [item.message for item in signals]
    messages.append(DISCLAIMER)

    return FraudResult(
        assessment=FraudAssessment(score=score, signals=messages),
        signals=signals,
        level=level,
        assessable=assessable,
        disclaimer=DISCLAIMER,
    )


def describe(finding: Finding) -> str:
    """One line per signal for a console table."""
    weight = SIGNAL_WEIGHTS.get(finding.code, 0.0)
    return f"{finding.code:<32} +{weight:.2f}  {finding.message}"
