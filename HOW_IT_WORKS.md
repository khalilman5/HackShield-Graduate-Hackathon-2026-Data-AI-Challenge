# How VeriClaim works

## From upload to dossier

1. **Intake** validates the form, policy dates, and accepted attachments. The web API stores files in a temporary workspace for the request.
2. **Evidence extraction** records form fields and parses text estimates. The PDF reader uses embedded text or Tesseract OCR. The image reader uses ClaimLens YOLO for photos and reads annotations in the synthetic SVG fixtures. Audio can use a supplied transcript or optional Groq transcription. Optional Groq extraction can add quoted facts from text and PDFs.
3. **EvidenceStore** records the normalized evidence with stable IDs and source references. The decision stages receive this store. Photo previews and temporary file paths stay outside the reasoning process.
4. **Contract Reasoner** retrieves clauses from the organizer policy with local E5 and BM25. It checks structured facts with Python and scores semantic conditions with multilingual NLI.
5. **Fraud Aggregator** compares evidence pairs using Python for amounts and dates and the shared NLI model for semantic comparisons. It records net risk and retains raw contradiction scores for investigation.
6. **Coherence Auditor** validates the scores, references, and evidence snapshot. It reports missing requirements, sufficiency, contractual exclusions, and critical contradictions.
7. **Blind Arbiter** applies the configured decision order and calculates compensation from the documented repair amount and policy deductible, subject to any applicable limit.
8. **Results** show the decision, evidence, citations, and available damage previews. The downloadable dossier includes the full EvidenceStore. The separate Metrics view reads a published benchmark snapshot.

The arbiter checks analysis validity, then confirmed contractual exclusions. A contradiction that challenges the exclusion can still send the claim to fraud review. The report retains fraud findings for every outcome. With sufficient supporting evidence and policy conformity, the arbiter can grant automatic coverage. The score thresholds are in [the reasoning configuration](app/reasoning_config.json).

## Reproduce an organizer case

Complete the [installation and model setup](README.md), then run the same local reasoning path used by web uploads.

```powershell
.\.venv\Scripts\python.exe -m app.cli data/synthetic-dataset/claims.json --claim-id CLM-SYN-003 --nli
```

Case 003 is referred for fraud review because the repair estimate predates the reported accident and the amounts materially differ. The dossier preserves both evidence pairs for a reviewer.

See the [architecture](docs/ARCHITECTURE.md) for the component boundaries and [synthetic test results](results/synthetic/README.md) for the four-case comparison.
