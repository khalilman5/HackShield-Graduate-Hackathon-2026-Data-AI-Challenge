# Measured development results

Measured on 10 December 2026. Public development fixtures; not held-out accuracy.

| Case | Run status | Decision | Route | Risk | Expected checks |
|---|---|---|---|---|---|
| CLM-SYN-001 | completed | undetermined | human_review | unknown | decision=false, route=false, fraud_risk=false, citations=false |
| CLM-SYN-002 | completed | undetermined | fraud_review | high | decision=true, route=false, fraud_risk=false, citations=true |
| CLM-SYN-003 | completed | undetermined | fraud_review | high | decision=true, route=true, fraud_risk=true, citations=false |
| CLM-SYN-004 | completed | undetermined | human_review | unknown | decision=false, route=false, fraud_risk=false, citations=true |
| CLM-SYN-001-missing-attachment | completed | undetermined | human_review | low | safe_review=true |

## Measurements

```json
{
  "attempted_cases": 5,
  "completed_cases": 5,
  "scored_cases": 4,
  "latency_scope": "Wall time of attempted runs, including failures; cold model loading included.",
  "mean_seconds": 79.74728,
  "p95_seconds": 126.0533,
  "confusion_matrix": {
    "covered -> undetermined": 1,
    "undetermined -> undetermined": 2,
    "not_covered -> undetermined": 1
  },
  "failures_by_stage": {},
  "not_measured": [
    "Held-out accuracy",
    "Vision/OCR extraction accuracy on organizer SVG/text fixtures",
    "Semantic citation support accuracy (requires human annotation)",
    "Score calibration"
  ],
  "split": "Public development fixtures; not a held-out benchmark.",
  "decision_accuracy": 0.5,
  "route_accuracy": 0.25,
  "fraud_risk_accuracy": 0.25,
  "citations_accuracy": 0.5,
  "review_rate": 1.0,
  "automatic_decision_precision": 0,
  "review_route_precision": 0.5,
  "false_positive_high_risk_cases": [
    "CLM-SYN-002"
  ],
  "false_negative_high_risk_cases": [],
  "citation_existence_rate": 1.0,
  "citation_existence_scope": "Completed stores passed the local reference validator; semantic support is not measured.",
  "fraud_score_distribution": [
    0,
    0.6,
    0.6,
    0.6
  ],
  "fraud_high_vs_other": {
    "tp": 1,
    "fp": 1,
    "fn": 0,
    "precision": 0.5,
    "recall": 1.0,
    "f1": 0.6666666666666666,
    "note": "Public labels are risk categories, not confirmed fraud labels; undefined ratios reported as zero."
  },
  "measured_provider_calls": 20,
  "estimated_successful_call_cost_usd": 0.036666,
  "cost_scope": "Recorded initial and resumed evaluation usage; uncached published GPT OSS 120B rates; excludes unreported failed calls, separate PDF retries and local compute."
}
```

## Interpretation and limitations

107 local regression checks passed (32 app/submission, 13 RAG, 14 CR, 13 FA, 12 auditor, 13 arbiter and 10 letter). These are controlled implementation checks, not live accuracy.

The initial evaluation hit Groq HTTP 429 during the auditor/arbiter stages. The resumed invocation reused validated earlier outputs and paced requests. Its latencies include deliberate quota waiting; the initial report is retained separately. Costs combine recorded successful calls from both reports, not unreported retries.

The runner's older version counted a failed PDF request as a failed case even when the merged decision had already been saved. The derived summary separates those outcomes and retains the original report unchanged.

Case 001 was sent to review because FA requested independent verification of synthetic evidence. This is an observed false review against the public target, not corrected by substituting the expected answer. Check the remaining cases and all recorded mismatches in the table.

A separate PDF retry is recorded in results/pdf-generation.json when attempted. No semantic citation-support labels, held-out split, calibrated fraud probabilities or real-image extraction benchmark were available. No claim of those measurements is made.

Cost rates: 0.33 USD/million uncached input tokens and 0.71 USD/million output tokens for GPT OSS 120B, checked on 10 December 2026 at [Groq](https://console.groq.com/docs/model/openai/gpt-oss-120b). This is a rate-based estimate, not a billing statement.
