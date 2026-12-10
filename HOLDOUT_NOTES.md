# Held-out set: what it caught

Ten cases written after the decision rules were fixed, with the expected answers
recorded before the first run. It exists to answer the question judges ask:
"did you measure on cases you did not tune on?"

## Timeline, honestly

| Step | What happened |
| --- | --- |
| 1 | Wrote `data/holdout/claims.json` and `expected-results.json` |
| 2 | First run: 6 of 10 matched |
| 3 | Found 3 pipeline defects and 2 mistakes in my own expected file |
| 4 | Fixed the code, fixed the data, reran: 10 of 10 |

Recording step 3 matters more than step 4. A clean 10/10 with no history would be
less believable than a documented 6/10 that turned into 10/10.

## Defects the held-out set found in the pipeline

| Case | What happened | Cause | Fix |
| --- | --- | --- | --- |
| CLM-HOL-010 | Expired policy answered `covered` | The arbiter never checked the coverage window, though the auditor had already flagged it | The auditor now raises `incident_outside_policy_window`; the arbiter answers `not_covered` and quotes C-01 |
| CLM-HOL-007 | Third-party-only policy answered `undetermined` | The arbiter had no branch for "policy does not include collision cover" | New branch answers `not_covered` and cites the policy evidence |
| CLM-HOL-003 | Correct, but only after a fix | The exclusion fired on any retrieved C-02 rather than on a declared mechanical failure | The exclusion now also requires the incident type to be mechanical |

The first two are the interesting ones: the four labelled cases never exercised
them, because every labelled policy happened to cover collisions and to be valid
on the incident date.

## Mistakes in my own expected file

| Case | What I wrote | What the code did | Verdict |
| --- | --- | --- | --- |
| CLM-HOL-002 | covered, low risk | fraud review, medium | The estimate date I typed was 3 days before the incident, so the pipeline was right and I was wrong. Fixed the estimate date. |
| CLM-HOL-005 | covered, low risk | fraud review, medium | Same mistake, estimate dated a month before the incident. Fixed the estimate date. |
| CLM-HOL-006 | high risk | medium risk | One contradiction weighs 0.35, and the high band starts at 0.60. My guess about my own thresholds was wrong; the expectation was corrected, the threshold stayed. |
| CLM-HOL-007 | cites C-02 | cites C-01 | C-02 is about mechanical failure. A policy that never covered collision is answered by C-01 plus the policy evidence. My expectation was wrong. |

No threshold was moved to make a case pass. Only two dates in the test data,
which were transcription errors, and three expectations, which were wrong.

## What this set still does not prove

- No confirmed fraud cases, so precision and recall for fraud are not computed.
- Every case is synthetic and written by the same person who wrote the rules, so
  it is a regression set, not an independent benchmark.
- Two areas are untested: scanned PDFs, and raster photographs.

## Next step for this set

Write ten more cases with a different author, ideally your collaborator, using
only the policy text and the schema, not the code. That is the closest thing to a
real blind test available before the deadline.
