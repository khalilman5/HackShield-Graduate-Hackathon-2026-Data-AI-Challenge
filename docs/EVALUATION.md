# Evaluation and verification

## Repeatable offline checks

```
python -m pip install -r requirements-dev.txt
python -m pytest tests
python -m scripts.evaluate
```

The four organizer cases and ten local validation cases use the deterministic
pipeline, with external model calls explicitly disabled. `results/eval-report`
records that scope. The compatibility command `python app/evaluate.py` delegates
to the same evaluation; the obsolete Groq-pipeline evaluator was removed.

Local checks cover UI/API contracts, uploads, dates and amounts, source quotes,
unknown citations, degraded input, prompt bounds, fragment preservation, duplicate
and conflicting values, offline example browsing, caching and photo overlays.
The separate Groq reasoning tools expose `--self-test`; RAG tests are under
`agent/RAG/tests`. These checks are not claims of live model accuracy.

## Live extraction

Set GROQ_API_KEY in the root `.env`, start `python -m uvicorn app.api:app`, and
submit a fictional claim. Inspect `readers`: `pdf: llm` means Groq extraction ran;
`pdf: rules` means the fallback ran. The dossier's `analysis.provider_calls`
contains available model names and token usage for the upload. A quota or network
failure remains visible in issues and must not be reported as a successful model
call. Example browsing deliberately makes no model calls.

A real YOLO + Groq-PDF + web-report smoke test of the fictional 2026 fixture took
8.81 seconds on this machine and returned covered, automatic, 1550 EUR, with two
damage boxes. This is one measured sample, not a latency benchmark or accuracy
estimate. Separate short synthetic text and PDF extraction samples passed live
Groq validation. No attached client dossier was sent in those prompt tests.

Estimate service cost from measured input/output tokens and the provider's
current model prices; do not treat offline rule timings as LLM latency or cost.
Use independent annotated data for semantic citation support, field accuracy,
photo detection accuracy, calibration or real-world fraud claims. Those are not
established by a few public examples or mocked tests.
