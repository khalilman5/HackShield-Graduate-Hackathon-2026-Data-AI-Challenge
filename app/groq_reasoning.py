"""Coordinate the shared local inference and deterministic reasoning stages."""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import runpy
from threading import Lock

from EvidenceStore.evidence_store import merge_analysis
from .reasoning_policy import load_thresholds

ROOT = Path(__file__).resolve().parents[1]
_retrieval_lock = Lock()
_component_lock = Lock()


@lru_cache(maxsize=1)
def _retriever():
    from agent.RAG import ContractRAG

    return ContractRAG()


@lru_cache(maxsize=None)
def _load_component(path):
    return runpy.run_path(str(ROOT / path))


def _component(path):
    with _component_lock:
        return _load_component(path)


CONTRACT_REASONER = "Raisonneur contrat/contract_reasoner.py"
FRAUD_AGGREGATOR = "Fraud aggrigator/fraud_agent.py"
COHERENCE_AUDITOR = "Auditeur de coherence/coherence_auditor.py"
BLIND_ARBITER = "Arbitre aveugle/blind_arbiter.py"


def predict_nli(pairs):
    return _component(CONTRACT_REASONER)["predict"](pairs)


def analyze(store, clauses, *, stage_errors=(), thresholds=None):
    """Run CR and FA, validate their outputs, and then arbitrate."""
    evidence_store = store.model_dump(mode="json")
    original_evidence = deepcopy(evidence_store["evidences"])
    errors = list(stage_errors)
    thresholds = thresholds or load_thresholds()
    cr = _component(CONTRACT_REASONER)
    try:
        with _retrieval_lock:
            retrieval = _retriever().retrieve(evidence_store, purpose="RC", top_k=12)
        merge_analysis(evidence_store, "contract_reasoning", cr["assess_contract"](evidence_store, retrieval))
    except (ValueError, RuntimeError, OSError, ImportError, KeyError) as error:
        errors.append({"code": "CR_FAILED", "detail": str(error)})
    try:
        result = _component(FRAUD_AGGREGATOR)["assess_fraud"](evidence_store)
        merge_analysis(evidence_store, "fraud_analysis", result)
    except (ValueError, RuntimeError, OSError, ImportError, KeyError) as error:
        errors.append({"code": "FA_FAILED", "detail": str(error)})

    audit = _component(COHERENCE_AUDITOR)["audit_coherence"](
        evidence_store, clauses=clauses, conditions=cr["CONDITIONS"],
        original_evidence=original_evidence, stage_errors=errors, thresholds=thresholds,
    )
    evidence_store["evidences"] = original_evidence
    evidence_store["consistency"] = audit
    result = _component(BLIND_ARBITER)["arbitrate"](evidence_store, clauses=clauses, thresholds=thresholds)
    sections = {"consistency": audit, "final_decision": result}
    if audit["analysis_valid"]:
        sections.update(contract_reasoning=evidence_store["contract_reasoning"], fraud=evidence_store["fraud"])
    error = "; ".join(error["detail"] for error in errors if "detail" in error) or None
    return sections, error
