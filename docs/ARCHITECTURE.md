# Implementation and decision controls

## Flow

```mermaid
flowchart TD
  A[Validated form and attachments] --> B[Image detector and PDF extraction/OCR]
  B --> ES[Typed EvidenceStore]
  P[Matching policy record] --> ES
  ES --> R[Shared E5 and BM25 contract retrieval]
  R --> CR[Contract Reasoner]
  R --> FA[Fraud Agent]
  ES --> CR
  ES --> FA
  CR --> AU[Coherence auditor]
  FA --> AU
  AU --> AR[Blind arbiter]
  AR --> G[Deterministic settlement and review guards]
  G --> OUT[Validated merged EvidenceStore]
  OUT --> L[Language-aware PDF letter and report]
```

The synthetic intake substitutes the organizer's SVG labels and text estimate for
real media extraction. It then uses the same analysis functions. Its results must
not be reported as YOLO or OCR accuracy.

## Deterministic versus model behavior

Python validates form fields, JSON schemas, allowed status values, identifier
references, policy dates, policy matching and money arithmetic. Contract passages
retain source quotes and line references; the RAG checks source text offsets and
the CR checks the indexed document hash. E5 embeddings plus BM25 and reciprocal
rank fusion select passages. Groq supplies coverage reasoning, fraud signals,
coherence findings, arbitration and letter prose. Model outputs are probabilistic,
even with temperature zero.

The arbiter receives structured ES facts and prior analyses. It has no tools to
open attachments, and its context drops evidence source paths. A unit test checks
that blindness boundary. It does receive textual claim facts already extracted
into ES; blindness does not mean ignoring the claim.

## Contracts and citations

The persisted core follows `EvidenceStore/evidence-store.schema.json`, copied
from the organizer's contract. Extensions contain `contract_reasoning` and
`final_decision`. FA is merged into `fraud`; the auditor into `consistency`.
Private compatibility views support existing agent functions without changing
the persisted schema. `evidence_ids` reference observations; `clause_ids`
reference canonical contract passages. Original C-01 through C-05 identifiers
are exposed in the final `required_citations` list.

Validators reject unknown evidence/clauses and invalid statuses. Citation
existence is checked automatically; whether a passage substantively supports a
conclusion still needs semantic evaluation. Existence alone is not correctness.

## Review and failure behavior

Missing or unreadable attachments are recorded as `processing_errors`. If an
analysis fails, the pipeline preserves completed stages and saves a deterministic
human-review fallback marked `pipeline_status: failed_requires_human_review`.
It raises the error and does not generate a success letter. Evaluation retains
that error and the partial ES, rather than counting it as a successful decision.
Errors before any usable evidence are rejected explicitly.

Unresolved CR, FA or auditor findings prevent automatic decisions. A high fraud
score is not proof of fraud and cannot alone justify rejection. Supported
suspicion routes to investigation. Rejection needs the CR's supported exclusion.

Before an approval is saved, settlement checks require one matching policy,
in-force dates, collision coverage, one repair estimate consistent with the form,
a nonnegative deductible and cited C-05. Amounts use decimal arithmetic:
`max(0, repair_amount_eur - deductible_eur)`. Missing or conflicting inputs force
review. This settlement implementation intentionally supports the supplied
collision product; other products require additional explicit rules.

## Operational limits

The intake web page validates submissions; full processing is currently a CLI.
Human review is a recommendation, not a staffed case-management portal. No
payment or notification is executed. Stages run sequentially; parallel execution,
a persistent job queue and distributed locking are not implemented. Groq quota
can interrupt a run; `GROQ_REQUEST_INTERVAL_SECONDS` can pace sequential requests.
The evaluation runner provides explicit resumption for unchanged local fixtures.

Confidence is the CR's uncalibrated evidential assessment, labeled as such in
the final output. Fraud scores are also uncalibrated. Neither is a payout or
fraud probability. Source-agent confidence zero can mean "not scored"; see its
`confidence_details`, not an inferred probability that the evidence is false.
