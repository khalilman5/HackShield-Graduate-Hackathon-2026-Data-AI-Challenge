# Current execution paths

The web server is `app.api:app`. The uploaded claim follows:

```
form -> local validation and form evidence
text attachments -> optional Groq quoted extraction + repair-field parsers
PDF -> pdfplumber/OCR -> optional Groq quoted extraction -> validated facts
photos -> cached YOLO detector -> damage evidence and report previews
audio -> sidecar transcript or Groq speech transcription
all evidence -> typed ES -> contract retrieval -> local NLI CR
                        -> pairwise evidence comparison -> local NLI FA
             -> Python coherence audit -> Python blind arbiter -> web report and downloadable dossier
```

Web uploads run the local Contract Reasoner in `Raisonneur contrat` and the
local Fraud Aggregator in `Fraud aggrigator`. Both reuse the same loaded NLI
checkpoint. The Contract Reasoner uses RAG, and the Fraud Aggregator compares
extracted evidence pairs. The Python Auditor validates both analyses and
checks the original evidence against the snapshot taken before reasoning.
The Python Blind Arbiter applies the ordered decision rules and computes
compensation from normalized evidence. All four reasoning stages run
offline after the models have been downloaded.

Example browsing and the original CLI default remain available as the
deterministic reference baseline. Use the CLI `--nli` option to run the same
reasoning stages as web uploads. The dossier contains the EvidenceStore,
the decision, reader diagnostics and photo previews.

## Model and runtime setup

Install the shared dependencies and download both local models using the
[installation instructions](../README.md#install-on-windows). The E5 model
and policy index are stored under `agent/RAG`. On first retrieval, the
index is built or refreshed against the organizer policy. The NLI model
uses the local cache or `VERICLAIM_NLI_MODEL_DIR`.

Web uploads use the temporary workspace managed by `app.api`. The
`/api/metrics` endpoint serves the published benchmark JSON, and opening
Metrics requires no inference. See the [workflow](../HOW_IT_WORKS.md) for
the evidence and decision handoffs and [synthetic results](../results/synthetic/README.md)
for the current end-to-end evaluation.

## Local Contract Reasoner

Download the pinned [multilingual mDeBERTa NLI checkpoint](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli)
once with the project Python environment:

```powershell
python "Raisonneur contrat/contract_reasoner.py" --download-model
python "Raisonneur contrat/contract_reasoner.py" --evaluate
python "Raisonneur contrat/contract_reasoner.py" --evidence-store EvidenceStore/EvidenceStore.json
```

The model loads from the local cache or `VERICLAIM_NLI_MODEL_DIR`. The
standalone reasoner and evaluation run without Groq after the checkpoint and
the existing local RAG model are available. Runtime loading is offline and
the model is reused across batches. The condition registry covers the
organizer's synthetic auto policy. It does not infer testable conditions for
arbitrary policy wording.

Each assessment cites its clause and all source evidence rows. Neutral-dominant
and irrelevant assessments have a null score. Contradiction-dominant rows
remain assessed, and the semantic score is entailment minus contradiction
with a floor of zero. Policy dates, explicit policy terms and numerical
inputs use Python checks. For approval, a semantic mandatory condition needs
net support above 0.5 and a deterministic mandatory condition needs 1.0.
These scores are uncalibrated estimates of conformity.

## Local Fraud Aggregator

```powershell
python "Fraud aggrigator/fraud_agent.py" --evaluate
python "Fraud aggrigator/fraud_agent.py" --evidence-store EvidenceStore/EvidenceStore.json
```

FA stores one row for every unique evidence pair. It averages the net risk
of valid NLI directions. Each direction uses contradiction minus entailment
with a floor of zero. A neutral-dominant direction
contributes no score. Missing or logically unrelated data can leave a pair
unscored. The overall risk is the mean across assessed pairs, or null when
none are assessed. The EvidenceStore retains the original bidirectional
contradiction score for each pair so the Auditor can still flag strong
contradictions after net scoring and aggregation.

Python checks comparable amounts and dates. A declared and documented
amount differ materially by default when the absolute difference is at
least €250 and exceeds 25% of the lower amount. Incident dates from different
sources must match by default. An estimate dated before the incident is a
chronology contradiction by default. Environment overrides are
`VERICLAIM_FA_AMOUNT_FLOOR_EUR`, `VERICLAIM_FA_AMOUNT_RELATIVE_DIFFERENCE`,
`VERICLAIM_FA_INCIDENT_DATE_TOLERANCE_DAYS`, and
`VERICLAIM_FA_ESTIMATE_DATE_TOLERANCE_DAYS`.

## Deterministic audit and arbitration

The Auditor verifies references, duplicate rows, original evidence and both
means. It records missing evidence, confirmed contractual violations,
exclusions, unresolved mandatory conditions and critical pairs separately.
For standalone audits, the available file is the original for that run.
The audit cannot independently attest historical edits to the dossier.

The Auditor reports two separate sufficiency ratios. CR sufficiency is the
share of applicable mandatory conditions evaluated with evidence. FA
sufficiency is the share of required cross-checks supported by an assessed pair
from different recorded sources. For a collision under the synthetic policy,
the checks come from the applicable clauses:

- C-05 requires the declared and documented repair amounts to be comparable.
- C-04 and C-05 make the incident date and estimate chronology relevant.
- C-01 and C-03 make corroboration of the reported damage relevant. A repair
  estimate and a reliable photo can supply complementary evidence.

Each requirement receives credit once, and one evidence pair can satisfy at
most one requirement. Additional copies or unrelated comparisons earn no
credit. An established mechanical exclusion has no required settlement
comparisons. A zero or unestablished denominator yields null. Different
recorded sources establish traceability for this metric. They do not
authenticate independently supplied documents.

The Blind Arbiter applies the first applicable outcome in this order:

1. Invalid analysis routes to human review.
2. A confirmed contractual exclusion results in no coverage when fraud findings leave its supporting facts intact.
3. A critical pair or aggregate risk above the review threshold routes to fraud review.
4. A confirmed mandatory violation results in no coverage.
5. Missing evidence, unresolved mandatory conditions or unavailable scores route to human review.
6. Supported mandatory conditions, sufficient conformity and low risk allow automatic coverage.
7. Remaining cases route to human review.

`app/reasoning_config.json` centralizes the thresholds. Automatic coverage
requires conformity at least 0.85, aggregate risk below 0.70, CR sufficiency
of 1.00, and FA sufficiency of at least 0.65. Semantic mandatory conditions
need net support above 0.50. Individual raw contradiction scores of 0.80 or
higher are retained in the report regardless of net risk or sufficiency.
These cutoffs are demo settings. See the evaluation for their measured effects.

Compensation uses decimal arithmetic on the documented repair amount
minus the contractual deductible, floored at zero and capped by an
applicable normalized policy limit. Review outcomes have null compensation.
Excluded claims have zero compensation. Decision reasons use fixed
templates and link to supporting evidence and clauses.

## Shared Groq client

`app/llm.py` owns key/model configuration, strict JSON responses, request bounds,
chunking, offline execution and rate-limit retries. The root `.env`
and environment variables are preferred; the old PDF-agent `.env` is a fallback.
No module overwrites process credentials on import. Optional per-stage model
settings use PDF_MODEL, TEXT_MODEL and LETTER_MODEL.
Requests to `gpt-oss-120b` retry on `gpt-oss-20b` when the primary call is
rate-limited, times out, or fails with a connection or server error. Both
models use the same prompt and response schema.

The web server spaces requests for each model by at least 16 seconds within
one server process. The `GROQ_REQUEST_INTERVAL_SECONDS` environment variable
sets that interval. On HTTP 429, the client retries once when Groq's
`Retry-After` delay is at most 30 seconds.

Text/PDF extraction uses source fragments of at most 8,000 characters and at most
12 fragments per document. Larger files fail explicitly instead of silently
losing facts. Quotes are checked locally against the fragment. PDF pages retain
their source numbers. Conflicting scalar values are marked ambiguous, not guessed.
Plain-text repair estimates with a locally parsed amount, date and damage area
use those fields directly. Other documents and free-text claim statements can
still use Groq extraction.
A 48,000 UTF-8-byte request-content limit blocks oversized reasoning contexts;
this is a byte guard, not a claim of exact model-token counting.

Reasoning payloads include canonical clauses once, known evidence, relevant
upstream analyses and uncertainty. Photos, report display data and expected
labels are excluded. Validation feedback carries the error, not another full
rejected output. Local validation still rejects unknown citations and statuses.

## Performance and boundaries

Example-case browsing is offline and cached until its source files change.
Actual uploads remain independent requests. The detector is reused across photos
with prediction locking. Upload model work runs in a worker thread so it does
not block the API event loop. Images are decoded upright for consistent box
coordinates, previewed without EXIF metadata, and not stored permanently by the
upload endpoint.

The source contract is the organizer's file at
`data/synthetic-dataset/contracts/auto-policy-synthetic.md`. Official policy
records remain in `data/synthetic-dataset/policies.json`. Neither the clauses nor
the coverage rules were changed during prompt cleanup. The form still supports
inline policy details; it does not authenticate customer-entered terms against
an insurer system. This is a demonstration limitation, not production approval.
