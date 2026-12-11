"""Compatibility entry point; form handling lives in the orchestrator."""

def extract(claim, policy):
    from ..orchestrator import form_to_evidence
    return form_to_evidence(claim, policy)
