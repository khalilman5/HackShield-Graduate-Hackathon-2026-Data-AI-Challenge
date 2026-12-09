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

## D-003: Vision model is a bonus, not a requirement

- Date: 2026-12-09
- Decision: do not train a vision model for the mandatory chain. Keep the SVG reader
  for the four graded cases. Add a pretrained vision adapter and a small measured
  VehiDE demo only after Phase 5, unless an organizer confirms in writing that
  training is mandatory.
- Evidence:
  - `README.md`: "analyser au moins deux modalites, par exemple formulaire + image
    ou formulaire + document" (image is one example, document is equally valid).
  - `README.md`: "privilegier une chaine complete et mesuree plutot qu'une couverture
    superficielle de toutes les modalites".
  - `DATASETS.md`: "Une equipe peut rester entierement sur les fichiers synthetiques
    du depot."
  - `data/vehide/README.md`: "le prototype fonctionne meme sans telecharger VehiDE.
    VehiDE sert ensuite a entrainer, tester ou mesurer l'agent de vision."
  - `EVALUATOR_GUIDE.md`: the 15 to 20 multimodal points require "plusieurs
    modalites, conflits detectes et comportement documente", not a trained model.
  - Project fiche: "Il est conseille de reduire l'ampleur des modalites plutot que la
    rigueur de l'evaluation."
- Revisit: if the organizers state that training is required, capture the exact
  sentence, re-plan the last day, and treat a small fine-tune as mandatory. Until
  then, a pretrained model on a 10 to 20 image sample is the safer bonus.
- Owner: team-01
