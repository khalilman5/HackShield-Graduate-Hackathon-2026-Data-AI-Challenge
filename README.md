# HackShield claim processing pipeline

The Python orchestrator runs the image and PDF agents, builds the EvidenceStore,
retrieves policy clauses, and runs the contract reasoner, fraud aggregator,
coherence auditor and blind arbiter. Their results are merged into the
EvidenceStore. The final stage generates a PDF report in the claimant's language.

## Installation

Use **64-bit Python 3.11 or 3.12**. From the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set your own `GROQ_API_KEY`. The Groq model must support the
structured JSON responses used by the reasoning stages. Live runs require
internet access and available API quota; evidence and clauses are sent to Groq.
Do not commit real keys or private claims.

On Linux/macOS, use `python3.12 -m venv .venv` and `.venv/bin/python` instead.
Node.js is not required. The root `requirements.txt` is the installation source
for the whole app. Existing folder requirements files forward to it to prevent
conflicting versions. The image agent retains its `pyproject.toml` for optional
standalone package installation.

## Models and system dependencies

Download the RAG embedding model once (internet required):

```powershell
.\.venv\Scripts\python.exe agent/RAG/rag.py download-model
```

Normal retrieval automatically indexes the root `auto-policy-synthetic.md` and
refreshes its index when that policy changes. The old fictional PDF is a demo
fixture. Preserve the image checkpoint at
`agent/Image agent/image_agent/weights/claimlens_best.pt` and OCR language files
`eng.traineddata` and `fra.traineddata` in `agent/PDF agent/models/tessdata/`.
The RAG model cache may be absent from a fresh checkout; download it as above.

CPU execution is supported. GPU execution optionally requires a compatible
PyTorch CUDA installation. On Windows, tesserocr provides wheels; systems that
build it from source need Tesseract and Leptonica development libraries and a
compiler installed first. A developer's temporary `.ocr_runtime` folder is not
part of installation.

PDF generation uses installed fonts (Windows Arial or Linux DejaVu where
available). If needed, set `PDF_FONT_REGULAR` and `PDF_FONT_BOLD` to suitable
TrueType fonts supporting the claim language. Arabic layout libraries and
Windows timezone data are included in the requirements.

## Run

To run an official synthetic case, including its matching policy and labeled
SVG/text evidence (no photographic vision inference in this mode):

```powershell
.\.venv\Scripts\python.exe app/orchestrator.py --synthetic --claim-id CLM-SYN-001
```

For all four official cases plus a removed-attachment perturbation:

```powershell
.\.venv\Scripts\python.exe app/evaluate.py --letter --request-interval 40 --input-usd-per-million 0.33 --output-usd-per-million 0.71
```

See [evaluation methodology](docs/EVALUATION.md), [architecture](docs/ARCHITECTURE.md),
[model/data provenance](docs/DATA_AND_MODELS.md), [submission checklist](SUBMISSION.md)
and [presentation script](docs/PRESENTATION.md). Actual results and failures are
saved under `results/`; expected labels are never supplied to the reasoning agents.

From the repository root, use actual image and PDF paths:

```powershell
.\.venv\Scripts\python.exe app/orchestrator.py --image "agent/Image agent/3c139c978ec876962fd9.jpg" --pdf "agent/PDF agent/accident_report_english_scanned.pdf"
```

Outputs: `EvidenceStore/EvidenceStore.json` and
`output/pdf/lettre_de_sortie.pdf`. The JSON is checked against
`EvidenceStore/evidence-store.schema.json` before saving.

Use `--claim-id CLM-SYN-001` to select a record from the default `claims.json`,
or also provide `--claim-file path/to/claims.json`. Example attachment references
do not replace the explicit `--image` and `--pdf` inputs; those files must exist.
`expected-results.json` describes example results, not guaranteed model accuracy.

To generate only the report from an already completed EvidenceStore:

```powershell
.\.venv\Scripts\python.exe app/orchestrator.py --evidence-store EvidenceStore/EvidenceStore.json
```

For the intake and validation interface:

```powershell
.\.venv\Scripts\python.exe app/validation.py --serve --port 8080
```

Visit `http://localhost:8080`. This interface handles intake and validation;
use the orchestrator CLI above for the complete analysis pipeline.

## Optional checks

Run every local regression suite and save a summary with:

```powershell
.\.venv\Scripts\python.exe app/checks.py
```

After a live evaluation, `python app/report_evaluation.py` builds
`docs/RESULTS.md` and `results/summary.json` from the recorded reports.

Tests use Python's built-in unittest, with no separate test dependency.
Installation does not run tests or make Groq calls.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s app -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s agent/RAG/tests -p "test_*.py"
```

Reasoning and letter modules also expose `--self-test` for local checks.
Fixture checks verify implementation behavior, not insurance decision accuracy.
A live run additionally requires valid inputs, model assets and API quota.
