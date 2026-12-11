"""Shared test fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.orchestrator import run_claim


REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CLAIM = REPO_ROOT / "data" / "sample-claim" / "claim.json"
SYNTHETIC_CLAIMS = REPO_ROOT / "data" / "synthetic-dataset" / "claims.json"


@pytest.fixture(autouse=True)
def offline_readers(monkeypatch):
    """Local regressions never send fixtures to a provider or depend on local keys."""
    from app import capabilities
    from app import api
    from app.agents.text import groq_agent
    monkeypatch.setattr(capabilities, "_groq_key", lambda: "")
    monkeypatch.setattr(api, "network_enabled", lambda: False)
    monkeypatch.setattr(groq_agent(), "configured", lambda: False)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def sample_result():
    from app.llm import offline
    with offline():
        return run_claim(SAMPLE_CLAIM)
