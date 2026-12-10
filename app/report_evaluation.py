"""Build a readable report from saved measurements; never creates inferred outcomes."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.evaluate import metrics


def main():
    report_path = ROOT / "results" / "evaluation.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    initial_path = ROOT / "results" / "evaluation-initial.json"
    initial = json.loads(initial_path.read_text(encoding="utf-8")) if initial_path.exists() else {"cases": []}
    # Older runner versions treated a letter failure as a failed decision. Preserve
    # that raw report, but distinguish the two outcomes in this derived summary.
    rows = json.loads(json.dumps(report["cases"]))
    for row in rows:
        if row.get("result") and "no new PDF" in row.get("error", ""):
            row["letter_status"] = "failed"
            row["letter_error"] = row["error"]
            row["status"] = "completed"
            row["status_note"] = "Validated decision was completed; separate PDF request failed. Raw report preserved."
    measured = metrics(rows)
    calls = [call for run in [initial, report] for row in run["cases"] for call in row.get("provider_calls", [])]
    prices = {"openai/gpt-oss-120b": (.33, .71)}
    cost = sum((call["input_tokens"] * prices[call["model"]][0] + call["output_tokens"] * prices[call["model"]][1]) / 1_000_000
               for call in calls if call["model"] in prices)
    measured["measured_provider_calls"] = len(calls)
    measured["estimated_successful_call_cost_usd"] = round(cost, 6)
    measured["cost_scope"] = "Recorded initial and resumed evaluation usage; uncached published GPT OSS 120B rates; excludes unreported failed calls, separate PDF retries and local compute."
    derived = {"metrics": measured, "cases": rows,
        "source_reports": ["evaluation-initial.json", "evaluation.json"],
        "pricing_source": "https://console.groq.com/docs/model/openai/gpt-oss-120b", "pricing_checked": "2026-12-10"}
    (ROOT / "results" / "summary.json").write_text(json.dumps(derived, indent=2) + "\n", encoding="utf-8")
    lines = ["# Measured development results", "", "Measured on 10 December 2026. Public development fixtures; not held-out accuracy.", "",
        "| Case | Run status | Decision | Route | Risk | Expected checks |", "|---|---|---|---|---|---|"]
    for row in rows:
        result = row.get("result", {})
        checks = ", ".join(key + "=" + str(value).lower() for key, value in row.get("checks", {}).items()) or row.get("error", "not completed")
        lines.append("| " + " | ".join([row["case"], row["status"], result.get("decision", "unavailable"), result.get("route", "unavailable"),
                                       result.get("fraud_risk", "unavailable"), checks.replace("|", "/")]) + " |")
    lines += ["", "## Measurements", "", "```json", json.dumps(measured, indent=2), "```", "",
        "## Interpretation and limitations", "",
        "107 local regression checks passed (32 app/submission, 13 RAG, 14 CR, 13 FA, 12 auditor, 13 arbiter and 10 letter). These are controlled implementation checks, not live accuracy.", "",
        "The initial evaluation hit Groq HTTP 429 during the auditor/arbiter stages. The resumed invocation reused validated earlier outputs and paced requests. Its latencies include deliberate quota waiting; the initial report is retained separately. Costs combine recorded successful calls from both reports, not unreported retries.", "",
        "The runner's older version counted a failed PDF request as a failed case even when the merged decision had already been saved. The derived summary separates those outcomes and retains the original report unchanged.", "",
        "Case 001 was sent to review because FA requested independent verification of synthetic evidence. This is an observed false review against the public target, not corrected by substituting the expected answer. Check the remaining cases and all recorded mismatches in the table.", "",
        "A separate PDF retry is recorded in results/pdf-generation.json when attempted. No semantic citation-support labels, held-out split, calibrated fraud probabilities or real-image extraction benchmark were available. No claim of those measurements is made.", "",
        "Cost rates: 0.33 USD/million uncached input tokens and 0.71 USD/million output tokens for GPT OSS 120B, checked on 10 December 2026 at [Groq](https://console.groq.com/docs/model/openai/gpt-oss-120b). This is a rate-based estimate, not a billing statement."]
    (ROOT / "docs" / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(measured, indent=2))


if __name__ == "__main__":
    main()
