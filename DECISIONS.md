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
  - separate assistant sessions would add handoff overhead without making the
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

## D-004: Clause retrieval is TF-IDF over the policy text, one clause per topic

- Date: 2026-12-09
- Decision: parse the policy markdown into a clause registry, turn observed claim
  facts into named topics, and keep the best-matching clause per topic. No
  embeddings, no model call.
- Why:
  - the reason a clause was retrieved is a topic sentence, so it can be printed in
    the dossier and defended out loud;
  - a single fixed threshold would drift once the policy text changes, so each
    topic is scored against all clauses and only its own winner is kept;
  - deterministic ranking makes the eval harness reproducible in CI;
  - it removes a network dependency and an API key from the critical path.
- Revisit: benchmark a small multilingual embedding model against this ranking on
  the eval set once the decision layer passes the four cases.
- Owner: team-01

## D-005: Citations accept clause ids and evidence ids, and rejections are logged

- Date: 2026-12-09
- Decision: a citation may name a policy clause (`C-01`) or an evidence id
  (`ev-form-incident-date`), matching the example in `RESULTS_EXPECTATIONS.md`.
  A clause citation is only accepted when the store holds clause evidence for it.
  Every rejected citation is written to the report with a reason and forces the
  error state `citation_invalid`, and the CLI exits with code 3.
- Why:
  - `EVALUATOR_GUIDE.md`: "une citation inexistante ... doit faire perdre les points
    de tracabilite, meme si la decision finale est correcte";
  - a silent drop would hide exactly the failure the judges test for.
- Owner: team-01

## D-006: Fraud is a weighted sum of four named signals, capped at 1.0

- Date: 2026-12-10
- Decision: score = sum of weights, bands low < 0.30, medium 0.30 to 0.59,
  high >= 0.60. Weights: amount mismatch 0.35, estimate before incident 0.30,
  damage zone mismatch 0.15, incident outside the policy window 0.15.
- Why:
  - a judge can add the weights by hand on a slide;
  - no learned model, so no training data and no unexplainable score;
  - two independent contradictions reach the high band, one alone does not,
    which is deliberate: one contradiction is a question, two is a pattern.
- Note: the policy-window signal is currently classified as a coverage finding,
  so it reaches the arbiter but does not add fraud weight. Kept in the table for
  transparency and revisited below.
- Revisit: if a pilot shows single-signal cases should reach fraud review, lower
  the high band or raise the amount weight, and report the change.
- Owner: team-01

## D-007: Missing evidence is never a fraud signal

- Date: 2026-12-10
- Decision: evidence gaps produce `ambiguous` consistency and a human review
  route with an `unknown` fraud level. They never produce a score.
- Why:
  - `C-03` states it plainly: "Missing evidence does not prove fraud";
  - it is the single most likely way for a fraud detector to look dishonest.
- Owner: team-01

## D-008: The arbiter is blind by construction, not by convention

- Date: 2026-12-10
- Decision: `arbiter.decide` takes an `EvidenceStore`, an audit result, a fraud
  result and the clause registry. It takes no path and opens no file.
- Why:
  - `ARCHITECTURE.md` requires a blind arbiter and the minimal test is to run it
    with the raw files unavailable;
  - tests/test_decision.py rebuilds a store by hand and runs the arbiter with no
    claim file in existence at all.
- Owner: team-01

## D-009: An expired policy is a coverage answer, not a fraud signal

- Date: 2026-12-10
- Decision: the auditor emits `incident_outside_policy_window` as a coverage
  finding. The arbiter answers `not_covered` and cites C-01 plus the policy
  evidence. Fraud risk stays low.
- Why:
  - the held-out case CLM-HOL-010 exposed a pipeline that approved a claim on an
    expired policy, which is the worst possible false approval;
  - accusing someone of fraud because a renewal lapsed would be wrong.
- Owner: team-01

## D-010: Text and audio are our workstream; image and PDF are the collaborator's

- Date: 2026-12-10
- Decision: `app/agents/text.py` owns all text parsing and exposes
  `build_evidences` for reuse. `app/agents/audio.py` owns transcripts and has an
  unimplemented `transcribe` hook. The PDF and image agents stay separate files so
  the other workstream can replace them without touching this code.
- Why:
  - two people editing the same regex is the classic way to lose an afternoon;
  - both readers emit the same evidence ids, so the auditor and arbiter do not
    care which one produced them;
  - the audio agent refuses to guess a transcript, which keeps the evidence store
    honest.
- Owner: team-01
- Branch: the submission branch is `BRANCH_STAR`, per the organisers' email.
  `team-01` was deleted.

## D-011: One local app for intake, cases and decisions

- Date: 2026-12-10
- Decision: `app/api.py` serves the interface and the API from one process, with the
  markup, CSS and JavaScript in `app/static` and no frontend build step. Routes:
  `/` app, `/api/cases`, `/api/claims`, `/api/claims/{id}`, `POST /api/claims`,
  `/api/export/{id}`, `/api/health`. The old read-only `app.web` portal is gone.
- Why:
  - `SUBMISSION.md` asks to "montrer les sorties des specialistes" and to "afficher
    la decision, les citations et le score de fraude", so the demo needs a screen;
  - the same screen can start a claim from uploaded files and inspect the sealed
    cases, which keeps the demo to one URL;
  - plain static assets avoid a bundler on the venue machine while still allowing
    the dynamic island, theme switch and live capability status;
  - the decision layer stays deterministic; the upload endpoint only writes a
    temporary claim and calls the same `run_claim` pipeline as the CLI.
- Not doing: accounts, editing a decision, sending a letter. The app can accept
  evidence and show a dossier, but it cannot approve or email a claim.
- Revisit: persist uploaded dossiers and add an explicit human approval trail only
  when there is a real reviewer and a store for their decisions.
- Owner: team-01
