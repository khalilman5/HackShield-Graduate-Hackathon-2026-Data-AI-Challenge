"""Local contractual conformity assessment for the organizer's synthetic auto policy."""

import argparse
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from threading import Lock
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from EvidenceStore.evidence_store import agent_view, merge_analysis, validate_evidence_store

MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
REVISION = "8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c"
MODEL_FILES = ["config.json", "model.safetensors", "spm.model", "tokenizer.json",
               "tokenizer_config.json", "special_tokens_map.json", "added_tokens.json"]
MODEL_CACHE = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "VeriClaim" / "huggingface"
MODEL_LOCK = Lock()


@dataclass(frozen=True)
class Condition:
    clause_id: str
    name: str
    mandatory: bool = False
    exclusion: bool = False
    hypothesis: str = ""

    @property
    def identifier(self):
        return f"{self.clause_id}-{self.name}"


COLLISION = Condition("C-01", "collision", mandatory=True, hypothesis="The incident involved a vehicle collision.")
POLICY_DATES = Condition("C-01", "policy-dates", mandatory=True)
POLICY_COVERAGE = Condition("C-01", "policy-coverage", mandatory=True)
DAMAGE = Condition("C-01", "damage-consistency", mandatory=True,
                   hypothesis="The reported collision caused damage to the vehicle.")
EXCLUSION = Condition("C-02", "no-mechanical-exclusion", mandatory=True, exclusion=True,
                      hypothesis="The reported loss is not a mechanical failure without an insured collision.")
DESCRIPTION = Condition("C-03", "incident-description", mandatory=True)
DAMAGE_EVIDENCE = Condition("C-03", "damage-evidence", mandatory=True)
DEDUCTIBLE = Condition("C-05", "deductible-inputs", mandatory=True)
CONDITIONS = (COLLISION, POLICY_DATES, POLICY_COVERAGE, DAMAGE, EXCLUSION, DESCRIPTION, DAMAGE_EVIDENCE, DEDUCTIBLE)


def download_model():
    from huggingface_hub import snapshot_download

    return snapshot_download(MODEL, revision=REVISION, cache_dir=MODEL_CACHE, allow_patterns=MODEL_FILES)


@lru_cache(maxsize=1)
def _load_model():
    try:
        import torch
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        directory = os.environ.get("VERICLAIM_NLI_MODEL_DIR") or snapshot_download(
            MODEL, revision=REVISION, cache_dir=MODEL_CACHE, local_files_only=True,
        )
        tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
        model = AutoModelForSequenceClassification.from_pretrained(
            directory, local_files_only=True, use_safetensors=True,
        ).eval()
        labels = {label.lower(): int(index) for index, label in model.config.id2label.items()}
        order = [labels[label] for label in ("entailment", "neutral", "contradiction")]
        return torch, tokenizer, model, order
    except (ImportError, OSError, RuntimeError, ValueError, KeyError) as error:
        raise RuntimeError(
            "Local NLI model could not load. Run contract_reasoner.py --download-model "
            f"with the project Python environment. {error}"
        ) from error


def predict(pairs):
    """Return (entailment, neutral, contradiction) triples in input order."""
    with MODEL_LOCK:
        torch, tokenizer, model, order = _load_model()
        output = []
        try:
            with torch.inference_mode():
                for start in range(0, len(pairs), 8):
                    premises, hypotheses = zip(*pairs[start:start + 8])
                    tokens = tokenizer(list(premises), list(hypotheses), padding=True,
                                       truncation="only_first", max_length=512, return_tensors="pt")
                    output.extend(torch.softmax(model(**tokens).logits, dim=-1)[:, order].tolist())
        except (RuntimeError, ValueError, TypeError) as error:
            raise RuntimeError(f"Local NLI inference failed: {error}") from error
        return output


def _ids(rows):
    return sorted({row["evidence_id"] for row in rows if row})


def _date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _assessment(condition, rows, status, score=None):
    return {"evidence_ids": _ids(rows), "clause_id": condition.clause_id,
            "condition_id": condition.identifier, "conformity_score": score, "status": status}


def _deterministic(condition, rows, result):
    if result is None:
        return _assessment(condition, rows, "insufficient")
    return _assessment(condition, rows, "assessed", float(result))


def _semantic(condition, rows, scores):
    entailment, neutral, contradiction = scores
    if any(not _number(score) or not 0 <= score <= 1 for score in scores):
        raise RuntimeError("Local NLI returned an invalid score.")
    if neutral >= max(entailment, contradiction):
        return _assessment(condition, rows, "insufficient")
    return _assessment(condition, rows, "assessed", max(0.0, entailment - contradiction))


def _claim_facts(row):
    data = row["data"]
    for field in ("description", "collision_description", "transcript", "statement", "text"):
        value = data.get(field)
        if isinstance(value, dict):
            value = value.get("value")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def assess_contract(store, retrieval=None, inference=None):
    """Assess local policy conditions without generating text or a coverage decision."""
    if retrieval is None:
        from agent.RAG import ContractRAG

        retrieval = ContractRAG().retrieve(store, purpose="RC", top_k=12)
    view = agent_view(store)
    if retrieval.get("claim_id") != view.get("claim_id"):
        raise ValueError("Contract retrieval belongs to a different claim.")
    if retrieval.get("documents"):
        from agent.RAG import DEFAULT_CONTRACT

        digest = hashlib.sha256(DEFAULT_CONTRACT.read_bytes()).hexdigest()
        if any(document.get("sha256") != digest for document in retrieval["documents"]):
            raise ValueError("Contract conditions describe the organizer's current policy. Rebuild the RAG index.")
    candidates = retrieval["results"]["RC"]["clauses"]
    related = {}
    for candidate in candidates:
        clause_id = candidate.get("contract_clause_id", candidate["clause_id"])
        related.setdefault(clause_id, set()).update(candidate.get("related_evidence_ids", []))

    evidence = {row["evidence_id"]: row for row in view["evidence"] if row["data"].get("source_type") != "contract"}
    assessment_rows = []
    pending = []

    def row(identifier, field, source):
        if identifier in evidence:
            return evidence[identifier]
        return next((item for item in evidence.values() if field in item["data"]
                     and item["data"].get("source_type", source) == source), None)

    def value(source, key):
        return source["data"].get(key) if source else None

    def semantic(condition, rows, premise, hypothesis=None):
        if premise and condition.clause_id in related:
            pending.append((condition, rows, (premise, hypothesis or condition.hypothesis)))
        else:
            assessment_rows.append(_assessment(condition, rows, "insufficient"))

    incident_type = row("ev-form-incident-type", "incident_type", "form")
    incident_date = row("ev-form-incident-date", "incident_date", "form")
    policy = row("ev-form-policy", "coverage", "form")
    description = row("ev-form-incident-description", "description", "form")
    estimate = row("ev-pdf-estimate-amount", "amount_eur", "pdf")
    estimate_date = row("ev-pdf-estimate-date", "estimate_date", "pdf")
    zone = row("ev-pdf-estimate-zone", "zone", "pdf")
    collision_type = value(incident_type, "incident_type")
    mechanical = collision_type in {"mechanical_failure", "mechanical", "panne"}
    narratives = [item for item in evidence.values() if _claim_facts(item)]
    photos = [item for item in evidence.values() if value(item, "finding") == "damage"]
    policy_start = _date(value(policy, "effective_from"))
    policy_end = _date(value(policy, "effective_to"))
    accident_date = _date(value(incident_date, "incident_date"))
    coverage = value(policy, "coverage")
    repair_date = _date(value(estimate_date, "estimate_date"))
    repair_zone = value(zone, "zone")
    identifies_area = isinstance(repair_zone, str) and bool(repair_zone.strip())
    dated_estimate = repair_date is not None and identifies_area and _number(value(estimate, "amount_eur"))

    if mechanical:
        for condition in (COLLISION, POLICY_DATES, POLICY_COVERAGE, DAMAGE, DAMAGE_EVIDENCE, DEDUCTIBLE):
            assessment_rows.append(_assessment(condition, [incident_type], "irrelevant"))
    else:
        relevant = [narrative for narrative in narratives if narrative is description
                    or narrative["evidence_id"] in related.get(COLLISION.clause_id, set())]
        for narrative in relevant:
            semantic(COLLISION, [narrative], _claim_facts(narrative))
        if not relevant:
            assessment_rows.append(_assessment(COLLISION, [incident_type], "insufficient"))
        assessment_rows.extend([
            _deterministic(POLICY_DATES, [incident_date, policy],
                           policy_start <= accident_date <= policy_end if policy_start and policy_end and accident_date else None),
            _deterministic(POLICY_COVERAGE, [policy],
                           "collision_damage" in coverage if isinstance(coverage, list) and coverage else None),
        ])
        visual = photos[0] if photos else None
        narrative = description if description and _claim_facts(description) else next(iter(narratives), None)
        if narrative and (identifies_area or visual):
            premise = _claim_facts(narrative)
            if identifies_area:
                premise += f" The repair estimate identifies damage to: {repair_zone}."
            if visual:
                premise += " " + str(value(visual, "claim") or value(visual, "damage_type_CV") or "")
            semantic(DAMAGE, [narrative, zone, visual], premise)
        else:
            assessment_rows.append(_assessment(DAMAGE, [narrative, zone, visual], "insufficient"))

        if dated_estimate:
            semantic(DAMAGE_EVIDENCE, [estimate, estimate_date, zone],
                     f"The repair estimate is dated {repair_date} and identifies damage to {repair_zone}.",
                     "A dated repair estimate identifies the damaged area of the vehicle.")
        elif visual:
            semantic(DAMAGE_EVIDENCE, [visual],
                     str(value(visual, "claim") or value(visual, "damage_type_CV") or ""),
                     "The available photo provides evidence of vehicle damage.")
        else:
            assessment_rows.append(_assessment(DAMAGE_EVIDENCE, [estimate, estimate_date, zone], "insufficient"))

        amount, deductible = value(estimate, "amount_eur"), value(policy, "deductible_eur")
        assessment_rows.append(_deterministic(
            DEDUCTIBLE, [estimate, policy],
            amount >= 0 and deductible >= 0 if _number(amount) and _number(deductible) else None,
        ))

    if collision_type == "collision":
        assessment_rows.append(_deterministic(EXCLUSION, [incident_type], True))
    elif mechanical:
        narrative = _claim_facts(description) if description else ""
        if any(phrase in narrative.casefold() for phrase in ("without a collision", "no collision", "sans collision")):
            assessment_rows.append(_deterministic(EXCLUSION, [incident_type, description], False))
        else:
            semantic(EXCLUSION, [incident_type, description], narrative)
    else:
        narrative = next(iter(narratives), None)
        semantic(EXCLUSION, [narrative], _claim_facts(narrative) if narrative else "")
    assessment_rows.append(_deterministic(DESCRIPTION, [description] if description else narratives[:1],
                                          True if narratives else None))

    if pending:
        results = list((inference or predict)([pair for _, _, pair in pending]))
        if len(results) != len(pending):
            raise RuntimeError("Local NLI returned the wrong number of assessments.")
        assessment_rows.extend(_semantic(condition, rows, scores)
                               for (condition, rows, _), scores in zip(pending, results))

    unique = {(item["condition_id"], tuple(item["evidence_ids"])): item for item in assessment_rows}
    assessments = sorted(unique.values(), key=lambda item: (item["condition_id"], item["evidence_ids"]))
    valid = [item["conformity_score"] for item in assessments if item["status"] == "assessed"]
    return {"assessments": assessments, "conformity_score": math.fsum(valid) / len(valid) if valid else None}


def approval_blockers(assessment):
    """List mandatory conditions lacking clear support, independently of the mean."""
    rows = assessment.get("assessments", [])
    blockers = []
    for condition in CONDITIONS:
        if not condition.mandatory:
            continue
        matches = [item for item in rows if item["condition_id"] == condition.identifier]
        scores = [item["conformity_score"] for item in matches if item["status"] == "assessed"]
        if not scores or min(scores) <= 0.5:
            blockers.append(condition.identifier)
    return blockers


def exclusion_established(assessment):
    exclusion_ids = {condition.identifier for condition in CONDITIONS if condition.exclusion}
    return any(item["condition_id"] in exclusion_ids and item["status"] == "assessed"
               and item["conformity_score"] == 0 for item in assessment.get("assessments", []))


def run_contract_reasoner(evidence_store, index=None, model_directory=None, top_k=12, document_ids=None,
                          retriever=None, inference=None, rag_output=None):
    """Update the standalone EvidenceStore only after the assessment succeeds."""
    from agent.RAG import ContractRAG, DEFAULT_INDEX, DEFAULT_MODEL
    from agent.RAG.rag import read_json, save_json

    path = Path(evidence_store).resolve(strict=True)
    original = read_json(path)
    if rag_output is None:
        retriever = retriever or ContractRAG(model_directory or DEFAULT_MODEL)
        retrieval = retriever.retrieve(original, index=index or DEFAULT_INDEX, purpose="RC",
                                       top_k=top_k, document_ids=document_ids)
    else:
        retrieval = read_json(rag_output) if isinstance(rag_output, (str, Path)) else rag_output
    result = assess_contract(original, retrieval, inference)

    lock = path.with_name(path.name + ".lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Another writer holds the EvidenceStore lock. Retry after it finishes.") from None
    os.close(descriptor)
    try:
        current = read_json(path)
        if any(current.get(key) != original.get(key) for key in ("claim_id", "evidence", "evidences")):
            raise ValueError("Claim evidence changed during reasoning. Run the reasoner again.")
        merge_analysis(current, "contract_reasoning", result)
        if "evidences" in current:
            validate_evidence_store(current)
        save_json(path, current)
        return current
    finally:
        lock.unlink(missing_ok=True)


def evaluate():
    from agent.RAG import ContractRAG
    from app.llm import offline
    from app.orchestrator import run_claim

    dataset = ROOT / "data" / "synthetic-dataset"
    claims = json.loads((dataset / "expected-results.json").read_text(encoding="utf-8"))
    rag = ContractRAG()
    results = []
    with offline():
        for case in claims:
            started = perf_counter()
            claim_id = case["claim_id"]
            pipeline = run_claim(dataset / "claims.json", claim_id=claim_id)
            store = pipeline.store.model_dump(mode="json")
            store["evidences"] = [row for row in store["evidences"] if row["source_type"] != "contract"]
            assessment = assess_contract(store, rag.retrieve(store, purpose="RC", top_k=12))
            results.append({"claim_id": claim_id, **assessment, "approval_blockers": approval_blockers(assessment),
                            "exclusion_established": exclusion_established(assessment),
                            "seconds": round(perf_counter() - started, 3)})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-model", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--evidence-store", type=Path)
    parser.add_argument("--rag-results", "--rag-output", type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--model-dir", type=Path, help="Local RAG embedding model directory")
    parser.add_argument("--top-k", type=int, default=12)
    parser.add_argument("--document-id", action="append", dest="document_ids")
    args = parser.parse_args()
    if args.download_model:
        print(download_model())
        return
    if args.evaluate:
        print(json.dumps(evaluate(), ensure_ascii=False, indent=2, allow_nan=False))
        return
    if args.evidence_store is None:
        parser.error("provide --evidence-store, --download-model or --evaluate")
    try:
        store = run_contract_reasoner(args.evidence_store, args.index, args.model_dir,
                                      args.top_k, args.document_ids, rag_output=args.rag_results)
    except (OSError, ValueError, RuntimeError, ImportError, KeyError) as error:
        parser.exit(1, f"Contract Reasoner failed: {error}\n")
    print(json.dumps(store["contract_reasoning"], ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
