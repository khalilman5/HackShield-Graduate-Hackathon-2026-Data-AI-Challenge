# Evaluation and verification

## Repeatable offline checks

```
python -m pip install -r requirements-dev.txt
python -m pytest tests
python -m scripts.evaluate
```

The four organizer cases and ten local validation cases use the deterministic
pipeline, with external model calls explicitly disabled. `results/eval-report`
records that scope. The compatibility command `python app/evaluate.py` delegates
to the same evaluation; the obsolete Groq-pipeline evaluator was removed.

Local checks cover UI/API contracts, uploads, dates and amounts, source quotes,
unknown citations, degraded input, prompt bounds, fragment preservation, duplicate
and conflicting values, offline example browsing, caching and photo overlays.
RAG tests are under `agent/RAG/tests`. These checks do not measure live
model accuracy.

## Metrics page

Open **Metrics** in the web workspace to view the benchmark methods, sample
sizes, scores, and organizer case-by-case comparison. The page reads the
published snapshot at `/api/metrics`. Rebuild it locally with
`python -m scripts.evaluate_metrics`.

The computer vision scores come from the ClaimLens training run on the VehiDe
validation split. The saved report records the SHA-256 of the matching deployed
checkpoint. The benchmark command reruns OCR on two synthetic raster-only
pages, checks RAG recall against organizer-required clauses, checks selected
CR conditions, and measures fraud-review referral precision, recall and F1.
The OCR checks cover clean sample pages. The fraud labels describe expected
investigations and do not establish fraud.

## Local NLI evaluation

Run `python "Raisonneur contrat/contract_reasoner.py" --evaluate` after the
model download. This evaluates contractual conditions on the four organizer
claims using actual local RAG and mDeBERTa inference. It makes no Groq calls
and does not use the organizer's expected decision labels for inference.

| Claim | Previous mean | Net conformity | Material result |
| --- | ---: | ---: | --- |
| CLM-SYN-001 | 0.9602 | 0.9596 | Mandatory conditions supported |
| CLM-SYN-002 | 0.9193 | 0.9185 | Damage evidence and consistency insufficient |
| CLM-SYN-003 | 0.9681 | 0.9677 | The narrative leaves the collision condition insufficient |
| CLM-SYN-004 | 0.5000 | 0.5000 | Mechanical exclusion scored 0.0 |

Explicit English and French collision statements yielded entailment scores of
0.9919 and 0.9965. The no-collision counterexample yielded 0.0065 entailment.
Another English phrasing using “backed into” was neutral-dominant. The four
claims are useful regression checks and are too few to measure coverage
accuracy or calibrate conformity scores. Fraud indicators and the final
coverage decision are separate from the NLI evaluation.

### Fraud Aggregator

Run `python "Fraud aggrigator/fraud_agent.py" --evaluate` with the same
checkpoint. The results below use local bidirectional inference and Python
amount and date checks. The policy clauses are excluded from the claim
evidence used in this evaluation.

| Claim | Pairs | Assessed | Previous mean | Net risk | Raw pairs at or above 0.80 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CLM-SYN-001 | 36 | 4 | 0.0911 | 0.0000 | 0 |
| CLM-SYN-002 | 15 | 1 | 0.0300 | 0.0000 | 0 |
| CLM-SYN-003 | 36 | 3 | 0.7798 | 0.6667 | 2 |
| CLM-SYN-004 | 28 | 4 | 0.7492 | 0.7475 | 3 |

Case 003 has a material amount difference and an estimate predating the
incident. Case 004 also contains a conflicting estimate even though a
mechanical exclusion can resolve coverage independently. Scores measure
evidence contradictions and are uncalibrated. Sparse valid pairs and imperfect
cross-language judgments limit comparisons between claims. Processing cost
grows quadratically with the number of evidence rows.

### Complete offline reasoning

After downloading the models, run
`python -m scripts.evaluate_nli --output results/synthetic/organizer-cases.json`.
See the [synthetic results folder](../results/synthetic/README.md) for the
published report. The evaluator disables external extraction calls and validates each resulting
EvidenceStore. It compares against organizer labels after processing.

The previous scores above were captured on the same four claims before
changing the formulas. The complete pipeline now also returns
the numerator and denominator for each sufficiency ratio.

| Claim | CR checks | Independent FA checks | Expected | Actual |
| --- | ---: | ---: | --- | --- |
| CLM-SYN-001 | 8/8 | 3/3 | Covered | Covered, €1,550 |
| CLM-SYN-002 | 5/8 | 0/3 | Human review | Human review |
| CLM-SYN-003 | 7/8 | 3/3 | Fraud review | Fraud review |
| CLM-SYN-004 | 2/2 | N/A | Not covered | Fraud review |

All four audits passed integrity checks and all four sets of required
citations were present. Case 004 contains a documented C-02 exclusion and
three critical pairs, including a repair estimate predating the incident
and a material amount discrepancy. The new rule order gives investigation
priority over exclusion, so the final decision differs from the organizer
label. Compensation stays null. A clean mechanical exclusion has a separate
regression test and returns `not_covered` with zero compensation.

The incomplete fixture has zero net risk but lacks essential evidence and
independent comparisons. Case 003 falls below the 0.70 average threshold but
its two raw contradictions still trigger review. A separate offline web
upload with a text estimate and no photo passed with 8/8 CR conditions, 2/3
independent FA checks, no provider calls, and €1,550 compensation.
These fixtures demonstrate the rule interactions. Use a larger,
independent dataset to choose or calibrate thresholds for real claims.

## Live extraction

Set GROQ_API_KEY in the root `.env`, start `python -m uvicorn app.api:app`, and
submit a fictional claim. Inspect `readers`: `pdf: llm` means Groq extraction ran;
`pdf: rules` means the fallback ran. The dossier's `analysis.provider_calls`
contains available model names and token usage for the upload. A quota or network
failure remains visible in issues and must not be reported as a successful model
call. Example browsing deliberately makes no model calls.

A real YOLO + Groq-PDF + web-report smoke test of the fictional 2026 fixture took
8.81 seconds on this machine and returned covered, automatic, 1550 EUR, with two
damage boxes. This is one measured sample, not a latency benchmark or accuracy
estimate. Separate short synthetic text and PDF extraction samples passed live
Groq validation. No attached client dossier was sent in those prompt tests.

Estimate service cost from measured input/output tokens and the provider's
current model prices; do not treat offline rule timings as LLM latency or cost.
Use independent annotated data for semantic citation support, field accuracy,
photo detection accuracy, calibration or real-world fraud claims. Those are not
established by a few public examples or mocked tests.
