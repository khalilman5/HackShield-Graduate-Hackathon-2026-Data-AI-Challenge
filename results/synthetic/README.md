# Synthetic dataset test results

[organizer-cases.json](organizer-cases.json) contains the current local NLI run on the four organizer fixtures. It records expected and actual decisions, compensation, scores, evidence sufficiency, and required citations.

| Organizer case | Expected | Actual |
| --- | --- | --- |
| CLM-SYN-001 | Covered | Covered, €1,550 |
| CLM-SYN-002 | Human review | Human review |
| CLM-SYN-003 | Fraud review | Fraud review |
| CLM-SYN-004 | Not covered | Fraud review |

Three of four decisions matched. All required citations were present. Case 004 triggers investigation because its repair estimate creates material contradictions and the current decision order checks those before exclusions.

## Reproduce

After [installing the dependencies and models](../../README.md#install-on-windows), run this command from the repository root.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_nli --output results/synthetic/organizer-cases.json
```

The evaluator uses the local NLI pipeline and disables external extraction calls. See the [evaluation methods](../../docs/EVALUATION.md) and the [interface metrics snapshot](../model-metrics.json) for the component measurements.
