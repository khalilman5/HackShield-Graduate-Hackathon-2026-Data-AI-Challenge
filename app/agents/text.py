"""Text agent: extract repair fields from plain-text and markdown documents.

This file is owned by the text/form side of the team. The PDF agent imports the
parsers from here and only worries about getting text out of a PDF, so the two
workstreams never edit the same regexes.

The synthetic repair estimate is a plain-text file, so this is the agent that
produces the amount, the estimate date and the repaired zone.
"""

from __future__ import annotations

import re
import importlib.util
from functools import lru_cache
from ..llm import network_enabled
from dataclasses import dataclass, field
from pathlib import Path

from ..models import Evidence, SourceType
from ..validation import ResolvedAttachment

_AMOUNT_RE = re.compile(
    r"montant\s+total\s+ttc\s*:\s*([0-9][0-9\s\u00a0.,]*)\s*eur",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"date\s+du\s+devis\s*:\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
_ZONE_RE = re.compile(r"zone\s*:\s*(.+)", re.IGNORECASE)
_REFERENCE_RE = re.compile(r"reference\s*:\s*(\S+)", re.IGNORECASE)

TEXT_EXTENSIONS = {".txt", ".md"}


@lru_cache(maxsize=1)
def groq_agent():
    path = Path(__file__).resolve().parents[2] / "agent" / "Text agent" / "text_agent.py"
    spec = importlib.util.spec_from_file_location("claim_text_agent", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass
class TextResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    texts: dict[str, str] = field(default_factory=dict)
    used: str = "rules"


def read_text(path: Path) -> str | None:
    """Read a text file, tolerating a non-UTF-8 encoding."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            return path.read_text(encoding="latin-1")
        except OSError:
            return None
    except OSError:
        return None


def evidence_prefix(path: Path, kind: str) -> str:
    """Stable evidence id prefix: the role, not the file name."""
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
    if "estimate" in slug or "devis" in slug:
        return f"ev-{kind}-estimate"
    return f"ev-{kind}-{slug}"


def parse_amount(text: str) -> float | None:
    match = _AMOUNT_RE.search(text)
    if match is None:
        return None

    raw = match.group(1).replace(" ", "").replace("\u00a0", "").strip(".,")
    if not raw:
        return None

    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif "," in raw:
        raw = raw.replace(",", ".")
    elif raw.count(".") > 1:
        raw = raw.replace(".", "")

    try:
        return float(raw)
    except ValueError:
        return None


def parse_date(text: str) -> str | None:
    match = _DATE_RE.search(text)
    return match.group(1) if match else None


def parse_zone(text: str) -> str | None:
    match = _ZONE_RE.search(text)
    if match is None:
        return None
    zone = match.group(1).strip().rstrip(".")
    return zone or None


def parse_reference(text: str) -> str | None:
    match = _REFERENCE_RE.search(text)
    return match.group(1) if match else None


def build_evidences(
    text: str,
    *,
    source_type: SourceType,
    source_name: str,
    prefix: str,
    result_issues: list[str],
) -> list[Evidence]:
    """Turn one document's text into evidence rows.

    Shared by the text agent and the PDF agent so both emit the same evidence
    ids for the same fields. That matters: the auditor and the arbiter look up
    ``ev-pdf-estimate-amount`` regardless of which reader produced it.
    """
    evidences: list[Evidence] = []
    reference = parse_reference(text)

    amount = parse_amount(text)
    if amount is not None:
        evidences.append(
            Evidence(
                evidence_id=f"{prefix}-amount",
                source_type=source_type,
                source_ref=f"{source_name}#Montant total TTC",
                claim=(
                    "Le devis de réparation indique un montant de "
                    f"{amount:.0f} EUR TTC."
                ),
                confidence=0.99,
                attributes={
                    "amount_eur": amount,
                    "document_reference": reference,
                },
            )
        )
    else:
        result_issues.append(f"extraction_failed : aucun montant trouvé dans {source_name}")

    estimate_date = parse_date(text)
    if estimate_date is not None:
        evidences.append(
            Evidence(
                evidence_id=f"{prefix}-date",
                source_type=source_type,
                source_ref=f"{source_name}#Date du devis",
                claim=f"Le devis de réparation est daté du {estimate_date}.",
                confidence=0.98,
                attributes={"estimate_date": estimate_date},
            )
        )

    zone = parse_zone(text)
    if zone is not None:
        evidences.append(
            Evidence(
                evidence_id=f"{prefix}-zone",
                source_type=source_type,
                source_ref=f"{source_name}#Zone",
                claim=f"Le devis de réparation couvre la zone : {zone}.",
                confidence=0.95,
                attributes={"zone": zone},
            )
        )

    return evidences


def _extract_quoted_facts(result, source_text, source_name, source_type, evidence_id):
    if not network_enabled():
        return
    agent = groq_agent()
    if not agent.configured():
        return
    try:
        extracted = agent.extract_text(source_text)
    except Exception as error:
        result.issues.append(f"text_llm_failed: {source_name} ({error}); original input retained")
        return
    result.used = "groq+rules"
    result.evidences.append(Evidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_ref=source_name,
        claim="; ".join(fact["value"] for fact in extracted["facts"]) or "No explicit claim facts extracted.",
        confidence=0.0,
        attributes={"text_agent_output": extracted, "extraction_method": "groq_quoted_facts",
                    "confidence_basis": "Not calibrated; quotes checked against source text."}))


def extract(attachments: list[ResolvedAttachment], *, statement: str = "") -> TextResult:
    """Extract quoted facts from the written statement and text attachments."""
    result = TextResult()
    if statement.strip():
        _extract_quoted_facts(result, statement, "claim.json#/incident/description", SourceType.FORM,
                              "ev-text-incident-facts")

    for attachment in attachments:
        path = attachment.path
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if not attachment.exists:
            continue

        text = read_text(path)
        if text is None or not text.strip():
            result.issues.append(f"extraction_failed : aucun texte lisible dans {path.name}")
            continue

        result.texts[path.name] = text
        rows = build_evidences(
            text,
            source_type=SourceType.PDF,
            source_name=path.name,
            prefix=evidence_prefix(path, "pdf"),
            result_issues=result.issues,
        )
        parsed_fields = {key for row in rows for key in row.attributes}
        if not {"amount_eur", "estimate_date", "zone"} <= parsed_fields:
            _extract_quoted_facts(result, text, path.name, SourceType.PDF, evidence_prefix(path, "text") + "-facts")
        result.evidences.extend(rows)

    return result
