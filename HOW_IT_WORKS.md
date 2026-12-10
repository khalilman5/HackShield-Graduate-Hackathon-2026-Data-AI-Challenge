# How VeriClaim works, step by step

Written for a reader who has not seen the code. Every number below comes from an
actual run, not from memory. To reproduce it:

```powershell
cd C:\Users\zines\projects\HackShield
$env:PYTHONPATH="."
.venv/Scripts/python.exe scripts/trace.py CLM-SYN-003
```

## The one-sentence version

There is **no AI model**. It is a fixed Python program that reads files with
pattern matching, compares the numbers it finds, and follows a decision tree whose
rules are written by hand and printed in the output.

That is a deliberate choice, not a shortcut. Here is why, and what it costs.

## Why no model

| Question a judge asks | What a model would give us | What we have |
| --- | --- | --- |
| Can you reproduce the result? | no, output varies with temperature | yes, same input, same output, always |
| Why this decision? | "the model decided" | a printed reason per step |
| What does an email cost? | a token bill and an API key | 0 EUR, no key, no network |
| Can it run offline on the venue laptop? | needs internet | yes |
| Can an auditor check a citation? | hard, the text is generated | yes, ids are looked up in the store |

The trade: a real LLM would read messy French emails and scanned PDFs far better
than pattern matching. That is the honest limit, and it is the first thing to add
after the hackathon.

## What "agent" means here

Not a separate bot, not a chat session. Each agent is a small file with one job
that reads certain files and returns evidence rows. The coordinator is code that
calls them in a fixed order. `ARCHITECTURE.md` requires exactly this: the plan
must not be chosen by a model.

```text
coordinator (orchestrator.py)
   |
   +-- form    reads claim.json fields
   +-- text    reads .txt / .md repair documents
   +-- audio   reads a supplied transcript
   |
   +-- pdf     (placeholder, hands bytes to the text parsers)
   +-- image   (placeholder, reads text inside SVGs)
```

## A real run, stage by stage: CLM-SYN-003

That is the fraud case. It declares 9800 EUR while the repair estimate says
1850 EUR, and the estimate is dated before the incident.

### Step 0, read the dossier

```
claim_id        : CLM-SYN-003
incident date   : 2026-11-25
incident type   : collision
declared amount : 9800.0 EUR
attachments     : damage-left-side.svg, repair-estimate.txt
```

### Step 1, resolve the policy

```
policy_id    : POL-SYN-AUTO-003
coverage     : ['collision_damage']
deductible   : 750.0 EUR
valid        : 2026-06-01 to 2026-12-31
```

### Step 2, validate

Files exist, types are supported, a policy is found. Result `ok = True`. If a file
were missing, the run stops here with `invalid_input` and never guesses.

### Step 3, specialists read their own files

```
form agent   -> 5 rows
text agent   -> 3 rows   (amount, date, zone)
pdf agent    -> 0 rows   (no .pdf in this dossier)
image agent  -> 1 row    (left side damage)
```

### Step 4, the EvidenceStore

Nine rows, each with an id, a source type and a confidence. Example:

```
ev-pdf-estimate-amount   pdf   conf=0.99
    Le devis de reparation indique un montant de 1850 EUR TTC.
```

### Step 5, the consistency auditor

It compares stored rows against each other, never the raw files:

- **amount mismatch:** declared 9800 is 5.3 times the estimate 1850
- **impossible date:** the estimate is dated 7 days before the incident

Status becomes `inconsistent`.

### Step 6, contract reasoner

Plain word matching over the policy text, one clause per observed fact, and the
reason is printed:

```
topic: collision_damage     because: the declared incident is a collision
topic: contradiction        because: the dossier contains a material contradiction
topic: deductible           because: a potentially covered claim carries a deductible

C-04  score=0.86  terms=declared, date, repair, estimate, fraud, review
C-01  score=0.59  terms=collision, damage, covered, declared, event
```

### Step 7, fraud aggregator

```
+0.35  amount_mismatch
+0.30  estimate_predates_incident
score : 0.65   level : high
note  : a fraud score is a risk signal, not proof of fraud
```

Two weights add up, which is the whole "model": a table of numbers, printed.

### Step 8, blind arbiter

It receives the store, the audit, the fraud result and the clause list. No file
path, no folder. Result:

```
decision        : undetermined
route           : fraud_review
eligible amount : none
confidence      : 0.90
```

### Step 9, citation validator

Every cited id is looked up. All five exist in the store, so all are accepted. If
one did not exist, the answer would be rejected and routed to a human.

### Step 10, the output

The JSON in `results/example-decision.json`, with decision, route, fraud score,
signals, eligible amount, citations and confidence.

## The decision tree, in full

```text
mechanical failure declared?          -> not_covered, cite C-02
incident outside the policy window?   -> not_covered, cite C-01
policy has no collision coverage?     -> not_covered, cite C-01
fraud score high or contradictions?   -> undetermined, fraud_review
an evidence gap?                      -> undetermined, human_review
estimate available and covered?       -> covered, estimate minus deductible
anything else                         -> undetermined, human_review
```

Seven branches, in this order. That is the entire brain.

## About the image and PDF agents

They exist, but they are placeholders in the sense that matters to you.

| Agent | What it really does now | Who owns it |
| --- | --- | --- |
| `image.py` | reads the visible text inside the synthetic SVG drawings. Refuses PNG and JPEG with `image_not_supported` | your partner |
| `document.py` | reads only `.pdf` files, nothing else | your partner |

Concretely: **your typical claim's estimate is a `.txt` file, so it is my `text.py`
that produces the real numbers in every graded case.** The PDF agent gets an empty
list in all four labelled cases. The image agent reads one SVG per case so we have
a third modality, but it does no vision, no pixels, no model.

So the answer to "did you incorporate them": no vision, no real PDF parsing. Both
files are left for your partner to make real, and nothing in my decision layer
depends on how they do it, as long as they emit the same evidence ids:

- `ev-pdf-estimate-amount` with `amount_eur`
- `ev-pdf-estimate-date` with `estimate_date`
- `ev-pdf-estimate-zone` with `zone`
- `ev-image-<slug>-damage` with `zone` and `finding`

That contract is in `app/agents/text.py` as `build_evidences`, so your partner can
call it instead of rewriting the regexes.

## What I would change with more time

1. Wire a real LLM for the text agent only, with the same evidence output, and
   compare it against the pattern reader on the ten held-out cases. That is a
   measurable, defensible upgrade.
2. Let your partner replace the image agent and measure it on real photos.
3. Move the fraud weights out of code into a versioned table, so a reviewer can
   argue with thresholds without editing Python.
