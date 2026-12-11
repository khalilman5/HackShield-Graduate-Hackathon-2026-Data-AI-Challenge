"""Consistency auditor: cross-check the evidence, never the raw files.

The auditor reads the EvidenceStore only. Every check compares two stored facts,
so a contradiction can always be shown as "these two evidence rows disagree".
A missing document is a gap, not a contradiction: ``ARCHITECTURE.md`` separates
``extraction_failed`` from ``inconsistent``, and ``C-03`` says missing evidence
requires human review, not a fraud verdict.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..models import Consistency, ConsistencyStatus, EvidenceStore

# A declared amount above the estimate by more than this ratio is a material
# contradiction. Chosen to absorb ordinary variation between an initial estimate
# and the itemised quote, and documented in DECISIONS.md.
AMOUNT_MISMATCH_RATIO = 1.25
AMOUNT_MISMATCH_FLOOR_EUR = 250.0

INCONSISTENT = "inconsistent"
AMBIGUOUS = "ambiguous"
GAP = "gap"
COVERAGE = "coverage"


@dataclass(frozen=True)
class Finding:
    code: str
    kind: str
    severity: str
    message: str
    evidence_ids: tuple[str, ...]

    def as_signal(self) -> str:
        return self.message


@dataclass
class AuditResult:
    consistency: Consistency
    findings: list[Finding]

    @property
    def contradictions(self) -> list[Finding]:
        return [item for item in self.findings if item.kind == INCONSISTENT]

    @property
    def gaps(self) -> list[Finding]:
        return [item for item in self.findings if item.kind == GAP]


def _first(store: EvidenceStore, evidence_id: str):
    for evidence in store.evidences:
        if evidence.evidence_id == evidence_id:
            return evidence
    return None


def _by_source(store: EvidenceStore, source_type: str) -> list:
    return [
        evidence
        for evidence in store.evidences
        if evidence.source_type.value == source_type
    ]


def _incident_evidence(store: EvidenceStore):
    """Prefer the claimant's declared date, fall back to the document's date."""
    return _first(store, "ev-form-incident-date") or _first(
        store, "ev-pdf-accident-date"
    )


def _incident_date(store: EvidenceStore) -> date | None:
    evidence = _incident_evidence(store)
    if evidence is None:
        return None
    raw = evidence.attributes.get("incident_date")
    return _parse_date(raw)


def _parse_date(raw) -> date | None:
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _estimate_amount(store: EvidenceStore) -> tuple[float | None, str | None]:
    evidence = _first(store, "ev-pdf-estimate-amount")
    if evidence is None:
        return None, None
    value = evidence.attributes.get("amount_eur")
    if not isinstance(value, (int, float)):
        return None, evidence.evidence_id
    return float(value), evidence.evidence_id


def _declared_amount(store: EvidenceStore) -> tuple[float | None, str | None]:
    evidence = _first(store, "ev-form-declared-amount")
    if evidence is None:
        return None, None
    value = evidence.attributes.get("declared_amount_eur")
    if not isinstance(value, (int, float)):
        return None, evidence.evidence_id
    return float(value), evidence.evidence_id


def _estimate_date(store: EvidenceStore) -> tuple[date | None, str | None]:
    evidence = _first(store, "ev-pdf-estimate-date")
    if evidence is None:
        return None, None
    return _parse_date(evidence.attributes.get("estimate_date")), evidence.evidence_id


def _policy_block(store: EvidenceStore) -> dict:
    evidence = _first(store, "ev-form-policy")
    return evidence.attributes if evidence is not None else {}


def audit(store: EvidenceStore) -> AuditResult:
    """Run every cross-check that can be decided from the store alone."""
    findings: list[Finding] = []

    incident = _incident_date(store)
    incident_evidence = _incident_evidence(store)
    declared, declared_id = _declared_amount(store)
    estimate, estimate_id = _estimate_amount(store)
    estimate_date, estimate_date_id = _estimate_date(store)

    # 1. Declared amount versus the repair estimate.
    if declared is not None and estimate is not None:
        exceed = declared - estimate
        if exceed >= AMOUNT_MISMATCH_FLOOR_EUR and (
            declared > estimate * AMOUNT_MISMATCH_RATIO
        ):
            ratio = declared / estimate if estimate else float("inf")
            findings.append(
                Finding(
                    code="amount_mismatch",
                    kind=INCONSISTENT,
                    severity="high",
                    message=(
                        "Le montant déclaré ({:.0f} EUR) est {:.1f} fois le devis "
                        "({:.0f} EUR) : contradiction matérielle."
                    ).format(declared, ratio, estimate),
                    evidence_ids=tuple(
                        item for item in (declared_id, estimate_id) if item
                    ),
                )
            )

    # 2. An estimate dated before the incident it is supposed to price.
    if incident is not None and estimate_date is not None:
        if estimate_date < incident:
            days = (incident - estimate_date).days
            incident_evidence = _incident_evidence(store)
            findings.append(
                Finding(
                    code="estimate_predates_incident",
                    kind=INCONSISTENT,
                    severity="high",
                    message=(
                        "Le devis est daté du {} soit {} jour(s) avant le sinistre "
                        "du {} : chronologie impossible."
                    ).format(estimate_date.isoformat(), days, incident.isoformat()),
                    evidence_ids=tuple(
                        item
                        for item in (
                            estimate_date_id,
                            incident_evidence.evidence_id if incident_evidence else None,
                        )
                        if item
                    ),
                )
            )

    # 3. Incident outside the policy period. This is a coverage gap, not fraud:
    #    an expired policy is an administrative answer, not an accusation.
    policy = _policy_block(store)
    start = _parse_date(policy.get("effective_from"))
    end = _parse_date(policy.get("effective_to"))
    if incident is not None and (start or end):
        outside = (start is not None and incident < start) or (
            end is not None and incident > end
        )
        if outside:
            findings.append(
                Finding(
                    code="incident_outside_policy_window",
                    kind=COVERAGE,
                    severity="high",
                    message=(
                        "Le sinistre du {} sort de la période de couverture "
                        "({} - {})."
                    ).format(
                        incident.isoformat(),
                        start.isoformat() if start else "?",
                        end.isoformat() if end else "?",
                    ),
                    evidence_ids=tuple(
                        item
                        for item in (
                            incident_evidence.evidence_id if incident_evidence else None,
                            "ev-form-policy",
                        )
                        if item
                    ),
                )
            )

    # 4. Damage zone disagreement between the estimate and the photos.
    estimate_zone = None
    zone_evidence = _first(store, "ev-pdf-estimate-zone")
    if zone_evidence is not None:
        estimate_zone = zone_evidence.attributes.get("zone")
    if isinstance(estimate_zone, str) and estimate_zone.strip():
        damaged = [
            evidence
            for evidence in _by_source(store, "image")
            if evidence.attributes.get("finding") == "damage"
        ]
        if damaged and not _zone_agrees(estimate_zone, damaged):
            findings.append(
                Finding(
                    code="damage_zone_mismatch",
                    kind=INCONSISTENT,
                    severity="medium",
                    message=(
                        "La zone du devis ({}) ne correspond à aucune zone "
                        "endommagée sur les photos."
                    ).format(estimate_zone),
                    evidence_ids=tuple(
                        [zone_evidence.evidence_id]
                        + [item.evidence_id for item in damaged]
                    ),
                )
            )

    # 5. Evidence gaps. These are not contradictions.
    has_document = bool(_by_source(store, "pdf"))
    has_damage_image = any(
        evidence.attributes.get("finding") == "damage"
        for evidence in _by_source(store, "image")
    )
    has_estimate = _first(store, "ev-pdf-estimate-amount") is not None
    if not has_document:
        findings.append(
            Finding(
                code="missing_repair_document",
                kind=GAP,
                severity="medium",
                message=(
                    "Aucun devis ou document de réparation exploitable : preuve "
                    "raisonnable insuffisante (C-03)."
                ),
                evidence_ids=(),
            )
        )
    elif not has_estimate:
        findings.append(
            Finding(
                code="missing_estimate_amount",
                kind=GAP,
                severity="medium",
                message=(
                    "Un document est présent mais aucun montant de réparation n'en "
                    "est extrait : le montant éligible reste à établir (C-03)."
                ),
                evidence_ids=(),
            )
        )
    estimate_identifies_damage = estimate_date is not None and isinstance(estimate_zone, str) and bool(estimate_zone.strip())
    if has_estimate and not has_damage_image and not estimate_identifies_damage:
        findings.append(
            Finding(
                code="missing_damage_evidence",
                kind=GAP,
                severity="low",
                message=(
                    "Le devis doit préciser la date et la zone endommagée "
                    "en l'absence d'une photo exploitable (C-03)."
                ),
                evidence_ids=(),
            )
        )

    contradictions = [item for item in findings if item.kind == INCONSISTENT]
    if contradictions:
        status = ConsistencyStatus.INCONSISTENT
    elif [item for item in findings if item.kind == GAP]:
        status = ConsistencyStatus.AMBIGUOUS
    else:
        status = ConsistencyStatus.CONSISTENT

    return AuditResult(
        consistency=Consistency(
            status=status,
            issues=[item.message for item in findings],
        ),
        findings=findings,
    )


# Body parts and sides that appear in the synthetic damage illustrations.
_PARTS = ("portiere", "aile", "pare-chocs", "pare chocs", "carrosserie", "capot")
_SIDES = ("avant", "arriere", "gauche", "droite", "central")


def parse_zones(value: str) -> set[tuple[str, frozenset[str]]]:
    """Turn free text into (part, sides) pairs.

    ``"aile avant gauche et portiere avant gauche"`` yields two zones. Comparing
    parts as well as sides stops ``portiere arriere droite`` from matching
    ``aile avant droite`` just because both say *droite*.
    """
    from ..contracts import fold

    text = fold(value).replace("pare chocs", "pare-chocs")
    zones: set[tuple[str, frozenset[str]]] = set()
    tokens = text.replace(",", " ").replace(" et ", " ").split()

    current_part: str | None = None
    current_sides: list[str] = []

    def flush() -> None:
        if current_part is not None:
            zones.add(
                (
                    current_part,
                    frozenset(current_sides) if current_sides else frozenset({"unspecified"}),
                )
            )

    for token in tokens:
        part = next((item for item in _PARTS if token == item), None)
        if part is not None:
            flush()
            current_part = part
            current_sides = []
            continue
        if token in _SIDES:
            current_sides.append(token)

    flush()
    return zones


def _zone_agrees(estimate_zone: str, damaged: list) -> bool:
    wanted = parse_zones(estimate_zone)
    if not wanted:
        return True

    comparable = False
    for evidence in damaged:
        zone = evidence.attributes.get("zone")
        if not isinstance(zone, str):
            continue
        parsed = parse_zones(zone)
        if parsed:
            comparable = True
        for part, sides in parsed:
            for wanted_part, wanted_sides in wanted:
                if part != wanted_part:
                    continue
                if sides & wanted_sides or "unspecified" in sides | wanted_sides:
                    return True

    # A damage-type detector such as YOLO does not name the body panel. With no
    # photo zone to compare, the two facts are not in conflict; they are simply
    # not comparable, and the gap belongs in the evidence notes, not in fraud.
    return not comparable
