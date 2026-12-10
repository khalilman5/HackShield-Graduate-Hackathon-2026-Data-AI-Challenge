# Seven-minute presentation and demo script

## 0:00–0:45 — Problem and scope

“A claim contains declarations, damage evidence and policy terms. VeriClaim
turns them into a traceable recommendation. Our prototype covers image and PDF
inputs, contract retrieval, fraud review and a report in the claimant's language.
It recommends a decision; it does not execute a payment.”

## 0:45–1:45 — Show the input and evidence

Open `data/synthetic-dataset/claims.json` at CLM-SYN-001, its matching policy and
the estimate. Explain that the labeled SVG fixture is not a real vision test.
For the actual detector, show a separately verified synthetic/licensed photo
example and its detection confidence/box if available.

```powershell
python app/orchestrator.py --synthetic --claim-id CLM-SYN-001
```

Open `EvidenceStore/EvidenceStore.json`. Show source types, unique evidence IDs,
statements and source attributes. Explain that source confidence can be unscored.

## 1:45–2:45 — Explain retrieval and the specialist conclusions

Show the architecture diagram. E5 plus BM25 retrieve policy passages once for
both CR and FA. Open C-01 and C-05 in the Markdown contract and match the quoted
text and line references. Show CR's coverage status and FA's explained signals.
Explain that a missing document is uncertainty, not a positive fraud finding.

## 2:45–3:45 — Auditor, arbiter and settlement

Show the audit and final recommendation. The arbiter only sees ES facts, not raw
attachments. Demonstrate a cited evidence ID resolving to an actual observation.
Show the settlement: 1850 EUR repair amount minus 300 EUR policy deductible equals
1550 EUR, if the live result is approved. If it requests review, explain the
recorded reason; do not present the expected label as the actual output.
Open `output/pdf/lettre_de_sortie.pdf` after successful generation.

## 3:45–4:45 — Degraded and suspicious cases

```powershell
python app/orchestrator.py --synthetic --claim-id CLM-SYN-002
python app/orchestrator.py --synthetic --claim-id CLM-SYN-003
```

Explain missing repair evidence and the date/amount contradictions respectively.
Use saved evaluation artifacts when quota prevents a live call and state that
they are recorded outputs. Show the removed-attachment test and its preserved
error. An API/schema failure must remain visible and block automatic settlement.

## 4:45–5:45 — Measurements

Open `results/evaluation.json` and `docs/RESULTS.md` when generated. Report actual
completion counts before accuracy. Show case mismatches, timings, tokens and
cost estimates. Distinguish the 107 local regression checks from live model
accuracy. These public cases are development data, not a held-out benchmark.

## 5:45–7:00 — Limits, provenance and questions

State quota dependency, uncalibrated scores, sequential processing, limited
collision settlement rules and the lack of an operational review portal.
Cite the organizer fixtures, E5 model and checkpoint source; disclose any
unverified checkpoint licensing. Explain the next evaluation step: independently
annotated held-out cases and semantic citation support review.

Prepare answers: What is deterministic? Which missing facts force review? How is
an invented reference rejected? What does a fraud score mean? What was measured
and what remains unmeasured?

Before the talk, set up `.env`, download the RAG model, check fonts and API quota,
and keep the recorded artifacts available. Never display the API key on screen.
