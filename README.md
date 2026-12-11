<h1 align="center">VeriClaim</h1>

<p align="center">
  <a href="docs/demo/vericlaim-demo.mp4">
    <img src="docs/demo/poster.png" alt="VeriClaim demo" width="840">
  </a>
</p>

VeriClaim reviews synthetic motor insurance claims. It extracts and cites evidence, checks the policy, measures contradictions, and either calculates an eligible amount or routes the claim for review.

## Install on Windows

Use 64-bit Python 3.12 and run these commands from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe agent/RAG/rag.py download-model
.\.venv\Scripts\python.exe "Raisonneur contrat/contract_reasoner.py" --download-model
```

The last two commands download the E5 retrieval model and the shared mDeBERTa NLI model once. The repository includes the ClaimLens YOLO checkpoint and English and French Tesseract language files. The four reasoning stages run locally after model setup.

For optional Groq extraction, copy `.env.example` to `.env` and set `GROQ_API_KEY` there. Local reasoning works with an empty key. The app shows reader availability at `/api/health`.

## Run the web app

```powershell
.\run.ps1
```

Open <http://127.0.0.1:8000>. For another port, use `.\run.ps1 -Port 8001`. This command launches the server directly.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

Choose **New claim** to submit a synthetic dossier, **Case files** to see the published examples, or **Metrics** to inspect the evaluation methods and scores. The completed dossier can be downloaded as JSON.

## Run tests and reproduce the results

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests
.\.venv\Scripts\python.exe -m scripts.evaluate_nli --output results/synthetic/organizer-cases.json
.\.venv\Scripts\python.exe -m scripts.evaluate_metrics
```

- [Synthetic dataset results](results/synthetic/README.md) contain the four organizer cases evaluated through the current local NLI pipeline.
- [Metrics snapshot](results/model-metrics.json) is the benchmark data shown by the interface.
- [Reference baseline](results/eval-report.md) contains the earlier deterministic case-library comparison.

## Documentation

- [Workflow](HOW_IT_WORKS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Evaluation methods](docs/EVALUATION.md)
- [Submission notes](SUBMISSION.md)

Use the supplied synthetic fixtures for evaluation. Keep local credentials and private claim exports out of the repository.
