# Synthetic claims dataset

This public pack gives teams complete, synthetic insurance cases. It is designed to complement VehiDE: VehiDE supplies vehicle-damage images, while this pack supplies the insurance context around a claim.

## Contents

- `claims.json`: claim forms and attachment references;
- `policies.json`: policy, coverage, deductible and effective dates;
- `contracts/auto-policy-synthetic.md`: contract clauses for the RAG agent;
- `expected-results.json`: development labels and expected routing outcomes.

## Cases

| Case | Scenario | Expected route |
| --- | --- | --- |
| `CLM-SYN-001` | Covered collision, complete evidence | Automatic decision |
| `CLM-SYN-002` | Covered collision, missing repair evidence | Human review |
| `CLM-SYN-003` | Timing and amount inconsistencies | Fraud review |
| `CLM-SYN-004` | Excluded type of damage | Decline with contract citation |

The labels are intentionally visible for development. Teams should keep a separate hidden evaluation split for their final metrics and should not tune only on these four cases.

All names, identifiers, amounts and events are fictional. Do not replace them with real customer data.