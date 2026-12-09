# Decision log

Short entries for the technical choices that affect the demo, the evaluation or
the submission.

## D-001: Synthetic data first, VehiDE optional

- Date: 2026-12-09
- Decision: build and evaluate the mandatory chain on the synthetic claims shipped
  in the repository. Keep the image agent behind a small adapter. Add a VehiDE
  real-photo experiment only after the decision layer and evaluation harness pass.
- Why:
  - the four graded cases use `data/sample-claim` and `data/synthetic-dataset`;
  - the GitHub repo does not contain the 13,945 VehiDE images, only download
    instructions, so using them means a 2.35 GB Kaggle download and a licence check;
  - the prototype already covers three modalities: form, document and image;
  - the grading grid rewards completeness, traceability and measurement more than
    dataset size;
  - the demo must run offline on the venue machine, and a vision model adds
    download, compute and failure risk.
- Revisit: after Phase 5, if time remains, run a small VehiDE experiment on 10 to 20
  images with a pretrained detector, report it as a bonus with explicit limits, and
  keep it out of the critical path.
- Owner: team-01

## D-002: Project agents are code modules, not separate bots

- Date: 2026-12-09
- Decision: implement the form, document, image, contract, fraud, consistency and
  arbiter specialists as typed Python modules under one deterministic coordinator.
- Why:
  - `ARCHITECTURE.md` requires the coordinator to be code, not an LLM;
  - typed modules are easy to test, replay and explain during the defence;
  - separate OpenBot teammates would add handoff overhead without making the
    submitted prototype more multi-agent.
- Revisit: only if a separate service or account is genuinely needed, for example a
  dedicated demo-video designer after the prototype is stable.
- Owner: team-01
