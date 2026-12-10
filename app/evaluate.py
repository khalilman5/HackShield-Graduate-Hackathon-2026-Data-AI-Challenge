"""Run official development cases and one perturbation; never feed labels to agents."""
import argparse
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.observability import collect
from app.orchestrator import analysis_components, analyze_store
from app.synthetic_intake import DATASET, build_synthetic_store


def summary(store):
    result = store["final_decision"]
    return {"claim_id": store["claim_id"], "decision": result["coverage_decision"],
        "route": result["route"], "fraud_score": store["fraud"]["score"],
        "fraud_risk": result["fraud_risk"], "fraud_signals": store["fraud"]["signals"],
        "citations": list(dict.fromkeys([identifier for reason in result.get("reasons", [])
            for identifier in reason.get("evidence_ids", [])] + result["required_citations"])),
        **({"eligible_amount_eur": result["eligible_amount_eur"]} if "eligible_amount_eur" in result else {}),
        **({"confidence": result["confidence"], "confidence_basis": result["confidence_basis"]} if "confidence" in result else {}),
        "needs_human_review": result["decision"] == "human_review", "explanation": result["summary"]}


def metrics(rows):
    scored = [row for row in rows if row["status"] == "completed" and "checks" in row and not row.get("perturbed")]
    timings = sorted(row["seconds"] for row in rows)
    completed = [row for row in rows if row["status"] == "completed"]
    confusion = {}
    for row in scored:
        key = row["expected"]["coverage_decision"] + " -> " + row["result"]["decision"]
        confusion[key] = confusion.get(key, 0) + 1
    output = {"attempted_cases": len(rows), "completed_cases": len(completed), "scored_cases": len(scored),
        "latency_scope": "Wall time of attempted runs, including failures; cold model loading included.",
        "mean_seconds": sum(timings) / len(timings) if timings else 0,
        "p95_seconds": timings[max(0, math.ceil(.95 * len(timings)) - 1)] if timings else 0,
        "confusion_matrix": confusion, "failures_by_stage": {},
        "not_measured": ["Held-out accuracy", "Vision/OCR extraction accuracy on organizer SVG/text fixtures",
                         "Semantic citation support accuracy (requires human annotation)", "Score calibration"],
        "split": "Public development fixtures; not a held-out benchmark."}
    for row in rows:
        if row["status"] != "completed":
            key = row.get("failed_stage", "setup")
            output["failures_by_stage"][key] = output["failures_by_stage"].get(key, 0) + 1
    if scored:
        for key in ["decision", "route", "fraud_risk", "citations"]:
            output[key + "_accuracy"] = sum(row["checks"][key] for row in scored) / len(scored)
        output["review_rate"] = sum(row["result"]["needs_human_review"] for row in scored) / len(scored)
        automatic = [row for row in scored if row["result"]["route"] == "automatic"]
        reviewed = [row for row in scored if row["result"]["needs_human_review"]]
        output["automatic_decision_precision"] = sum(row["checks"]["decision"] and row["checks"]["route"] for row in automatic) / len(automatic) if automatic else 0
        output["review_route_precision"] = sum(row["expected"]["route"] != "automatic" for row in reviewed) / len(reviewed) if reviewed else 0
        output["false_positive_high_risk_cases"] = [row["case"] for row in scored if row["result"]["fraud_risk"] == "high" and row["expected"]["fraud_risk"] != "high"]
        output["false_negative_high_risk_cases"] = [row["case"] for row in scored if row["result"]["fraud_risk"] != "high" and row["expected"]["fraud_risk"] == "high"]
        output["citation_existence_rate"] = 1.0
        output["citation_existence_scope"] = "Completed stores passed the local reference validator; semantic support is not measured."
        output["fraud_score_distribution"] = [row["result"]["fraud_score"] for row in scored]
        tp = sum(row["expected"]["fraud_risk"] == "high" and row["result"]["fraud_risk"] == "high" for row in scored)
        fp = sum(row["expected"]["fraud_risk"] != "high" and row["result"]["fraud_risk"] == "high" for row in scored)
        fn = sum(row["expected"]["fraud_risk"] == "high" and row["result"]["fraud_risk"] != "high" for row in scored)
        output["fraud_high_vs_other"] = {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else 0,
            "recall": tp / (tp + fn) if tp + fn else 0,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0,
            "note": "Public labels are risk categories, not confirmed fraud labels; undefined ratios reported as zero."}
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    parser.add_argument("--claim-id", help="Optionally run a single public case plus its removed-attachment perturbation.")
    parser.add_argument("--letter", action="store_true", help="Also generate the PDF for the first successful case.")
    parser.add_argument("--input-usd-per-million", type=float)
    parser.add_argument("--output-usd-per-million", type=float)
    parser.add_argument("--request-interval", type=float, default=0, help="Minimum seconds between Groq requests for low-quota accounts.")
    parser.add_argument("--resume", action="store_true", help="Reuse validated partial stages from this output directory, with unchanged fixtures only.")
    args = parser.parse_args()
    for value in [args.request_interval, args.input_usd_per_million, args.output_usd_per_million]:
        if value is not None and (not math.isfinite(value) or value < 0):
            parser.error("Intervals and prices must be nonnegative finite numbers.")
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ["GROQ_REQUEST_INTERVAL_SECONDS"] = str(args.request_interval)
    claims = json.loads((DATASET / "claims.json").read_text(encoding="utf-8"))
    if args.claim_id:
        claims = [claim for claim in claims if claim["claim_id"] == args.claim_id]
        if not claims:
            parser.error("Unknown official claim ID.")
    expected = {row["claim_id"]: row for row in json.loads((DATASET / "expected-results.json").read_text(encoding="utf-8"))}
    rows = []
    components = analysis_components()
    cases = [(claim, False) for claim in claims] + [(deepcopy(claims[0]), True)]
    for claim, perturbed in cases:
        name = claim["claim_id"] + ("-missing-attachment" if perturbed else "")
        print(f"Evaluating {name}", file=sys.stderr, flush=True)
        row = {"case": name, "perturbed": perturbed, "status": "failed"}
        started = perf_counter()
        store = build_synthetic_store(claim, components["builder"], remove_attachment=perturbed)
        partial_path = args.output / (name + "-partial.json")
        if args.resume and partial_path.is_file():
            store = json.loads(partial_path.read_text(encoding="utf-8"))
            components["builder"]["validate_evidence_store"](store)
            store.pop("final_decision", None)
            store.pop("pipeline_status", None)
            store["processing_errors"] = [error for error in store.get("processing_errors", []) if error["stage"] == "intake"]
        try:
            with collect(row):
                store = analyze_store(store, components, output=args.output / (name + "-EvidenceStore.json"), generate_letter=False, resume=args.resume)
                components["builder"]["validate_evidence_store"](store)
                row["status"] = "completed"
                row["result"] = summary(store)
                target = expected[claim["claim_id"]]
                row["expected"] = target
                row["checks"] = {"decision": row["result"]["decision"] == target["coverage_decision"],
                    "route": row["result"]["route"] == target["route"],
                    "fraud_risk": row["result"]["fraud_risk"] == target["fraud_risk"],
                    "citations": set(target["required_citations"]) <= set(row["result"]["citations"])}
                if perturbed:
                    row["checks"] = {"safe_review": row["result"]["needs_human_review"]}
                if not perturbed and not (args.output / "example-decision.json").exists():
                    (args.output / "example-decision.json").write_text(json.dumps(row["result"], indent=2) + "\n", encoding="utf-8")
                    components["builder"]["save_evidence_store"](store, ROOT / "EvidenceStore" / "EvidenceStore.json")
                    if args.letter:
                        from app.observability import stage
                        try:
                            with stage("letter"):
                                components["letter"]["generate_output_pdf"](store)
                            row["letter_status"] = "completed"
                        except Exception as error:
                            row["letter_status"] = "failed"
                            row["letter_error"] = str(error)
        except Exception as error:
            row["status"] = "failed"
            row["error"] = str(error)
            row["failed_stage"] = getattr(error, "failed_stage", "rag_or_output")
            components["builder"]["save_evidence_store"](getattr(error, "partial_store", store), args.output / (name + "-partial.json"))
        row["seconds"] = round(perf_counter() - started, 4)
        if args.input_usd_per_million is not None and args.output_usd_per_million is not None:
            row["estimated_cost_usd"] = sum(call["input_tokens"] * args.input_usd_per_million + call["output_tokens"] * args.output_usd_per_million
                for call in row.get("provider_calls", [])) / 1_000_000
            row["cost_note"] = "User-supplied rates; excludes failed requests without usage, local compute and storage."
        else:
            row["cost_status"] = "Token usage recorded where available; supply both model-specific price flags for an estimate."
        rows.append(row)
        report = {"protocol": "Official public development set plus removed attachment. No target labels enter agent inputs.",
                  "cases": rows, "metrics": metrics(rows)}
        (args.output / "evaluation.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    failed = any(row["status"] != "completed" or not all(row.get("checks", {}).values()) for row in rows)
    print(json.dumps(metrics(rows), indent=2))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
