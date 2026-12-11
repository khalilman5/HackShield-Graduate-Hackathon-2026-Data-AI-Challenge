"""Intake failures must be explicit and observable."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.orchestrator import run_claim
from app.models import Claim
from app.validation import ClaimInputError, validate_claim

from .conftest import REPO_ROOT, SYNTHETIC_CLAIMS


def _write_claim(tmp_path: Path, mutate) -> Path:
    data = json.loads((REPO_ROOT / "data" / "sample-claim" / "claim.json").read_text(
        encoding="utf-8"
    ))
    mutate(data)
    path = tmp_path / "claim.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_missing_attachment_file_is_rejected(tmp_path):
    def mutate(data):
        data["attachments"][0]["path"] = "missing-image.svg"

    with pytest.raises(ClaimInputError) as excinfo:
        run_claim(_write_claim(tmp_path, mutate))

    assert any("missing_file" in message for message in excinfo.value.errors)


def test_unsupported_extension_is_rejected(tmp_path):
    def mutate(data):
        data["attachments"][0]["path"] = "payload.exe"
        data["attachments"][0]["type"] = "document"

    with pytest.raises(ClaimInputError) as excinfo:
        run_claim(_write_claim(tmp_path, mutate))

    assert any("unsupported_type" in message for message in excinfo.value.errors)


def test_multiple_claims_need_an_explicit_id():
    with pytest.raises(ValueError, match="multiple claims"):
        run_claim(SYNTHETIC_CLAIMS)


def test_unknown_claim_id_is_rejected():
    with pytest.raises(ValueError, match="not found"):
        run_claim(SYNTHETIC_CLAIMS, claim_id="CLM-DOES-NOT-EXIST")


def test_intake_accepts_no_attachments_and_routes_legacy_text_by_extension(tmp_path):
    claim = Claim.model_validate({"claim_id": "TEST", "policy": {"policy_id": "P"},
        "incident": {"date": "2026-11-17", "description": "Parking collision", "estimated_amount_eur": 100}})
    path = tmp_path / "claim.json"
    assert validate_claim(claim, path, None).ok
    (tmp_path / "statement.TXT").write_text("Client statement", encoding="utf-8")
    data = claim.model_dump(mode="json")
    data["attachments"] = [{"type": "pdf", "path": "statement.TXT"}]
    result = validate_claim(Claim.model_validate(data), path, None)
    assert result.ok
    assert result.attachments[0].type == "document"
