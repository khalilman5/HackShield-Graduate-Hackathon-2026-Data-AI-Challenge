# Evaluation report

## Metrics

| Metric | Value |
| --- | ---: |
| Labelled cases | 4 |
| Decision accuracy | 100% |
| Route accuracy | 100% |
| Fraud level accuracy | 100% |
| Required citations present | 100% |
| Citation validity rate | 100% |
| Human review rate | 50% |
| Mean latency | 5.44 ms |
| p95 latency | 8.03 ms |
| Samples | 24 |

## Per case

| Case | Decision | Route | Fraud | Eligible | Confidence | Latency |
| --- | --- | --- | --- | ---: | ---: | ---: |
| CLM-SYN-001 | covered | automatic | low | 1550 EUR | 0.95 | 8.0 ms |
| CLM-SYN-002 | undetermined | human_review | unknown | none | 0.80 | 7.8 ms |
| CLM-SYN-003 | undetermined | fraud_review | high | none | 0.90 | 11.6 ms |
| CLM-SYN-004 | not_covered | automatic | low | none | 0.80 | 4.4 ms |

## Fraud signal weights

| Signal | Weight |
| --- | ---: |
| amount_mismatch | 0.35 |
| estimate_predates_incident | 0.30 |
| incident_outside_policy_window | 0.15 |
| damage_zone_mismatch | 0.15 |

## Not measured yet

- no held-out cases yet: the four labelled cases are also the only test set
- no false-positive or false-negative rate: there are no unaffected claims
- no LLM cost: the pipeline makes no model call
