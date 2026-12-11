# Current execution paths

The web server is `app.api:app`. The uploaded claim follows:

```
form -> local validation and form evidence
text attachments -> optional Groq quoted extraction + repair-field parsers
PDF -> pdfplumber/OCR -> optional Groq quoted extraction -> validated facts
photos -> cached YOLO detector -> damage evidence and report previews
audio -> sidecar transcript or Groq speech transcription
all evidence -> typed ES -> shared contract retrieval -> Groq CR and FA
             -> Groq coherence audit -> local blind arbiter -> web report and downloadable dossier
```

Web uploads call the Groq components in `Raisonneur contrat`,
`Fraud aggrigator` and `Auditeur de coherence`. CR and FA receive the
same retrieved clauses. The Auditor checks both completed analyses and their
supporting evidence. The local Blind Arbiter applies policy and settlement
rules, and the orchestrator uses the Groq analyses to check whether the
outcome can proceed. The downloadable dossier includes the EvidenceStore
and the final decision. Failed analyses and unresolved audit findings
require review.

Example cases and explicit offline runs use the local modules in `app/agents`.
The dossier contains the raw EvidenceStore, decision, localized display text,
reader diagnostics and photo previews. The three reasoning stages receive the
extracted evidence and relevant clauses.

## Shared Groq client

`app/llm.py` owns key/model configuration, strict JSON responses, request bounds,
chunking, offline execution and rate-limit retries. The root `.env`
and environment variables are preferred; the old PDF-agent `.env` is a fallback.
No module overwrites process credentials on import. Optional per-stage model
settings use PDF_MODEL, TEXT_MODEL, CR_MODEL, FA_MODEL, AUDITOR_MODEL, ARBITER_MODEL
and LETTER_MODEL.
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
