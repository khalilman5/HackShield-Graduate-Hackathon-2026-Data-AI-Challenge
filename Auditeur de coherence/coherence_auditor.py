"""Validate contract and fraud analyses using evidence and deterministic checks."""

import argparse
from itertools import combinations
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from EvidenceStore.evidence_store import agent_view
from app.reasoning_policy import (
    date_value, evidence_ids, evidence_row, load_thresholds, money,
    policy_and_estimate, repair_amount, value,
)


def _score(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def _finding(code, ids=(), clause_id=None, condition_id=None):
    result = {"code": code, "evidence_ids": sorted(set(ids))}
    if clause_id:
        result["clause_id"] = clause_id
    if condition_id:
        result["condition_id"] = condition_id
    return result


def _validate_rows(output, key, score_key, mean_key, kind, errors, refs, known_evidence, clauses, conditions):
    if not isinstance(output, dict) or not isinstance(output.get(key), list) or mean_key not in output:
        errors.append({"code": f"{kind}_UNAVAILABLE"})
        return [], None, set()
    if set(output) != {key, mean_key}:
        errors.append({"code": "UNEXPECTED_ANALYSIS_FIELDS", "location": kind})

    rows, scores, seen = [], [], set()
    allowed_status = {"assessed", "insufficient", "irrelevant"} if kind == "CR" else {"assessed", "insufficient"}
    fields = {"evidence_ids", "status", score_key}
    net_risk = kind == "FA" and any(isinstance(row, dict) and "risk_score" in row for row in output[key])
    if net_risk:
        fields.add("risk_score")
    if kind == "CR":
        fields.update(("clause_id", "condition_id"))
    for index, row in enumerate(output[key]):
        location = f"{key}[{index}]"
        if not isinstance(row, dict) or not isinstance(row.get("evidence_ids"), list):
            errors.append({"code": "INVALID_ROW", "location": location})
            continue
        if set(row) != fields:
            errors.append({"code": "UNEXPECTED_ASSESSMENT_FIELDS", "location": location})
        ids = row["evidence_ids"]
        if not all(isinstance(identifier, str) for identifier in ids) or len(set(ids)) != len(ids) or (kind == "FA" and len(ids) != 2):
            errors.append({"code": "INVALID_EVIDENCE_PAIR" if kind == "FA" else "INVALID_EVIDENCE_IDS", "location": location})
            continue
        for identifier in ids:
            if identifier not in known_evidence:
                refs.append({"reference_type": "evidence", "reference_id": identifier, "location": location})
        identity = tuple(sorted(ids))
        if kind == "CR":
            clause_id, condition_id = row.get("clause_id"), row.get("condition_id")
            if not isinstance(clause_id, str) or clause_id not in clauses:
                refs.append({"reference_type": "clause", "reference_id": str(clause_id), "location": location})
            condition = conditions.get(condition_id) if isinstance(condition_id, str) else None
            if condition is None or condition.clause_id != clause_id:
                refs.append({"reference_type": "condition", "reference_id": str(condition_id), "location": location})
            identity = (str(condition_id), identity)
        if identity in seen:
            errors.append({"code": "DUPLICATE_ASSESSMENT" if kind == "CR" else "DUPLICATE_COMPARISON", "location": location})
            continue
        seen.add(identity)
        status = row.get("status")
        score = row.get(score_key)
        if (not isinstance(status, str) or status not in allowed_status or score_key not in row
                or (status == "assessed" and not _score(score)) or (status != "assessed" and score is not None)):
            errors.append({"code": "INVALID_ASSESSMENT_SCORE", "location": location})
            continue
        net_score = row.get("risk_score") if net_risk else score
        if net_risk and ((status == "assessed" and (not _score(net_score) or net_score > score))
                         or (status != "assessed" and net_score is not None)):
            errors.append({"code": "INVALID_NET_RISK_SCORE", "location": location})
            continue
        if status == "assessed":
            scores.append(net_score)
        if set(ids) <= known_evidence and (kind != "CR" or condition is not None and condition.clause_id == clause_id and clause_id in clauses):
            rows.append(row)

    average = math.fsum(scores) / len(scores) if scores else None
    reported = output[mean_key]
    if (average is None and reported is not None) or (
        average is not None and (not _score(reported) or not math.isclose(average, reported, rel_tol=1e-9, abs_tol=1e-12))
    ):
        errors.append({"code": "INCORRECT_CONFORMITY_AVERAGE" if kind == "CR" else "INCORRECT_RISK_AVERAGE"})
        reported = None
    return rows, reported, seen


def _comparison_sufficiency(rows, comparisons, clauses, incident_type, excluded):
    """Count distinct required checks backed by an assessed, cross-source pair."""
    if not clauses or not isinstance(incident_type, str) or not incident_type.strip():
        return 0, None
    if excluded:
        return 0, 0

    roles = {name: set() for name in ("declared_amount", "repair_amount", "incident_date",
                                      "estimate_date", "description", "estimate_zone", "photo")}
    origins = {}
    for row in rows:
        identifier = row["evidence_id"]
        data = row["data"]
        source = data.get("source_type")
        reference = row.get("source_ref")
        if isinstance(reference, str) and reference.partition("#")[0].strip():
            origins[identifier] = reference.partition("#")[0].strip().replace("\\", "/").casefold()
        if source == "form":
            if money(data.get("declared_amount_eur")) is not None:
                roles["declared_amount"].add(identifier)
            if date_value(data.get("incident_date")) is not None:
                roles["incident_date"].add(identifier)
            description = data.get("description")
            if isinstance(description, str) and description.strip():
                roles["description"].add(identifier)
        elif source == "pdf":
            if repair_amount(row) is not None:
                roles["repair_amount"].add(identifier)
            if date_value(data.get("estimate_date")) is not None:
                roles["estimate_date"].add(identifier)
            zone = data.get("zone")
            if isinstance(zone, str) and zone.strip():
                roles["estimate_zone"].add(identifier)
        elif source == "image" and data.get("finding") == "damage":
            roles["photo"].add(identifier)

    required = []
    if "C-05" in clauses:
        required.append([(roles["declared_amount"], roles["repair_amount"])])
        if "C-04" in clauses:
            required.append([(roles["incident_date"], roles["estimate_date"])])
    if "C-01" in clauses and "C-03" in clauses:
        required.append([
            (roles["description"], roles["estimate_zone"] | roles["photo"]),
            (roles["estimate_zone"], roles["photo"]),
        ])

    available = [tuple(sorted(row["evidence_ids"])) for row in comparisons if row["status"] == "assessed"]
    candidates = [
        sorted({(a, b) for a, b in available
                if a in origins and b in origins and origins[a] != origins[b]
                and any((a in left and b in right) or (b in left and a in right) for left, right in alternatives)})
        for alternatives in required
    ]
    assigned = {}

    def assign(check, seen):
        # A multi-fact evidence pair can satisfy at most one required check.
        for pair in candidates[check]:
            if pair in seen:
                continue
            seen.add(pair)
            if pair not in assigned or assign(assigned[pair], seen):
                assigned[pair] = check
                return True
        return False

    independent = sum(assign(check, set()) for check in range(len(required)))
    return independent, len(required)


def audit_coherence(store, *, clauses=None, conditions=None, original_evidence=None, stage_errors=(), thresholds=None):
    """Check analysis integrity and report findings without changing the input."""
    from app.agents.contract import default_policy_document
    from app.contracts import load_clauses
    from app.groq_reasoning import CONTRACT_REASONER, _component

    clauses = load_clauses(default_policy_document()) if clauses is None else clauses
    conditions = _component(CONTRACT_REASONER)["CONDITIONS"] if conditions is None else conditions
    catalog = {condition.identifier: condition for condition in conditions}
    thresholds = thresholds or load_thresholds()
    errors = [dict(error) for error in stage_errors]
    refs = []
    evidence_key = "evidences" if "evidences" in store else "evidence"
    if original_evidence is not None and store.get(evidence_key) != original_evidence:
        errors.append({"code": "ORIGINAL_EVIDENCE_MODIFIED"})
        store = {**store, evidence_key: original_evidence}
    view = agent_view(store)
    rows = view.get("evidence", [])
    ids = {row["evidence_id"] for row in rows}
    if len(ids) != len(rows):
        errors.append({"code": "DUPLICATE_EVIDENCE_ID"})

    assessments, conformity, _ = _validate_rows(
        view.get("contract_reasoning"), "assessments", "conformity_score", "conformity_score",
        "CR", errors, refs, ids, clauses, catalog,
    )
    fa = view.get("fraud_analysis")
    comparisons, risk, pairs = _validate_rows(
        fa, "comparisons", "contradiction_score", "risk_score", "FA", errors, refs, ids, clauses, catalog,
    )
    extracted_ids = sorted({row["evidence_id"] for row in rows if row["data"].get("source_type") != "contract"})
    if isinstance(fa, dict) and "comparisons" in fa and not set(combinations(extracted_ids, 2)) <= pairs:
        errors.append({"code": "MISSING_EVIDENCE_COMPARISON"})

    policy, estimate = policy_and_estimate(rows)
    incident = evidence_row(rows, "ev-form-incident-date", "incident_date", "form")
    statement = evidence_row(rows, "ev-form-incident-description", "description", "form")
    incident_type = evidence_row(rows, "ev-form-incident-type", "incident_type", "form")
    estimate_date = evidence_row(rows, "ev-pdf-estimate-date", "estimate_date", "pdf")
    estimate_zone = evidence_row(rows, "ev-pdf-estimate-zone", "zone", "pdf")
    start = date_value(value(policy, "effective_from"))
    end = date_value(value(policy, "effective_to"))
    event_date = date_value(value(incident, "incident_date"))
    narrative = value(statement, "description")
    coverage = value(policy, "coverage")
    description_present = isinstance(narrative, str) and bool(narrative.strip())
    mechanical = value(incident_type, "incident_type") in {"mechanical_failure", "mechanical", "panne"}
    no_collision = description_present and any(
        phrase in narrative.casefold() for phrase in ("without a collision", "no collision", "sans collision")
    )
    established_exclusion = mechanical and no_collision and "C-02" in clauses

    missing = []
    if "C-01" in clauses:
        if event_date is None:
            missing.append(_finding("MISSING_INCIDENT_DATE", evidence_ids(incident), "C-01", "C-01-policy-dates"))
        if start is None or end is None or start > end:
            missing.append(_finding("MISSING_POLICY_VALIDITY", evidence_ids(policy), "C-01", "C-01-policy-dates"))
        if not isinstance(coverage, list) or not coverage:
            missing.append(_finding("MISSING_POLICY_COVERAGE", evidence_ids(policy), "C-01", "C-01-policy-coverage"))
    if "C-03" in clauses and not description_present:
        missing.append(_finding("MISSING_INCIDENT_DESCRIPTION", evidence_ids(statement), "C-03", "C-03-incident-description"))
    if not established_exclusion:
        if "C-05" in clauses:
            if repair_amount(estimate) is None:
                missing.append(_finding("MISSING_DOCUMENTED_REPAIR_AMOUNT", evidence_ids(estimate), "C-05", "C-05-deductible-inputs"))
            if money(value(policy, "deductible_eur")) is None:
                missing.append(_finding("MISSING_CONTRACTUAL_DEDUCTIBLE", evidence_ids(policy), "C-05", "C-05-deductible-inputs"))
        zone = value(estimate_zone, "zone")
        documented_damage = repair_amount(estimate) is not None and date_value(value(estimate_date, "estimate_date")) is not None and isinstance(zone, str) and bool(zone.strip())
        photo_damage = any(row["data"].get("source_type") == "image" and row["data"].get("finding") == "damage" for row in rows)
        if "C-03" in clauses and not documented_damage and not photo_damage:
            missing.append(_finding("MISSING_DAMAGE_EVIDENCE", evidence_ids(estimate, estimate_date, estimate_zone), "C-03", "C-03-damage-evidence"))

    definite = {}
    if not mechanical and event_date and start and end and start <= end:
        definite["C-01-policy-dates"] = (start <= event_date <= end, evidence_ids(incident, policy))
    if not mechanical and isinstance(coverage, list) and coverage:
        definite["C-01-policy-coverage"] = ("collision_damage" in coverage, evidence_ids(policy))
    if established_exclusion:
        definite["C-02-no-mechanical-exclusion"] = (False, evidence_ids(incident_type, statement))

    violations, exclusions, unresolved = [], [], []
    applicable_count = evaluated_count = 0
    for condition in catalog.values():
        if not condition.mandatory or condition.clause_id not in clauses:
            continue
        if established_exclusion and (
            condition.clause_id in {"C-01", "C-05"} or condition.identifier == "C-03-damage-evidence"
        ):
            continue
        applicable_count += 1
        matches = [row for row in assessments if row["condition_id"] == condition.identifier]
        assessed = [row for row in matches if row["status"] == "assessed"]
        evaluated_count += any(row["evidence_ids"] for row in assessed)
        condition_refs = {identifier for row in matches for identifier in row["evidence_ids"]}
        confirmed = definite.get(condition.identifier)
        if confirmed is not None:
            satisfied, proof = confirmed
            condition_refs.update(proof)
            if assessed and any(row["conformity_score"] != float(satisfied) for row in assessed):
                errors.append({"code": "DETERMINISTIC_CONDITION_MISMATCH", "location": condition.identifier})
            if not satisfied:
                target = exclusions if condition.exclusion else violations
                code = "APPLICABLE_EXCLUSION" if condition.exclusion else "VIOLATED_MANDATORY_CONDITION"
                target.append(_finding(code, condition_refs, condition.clause_id, condition.identifier))
                continue
        if not any(row["evidence_ids"] for row in assessed) or any(
            row["conformity_score"] <= thresholds.mandatory_support for row in assessed
        ):
            unresolved.append(_finding("UNRESOLVED_MANDATORY_CONDITION", condition_refs, condition.clause_id, condition.identifier))

    critical = [
        {**_finding("CRITICAL_CONTRADICTION", row["evidence_ids"], "C-04" if "C-04" in clauses else None),
         "contradiction_score": row["contradiction_score"]}
        for row in comparisons if row["status"] == "assessed" and row["contradiction_score"] >= thresholds.critical_contradiction
    ]
    independent, expected = _comparison_sufficiency(
        rows, comparisons, clauses, value(incident_type, "incident_type"), established_exclusion,
    )
    return {"analysis_valid": not errors and not refs, "conformity_score": conformity, "risk_score": risk,
            "cr_sufficiency": evaluated_count / applicable_count if applicable_count else None,
            "fa_sufficiency": min(independent / expected, 1.0) if expected else None,
            "sufficiency_counts": {"evaluated_mandatory_conditions": evaluated_count,
                                   "applicable_mandatory_conditions": applicable_count,
                                   "valid_independent_comparisons": independent,
                                   "expected_relevant_comparisons": expected},
            "invalid_references": refs, "missing_essential_evidence": missing,
            "violated_mandatory_conditions": violations, "applicable_exclusions": exclusions,
            "unresolved_conditions": unresolved, "critical_contradictions": critical, "validation_errors": errors}


def run_auditor(evidence_store):
    from EvidenceStore.evidence_store import update_evidence_store

    def update(store):
        key = "consistency" if "evidences" in store else "coherence_audit"
        store[key] = audit_coherence(store, original_evidence=store.get("evidences", store.get("evidence")))
        return store

    return update_evidence_store(evidence_store, update)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-store", type=Path, required=True)
    args = parser.parse_args()
    result = run_auditor(args.evidence_store)
    print(json.dumps(result.get("consistency", result.get("coherence_audit")), ensure_ascii=False, indent=2, allow_nan=False))
