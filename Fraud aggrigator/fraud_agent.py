"""Measure evidence contradictions using the same local NLI model as the Contract Reasoner."""

import argparse
from dataclasses import dataclass
from datetime import date
from itertools import combinations
import json
import math
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from EvidenceStore.evidence_store import agent_view, merge_analysis, validate_evidence_store

DECLARED_AMOUNT_FIELDS = ("declared_amount_eur", "estimated_amount_eur")
REPAIR_AMOUNT_FIELDS = ("amount_eur", "repair_amount_eur")
INCIDENT_DATE_FIELDS = ("incident_date", "accident_date")
ESTIMATE_DATE_FIELDS = ("estimate_date", "repair_estimate_date")
STRUCTURED_FIELDS = set(DECLARED_AMOUNT_FIELDS + REPAIR_AMOUNT_FIELDS + INCIDENT_DATE_FIELDS + ESTIMATE_DATE_FIELDS)
STATEMENT_FIELDS = ("description", "collision_description", "transcript", "statement", "text")
SEMANTIC_FIELDS = {
    "incident_type": "The reported incident type is {}.",
    "damage_type": "The reported damage type is {}.",
    "damage_type_CV": "The visual detector identified {}.",
    "damage_zone": "The documented damage area is {}.",
    "zone": "The documented damage area is {}.",
    "damaged_parts": "The documented damaged parts are {}.",
    "incident_location": "The incident was reported at {}.",
    "location": "The incident was reported at {}.",
}


@dataclass(frozen=True)
class ComparisonRules:
    amount_floor_eur: float = 250.0
    amount_relative_difference: float = 0.25
    incident_date_tolerance_days: int = 0
    estimate_date_tolerance_days: int = 0

    def __post_init__(self):
        if not _number(self.amount_floor_eur) or self.amount_floor_eur < 0:
            raise ValueError("Fraud amount floor must be finite and nonnegative.")
        if not _number(self.amount_relative_difference) or self.amount_relative_difference < 0:
            raise ValueError("Fraud relative amount threshold must be finite and nonnegative.")
        for days in (self.incident_date_tolerance_days, self.estimate_date_tolerance_days):
            if type(days) is not int or days < 0:
                raise ValueError("Fraud date tolerances must be nonnegative integers.")

    @classmethod
    def configured(cls):
        return cls(
            amount_floor_eur=float(os.environ.get("VERICLAIM_FA_AMOUNT_FLOOR_EUR", "250")),
            amount_relative_difference=float(os.environ.get("VERICLAIM_FA_AMOUNT_RELATIVE_DIFFERENCE", "0.25")),
            incident_date_tolerance_days=int(os.environ.get("VERICLAIM_FA_INCIDENT_DATE_TOLERANCE_DAYS", "0")),
            estimate_date_tolerance_days=int(os.environ.get("VERICLAIM_FA_ESTIMATE_DATE_TOLERANCE_DAYS", "0")),
        )


def _number(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def _date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _field(data, key):
    value = data.get(key)
    return value.get("value") if isinstance(value, dict) else value


def _amount(data, fields):
    for key in fields:
        amount = _field(data, key)
        if _number(amount) and amount >= 0:
            return amount
    return None


def _first_date(data, fields):
    return next((day for key in fields if (day := _date(_field(data, key))) is not None), None)


def _context_only(data):
    return (
        data.get("source_type") == "contract"
        or any(key in data for key in ("policy_id", "effective_from", "effective_to", "deductible_eur"))
        or data.get("finding") in {"clear", "no_detection", "unconfirmed_prediction"}
    )


def _deterministic(first, second, rules):
    checks = []
    for declared_row, repair_row in ((first, second), (second, first)):
        declared = _amount(declared_row, DECLARED_AMOUNT_FIELDS)
        repair = _amount(repair_row, REPAIR_AMOUNT_FIELDS)
        if declared is not None and repair is not None:
            low, high = sorted((declared, repair))
            difference = high - low
            checks.append(difference > 0 and difference >= rules.amount_floor_eur
                          and difference > low * rules.amount_relative_difference)

    first_incident, second_incident = (_first_date(item, INCIDENT_DATE_FIELDS) for item in (first, second))
    first_estimate, second_estimate = (_first_date(item, ESTIMATE_DATE_FIELDS) for item in (first, second))
    if first_incident is not None and second_incident is not None:
        checks.append(abs((first_incident - second_incident).days) > rules.incident_date_tolerance_days)
    for incident, estimate in ((first_incident, second_estimate), (second_incident, first_estimate)):
        if incident is not None and estimate is not None:
            checks.append((incident - estimate).days > rules.estimate_date_tolerance_days)
    return float(any(checks)) if checks else None


def _premise(data):
    descriptions = [
        value.strip() for field in STATEMENT_FIELDS
        if isinstance(value := _field(data, field), str) and value.strip()
    ]
    descriptions.extend(
        template.format(value.strip().replace("_", " ")) for field, template in SEMANTIC_FIELDS.items()
        if isinstance(value := _field(data, field), str) and value.strip()
    )
    if descriptions:
        return ". ".join(dict.fromkeys(descriptions))
    # A structured-only row has no comparable semantic assertion once its typed
    # fields have been checked. Ignore generic extraction placeholders as well.
    if STRUCTURED_FIELDS.intersection(data) or "text_agent_output" in data:
        return ""
    claim = data.get("claim")
    return claim.strip() if isinstance(claim, str) else ""


def _direction_score(scores):
    if len(scores) != 3 or any(not _number(score) or not 0 <= score <= 1 for score in scores):
        raise RuntimeError("Local NLI returned invalid inference scores.")
    entailment, neutral, contradiction = scores
    if neutral >= max(entailment, contradiction):
        return None
    return max(0.0, contradiction - entailment), contradiction


def assess_fraud(store, inference=None, rules=None):
    """Return net pair risk and preserve each pair's original contradiction score."""
    if inference is None:
        from app.groq_reasoning import predict_nli

        inference = predict_nli
    rules = rules if rules is not None else ComparisonRules.configured()
    view = agent_view(store)
    if not isinstance(view, dict) or not isinstance(view.get("evidence"), list):
        raise ValueError("EvidenceStore needs an evidence list.")
    indexed = {}
    for row in view["evidence"]:
        if not isinstance(row, dict):
            raise ValueError("Each evidence row needs an ID and structured data.")
        evidence_id, data = row.get("evidence_id"), row.get("data")
        if not isinstance(evidence_id, str) or not evidence_id.strip() or not isinstance(data, dict):
            raise ValueError("Each evidence row needs an ID and structured data.")
        if evidence_id in indexed and indexed[evidence_id] != data:
            raise ValueError(f"Conflicting rows share evidence ID {evidence_id}.")
        indexed[evidence_id] = data

    comparisons = []
    pending = []

    def run_batch():
        pairs = [pair for _, forward, reverse in pending for pair in (forward, reverse)]
        predictions = list(inference(pairs))
        if len(predictions) != len(pairs):
            raise RuntimeError("Local NLI returned the wrong number of pair directions.")
        for index, (comparison, _, _) in enumerate(pending):
            directions = [_direction_score(scores) for scores in predictions[2 * index:2 * index + 2]]
            valid = [score for score in directions if score is not None]
            if valid:
                net_scores, raw_scores = zip(*valid)
                comparison.update(status="assessed", risk_score=math.fsum(net_scores) / len(valid),
                                  contradiction_score=math.fsum(raw_scores) / len(valid))
        pending.clear()

    for first_id, second_id in combinations(sorted(indexed), 2):
        first, second = indexed[first_id], indexed[second_id]
        comparison = {"evidence_ids": [first_id, second_id], "risk_score": None,
                      "contradiction_score": None, "status": "insufficient"}
        comparisons.append(comparison)
        if _context_only(first) or _context_only(second):
            continue
        score = _deterministic(first, second, rules)
        if score is not None:
            comparison.update(status="assessed", risk_score=score, contradiction_score=score)
            continue
        premise, hypothesis = _premise(first), _premise(second)
        if premise and hypothesis:
            pending.append((comparison, (premise, hypothesis), (hypothesis, premise)))
            if len(pending) == 16:
                run_batch()
    if pending:
        run_batch()

    valid = [item["risk_score"] for item in comparisons if item["status"] == "assessed"]
    return {"comparisons": comparisons, "risk_score": math.fsum(valid) / len(valid) if valid else None}


def run_fraud(evidence_store, inference=None, rules=None):
    """Add the completed FA output to the standalone EvidenceStore."""
    from agent.RAG.rag import read_json, save_json

    path = Path(evidence_store).resolve(strict=True)
    original = read_json(path)
    result = assess_fraud(original, inference, rules)
    lock = path.with_name(path.name + ".lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Another writer holds the EvidenceStore lock. Retry after it finishes.") from None
    os.close(descriptor)
    try:
        current = read_json(path)
        if any(current.get(key) != original.get(key) for key in ("claim_id", "evidence", "evidences")):
            raise ValueError("Claim evidence changed during assessment. Run the Fraud Aggregator again.")
        merge_analysis(current, "fraud_analysis", result)
        if "evidences" in current:
            validate_evidence_store(current)
        save_json(path, current)
        return current
    finally:
        lock.unlink(missing_ok=True)


def evaluate():
    from app.llm import offline
    from app.orchestrator import run_claim

    dataset = ROOT / "data" / "synthetic-dataset"
    claims = json.loads((dataset / "claims.json").read_text(encoding="utf-8"))
    results = []
    with offline():
        for claim in claims:
            claim_id = claim["claim_id"]
            store = run_claim(dataset / "claims.json", claim_id=claim_id).store.model_dump(mode="json")
            store["evidences"] = [row for row in store["evidences"] if row["source_type"] != "contract"]
            result = assess_fraud(store)
            merge_analysis(store, "fraud_analysis", result)
            validate_evidence_store(store)
            results.append({"claim_id": claim_id, **result})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-store", type=Path)
    parser.add_argument("--evaluate", action="store_true")
    args = parser.parse_args()
    try:
        if args.evaluate:
            result = evaluate()
        elif args.evidence_store:
            result = agent_view(run_fraud(args.evidence_store))["fraud_analysis"]
        else:
            parser.error("provide --evidence-store or --evaluate")
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, RuntimeError, KeyError, ImportError) as error:
        parser.exit(1, f"Fraud Aggregator failed: {error}\n")


if __name__ == "__main__":
    main()
