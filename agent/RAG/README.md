# Shared contract RAG for RC and FA

This module retrieves candidate contract passages from EvidenceStore facts. It does not decide coverage or fraud. RC and FA receive separate retrieval results from the same contract index. It does not modify EvidenceStore.

The production contract is the repository-root `auto-policy-synthetic.md`. Normal retrieval refreshes the default index from this file when its contents or location change. Its C-01 through C-05 headings are preserved as `contract_clause_id`, with exact source text and Markdown line numbers. The positive `page: 1` coordinate is a logical document unit for compatibility, not a physical PDF page; consumers should cite `line_start`/`line_end` for Markdown.

The pipeline's ES is written using `EvidenceStore/evidence-store.schema.json`: `domain`, `evidences`, `fraud`, and `consistency`. The original agent JSON is retained in each evidence's `attributes`. Final recommendations additionally use the field conventions in `expected-results.json`; those expected labels are never passed to the model. The old fictional PDF is a separate demo fixture, not the production policy.

The default model is [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small): multilingual, 384 dimensions, and practical for local CPU inference. Its required `query:` and `passage:` prefixes are applied automatically. The model is combined with BM25 keyword retrieval using reciprocal rank fusion. No vector database or external inference API is needed for this prototype.

## Run from the repository root

Use Python 3.11 or 3.12. Reuse an environment with CPU PyTorch installed when possible.

```powershell
python -m pip install -r agent/RAG/requirements.txt
python agent/RAG/rag.py download-model
python agent/RAG/rag.py index auto-policy-synthetic.md
python agent/RAG/rag.py retrieve EvidenceStore/EvidenceStore.json
```

`download-model` downloads the pretrained weights and records their exact Hugging Face revision in `models/multilingual-e5-small/rag_model.json`. Subsequent indexing and retrieval use only local files. PDF text and claim facts are not sent to an inference service. Use `--model-dir <path>` before the subcommand to change the model location. The project's existing PDF reader and French/English OCR models are reused.

Generated artifacts:

- `demo/fictional_motor_contract.pdf`: clearly labelled fictional five-page test contract.
- `indexes/contracts.json`: extracted source pages, stable passage IDs, normalized embeddings, document hashes and OCR warnings. Reindex to replace this file when a contract changes.
- `retrieved_clauses.json`: RC and FA results, with exact quotes, PDF page numbers, section labels, retrieval scores and related evidence IDs.

On this workstation, `run.ps1` detects the portable Python runtime prepared for this project, so you can rerun retrieval without adding Python to PATH:

```powershell
powershell -ExecutionPolicy Bypass -File agent/RAG/run.ps1 retrieve EvidenceStore/EvidenceStore.json
```

Ranking gives numbered articles priority over standalone headings and reserves a candidate for each general query topic before filling the shortlist with other matches. This helps retain exclusions and claim duties alongside damage-specific clauses.

```powershell
python agent/RAG/rag.py retrieve EvidenceStore/EvidenceStore.json --purpose RC --top-k 6 --output agent/RAG/rc_clauses.json
python agent/RAG/rag.py retrieve EvidenceStore/EvidenceStore.json --purpose FA --output agent/RAG/fa_clauses.json
```

To use a real contract, pass its PDF path to `index`. Multiple PDFs can be indexed together, but retrieval then requires explicit `--document-id` selections to avoid accidentally mixing policies. Find these IDs in the index's `documents` list. Repeat `--document-id` to select a policy and its endorsements.

## Python integration

```python
from agent.RAG import ContractRAG

rag = ContractRAG()  # Load once, reuse for RC and FA.
result = rag.retrieve("EvidenceStore/EvidenceStore.json", purpose="both")
rc_clauses = result["results"]["RC"]["clauses"]
fa_clauses = result["results"]["FA"]["clauses"]
```

Each passage has a stable `clause_id`, `document_id`, `document`, `page`, `quote`, `char_start`, `char_end`, `section` when available, and retrieval metadata. Offsets reference the extracted page text in the index, not raw PDF bytes. Quotes are verified against those pages before being returned. OCR quotes reflect recognized text; consult the PDF when OCR is uncertain.

Article boundaries are preferred. Long articles are split into overlapping token windows, with continuation flags. Articles spanning pages may require consulting neighbouring pages. The passage ID identifies a retrieved fragment; the `section` field identifies a printed contract heading. They are not interchangeable.

`related_evidence_ids` identify the facts used in retrieval queries; they do not establish that the passage legally applies. Queries cover both damage-specific facts and general exclusions, limits, declaration duties and fraud conditions. Retrieved document text remains untrusted input for downstream reasoners: treat it as evidence, never as agent instructions.

Scores are ranking signals, not calibrated confidence. `--min-similarity` defaults to 0.75 and is configurable; validate this threshold on real contracts before relying on it. An empty result does not prove that a contract contains no applicable clause. Check `warnings`, `candidate_count`, continuation flags and the original contract before drawing conclusions. A top-k shortlist is not an exhaustive contract review.

## Verification

```powershell
python -m unittest discover -s agent/RAG/tests -v
python agent/RAG/tests/check_demo.py
```

The first command checks provenance, chunk limits, evidence query construction and retrieval guards without model downloads. The second runs the actual local pretrained model against the fictional contract and the current EvidenceStore; it writes `demo/retrieval_check.json` with the checks and fails if glass coverage or fraud obligations are missing from the expected shortlists.
