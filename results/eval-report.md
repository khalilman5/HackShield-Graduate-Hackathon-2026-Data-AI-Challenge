# Evaluation report

All cases are synthetic and run offline.

## Labelled cases

| Metric | Value |
| --- | ---: |
| Cases | 4 |
| Decision accuracy | 100% |
| Route accuracy | 100% |
| Fraud level accuracy | 100% |
| Required citations present | 100% |
| Citation validity rate | 100% |
| Human review rate | 50% |
| Mean latency | 2.75 ms |
| p95 latency | 3.06 ms |

| Case | Decision | Route | Fraud | Eligible | Confidence |
| --- | --- | --- | --- | ---: | ---: |
| CLM-SYN-001 | covered | automatic | low | 1550 EUR | 0.95 |
| CLM-SYN-002 | undetermined | human_review | unknown | none | 0.80 |
| CLM-SYN-003 | undetermined | fraud_review | high | none | 0.90 |
| CLM-SYN-004 | not_covered | automatic | low | none | 0.80 |

## Held-out cases

| Metric | Value |
| --- | ---: |
| Cases | 10 |
| Decision accuracy | 100% |
| Route accuracy | 100% |
| Fraud level accuracy | 100% |
| Eligible amount accuracy | 100% (10 labelled) |
| Required citations present | 100% |
| Citation validity rate | 100% |
| Human review rate | 30% |
| Mean latency | 3.03 ms |
| p95 latency | 3.24 ms |

| Case | Decision | Route | Fraud | Eligible | Confidence |
| --- | --- | --- | --- | ---: | ---: |
| CLM-HOL-001 | covered | automatic | low | 1550 EUR | 0.95 |
| CLM-HOL-002 | covered | automatic | low | 700 EUR | 0.95 |
| CLM-HOL-003 | not_covered | automatic | low | none | 0.90 |
| CLM-HOL-004 | undetermined | human_review | unknown | none | 0.80 |
| CLM-HOL-005 | covered | automatic | low | 1350 EUR | 0.95 |
| CLM-HOL-006 | undetermined | fraud_review | medium | none | 0.90 |
| CLM-HOL-007 | not_covered | automatic | low | none | 0.95 |
| CLM-HOL-008 | undetermined | fraud_review | medium | none | 0.90 |
| CLM-HOL-009 | covered | automatic | low | 340 EUR | 0.95 |
| CLM-HOL-010 | not_covered | automatic | low | none | 0.95 |

## Fraud signal weights

| Signal | Weight |
| --- | ---: |
| amount_mismatch | 0.35 |
| estimate_predates_incident | 0.30 |
| incident_outside_policy_window | 0.15 |
| damage_zone_mismatch | 0.15 |

## Not measured

- no real-world claims: every case is synthetic
- no false-positive or false-negative fraud rate: the held-out set has no confirmed fraud labels
- no LLM cost or token count: the pipeline makes no model call
- the PDF agent handles the synthetic text estimate only, not scanned documents
- the image agent reads SVG text, not raster photos
