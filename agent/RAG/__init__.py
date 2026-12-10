"""Shared local contract retrieval for the contract reasoner (RC) and fraud agent (FA)."""

from .rag import ContractRAG, DEFAULT_INDEX, DEFAULT_MODEL, PROJECT_ROOT

__all__ = ["ContractRAG", "DEFAULT_INDEX", "DEFAULT_MODEL", "PROJECT_ROOT"]
