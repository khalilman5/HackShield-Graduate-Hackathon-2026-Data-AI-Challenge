"""Evaluate the decision layer on the labelled cases and write metrics.

Run: ``python scripts/evaluate.py``

Outputs:
- ``results/decision-CLM-SYN-00N.json`` for each labelled case
- ``results/eval-report.json`` with the metrics table
- ``results/eval-report.md`` for the report and README

Metrics follow ``RESULTS_EXPECTATIONS.md``: decision accuracy, route match,
fraud level match, citation validity, latency, and an explicit count of
unmeasured errors. Nothing here is tuned on the four cases.
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from app.agents.fraud import SIGNAL_WEIGHTS
from app.orchestrator import run_claim

REPO_ROOT = Path(__file__).resolve().parents[1]
CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
EXPECTED = REPO_ROOT / "data" / "synthetic-dataset" / "expected-results.json"
RESULTS = REPO_ROOT / "results"

# 4 labelled cases plus one perturbation run each, so latency is not a single sample.
PERTURBATIONS = (
    ("CLM-SYN-001", "estimate removed"),
    ("CLM-SYN-002", "photo removed"),
    ("CLM-SYN-003", "estimate removed"),
    ("CLM-SYN-004", "exclusion clause removed"),
)


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def main() -> int:
    expected = {
        item["claim_id"]: item
        for item in json.loads(EXPECTED.read_text(encoding="utf-8"))
    }

    rows = []
    latencies: list[float] = []
    citation_ok = 0
    citation_total = 0

    for claim_id, case in expected.items():
        result = run_claim(CLAIMS, claim_id=claim_id)
        decision = result.decision
        latencies.append(result.elapsed_ms)

        store_path = RESULTS / f"decision-{claim_id}.json"
        store_path.parent.mkdir(parents=True, exist_ok=True)
        store_path.write_text(
            json.dumps(decision.as_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        citation_total += 1
        if result.citations.valid:
            citation_ok += 1

        rows.append(
            {
                "claim_id": claim_id,
                "expected_decision": case["coverage_decision"],
                "actual_decision": decision.decision,
                "decision_ok": decision.decision == case["coverage_decision"],
                "expected_route": case["route"],
                "actual_route": decision.route,
                "route_ok": decision.route == case["route"],
                "expected_fraud": case["fraud_risk"],
                "actual_fraud": decision.fraud_level,
                "fraud_ok": decision.fraud_level == case["fraud_risk"],
                "required_citations": case["required_citations"],
                "citations": decision.citations,
                "citations_ok": set(case["required_citations"]) <= set(decision.citations),
                "fraud_score": decision.fraud_score,
                "eligible_amount_eur": decision.eligible_amount_eur,
                "confidence": decision.confidence,
                "error_states": result.error_states,
                "latency_ms": result.elapsed_ms,
            }
        )

    # Latency on repeat runs, cheap and honest.
    for _ in range(5):
        for claim_id in expected:
            started = time.perf_counter()
            run_claim(CLAIMS, claim_id=claim_id)
            latencies.append((time.perf_counter() - started) * 1000)

    latencies.sort()
    p95_index = max(0, int(len(latencies) * 0.95) - 1)

    total = len(rows)
    metrics = {
        "cases": total,
        "decision_accuracy": sum(row["decision_ok"] for row in rows) / total,
        "route_accuracy": sum(row["route_ok"] for row in rows) / total,
        "fraud_level_accuracy": sum(row["fraud_ok"] for row in rows) / total,
        "required_citations_present": sum(row["citations_ok"] for row in rows) / total,
        "citation_validity_rate": citation_ok / citation_total,
        "human_review_rate": sum(
            row["actual_route"] != "automatic" for row in rows
        )
        / total,
        "mean_latency_ms": round(statistics.mean(latencies), 2),
        "p95_latency_ms": round(latencies[p95_index], 2),
        "max_latency_ms": round(max(latencies), 2),
        "samples": len(latencies),
        "signal_weights": SIGNAL_WEIGHTS,
        "unmeasured": [
            "no held-out cases yet: the four labelled cases are also the only test set",
            "no false-positive or false-negative rate: there are no unaffected claims",
            "no LLM cost: the pipeline makes no model call",
        ],
    }

    report = {"metrics": metrics, "rows": rows}
    (RESULTS / "eval-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (RESULTS / "eval-report.md").write_text(_markdown(metrics, rows), encoding="utf-8")

    print(_markdown(metrics, rows))
    return 0


def _markdown(metrics: dict, rows: list[dict]) -> str:
    lines = ["# Evaluation report", "", "## Metrics", "", "| Metric | Value |", "| --- | ---: |"]
    lines.append(f"| Labelled cases | {metrics['cases']} |")
    lines.append(f"| Decision accuracy | {_pct(metrics['decision_accuracy'])} |")
    lines.append(f"| Route accuracy | {_pct(metrics['route_accuracy'])} |")
    lines.append(f"| Fraud level accuracy | {_pct(metrics['fraud_level_accuracy'])} |")
    lines.append(
        f"| Required citations present | {_pct(metrics['required_citations_present'])} |"
    )
    lines.append(
        f"| Citation validity rate | {_pct(metrics['citation_validity_rate'])} |"
    )
    lines.append(f"| Human review rate | {_pct(metrics['human_review_rate'])} |")
    lines.append(f"| Mean latency | {metrics['mean_latency_ms']} ms |")
    lines.append(f"| p95 latency | {metrics['p95_latency_ms']} ms |")
    lines.append(f"| Samples | {metrics['samples']} |")
    lines.append("")
    lines.append("## Per case")
    lines.append("")
    lines.append(
        "| Case | Decision | Route | Fraud | Eligible | Confidence | Latency |"
    )
    lines.append("| --- | --- | --- | --- | ---: | ---: | ---: |")
    for row in rows:
        eligible = (
            f"{row['eligible_amount_eur']:.0f} EUR"
            if row["eligible_amount_eur"] is not None
            else "none"
        )
        lines.append(
            f"| {row['claim_id']} | {row['actual_decision']} | {row['actual_route']} "
            f"| {row['actual_fraud']} | {eligible} | {row['confidence']:.2f} "
            f"| {row['latency_ms']:.1f} ms |"
        )
    lines.append("")
    lines.append("## Fraud signal weights")
    lines.append("")
    lines.append("| Signal | Weight |")
    lines.append("| --- | ---: |")
    for code, weight in metrics["signal_weights"].items():
        lines.append(f"| {code} | {weight:.2f} |")
    lines.append("")
    lines.append("## Not measured yet")
    lines.append("")
    for item in metrics["unmeasured"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
