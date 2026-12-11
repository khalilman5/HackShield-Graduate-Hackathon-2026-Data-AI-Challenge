"""Index contract PDFs and retrieve source-backed passages for RC and FA."""

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from EvidenceStore.evidence_store import agent_view
MODEL_ID = "intfloat/multilingual-e5-small"
DEFAULT_MODEL = ROOT / "models" / "multilingual-e5-small"
DEFAULT_INDEX = ROOT / "indexes" / "contracts.json"
DEFAULT_CONTRACT = PROJECT_ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
ARTICLE = re.compile(r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?(?:article|clause|section)[ \t]+(?:[A-Za-z]+-)?\d+[\w.\-]*[^\n]*")
PURPOSES = {
    "RC": [
        "Motor insurance coverage for the reported damage and accident. Garanties dommages collision bris de glace.",
        "What are the general exclusions from motor insurance cover? Exclusions generales: dommages intentionnels, dommages preexistants, usure, alcool, dates et territoire.",
        "Policy schedule, insured vehicle, period of cover, deductible and compensation limits. Conditions particulieres franchise plafonds garanties.",
    ],
    "FA": [
        "Claim declaration duties, supporting evidence, invoices and accident statements. Obligations declaration justificatifs sinistre.",
        "Fraud intentional misrepresentation fabricated evidence duplicate claims and false declarations. Fraude fausse declaration preuves falsifiees.",
    ],
}


def read_json(path):
    def invalid(value):
        raise ValueError(f"Invalid JSON constant: {value}")
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=invalid)


def save_json(path, value):
    """Replace the destination only after serialization and writing succeed."""
    path = Path(path)
    content = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def download_model(directory=DEFAULT_MODEL):
    """Download weights, not an inference API. Later indexing and retrieval are offline."""
    from huggingface_hub import HfApi, snapshot_download

    info = HfApi().model_info(MODEL_ID)
    files = {entry.rfilename for entry in info.siblings}
    weight = "model.safetensors" if "model.safetensors" in files else "pytorch_model.bin"
    snapshot_download(
        MODEL_ID, revision=info.sha, local_dir=str(directory),
        allow_patterns=[weight, "config.json", "tokenizer.json", "tokenizer_config.json",
                        "sentencepiece.bpe.model", "special_tokens_map.json"],
    )
    save_json(Path(directory) / "rag_model.json", {"model_id": MODEL_ID, "revision": info.sha})
    return {"model_id": MODEL_ID, "revision": info.sha, "directory": str(directory)}


class E5Encoder:
    def __init__(self, directory=DEFAULT_MODEL):
        import torch
        from transformers import AutoModel, AutoTokenizer

        directory = Path(directory)
        if not (directory / "rag_model.json").is_file():
            raise ValueError("Embedding model missing. Run: python agent/RAG/rag.py download-model")
        self.identity = read_json(directory / "rag_model.json")
        if self.identity.get("model_id") != MODEL_ID:
            raise ValueError("This retriever expects the multilingual E5 small model.")
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        self.model = AutoModel.from_pretrained(directory, local_files_only=True, trust_remote_code=False).eval()

    def encode(self, texts, kind):
        import numpy as np

        vectors = []
        for start in range(0, len(texts), 8):
            batch = [f"{kind}: {text}" for text in texts[start:start + 8]]
            # Chunking and query construction must respect the model's context budget.
            if any(len(self.tokenizer.encode(text)) > 512 for text in batch):
                raise ValueError("Text exceeds the E5 context window; reduce chunk or query size.")
            inputs = self.tokenizer(batch, padding=True, truncation=False, return_tensors="pt")
            with self.torch.inference_mode():
                hidden = self.model(**inputs).last_hidden_state
                mask = inputs["attention_mask"].unsqueeze(-1)
                pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
                vectors.extend(self.torch.nn.functional.normalize(pooled, p=2, dim=1).cpu().numpy())
        return np.asarray(vectors, dtype="float32")


def tokens(text):
    text = "".join(char for char in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(char))
    return re.findall(r"\w+", text, flags=re.UNICODE)


def bm25_scores(passages, query):
    """Positive-IDF BM25 works even for very small contract collections."""
    terms = set(tokens(query))
    counts = [Counter(tokens(text)) for text in passages]
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / max(len(lengths), 1) or 1
    scores = [0.0] * len(counts)
    for term in terms:
        frequency = sum(term in count for count in counts)
        idf = math.log(1 + (len(counts) - frequency + 0.5) / (frequency + 0.5))
        for index, count in enumerate(counts):
            tf = count[term]
            if tf:
                scores[index] += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * lengths[index] / average))
    return scores


def chunk_page(text, tokenizer, max_tokens=380, overlap=50):
    """Keep article boundaries and exact character offsets; split long articles with overlap."""
    if not 32 <= max_tokens <= 440 or not 0 <= overlap < max_tokens:
        raise ValueError("Use 32..440 chunk tokens and an overlap smaller than the chunk size.")
    starts = sorted({0, *(match.start() for match in ARTICLE.finditer(text)), len(text)})
    for lower, upper in zip(starts, starts[1:]):
        segment = text[lower:upper]
        offsets = tokenizer(segment, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
        if not offsets:
            continue
        for start in range(0, len(offsets), max_tokens - overlap):
            stop = min(start + max_tokens, len(offsets))
            left, right = lower + offsets[start][0], lower + offsets[stop - 1][1]
            quote = text[left:right]
            if quote.strip():
                chunk = {"quote": quote, "char_start": left, "char_end": right,
                         "is_continuation": start > 0, "continues": stop < len(offsets)}
                heading = ARTICLE.search(segment)
                if heading:
                    chunk["section"] = heading.group().strip()
                yield chunk
            if stop == len(offsets):
                break


def read_contract(path):
    path = Path(path)
    if path.suffix.lower() in {".md", ".markdown"}:
        return {"pages": [{"page_number": 1, "status": "markdown", "text": path.read_text(encoding="utf-8-sig")}]}  # one logical document, not a PDF page
    # Reuse the project's French/English OCR without importing its Groq claim extractor.
    pdf_directory = str(ROOT.parent / "PDF agent")
    if pdf_directory not in sys.path:
        sys.path.insert(0, pdf_directory)
    from pdf_agent import read_pdf
    return read_pdf(path, use_ocr=True)


def evidence_queries(store, purpose, tokenizer):
    """Use claim facts, not file paths, IDs, bounding boxes or duplicated source quotes."""
    store = agent_view(store)
    if purpose not in PURPOSES:
        raise ValueError("Purpose must be RC or FA.")
    if not isinstance(store, dict) or not isinstance(store.get("claim_id"), str) or not store["claim_id"].strip():
        raise ValueError("EvidenceStore must have a nonempty claim_id.")
    evidence = store.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("EvidenceStore must contain evidence items.")
    ignored = {"source_quote", "source_ref", "box_xyxy_pixels", "unverified_fields"}

    def facts(value, field=""):
        if isinstance(value, dict):
            for key, item in value.items():
                if key not in ignored and "confidence" not in key:
                    yield from facts(item, f"{field} {key}".strip())
        elif isinstance(value, list):
            for item in value:
                yield from facts(item, field)
        elif isinstance(value, (str, bool, int, float)) and str(value).strip():
            yield f"{field.replace('_', ' ')}: {value}"

    queries = []
    seen_ids = set()
    for item in evidence:
        if not isinstance(item, dict) or not isinstance(item.get("evidence_id"), str) or "data" not in item:
            raise ValueError("Each evidence item needs an evidence_id and data.")
        identifier = item["evidence_id"]
        if not identifier.strip() or identifier in seen_ids:
            raise ValueError("Evidence IDs must be nonempty and unique.")
        seen_ids.add(identifier)
        parts = list(dict.fromkeys(facts(item["data"])))
        if not parts:
            continue
        # Split facts across queries rather than silently truncating long evidence.
        prefix = PURPOSES[purpose][0] + " Reported facts: "
        current = prefix
        for part in parts:
            offsets = tokenizer(part, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
            for start in range(0, len(offsets), 260):
                section = part[offsets[start][0]:offsets[min(start + 260, len(offsets)) - 1][1]]
                if len(tokenizer.encode("query: " + current + section)) > 440:
                    queries.append({"text": current, "evidence_ids": [identifier]})
                    current = prefix
                current += section + "; "
        if current != prefix:
            queries.append({"text": current, "evidence_ids": [identifier]})
    if not queries:
        raise ValueError("EvidenceStore has no usable claim facts.")
    queries.extend({"text": text, "evidence_ids": []} for text in PURPOSES[purpose])
    return [{"query_id": f"{purpose.lower()}_q{index + 1}", **query} for index, query in enumerate(queries)]


class ContractRAG:
    def __init__(self, model_directory=DEFAULT_MODEL, encoder=None):
        self.encoder = encoder if encoder is not None else E5Encoder(model_directory)

    def index(self, pdfs, output=DEFAULT_INDEX):
        documents, chunks, warnings = [], [], []
        output = Path(output).resolve()
        pdfs = [Path(path).resolve(strict=True) for path in pdfs]
        if not pdfs or output in pdfs:
            raise ValueError("Provide contract PDFs/Markdown and a separate output index path.")
        seen = set()
        for path in pdfs:
            if path.suffix.lower() not in {".pdf", ".md", ".markdown"} or not path.is_file():
                raise ValueError(f"Expected a PDF or Markdown contract: {path}")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            document_id = "doc_" + digest[:20]
            extracted = read_contract(path)
            pages = extracted["pages"]
            if not any(page["text"].strip() for page in pages):
                raise ValueError(f"No readable text in {path.name}; check OCR installation.")
            documents.append({"document_id": document_id, "document": path.name, "source_path": str(path),
                              "sha256": digest, "pages": pages_to_source(pages)})
            for page in pages:
                if page["status"] in {"ocr_failed", "image_ocr_failed", "no_embedded_text"}:
                    warnings.append({"document_id": document_id, "page": page["page_number"], "status": page["status"]})
                for chunk in chunk_page(page["text"], self.encoder.tokenizer):
                    if path.suffix.lower() != ".pdf" and re.fullmatch(r"\s*#{1,6}[^\n]*\s*", chunk["quote"]):
                        continue
                    identifier = f"{digest}:{page['page_number']}:{chunk['char_start']}:{chunk['char_end']}"
                    if path.suffix.lower() != ".pdf":
                        chunk.update(source_type="markdown", line_start=page["text"].count("\n", 0, chunk["char_start"]) + 1,
                                     line_end=page["text"].count("\n", 0, max(chunk["char_start"], chunk["char_end"] - 1)) + 1)
                        match = re.search(r"\b(C-\d+)\b", chunk.get("section", ""))
                        if match:
                            chunk["contract_clause_id"] = match.group(1)
                    chunks.append({"clause_id": "cl_" + hashlib.sha256(identifier.encode()).hexdigest()[:20],
                                   "document_id": document_id, "document": path.name,
                                   "page": page["page_number"], "extraction_status": page["status"], **chunk})
        vectors = self.encoder.encode([chunk["quote"] for chunk in chunks], "passage")
        result = {"format_version": 1, "model": self.encoder.identity, "documents": documents,
                  "chunks": chunks, "embeddings": vectors.tolist(), "warnings": warnings}
        save_json(output, result)
        return {"index": str(output), "documents": len(documents), "passages": len(chunks), "warnings": warnings}

    def ensure_contract_index(self, contract=DEFAULT_CONTRACT, output=DEFAULT_INDEX):
        """Select the supplied policy and refresh its index on the next normal run."""
        contract, output = Path(contract).resolve(strict=True), Path(output)
        digest = hashlib.sha256(contract.read_bytes()).hexdigest()
        if output.is_file():
            existing = read_json(output)
            documents = existing.get("documents", [])
            if existing.get("model") == self.encoder.identity and len(documents) == 1 and documents[0].get("sha256") == digest and Path(documents[0]["source_path"]).resolve() == contract:
                return output
        self.index([contract], output)
        return output

    def retrieve(self, evidence_store, index=DEFAULT_INDEX, purpose="both", top_k=10,
                 min_similarity=0.75, document_ids=None):
        import numpy as np

        if purpose not in {"RC", "FA", "both"} or not 1 <= top_k <= 100:
            raise ValueError("Use purpose RC, FA or both, and top_k from 1 to 100.")
        if not math.isfinite(min_similarity) or not -1 <= min_similarity <= 1:
            raise ValueError("min_similarity must be a finite cosine score from -1 to 1.")
        store = read_json(evidence_store) if isinstance(evidence_store, (str, Path)) else evidence_store
        if Path(index).resolve() == DEFAULT_INDEX.resolve() and DEFAULT_CONTRACT.is_file():
            self.ensure_contract_index(DEFAULT_CONTRACT, index)
        data = read_json(index)
        if data.get("format_version") != 1 or data.get("model") != self.encoder.identity:
            raise ValueError("Index format or embedding model changed; rebuild the index.")
        ids = {document["document_id"] for document in data["documents"]}
        selected_ids = set(document_ids) if document_ids else ids
        if not selected_ids or selected_ids - ids:
            raise ValueError("Unknown or empty contract document selection.")
        if len(ids) > 1 and not document_ids:
            raise ValueError("This index contains multiple documents. Select the applicable document_ids explicitly.")
        indices = [i for i, chunk in enumerate(data["chunks"]) if chunk["document_id"] in selected_ids]
        chunks = [data["chunks"][i] for i in indices]
        matrix = np.asarray(data["embeddings"], dtype="float32")
        if matrix.shape != (len(data["chunks"]), 384) or not np.isfinite(matrix).all():
            raise ValueError("Invalid embedding matrix; rebuild the index.")
        # Check citations against the stored extracted pages before returning any passage.
        source_pages = {(doc["document_id"], page["page"]): page["text"] for doc in data["documents"] for page in doc["pages"]}
        for chunk in chunks:
            source = source_pages[(chunk["document_id"], chunk["page"])]
            if source[chunk["char_start"]:chunk["char_end"]] != chunk["quote"]:
                raise ValueError("A passage no longer matches its source page; rebuild the index.")
        matrix = matrix[indices]
        purposes = ["RC", "FA"] if purpose == "both" else [purpose]
        output = {"claim_id": store.get("claim_id") if isinstance(store, dict) else "", "model": data["model"],
                  "documents": [{key: value for key, value in doc.items() if key != "pages"}
                                for doc in data["documents"] if doc["document_id"] in selected_ids],
                  "warnings": [warning for warning in data["warnings"] if warning["document_id"] in selected_ids],
                  "score_note": "Ranking scores are retrieval signals, not coverage or fraud confidence. Empty results do not prove a clause is absent.",
                  "results": {}}
        for target in purposes:
            queries = evidence_queries(store, target, self.encoder.tokenizer)
            query_vectors = self.encoder.encode([query["text"] for query in queries], "query")
            fused, matches, dense_best, lexical_best = {}, {}, {}, {}
            facet_candidates = []
            for query, vector in zip(queries, query_vectors):
                dense = matrix @ vector
                lexical = bm25_scores([chunk["quote"] for chunk in chunks], query["text"])
                eligible = [i for i in range(len(chunks)) if dense[i] >= min_similarity]
                query_fused = {}
                for scores in [dense, lexical]:
                    ranking = sorted(eligible, key=lambda i: (-float(scores[i]), chunks[i]["clause_id"]))[:max(20, top_k)]
                    for rank, i in enumerate(ranking, 1):
                        if scores is lexical and scores[i] <= 0:
                            continue
                        # Prefer numbered contract clauses over standalone page titles.
                        weight = 1.0 if "section" in chunks[i] else 0.35
                        contribution = weight / (60 + rank)
                        fused[i] = fused.get(i, 0) + contribution
                        query_fused[i] = query_fused.get(i, 0) + contribution
                        matches.setdefault(i, set()).add(query["query_id"])
                        dense_best[i] = max(dense_best.get(i, -1), float(dense[i]))
                        lexical_best[i] = max(lexical_best.get(i, 0), float(lexical[i]))
                if not query["evidence_ids"] and query_fused:
                    # Reserve a result for each general contract facet so repeated damage queries
                    # cannot crowd exclusions or declaration duties out of the final shortlist.
                    facet_candidates.append(min(query_fused, key=lambda i: (-query_fused[i], chunks[i]["clause_id"])))
            selected = list(dict.fromkeys(facet_candidates))[:top_k]
            for i in sorted(fused, key=lambda i: (-fused[i], chunks[i]["clause_id"])):
                if len(selected) >= top_k:
                    break
                if i not in selected:
                    selected.append(i)
            ranking = sorted(selected, key=lambda i: (-fused[i], chunks[i]["clause_id"]))
            clauses = []
            for i in ranking:
                related = sorted({identifier for query in queries if query["query_id"] in matches[i] for identifier in query["evidence_ids"]})
                clauses.append({**chunks[i], "retrieval_score": round(fused[i], 6),
                                "semantic_similarity": round(dense_best[i], 6), "keyword_score": round(lexical_best[i], 6),
                                "matched_query_ids": sorted(matches[i]), "related_evidence_ids": related})
            output["results"][target] = {"status": "retrieved" if clauses else "no_results", "queries": queries,
                                          "candidate_count": len(fused), "clauses": clauses}
        return output


def pages_to_source(pages):
    return [{"page": page["page_number"], "text": page["text"], "extraction_status": page["status"]} for page in pages]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("download-model", help="Download and pin the local pretrained E5 model")
    index = commands.add_parser("index", help="Extract and embed PDF/Markdown contracts")
    index.add_argument("pdfs", nargs="+", type=Path)
    index.add_argument("--output", type=Path, default=DEFAULT_INDEX)
    retrieve = commands.add_parser("retrieve", help="Retrieve clauses from EvidenceStore facts")
    retrieve.add_argument("evidence_store", type=Path)
    retrieve.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    retrieve.add_argument("--purpose", choices=["RC", "FA", "both"], default="both")
    retrieve.add_argument("--top-k", type=int, default=10)
    retrieve.add_argument("--min-similarity", type=float, default=0.75)
    retrieve.add_argument("--document-id", action="append", dest="document_ids")
    retrieve.add_argument("--output", type=Path, default=ROOT / "retrieved_clauses.json")
    args = parser.parse_args()
    try:
        if args.command == "download-model":
            result = download_model(args.model_dir)
        else:
            rag = ContractRAG(args.model_dir)
            if args.command == "index":
                result = rag.index(args.pdfs, args.output)
            else:
                # Never overwrite evidence, the index, model metadata or an indexed source PDF.
                protected = {args.evidence_store.resolve(), args.index.resolve(),
                             (args.model_dir / "rag_model.json").resolve()}
                protected.update(Path(doc["source_path"]).resolve() for doc in read_json(args.index)["documents"])
                if args.output.resolve() in protected:
                    raise ValueError("Choose a retrieval output separate from the inputs.")
                result = rag.retrieve(args.evidence_store, args.index, args.purpose, args.top_k,
                                      args.min_similarity, args.document_ids)
                save_json(args.output, result)
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except (OSError, ValueError, KeyError, ImportError) as error:
        parser.exit(1, f"RAG failed: {error}\n")


if __name__ == "__main__":
    main()
