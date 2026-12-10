"""Form agent: copy declared fields into the EvidenceStore."""

from __future__ import annotations

from ..models import Claim, Evidence, ResolvedPolicy, SourceType


def extract(claim: Claim, policy: ResolvedPolicy | None) -> list[Evidence]:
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
