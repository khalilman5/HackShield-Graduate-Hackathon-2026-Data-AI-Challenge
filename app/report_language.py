"""Localize generated web-report wording without modifying evidence or decisions."""
from copy import deepcopy
import re


def report_display(result, claim):
    statement = claim.get("incident", {}).get("description", "")
    words = set(re.findall(r"[^\W\d_]+", statement.lower()))
    french = len(words & {"je", "ma", "mon", "voiture", "sinistre", "accidenté", "véhicule", "endommagé", "pare", "chocs"})
    english = len(words & {"my", "the", "was", "car", "vehicle", "damaged", "collision", "parking", "bumper"})
    if french > english:
        return {"language": "fr"}
    decision = deepcopy(result.decision.as_dict())
    evidence = deepcopy(result.store.model_dump(mode="json")["evidences"])
    by_id = {item["evidence_id"]: item for item in evidence}
    def attributes(identifier):
        return by_id.get(identifier, {}).get("attributes", {})
    finding_messages = {
        "amount_mismatch": "The declared amount materially exceeds the repair estimate.",
        "estimate_predates_incident": "The repair estimate is dated before the incident.",
        "incident_outside_policy_window": "The incident date falls outside the policy period.",
        "damage_zone_mismatch": "The reported damage locations conflict across the evidence.",
        "missing_repair_document": "No usable repair estimate or repair document was provided.",
        "missing_estimate_amount": "No repair amount could be extracted from the document.",
        "missing_damage_evidence": "A dated estimate identifying the damaged area or a photo with reliable damage evidence is needed.",
    }
    findings = result.audit_findings
    signals = [finding_messages.get(item.code, item.code.replace("_", " "))
               for item in findings if item.kind == "inconsistent" and item.code in {
                   "amount_mismatch", "estimate_predates_incident", "damage_zone_mismatch"}]
    if result.decision.fraud_level == "low" and result.store.fraud.score == 0:
        signals = []
    signals.append("A fraud score is a risk signal, not proof of fraud.")
    decision["fraud_signals"] = signals
    policy = attributes("ev-form-policy")
    estimate = attributes("ev-pdf-estimate-amount").get("amount_eur")
    if result.local_reasoning:
        decision["fraud_signals"] = result.decision.fraud_signals
        decision["explanation"] = result.decision.explanation
    elif decision["decision"] == "covered":
        decision["explanation"] = (f"The collision claim is covered under C-01. The eligible repair estimate of {estimate:g} EUR "
            f"minus the policy deductible of {float(policy.get('deductible_eur') or 0):g} EUR leaves {decision['eligible_amount_eur']:g} EUR (C-05).")
    elif decision["decision"] == "not_covered":
        if "C-02" in decision["citations"]:
            decision["explanation"] = "Mechanical failure without an insured collision is excluded by clause C-02."
        elif any(item.code == "incident_outside_policy_window" for item in findings):
            decision["explanation"] = "The incident falls outside the policy period required by C-01. This is a coverage condition, not proof of fraud."
        else:
            decision["explanation"] = "The supplied policy does not include collision damage coverage applicable under C-01."
    elif not result.citations.valid:
        decision["explanation"] = "One or more citations could not be validated. Automatic processing was blocked and human review is required."
    elif decision["route"] == "fraud_review":
        decision["explanation"] = "Material evidence contradictions require investigation under C-04. This is a referral for review, not an accusation of fraud. " + " ".join(signals[:-1])
    else:
        decision["explanation"] = "Human review is required under C-03 because essential evidence is missing or could not be verified. " + " ".join(finding_messages.get(item.code, item.code.replace("_", " ")) for item in findings if item.kind == "gap")
    if result.review_reason:
        decision["explanation"] = result.review_reason
    for item in evidence:
        a = item["attributes"]
        if item["source_type"] == "contract":
            if a.get("why"):
                a["why"] = "Retrieved from the supplied contract using matching claim facts and policy conditions."
            continue  # Contract wording is a source quotation, never a translated assertion.
        fragments = []
        labels = {"incident_date": "Declared incident date", "incident_type": "Declared incident type",
            "incident_location": "Declared location", "description": "Claim statement", "declared_amount_eur": "Declared amount (EUR)",
            "amount_eur": "Repair estimate (EUR)", "estimate_date": "Estimate date", "zone": "Damage area",
            "accident_date": "Reported incident date", "location": "Reported location", "damage_type": "Detected damage",
            "damage_type_CV": "Vision model prediction",
            "transcript": "Statement transcript"}
        for key, label in labels.items():
            if key in a and a[key] is not None:
                fragments.append(f"{label}: {a[key]}")
        if a.get("policy_id"):
            fragments.append(f"Policy: {a['policy_id']}; coverage: {', '.join(a.get('coverage') or [])}")
        if a.get("finding") in {"clear", "no_detection"}:
            fragments.append("No damage detection passed the configured model threshold.")
        item["claim"] = ". ".join(fragments) if fragments else "Source evidence recorded; see the extracted attributes."
    def diagnostics(lines):
        return [line if line.isascii() else line.split(":", 1)[0].strip() + ": Additional source-processing diagnostics are available in the original EvidenceStore JSON." for line in lines]
    return {"language": "en", "decision": decision, "evidence_text": {
                item["evidence_id"]: {"claim": item["claim"], **({"why": item["attributes"]["why"]} if item["attributes"].get("why") else {})}
                for item in evidence},
            "issues": diagnostics(result.issues), "warnings": diagnostics(result.warnings)}
