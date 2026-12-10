"""Evaluate on the labelled four and on the ten held-out cases.

Run: ``python scripts/evaluate.py``

Writes ``results/decision-<claim>.json`` for the labelled set,
``results/eval-report.json`` and ``results/eval-report.md``.

The held-out set was written after the decision rules were fixed and its expected
file was committed before the first run. Its disagreements are reported, not
hidden: see ``HOLDOUT_NOTES.md``.
"""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from app.agents.fraud import SIGNAL_WEIGHTS
from app.orchestrator import run_claim

REPO_ROOT = Path(__file__).resolve().parents[1]
LABELLED = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"
LABELLED_EXPECTED = REPO_ROOT / "data" / "synthetic-dataset" / "expected-results.json"
HOLDOUT = REPO_ROOT / "data" / "holdout" / "claims.json"
HOLDOUT_EXPECTED = REPO_ROOT / "data" / "holdout" / "expected-results.json"
RESULTS = REPO_ROOT / "results"


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def _run_set(claims: Path, expected_path: Path, write_outputs: bool) -> tuple[dict, list[dict]]:
    expected = {
        item["claim_id"]: item
        for item in json.loads(expected_path.read_text(encoding="utf-8"))
    }

    rows: list[dict] = []
    latencies: list[float] = []
    citation_ok = 0

    for claim_id, case in expected.items():
        started = time.perf_counter()
        result = run_claim(claims, claim_id=claim_id)
        latencies.append((time.perf_counter() - started) * 1000)
        decision = result.decision

        if write_outputs:
            RESULTS.mkdir(parents=True, exist_ok=True)
            (RESULTS / f"decision-{claim_id}.json").write_text(
                json.dumps(decision.as_dict(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        if result.citations.valid:
            citation_ok += 1

        expected_amount = case.get("eligible_amount_eur")
        amount = decision.eligible_amount_eur
        if "eligible_amount_eur" not in case:
            # The labelled file has no amount column; do not score it as a miss.
            amount_ok = None
        elif expected_amount is None:
            amount_ok = amount is None
        else:
            amount_ok = amount is not None and abs(amount - expected_amount) < 1.0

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
                "expected_amount_eur": expected_amount,
                "actual_amount_eur": amount,
                "amount_ok": amount_ok,
                "citations_ok": set(case["required_citations"]) <= set(decision.citations),
                "citations": decision.citations,
                "fraud_score": decision.fraud_score,
                "confidence": decision.confidence,
                "error_states": result.error_states,
                "latency_ms": round(latencies[-1], 2),
            }
        )

    metrics = _metrics(rows, latencies, citation_ok)
    return metrics, rows


def _metrics(rows: list[dict], latencies: list[float], citation_ok: int) -> dict:
    total = len(rows)
    ordered = sorted(latencies)
    p95_index = max(0, int(len(ordered) * 0.95) - 1)
    scored_amounts = [row for row in rows if row["amount_ok"] is not None]
    return {
        "cases": total,
        "decision_accuracy": sum(row["decision_ok"] for row in rows) / total,
        "route_accuracy": sum(row["route_ok"] for row in rows) / total,
        "fraud_level_accuracy": sum(row["fraud_ok"] for row in rows) / total,
        "amount_accuracy": (
            sum(row["amount_ok"] for row in scored_amounts) / len(scored_amounts)
            if scored_amounts
            else None
        ),
        "amount_cases": len(scored_amounts),
        "required_citations_present": sum(row["citations_ok"] for row in rows) / total,
        "citation_validity_rate": citation_ok / total,
        "human_review_rate": sum(row["actual_route"] != "automatic" for row in rows) / total,
        "mean_latency_ms": round(statistics.mean(latencies), 2),
        "p95_latency_ms": round(ordered[p95_index], 2),
        "max_latency_ms": round(max(latencies), 2),
        "samples": len(latencies),
    }


def main() -> int:
    labelled_metrics, labelled_rows = _run_set(LABELLED, LABELLED_EXPECTED, True)
    holdout_metrics, holdout_rows = _run_set(HOLDOUT, HOLDOUT_EXPECTED, False)

    report = {
        "labelled": {"metrics": labelled_metrics, "rows": labelled_rows},
        "holdout": {"metrics": holdout_metrics, "rows": holdout_rows},
        "signal_weights": SIGNAL_WEIGHTS,
        "unmeasured": [
            "no real-world claims: every case is synthetic",
            "no false-positive or false-negative fraud rate: the held-out set has no confirmed fraud labels",
            "no LLM cost or token count: the pipeline makes no model call",
            "the PDF agent handles the synthetic text estimate only, not scanned documents",
            "the image agent reads SVG text, not raster photos",
        ],
    }

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "eval-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    text = _markdown(report)
    (RESULTS / "eval-report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def _markdown(report: dict) -> str:
    lines = ["# Evaluation report", "", "All cases are synthetic and run offline.", ""]
    for section, title in (("labelled", "Labelled cases"), ("holdout", "Held-out cases")):
        metrics = report[section]["metrics"]
        rows = report[section]["rows"]
        lines.append(f"## {title}")
        lines.append("")
        lines.append("| Metric | Value |")
        lines.append("| --- | ---: |")
        lines.append(f"| Cases | {metrics['cases']} |")
        lines.append(f"| Decision accuracy | {_pct(metrics['decision_accuracy'])} |")
        lines.append(f"| Route accuracy | {_pct(metrics['route_accuracy'])} |")
        lines.append(f"| Fraud level accuracy | {_pct(metrics['fraud_level_accuracy'])} |")
        if metrics.get("amount_accuracy") is not None:
            lines.append(
                f"| Eligible amount accuracy | {_pct(metrics['amount_accuracy'])} "
                f"({metrics['amount_cases']} labelled) |"
            )
        lines.append(
            f"| Required citations present | {_pct(metrics['required_citations_present'])} |"
        )
        lines.append(f"| Citation validity rate | {_pct(metrics['citation_validity_rate'])} |")
        lines.append(f"| Human review rate | {_pct(metrics['human_review_rate'])} |")
        lines.append(f"| Mean latency | {metrics['mean_latency_ms']} ms |")
        lines.append(f"| p95 latency | {metrics['p95_latency_ms']} ms |")
        lines.append("")
        lines.append("| Case | Decision | Route | Fraud | Eligible | Confidence |")
        lines.append("| --- | --- | --- | --- | ---: | ---: |")
        for row in rows:
            amount = (
                f"{row['actual_amount_eur']:.0f} EUR"
                if row["actual_amount_eur"] is not None
                else "none"
            )
            lines.append(
                f"| {row['claim_id']} | {row['actual_decision']} | {row['actual_route']} "
                f"| {row['actual_fraud']} | {amount} | {row['confidence']:.2f} |"
            )
        lines.append("")

    lines.append("## Fraud signal weights")
    lines.append("")
    lines.append("| Signal | Weight |")
    lines.append("| --- | ---: |")
    for code, weight in report["signal_weights"].items():
        lines.append(f"| {code} | {weight:.2f} |")
    lines.append("")
    lines.append("## Not measured")
    lines.append("")
    for item in report["unmeasured"]:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
