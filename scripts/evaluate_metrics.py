"""Generate the published Metrics page snapshot from local benchmarks."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
from statistics import mean

from app.groq_reasoning import _retriever
from app.llm import offline
from app.orchestrator import run_claim
from app.readers.pdf_reader import facts_from_text, read_document
from app.reasoning_policy import load_thresholds
from app.adapters import parse_amount


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
DATA = ROOT / "data/synthetic-dataset"

# Selected condition labels read from the organizer fixtures and policy.
CONDITION_LABELS = {
    "CLM-SYN-001": {"C-01-policy-dates": "supported", "C-03-damage-evidence": "supported"},
    "CLM-SYN-002": {"C-01-policy-dates": "supported", "C-03-damage-evidence": "insufficient"},
    "CLM-SYN-003": {"C-01-policy-dates": "supported"},
    "CLM-SYN-004": {"C-02-no-mechanical-exclusion": "violated"},
}


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def edit_distance(reference, prediction):
    row = list(range(len(prediction) + 1))
    for index, token in enumerate(reference, 1):
        next_row = [index]
        for position, other in enumerate(prediction, 1):
            next_row.append(min(next_row[-1] + 1, row[position] + 1, row[position - 1] + (token != other)))
        row = next_row
    return row[-1]


def evaluate_ocr():
    from PIL import Image, ImageDraw, ImageFont

    samples = [
        ("Repair estimate\nZone: left front door\nTotal amount: 1850 EUR\nEstimate date: 2026-11-18", 1850, "2026-11-18"),
        ("Devis de réparation\nZone: portière avant gauche\nMontant total TTC: 920 EUR\nDate du devis: 2026-11-20", 920, "2026-11-20"),
    ]
    characters = words = char_errors = word_errors = correct_fields = failed = 0
    for reference, expected_amount, expected_date in samples:
        with Image.new("RGB", (1000, 440), "white") as image, BytesIO() as buffer:
            ImageDraw.Draw(image).multiline_text((65, 60), reference, font=ImageFont.load_default(size=34),
                                                fill="black", spacing=18)
            image.save(buffer, format="PDF", resolution=150)
            buffer.seek(0)
            page = read_document(buffer, use_ocr=True)["pages"][0]
        failed += page["status"] != "ocr"
        expected, actual = " ".join(reference.split()), " ".join(page["text"].split())
        characters += len(expected)
        words += len(expected.split())
        char_errors += edit_distance(expected, actual)
        word_errors += edit_distance(expected.split(), actual.split())
        facts = facts_from_text(actual)
        correct_fields += parse_amount(facts.get("estimate_amount", {}).get("value", "")) == expected_amount
        correct_fields += facts.get("estimate_date", {}).get("value") == expected_date
    return {"pages": len(samples), "ocr_failures": failed, "character_error_rate": char_errors / characters,
            "word_error_rate": word_errors / words, "fields_correct": correct_fields, "fields_total": len(samples) * 2}


def evaluate():
    cv = _json(RESULTS / "cv-validation.json")
    weights = ROOT / "agent/Image agent/image_agent/weights/claimlens_best.pt"
    if weights.is_file():
        with weights.open("rb") as asset:
            if hashlib.file_digest(asset, "sha256").hexdigest() != cv["checkpoint_sha256"]:
                raise ValueError("CV metrics describe a different checkpoint.")
    expectations = _json(DATA / "expected-results.json")
    thresholds = load_thresholds()
    examples, cr_checks, recall_at_3, recall_at_12 = [], [], [], []
    with offline():
        for expected in expectations:
            claim = expected["claim_id"]
            run = run_claim(DATA / "claims.json", claim_id=claim, local_reasoning=True)
            final, contract = run.reasoning["final_decision"], run.reasoning["contract_reasoning"]
            evidence = run.store.model_dump(mode="json")
            evidence["evidences"] = [row for row in evidence["evidences"] if row["source_type"] != "contract"]
            retrieval = _retriever().retrieve(evidence, purpose="RC", top_k=12)["results"]["RC"]["clauses"]
            relevant = set(expected["required_citations"])
            for k, values in ((3, recall_at_3), (12, recall_at_12)):
                found = {row.get("contract_clause_id", row["clause_id"]) for row in retrieval[:k]}
                values.append(len(relevant & found) / len(relevant))
            for condition, target in CONDITION_LABELS[claim].items():
                assessed = next(row for row in contract["assessments"] if row["condition_id"] == condition)
                score = assessed["conformity_score"]
                actual = "insufficient" if score is None else "supported" if score > thresholds.mandatory_support else "low_support"
                if condition == "C-02-no-mechanical-exclusion" and score == 0:
                    actual = "violated"
                cr_checks.append({"claim_id": claim, "condition_id": condition, "expected": target, "actual": actual})
            target = expected["route"] if expected["coverage_decision"] == "undetermined" else expected["coverage_decision"]
            examples.append({"claim_id": claim, "expected": target, "actual": final["decision"],
                             "conformity": final["conformity_score"], "risk": final["risk_score"],
                             "cr_sufficiency": final["cr_sufficiency"], "fa_sufficiency": final["fa_sufficiency"],
                             "critical_pairs": len(run.reasoning["consistency"]["critical_contradictions"]),
                             "required_citations_match": relevant <= set(final["clause_ids"])})
    predicted = {row["claim_id"] for row in examples if row["actual"] == "fraud_review"}
    labelled = {row["claim_id"] for row in examples if row["expected"] == "fraud_review"}
    tp, fp, fn = len(predicted & labelled), len(predicted - labelled), len(labelled - predicted)
    return {"cv": cv, "ocr": evaluate_ocr(),
            "rag": {"cases": len(examples), "recall_at_3": mean(recall_at_3), "recall_at_12": mean(recall_at_12)},
            "cr": {"checked": len(cr_checks), "matched": sum(row["expected"] == row["actual"] for row in cr_checks),
                   "conditions": cr_checks},
            "fa": {"precision": tp / (tp + fp) if tp + fp else None,
                   "recall": tp / (tp + fn) if tp + fn else None,
                   "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
                   "tp": tp, "fp": fp, "fn": fn, "tn": len(examples) - tp - fp - fn,
                   "review_threshold": thresholds.risk_review, "critical_threshold": thresholds.critical_contradiction},
            "cases": examples}


if __name__ == "__main__":
    output = RESULTS / "model-metrics.json"
    output.write_text(json.dumps(evaluate(), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(output)
