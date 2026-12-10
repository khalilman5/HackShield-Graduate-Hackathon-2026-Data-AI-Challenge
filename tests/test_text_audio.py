"""Text and audio agents: our workstream.

Text parsing is the only reader of the synthetic repair estimate, so these tests
pin the numbers the whole decision layer depends on. The audio agent must refuse
to invent a transcript when it has none.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agents import audio, text
from app.validation import ResolvedAttachment

from .conftest import REPO_ROOT

ESTIMATE = REPO_ROOT / "data" / "sample-claim" / "repair-estimate.txt"


def _attachment(path: Path) -> ResolvedAttachment:
    return ResolvedAttachment(
        type="document" if path.suffix in {".txt", ".md"} else "audio",
        path=path,
        exists=path.exists(),
    )


# --- Text agent ---------------------------------------------------------------

def test_amount_is_read_with_the_thousands_and_decimal_rules():
    assert text.parse_amount("Montant total TTC: 1850 EUR") == 1850
    assert text.parse_amount("Montant total TTC : 1 850,50 EUR") == 1850.50
    assert text.parse_amount("Montant total TTC: 1.850,00 EUR") == 1850.0
    assert text.parse_amount("Montant total TTC: 12,50 EUR") == 12.5
    assert text.parse_amount("no amount here") is None


def test_date_zone_and_reference_are_parsed():
    raw = ESTIMATE.read_text(encoding="utf-8")
    assert text.parse_date(raw) == "2026-11-18"
    assert text.parse_zone(raw) == "aile avant gauche et portiere avant gauche"
    assert text.parse_reference(raw) == "DEV-001"


def test_text_agent_writes_the_expected_evidence_ids():
    result = text.extract([_attachment(ESTIMATE)])
    ids = {item.evidence_id for item in result.evidences}
    assert ids == {
        "ev-pdf-estimate-amount",
        "ev-pdf-estimate-date",
        "ev-pdf-estimate-zone",
    }
    amount = next(
        item for item in result.evidences if item.evidence_id == "ev-pdf-estimate-amount"
    )
    assert amount.attributes["amount_eur"] == 1850
    assert amount.attributes["document_reference"] == "DEV-001"


def test_text_agent_reports_a_failed_extraction(tmp_path):
    empty = tmp_path / "estimate-empty.txt"
    empty.write_text("DOCUMENT ILLISIBLE", encoding="utf-8")
    result = text.extract([_attachment(empty)])
    assert result.evidences == []
    assert any(issue.startswith("extraction_failed") for issue in result.issues)


def test_text_agent_ignores_non_text_attachments():
    svg = REPO_ROOT / "data" / "sample-claim" / "damage-left-side.svg"
    result = text.extract([_attachment(svg)])
    assert result.evidences == []
    assert result.issues == []


# --- Audio agent --------------------------------------------------------------

def test_audio_without_a_transcript_reports_low_quality(tmp_path):
    clip = tmp_path / "call.wav"
    clip.write_bytes(b"RIFF....WAVEfmt ")
    result = audio.extract([_attachment(clip)])
    assert result.evidences == []
    assert any(issue.startswith("low_quality") for issue in result.issues)


def test_audio_uses_a_sidecar_transcript(tmp_path):
    clip = tmp_path / "call.wav"
    clip.write_bytes(b"RIFF....WAVEfmt ")
    (tmp_path / "call.wav.txt").write_text(
        "Le client declare un choc lateral dans un parking.", encoding="utf-8"
    )
    result = audio.extract([_attachment(clip)])
    assert len(result.evidences) == 1
    evidence = result.evidences[0]
    assert evidence.source_type.value == "audio"
    assert evidence.attributes["transcript_source"] == "call.wav.txt"
    assert "choc lateral" in evidence.claim


def test_audio_never_invents_a_transcript():
    assert audio.transcribe(Path("anything.wav")) is None


# --- The two readers must agree ----------------------------------------------

def test_text_and_pdf_paths_emit_the_same_ids():
    """The auditor looks up fixed ids, so both readers must produce them."""
    html_like = ESTIMATE.read_text(encoding="utf-8")
    from_text = text.build_evidences(
        html_like,
        source_type=__import__("app.models", fromlist=["SourceType"]).SourceType.PDF,
        source_name="x.txt",
        prefix="ev-pdf-estimate",
        result_issues=[],
    )
    result = text.extract([_attachment(ESTIMATE)])
    assert {item.evidence_id for item in from_text} == {
        item.evidence_id for item in result.evidences
    }
