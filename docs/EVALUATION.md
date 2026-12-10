# Evaluation protocol

## Reproduce

After installation, model download and Groq key configuration, run:

```powershell
python app/evaluate.py --letter --request-interval 40 --input-usd-per-million 0.33 --output-usd-per-million 0.71
```

The rates above are the published uncached input/output USD per million tokens
for `openai/gpt-oss-120b`, checked on 10 December 2026 at
[Groq's model page](https://console.groq.com/docs/model/openai/gpt-oss-120b).
Verify rates before another run. These flags assume the same model/rates for all
stages; per-stage overrides require separate pricing. Billing may differ with
caching or service tier. Local compute/storage and unreported failed requests
are excluded. Free-tier quota is not a claim that inference has zero cost.

The four public claims are loaded from `data/synthetic-dataset/claims.json`, with
their actual policy records and referenced SVG/text attachments. Target labels
are read only by the evaluator after inference. A fifth case removes the last
attachment of the first claim. Expected public outcomes:

| Case | Decision | Route | Risk | Essential clauses |
|---|---|---|---|---|
| CLM-SYN-001 | covered; 1850 - 300 = 1550 EUR | automatic | low | C-01, C-05 |
| CLM-SYN-002 | undetermined | human_review | unknown | C-03 |
| CLM-SYN-003 | undetermined | fraud_review | high | C-01, C-04 |
| CLM-SYN-004 | not_covered | automatic | low | C-02 |
| Removed attachment | no automatic settlement | human or fraud review | not prescribed | grounded citations |

`results/evaluation.json` records per-case outcomes, mismatches, stage timings,
provider token usage and failures. Each completed case has its own merged ES.
`results/example-decision.json` exports the first completed decision; the main
`EvidenceStore/EvidenceStore.json` is refreshed from that completed run. Failed
runs preserve partial stores. With `--letter`, the first completed case also
produces `output/pdf/lettre_de_sortie.pdf`.

`--resume` reuses completed analyses from the output directory's partial stores.
Only use it with unchanged fixtures, contract, policies and model configuration.
Its reported timings and costs cover that invocation, not the earlier stages.
Archive prior evaluation reports when measuring cumulative cost.

## Metrics and interpretation

The runner reports decision/route/risk agreement, required-clause recall per case,
coverage confusion counts, review rate, high-risk-versus-other precision/recall/F1,
score distribution, stage failures, wall-time mean and nearest-rank p95. Accuracy
uses completed unperturbed cases and exposes that denominator. Completion rate
must be read alongside accuracy; provider failures must not disappear from the
report. Risk categories are not labels of proven fraud. Undefined precision and
recall are recorded as zero with a note.

The five cases are too few for a stable p95 or deployment claims. Latency includes
cold loads, SDK retries and deliberate quota pacing. The synthetic path measures
SVG label/text intake, not photographic damage localization or scanned OCR.

Before a final accuracy claim, keep separate synthetic or appropriately licensed
held-out cases not used for prompt editing. Annotate extracted fields, damage
labels/boxes, citation existence and substantive support. Report field exact
match or precision/recall, vision metrics, OCR errors, schema/retry counts, false
positive and negative examples, and calibration separately. Those labels and
measurements cannot be manufactured from the four visible answers.

## Automated local checks

```powershell
python -m unittest discover -s app -p "test_*.py"
python -m unittest discover -s agent/RAG/tests -p "test_*.py"
python "Raisonneur contrat/contract_reasoner.py" --self-test
python "Fraud aggrigator/fraud_agent.py" --self-test
python "Auditeur de coherence/coherence_auditor.py" --self-test
python "Arbitre aveugle/blind_arbiter.py" --self-test
python "Letter de sortie/letter_generator.py" --self-test
```

These regressions use controlled doubles where needed. They test policy and
deductible guards, citation rejection, invalid outputs, failed stages, blindness,
missing attachments, intake and PDF generation. They are not live LLM accuracy.
