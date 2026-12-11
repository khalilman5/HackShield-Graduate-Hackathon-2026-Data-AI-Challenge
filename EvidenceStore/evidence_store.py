"""Combine JSON files into an EvidenceStore: python evidence_store.py a.json b.json"""

import argparse
from copy import deepcopy
import json
from itertools import combinations
import math
import os
from pathlib import Path
import re
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key in JSON object: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"Not a JSON value: {value}")


ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = Path(__file__).with_name("evidence-store.schema.json")
SOURCE_NAMES = {"evidence": "evidences", "fraud_analysis": "fraud", "coherence_audit": "consistency"}


def agent_view(store):
    """Private compatibility view; persisted ES always follows the supplied schema."""
    if not isinstance(store, dict) or "evidences" not in store:
        return deepcopy(store)
    view = deepcopy(store)
    view["evidence"] = [{"evidence_id": item["evidence_id"], "source_ref": item.get("source_ref", ""),
                         "data": {"claim": item["claim"], **deepcopy(item.get("attributes", {})),
                                  "evidence_confidence": item.get("confidence", 0), "source_type": item.get("source_type", "form")}}
                        for item in view.pop("evidences")]
    fraud = view.pop("fraud", {})
    view["fraud_analysis"] = fraud if "comparisons" in fraud else {**fraud, "risk_fraud": fraud.get("score", 0)}
    consistency = view.pop("consistency", {})
    if "analysis_valid" in consistency:
        view["coherence_audit"] = consistency
        return view
    findings = deepcopy(consistency.get("findings", []))
    if not findings:
        findings = [{"type": "consistency_issue", "source": "both", "explanation": issue,
                     "evidence_ids": [], "clause_ids": [], "recommended_action": "Review the recorded inconsistency."}
                    for issue in consistency.get("issues", [])]
    for finding in findings:
        if finding.get("source") == "fraud":
            finding["source"] = "fraud_analysis"
    view["coherence_audit"] = {**consistency, "status": "needs_review" if consistency.get("status") == "ambiguous" else consistency.get("status"), "issues": findings}
    return view


def _source_type(item, data):
    if item.get("source_type") in {"form", "image", "pdf", "audio", "contract"}:
        return item["source_type"]
    suffix = Path(item.get("source_ref", "")).suffix.lower()
    if suffix == ".pdf" or "collision_description" in data or "unverified_fields" in data:
        return "pdf"
    if "damage_type_CV" in data or "damage_type" in data or suffix in {".jpg", ".jpeg", ".png", ".webp", ".svg"}:
        return "image"
    if "transcript" in data or suffix in {".mp3", ".wav", ".ogg", ".m4a"}:
        return "audio"
    if suffix in {".md", ".markdown"}:
        return "contract"
    return "form"


def _evidence(item):
    data = deepcopy(item.get("data", {}))
    attributes = data if isinstance(data, dict) else {"text": data} if isinstance(data, str) else {}
    source_type = _source_type(item, attributes)
    candidates = [item.get("confidence"), attributes.get("confidence"), attributes.get("confidence_of_image"), attributes.get("transcription_confidence")]
    confidence = next((value for value in candidates if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1), None)
    if confidence is None:
        def verified(value):
            if isinstance(value, dict):
                if isinstance(value.get("value"), str) and isinstance(value.get("source_quote"), str):
                    return int(bool(value["value"].strip()) and " ".join(value["value"].split()) in " ".join(value["source_quote"].split()))
                return sum(verified(item) for item in value.values())
            return sum(verified(item) for item in value) if isinstance(value, list) else 0
        count = verified(attributes)
        rejected = len(attributes.get("unverified_fields", []))
        confidence = count / (count + rejected) if count else 0
        attributes["confidence_details"] = {"basis": "verified_fact_count / (verified_fact_count + unverified_field_count); not a probability of event truth" if count else "not scored by source agent",
                                             "verified_fact_count": count, "unverified_field_count": rejected}
    statement = next((attributes[key] for key in ["description", "statement", "transcript", "claim", "text"] if isinstance(attributes.get(key), str) and attributes[key].strip()), "")
    if not statement and isinstance(attributes.get("collision_description"), dict):
        statement = attributes["collision_description"].get("value", "")
    if not statement and isinstance(attributes.get("incident"), dict):
        statement = attributes["incident"].get("description", "")
    damage = attributes.get("damage_type_CV") or attributes.get("damage_type")
    if not statement and damage:
        statement = "Vision model prediction: " + str(damage)
    if not statement:
        statement = f"Structured {source_type} evidence supplied by the source agent; see attributes." if data is not None else "No detection met the source agent's threshold."
    identifier = item.get("evidence_id", "ev-" + uuid4().hex)
    identifier = re.sub(r"[^a-z0-9-]", "-", identifier.lower())
    if not identifier.startswith("ev-"):
        identifier = "ev-" + identifier
    return {"evidence_id": identifier, "source_type": source_type, "source_ref": str(item.get("source_ref", "")),
            "claim": statement, "confidence": confidence, "attributes": attributes}


def _references(value, mapping):
    if isinstance(value, list):
        return [_references(item, mapping) for item in value]
    if isinstance(value, str):
        for old, new in mapping.items():
            value = value.replace(old, new)
        return value
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "evidence_ids" and isinstance(item, list):
            result[key] = [mapping.get(identifier, identifier) for identifier in item]
        elif key == "sources" and isinstance(item, list):
            result[key] = [SOURCE_NAMES.get(source, source) for source in item]
        elif key == "source" and isinstance(item, str):
            result[key] = SOURCE_NAMES.get(item, item)
        else:
            result[key] = _references(item, mapping)
    return result


def expected_result(store, decision):
    """Use expected-results.json's field conventions, never its target labels as input."""
    view = agent_view(store)
    fraud, audit = view.get("fraud_analysis", {}), view.get("coherence_audit", {})
    disputed = any(issue.get("source") in {"fraud_analysis", "both"} for issue in audit.get("issues", []) if isinstance(issue, dict))
    if "comparisons" in fraud:
        from app.agents.fraud import from_comparisons

        risk = "unknown" if disputed else from_comparisons(fraud).level
    else:
        risk = "high" if fraud.get("status") == "suspicious" and fraud.get("indicators") and not disputed else "low" if fraud.get("status") == "no_indicators_found" and not fraud.get("indicators") and not disputed else "unknown"
    coverage = {"approve": "covered", "reject": "not_covered", "human_review": "undetermined"}[decision["decision"]]
    route = "fraud_review" if decision["decision"] == "human_review" and risk == "high" else "human_review" if decision["decision"] == "human_review" else "automatic"
    clauses = {clause["clause_id"]: clause.get("contract_clause_id", clause["clause_id"])
               for key in ["contract_reasoning", "fraud_analysis"] for clause in view.get(key, {}).get("applicable_clauses", [])}
    citations = list(dict.fromkeys(clauses.get(identifier, identifier) for reason in decision.get("reasons", []) for identifier in reason.get("clause_ids", [])))
    result = {**decision, "claim_id": store["claim_id"], "coverage_decision": coverage, "route": route, "fraud_risk": risk, "required_citations": citations}
    cr = store.get("contract_reasoning", {})
    if "confidence" in cr:
        result["confidence"] = cr["confidence"]
        result["confidence_basis"] = "Uncalibrated Contract Reasoner evidential confidence; not a payment probability."
    return result


def finalize_settlement(store):
    """Apply evidenced policy terms with decimal arithmetic; never invent a deductible."""
    result = store["final_decision"]
    evidence = store.get("evidences", [])
    forms = [item for item in evidence if item["source_type"] == "form" and "policy_id" in item.get("attributes", {})]
    policies = [item for item in evidence if item["source_type"] == "contract" and "deductible_eur" in item.get("attributes", {})]
    estimates = [item for item in evidence if item["source_type"] == "pdf" and "repair_amount_eur" in item.get("attributes", {})]
    unresolved = ["Resolve extraction error: " + error["error"] for error in store.get("processing_errors", [])]
    if result["decision"] == "approve":
        if len(forms) != 1 or len(policies) != 1 or len(estimates) != 1:
            unresolved.append("Verify a matching policy, deductible and repair estimate before approval.")
        else:
            from datetime import date
            form, policy, estimate = forms[0]["attributes"], policies[0]["attributes"], estimates[0]["attributes"]
            try:
                incident = date.fromisoformat(form["incident"]["date"])
                valid = policy["policy_id"] == form["policy_id"] and date.fromisoformat(policy["effective_from"]) <= incident <= date.fromisoformat(policy["effective_to"])
                amount, deductible = Decimal(str(estimate["repair_amount_eur"])), Decimal(str(policy["deductible_eur"]))
                valid = valid and amount.is_finite() and deductible.is_finite() and amount >= 0 and deductible >= 0
                valid = valid and Decimal(str(form["estimated_amount_eur"])) == amount
                valid = valid and form["incident"]["type"] == "collision" and "collision_damage" in policy["coverage"]
                clauses = [clause for clause in store.get("contract_reasoning", {}).get("applicable_clauses", [])
                           if clause.get("contract_clause_id") == "C-05"]
                if not valid or not clauses:
                    unresolved.append("Verify policy eligibility, estimate consistency and the applicable deductible clause.")
                else:
                    result["settlement"] = {"repair_amount_eur": float(amount), "deductible_eur": float(deductible),
                        "eligible_amount_eur": float(max(Decimal(0), amount - deductible).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                        "evidence_ids": [forms[0]["evidence_id"], policies[0]["evidence_id"], estimates[0]["evidence_id"]],
                        "clause_ids": [clauses[0]["clause_id"]], "calculation": "max(0, evidenced repair amount - policy deductible)"}
            except (KeyError, ValueError, ArithmeticError, TypeError):
                unresolved.append("Policy or settlement fields are invalid; verify them before approval.")
    if unresolved:
        result.pop("settlement", None)
        result.update(decision="human_review", coverage_decision="undetermined",
                      route="fraud_review" if result.get("fraud_risk") == "high" else "human_review")
        result["required_actions"] = list(dict.fromkeys(result.get("required_actions", []) + unresolved))
        result["summary"] = "Human review required: " + " ".join(unresolved)
        result.setdefault("reasons", []).append({"reason": result["summary"], "sources": ["evidences"],
                                                "evidence_ids": [item["evidence_id"] for item in evidence], "clause_ids": []})
    if result["decision"] == "reject":
        result["eligible_amount_eur"] = 0
    elif "settlement" in result:
        result["eligible_amount_eur"] = result["settlement"]["eligible_amount_eur"]
    else:
        result.pop("eligible_amount_eur", None)
        result["amount_status"] = "needs_review"
    return store


def merge_analysis(store, key, result):
    if "evidences" not in store:
        store[key] = deepcopy(result)
    elif key == "fraud_analysis":
        if "comparisons" in result:
            store["fraud"] = deepcopy(result)
        else:
            store["fraud"] = {**{field: value for field, value in deepcopy(result).items() if field != "risk_fraud"},
                              "score": result["risk_fraud"], "signals": [item["indicator"] for item in result["indicators"]]}
    elif key == "coherence_audit":
        if "analysis_valid" in result:
            store["consistency"] = deepcopy(result)
        else:
            findings = _references(deepcopy(result["issues"]), {})
            store["consistency"] = {"status": "ambiguous" if result["status"] == "needs_review" else result["status"],
                                    "summary": result["summary"], "issues": [item["explanation"] for item in findings], "findings": findings}
    elif key == "final_decision":
        store[key] = deepcopy(result) if "reason_codes" in result else _references(expected_result(store, result), {})
    else:
        store[key] = deepcopy(result)
    return store


def update_evidence_store(path, update):
    """Atomically update a standalone dossier using the shared writer lock."""
    from agent.RAG.rag import read_json, save_json

    path = Path(path).resolve(strict=True)
    lock = path.with_name(path.name + ".lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Another writer holds the EvidenceStore lock.") from None
    os.close(descriptor)
    try:
        snapshot = path.read_bytes()
        store = update(read_json(path))
        if path.read_bytes() != snapshot:
            raise ValueError("EvidenceStore changed while updating analysis.")
        save_json(path, store)
        return store
    finally:
        lock.unlink(missing_ok=True)


def to_schema_store(store):
    if "evidences" in store:
        return deepcopy(store)
    evidence = [_evidence(item) for item in store["evidence"]]
    mapping = {old["evidence_id"]: new["evidence_id"] for old, new in zip(store["evidence"], evidence)}
    result = {"claim_id": store["claim_id"], "domain": "auto", "evidences": evidence,
              "fraud": {"score": 0, "signals": [], "status": "not_assessed"},
              "consistency": {"status": "ambiguous", "issues": ["Coherence audit has not run."]}}
    for key, value in store.items():
        if key not in {"claim_id", "domain", "evidence"}:
            merge_analysis(result, key, _references(value, mapping))
    return result


def validate_evidence_store(store):
    from jsonschema import Draft202012Validator
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))).validate(store)
    ids = [item["evidence_id"] for item in store["evidences"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Evidence IDs must be unique.")
    clauses = {clause["clause_id"] for section in [store.get("contract_reasoning", {}), store.get("fraud", {})]
               for clause in section.get("applicable_clauses", [])}
    clauses.update(row["attributes"]["clause_id"] for row in store["evidences"]
                   if row["source_type"] == "contract" and row.get("attributes", {}).get("clause_id"))
    fraud = store.get("fraud", {})
    if "comparisons" in fraud:
        pairs = {tuple(sorted(row["evidence_ids"])) for row in fraud["comparisons"]}
        if len(pairs) != len(fraud["comparisons"]):
            raise ValueError("Duplicate fraud evidence pair.")
        extracted_ids = sorted(row["evidence_id"] for row in store["evidences"] if row["source_type"] != "contract")
        if not set(combinations(extracted_ids, 2)) <= pairs:
            raise ValueError("Fraud analysis is missing a pair of extracted evidence rows.")
        comparisons = fraud["comparisons"]
        has_net_risk = any("risk_score" in row for row in comparisons)
        if has_net_risk and any("risk_score" not in row or (
            row["status"] == "assessed" and row["risk_score"] > row["contradiction_score"]
        ) for row in comparisons):
            raise ValueError("Net risk exceeds raw contradiction or is missing from a comparison.")
        field = "risk_score" if has_net_risk else "contradiction_score"
        scores = [row[field] for row in comparisons if row["status"] == "assessed"]
        expected = math.fsum(scores) / len(scores) if scores else None
        actual = fraud["risk_score"]
        if (expected is None) != (actual is None) or (expected is not None and not math.isclose(expected, actual)):
            raise ValueError("Fraud risk must equal the mean of assessed comparisons.")
        clauses.add("C-04")
    audit = store.get("consistency", {})
    if "sufficiency_counts" in audit:
        counts = audit["sufficiency_counts"]
        for field, numerator, denominator in (
            ("cr_sufficiency", "evaluated_mandatory_conditions", "applicable_mandatory_conditions"),
            ("fa_sufficiency", "valid_independent_comparisons", "expected_relevant_comparisons"),
        ):
            available, required = counts[numerator], counts[denominator]
            if (required is None and available != 0) or (required is not None and available > required):
                raise ValueError("A sufficiency count exceeds the number of applicable checks.")
            expected = available / required if required else None
            actual = audit[field]
            if (expected is None) != (actual is None) or (expected is not None and not math.isclose(expected, actual)):
                raise ValueError(f"{field} must equal its audited count ratio.")
            if "final_decision" in store and store["final_decision"].get(field) != actual:
                raise ValueError(f"Final {field} must agree with the audit.")
    assessment = store.get("contract_reasoning", {})
    if "assessments" in assessment:
        from app.agents.contract import default_policy_document
        from app.contracts import load_clauses

        known = load_clauses(default_policy_document())
        keys = set()
        scores = []
        for row in assessment["assessments"]:
            clause_id = row["clause_id"]
            if clause_id not in known or not row["condition_id"].startswith(clause_id + "-"):
                raise ValueError("Unknown or mismatched clause in contract assessment.")
            key = (row["condition_id"], tuple(sorted(row["evidence_ids"])))
            if key in keys:
                raise ValueError("Duplicate contractual assessment.")
            keys.add(key)
            clauses.add(clause_id)
            if row["status"] == "assessed":
                scores.append(row["conformity_score"])
        expected = math.fsum(scores) / len(scores) if scores else None
        actual = assessment["conformity_score"]
        if (expected is None) != (actual is None) or (expected is not None and not math.isclose(expected, actual)):
            raise ValueError("Contractual conformity must equal the mean of assessed scores.")
    def check_refs(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "evidence_ids" and set(item) - set(ids):
                    raise ValueError("Unknown evidence citation in EvidenceStore.")
                if key == "clause_ids" and set(item) - clauses:
                    raise ValueError("Unknown clause citation in EvidenceStore.")
                check_refs(item)
        elif isinstance(value, list):
            for item in value:
                check_refs(item)
    check_refs(store)


def validate_claim_record(claim):
    from datetime import date
    for key in ["claim_id", "policy_id", "reported_by"]:
        if not isinstance(claim.get(key), str) or not claim[key].strip():
            raise ValueError(f"Claim input needs {key}.")
    incident = claim.get("incident", {})
    if not isinstance(incident, dict) or any(not isinstance(incident.get(key), str) or not incident[key].strip() for key in ["date", "type", "description"]):
        raise ValueError("Claim incident needs date, type and description.")
    date.fromisoformat(incident["date"])
    amount = claim.get("estimated_amount_eur")
    if not isinstance(amount, (int, float)) or isinstance(amount, bool) or not math.isfinite(amount) or amount < 0:
        raise ValueError("Claim estimated_amount_eur must be a nonnegative finite number.")
    if not isinstance(claim.get("attachments"), list) or any(not isinstance(path, str) for path in claim["attachments"]):
        raise ValueError("Claim attachments must be a list of paths.")
    return claim


def assemble_evidence_store(claim_id, evidences):
    """Assemble the typed evidence already extracted by the web and CLI agents."""
    from app.models import Consistency, ConsistencyStatus, EvidenceStore, FraudAssessment

    return EvidenceStore(
        claim_id=claim_id,
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=Consistency(status=ConsistencyStatus.CONSISTENT, issues=[]),
    )


def create_evidence_store(results, claim_id=None):
    """Combine in-memory agent results without writing intermediate JSON files."""
    store = {
        "claim_id": claim_id or f"clm_{uuid4().hex}",
        "evidence": [],
    }
    for result in results:
        store["evidence"].append({
            "evidence_id": f"ev-{uuid4().hex}",
            **({"source_type": result["source_type"]} if "source_type" in result else {}),
            "source_ref": str(result["source_ref"]),
            "data": result["data"],
        })
    if not store["evidence"]:
        raise ValueError("Provide at least one agent result.")
    json.dumps(store, allow_nan=False)
    store = to_schema_store(store)
    validate_evidence_store(store)
    return store


def save_evidence_store(store, output_file):
    store = to_schema_store(store)
    validate_evidence_store(store)
    content = json.dumps(store, ensure_ascii=False, indent=2, allow_nan=False)
    Path(output_file).write_text(content + "\n", encoding="utf-8")


def build_evidence_store(input_files, output_file="EvidenceStore.json"):
    """Keep each file's complete JSON as one evidence item and write the store."""
    files = [Path(file) for file in input_files]
    output = Path(output_file)
    if not files:
        raise ValueError("Provide at least one input JSON file.")
    if any(file.resolve() == output.resolve() for file in files):
        raise ValueError("Output must not overwrite an input file.")
    results = []
    for file in files:
        try:
            data = json.loads(
                file.read_text(encoding="utf-8-sig"),
                object_pairs_hook=_object,
                parse_constant=_invalid_constant,
            )
        except ValueError as error:
            raise ValueError(f"{file}: {error}") from error
        results.append({"source_ref": str(file), "data": data})

    # Read every input and serialize successfully before touching the output.
    store = create_evidence_store(results)
    save_evidence_store(store, output)
    return store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path, help="Input JSON files, in order.")
    parser.add_argument("-o", "--output", type=Path, default=Path("EvidenceStore.json"))
    args = parser.parse_args()
    try:
        store = build_evidence_store(args.inputs, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Created {args.output} with {len(store['evidences'])} evidence entries.")


if __name__ == "__main__":
    main()
