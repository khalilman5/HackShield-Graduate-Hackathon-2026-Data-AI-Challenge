> Historical snapshot. For the latest prompt cleanup and verification, see [PROMPT_REVIEW.md](PROMPT_REVIEW.md). The obsolete evaluation entry point and the transcription compatibility route have since been repaired. The web decision architecture remains unchanged.

# Integration audit — 11 December 2026

## Verified current branch

The active entry point is `app.api:app`. It serves `app/static`, validates uploaded
forms, runs `app.orchestrator.run_claim`, and returns the typed EvidenceStore,
decision, citation report and reader diagnostics. Form handling is local in the
orchestrator. Text attachments optionally invoke `agent/Text agent/text_agent.py`;
quoted facts are validated before they enter evidence attributes. Image, PDF and
audio readers have explicit fallback paths.

155 offline tests passed using `python -m pytest tests`. These include API upload,
custom Other incident text, quoted text output integration, schema validation,
invalid citations, absent evidence, blindness and review behavior. Network calls
are disabled in local tests; this is not a live provider/model-quality claim.

The deterministic evaluation (`scripts/evaluate.py`, with Groq text extraction
disabled for this measurement) matched decision, route, fraud level and required
citations for all four public cases and ten local validation cases. Results are
in `results/eval-report.json` and `results/eval-report.md`. Local validation data
does not establish independent real-world generalization. Millisecond rule-only
latencies must not be presented as full Groq/vision/OCR pipeline latency.

## Routine fixes completed

- Root `.env` key lookup is now consistent for health reporting and audio.
- Text reader diagnostics report `groq+rules` when Groq actually contributed.
- The Text badge uses its own capability instead of an unconditional green dot.
- Test tools are declared in `requirements-dev.txt`.
- Tests disable external readers so a developer's local API key cannot make
  regressions send claim fixtures to Groq or incur API charges.
- The new text-agent tests are included in the repository's default test suite.
- A real key was present in `.env.example`; it was replaced with a placeholder.
  The local `.env` was not changed. No tracked `.env` files or reachable `.env`
  history were found. Rotate the exposed example key before publishing.

## Critical changes awaiting owner approval

1. **Architecture:** the active decision core uses `app/agents` deterministic
   modules, not the earlier standalone Groq CR/FA/auditor/arbiter or letter generator.
   The active API exports ES and decision together in a bundle, with the decision
   separate from the typed ES core. It does not generate the earlier PDF letter.
   Changing this affects model behavior, API cost, data transfer and latency.
2. **Policy dates (fixed with approval):** upload parameters `effective_from`
   and `effective_to` now reach the inline policy, resolver and evidence. Invalid
   or reversed dates are rejected. Existing checks can identify out-of-period
   incidents as required by the organizer's clause C-01. Contract data is unchanged.

The architecture change remains pending explicit approval. Date propagation was
approved conditionally on the GitHub requirements and implemented after verifying C-01.
The earlier `app/evaluate.py`, `app/report_evaluation.py`, `app/checks.py` and
some historical documentation target the old pipeline. Current supported commands
are the root README's `scripts/evaluate.py`, `scripts/run_cases.py`, `app.cli`
and `pytest`. Consolidation of the old commands depends on the architecture choice.

## GitHub requirements and remaining limits

The organizer permits a local deterministic implementation; a specific LLM
provider and the advanced architecture are optional. The current tests cover the
minimum four public outcomes, citations, schema and degraded cases. See:

- [Expected results and checks](https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/blob/main/RESULTS_EXPECTATIONS.md)
- [Submission checklist](https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/blob/main/SUBMISSION.md)

Fresh-machine installation, independently labeled semantic citation support,
real-image/OCR accuracy, live provider latency/cost and checkpoint redistribution
terms remain separate checks. The team must rehearse its presentation and confirm
data provenance before submission. A passing local suite cannot certify these.
