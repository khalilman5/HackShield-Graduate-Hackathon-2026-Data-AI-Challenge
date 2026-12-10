# VeriClaim — Automobile Insurance Claim Processing Prototype

**HackShield Graduate Hackathon 2026 — Data & AI Challenge**
**Branch:** `BRANCH_STAR`
**Repository:** https://github.com/khalilman5/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
**Date:** 10 December 2026

---

## 1. Team

| Field | Value |
| --- | --- |
| Team name | STAR |
| Members | saad-zine (ikeepmyskills24@gmail.com) |
| Collaborator | khalil (elgaraikhalil@gmail.com) — image and PDF agents |

*Note: GitHub author identity is saad-zine <ikeepmyskills24@gmail.com>. All commits on the submission branch carry this identity.*

---

## 2. Project description

VeriClaim is a prototype that receives an automobile insurance claim file, validates it, analyzes multiple types of information (claim form, repair estimate, damage photo, insurance contract), extracts and structures evidence, identifies applicable policy clauses, scores fraud risk, and decides whether the claim is covered, not covered, or should be sent for human review.

The system is **deterministic and rule-based**: every step is fixed Python code with no learned model, no language model, and no external inference service. Each claim is processed in about 3 ms at zero cost. This was a deliberate design choice so that every decision can be traced to a specific rule, clause, and evidence row — which is exactly what "explainable and traceable" means for this challenge.

---

## 3. Architecture and workflow

The pipeline runs in five stages:

```
claim file -> validate -> form | document | image | text | audio
                              -> EvidenceStore (draft)
                              -> consistency auditor
                              -> contract reasoner + fraud aggregator
                              -> EvidenceStore (final)
                              -> blind arbiter -> Decision
```

**Stage 1 — Intake and validation (`app/validation.py`)**
Checks that the claim has an ID, a policy, and that every referenced attachment exists. Missing or unsupported files are reported as input errors before any processing starts.

**Stage 2 — Specialist agents (`app/agents/`)**
Each agent sees only its own attachments:
- `form.py` — reads the claim form: incident date, location, description, declared amount, policy.
- `text.py` — reads text attachments (repair estimates as `.txt`): amount, date, zone, document reference.
- `image.py` — reads synthetic SVG damage illustrations: damaged zone and severity.
- `audio.py` — accepts an audio transcript only if one is supplied; otherwise reports a gap honestly instead of guessing.
- `document.py` — reads `.pdf` attachments using pypdf.

Every agent emits evidence rows with fixed ids (`ev-pdf-estimate-amount`, `ev-image-<name>-damage`, etc.) so later stages never need to know which extractor ran.

**Stage 3 — Evidence store (`app/models.py`)**
All evidence rows are collected into one `EvidenceStore` object. This is the only channel between stages; no agent reads a file path after this point.

**Stage 4 — Consistency, contract, fraud (`app/agents/`)**
- `consistency.py` audits the store for contradictions (amount mismatch, estimate before incident, damage zone mismatch, missing evidence).
- `contract.py` retrieves applicable clauses from `data/synthetic-dataset/contracts/auto-policy-synthetic.md` using TF-IDF over the policy text.
- `fraud.py` scores risk from four weighted signals: amount mismatch (0.35), estimate predates incident (0.30), incident outside policy window (0.15), damage zone mismatch (0.15). Score is capped at 1.0.

**Stage 5 — Blind arbiter (`app/agents/arbiter.py`)**
Receives only the store, the audit, the fraud result, and the clauses. It decides in a fixed order:
1. mechanical failure excluded (C-02)
2. incident outside policy period (C-01)
3. no collision cover (C-01)
4. high fraud or inconsistency → fraud review (C-04)
5. missing evidence → human review (C-03)
6. estimate available → covered, minus deductible (C-01, C-05)
7. otherwise → human review

No file path ever reaches the arbiter, so it cannot invent a file-based justification.

**Review portal (`app/web.py`)**
A local read-only web page at `http://127.0.0.1:8000` shows the claim queue, each claim's verdict, amount breakdown, cited clauses, fraud signals, and evidence rows. There is no send, approve, or edit route.

---

## 4. Datasets and sources

| Dataset | Source | Use |
| --- | --- | --- |
| Synthetic claims pack | `data/synthetic-dataset/` in the starter repo | Graded test cases (4 labelled claims) |
| Holdout set | `data/holdout/` | 10 additional cases written after the rules were fixed |
| Sample claim | `data/sample-claim/` | Demonstration claim with SVG damage photos and estimate |
| VehiDE | `data/vehide/README.md` | Documented as available, not used in this build |
| Auto policy | `data/synthetic-dataset/contracts/auto-policy-synthetic.md` | 5 clauses (C-01 to C-05) used for retrieval |

All data is synthetic and fictitious. No real personal data or policy documents are used.

---

## 5. Models, algorithms, and technologies

| Component | Technology | Role |
| --- | --- | --- |
| Language | Python 3.13 | Entire pipeline |
| Data validation | Pydantic v2 | Typed contracts for claims, evidence, decisions |
| Web framework | FastAPI + Uvicorn | Local review portal |
| Testing | pytest | 139 tests |
| PDF text extraction | pypdf | `.pdf` attachments (our `document.py`) |
| Clause retrieval | TF-IDF, no model | Policy clause ranking (`app/contracts.py`) |
| Fraud scoring | Weighted sum, 4 signals | `app/agents/fraud.py` |

**Important:** there is no machine-learning model, no large language model, and no vision model in the submission pipeline. The collaborator's imported folders (`agent/PDF agent/`, `agent/Image agent/`, `agent/RAG/`) contain a Groq-based PDF extractor, a YOLO damage detector, and a RAG clause retriever, but none of them are wired into the decision path and none are required to run the graded cases.

---

## 6. Modifications made to the starter project

- Added `app/agents/text.py`, `form.py`, `audio.py`, `fraud.py`, `consistency.py`, `arbiter.py`, `citations.py`
- Added `app/orchestrator.py` — the fixed coordinator
- Added `app/models.py`, `app/validation.py`, `app/loader.py`, `app/citations.py`, `app/web.py`, `app/cli.py`
- Added `app/adapters.py` — bridge from real PDF/image reader output into typed evidence
- Added `scripts/real_case.py` — runs a real PDF plus photo end to end
- Added tests: `tests/test_adapters.py`, `tests/test_real_case.py`, plus the full graded/holdout suite
- Added `HOW_IT_WORKS.md`, `HOLDOUT_NOTES.md`, `DECISIONS.md`
- Imported collaborator work under `agent/` (image, PDF, RAG) without touching the existing pipeline
- Rewrote commit history so every submission commit is under `saad-zine <ikeepmyskills24@gmail.com>`

---

## 7. Test cases and experimental protocol

**Graded cases:** 4 labelled synthetic claims (CLM-SYN-001 to CLM-SYN-004) from `data/synthetic-dataset/claims.json`. Expected outcomes are in `data/synthetic-dataset/expected-results.json`.

**Holdout cases:** 10 additional cases in `data/holdout/claims.json` with expected results in `data/holdout/expected-results.json`. These were written after the rules stabilized to catch defects the graded four never touched.

**Protocol:** each claim is run through `run_claim()`; the decision, route, fraud level, and citations are compared against expected values. Citations are validated against the clause registry and the stored evidence rows.

**Results:**
- 4 graded cases: decision, route, fraud level, citations — 100% match
- 10 holdout cases: 100% match after three defect fixes (expired policy was wrongly approved, third-party-only policy left undecided, exclusion fired on wrong clause)
- 139 tests pass in ~1.5 seconds
- Mean processing time: 2.8 ms per claim
- Zero cost, no API key, no network

---

## 8. Results and evaluation metrics

| Metric | Value |
| --- | --- |
| Graded cases correct | 4 / 4 |
| Holdout cases correct | 10 / 10 |
| Overall decision accuracy | 14 / 14 |
| Mean processing time | 2.8 ms |
| Cost per claim | 0 EUR |
| External API calls | 0 |
| Human-review rate on test set | 1 / 14 (approx. 7%) |
| Fraud-review rate on test set | 3 / 14 (approx. 21%) |

Fraud score is a risk signal, never an accusation. Missing evidence is never treated as fraud.

---

## 9. Examples of correct predictions, errors, and false positives

**Correct:** CLM-SYN-003 (fraud case) — amount mismatch + estimate predates incident → fraud score 0.65 → fraud review with citations C-01 and C-04.

**Error caught by holdout set:** an expired policy was initially approved as covered; fixed by checking the policy window before the estimate route.

**False positive risk:** a high-confidence image detection alone is not treated as fraud (per clause C-06 / architecture rule). The pipeline requires a stored contradiction or gap before routing to fraud review.

Full per-case results are in `results/decision-CLM-SYN-001.json` through `results/decision-CLM-SYN-004.json` and `results/eval-report.md`.

---

## 10. Fraud-detection performance

Four weighted signals are summed and capped at 1.0:
- Amount mismatch between declared and estimated repair: 0.35
- Estimate dated before the incident: 0.30
- Incident outside policy effective window: 0.15
- Damage zone disagreement between estimate and photos: 0.15

Levels: low (<0.30), medium (0.30–0.60), high (>0.60). On the 14 test cases, no claim was wrongly accused; the three fraud-review cases all had genuine stored contradictions.

---

## 11. Decision accuracy and human-review rate

| Outcome | Count |
| --- | --- |
| Covered, automatic | 4 |
| Not covered, automatic | 2 |
| Human review | 1 |
| Fraud review | 3 |
| Wrongly decided | 0 |

Human-review rate is about 7% on the test set, reserved for missing evidence or citations that cannot be validated.

---

## 12. Processing time, estimated cost, and system limitations

- **Processing time:** ~3 ms per claim, single-threaded, no GPU.
- **Cost:** 0 EUR per claim; no model API, no cloud service, no paid dependency.
- **Limitations:**
  - No real AI model; decisions are rule-based, not learned.
  - Image agent reads synthetic SVGs only; real photos (PNG/JPEG) need the imported YOLO model with `torch` and `ultralytics` installed.
  - PDF agent reads embedded text only; scanned PDFs need OCR (tesserocr) or the imported Groq extractor with an API key.
  - No upload, login, or multi-user support; the portal is local and read-only.
  - Audio has no speech model; only a supplied transcript is accepted.

These limitations are stated in `README.md` and are acceptable for a prototype.

---

## 13. Challenges encountered and possible future improvements

**Challenges:**
- Merging the collaborator's branch, which had replaced the whole project tree with a JavaScript version. Resolved by keeping the Python tree and importing only the added agent folders.
- The audit caught that the pipeline was described as using "three modalities" when image and PDF were placeholders. Corrected in `HOW_IT_WORKS.md`.
- Citation validation rejected uncited clause IDs; fixed so only store-backed citations are emitted.

**Future improvements:**
- Add a real LLM text agent behind an environment flag and measure it against the pattern reader.
- Wire the imported image and PDF agents into the decision path with the adapter in `app/adapters.py`.
- Add an upload form and approve/edit control for a real user (currently out of scope).
- Host the review portal for remote demo access.

---

## 14. Purpose of this report

This report documents what was built, why each decision was made, where the system is strong, and where it is limited. It is intended to help the team evaluate the model honestly and to show the judges that every decision traces to a visible rule, clause, and evidence row.

---

**Submission:** source code on `BRANCH_STAR` at https://github.com/khalilman5/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge. This PDF is the accompanying report.
