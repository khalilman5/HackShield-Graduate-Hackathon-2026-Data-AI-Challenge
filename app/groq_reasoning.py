"""Run the standalone Groq stages in the order used for web uploads."""
from functools import lru_cache
from pathlib import Path
import runpy
from threading import Lock

from jsonschema import ValidationError

from EvidenceStore.evidence_store import merge_analysis, validate_evidence_store

ROOT = Path(__file__).resolve().parents[1]
_retrieval_lock = Lock()


@lru_cache(maxsize=1)
def _retriever():
    from agent.RAG import ContractRAG

    return ContractRAG()


@lru_cache(maxsize=3)
def _component(path):
    return runpy.run_path(str(ROOT / path))


def analyze(store):
    """Return completed analyses, plus the stage and error if a stage fails."""
    evidence_store = store.model_dump(mode="json")
    stages = (
        ("contract_reasoning", "Raisonneur contrat/contract_reasoner.py", "assess_contract"),
        ("fraud_analysis", "Fraud aggrigator/fraud_agent.py", "assess_fraud"),
        ("coherence_audit", "Auditeur de coherence/coherence_auditor.py", "audit_coherence"),
    )
    sections = {}
    stage = "contract retrieval"
    try:
        with _retrieval_lock:
            retrieval = _retriever().retrieve(evidence_store, purpose="both", top_k=12)
        for stage, path, function in stages:
            agent = _component(path)[function]
            output = agent(evidence_store) if stage == "coherence_audit" else agent(evidence_store, retrieval)
            merge_analysis(evidence_store, stage, output)
            validate_evidence_store(evidence_store)
            key = {"fraud_analysis": "fraud", "coherence_audit": "consistency"}.get(stage, stage)
            sections[key] = evidence_store[key]
    except (ValueError, RuntimeError, OSError, ImportError, KeyError, ValidationError) as error:
        return sections, f"{stage} could not complete: {error}"
    return sections, None
