"""Document agent: extract amounts, dates and zones from repair documents."""

from __future__ import annotations

import re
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


@dataclass
class DocumentResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def extract(attachments: list[ResolvedAttachment]) -> DocumentResult:
    result = DocumentResult()

    for attachment in attachments:
        if attachment.type not in {"pdf", "document"}:
            continue
        if not attachment.exists:
            continue

        text = _read_text(attachment.path)
        if text is None or not text.strip():
            result.issues.append(
                f"extraction_failed : aucun texte lisible dans {attachment.path.name}"
            )
            continue

        prefix = _evidence_prefix(attachment.path)
        amount = _parse_amount(text)
        if amount is not None:
            result.evidences.append(
                Evidence(
                    evidence_id=f"{prefix}-amount",
                    source_type=SourceType.PDF,
                    source_ref=f"{attachment.path.name}#Montant total TTC",
                    claim=(
                        "Le devis de réparation indique un montant de "
                        f"{amount:.0f} EUR TTC."
                    ),
                    confidence=0.99,
                    attributes={"amount_eur": amount},
                )
            )
        else:
            result.issues.append(
                f"extraction_failed : aucun montant trouvé dans {attachment.path.name}"
            )

        estimate_date = _parse_date(text)
        if estimate_date is not None:
            result.evidences.append(
                Evidence(
                    evidence_id=f"{prefix}-date",
                    source_type=SourceType.PDF,
                    source_ref=f"{attachment.path.name}#Date du devis",
                    claim=(
                        "Le devis de réparation est daté du "
                        f"{estimate_date}."
                    ),
                    confidence=0.98,
                    attributes={"estimate_date": estimate_date},
                )
            )

        zone = _parse_zone(text)
        if zone is not None:
            result.evidences.append(
                Evidence(
                    evidence_id=f"{prefix}-zone",
                    source_type=SourceType.PDF,
                    source_ref=f"{attachment.path.name}#Zone",
                    claim=(
                        "Le devis de réparation couvre la zone : "
                        f"{zone}."
                    ),
                    confidence=0.95,
                    attributes={"zone": zone},
                )
            )

    return result


def _evidence_prefix(path: Path) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")
    if "estimate" in slug or "devis" in slug:
        return "ev-pdf-estimate"
    return f"ev-pdf-{slug}"


def _read_text(path: Path) -> str | None:
    suffix = path.suffix.lower()
    try:
        if suffix in {".txt", ".md"}:
            try:
                return path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                return path.read_text(encoding="latin-1")
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
            return text or None
    except Exception:
        return None
    return None


def _parse_amount(text: str) -> float | None:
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


def _parse_date(text: str) -> str | None:
    match = _DATE_RE.search(text)
    return match.group(1) if match else None


def _parse_zone(text: str) -> str | None:
    match = _ZONE_RE.search(text)
    if match is None:
        return None
    zone = match.group(1).strip().rstrip(".")
    return zone or None
