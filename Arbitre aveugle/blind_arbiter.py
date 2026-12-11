"""Make a deterministic, traceable decision from the audited EvidenceStore."""

import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from EvidenceStore.evidence_store import agent_view
from app.contracts import fold
from app.reasoning_policy import (
    evidence_ids, load_thresholds, money, policy_and_estimate, repair_amount, value,
)


REASONS = {
    "INVALID_ANALYSIS": "The analysis could not be validated. Human review is required.",
    "CRITICAL_CONTRADICTION": "A material contradiction needs investigation.",
    "RISK_ABOVE_THRESHOLD": "The aggregate contradiction score requires investigation.",
    "EXCLUSION_PENDING_INVESTIGATION": "An applicable exclusion is recorded for the reviewer.",
    "APPLICABLE_EXCLUSION": "The available evidence establishes a contractual exclusion.",
    "VIOLATED_MANDATORY_CONDITION": "The available evidence establishes a violated mandatory contract condition.",
    "MISSING_ESSENTIAL_EVIDENCE": "Essential evidence is missing or could not be verified.",
    "UNRESOLVED_MANDATORY_CONDITION": "A mandatory contractual condition still needs verification.",
    "REQUIRED_SCORE_UNAVAILABLE": "A required assessment score is unavailable.",
    "INSUFFICIENT_CONTRACT_EVALUATION": "Too few applicable mandatory contractual conditions were evaluated.",
    "INSUFFICIENT_INDEPENDENT_COMPARISONS": "Too few independent evidence checks were assessed.",
    "INVALID_SETTLEMENT_INPUTS": "Verify the documented repair amount, policy deductible and any applicable limit.",
    "CONFORMITY_BELOW_THRESHOLD": "Contractual conformity requires manual verification.",
    "REVIEW_REQUIRED": "The available analysis does not justify an automatic decision.",
    "MANDATORY_CONDITIONS_SATISFIED": "All mandatory conditions are supported by the available evidence.",
    "NO_APPLICABLE_EXCLUSION": "No applicable exclusion was established.",
    "LOW_CONTRADICTION_RISK": "No contradiction reached the investigation threshold.",
}
ACTIONS = {
    "INVALID_ANALYSIS": "Correct the validation errors or rerun the unavailable analysis.",
    "CRITICAL_CONTRADICTION": "Verify the conflicting source records.",
    "RISK_ABOVE_THRESHOLD": "Review the evidence pairs contributing to the aggregate score.",
    "MISSING_ESSENTIAL_EVIDENCE": "Obtain the essential evidence identified in the audit.",
    "UNRESOLVED_MANDATORY_CONDITION": "Verify the unresolved contractual conditions.",
    "REQUIRED_SCORE_UNAVAILABLE": "Gather enough related evidence to complete the outstanding assessment.",
    "INSUFFICIENT_CONTRACT_EVALUATION": "Supply evidence for the unevaluated mandatory conditions.",
    "INSUFFICIENT_INDEPENDENT_COMPARISONS": "Supply independent evidence to corroborate the relevant claim facts.",
    "INVALID_SETTLEMENT_INPUTS": "Confirm the documented repair amount and applicable policy terms.",
    "CONFORMITY_BELOW_THRESHOLD": "Review the evidence cited by the contract assessments.",
    "REVIEW_REQUIRED": "Have a reviewer assess the unresolved risk and contract findings.",
}


def explain(result):
    return " ".join(REASONS[code] for code in result["reason_codes"])


def _settlement(policy, estimate):
    repair = repair_amount(estimate)
    deductible = money(value(policy, "deductible_eur"))
    supplied_limit = value(policy, "limit_eur")
    limit = money(supplied_limit)
    if repair is None or deductible is None or (supplied_limit is not None and limit is None):
        return None
    try:
        remainder = max(Decimal(0), repair - deductible)
        if limit is not None:
            remainder = min(remainder, limit)
        quantize = lambda amount: float(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        return {"repair_amount": quantize(repair), "deductible": quantize(deductible),
                "final_amount": quantize(remainder), "currency": "EUR"}
    except InvalidOperation:
        return None


def _reports_collision(row):
    collision = r"\b(?:collision|collid\w*|struck|hit|impact|choc|heurt\w*|percut\w*)\b"
    negative = r"\b(?:no|without|not|sans|aucun\w*|pas)\b[^,;]*"
    for field in ("incident_type", "accident_type"):
        kind = value(row, field)
        if isinstance(kind, str) and fold(kind.strip()) in {"collision", "collision_damage", "choc", "heurt"}:
            return True
    for field in ("description", "collision_description", "transcript", "statement", "text"):
        statement = value(row, field)
        if isinstance(statement, dict):
            statement = statement.get("value")
        if not isinstance(statement, str):
            continue
        for sentence in re.split(r"[.!?\n]+", fold(statement)):
            if re.search(collision, sentence) and not re.search(negative + collision, sentence):
                return True
    return False


def _decisive_exclusions(findings, assessments, rows, clauses, disputed_pairs):
    evidence = {row["evidence_id"]: row for row in rows}
    decisive = []
    for finding in findings:
        clause_id, condition_id = finding["clause_id"], finding["condition_id"]
        support = set(finding["evidence_ids"])
        if clause_id not in clauses or not support or not support <= evidence.keys():
            continue
        if not any(
            row["clause_id"] == clause_id and row["condition_id"] == condition_id
            and row["status"] == "assessed" and row["conformity_score"] == 0
            and row["evidence_ids"] and support.issuperset(row["evidence_ids"])
            for row in assessments
        ):
            continue
        disputes = [pair for pair in disputed_pairs if support.intersection(pair["evidence_ids"])]
        if condition_id == "C-02-no-mechanical-exclusion":
            # Repair costs, dates and damage location do not establish a collision.
            disputes = [
                pair for pair in disputes
                if any(_reports_collision(evidence[identifier])
                       for identifier in set(pair["evidence_ids"]) - support if identifier in evidence)
            ]
        if not disputes:
            decisive.append(finding)
    return decisive


def arbitrate(store, *, clauses=None, thresholds=None):
    """Apply the priority order to audited analysis and normalized evidence only."""
    from app.agents.contract import default_policy_document
    from app.contracts import load_clauses

    clauses = load_clauses(default_policy_document()) if clauses is None else clauses
    thresholds = thresholds or load_thresholds()
    view = agent_view(store)
    audit = view.get("coherence_audit") or {}
    contract = view.get("contract_reasoning") or {}
    fraud = view.get("fraud_analysis") or {}
    rows = view.get("evidence", [])
    policy, estimate = policy_and_estimate(rows)
    known_ids = {row["evidence_id"] for row in rows}
    coverage_score, risk_score = audit.get("conformity_score"), audit.get("risk_score")
    cr_sufficiency, fa_sufficiency = audit.get("cr_sufficiency"), audit.get("fa_sufficiency")
    required_findings = ("critical_contradictions", "violated_mandatory_conditions", "applicable_exclusions",
                         "missing_essential_evidence", "unresolved_conditions")
    valid = (audit.get("analysis_valid") is True and not audit.get("validation_errors")
             and not audit.get("invalid_references") and all(isinstance(audit.get(key), list) for key in required_findings)
             and coverage_score == contract.get("conformity_score") and risk_score == fraud.get("risk_score"))
    codes, cited_evidence, cited_clauses = [], set(), set()
    compensation = None

    def cite(findings):
        for item in findings:
            cited_evidence.update(item.get("evidence_ids", []))
            if item.get("clause_id"):
                cited_clauses.add(item["clause_id"])

    # Find confirmed exclusions whose supporting evidence is undisputed.
    decisive_exclusions = []

    if valid:
        disputed_pairs = list(audit["critical_contradictions"])

        if risk_score is not None and risk_score > thresholds.risk_review:
            disputed_pairs.extend(
                pair for pair in fraud.get("comparisons", [])
                if pair.get("status") == "assessed"
                and (
                    pair.get("risk_score", pair.get("contradiction_score"))
                    or 0
                ) > 0
            )

        decisive_exclusions = _decisive_exclusions(
            audit["applicable_exclusions"], contract.get("assessments", []), rows, clauses, disputed_pairs,
        )

    # First: the analysis must be valid.
    if not valid:
        decision = "human_review"
        codes = ["INVALID_ANALYSIS"]

    # Second: an independently supported exclusion settles coverage.
    elif decisive_exclusions:
        decision = "not_covered"
        codes = ["APPLICABLE_EXCLUSION"]
        cite(decisive_exclusions)

        compensation = {
            "repair_amount": None,
            "deductible": None,
            "final_amount": 0,
            "currency": "EUR",
        }

        # Keep unrelated fraud concerns visible for investigation.
        if audit["critical_contradictions"]:
            codes.append("CRITICAL_CONTRADICTION")
            cite(audit["critical_contradictions"])
            cited_clauses.add("C-04")

        if risk_score is not None and risk_score > thresholds.risk_review:
            codes.append("RISK_ABOVE_THRESHOLD")
            cite(disputed_pairs)
            cited_clauses.add("C-04")

    # Third: investigate contradictions when no exclusion settles coverage.
    elif audit["critical_contradictions"] or (
        risk_score is not None and risk_score > thresholds.risk_review
    ):
        decision = "fraud_review"

        if audit["critical_contradictions"]:
            codes.append("CRITICAL_CONTRADICTION")
            cite(audit["critical_contradictions"])

        if risk_score is not None and risk_score > thresholds.risk_review:
            codes.append("RISK_ABOVE_THRESHOLD")
            if not cited_evidence:
                cite(
                    item for item in fraud.get("comparisons", [])
                    if item["status"] == "assessed"
                )

        disputed_ids = set(cited_evidence)
        cite(
            item for item in contract.get("assessments", [])
            if item["status"] != "irrelevant"
            and disputed_ids.intersection(item["evidence_ids"])
        )

        if audit["applicable_exclusions"]:
            codes.append("EXCLUSION_PENDING_INVESTIGATION")
            cite(audit["applicable_exclusions"])

        cited_clauses.add("C-04")

    elif audit["violated_mandatory_conditions"]:
        decision = "not_covered"
        codes.append("VIOLATED_MANDATORY_CONDITION")
        cite(audit["violated_mandatory_conditions"])

        compensation = {
            "repair_amount": None,
            "deductible": None,
            "final_amount": 0,
            "currency": "EUR",
        }

    else:
        decision = "human_review"

        if audit["missing_essential_evidence"]:
            codes.append("MISSING_ESSENTIAL_EVIDENCE")
            cite(audit["missing_essential_evidence"])

        if audit["unresolved_conditions"] or audit["applicable_exclusions"]:
            codes.append("UNRESOLVED_MANDATORY_CONDITION")
            cite(audit["unresolved_conditions"])
            cite(audit["applicable_exclusions"])

        if coverage_score is None or risk_score is None:
            codes.append("REQUIRED_SCORE_UNAVAILABLE")

        if (
            cr_sufficiency is None
            or cr_sufficiency < thresholds.cr_sufficiency_acceptance
        ):
            codes.append("INSUFFICIENT_CONTRACT_EVALUATION")

        if (
            fa_sufficiency is None
            or fa_sufficiency < thresholds.fa_sufficiency_acceptance
        ):
            codes.append("INSUFFICIENT_INDEPENDENT_COMPARISONS")

        if not codes:
            if (
                coverage_score >= thresholds.conformity_acceptance
                and risk_score < thresholds.risk_review
            ):
                compensation = _settlement(policy, estimate)
                cited_evidence.update(evidence_ids(policy, estimate))
                cited_clauses.add("C-05")

                if compensation is not None:
                    decision = "covered"
                    codes = [
                        "MANDATORY_CONDITIONS_SATISFIED",
                        "NO_APPLICABLE_EXCLUSION",
                        "LOW_CONTRADICTION_RISK",
                    ]
                    cite(
                        item for item in contract.get("assessments", [])
                        if item["status"] == "assessed"
                    )
                else:
                    codes = ["INVALID_SETTLEMENT_INPUTS"]

            elif coverage_score < thresholds.conformity_acceptance:
                codes = ["CONFORMITY_BELOW_THRESHOLD"]
                cite(contract.get("assessments", []))

            else:
                codes = ["REVIEW_REQUIRED"]

    if not cited_evidence and known_ids:
        cited_evidence.add(
            "ev-form-incident-description"
            if "ev-form-incident-description" in known_ids
            else min(known_ids)
        )

    return {
        "decision": decision,
        "conformity_score": coverage_score,
        "risk_score": risk_score,
        "analysis_valid": valid,
        "cr_sufficiency": cr_sufficiency,
        "fa_sufficiency": fa_sufficiency,
        "compensation": compensation,
        "reason_codes": codes,
        "evidence_ids": sorted(cited_evidence & known_ids),
        "clause_ids": sorted(cited_clauses & clauses.keys()),
        "required_actions": [
            ACTIONS[code]
            for code in codes
            if code in ACTIONS
        ],
    }


def run_arbiter(evidence_store):
    from app.groq_reasoning import COHERENCE_AUDITOR, _component
    from EvidenceStore.evidence_store import update_evidence_store

    def update(store):
        key = "consistency" if "evidences" in store else "coherence_audit"
        store[key] = _component(COHERENCE_AUDITOR)["audit_coherence"](store)
        store["final_decision"] = arbitrate(store)
        return store

    return update_evidence_store(evidence_store, update)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-store", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run_arbiter(args.evidence_store)["final_decision"], ensure_ascii=False, indent=2, allow_nan=False))
