# Prompt and integration review - 11 December 2026

## Attached dossier

CLM-APP-2EB2C3 declares 2020-10-01 with a policy period of 2026-01-01 to
2026-12-31. Its PDF facts also contain 2020 dates. It was rejected under C-01;
its readers were form rules, PDF rules and YOLO. That result was not caused by
Groq confusion. The attached file was read only and not sent to Groq.

## Changes

- Removed five duplicate reasoning-stage provider implementations in favor of
  one strict, bounded request client; reduced system prompt text by roughly
  40-55% while retaining evidence, uncertainty and citation rules.
- Consolidated repeated clause quotes and excluded UI/photo/expected-label data.
- Bounded text/PDF inputs, preserved PDF page provenance, and merged conflicting
  extraction results as ambiguous rather than guessing.
- Removed import-time environment overrides and unified root/legacy key lookup.
- Fixed missing optional PDF fields being mistaken for extraction failures.
- Cached offline demo cases and the YOLO detector; removed a duplicate audit run
  and full repeated evidence attributes from report display responses.
- Replaced the broken legacy evaluation entry point with the supported evaluator.
- Unified the AI dependency manifest with the root requirements; fixed p95 rank.
- Restored the existing transcription API compatibility route using the same
  speech reader and bounded upload limits. Updated its stale French-message
  assertions to the English API wording required by the current UI.

## Verification

189 app/unit/integration tests, 62 standalone reasoning/letter tests and 13 RAG
tests passed. The six unittest subtests also passed. JavaScript syntax checks
passed. Live synthetic text and PDF prompt checks passed. A fictional web upload
used actual YOLO plus live Groq PDF extraction, returned a photo with two boxes,
and produced covered / automatic / 1550 EUR in 8.81 seconds.

The active web decision architecture was preserved: contract, fraud, audit and
arbitration remain local rules. Standalone Groq reasoning prompts were improved,
not automatically connected to web decisions. No coverage rules or supplied
policy data were weakened to obtain a covered outcome.
